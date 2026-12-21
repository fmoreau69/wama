from __future__ import unicode_literals
from django.db import models
from django.contrib.auth.models import User
from django.template.defaulttags import register

from wama.settings import BASE_DIR, AI_MODELS_DIR
from wama.common.models import (JOB_STATUS_CHOICES, DerivedCardMixin, KeptOutputsMixin, NativeOutputsMixin,
                                ProcessingTimeMixin, ScopedManager, ScopedVisibility)
from wama.common.utils.media_paths import upload_to_user_input, upload_to_user_output
from wama.common.utils.detections import DETECTION_FLOOR, render_mode_choices
import os

# Model path - now points to centralized AI-models directory
MODEL_PATH = os.path.join(AI_MODELS_DIR, "anonymizer", "models--ultralytics--yolo", "detect", "yolo11s.pt")

# Optional: utility for splitting templates
@register.filter(name='split')
def split(value, key):
    return value.split(key)

@register.filter
def get_value(dictionary, key):
    return dictionary.get(key)

def default_classes2blur():
    return ["face"]


#: Ce qu'une card neuve décrit : les cibles que l'anonymizer propose d'office, pré-cochées dans la
#: palette (`app_metadata.default_prompt`, 2026-11-24). Une constante calculée à l'import : un
#: défaut CALCULÉ n'atteindrait pas le schéma (`param_schema` rend `None` pour un callable).
from wama.common.utils.app_metadata import default_prompt  # noqa: E402
DEFAULT_DESCRIPTION = default_prompt('anonymizer', 'sam3_prompt')


class Media(DerivedCardMixin, KeptOutputsMixin, ProcessingTimeMixin, NativeOutputsMixin, ScopedVisibility):
    # Partage F7 (PROFILES_PERMISSIONS §7.4bis) : lectures via visible_to()/visible_or_404,
    # mutations inchangées (filtrées par user) → lecture seule par construction.
    # Les VARIATIONS d'un média (le même fichier, un autre détecteur) naissent au lancement sous leur
    # card source (2026-12-21, `WAMA_QUALITE §10.12.1`, plan d'essais porté comme au Transcriber :
    # « Ok pour les étapes (a) et (b) ») — d'où `DerivedCardMixin` (migration 0055, additive).
    objects = ScopedManager()

    # Ingest commun (source_ingest.ensure_local_input, dès la création) : télécharge
    # source_url vers le FileField ; `derive` relève les métadonnées du fichier reçu.
    WAMA_INGEST = {'source': 'source_url', 'target': 'file', 'mode': 'media',
                   'derive': 'wama.anonymizer.tasks._ingested_metadata'}

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="media")
    title = models.CharField(max_length=255, blank=True)
    file = models.FileField(max_length=500, upload_to=upload_to_user_input('anonymizer'))
    file_ext = models.CharField(max_length=255)
    # La NATURE du fichier, qui désigne aussi le DOMAINE de l'élément (`app_modes.element_domain`,
    # par la spec de détail) : un document appartient au domaine `document` (2026-11-02).
    media_type = models.CharField(max_length=10, choices=[('video', 'Vidéo'), ('image', 'Image'), ('audio', 'Audio'),
                                                          ('document', 'Document')], default='video')
    uploaded_at = models.DateTimeField(auto_now_add=True)

    # Statut canonique WAMA (audit 2026-07-11) — remplace le booléen `processed` (hors norme
    # la plus profonde de la grille). `processed` survit en PROPERTY dérivée pour les lecteurs
    # (templates/JS) ; les écritures et les filtres SQL passent par `status`.
    #: Vocabulaire COMMUN (wama.common.models) — plus de copie par app.
    STATUS_CHOICES = JOB_STATUS_CHOICES
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    task_id = models.CharField(max_length=255, blank=True, default='')
    error_message = models.TextField(blank=True, default='')
    # La sortie floutée — un FICHIER DE LA CARD, comme dans toutes les autres apps (2026-09-27).
    # Elle était un TEXTE (chemin relatif posé au SUCCESS, 2026-07-13), et la plupart des
    # lecteurs l'ignoraient pour RECALCULER le chemin depuis le nom de l'ENTRÉE : des cards
    # dupliquées (entrée partagée) écrivaient et lisaient donc le même fichier. Devenue champ
    # fichier, elle est servie, zippée, dupliquée (vidée) et supprimée (partage jugé) par les
    # briques communes. Même colonne (varchar 500) : aucune écriture en base à la migration.
    output_file = models.FileField(upload_to=upload_to_user_output('anonymizer'), max_length=500,
                                   blank=True, default='')
    # Les DÉTECTIONS du média (document `detections`, `common/utils/detections.py`) — la sortie du
    # process « Détection », que le process « Floutage » relit (2026-10-04, décision de Fabien :
    # détection et floutage séparés). Un fichier de la card comme la sortie : servi, vidé à la
    # duplication, libéré au retrait. `db_default` : le code d'AVANT le rechargement crée des
    # médias sans connaître ce champ — sans défaut côté base, l'insertion échouerait sur NOT NULL
    # (même précaution que `target_mode`).
    detections_file = models.FileField(upload_to=upload_to_user_output('anonymizer'),
                                       max_length=500, blank=True, default='', db_default='')
    # Les CORRECTIONS humaines de ces détections (2026-10-10, chantier SURFACES, décision de
    # Fabien : une couche À PART) — ajouts et retraits, réappliqués à chaque floutage
    # (`detections.apply_corrections`) : une détection relancée ne les efface pas, et ils sont
    # la vérité terrain du banc. Surveillé par le Floutage : corriger le périme.
    detection_corrections = models.JSONField(blank=True, default=dict, db_default={})
    # Ce qu'on NE floute PAS parmi ce que la détection a trouvé (2026-11-19, Fabien : « ne relancer
    # que l'étape de floutage en sélectionnant ce que l'on veut flouter ») — les libellés DÉCOCHÉS
    # de « Ce qu'on floute » (`Param.stores_unchecked`) : vide = tout ce qui est détecté est flouté,
    # et un objet qu'une détection relancée trouve en plus l'est aussi. Le changer ne périme que le
    # floutage (`stales`). `db_default` : le code d'avant le rechargement crée des médias sans lui.
    blur_skip_labels = models.JSONField(blank=True, default=list, db_default=[])
    # Le SEUIL de floutage PROPRE à une classe (2026-11-25, `ROADMAP §17quater`, décision de
    # Fabien : « pour les visages et les plaques un seuil commun n'est pas idéal ») —
    # `{libellé: confiance}`, réglé à côté de « Ce qu'on floute » ; une classe absente prend
    # `detection_threshold`. La détection descend au plancher commun
    # (`detections.DETECTION_FLOOR`) : changer un seuil ne refait que le floutage.
    blur_class_thresholds = models.JSONField(blank=True, default=dict, db_default={})
    # Le PLANCHER de détection (2026-11-26, `ROADMAP §17quater` 2b, décision de Fabien : 0,05 par
    # défaut, « un réglage explicite pour que l'utilisateur sache que c'est un réglage a priori et
    # non le seuil de sortie ») — la confiance la plus basse DEMANDÉE au détecteur ; les seuils de
    # floutage choisissent ensuite parmi ce qui est trouvé. Le changer refait la détection.
    detection_floor = models.FloatField(default=DETECTION_FLOOR, db_default=DETECTION_FLOOR)
    # La QUALIFICATION des objets détectés (2026-11-24, `ROADMAP §17quater` B, décision de Fabien :
    # « couleur et profondeur d'abord ») — une étape OPTIONNELLE entre la détection et le
    # floutage (`function_specs`, process `qualify`) : couleur majoritaire et taille de chaque
    # objet, et son plan (premier / arrière) quand la profondeur est demandée — un modèle de
    # profondeur, installé par la route. Son document (`qualified_file`) est celui que le floutage
    # lit (`upstream_output`) ; « Ce qu'on floute » choisit aussi parmi ses attributs — les
    # valeurs DÉCOCHÉES, comme les libellés : un objet d'une couleur nouvelle reste flouté.
    qualify_objects = models.BooleanField(default=False, db_default=False)
    qualify_depth = models.BooleanField(default=False, db_default=False)
    qualified_file = models.FileField(upload_to=upload_to_user_output('anonymizer'),
                                      max_length=500, blank=True, default='', db_default='')
    # Le MODÈLE de profondeur (2026-11-28, `ROADMAP §17quater` étape 4, décision de Fabien : « choisi
    # comme tout modèle d'un sous-process ») — une clé du catalogue (tâche `depth-estimation`),
    # « auto » : tiré au lancement par le sélecteur commun selon le curseur de la card.
    depth_model = models.CharField(max_length=200, blank=True, default='auto', db_default='auto')
    blur_skip_colors = models.JSONField(blank=True, default=list, db_default=[])
    blur_skip_sizes = models.JSONField(blank=True, default=list, db_default=[])
    # Le PLAN à flouter (2026-11-28, étape 4 : un curseur à deux poignées) — une plage de positions
    # en profondeur, `{"low", "high"}` de 0 (l'objet le plus proche) à 100 (le plus lointain),
    # `"outside": true` quand elle est inversée ; `{}` : tous les plans
    # (`detections.within_depth_span`). Remplace « Plans floutés » (premier plan / arrière-plan).
    blur_depth_span = models.JSONField(blank=True, default=dict, db_default={})
    # La ZONE de l'image à flouter (2026-12-05, `ROADMAP §17bis`) — deux plages de PLACE, en % de la
    # largeur (de la gauche) et de la hauteur (du haut) : un objet est flouté si son centre y est sur
    # l'image où la zone a été réglée (`time`, secondes), puis suivi (`detections.within_zone`) ; `{}` :
    # toute la largeur, toute la hauteur.
    blur_x_span = models.JSONField(blank=True, default=dict, db_default={})
    blur_y_span = models.JSONField(blank=True, default=dict, db_default={})
    # Domaine DOCUMENT (2026-11-02) — l'étape commune « OCR des scans et des images »
    # (`ocr_process`) : son interrupteur, que le fichier PROPOSE (`Param.default_from`, propriété
    # `needs_ocr` : un PDF scanné le coche), et les lignes qu'elle a lues, relues par la détection
    # et l'occultation du texte (`read_ocr_file`). Un fichier de la card comme les détections.
    ocr_scanned_pages = models.BooleanField(default=False, db_default=False)
    ocr_file = models.FileField(upload_to=upload_to_user_output('anonymizer'), max_length=500,
                                blank=True, default='', db_default='')

    @property
    def processed(self):
        return self.status == 'SUCCESS'
    show_ms = models.BooleanField(default=False, verbose_name='Show media settings')
    # Badge « Personnalisé » de la card : réglé APRÈS la naissance. N'est plus lu par la tâche
    # depuis le 2026-09-27 (le média naît complet, sa tâche ne lit que ses colonnes).
    MSValues_customised = models.BooleanField(default=False, verbose_name='Media settings customised')

    fps = models.IntegerField(default=0)
    width = models.IntegerField(default=0)
    height = models.IntegerField(default=0)
    duration_inSec = models.FloatField(default=0.0)
    duration_inMinSec = models.CharField(max_length=255, blank=True)

    blur_progress = models.IntegerField(default=0)
    # 75 depuis le 2026-09-27 (Fabien : 25 floutait trop peu). C'est LE défaut : le schéma le
    # dérive, le volet et la naissance d'un média le lisent de là (brique `user_settings`).
    blur_ratio = models.IntegerField(default=75)
    rounded_edges = models.IntegerField(default=5)
    roi_enlargement = models.FloatField(default=1.05)
    progressive_blur = models.IntegerField(default=25)
    # Le MODE de rendu (2026-11-25, `ROADMAP §17quater` C) : flou, pixellisation ou masque plein
    # (`detections.RENDER_MODES`, choix lus à la demande) ; et l'INVERSION : tout sauf ce qui est
    # sélectionné. `db_default` : le code d'avant le rechargement crée des médias sans eux.
    blur_mode = models.CharField(max_length=10, choices=render_mode_choices, default='blur',
                                 db_default='blur')
    blur_invert = models.BooleanField(default=False, db_default=False)
    # Le SEUIL DE FLOUTAGE commun (depuis le 2026-11-25 — avant : le seuil de la DÉTECTION) : une
    # détection sous lui n'est pas floutée, sauf seuil propre de sa classe (`blur_class_thresholds`).
    # Nom gardé : c'est la valeur que les cards, les lots et l'assistant écrivent déjà.
    detection_threshold = models.FloatField(default=0.25)
    # La DÉCIMATION de l'analyse d'une vidéo (2026-11-19, Fabien) : une image analysée sur N — la
    # décimation du monde Data. 0 = « auto » : chaque détecteur sa cadence déclarée
    # (`DetectionBackend.ANALYSIS_RATE` — LocateAnything une image par seconde, YOLO et SAM3
    # toutes). Les images sautées sont déduites par le floutage (`detections.by_frame`).
    detection_decimation = models.PositiveIntegerField(default=0, db_default=0)
    interpolate_detections = models.BooleanField(default=True, verbose_name='Interpolate missing detections')
    max_interpolation_frames = models.IntegerField(default=15, verbose_name='Max frames to interpolate')
    # 2026-10-05 (décision de Fabien) : prolonger un objet avant sa première détection et après
    # sa dernière — réglage SÉPARÉ de l'interpolation (un seul côté : quelques images, pas 50).
    max_extrapolation_frames = models.IntegerField(default=5, db_default=5,
                                                   verbose_name='Frames to extrapolate before/after')

    # « Quoi afficher » a QUITTÉ les réglages de la card (2026-11-28, décision de Fabien,
    # `ROADMAP §17quater` étape 3) : l'aperçu « Pendant » est toujours là, et boîtes / libellés /
    # confiance sont des options d'affichage de la surcouche de l'aperçu (`WamaPreviewOverlay`).
    # Ses quatre champs (`show_preview`, `show_boxes`, `show_labels`, `show_conf`) et celui de
    # « Plans floutés » (`blur_skip_planes`, remplacé par `blur_depth_span`) ont quitté le modèle
    # le 2026-11-29 (migration 0050 : défaut en base, puis sortie de l'état seul). ⚠ Leurs COLONNES
    # restent en base jusqu'à la relance suivante, lues par les processus d'avant : elles se
    # suppriment alors par leur migration (`REMOVAL_LEDGER R254`, `R255`) — noms à ne pas réemployer.

    classes2blur = models.JSONField(
        default=default_classes2blur,
        blank=True,
        verbose_name='Objects to blur',
        help_text="List of objects to blur"
    )

    precision_level = models.IntegerField(
        default=50,
        verbose_name='Processing precision level',
        help_text='0=Quick (fast), 50=Balanced, 100=Precise (slow but accurate)'
    )

    use_segmentation = models.BooleanField(
        default=True,
        verbose_name='Use segmentation models',
        help_text='Automatically determined by precision level'
    )

    # MODE de l'élément (`app_modes`, `mode_param` du domaine `image_video`) : COMMENT on désigne
    # ce qu'il faut flouter — une liste de classes, ou une description en texte. Remplace le
    # booléen `use_sam3` (2026-09-27), qui nommait une famille de modèles au lieu du choix.
    TARGET_MODES = [('description', 'Description'), ('classes', 'Classes (avancé)')]
    # `db_default` : le code d'AVANT le rechargement crée des médias sans connaître ce champ —
    # sans défaut côté base, l'insertion échouait sur NOT NULL (même précaution que `vad_mode`).
    # La DESCRIPTION par défaut depuis le 2026-11-24 (décision de Fabien, `ROADMAP §17quater` (1) :
    # « la description par défaut, les classes en Avancé ») ; elle naît avec les cibles que
    # l'anonymizer propose d'office (`DEFAULT_DESCRIPTION`), donc jamais vide.
    target_mode = models.CharField(max_length=16, choices=TARGET_MODES, default='description',
                                   db_default='description', verbose_name='Désignation')

    # (`use_sam3` RETIRÉ le 2026-09-27, converti en `target_mode` — REMOVAL_LEDGER R73.)
    # Défaut : les cibles proposées PRÉ-COCHÉES (2026-11-24, décision de Fabien) — lues de LA
    # déclaration du champ (`PROMPT_TARGETS[...]['vocabulary']`), jamais recopiées ici.
    sam3_prompt = models.TextField(
        default=DEFAULT_DESCRIPTION,
        blank=True,
        null=True,
        verbose_name='SAM3 Text Prompt',
        help_text='Text prompt for SAM3 segmentation (e.g., "blur all faces and license plates")'
    )
    # CE QUE LE SYSTÈME A COMPRIS de la description (2026-11-24, décision de Fabien : « ce que le
    # système a compris doit être montré à l'utilisateur et les réglages le refléter ») — la
    # convention commune des prompts traités (`app_metadata.PROCESSED_SUFFIX`, `effective_prompt`,
    # le champ à deux états `WamaPromptEnrich`) : `sam3_prompt` reste ce que l'utilisateur a tapé,
    # jamais écrasé ; ceci est ce qui part aux détecteurs (les concepts anglais), gardé au
    # lancement (`keep_processed_prompt`) ou posé par ✨, éditable, annulable. `db_default` : le
    # code d'avant le rechargement crée des médias sans ces champs.
    sam3_prompt_processed = models.TextField(blank=True, default='', db_default='')
    prompt_trace = models.JSONField(blank=True, default=dict, db_default={})

    # CLÉ de catalogue (`anonymizer:yolo:<fichier>`, `anonymizer:sam3`) ou « auto » — depuis la route
    # F4b ⑤ (2026-10-07, migration 0036) ; avant, l'identifiant sans source (27/09), et avant encore un
    # chemin (`detect/…pt`) : tous restent lisibles (`catalogue_key_for`).
    # PLUSIEURS VALEURS (2026-12-21, `WAMA_QUALITE §10.12.1`, la règle du Transcriber — décision de
    # Fabien du 2026-12-09 nuit, Q2 : « au même endroit que la valeur unique, encapsulées ») : une LISTE
    # de clés à la place de la clé, dont chaque valeur devient au lancement une VARIATION de la card,
    # leurs détections réunies par l'étape « Meilleure version ». D'où le JSON ; une valeur unique y
    # reste un texte, lue comme avant. Migration 0056 (`to_jsonb`).
    model_to_use = models.JSONField(
        blank=True,
        null=True,
        verbose_name='YOLO model to use',
        help_text='Catalogue key of the model for this media (empty or "auto" = automatic choice) '
                  '— or a list : several detectors compared, their detections joined'
    )

    source_url = models.CharField(
        max_length=2000,
        blank=True,
        default='',
        verbose_name='Source URL',
        help_text='URL to download from (batch import) — populated only when file is not yet downloaded'
    )

    # Format de sortie — les réglages COMMUNS de toute app qui rend un fichier (`output_formats`) :
    #   'original' = le format du fichier DÉPOSÉ, que le floutage écrit lui-même (2026-10-28)
    #   '<fmt>'    = format explicite (mp4, webp, …), converti au process « Sortie »
    # ('input', « Format du fichier source », retiré le 2026-10-28 : il valait désormais 'original'.)
    output_format = models.CharField(max_length=20, default='original')
    output_quality = models.CharField(max_length=20, default='balanced')

    def __str__(self):
        return self.title or f"Media {self.pk}"

    def save(self, *args, **kwargs):
        # Modèle = CLÉ DE CATALOGUE (route F4b ⑤, 2026-10-07 — patron de l'enhancer), normalisée
        # au point de passage de tous les écrivains (modale, volet, lots, assistant, duplication) :
        # un identifiant sans source (`yolo:x.pt`, `sam3`) est lu dans l'espace de l'anonymizer.
        # Brique PURE (aucune requête) ; un chemin d'avant le 27/09 reste lisible à la lecture
        # (`catalogue_key_for`).
        # PLUSIEURS valeurs (2026-12-21, `WAMA_QUALITE §10.12.1`) : chacune normalisée.
        if self.model_to_use:
            from wama.common.utils.auto_model import several_values
            from wama.common.utils.model_keys import catalog_key
            many = several_values(self.model_to_use)
            self.model_to_use = ([catalog_key(v, 'anonymizer') for v in many] if many is not None
                                 else catalog_key(self.model_to_use, 'anonymizer'))
        super().save(*args, **kwargs)

    def get_filename(self):
        return os.path.basename(self.file.name) if self.file else ''

    def get_field_value(self, field):
        return getattr(self, field, None)

    @property
    def gear_data(self):
        """data-* du bouton ⚙ — brique COMMUNE `card_gear`, dérivée du schéma (2026-08-19).

        L'anonymizer n'émettait AUCUN paramètre sur son gear (seulement `data-id`) : sa modale
        va chercher les valeurs au serveur (`settingsGetUrlTemplate`), ce qui marche pour la
        modale mais laisse le VOLET sans rien à refléter — le `cardSettings` par défaut de
        `WamaInspector.initFromSchema` lit les data-* du gear, et il n'y en avait pas. Les
        valeurs viennent des champs de modèle homonymes (schéma `derive_from_model`).

        Le schéma est celui du DOMAINE de l'élément (`element_schema`, comme l'imager) : avec le
        schéma image/vidéo pour tous, une card document ne portait pas son réglage
        (`ocr_scanned_pages`), et le volet n'avait rien à en refléter (2026-11-18).
        """
        from wama.common.utils.app_modes import element_schema
        from wama.common.utils.card_gear import gear_data
        return gear_data(self, element_schema(self))


# `GlobalSettings` et `UserSettings` RETIRÉS le 2026-09-27 (REMOVAL_LEDGER R73) : les réglages de
# l'utilisateur vivent dans la brique commune `user_settings` (préférences transférées), leurs
# défauts dans le schéma (`params.py`, dérivé des colonnes de `Media`).


from wama.common.models import QueueOrderMixin, BatchMixin


class BatchAnonymizer(BatchMixin, QueueOrderMixin, ScopedVisibility):
    """Groupe de médias créé depuis un fichier batch (liste d'URLs/chemins).

    ScopedVisibility AUSSI sur le batch : la file est bâtie à partir des batchs
    (build_batches_list) — une card partagée sans son batch n'apparaîtrait pas.
    """
    objects = ScopedManager()

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='batch_anonymizers')
    created_at = models.DateTimeField(auto_now_add=True)
    batch_file = models.FileField(
        max_length=500, upload_to=upload_to_user_input('anonymizer'),
        blank=True, null=True,
    )
    total = models.IntegerField(default=0)

    class Meta:
        verbose_name = "Batch d'anonymisation"
        verbose_name_plural = "Batchs d'anonymisation"
        ordering = ['-created_at']

    def __str__(self):
        return f"Batch #{self.id} — {self.user.username} ({self.total} items)"


class BatchAnonymizerItem(models.Model):
    """Item d'un batch d'anonymisation."""
    batch = models.ForeignKey(BatchAnonymizer, on_delete=models.CASCADE, related_name='items')
    media = models.OneToOneField(
        Media, on_delete=models.CASCADE,
        related_name='batch_item', null=True, blank=True,
    )
    row_index = models.IntegerField(default=0)

    class Meta:
        ordering = ['row_index']

    def __str__(self):
        return f"BatchAnonymizerItem #{self.id} — batch {self.batch_id}"
