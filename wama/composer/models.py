from functools import cached_property

from django.db import models
from wama.common.models import (JOB_STATUS_CHOICES, DerivedCardMixin, KeptOutputsMixin,
                                MediaDurationMixin, NativeOutputsMixin, ProcessingTimeMixin,
                                PromptScoped, ScopedManager, ScopedVisibility)
from django.contrib.auth.models import User

from wama.common.utils.media_paths import upload_to_user_input, upload_to_user_output
from wama.composer.utils.vocals import AUTO as VOCALS_AUTO, CHOICES as VOCALS_CHOICES


# `PromptScoped` (2026-10-04, la route de l'imager) : `prompt` reste ce que l'utilisateur a tapé,
# `prompt_processed` ce qui part au modèle — enrichi à l'ingestion, éditable à deux états, annulable.
# `KeptOutputsMixin` (2026-10-15, 2ᵉ app après le Writer) : chaque révision GARDE sa partition —
# la brique « Versions » de la surface « Éditer la partition » (`surfaces.py`) la reprend.
# `DerivedCardMixin` (2026-11-12) : une card PISTE naît d'une autre (process `separate`, brique
# `common/utils/derived_cards.py`) et la relie par `derived_from` / `derived_role`.
class ComposerGeneration(MediaDurationMixin, DerivedCardMixin, KeptOutputsMixin, ProcessingTimeMixin,
                         NativeOutputsMixin, PromptScoped, ScopedVisibility):
    # Partage F7 (PROFILES_PERMISSIONS §7.4bis) : lectures via visible_to()/visible_or_404,
    # mutations inchangées (filtrées par user) → lecture seule par construction.
    objects = ScopedManager()

    """Single music/SFX generation job."""

    GENERATION_TYPE_CHOICES = [
        ('music', 'Musique'),
        ('sfx', 'Bruitage / SFX'),
    ]
    #: Vocabulaire COMMUN (wama.common.models) — plus de copie par app.
    STATUS_CHOICES = JOB_STATUS_CHOICES
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='composer_generations')

    # What to generate
    generation_type = models.CharField(max_length=10, choices=GENERATION_TYPE_CHOICES, default='music')
    prompt = models.TextField()
    # Défaut 3:30 (210 s), celui du schéma (`params.py`, 2026-10-03) — une chanson, pas un extrait.
    duration = models.FloatField(default=210.0, help_text='Durée en secondes (10–600)')
    # La TEMPÉRATURE du moteur (2026-10-21, `temperature_param`) — null = la sienne (MusicGen : 1).
    temperature = models.FloatField(null=True, blank=True,
                                    help_text="Température du moteur ; vide = celle du moteur.")
    # Sa GRAINE (2026-10-22, `seed_param`) — null = un tirage neuf (YuE : sa graine fixe). Pas de
    # top_p : aucun moteur du composer ne le lit (AudioCraft tire par `top_k`).
    seed = models.IntegerField(null=True, blank=True,
                               help_text="Graine du moteur de musique ; vide = un tirage neuf.")
    # Clé de CATALOGUE du modèle, ou un « auto » de groupe (`auto:text-to-music`…) — route F4b,
    # 2026-10-01 (`utils/model_choice`). 128 : une clé de dépôt HF dépasse vite 64 caractères.
    model = models.CharField(max_length=128, default='composer:musicgen-small')
    # Curseur rapide/qualité commun (chantier C, 2026-09-20) : guide le tirage « auto-* » au
    # LANCEMENT (`resolve_model_choice(item=…)`). Null = équilibré (50).
    quality_intent = models.IntegerField(null=True, blank=True,
                                         help_text='Curseur rapide/qualité 0-100 du tirage auto')
    # Voix (2026-10-04, `utils/vocals`) : auto (chanté si le prompt porte des paroles balisées) /
    # instrumental / chanson (paroles écrites si absentes). `db_default` : le code en service crée
    # des générations sans connaître la colonne jusqu'au rechargement.
    vocals = models.CharField(max_length=12, choices=VOCALS_CHOICES, default=VOCALS_AUTO,
                              db_default=VOCALS_AUTO,
                              help_text='Voix : auto / instrumental / chanson')
    # Paroles CHANTÉES (2026-10-04) : celles que l'utilisateur pose ici, ou celles écrites pour lui
    # au lancement (voix « Chanson » sans paroles) — persistées pour être relues, corrigées et
    # rejouées. Des paroles balisées DANS le prompt priment. Donnée que lira la future page
    # d'édition (partition + paroles, chantier SURFACES, `ROUTE §F3b`).
    lyrics = models.TextField(blank=True, default='', db_default='',
                              help_text='Paroles chantées, en sections balisées ([Verse], [Chorus]…)')

    # Optional melody reference (MusicGen Melody only)
    melody_reference = models.FileField(
        max_length=500, upload_to=upload_to_user_input('composer'),
        blank=True, null=True,
    )
    # Partition de référence (2026-10-01) — ABC, MIDI ou MusicXML, suivie par un modèle qui la
    # DÉCLARE (`reference_score`, YuE2). Nommé comme son PORT : la card, l'outil `add_to_composer`
    # et le nœud du Studio parlent du même nom. Nullable : sûr pour le code en service.
    reference_score = models.FileField(
        max_length=500, upload_to=upload_to_user_input('composer'),
        blank=True, null=True,
    )

    # Ingest média déclaratif commun (source_ingest.ensure_local_input, appelé en tête de
    # tâche) : URL de MÉLODIE de référence (YouTube/lien audio) → téléchargée vers
    # melody_reference AU LANCEMENT. Un fichier local déjà joint prime (ensure_local_input
    # ne télécharge que si la cible est vide). `derive` : la card prend le nom du fichier arrivé
    # (le titre de la vidéo), comme un cover déposé (2026-11-07).
    WAMA_INGEST = {
        'source': 'source_url',
        'target': 'melody_reference',
        'mode': 'audio',
        'derive': 'wama.composer.views._ingested_name',
    }
    source_url = models.CharField(max_length=1000, blank=True, default='')

    # Output
    audio_output = models.FileField(
        max_length=500, upload_to=upload_to_user_output('composer'),
        blank=True, null=True,
    )
    # Partition ÉCRITE par le process `plan` (ROUTE §10.6, pilote P3 — 2026-10-02) : la sortie
    # d'un process intermédiaire est un fichier de la card comme un autre (retrait, rétention,
    # index des fichiers la voient par ce champ) ; la ligne d'exécution n'en garde que le
    # pointeur. Distincte de `reference_score`, que l'utilisateur FOURNIT. Nullable : sûr pour
    # le code en service.
    planned_score = models.FileField(
        max_length=500, upload_to=upload_to_user_output('composer'),
        blank=True, null=True,
    )
    # Partition EXTRAITE de l'audio du cover par le process `extract_score` (2026-10-03,
    # SheetSage2) : la mélodie du morceau à reprendre, que le rendu suit dans le style de la
    # consigne. Même statut que `planned_score` (une sortie de la card) ; un seul des deux process
    # a lieu pour une card. Nullable : sûr pour le code en service.
    extracted_score = models.FileField(
        max_length=500, upload_to=upload_to_user_output('composer'),
        blank=True, null=True,
    )
    #: Les deux sorties « partition », sorties de process ALTERNATIFS (`plan`, `extract_score`),
    #: dans l'ordre où on les cherche — ce que la surface édite et dont les versions se gardent.
    SCORE_FIELDS = ('planned_score', 'extracted_score')

    # PARTITION COMPLÈTE (2026-10-16, décision de Fabien) : process OPTIONNEL `parts` — une partie
    # par instrument (tâche `audio-to-midi`, MuScriptor), mise en notation par la brique commune
    # `midi_score`. Depuis le 2026-10-26 (décision de Fabien) elle lit l'ENTRÉE — l'audio du cover,
    # comme la partition réduite : les deux décrivent le même morceau ; la lecture du morceau
    # PRODUIT est un autre process, « Partition complète jouée » (`rendered_parts`, plus bas).
    # `db_default` : le code en service crée des générations sans connaître la colonne.
    extract_parts = models.BooleanField(default=False, db_default=False,
                                        help_text='Partition complète : une partie par instrument')
    # PARTITION RÉDUITE AUTONOME et RENDU FACULTATIF (2026-11-07, décision de Fabien) : les cases
    # des process `extract_score` (imposé quand le modèle reprend le cover par sa partition) et
    # `render`. `db_default` : le code en service crée des générations sans connaître la colonne —
    # et un rendu qui manquerait à une génération créée par lui ne doit pas disparaître (vrai).
    extract_reduced_score = models.BooleanField(
        default=False, db_default=False, help_text='Partition réduite : la mélodie du cover')
    generate_audio = models.BooleanField(
        default=True, db_default=True, help_text='Rendre le morceau (décoché : partitions seules)')
    # LES PAROLES, LE MÊME GESTE EN ENTRÉE ET EN SORTIE (2026-11-08, décision de Fabien : « même
    # comportement en entrée et en sortie », paroles de sortie « toujours proposées ») : les cases des
    # process `extract_lyrics` (écouter le morceau repris — cochée par défaut, c'était automatique) et
    # `rendered_lyrics` (écouter le morceau produit — proposée). Chacun RANGE ses paroles horodatées
    # au mot (`*_lyrics_timed`, JSON), que la page de la partition pose sous les notes ; le champ
    # « Paroles » n'est rempli que s'il est vide (une correction n'est jamais réécrite).
    extract_input_lyrics = models.BooleanField(
        default=True, db_default=True, help_text="Paroles de l'entrée : écouter le morceau repris")
    extract_rendered_lyrics = models.BooleanField(
        default=False, db_default=False, help_text='Paroles chantées : écouter le morceau produit')
    input_lyrics_timed = models.FileField(
        max_length=500, upload_to=upload_to_user_output('composer'), blank=True, null=True)
    rendered_lyrics_timed = models.FileField(
        max_length=500, upload_to=upload_to_user_output('composer'), blank=True, null=True)
    # Le MODÈLE du process `parts` (2026-10-19) : clé de catalogue d'un modèle de la tâche
    # `audio-to-midi`, ou « auto » — le patron des modèles de rôle du describer (`asr_model`…).
    # `db_default` : le code en service crée des générations sans connaître la colonne.
    parts_model = models.CharField(max_length=200, blank=True, default='auto', db_default='auto',
                                   help_text="Clé de catalogue du modèle de partition complète, ou « auto ».")
    parts_score = models.FileField(
        max_length=500, upload_to=upload_to_user_output('composer'),
        blank=True, null=True,
    )
    # Le MODÈLE qui écoute les paroles (`extract_lyrics`, `rendered_lyrics`, 2026-11-03) : le même
    # patron. Clé de catalogue d'un modèle de la tâche `transcription`, ou « auto ».
    lyrics_model = models.CharField(max_length=200, blank=True, default='auto', db_default='auto',
                                    help_text="Clé de catalogue du modèle de transcription des paroles, ou « auto ».")
    # PARTITION DU RENDU (2026-10-26, décision de Fabien : « on propose les deux, l'entrée et la
    # sortie ») : process OPTIONNEL `rendered_parts` — le morceau PRODUIT → sa partition complète,
    # pour comparer ce qui a été demandé et ce qui a été joué. Dérivé du rendu, lu seulement : il ne
    # nourrit rien. Même modèle que `parts` (`parts_model`). `db_default` : cf. ci-dessus.
    extract_rendered_parts = models.BooleanField(
        default=False, db_default=False, help_text='Partition du rendu : une partie par instrument')
    rendered_parts_score = models.FileField(
        max_length=500, upload_to=upload_to_user_output('composer'),
        blank=True, null=True,
    )
    # PARTITION RÉDUITE DU RENDU (2026-11-08, décision de Fabien : « ok pour la symétrie ») : process
    # OPTIONNEL `rendered_score` — le morceau PRODUIT → sa mélodie et ses accords, le pendant de
    # `extract_score` sur l'entrée, comparable à la partition de référence. Décochée par défaut
    # (un modèle GPU de plus). `db_default` : cf. ci-dessus.
    extract_rendered_score = models.BooleanField(
        default=False, db_default=False, help_text='Partition réduite du rendu : mélodie et accords')
    # Le MODÈLE des deux partitions réduites (`extract_score`, `rendered_score`, 2026-12-15,
    # `ROUTE §10.6` 5.5 B) : le patron de `parts_model` — clé de catalogue d'un modèle de la tâche
    # `audio-to-score`, ou « auto ». `db_default` : migration 0039 appliquée avant ce champ.
    score_model = models.CharField(max_length=200, blank=True, default='auto', db_default='auto',
                                   help_text="Clé de catalogue du modèle de partition réduite, ou « auto ».")
    # Le MODÈLE DE LANGAGE qui écrit les paroles (`write_lyrics`, 2026-12-15, `ROUTE §10.6` 5.5 B ;
    # jusque-là le réglage du serveur). `db_default` : migration 0040 appliquée avant ce champ.
    llm_model = models.CharField(max_length=200, blank=True, default='auto', db_default='auto',
                                 help_text="Clé de catalogue du modèle de langage qui écrit les "
                                           "paroles, ou « auto ».")
    rendered_score = models.FileField(
        max_length=500, upload_to=upload_to_user_output('composer'),
        blank=True, null=True,
    )

    # PISTES SÉPARÉES (2026-11-12, demande de Fabien : « découper l'audio en stems, que ça devienne
    # un lot contenant les stems séparés, pour déchiffrer la partition d'un élément séparé ») :
    # process OPTIONNEL `separate` — l'audio de l'ENTRÉE → une piste par source (tâche
    # `audio-source-separation`, Demucs v4), chaque piste devenant une card du lot de celle-ci.
    # `stems_index` : ce que le process a rendu (JSON : pistes, fichiers, cards) — sa sortie
    # déclarée, qui date sa ligne d'exécution. `db_default` : le code en service crée des
    # générations sans connaître les colonnes.
    separate_stems = models.BooleanField(
        default=False, db_default=False, help_text="Pistes séparées : une card par piste de l'entrée")
    separation_model = models.CharField(
        max_length=200, blank=True, default='auto', db_default='auto',
        help_text="Clé de catalogue du modèle de séparation de sources, ou « auto ».")
    # Les PISTES DEMANDÉES à un séparateur par requête (2026-11-13, SAM Audio) — texte libre lu par
    # `midi_score.instrument_keys` ; vide = la liste que le modèle propose. Ignoré par un modèle à
    # pistes fixes.
    separation_stems = models.CharField(
        max_length=300, blank=True, default='', db_default='',
        help_text="Pistes à extraire (séparation par requête), séparées par des virgules.")
    stems_index = models.FileField(
        max_length=500, upload_to=upload_to_user_output('composer'), blank=True, null=True)
    # REFUSION (2026-11-16, demande de Fabien : « refusionner les stems pour recréer un audio complet
    # ou partiel, par exemple en retirant seulement la batterie ») : process OPTIONNEL `remix` après
    # `separate` — l'original MOINS les pistes retirées (`common/utils/stem_mix.py` : rien de ce
    # qu'on garde n'est re-synthétisé). `remix_without` (« Pistes à retirer ») : LE fait de la
    # refusion — réglable d'avance (volet, ⚙, lot, Studio, assistant), écrit aussi par le geste
    # « Désactiver » d'une card de piste, et l'état de ces cards s'y lit (`card_activity`,
    # 2026-12-02 : un seul fait ; retiré la veille, R270, rétabli). `remix_audio` : le
    # morceau recomposé, sortie de l'étape (l'onglet « Refusion des pistes » de l'aperçu) — plus de
    # card du lot depuis le 2026-11-17 (décision de Fabien).
    remix_stems = models.BooleanField(
        default=False, db_default=False, help_text="Refusion : le morceau recomposé sans certaines pistes")
    remix_without = models.CharField(
        max_length=300, blank=True, default='', db_default='',
        help_text="Pistes à retirer de la refusion, séparées par des virgules.")
    remix_audio = models.FileField(
        max_length=500, upload_to=upload_to_user_output('composer'), blank=True, null=True)
    # Les NIVEAUX de la refusion (2026-11-17, le mixage en temps réel de la page d'édition, décision
    # de Fabien : « le mixage temps réel va dans la page d'édition, la card porte les process ») :
    # `{piste: gain}` — un gain par piste ni retirée ni laissée telle quelle (0,5 = à moitié, 1,5 =
    # plus fort, 0 compris : un niveau, pas un retrait), en texte (`mapping` du schéma). La brique
    # « Mixage » les écrit ; `tasks.remix_gains` les lit. Vide : toutes à 1, sauf les pistes
    # retirées. Nullable : le code en service crée des générations sans connaître la colonne.
    remix_levels = models.JSONField(null=True, blank=True)
    # Le cover reprend la REFUSION au lieu de l'audio d'entrée (2026-11-18, décision de Fabien :
    # « le cover peut se faire à partir de l'audio d'entrée ou de la refusion ») — l'interrupteur de
    # LECTURE (`ProcessSpec.upstream_switch`) du rendu et de la partition réduite, sur leur seul
    # audio (`switched_types`). Faux par défaut : le comportement d'avant. `db_default` : le code
    # en service crée des générations sans connaître la colonne.
    cover_from_remix = models.BooleanField(default=False, db_default=False)

    # Format de sortie (conversion inline via Converter) — 'original' = WAV natif
    output_format = models.CharField(max_length=20, default='original')
    output_quality = models.CharField(max_length=20, default='balanced')

    # Processing state
    # max_length 16 -> 24 : `AWAITING_RESOURCES` fait 18 caracteres (refus Django E009).
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='PENDING')
    progress = models.IntegerField(default=0)
    task_id = models.CharField(max_length=64, blank=True, null=True)
    error_message = models.TextField(blank=True, null=True)

    exported_to_library = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"[{self.get_generation_type_display()}] {self.prompt[:40]} ({self.model})"

    def save(self, *args, **kwargs):
        # Valeur de modèle = CLÉ DE CATALOGUE (route F4b, 2026-10-01). Normalisée ICI, point de
        # passage de TOUS les écrivains (vues, modale, lot, assistant, duplication) — et le type
        # musique/bruitage s'en DÉRIVE (la tâche du modèle), il n'est plus posé par chaque vue.
        from wama.composer.utils.model_choice import generation_type, normalize
        self.model = normalize(self.model)
        self.generation_type = generation_type(self.model)
        update_fields = kwargs.get('update_fields')
        if update_fields is not None and 'model' in update_fields \
                and 'generation_type' not in update_fields:
            kwargs['update_fields'] = list(update_fields) + ['generation_type']
        super().save(*args, **kwargs)

    @property
    def gear_data(self):
        """data-* du bouton ⚙ (reflet dans le volet inspecteur + préremplissage modale JS) —
        brique COMMUNE card_gear dérivée du schéma (remplace les attrs à la main, 18/08)."""
        from wama.common.utils.card_gear import gear_data
        from .params import PARAMS
        # L'enrichi accompagne le prompt : la modale le rend à deux états (`WamaPromptEnrich`).
        return gear_data(self, PARAMS, extra={'prompt_processed': self.prompt_processed})

    def input_stem(self, *, ingested: bool = True) -> str:
        """Ce qui nomme l'ENTRÉE de la card, sans extension : le fichier du morceau repris (ou de la
        partition importée), sinon le chemin de son URL ; '' sans rien. Le chemin d'une adresse de
        plateforme (`/watch`) ne nomme rien : le titre de la vidéo arrive avec son fichier.
        `ingested=False` : avant le téléchargement de l'URL (`views._ingested_name`)."""
        import os
        from urllib.parse import urlsplit
        from wama.common.utils.url_ingest import is_media_platform
        source = (self.melody_reference if ingested else None) or self.reference_score
        url = self.source_url or ''
        if source:
            named = source.name
        else:
            named = '' if is_media_platform(url) else urlsplit(url).path
        return os.path.splitext(os.path.basename(named))[0]

    PART_NOUNS = ('piste', 'pistes')

    @property
    def derived_label(self) -> str:
        """Une piste séparée se nomme par son INSTRUMENT (`DerivedCardMixin.derived_label`) — le
        vocabulaire commun des instruments, celui du titre de ses partitions (`work_title`)."""
        if not self.derived_role:
            return ''
        from wama.common.utils.derived_cards import PART, role_kind, role_label
        from wama.common.utils.midi_score import instrument_label
        if role_kind(self.derived_role) != PART:       # extraite (ses bornes), variation (son modèle)
            return role_label(self.derived_role)
        return instrument_label(self.derived_role) or self.derived_role

    @property
    def work_title(self) -> str:
        """Le TITRE du morceau, celui qu'une partition de la card porte (2026-11-13, demande de
        Fabien : « la partition porte le numéro de la card, on aimerait le titre du morceau ») : le
        nom de l'entrée, sinon la consigne. Une PISTE séparée (`derived_from`) porte celui de son
        morceau et son instrument — son fichier, lui, est nommé par la séparation."""
        if self.derived_from_id:
            from wama.common.utils.midi_score import instrument_label
            base = self.derived_from.work_title if self.derived_from else ''
            part = instrument_label(self.derived_role) if self.derived_role else ''
            return ' — '.join(p for p in (base, part) if p)
        return self.input_stem() or ' '.join((self.prompt or '').split())[:80]

    @property
    def stem_tracks(self):
        """Ce que lit le MIXAGE en temps réel de la page d'édition (brique « Mixage », 2026-11-17,
        nommé par `Surface.context`) : l'original et ses pistes séparées servis, chacune avec le
        gain que la refusion lui donnerait — None sans pistes (`tasks.stem_tracks`)."""
        from .tasks import stem_tracks
        return stem_tracks(self)

    def get_model_label(self):
        from wama.composer.utils.model_choice import label_of
        return label_of(self.model)

    @cached_property
    def estimated_seconds(self) -> int:
        """Temps estimé (s) de ce que le ▶ de la card jouerait : la somme de ses process
        (`process_runs.launch_eta` — partition, rendu, sortie, chacun appris de ses runs réels),
        la même que la vue de progression ; l'heuristique statique du catalogue
        (`model_config.estimate_seconds`) quand rien n'est estimable (2026-10-05 : cette propriété
        recalculait le seul rendu, troisième copie de la règle)."""
        from wama.common.utils.model_keys import model_id
        from wama.composer.utils.model_choice import normalize
        from wama.composer.utils.model_config import estimate_seconds
        try:
            from wama.common.services.process_runs import launch_eta
            seconds = launch_eta(self)
            if seconds:
                return int(round(seconds))
        except Exception:
            pass
        return estimate_seconds(model_id(normalize(self.model)), self.duration)

    @property
    def estimated_display(self) -> str:
        """Le temps estimé en unités (« ~1 min 35 s ») — la brique commune (2026-11-19)."""
        from wama.common.utils.durations import format_elapsed
        said = format_elapsed(self.estimated_seconds)
        return f"~{said}" if said else ''


from wama.common.models import QueueOrderMixin, BatchMixin


class ComposerBatch(BatchMixin, QueueOrderMixin, ScopedVisibility):
    # ScopedVisibility AUSSI sur le batch : la file est bâtie à partir des batchs.
    objects = ScopedManager()

    """Container grouping one or more ComposerGeneration jobs."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='composer_batches')
    batch_file = models.FileField(
        max_length=500, upload_to=upload_to_user_input('composer'),
        blank=True, null=True,
        help_text='Fichier batch importé (null pour génération individuelle)',
    )
    total = models.IntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Batch #{self.id} — {self.total} items ({self.user})"


class ComposerBatchItem(models.Model):
    """Junction between a ComposerBatch and a ComposerGeneration."""

    batch = models.ForeignKey(ComposerBatch, on_delete=models.CASCADE, related_name='items')
    generation = models.OneToOneField(
        ComposerGeneration, on_delete=models.CASCADE, related_name='batch_item'
    )
    output_filename = models.CharField(max_length=255, blank=True)
    row_index = models.IntegerField(default=0)

    class Meta:
        ordering = ['row_index']
