"""
Anonymizer Model Configuration

Centralized configuration for all models used by the Anonymizer application.
Uses the centralized AI-models directory structure from settings.py.

Model structure:
    vision/
    ├── yolo/                    # YOLO models (Ultralytics)
    │   ├── classify/            # Classification models
    │   ├── detect/              # Detection models
    │   │   ├── faces/           # Face-specific detection
    │   │   ├── faces&plates/    # Face + Plate detection
    │   │   └── plates/          # License plate detection
    │   ├── obb/                 # Oriented Bounding Box
    │   ├── pose/                # Pose estimation
    │   └── segment/             # Segmentation models
    └── sam/                     # SAM models (Meta)
        └── sam3/                # SAM3 HuggingFace cache
"""

import os
import logging
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

#: Tâches admises pour flouter. C'est le SEUL filtre de capacité, et il se déclare : un
#: classifieur annonce des classes sans savoir les localiser (`yolo11l-cls` déclare `plate` —
#: l'assiette d'ImageNet) et le retenir ne produirait aucune boîte à flouter. UNE déclaration
#: (2026-10-07, déplacée de `model_selector`, qui importe `ultralytics` : `params.py` ne peut pas
#: en dépendre au démarrage) — la couverture « auto », la vue et le select la lisent.
#: `zero-shot-object-detection` (2026-11-19) : la détection à VOCABULAIRE OUVERT — un modèle qui
#: localise ce qu'une description nomme (LocateAnything-3B, le seul au catalogue ce jour-là). Le
#: mode borne le menu : un modèle qui exige un prompt n'apparaît qu'en mode Description
#: (`app_modes.mode_model_filter`) ; la couverture des classes ne le retient pas (aucune classe).
DETECTION_TASKS = ('detect', 'segment', 'zero-shot-object-detection')

#: Taille de l'ENSEMBLE par classe selon le curseur de précision (2026-10-10) — arbitrage de
#: l'app, déclaré : anonymiser, c'est ne rien rater ; chaque modèle de plus sur une classe
#: rattrape des objets que les autres ratent (plaques : un détecteur seul ≤ 59,5 %, deux 64,6 %)
#: au prix d'une passe. Paliers inclusifs du curseur 0-100 ; au-delà du dernier, `MODELS_PER_CLASS_MAX`.
MODELS_PER_CLASS_STEPS = ((33, 1), (66, 2))
MODELS_PER_CLASS_MAX = 3

#: PLANCHER DE RAPPEL du curseur (2026-10-11) — arbitrage de l'app, déclaré : la vitesse ne
#: départage que les détecteurs qui trouvent au moins cette part de ce que trouve le meilleur de
#: la classe. Sans lui, « Rapide » retenait pour les visages un modèle 2-en-1 qui en trouve 2,6 %
#: (le plus rapide du lot) : pour anonymiser, ce n'est pas un réglage rapide, c'est une fuite.
RECALL_FLOOR = 0.9


def models_per_class_for(precision_level) -> int:
    """Modèles par classe pour ce cran de précision (« Rapide » : un seul, comme avant)."""
    try:
        value = int(precision_level)
    except (TypeError, ValueError):
        value = 50
    for ceiling, size in MODELS_PER_CLASS_STEPS:
        if value <= ceiling:
            return size
    return MODELS_PER_CLASS_MAX


#: DOMAINE du select de modèle : par TÂCHE, jamais par source (route F4b ⑤, 2026-10-07). Mesuré
#: avant de basculer, une fois la mise en page et la détection ouverte sorties de `detect` : les
#: 32 mêmes modèles que l'ancien domaine `source='anonymizer'`, tous servis (`backend_for_key`).
MODEL_SPEC = {'task': ','.join(DETECTION_TASKS)}

#: DOMAINE du select du modèle de PROFONDEUR de la qualification (2026-11-28, `ROADMAP §17quater`
#: étape 4) : la tâche du catalogue — ce que le select propose et ce que « auto » tire
#: (`auto_model.model_for_task`).
DEPTH_TASK = 'depth-estimation'
DEPTH_SPEC = {'task': DEPTH_TASK}
#: …et ce que « auto » EXIGE du modèle tiré (2026-12-01, décision de Fabien : la profondeur floutée
#: se règle en MÈTRES) : une profondeur en mètres (capacité `metric_depth` du catalogue). Le select
#: liste toute la tâche — un modèle désigné reste un choix de l'utilisateur, la plage le dit alors
#: sans effet ; le lancement (`tasks.depth_model_key`) et la prévision sous le select lisent ceci.
from wama.common.backends.depth_engine import METRIC_CAPABILITY  # noqa: E402  (le nom, au moteur)
DEPTH_RESOLUTION = {'requires': [METRIC_CAPABILITY]}

# =============================================================================
# DESCRIPTIONS (source unique par-app — le registre les LIT, ne les hardcode plus ;
# cf. REMOVAL_LEDGER R9). DEUX champs SÉPARÉS (format de référence = transcriber) :
#   'short' → one-liner sous le select (SANS VRAM : le JS l'append depuis vram_gb catalogue)
#   'long'  → paragraphe AUTONOME (overlay ⓘ), peut citer la VRAM en prose.
# =============================================================================

REGISTRY_MODEL_DESCRIPTIONS = {
    'sam3': {
        'short': "SAM3 (Meta) — segmentation from a text prompt.",
        'long': "SAM3 (Meta, Segment Anything 3): open-vocabulary segmentation driven by a free "
                "text prompt (e.g. “blur all faces and license plates”) instead of fixed YOLO "
                "classes. ~3 GB VRAM. Requires a configured HuggingFace token.",
    },
}

# =============================================================================
# MODEL PATHS CONFIGURATION
# =============================================================================

# Get centralized paths from settings
MODEL_PATHS = getattr(settings, 'MODEL_PATHS', {})

# Vision models root
VISION_ROOT = MODEL_PATHS.get('vision', {}).get('root',
    settings.AI_MODELS_DIR / "models" / "vision")

# YOLO models directory (all types: detect, segment, pose, classify, obb)
YOLO_ROOT = MODEL_PATHS.get('vision', {}).get('yolo',
    settings.AI_MODELS_DIR / "models" / "vision" / "yolo")

# SAM models directory
SAM_ROOT = MODEL_PATHS.get('vision', {}).get('sam',
    settings.AI_MODELS_DIR / "models" / "vision" / "sam")

# SAM3 specific directory (HuggingFace cache structure: models--facebook--sam3/)
SAM3_DIR = SAM_ROOT / "models--facebook--sam3"

# Ensure directories exist
for dir_path in [VISION_ROOT, YOLO_ROOT, SAM_ROOT, SAM3_DIR]:
    Path(dir_path).mkdir(parents=True, exist_ok=True)

# =============================================================================
# YOLO MODEL TYPES
# =============================================================================

# YOLO model types and their subdirectories
YOLO_TYPES = {
    'detect': {
        'description': 'Object detection',
        'suffix': '',
        'specialties': ['faces', 'faces&plates', 'plates'],
    },
    'segment': {
        'description': 'Instance segmentation',
        'suffix': '-seg',
        'specialties': [],
    },
    'pose': {
        'description': 'Pose estimation',
        'suffix': '-pose',
        'specialties': [],
    },
    'classify': {
        'description': 'Image classification',
        'suffix': '-cls',
        'specialties': [],
    },
    'obb': {
        'description': 'Oriented bounding box',
        'suffix': '-obb',
        'specialties': [],
    },
}

# =============================================================================
# PROVENANCE DES POIDS TIERS (déclarée, jamais inférée d'un nom de fichier)
# =============================================================================

# Clé = préfixe du nom de fichier du poids ; valeur = `platform_ref` du dépôt d'ORIGINE, vérifié
# dépôt par dépôt (passe provenance/licences du 2026-08-12, `backfill_platform_refs`). La
# découverte (model_registry) la pose sur ModelInfo.platform_ref → catalogue AIModel →
# provenance/licences. Les poids ultralytics standard (yolo11*, yolov8n…) viennent des
# releases GitHub, et la série yolov8*_face_plate_* n'a pas de dépôt établi : ils restent
# SANS provenance, à dessein — un vide ici est une provenance non établie, pas un oubli.
# (yolopv2 / yolov12 ont une provenance GitHub, portée par leur manifeste, pas ici.)
YOLO_WEIGHTS_PLATFORM_REF = {
    'license-plate-finetune-v1': 'huggingface:morsetechlab/yolov11-license-plate-detection',
    'face_yolov8m-seg_60': 'huggingface:jags/yolov8_model_segmentation-set',
    # Le nom PUBLIÉ par le dépôt (2026-11-06) : le fichier s'appelait `yolo11l_face_plate_signs.pt`,
    # renommé à la main avant la chaîne d'installation — même sha256 que `yolo11l_panoramax.pt`.
    # La clé de catalogue suit le nom (`succession.rekey`), le motif du composant le désigne enfin.
    'yolo11l_panoramax': 'huggingface:Panoramax/detect_face_plate_sign',
}


# =============================================================================
# DÉTECTEURS HORS ULTRALYTICS (2026-10-10) — déclarés ICI, catalogués par la découverte
# =============================================================================

#: Détecteurs IMAGE PAR IMAGE servis par un backend commun (`FrameDetectionBackend`) — la clé
#: est l'identifiant de catalogue (`anonymizer:<clé>`) et celui que le backend déclare servir.
#: Entrés après le banc des plaques en caméra embarquée basse résolution (2026-10-10, détail
#: `wama/common/backends/egoblur_backend.py`) : les YOLO plaques installés y plafonnaient à 20 %
#: de rappel, EgoBlur atteint 59,5 %, RT-DETR 40 %, et leur union 64,6 %.
#:   `dir_key` : dossier de `MODEL_PATHS['vision']` ; `file` : poids posé à la main (EgoBlur,
#:   distribué par formulaire) ; `platform_ref` : dépôt tiré par le geste « Installer » du catalogue.
FRAME_DETECTORS = {
    'egoblur-lp-gen1': {
        'name': 'EgoBlur license plates (gen1)',
        'engine': 'torchscript',
        'classes': ['license_plate'],
        'dir_key': 'egoblur', 'file': 'ego_blur_lp_gen1.jit',
        'repo': 'https://github.com/facebookresearch/EgoBlur', 'license': 'Apache-2.0',
        'vram_gb': 2.0,
        'short': "EgoBlur (Meta) — licence plates, dashcam video.",
        'long': "EgoBlur (Meta, Apache-2.0): a licence-plate detector trained to ANONYMISE dashcam "
                "video, tuned to miss nothing. Best recall measured on low-resolution vehicle "
                "cameras (59.5 % of the plates of nearby vehicles, against 20 % for the YOLO plate "
                "models), 42 ms per frame. Weights distributed by Meta through a form: drop them "
                "in the `vision/egoblur` folder.",
    },
    'egoblur-face-gen1': {
        'name': 'EgoBlur faces (gen1)',
        'engine': 'torchscript',
        'classes': ['face'],
        'dir_key': 'egoblur', 'file': 'ego_blur_face_gen1.jit',
        'repo': 'https://github.com/facebookresearch/EgoBlur', 'license': 'Apache-2.0',
        'vram_gb': 2.0,
        'short': "EgoBlur (Meta) — faces, dashcam video.",
        'long': "EgoBlur (Meta, Apache-2.0): a face detector trained to ANONYMISE, tuned to miss "
                "nothing. Returns at most 100 faces per frame: a dense crowd saturates it. Weights "
                "distributed by Meta through a form: drop them in the `vision/egoblur` folder.",
    },
    'rtdetr-v2-license-plate': {
        'name': 'RT-DETR v2 license plates',
        'engine': 'transformers',
        'classes': ['license_plate'],
        'dir_key': 'object_detection', 'platform_ref': 'huggingface:justjuu/rtdetr-v2-license-plate-detection',
        'vram_gb': 1.0,
        'short': "RT-DETR v2 — licence plates (transformers).",
        'long': "RT-DETR v2 fine-tuned on licence plates (Apache-2.0): 40 % recall on "
                "low-resolution vehicle cameras, 69 ms per frame. Its errors differ from "
                "EgoBlur's: together they find 64.6 % of the plates — an ensemble complement for "
                "anonymisation.",
    },
}


def frame_detector_dir(spec: dict) -> Path:
    """Dossier des poids d'un détecteur de `FRAME_DETECTORS` (déclaré dans `MODEL_PATHS`)."""
    return Path(MODEL_PATHS.get('vision', {}).get(spec['dir_key'])
                or Path(VISION_ROOT) / spec['dir_key'])


for _spec in FRAME_DETECTORS.values():
    frame_detector_dir(_spec).mkdir(parents=True, exist_ok=True)


def platform_ref_for_yolo_weight(filename: str) -> str:
    """`platform_ref` du dépôt d'origine d'un poids YOLO, ou '' si la provenance n'est pas établie."""
    stem = Path(filename).stem
    for prefix, platform_ref in YOLO_WEIGHTS_PLATFORM_REF.items():
        if stem.startswith(prefix):
            return platform_ref
    return ''


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================


def get_yolo_root() -> Path:
    """Get the YOLO models root directory."""
    return Path(YOLO_ROOT)


def get_yolo_type_dir(model_type: str) -> Path:
    """
    Get the directory for a specific YOLO model type.

    Args:
        model_type: One of 'detect', 'segment', 'pose', 'classify', 'obb'

    Returns:
        Path to the model type directory
    """
    if model_type not in YOLO_TYPES:
        raise ValueError(f"Unknown YOLO type: {model_type}. Available: {list(YOLO_TYPES.keys())}")

    type_dir = get_yolo_root() / model_type
    type_dir.mkdir(parents=True, exist_ok=True)
    return type_dir


def get_yolo_specialty_dir(model_type: str, specialty: str) -> Path:
    """
    Get the directory for a YOLO specialty model.

    Args:
        model_type: e.g., 'detect'
        specialty: e.g., 'faces', 'faces&plates', 'plates'

    Returns:
        Path to the specialty directory
    """
    type_dir = get_yolo_type_dir(model_type)
    specialty_dir = type_dir / specialty
    specialty_dir.mkdir(parents=True, exist_ok=True)
    return specialty_dir


def get_sam_root() -> Path:
    """Get the SAM models root directory."""
    return Path(SAM_ROOT)


def get_sam3_dir() -> Path:
    """Get the SAM3 models directory (HuggingFace cache)."""
    return Path(SAM3_DIR)


def ensure_yolo_directories():
    """Create all YOLO model directories."""
    for model_type, config in YOLO_TYPES.items():
        type_dir = get_yolo_type_dir(model_type)
        for specialty in config.get('specialties', []):
            (type_dir / specialty).mkdir(parents=True, exist_ok=True)


def infer_model_type(model_name: str) -> str:
    """
    Infer YOLO model type from model name.

    Args:
        model_name: Name of the model file (e.g., 'yolo11n-seg.pt')

    Returns:
        Model type string ('detect', 'segment', 'pose', 'classify', 'obb')
    """
    if '-seg' in model_name:
        return 'segment'
    elif '-pose' in model_name:
        return 'pose'
    elif '-cls' in model_name:
        return 'classify'
    elif '-obb' in model_name:
        return 'obb'
    elif any(x in model_name for x in ['yolov', 'yolo1']):
        return 'detect'

    return 'detect'  # Default


def get_model_path(model_type: str, model_name: str, specialty: str = None) -> Path:
    """
    Get the full path for a YOLO model.

    Args:
        model_type: One of 'detect', 'segment', 'pose', 'classify', 'obb'
        model_name: Model filename (e.g., 'yolo11n.pt')
        specialty: Optional specialty subdirectory (e.g., 'faces')

    Returns:
        Full path to the model file
    """
    if specialty:
        base_dir = get_yolo_specialty_dir(model_type, specialty)
    else:
        base_dir = get_yolo_type_dir(model_type)

    return base_dir / model_name


def list_available_yolo_models() -> dict:
    """
    List all available YOLO models with their info.

    Returns:
        Dictionary with model info grouped by type
    """
    result = {}
    yolo_root = get_yolo_root()

    for model_type in YOLO_TYPES.keys():
        type_dir = yolo_root / model_type
        if not type_dir.exists():
            continue

        models = []

        # Get models directly in the type directory
        for model_file in type_dir.glob('*.pt'):
            models.append({
                'name': model_file.name,
                'type': model_type,
                'specialty': None,
                'path': str(model_file),
                'size': model_file.stat().st_size,
            })

        for model_file in type_dir.glob('*.onnx'):
            models.append({
                'name': model_file.name,
                'type': model_type,
                'specialty': None,
                'path': str(model_file),
                'size': model_file.stat().st_size,
                'format': 'onnx',
            })

        # Check specialty subdirectories
        for subdir in type_dir.iterdir():
            if subdir.is_dir():
                specialty = subdir.name
                for model_file in subdir.glob('*.pt'):
                    models.append({
                        'name': model_file.name,
                        'type': model_type,
                        'specialty': specialty,
                        'path': str(model_file),
                        'size': model_file.stat().st_size,
                    })

                for model_file in subdir.glob('*.onnx'):
                    models.append({
                        'name': model_file.name,
                        'type': model_type,
                        'specialty': specialty,
                        'path': str(model_file),
                        'size': model_file.stat().st_size,
                        'format': 'onnx',
                    })

        if models:
            result[model_type] = sorted(models, key=lambda x: x['size'])

    return result


# =============================================================================
# LEGACY COMPATIBILITY
# =============================================================================

# For backward compatibility with existing code
def get_legacy_yolo_root() -> Path:
    """Get the legacy YOLO models root (for migration)."""
    return settings.AI_MODELS_DIR / "anonymizer" / "models--ultralytics--yolo"


def get_legacy_sam3_dir() -> Path:
    """Get the legacy SAM3 models directory (for migration)."""
    return settings.AI_MODELS_DIR / "anonymizer" / "models--facebook--sam3"
