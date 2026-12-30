"""
Schéma de paramètres Converter — SOURCE UNIQUE de la modale « Réglages » per-job.

Les réglages de conversion vivent dans `Conversion.options` (JSON) + `output_format` ; ils ne sont pas
des champs de modèle individuels → on les déclare en `Param` explicites (pas de derive_from_model).

Champs CONDITIONNÉS par le type de média via `show_if` par valeur (nouvelle capacité WamaParams) :
le `media_type` du job est rendu en champ caché `media_type` ; les sections image/vidéo/audio
s'affichent selon sa valeur. Le select `output_format` est dynamique (`options_source="formats"` →
résolu côté JS depuis `FORMATS[media_type].output`).

Rendu par `WamaParams.render(body, PARAMS_JSON, {context:'item', values, optionsResolver})` dans
converter.js (remplace l'ancien buildModalFormHTML/readModalForm). Lu par `WamaParams.read(body)`.
"""
from wama.common.utils.auto_model import AUTO, intent_param
from wama.common.utils.output_formats import ORIGINAL
from wama.common.utils.param_schema import NONE, Param, ParamGroup, groups_to_dicts, schema_to_dicts

# ── Descriptif moteur (brique wama-model-help via WamaParams : chip + help_fallback) ──
# Construit depuis SUPPORTED_CONVERSIONS — source unique des formats (format_router).
# En cas de format multi-famille (pdf, gif, mp3…), le texte de la 1re famille gagne.
from .utils.format_router import SUPPORTED_CONVERSIONS

# Exporté vers le front (views.index → CONVERTER_APP.engineHelp) : la modale remplace le
# help_fallback PAR FORMAT (ambigu pour les formats multi-famille — mp3/wav/ogg sortent
# aussi de la famille vidéo, gif de l'image…) par le texte du TYPE du job.
_ENGINE_BY_TYPE = {
    'image':    "Moteur : Pillow — qualité, redimensionnement, rotations/miroirs.",
    'video':    "Moteur : FFmpeg — CRF, FPS, rotations ; extraction audio possible.",
    'audio':    "Moteur : FFmpeg — débit, normalisation du volume.",
    'document': "Moteur : Pandoc (PDF→DOCX via pdf2docx) ; ebooks via Calibre.",
    'archive':  "Moteur : zipfile / tarfile / py7zr.",
    '3d':       "Moteur : Blender — unité, allègement, mise au sol, trous, forme de collision.",
}
_FORMAT_HELP = {}
for _mt, _spec in SUPPORTED_CONVERSIONS.items():
    for _fmt in _spec.get('output', []):
        _FORMAT_HELP.setdefault(_fmt, _ENGINE_BY_TYPE.get(_mt, ''))

# Conditions de visibilité par valeur du champ caché media_type.
IMG = {"field": "media_type", "equals": "image"}
VID = {"field": "media_type", "equals": "video"}
AUD = {"field": "media_type", "equals": "audio"}
OBJ3D = {"field": "media_type", "equals": "3d"}
IMG_VID = {"field": "media_type", "in": ["image", "video"]}
#: Le SON d'une conversion : un fichier audio, ou la piste d'une vidéo (2026-12-15 — les réglages
#: du son ne valaient que pour l'audio ; la piste d'une vidéo n'en avait aucun).
AUD_VID = {"field": "media_type", "in": ["audio", "video"]}


def _output_in(*formats):
    """Condition « le format de sortie est l'un de ceux-ci » — un réglage propre à un format."""
    return {"field": "output_format", "in": list(formats)}


#: Les conteneurs VIDÉO (hors GIF et extraction du son), ceux du codec et du débit vidéo.
_VIDEO_CONTAINERS = ("mp4", "webm", "avi", "mov", "mkv")
#: Les débits vidéo proposés (cible ou plafond).
_VIDEO_RATES = [("1M", "1 Mb/s"), ("2M", "2 Mb/s"), ("4M", "4 Mb/s"), ("8M", "8 Mb/s"),
                ("12M", "12 Mb/s"), ("20M", "20 Mb/s"), ("40M", "40 Mb/s")]

# 'panel' ajouté (18/08, demande Fabien) : l'inspecteur du volet droit REFLÈTE les params
# de la modale pour la card sélectionnée (host #converterPanelParams, WamaParams context=panel,
# valeurs appliquées depuis les data-* du gear par WamaInspector.initFromSchema — pattern describer).
ITEM = ("item", "panel")
ITEM_BATCH = ("item", "batch", "panel")   # + modale de BATCH (application en masse)

# ── Groupes d'affichage (2 COLONNES — mécanisme COMMUN `ParamGroup(columns=2)` +
# `.wama-param-group-cols-2`, repli 1 colonne <500px ; l'imager était la seule app à le
# déclarer, adopté ici sur GO Fabien 02/09 : réduit la hauteur de la modale ET du volet).
# Le show_if de GROUPE masque le TITRE avec sa famille — les champs gardent le leur.
GROUPS = [
    ParamGroup("sortie", "Sortie", icon="fa-file-export", columns=2),
    ParamGroup("image", "Image", icon="fa-image", columns=2, show_if=IMG),
    ParamGroup("transform", "Transformations", icon="fa-rotate", columns=2, show_if=IMG_VID),
    ParamGroup("video", "Vidéo", icon="fa-film", columns=2, show_if=VID),
    ParamGroup("audio", "Audio", icon="fa-music", columns=2, show_if=AUD_VID),
    ParamGroup("object3d", "Objet 3D", icon="fa-cube", columns=2, show_if=OBJ3D),
    ParamGroup("posttraitement", "Post-traitement IA", icon="fa-wand-magic-sparkles", columns=2,
               show_if={"field": "media_type", "in": ["image", "video", "audio"]}),
]

PARAMS = [
    # Porteur (invisible) : pilote les show_if + le resolver de formats. Non sauvegardé (type fixe du job).
    # Porteur AUSSI en modale de LOT (02/09, demande Fabien) : le regroupement par nature
    # (brique commune group_into_batches_by_nature, vérifié en dépôt mixte → un batch par
    # nature) garantit un lot HOMOGÈNE — sa nature peut donc piloter les show_if de la
    # modale de lot, exactement comme en modale d'item.
    Param(name="media_type", type="hidden", contexts=ITEM_BATCH),

    Param(name="output_format", group="sortie", type="select", label="Format de sortie", icon="fa-file-export",
          options_source="formats", contexts=ITEM_BATCH,
          chip=True, section="output", help_fallback=_FORMAT_HELP),

    # ── Le CURSEUR rapide/qualité commun (chantier C, 2026-09-20 — ROUTE §F4b ③) ─────────
    # Il REMPLACE le select de préréglage « Web / Équilibré / Maximum » (contexte batch, 03/08) :
    # les trois presets sont ses positions nommées (graduations Rapide / Équilibré / Qualité du
    # renderer commun), et chaque cran entre deux ÉCRIT ses réglages d'encodage interpolés
    # dans les colonnes (`quality_presets.values_for_intent`, modèle événementiel du 02/09 —
    # le geste écrit, la tâche lit les colonnes). Item ET lot : le lot est homogène par nature.
    # ⚠ Les clés `web/balanced/max` restent DES DONNÉES (la qualité de sortie des autres apps,
    # `output_formats.OUTPUT_QUALITY_CHOICES` → `inline_convert` ; la ⚙ et la conversion rapide pour
    # un appel d'avant le curseur ; la colonne `quality_preset` = trace) : elles ne sont plus un
    # champ. L'outil d'ajout de l'assistant, DÉRIVÉ de la card depuis le 2026-11-26, prend la
    # position du curseur (`quality_intent`), comme la card.
    Param(name="quality_intent", group="sortie",
          **intent_param(dom_id={"item": "settingsQualityIntent", "batch": "batchSettingsQualityIntent",
                                 "panel": "panelQualityIntent"},
                         contexts=ITEM_BATCH,
                         show_if={"field": "media_type", "in": ["image", "video", "audio"]},
                         # Ce que chaque position POSE, dit sous le curseur et écrit dans les champs
                         # (`converter:api_presets`, `values_for_intent`) — 2026-11-25.
                         effect_source="encoding_quality",
                         help="Guide les réglages d'encodage : à gauche léger et rapide (web), à "
                              "droite la meilleure qualité. Les réglages qu'il pose se retouchent "
                              "dans « Avancé ».")),

    # ── Image ───────────────────────────────────────────────────────────────
    # Réglages de la NATURE en modale de LOT aussi (ITEM_BATCH, 02/09, demande Fabien) : le
    # lot étant homogène par nature, ses réglages auxiliaires s'appliquent en masse. Seuls
    # restent à l'ITEM : `quality` (range à défaut VISIBLE — en masse il s'écraserait sur
    # les filles sans intention ; le préréglage de qualité couvre le besoin de masse) et les
    # cross-app GPU (garde v1, cf. _cross_app_params). Un save de lot ne poste que le POSÉ.
    # chip=True sur les réglages LISIBLES d'un coup d'œil (31/08, constat Fabien : la section
    # RÉGLAGES des cards restait vide — seul le format était chippé, en section SORTIE).
    # Convention des pilotes (reader/transcriber : moteur, mode, langue, toggles à chip_label) ;
    # les nombres ambigus (resize, CRF, fps) restent hors chips — un « 23 » nu ne dit rien.
    # Réglage FIN d'encodage (JPEG/WebP 1-100) — écrit par le curseur commun, retouchable :
    # `advanced` depuis le 20/09 (le curseur est le geste courant, ceci l'expert).
    Param(name="quality", group="image", type="range", label="Qualité d'encodage", icon="fa-gauge",
          min=1, max=100, step=1, default=85, show_if=IMG, contexts=ITEM, chip=True, advanced=True,
          help="Qualité d'encodage de l'image (1–100) — posée par le curseur, retouchable ici."),
    # ⚠ Le « verrou de proportion » EXISTE déjà, implicitement (image_backend:44) : une seule
    # dimension posée → l'autre suit le RATIO de la source. Le help le dit désormais — il
    # affichait « 0 = inchangé », vrai seulement quand les DEUX sont vides. La refonte de
    # présentation (mode %/px, slider relatif, renvoi aux unités du profil) est consignée
    # ROADMAP §23.4 (question Fabien 02/09) — à dessiner avec la card v4, pas champ par champ.
    # Image ET vidéo depuis le 2026-11-19 (groupe « Transformations ») : le moteur vidéo les lisait
    # déjà (`video_backend._build_vf`), seul le schéma les cachait à la vidéo.
    # ── Ce qui manquait aux sorties (2026-12-15, inventaire validé par Fabien) ──────────────
    # Les métadonnées sont GARDÉES par défaut (décision de Fabien) : le réglage les RETIRE. Un
    # interrupteur décoché est « absent » (`ConversionJob._reglages`) — un « garder » coché par
    # défaut ne pourrait pas être décoché. Le profil de couleur est toujours gardé.
    Param(name="strip_metadata", group="image", type="toggle", label="Retirer les métadonnées",
          icon="fa-eraser", show_if=IMG, contexts=ITEM_BATCH, advanced=True, chip=True,
          chip_label="Sans métadonnées",
          help="EXIF et XMP : date, appareil, position GPS… Gardées par défaut. Le profil de "
               "couleur est toujours gardé."),
    Param(name="lossless", group="image", type="toggle", label="Sans perte", icon="fa-gem",
          show_if={"all": [IMG, _output_in("webp")]}, contexts=ITEM_BATCH, advanced=True,
          chip=True, chip_label="Sans perte", help="WebP sans perte : la qualité est ignorée."),
    Param(name="subsampling", group="image", type="select", label="Couleurs du JPEG",
          icon="fa-palette", show_if={"all": [IMG, _output_in("jpg")]}, contexts=ITEM_BATCH,
          default=AUTO, advanced=True,
          choices=[(AUTO, "Auto (celles de la source JPEG)"), ("444", "4:4:4 (pleines)"),
                   ("422", "4:2:2"), ("420", "4:2:0 (le plus léger)")],
          help="Sous-échantillonnage des couleurs. Auto : celui de la source si elle est en JPEG, "
               "sinon 4:2:0."),
    Param(name="png_compress", group="image", type="number", label="Compression PNG",
          icon="fa-file-zipper", min=0, max=9, default=6,
          show_if={"all": [IMG, _output_in("png")]}, contexts=ITEM_BATCH, advanced=True,
          help="0 = la plus rapide, 9 = le fichier le plus léger. Sans perte dans tous les cas."),
    Param(name="pdf_dpi", group="image", type="number", label="Résolution du PDF (ppp)",
          icon="fa-file-pdf", min=72, max=600, default=150,
          show_if={"all": [IMG, _output_in("pdf")]}, contexts=ITEM_BATCH, advanced=True,
          help="La taille de la page : une image de 1 500 px fait 10 pouces à 150 ppp."),

    Param(name="resize_w", group="transform", type="number", label="Largeur (px)", icon="fa-arrows-left-right",
          min=0, show_if=IMG_VID, contexts=ITEM_BATCH,
          help="Vide = suit la hauteur (proportions gardées) ; les deux vides = inchangé."),
    Param(name="resize_h", group="transform", type="number", label="Hauteur (px)", icon="fa-arrows-up-down",
          min=0, show_if=IMG_VID, contexts=ITEM_BATCH,
          help="Vide = suit la largeur (proportions gardées) ; les deux vides = inchangé."),

    # ── Transformations (image OU vidéo) ──────────────────────────────────────
    # Le choix NEUTRE a une vraie valeur (2026-11-25, décision de Fabien : « ce n'est pas vide, ça
    # ne devrait pas l'être ») — `none`, `original`, `auto` (`param_schema.neutral_choices`). Il
    # était "" depuis le 31/08 (avant : "0", qui se chippait « Aucune » sur toute card) : la ⚙
    # écartait ce vide comme « non fourni », et seule une liste d'app (`empty_is_value`) le
    # rattrapait. Un neutre n'atteint pas le moteur (`ConversionJob._reglages`) ni la card.
    Param(name="rotation", group="transform", type="select", label="Rotation", icon="fa-rotate", show_if=IMG_VID,
          contexts=ITEM_BATCH, chip=True, default=NONE,
          choices=[(NONE, "Aucune"), ("90", "90° horaire"), ("180", "180°"), ("270", "90° anti-horaire")]),
    Param(name="flip_h", group="transform", type="toggle", label="Miroir horizontal", icon="fa-left-right",
          show_if=IMG_VID, contexts=ITEM_BATCH, chip=True, chip_label="Miroir H"),
    Param(name="flip_v", group="transform", type="toggle", label="Miroir vertical", icon="fa-up-down",
          show_if=IMG_VID, contexts=ITEM_BATCH, chip=True, chip_label="Miroir V"),

    # ── Vidéo ─────────────────────────────────────────────────────────────────
    Param(name="video_quality", group="video", type="number", label="Qualité vidéo (CRF)", icon="fa-film",
          min=0, max=51, show_if=VID, contexts=ITEM_BATCH,
          help="0 = sans perte, 23 = défaut, 51 = pire qualité."),
    # La VITESSE d'encodage x264 (2026-11-25) : le curseur l'écrivait sans qu'elle soit déclarée —
    # ni vue, ni retouchable, ni enregistrée sur un job de la file.
    Param(name="encoder_preset", group="video", type="select", label="Vitesse d'encodage",
          icon="fa-gauge-simple-high", show_if=VID, contexts=ITEM_BATCH, default="medium",
          choices=[("ultrafast", "Ultra-rapide"), ("superfast", "Super-rapide"),
                   ("veryfast", "Très rapide"), ("faster", "Plus rapide"), ("fast", "Rapide"),
                   ("medium", "Moyenne"), ("slow", "Lente"), ("slower", "Plus lente"),
                   ("veryslow", "Très lente")],
          help="Plus lente : un fichier plus léger à qualité égale, mais un encodage plus long."),
    # Le PLAFOND de définition (2026-11-19, décision de Fabien : le cran « Rapide » en 720p) :
    # le CÔTÉ COURT ramené à cette valeur, JAMAIS agrandi — une vidéo plus petite reste telle
    # quelle, une vidéo verticale garde son sens (`video_backend._build_vf`). Posé par le curseur,
    # retouchable ici ; une taille explicite (`resize_w` / `resize_h`) prime.
    Param(name="resolution_cap", group="video", type="select", label="Définition maximale",
          icon="fa-down-left-and-up-right-to-center", show_if=VID, contexts=ITEM_BATCH,
          default=ORIGINAL,
          choices=[(ORIGINAL, "Inchangée"), ("1080", "1080p"), ("720", "720p"), ("540", "540p"),
                   ("480", "480p")],
          help="Réduit la vidéo à cette définition (côté court), sans jamais l'agrandir."),
    # Codec, débits et profondeur des couleurs (2026-12-15) : le codec était imposé par le format
    # (mp4 → H.264), et seule une qualité constante se réglait.
    Param(name="video_codec", group="video", type="select", label="Codec vidéo", icon="fa-film",
          show_if={"all": [VID, _output_in("mp4", "mov", "mkv", "webm")]}, contexts=ITEM_BATCH,
          default=AUTO, advanced=True, chip=True,
          choices=[(AUTO, "Celui du format"), ("h264", "H.264"), ("h265", "H.265 (HEVC)"),
                   ("av1", "AV1"), ("vp9", "VP9")],
          help="H.264 et H.265 : mp4, mov, mkv. AV1 : mp4, mkv, webm. VP9 : mkv, webm. Celui du "
               "format : H.264 (VP9 en webm)."),
    Param(name="video_bitrate", group="video", type="select", label="Débit vidéo cible",
          icon="fa-gauge-high", show_if={"all": [VID, _output_in(*_VIDEO_CONTAINERS)]},
          contexts=ITEM_BATCH, default=AUTO, advanced=True,
          choices=[(AUTO, "Auto (qualité constante)")] + _VIDEO_RATES,
          help="Le fichier pèse ce débit : il remplace la qualité constante (CRF)."),
    Param(name="video_maxrate", group="video", type="select", label="Débit vidéo maximal",
          icon="fa-gauge", show_if={"all": [VID, _output_in(*_VIDEO_CONTAINERS)]},
          contexts=ITEM_BATCH, default=AUTO, advanced=True,
          choices=[(AUTO, "Aucun")] + _VIDEO_RATES,
          help="Un plafond sur la qualité constante : utile pour une diffusion en ligne."),
    Param(name="video_bit_depth", group="video", type="select", label="Profondeur des couleurs",
          icon="fa-palette", show_if={"all": [VID, _output_in("mp4", "mov", "mkv", "webm")]},
          contexts=ITEM_BATCH, default=ORIGINAL, advanced=True,
          choices=[(ORIGINAL, "Inchangée"), ("8", "8 bits"), ("10", "10 bits")],
          help="8 bits : lue partout. 10 bits : moins de bandes dans les dégradés."),
    Param(name="fps", group="video", type="number", label="Images/s (FPS)", icon="fa-video",
          min=1, max=120, show_if=VID, contexts=ITEM_BATCH, help="Vide = inchangé."),
    # Sortie GIF uniquement (video_backend._to_gif). Déclarés ici parce que le SCHÉMA est la
    # source : ils étaient consommés par le backend et acceptés par la vue, mais invisibles de
    # l'UI comme de l'API — la vue en gardait une liste en dur.
    Param(name="gif_fps", group="video", type="number", label="FPS du GIF", icon="fa-images",
          min=1, max=50, default=12, show_if=VID, contexts=ITEM_BATCH,
          help="Sortie GIF uniquement."),
    Param(name="gif_width", group="video", type="number", label="Largeur du GIF (px)", icon="fa-arrows-left-right",
          min=64, max=1920, default=480, show_if=VID, contexts=ITEM_BATCH,
          help="Sortie GIF uniquement — hauteur calculée pour garder les proportions."),

    # ── Audio ─────────────────────────────────────────────────────────────────
    # Le son d'un fichier audio ET la piste d'une vidéo (`AUD_VID`, 2026-12-15) : rien de posé, la
    # piste d'une vidéo est recopiée telle quelle quand le format l'accepte (`video_backend`).
    Param(name="audio_bitrate", group="audio", type="select", label="Débit audio", icon="fa-music", show_if=AUD_VID,
          contexts=ITEM_BATCH, chip=True, default=AUTO,
          # 160k et 224k : les débits des positions « Rapide » et « Équilibré » du curseur
          # (`quality_presets`), que la liste ne proposait pas — la ⚙ affichait « Auto » sur un
          # débit réellement posé (décision de Fabien, 2026-11-25 : les ajouter).
          choices=[(AUTO, "Auto"), ("128k", "128 kbps"), ("160k", "160 kbps"), ("192k", "192 kbps"),
                   ("224k", "224 kbps"), ("256k", "256 kbps"), ("320k", "320 kbps")]),
    # 16, 32, 88,2 et 96 kHz (2026-12-15). Le MP3 s'arrête à 48 kHz, l'Opus ne prend que 8, 12,
    # 16, 24 et 48 kHz : une fréquence que le format n'enregistre pas est refusée en le disant
    # (`audio_backend.audio_encoding`).
    Param(name="sample_rate", group="audio", type="select", label="Fréquence d'échantillonnage", icon="fa-wave-square",
          show_if=AUD_VID, contexts=ITEM_BATCH, chip=True, default=ORIGINAL,
          choices=[(ORIGINAL, "Inchangée"), ("16000", "16 000 Hz"), ("22050", "22 050 Hz"),
                   ("32000", "32 000 Hz"), ("44100", "44 100 Hz"), ("48000", "48 000 Hz"),
                   ("88200", "88 200 Hz"), ("96000", "96 000 Hz")],
          help="Inchangée : celle de la source. Rééchantillonnée par soxr."),
    Param(name="bit_depth", group="audio", type="select", label="Quantification", icon="fa-stairs",
          show_if={"all": [AUD_VID, _output_in("wav", "flac")]}, contexts=ITEM_BATCH,
          default=ORIGINAL, advanced=True, chip=True,
          choices=[(ORIGINAL, "Inchangée"), ("16", "16 bits"), ("24", "24 bits"),
                   ("32", "32 bits entiers"), ("32f", "32 bits flottants")],
          help="WAV et FLAC. Inchangée : celle de la source sans perte (16 bits depuis un format "
               "avec perte). Une réduction est tramée. Le FLAC s'arrête à 24 bits."),
    Param(name="channels", group="audio", type="select", label="Canaux", icon="fa-headphones",
          show_if=AUD_VID, contexts=ITEM_BATCH, chip=True, default=ORIGINAL,
          choices=[(ORIGINAL, "Inchangés"), ("1", "Mono"), ("2", "Stéréo")]),
    Param(name="normalize", group="audio", type="toggle", label="Normaliser le volume", icon="fa-wave-square",
          show_if=AUD_VID, contexts=ITEM_BATCH, chip=True, chip_label="Normalisation"),

    # ── Objet 3D (2026-12-27, ROADMAP §17ter.1) : la mise en état commune (`common/utils/object3d`) ──
    Param(name="object_unit", group="object3d", type="select", label="Unité du fichier déposé", icon="fa-ruler",
          show_if=OBJ3D, contexts=ITEM_BATCH, default=AUTO, chip=True,
          choices=[(AUTO, "Celle d'usage"), ("mm", "Millimètre"), ("cm", "Centimètre"), ("m", "Mètre"),
                   ("in", "Pouce")],
          help="Pour un STL, un OBJ ou un PLY, qui ne disent pas la leur (d'usage : le millimètre pour le "
               "STL, le mètre pour les deux autres). GLB et FBX disent la leur."),
    Param(name="object_max_faces", group="object3d", type="number", label="Alléger à (faces)",
          icon="fa-feather", min=4, show_if=OBJ3D, contexts=ITEM_BATCH,
          help="Vide = inchangé. Un visage ou un corps animable garde toutes ses faces."),
    Param(name="object_remake", group="object3d", type="toggle", label="Refaire un maillage propre",
          icon="fa-border-all", show_if=OBJ3D, contexts=ITEM_BATCH, chip=True, chip_label="Maillage refait",
          help="Une seule peau fermée, en faces régulières à quatre côtés, facile à retoucher : pour un objet fabriqué "
               "d'après photo ou scanné. Environ 24 000 faces, ou le nombre demandé ci-dessus. Couleurs et matières "
               "sont reportées, pas la transparence ; l'intérieur disparaît. Pas pour un objet animé."),
    Param(name="object_ground", group="object3d", type="toggle", label="Poser au sol, centré",
          icon="fa-arrow-down", show_if=OBJ3D, contexts=ITEM_BATCH, chip=True, chip_label="Au sol"),
    Param(name="object_close", group="object3d", type="toggle", label="Boucher les trous", icon="fa-fill",
          show_if=OBJ3D, contexts=ITEM_BATCH, chip=True, chip_label="Trous bouchés",
          help="Un volume fermé, ce que demande une impression 3D."),
    Param(name="object_collision", group="object3d", type="toggle", label="Joindre une forme de collision",
          icon="fa-car-burst", show_if={"all": [OBJ3D, _output_in("fbx")]}, contexts=ITEM_BATCH,
          chip=True, chip_label="Collision",
          help="Une enveloppe simple autour de chaque pièce, au nom qu'Unreal reconnaît (UCX_)."),
]


# ── Post-traitement cross-app (enhancer inline, wiring 18/08) ────────────────────────────
# DÉRIVÉ du catalogue CROSS_APP_OPTIONS (format_router = source unique — ajouter une option
# là-bas suffit, le schéma suit). Un id présent pour plusieurs media_types donne UN Param
# avec show_if in=[...]. Valeurs stockées dans ConversionJob.cross_app_options (split dans
# views.update_settings), appliquées par utils/cross_app.py après la conversion.
# contexts=ITEM_BATCH depuis le 02/09 (décision Fabien) : la garde v1 « pas de GPU en
# masse » est LEVÉE — l'intention est « un lot = un seul chargement de modèle ».
# ⚠ FAIT MESURÉ à la levée : ce chemin inline précis recharge encore sa session ONNX PAR
# ITEM (upscale_image_file crée et ferme un AIUpscaler à chaque appel, ai_upscaler.py:391 ;
# et le converter lance UNE tâche Celery par item — pas de boucle de lot qui tiendrait la
# session). Coût modéré (ONNX fp16, pas un LLM), mais l'alignement réel sur l'intention
# (cache de session gouverné, ou tâche de lot) se traite AVEC le chantier slider/enhancer
# de l'instance parallèle — leur périmètre, consigné pour ne pas se télescoper.
from .utils.format_router import CROSS_APP_OPTIONS

def _cross_app_params():
    by_id = {}
    for _mt, _opts in CROSS_APP_OPTIONS.items():
        for _o in _opts:
            entry = by_id.setdefault(_o['id'], {'opt': _o, 'types': []})
            entry['types'].append(_mt)
    out = []
    for _oid, entry in by_id.items():
        o, types = entry['opt'], entry['types']
        show = ({"field": "media_type", "equals": types[0]} if len(types) == 1
                else {"field": "media_type", "in": types})
        _help = f"Post-traitement IA via l'app {o['app']} — appliqué après la conversion (charge un modèle GPU)."
        # chip=True (31/08) : un post-traitement IA demandé est l'info la plus utile de la
        # card. Toggle → chip_label court (un libellé complet qui nommait son modèle entre parenthèses,
        # déborde d'une piste — il reste au title).
        if o['type'] == 'select':
            out.append(Param(name=_oid, type="select", label=o['label'],
                             icon="fa-wand-magic-sparkles", show_if=show, contexts=ITEM_BATCH,
                             group="posttraitement",
                             chip=True, default=NONE,
                             choices=[(NONE, "Aucun")] + list(o['choices']), help=_help))
        else:  # checkbox → toggle
            out.append(Param(name=_oid, type="toggle", label=o['label'],
                             icon="fa-wand-magic-sparkles", show_if=show, contexts=ITEM_BATCH,
                             group="posttraitement",
                             chip=True, chip_label=o['label'].split(' (')[0],
                             help=_help))
        # Le MODÈLE du post-traitement (2026-12-14, `ROUTE §10.6` 5.5) : le patron des
        # sous-process — select de CATALOGUE borné par sa tâche, « auto » en tête, montré quand
        # le post-traitement est demandé. Un seul modèle installé : son nom à la place du menu.
        model = o.get('model')
        if model:
            out.append(Param(name=model['field'], type="select", label=model['label'],
                             icon="fa-microchip", contexts=ITEM_BATCH, group="posttraitement",
                             show_if={"all": [_oid, show]},
                             options_source="catalog", options_query=dict(model['query']),
                             options_auto=True,
                             options_resolution=dict(model.get('resolution') or {}) or None,
                             help_source="converter",
                             help_fallback={"auto": "Choisi au lancement parmi les modèles "
                                                    "installés de ce post-traitement."}))
    return out

PARAMS += _cross_app_params()


# ── Ce que le CURSEUR écrit, rangé dans l'« Avancé » (2026-11-25, décision de Fabien) ──────────
# Le curseur est le geste courant ; chaque réglage qu'il pose (`quality_presets._PRESETS`) se
# CONSULTE et se SURCHARGE dans l'accordéon « Avancé » de son étape (`ROADMAP §31.7`). La liste est
# LUE dans la table du curseur, jamais recopiée : un réglage qu'il écrira demain y entre seul.
from .utils.quality_presets import _PRESETS as _SLIDER_TABLE  # noqa: E402

SLIDER_WRITES = frozenset(name for by_position in _SLIDER_TABLE.values()
                          for values in by_position.values() for name in values)
for _p in PARAMS:
    if _p.name in SLIDER_WRITES:
        _p.advanced = True


# ── Ce que chaque réglage PÉRIME (pipeline, 2026-10-13 — `function_specs.PIPELINE`) ──────────
# Les réglages d'ENCODAGE périment la conversion ; ceux du POST-TRAITEMENT, le seul
# post-traitement (il repart de la conversion brute gardée : ×2 → ×4 ne reconvertit pas) ; le
# curseur rapide/qualité les deux — il écrit l'encodage et arbitre le tirage de l'agrandisseur.
# Posé en une règle : la liste des réglages du post-traitement est DÉRIVÉE du catalogue
# (`CROSS_APP_OPTIONS`), et un réglage d'encodage ajouté demain hérite de la bonne péremption.
from .utils.format_router import cross_app_fields  # noqa: E402

_ENHANCE_PARAMS = set(cross_app_fields())
for _p in PARAMS:
    if _p.type == 'hidden':
        # Le porteur de NATURE ne se règle pas, mais il change : l'arrivée du fichier d'une URL
        # la pose (`tasks._derive_media_type`), et une conversion faite pour une autre nature ne
        # vaut plus. Déclaré (2026-10-18) au lieu d'être sauté — `tests_process_watched` refuse
        # un réglage d'élément qui ne dit pas ce qu'il périme.
        _p.stales = ('convert',)
        continue
    _p.stales = (('enhance',) if _p.name in _ENHANCE_PARAMS
                 else ('convert', 'enhance') if _p.name == 'quality_intent'
                 else ('convert',))

PARAMS_JSON = schema_to_dicts(PARAMS)
GROUPS_JSON = groups_to_dicts(GROUPS)

# ── Réglages UTILISATEUR — dérivés du schéma (contrat 3 de `WAMA_VERIFICATION §8`, 2026-10-18) ──
# Le volet se retient en entier, comme celui de toutes les apps (2026-11-12 — sous l'ancienne
# règle du `dom_id`, seul le curseur se retenait). Le FORMAT de sortie qui VAUT se retient à part,
# PAR NATURE (`format_router.output_format_for`) ; la naissance d'une conversion écarte celui du
# volet (`views.apply_birth_settings`), et la nature est détectée, jamais retenue.
# La clé de stockage est celle de TOUTES les apps, `<domaine>.<nom>` d'un réglage retenu
# (`param_schema.setting_key`, bascule du 2026-11-12) : rien à déclarer ici.
