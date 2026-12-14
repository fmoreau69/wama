"""
WAMA Avatarizer - Models
Génération de vidéos d'avatars animés synchronisés avec l'audio.
Pipeline : MuseTalk (lip sync) + CodeFormer (amélioration faciale optionnelle)
"""

from django.db import models
from django.contrib.auth import get_user_model
from django.core.validators import FileExtensionValidator
from wama.common.models import (QueueOrderMixin, BatchMixin, KeptOutputsMixin, NativeOutputsMixin,
                                ProcessingTimeMixin,
                                ScopedManager, ScopedVisibility, JOB_STATUS_CHOICES)
from wama.common.utils.media_paths import UploadToUserPath
from wama.common.tts.constants import (
    DEFAULT_TTS_MODEL, TTS_MODEL_CHOICES, LANGUAGE_CHOICES, VOICE_PRESET_CHOICES,
)
from wama.common.app_registry import VOICE_SAMPLE_EXTENSIONS

User = get_user_model()

#: Ce que l'AVATAR peut être — une photo (moteur MuseTalk) ou un avatar 3D riggé `.glb` (moteur
#: TalkingHead, 2026-09-30). UNE liste, lue par le champ ET par la vue de création (elle était
#: écrite deux fois). Le moteur se dérive de la nature du fichier (`workers.generate_avatar`).
AVATAR_FILE_EXTENSIONS = ['jpg', 'jpeg', 'png', 'webp', 'glb']

#: Les PORTS de l'avatar — la photo (MuseTalk) ou l'objet 3D riggé (TalkingHead), ceux que déclare
#: la fonction d'animation (`function_specs`, `avatarizer.animate`). Un job n'en a qu'UN à la fois :
#: l'avatar. Gardés dans la table commune des entrées depuis le 2026-11-25 (`port_fields`), l'ancienne
#: colonne `avatar_upload` n'étant plus lue qu'en repli, le temps que la migration la recopie.
AVATAR_PORTS = ('work_image', 'work_object3d')

#: Le PORT du TEXTE À DIRE — un CONTENU (`work_text`, décision de Fabien du 2026-11-26,
#: `INPUT_MODEL_MATCHING §6.13`), et non une consigne : saisi, il devient un `.txt` de la table commune
#: des entrées (`port_fields.store_typed_content`). `text_content` n'en est que le CACHE — ce que
#: lisent la voix, la card et la ⚙ ; le modifier par la ⚙ réécrit le fichier
#: (`port_fields.follow_typed_content`). Nommé UNE fois : la déclaration des ports (`apps.py`), le
#: process de la voix (`function_specs`) et le tirage du modèle d'animation (`workers`) le lisent ici.
TEXT_PORT = 'work_text'


def avatar_file(job):
    """Le FICHIER de l'avatar d'un job (photo ou objet 3D), lu par la forme « premier non vide » de
    la spec sur `AVATAR_PORTS` (un nom y est un port, lu au lecteur commun des entrées) — jamais une
    colonne nommée. None sans avatar de
    fichier (un avatar de galerie se lit par `avatar_gallery_url`). Une FONCTION, et non seulement
    une méthode : elle vaut pour tout `AvatarJob`, celui d'une jumelle compris (son modèle est une
    copie figée — l'outil de l'assistant, `tool_api`, les sert tous deux)."""
    from wama.common.utils.detail_registry import spec_value
    return spec_value(job, list(AVATAR_PORTS)) or None      # « premier non vide », nom = port


def set_avatar(job, received):
    """Pose l'AVATAR d'un job (déjà créé) : un `ReceivedInput` (téléversé ou désigné, depuis la
    card, un lot, l'assistant ou un avatar de la médiathèque), rangé sur le port que sa NATURE
    désigne, l'autre port vidé — un job n'a qu'un avatar, et le moteur se dérive de sa nature. La
    règle est celle du lecteur commun (`port_fields.store_by_nature` : rangement, provenance,
    libération de l'ancien fichier)."""
    from wama.common.utils.port_fields import store_by_nature
    store_by_nature(job, AVATAR_PORTS, received)


class AvatarJob(KeptOutputsMixin, ProcessingTimeMixin, NativeOutputsMixin, ScopedVisibility):
    """Représente une tâche de génération d'avatar animé (pipeline MuseTalk)."""

    WAMA_INGEST = {
        'source': 'source_url',
        'target': 'audio_input',
        'mode': 'audio',
    }

    #: Vocabulaire COMMUN (wama.common.models) — plus de copie par app.
    STATUS_CHOICES = JOB_STATUS_CHOICES
    MODE_CHOICES = [
        ('pipeline', 'Pipeline (texte → TTS → avatar)'),
        ('standalone', 'Standalone (audio uploadé)'),
    ]

    AVATAR_SOURCE_CHOICES = [
        ('gallery', 'Galerie partagée'),
        ('upload', 'Image uploadée'),
    ]

    QUALITY_MODE_CHOICES = [
        ('fast', 'Rapide (MuseTalk seul)'),
        ('quality', 'Qualité (MuseTalk + CodeFormer)'),
    ]

    # Choix TTS partagés — source : wama.common.tts.constants
    TTS_MODEL_CHOICES    = TTS_MODEL_CHOICES
    LANGUAGE_CHOICES     = LANGUAGE_CHOICES
    VOICE_PRESET_CHOICES = VOICE_PRESET_CHOICES

    # Informations de base
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='avatar_jobs')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Workflow
    mode = models.CharField(max_length=20, choices=MODE_CHOICES, default='pipeline')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    progress = models.IntegerField(default=0)
    task_id = models.CharField(max_length=255, blank=True)
    error_message = models.TextField(blank=True)

    # Pipeline : inputs TTS
    text_content = models.TextField(blank=True, help_text="Texte à synthétiser (mode Pipeline)")
    # Clé catalogue du moteur TTS — cf. `VoiceSynthesis.tts_model` (route F4b, 2026-09-01).
    # L'avatarizer EMPRUNTE le parc TTS sans en posséder aucun moteur : c'est précisément
    # pourquoi la requête d'options se fait par CAPACITÉ et non par `AIModel.source`.
    tts_model = models.CharField(
        max_length=128, default=DEFAULT_TTS_MODEL,
    )
    # La TEMPÉRATURE du moteur de voix (2026-10-21, `temperature_param`) — null = la sienne.
    tts_temperature = models.FloatField(null=True, blank=True,
                                        help_text="Température du moteur de voix ; vide = celle du moteur.")
    # Sa GRAINE et son TOP P (2026-10-22, `seed_param` / `top_p_param`) — null = un tirage neuf,
    # celui du moteur.
    tts_seed = models.IntegerField(null=True, blank=True,
                                   help_text="Graine du moteur de voix ; vide = un tirage neuf.")
    tts_top_p = models.FloatField(null=True, blank=True,
                                  help_text="Top P du moteur de voix ; vide = celui du moteur.")

    # Curseur de QUALITÉ du tirage « auto » — cf. `VoiceSynthesis.quality_intent` (même
    # échelle continue 0-100, mêmes positions nommées chez le sélecteur).
    quality_intent = models.IntegerField(
        default=50,
        help_text="Curseur rapide↔qualité du choix automatique (0-100)",
    )

    def get_tts_model_display(self) -> str:
        """Libellé du moteur — cf. `VoiceSynthesis.get_tts_model_display` pour le pourquoi."""
        from wama.common.tts.ui_meta import tts_engine_label
        return tts_engine_label(self.tts_model)
    language = models.CharField(max_length=10, choices=LANGUAGE_CHOICES, default='fr')
    # Sans `choices=` (décision Fabien, 2026-09-13) — même raison que `VoiceSynthesis.voice_preset` :
    # les valeurs vivantes (`ua_`, `sa_`, `cv_`) n'y sont pas ; la liste ne sert qu'aux libellés.
    voice_preset = models.CharField(max_length=50, default='default')

    def get_voice_preset_display(self):
        """Le libellé de la voix, par LA brique commune — `choices` ne le génère plus."""
        from wama.common.tts.voice_refs import describe_voice
        return describe_voice(self.voice_preset, self.user)

    # Standalone : audio uploadé (ou récupéré depuis source_url via ensure_local_input)
    source_url = models.CharField(max_length=1000, blank=True)
    audio_input = models.FileField(
        max_length=500, upload_to=UploadToUserPath('avatarizer', 'input'),
        blank=True, null=True,
        validators=[FileExtensionValidator(allowed_extensions=VOICE_SAMPLE_EXTENSIONS)],
    )

    # Image avatar
    avatar_source = models.CharField(max_length=20, choices=AVATAR_SOURCE_CHOICES, default='gallery')
    avatar_gallery_name = models.CharField(max_length=255, blank=True)
    avatar_upload = models.FileField(
        max_length=500, upload_to=UploadToUserPath('avatarizer', 'input'),
        blank=True, null=True,
        validators=[FileExtensionValidator(allowed_extensions=AVATAR_FILE_EXTENSIONS)],
    )

    @property
    def avatar_gallery_url(self):
        """URL de l'avatar de galerie, DEMANDÉE à la médiathèque (jamais composée).

        ⚠ `_avatar_card.html` écrivait `{{ media_url }}avatarizer/gallery/{{ … }}` à la main.
        Une URL composée dans un gabarit est un chemin de plus à changer le jour où le domicile
        bouge — et celui-là aurait été le dernier à pointer sur l'ancien dossier après le
        versement de la galerie en `SystemAsset` (2026-09-12). Rend `''` si l'avatar n'existe
        plus : le gabarit affiche alors son état vide au lieu d'une image brisée.
        """
        if self.avatar_source != 'gallery' or not self.avatar_gallery_name:
            return ''
        from wama.media_library.services import gallery_assets
        a = gallery_assets().filter(name=self.avatar_gallery_name).first()
        return a.file.url if (a and a.file) else ''

    @property
    def avatar_label(self):
        """Nom lisible de l'avatar : le nom de galerie, sinon celui du fichier (joint OU désigné).

        La card v4 désigne les avatars de la médiathèque par leur FICHIER (2026-09-29) : afficher
        « Photo importée » pour un avatar système pointé aurait été faux. Lu par la card et par le
        tri de la file (`views._batch_display_name`)."""
        if self.avatar_gallery_name:
            return self.avatar_gallery_name
        avatar = self.avatar_file
        if avatar:
            return avatar.name.rsplit('/', 1)[-1]
        return ''

    @property
    def avatar_file(self):
        """Le fichier de l'avatar — `avatar_file(job)`, la fonction du module."""
        return avatar_file(self)

    def set_avatar(self, received):
        """Pose l'avatar — `set_avatar(job, received)`, la fonction du module."""
        set_avatar(self, received)

    # MODÈLE D'ANIMATION (2026-10-03) — « auto » ou la CLÉ de catalogue d'un modèle `lip-sync`
    # (`avatarizer:musetalk-v1.5`… — clés entières depuis la route F4b ⑤, 2026-10-07, migration
    # 0022 ; un identifiant nu est normalisé par `save`). Jusque-là le job ne portait AUCUN choix : le worker
    # tirait toujours d'après la nature de l'avatar, et l'utilisateur ne voyait que « MuseTalk »
    # (question de Fabien : « on a ajouté des modèles, mais je ne peux utiliser que MuseTalk »).
    # « auto » reste le défaut et garde ce comportement ; un modèle NOMMÉ doit accepter l'avatar
    # fourni, sinon le lancement le refuse avec sa raison. Sans `choices=` : les options sont
    # celles du CATALOGUE (`params.py`, `options_source='catalog'`).
    # `db_default` : la colonne est créée AVANT ce champ (migration 0020 appliquée d'abord).
    animation_model = models.CharField(
        max_length=128, default='auto', db_default='auto',
        verbose_name="Modèle d'animation",
    )

    # Paramètres pipeline MuseTalk
    # DÉRIVÉ de use_enhancer depuis 2026-08-03 (l'UI n'expose plus de mode) —
    # conservé pour les clés ETA (avatarizer:<mode>) et les données existantes.
    quality_mode = models.CharField(
        max_length=20, choices=QUALITY_MODE_CHOICES, default='fast',
        help_text="Rapide (MuseTalk) ou Qualité (MuseTalk + CodeFormer)"
    )
    use_enhancer = models.BooleanField(
        default=False,
        help_text="Amélioration faciale CodeFormer (mode Qualité uniquement)"
    )
    # Le MODÈLE de cette amélioration (2026-12-14, `ROUTE §10.6` 5.5) : une clé de catalogue de la
    # tâche `face-restoration`, ou « auto » — le tirage commun. Le process nommait CodeFormer en dur.
    # `db_default` : la colonne est créée AVANT ce champ (migration 0031 appliquée d'abord).
    face_model = models.CharField(max_length=200, blank=True, default='auto', db_default='auto',
                                  help_text="Clé de catalogue du modèle d'amélioration faciale, "
                                            "ou « auto ».")
    bbox_shift = models.IntegerField(
        default=0,
        help_text="Décalage détection visage (-10 à +10, 0 = auto)"
    )

    # Format et qualité de SORTIE (2026-10-28, D5) — les réglages communs de toute app qui rend un
    # fichier (`output_formats.output_format_params`), appliqués après le visage au process de
    # sortie. `db_default` : le code en service insère sans ces colonnes jusqu'à sa relance.
    output_format = models.CharField(max_length=20, default='original', db_default='original')
    output_quality = models.CharField(max_length=20, default='balanced', db_default='balanced')

    # Résultat
    output_video = models.FileField(
        max_length=500, upload_to=UploadToUserPath('avatarizer', 'output'),
        blank=True, null=True,
    )
    duration_seconds = models.FloatField(null=True, blank=True)

    objects = ScopedManager()

    @property
    def chips(self):
        """Chips méta de la card (brique card_chips), dérivées du schéma de params.
        Imports paresseux : params.py importe ce module (derive_from_model)."""
        from wama.common.utils.card_chips import chips_for
        from wama.avatarizer.params import PARAMS_JSON
        return chips_for(self, PARAMS_JSON)

    class Meta:
        verbose_name = "Job d'avatar"
        verbose_name_plural = "Jobs d'avatars"
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'status']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f"AvatarJob #{self.id} - {self.user.username} - {self.get_mode_display()} - {self.status}"

    def save(self, *args, **kwargs):
        # Valeur de modèle = CLÉ DE CATALOGUE (route F4b ⑤, 2026-10-07 — patron de l'enhancer).
        # Normalisée ICI, point de passage de TOUS les écrivains (création, modale, lot, assistant,
        # duplication) : un identifiant nu (`musetalk-v1.5`) est lu dans l'espace de l'avatarizer.
        from wama.common.utils.model_keys import catalog_key
        self.animation_model = catalog_key(self.animation_model, 'avatarizer')
        super().save(*args, **kwargs)

    @property
    def gear_data(self):
        """data-* du bouton ⚙ (reflet dans le volet inspecteur + préremplissage modale JS) —
        brique COMMUNE card_gear dérivée du schéma (remplace les attrs à la main, 18/08)."""
        from wama.common.utils.card_gear import gear_data
        from .params import PARAMS
        return gear_data(self, PARAMS)

    @property
    def video_filename(self):
        if self.output_video:
            return self.output_video.name.split('/')[-1]
        return "N/A"


class BatchAvatarJob(BatchMixin, QueueOrderMixin, ScopedVisibility):
    """Conteneur d'un lot de jobs d'avatar (import par fichier batch)."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='batch_avatar_jobs')
    created_at = models.DateTimeField(auto_now_add=True)
    batch_file = models.FileField(
        max_length=500, upload_to=UploadToUserPath('avatarizer', 'input/batch'),
        blank=True, null=True,
    )
    total = models.IntegerField(default=0)

    objects = ScopedManager()

    class Meta:
        verbose_name = "Lot de jobs d'avatars"
        verbose_name_plural = "Lots de jobs d'avatars"
        ordering = ['-created_at']

    def __str__(self):
        return f"BatchAvatarJob #{self.id} — {self.user.username} ({self.total} items)"


class BatchAvatarJobItem(models.Model):
    """Lien entre un lot et un AvatarJob (préserve l'ordre des lignes)."""

    batch = models.ForeignKey(BatchAvatarJob, on_delete=models.CASCADE, related_name='items')
    job = models.OneToOneField(
        AvatarJob, on_delete=models.CASCADE,
        related_name='batch_item', null=True, blank=True,
    )
    row_index = models.IntegerField(default=0)

    class Meta:
        ordering = ['row_index']

    def __str__(self):
        return f"BatchAvatarJobItem(batch={self.batch_id}, job={self.job_id}, row={self.row_index})"
