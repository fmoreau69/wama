from functools import cached_property

from django.db import models
from django.contrib.auth.models import User
from wama.common.utils.media_paths import upload_to_user_input, upload_to_user_output
from wama.common.utils.model_keys import auto_default, off_default
from wama.common.models import (JOB_STATUS_CHOICES, DerivedCardMixin, KeptOutputsMixin, ProcessingTimeMixin,
                                ScopedManager, ScopedVisibility)
from wama.common.backends.pyannote_diarizer import (
    DEFAULT_MODEL as DEFAULT_DIARIZATION_MODEL, pipeline_choices,
)
from wama.common.manifests.builtin.dataset import fidelity_choices, usage_choices
from wama.common.tts.constants import LANGUAGE_CHOICES


# `DerivedCardMixin` (2026-12-21, `WAMA_QUALITE §10.12.1`, marche 7 de l'ordonnanceur de lot) : les
# VARIATIONS d'une transcription (le même audio, un autre modèle) naissent au lancement sous leur card
# source, dans leur lot rangé sous elle (`derived_cards`) — la décision COMMUNE de l'imbrication des
# lots (Fabien, 2026-12-09) ; un segment extrait devient aussi une card fille, comme au composer.
class Transcript(DerivedCardMixin, KeptOutputsMixin, ProcessingTimeMixin, ScopedVisibility):
    # Ingest média déclaratif commun (common/utils/source_ingest.ensure_local_input) :
    # une URL/chemin dans source_url est téléchargée vers audio. mode 'audio' =
    # plateformes média → extraction audio (yt-dlp) / sinon → download direct.
    # (stopgap avant facette manifeste F5)
    # Card de transcription — partageable en lecture seule (PROFILES_PERMISSIONS §7).
    objects = ScopedManager()

    WAMA_INGEST = {
        'source': 'source_url', 'target': 'audio', 'mode': 'audio',
        'title_field': 'title', 'duration_field': 'duration_seconds',
        'derive': 'wama.transcriber.workers._ingested_audio',
    }

    #: Champs LOURDS que la FILE n'affiche pas — différés par la brique commune
    #: (`batch_common.build_batches_list`). Mesuré le 2026-10-02 sur 23 cards : 0,405 s pour les
    #: lire avec les segments (3,8 Mo + 1,4 Mo compressés en base), 0,005 s sans. L'éditeur, le
    #: détail et les téléchargements chargent la card seule, entière ; un accès ici les relit.
    QUEUE_DEFERRED_FIELDS = ('segments_json', 'corrected_segments_json')

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='transcripts')
    audio = models.FileField(max_length=500, upload_to=upload_to_user_input('transcriber'))
    created_at = models.DateTimeField(auto_now_add=True)

    # Options
    # PLUSIEURS VALEURS d'un réglage de pré-traitement (2026-12-26, `WAMA_QUALITE §10.12.1`, voie 1
    # décidée par Fabien : dans la colonne du réglage, sur la ligne de la card, comme `backend` le
    # 21/12) : cette colonne et quatre autres (`denoise_model`, `level_speech`, `vad_mode`,
    # `language_mode`) gardent une LISTE à la place de la valeur — « avec et sans » = `[true, false]`
    # —, dont chaque combinaison devient au lancement une VARIATION de la card. Une valeur unique y
    # reste ce qu'elle était (`true`, `"auto"`), lue comme avant. Migration 0043 (`to_jsonb`).
    # `off_default` : faux, par une fonction nommée — Django n'admet pas de valeur partagée pour
    # une colonne JSON (`fields.E010`), et le manifeste de l'app n'admet pas `bool`.
    preprocess_audio = models.JSONField(default=off_default, blank=True)
    # Le MODÈLE de ce débruitage (2026-12-14, `ROUTE §10.6` 5.5) : une clé de catalogue de la tâche
    # `audio-enhance`, ou « auto » — le tirage commun, DeepFilterNet d'abord (mesuré). Le process le
    # nommait en dur. `db_default` : le code en service insère sans cette colonne.
    language_model = models.CharField(
        max_length=200, blank=True, default='auto', db_default='auto',
        help_text="Modèle qui écoute les langues parlées (tâche « language-identification ») — "
                  "« auto » = tiré parmi les installés (2026-12-14, ROUTE §10.6 5.5). `db_default` : "
                  "la colonne est créée AVANT ce champ (migration 0039 appliquée d'abord).")
    denoise_model = models.JSONField(default=auto_default, blank=True,
                                     help_text="Clé de catalogue du modèle de débruitage, ou « auto » "
                                               "— ou une liste : plusieurs modèles comparés.")
    # Nivellement de la parole (`common/utils/speech_leveling.py`), EN PREMIER — et imposé quand
    # le débruitage est demandé (banc du 2026-10-01, `ProcessSpec.required_by_steps` du process
    # `level`). Optionnel, coupé par défaut.
    level_speech = models.JSONField(default=off_default, blank=True)
    # Sorties des process `level` et `denoise` (préparation de l'audio, 2026-10-21) : l'audio
    # nivelé, puis débruité, que la transcription et les locuteurs ÉCOUTENT — gardés comme toute
    # sortie de process (sans eux, la ligne de la préparation n'aurait plus rien à reprendre),
    # écoutables dans l'aperçu et la page de correction.
    leveled_audio = models.FileField(max_length=500, upload_to=upload_to_user_output('transcriber'),
                                     blank=True, null=True)
    denoised_audio = models.FileField(max_length=500, upload_to=upload_to_user_output('transcriber'),
                                      blank=True, null=True)
    # La transcription et les locuteurs écoutent-ils cet audio préparé ? Décoché, il reste
    # ÉCOUTABLE (aperçu, page de correction — l'intelligibilité pour la correction humaine) et ils
    # écoutent l'original (`ProcessSpec.upstream_switch`, 2026-10-22, demande de Fabien).
    use_prepared_audio = models.BooleanField(default=True, db_default=True)

    # MODÈLE de transcription — CLÉ DE CATALOGUE entière depuis le 2026-09-30 (route F4b ⑦) :
    # `transcriber:qwen3-asr-1.7b`, `albert:whisper-large-v3`, `huggingface:org/nom` — la valeur même
    # que sert le select. `auto` = tirage au lancement. Le nom du champ reste (frontière des
    # DONNÉES : tool_api, fichiers de lot, réglages de volet le lisent). 128 : une clé de dépôt HF
    # dépasse 32 (`huggingface:linagora/linto_stt_fr_fastconformer_pc` = 51).
    # PLUSIEURS VALEURS (2026-12-21, `WAMA_QUALITE §10.12.1`, décision de Fabien du 2026-12-09 nuit,
    # Q2 : « au même endroit que la valeur unique, encapsulées ») : une LISTE de clés à la place de
    # la clé — `["auto"]` = l'auto à plusieurs modèles — dont chaque valeur devient au lancement une
    # VARIATION de la card. D'où le JSON (choix « a » de Fabien, 2026-12-21) ; une valeur unique y
    # reste un texte (`"auto"`, une clé), lue comme avant. Migration 0042 (`to_jsonb`).
    backend = models.JSONField(default=auto_default, blank=True,
                               help_text="Clé de catalogue du modèle, ou « auto » (tirage au lancement) "
                                         "— ou une liste : plusieurs modèles comparés")
    # Curseur rapide/qualité de la CARD (2026-12-10, demande de Fabien : réglé au volet d'une card ou
    # d'un lot, il était perdu au rechargement — le volet l'envoyait à la card, qui n'avait pas de
    # colonne pour le garder). Vide = le réglage d'app de l'utilisateur, puis équilibré
    # (`auto_model.quality_intent_of`) ; comme les huit autres apps qui tirent « auto ».
    quality_intent = models.IntegerField(null=True, blank=True,
                                         help_text="Curseur rapide/qualité 0-100 du tirage auto")
    # L'USAGE de l'enregistrement (2026-12-19, `WAMA_QUALITE §10.13` M5 marche 2) — réunion,
    # entretien, conférence… : le tirage « auto » classe sur la mesure WAMA des jeux qui le servent
    # (`params.py`, `options_resolution.usage` du select), à défaut sur toute la mesure. Les choix
    # sont les usages déclarés (`manifests.builtin.dataset.usage_choices`), jamais recopiés ici.
    # `db_default` : le code en service avant le redémarrage insère sans elle.
    usage = models.CharField(max_length=16, choices=usage_choices, default='auto', db_default='auto')
    # La FIDÉLITÉ attendue (2026-12-28, décision de Fabien) — verbatim ou cohérence, « selon l'usage » par
    # défaut (`dataset.fidelity_of`) : quel taux d'erreur se met en avant, quels petits écarts se montrent
    # à la correction. Ne change ni le modèle ni le résultat : rien ne se périme.
    fidelity = models.CharField(max_length=16, choices=fidelity_choices, default='auto', db_default='auto')

    # VibeVoice-specific options
    hotwords = models.TextField(blank=True, default='')  # Domain-specific terms
    # Texte ÉDITÉ plutôt que verbatim (2026-11-17, décision de Fabien : « mode propre en réglage du
    # transcriber ») — sans répétitions ni mots de remplissage, pour le modèle qui le sait
    # (capacité `supports_clean_mode`, Fluid Speech) ; grisé pour les autres. `db_default` : le
    # code en service avant le redémarrage insère sans lui.
    clean_mode = models.BooleanField(default=False, db_default=False)
    enable_diarization = models.BooleanField(default=True)
    # Pipeline de diarisation (2026-09-30) : pyannote 3.1 ou son successeur community-1. Les
    # choix viennent du diariseur (`pipeline_choices`), jamais recopiés ici. Sans effet quand le
    # moteur diarise lui-même (VibeVoice) — `workers.py` Step 4b.
    diarization_model = models.CharField(max_length=64, choices=pipeline_choices,
                                         default=DEFAULT_DIARIZATION_MODEL,
                                         db_default=DEFAULT_DIARIZATION_MODEL)
    # Filtre de parole (VAD Silero de faster-whisper) : il saute les silences, mais rejette aussi
    # la parole LOINTAINE — mesuré le 2026-09-25 : il ne gardait que 17-58 % d'un entretien en
    # champ lointain dont 66-79 % était actif, et Whisper y rendait 113 mots au lieu de 411.
    # « auto » compare le VAD à l'énergie du signal avant de transcrire (`speech_activity`).
    VAD_MODE_CHOICES = [('auto', 'Auto'), ('on', 'Actif'), ('off', 'Désactivé')]
    vad_mode = models.JSONField(choices=VAD_MODE_CHOICES, default=auto_default, blank=True)
    # Langues parlées (2026-09-29) : un audio peut changer de langue. « auto » écoute des fenêtres
    # réparties sur tout l'audio avant de transcrire (`spoken_language.probe_languages`) ;
    # « single » fixe UNE langue ; « multi » la redécide passage par passage.
    LANGUAGE_MODE_CHOICES = [('auto', 'Auto'), ('single', 'Une seule'), ('multi', 'Plusieurs')]
    language_mode = models.JSONField(choices=LANGUAGE_MODE_CHOICES, default=auto_default, blank=True)

    # Advanced parameters (optional)
    temperature = models.FloatField(default=0.0)
    max_tokens = models.IntegerField(default=32768)

    # Processing state
    task_id = models.CharField(max_length=255, blank=True, default='')
    # Statut canonique WAMA (contrat F5) — vocabulaire déclaré, plus un commentaire
    #: Vocabulaire COMMUN (wama.common.models) — plus de copie par app.
    STATUS_CHOICES = JOB_STATUS_CHOICES
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='PENDING')
    error_message = models.TextField(blank=True, default='')  # persisté au FAILURE (worker)
    progress = models.IntegerField(default=0)
    properties = models.CharField(max_length=128, blank=True, default='')
    duration_seconds = models.FloatField(default=0)
    duration_display = models.CharField(max_length=16, blank=True, default='')

    # URL source for batch import (file downloaded at task start if audio is empty)
    source_url = models.CharField(max_length=2000, blank=True, default='')

    # Result
    language = models.CharField(max_length=16, blank=True, default='')
    text = models.TextField(blank=True, default='')

    # Structured result backup (JSON)
    segments_json = models.JSONField(null=True, blank=True)

    # Backend used for transcription (filled after processing)
    used_backend = models.CharField(max_length=32, blank=True, default='')
    # Clé CATALOGUE du modèle qui a produit le résultat (`transcriber:qwen3-asr-1.7b`), posée par
    # le worker AVANT de décharger le moteur (`TranscriberBackendManager.catalogue_key_for`).
    # `used_backend` nomme le MOTEUR, qui ne distingue pas les variantes d'un même moteur : c'est
    # ce champ que lisent l'évaluation et les signaux d'exécution pour attribuer une mesure.
    model_key = models.CharField(max_length=128, blank=True, default='')

    # Port `reference_result` (capacité `has_reference_result`) : la transcription ATTENDUE,
    # produite ailleurs — la sortie ASR lui est comparée (`common/services/result_evaluation`).
    # Posée par le geste commun (card ou lot), jamais lue par le moteur.
    reference_result = models.FileField(max_length=500, upload_to=upload_to_user_input('transcriber'),
                                        blank=True, null=True)
    # Port `work_result` (capacité `has_result_import`) : une transcription produite AILLEURS qui
    # TIENT LIEU de transcription (`workers.import_existing_result`) — ▶ la ré-importe, sans ASR.
    work_result = models.FileField(max_length=500, upload_to=upload_to_user_input('transcriber'),
                                   blank=True, null=True)

    # Optional LLM summary (generated after transcription if requested)
    generate_summary = models.BooleanField(default=False)
    summary_type = models.CharField(
        max_length=16,
        choices=[('structured', 'Résumé structuré'), ('meeting', 'Compte-rendu de réunion')],
        default='structured',
    )
    summary = models.TextField(blank=True, default='')
    key_points = models.JSONField(null=True, blank=True)
    action_items = models.JSONField(null=True, blank=True)

    # Optional coherence check (score + notes + LLM-proposed correction)
    verify_coherence = models.BooleanField(default=False)
    # La relecture peut-elle PROPOSER une autre formulation ? Non par défaut : un entretien est un
    # verbatim, l'IA y signale seulement les passages douteux (décision de Fabien, 2026-12-04 ;
    # TRANSCRIBER_CORRECTION §8.4). `db_default` : le code en service n'écrit pas cette colonne.
    coherence_rewording = models.BooleanField(default=False, db_default=False)
    coherence_score = models.IntegerField(null=True, blank=True)
    coherence_notes = models.TextField(blank=True, default='')
    coherence_suggestion = models.TextField(blank=True, default='')
    # Le modèle de LANGAGE du résumé et de la cohérence (2026-12-12, décision de Fabien) : une clé de
    # catalogue — locale ou distante, celles que le compte ouvre — ou « auto » (le tirage pour le
    # compte, sinon le modèle local par défaut), comme au Reader et au Describer. Jusque-là, rien
    # sur la card ne disait le modèle que ces deux process tiraient. `db_default` : le code en
    # service insère sans cette colonne.
    llm_model = models.CharField(max_length=200, blank=True, default='auto', db_default='auto',
                                 help_text="Clé de catalogue du modèle de langage, ou « auto ».")

    # La TRADUCTION, étape optionnelle (2026-12-31, décision de Fabien : une transcription dans sa propre
    # langue quand l'audio en parle une autre) : le texte entendu reste le résultat de la card, celui-ci
    # est à côté. Le process commun `translation_process` ; `db_default` : le code en service insère sans.
    translate_transcript = models.BooleanField(default=False, db_default=False)
    output_language = models.CharField(max_length=16, choices=LANGUAGE_CHOICES, default='fr', db_default='fr')
    translation_model = models.CharField(max_length=200, blank=True, default='auto', db_default='auto',
                                         help_text="Clé de catalogue du modèle qui traduit, ou « auto ».")
    translated_text = models.TextField(blank=True, default='', db_default='')

    # Couche de correction manuelle (éditeur /edit/<id>/) — la sortie ASR
    # (segments_json) reste IMMUABLE ; la version corrigée est stockée à part.
    # Voir TRANSCRIBER_CORRECTION.md.
    corrected_segments_json = models.JSONField(null=True, blank=True)
    correction_status = models.CharField(max_length=16, default='none')  # none/draft/done

    # Avant-propos éditable (apparaît en tête du document de sortie)
    title = models.CharField(max_length=300, blank=True, default='')
    meeting_date = models.DateField(null=True, blank=True)

    # Renommage des locuteurs : {"SPEAKER_00": "Fabien Moreau", ...} — appliqué à
    # l'affichage et à l'export sans toucher les segments bruts (réversible).
    speaker_map = models.JSONField(null=True, blank=True)

    # La VERSION écoutée de l'audio à la correction : {"audio": "level"} — le process dont la
    # sortie se lit (`Surface.sources_setting`, 2026-10-22) ; rien noté = l'original. Gardée sur la
    # card : elle suit la card, pas le navigateur.
    listened_sources = models.JSONField(null=True, blank=True)

    # ⚠ PLUS LU NI ÉCRIT depuis le 2026-10-21 : les pics fins de l'onde sont un service COMMUN
    # (`common/utils/waveform.dense_peaks`, état par marque de cache, fichier au dossier caché).
    # Champ gardé en attendant la décision de la migration qui le retire (REMOVAL_LEDGER R165).
    waveform_status = models.CharField(max_length=16, default='none')

    # Durée réelle du traitement (s) — affichée à la place de l'ETA une fois terminé.
    # Horodatage de fin de traitement (affiché sur la card une fois terminé).
    finished_at = models.DateTimeField(null=True, blank=True)

    # Issu d'une transcription temps réel (bouton Speak) : audio enregistré au micro,
    # texte live comme résultat provisoire (re-transcriptible via le pipeline complet).
    is_realtime = models.BooleanField(default=False)

    def __str__(self):
        return f"Transcript {self.id} ({self.user.username})"

    def save(self, *args, **kwargs):
        # Valeur de modèle = CLÉ DE CATALOGUE (route F4b ⑦, 2026-09-30). Normalisée ICI, point de
        # passage de TOUS les écrivains (volet, modale, assistant `add_to_transcriber`, fichiers de
        # lot, duplication) : un ancien nom de moteur ou un identifiant nu posté par une surface
        # d'avant devient sa clé (`catalogue_value`). `auto` et le vide restent.
        # PLUSIEURS valeurs (2026-12-21, `WAMA_QUALITE §10.12.1`) : chacune normalisée.
        from wama.common.utils.auto_model import several_values
        from .backends.manager import catalogue_value
        many = several_values(self.backend)
        self.backend = ([catalogue_value(v) for v in many] if many is not None
                        else catalogue_value(self.backend))
        super().save(*args, **kwargs)

    @property
    def filename(self):
        import os
        return os.path.basename(self.audio.name)

    @property
    def has_segments(self) -> bool:
        """Check if transcript has segments with diarization."""
        return self.segments.exists()

    @cached_property
    def speaker_count(self) -> int:
        """Nombre de locuteurs identifiés (exclut les segments sans locuteur attribué).

        Retenu sur l'instance (2026-10-13) : la card le lit deux fois (`_transcript_card.html`),
        soit deux requêtes par card de la file. Chaque rendu de card (page, rafraîchissement) lit
        une instance neuve, donc un compte à jour."""
        if getattr(self, 'version_shown', None):       # une version porte ses lignes, pas la base
            return len({row.speaker_id for row in self.segments.all() if row.speaker_id})
        return self.segments.exclude(speaker_id='').values('speaker_id').distinct().count()

    @property
    def gear_data(self):
        """data-* du bouton ⚙ — brique COMMUNE `card_gear`, dérivée du schéma (2026-08-19).

        Le gabarit de card écrivait ces attributs À LA MAIN (9 lignes) : le portage du 18/08
        avait sauté transcriber et anonymizer, et rien ne le signalait avant que la jonction
        mécanismes↔grille ne le mesure. Conséquence concrète du hardcode : `temperature` et
        `max_tokens` ont été RETIRÉS du schéma (params.py : « ASR = reproductibilité »), mais
        la card continuait de les émettre — un attribut ne peut pas suivre un schéma qu'il ne
        lit pas.

        `extra` conserve ces deux-là À L'IDENTIQUE : `index.js:551-552` les lit encore
        (`parseFloat(btn.dataset.temperature)`, `parseInt(btn.dataset.maxTokens)`). Le DOM
        produit est donc inchangé — seuls les 7 params réels suivent désormais le schéma.
        """
        from wama.common.utils.card_gear import gear_data
        from .params import PARAMS
        return gear_data(self, PARAMS,
                         extra={'temperature': self.temperature,
                                'max_tokens': self.max_tokens})


class TranscriptSegment(models.Model):
    """
    A segment of transcription with speaker identification and timestamps.

    Used primarily for VibeVoice ASR output which provides:
    - Speaker diarization (who is speaking)
    - Precise timestamps (when)
    - Segmented text (what)
    """
    transcript = models.ForeignKey(
        Transcript,
        on_delete=models.CASCADE,
        related_name='segments'
    )

    # Speaker identification
    speaker_id = models.CharField(max_length=50, blank=True, default='')  # e.g., "Speaker_1"

    # Timestamps (in seconds)
    start_time = models.FloatField(default=0)
    end_time = models.FloatField(default=0)

    # Content
    text = models.TextField(default='')

    # Optional confidence score
    confidence = models.FloatField(null=True, blank=True)

    # Order for sorting
    order = models.IntegerField(default=0)

    class Meta:
        ordering = ['order', 'start_time']

    def __str__(self):
        speaker = self.speaker_id or 'Unknown'
        return f"[{speaker}] {self.start_time:.1f}s: {self.text[:50]}..."

    @property
    def duration(self) -> float:
        """Get segment duration in seconds."""
        return max(0, self.end_time - self.start_time)

    def format_time_range(self) -> str:
        """« 0:05.120 - 0:07.450 » : l'horloge commune à la milliseconde (`durations.format_clock`,
        2026-11-19 — elle était réécrite ici, minutes sur deux chiffres)."""
        from wama.common.utils.durations import format_clock
        return f"{format_clock(self.start_time, 3)} - {format_clock(self.end_time, 3)}"


from wama.common.models import QueueOrderMixin, BatchMixin


class BatchTranscript(BatchMixin, QueueOrderMixin, ScopedVisibility):
    """Groupe de transcriptions créé depuis un fichier batch.

    **Unité de partage de la file** — lecture seule pour le destinataire.
    """

    objects = ScopedManager()

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='batch_transcripts')
    created_at = models.DateTimeField(auto_now_add=True)
    batch_file = models.FileField(
        max_length=500, upload_to=upload_to_user_input('transcriber'),
        blank=True, null=True,
    )
    total = models.IntegerField(default=0)

    class Meta:
        verbose_name = "Batch de transcriptions"
        verbose_name_plural = "Batchs de transcriptions"
        ordering = ['-created_at']

    def __str__(self):
        return f"Batch #{self.id} — {self.user.username} ({self.total} items)"


class BatchTranscriptItem(models.Model):
    """Item d'un batch de transcriptions."""
    batch = models.ForeignKey(BatchTranscript, on_delete=models.CASCADE, related_name='items')
    transcript = models.OneToOneField(
        Transcript, on_delete=models.CASCADE,
        related_name='batch_item', null=True, blank=True,
    )
    row_index = models.IntegerField(default=0)

    class Meta:
        ordering = ['row_index']

    def __str__(self):
        return f"BatchTranscriptItem #{self.id} — batch {self.batch_id}"
