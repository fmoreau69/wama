import os
import logging
from typing import List

from .model_config import get_yolo_root

#: Racine des poids YOLO (`vision/yolo/`, `model_config`) — là où le pilote `yolo` de la route les
#: range. Rien ne s'y télécharge ici (2026-11-06) : un poids absent s'installe par la route.
MODELS_ROOT = str(get_yolo_root())

# Types de modèles disponibles
MODEL_TYPES = ['detect', 'segment', 'classify', 'pose', 'obb']

# Supported model file extensions
MODEL_EXTENSIONS = ['.pt', '.onnx']

logger = logging.getLogger(__name__)


#: Anciennes valeurs de `model_to_use` qui ne sont pas un fichier YOLO.
_LEGACY_IDS = {'sam3_vit_h': 'sam3'}


def catalogue_key_for(value) -> str:
    """La CLÉ de catalogue d'une valeur de `model_to_use`, ou '' si elle est vide / « auto » /
    introuvable. C'est l'espace du select depuis la route F4b ⑤ (2026-10-07 : domaine par TÂCHE,
    clés entières — `anonymizer:yolo:x.pt`). Lit aussi tout ce qu'une surface d'avant a écrit :
    l'identifiant sans source (`yolo:x.pt`, `sam3`, brique commune `catalog_key`), et les chemins
    d'avant le 2026-09-27 (`detect/faces/x.pt`, `x.pt`) — le fichier est unique au catalogue.
    PLUSIEURS valeurs (une liste, 2026-12-21 — le plan d'essais) ne désignent aucun modèle à elles
    seules : '' — chaque variation porte le sien (`single_value`)."""
    from wama.common.utils.auto_model import is_auto, single_value
    from wama.common.utils.model_keys import catalog_key
    from wama.model_manager.models import AIModel
    value = single_value(value)
    if not value or is_auto(value):
        return ''
    value = _LEGACY_IDS.get(str(value).strip(), str(value).strip())
    key = catalog_key(value, 'anonymizer')
    if AIModel.objects.filter(model_key=key).exists():
        return key
    legacy = 'anonymizer:yolo:' + value.replace('\\', '/').rsplit('/', 1)[-1]
    return legacy if AIModel.objects.filter(model_key=legacy).exists() else ''


def catalogue_id_for(value) -> str:
    """L'identifiant (sans la source) de la même valeur — ce que gardent la clé d'ETA et la
    console, comme l'identifiant garde le nom de fichier dans les autres apps (route F4b ⑤)."""
    from wama.common.utils.model_keys import model_id
    return model_id(catalogue_key_for(value))


def model_path_for(value):
    """Chemin disque du modèle choisi pour un élément, ou None en automatique. Le catalogue
    porte le chemin (`local_path`) ; une valeur qu'il ne connaît pas retombe sur la recherche
    historique par nom de fichier (`get_model_path`)."""
    from wama.common.utils.auto_model import is_auto
    from wama.model_manager.models import AIModel
    if is_auto(value):
        return None
    key = catalogue_key_for(value)
    m = AIModel.objects.filter(model_key=key).first() if key else None
    if m and m.local_path:
        return m.local_path
    # Repli historique par NOM DE FICHIER : une clé (`anonymizer:yolo:x.pt`) ou un identifiant
    # (`yolo:x.pt`) n'en sont pas un — on lui passe le fichier, un chemin d'avant reste intact.
    from wama.common.utils.model_keys import model_id
    raw = model_id(str(value).strip())
    return get_model_path(raw[len('yolo:'):] if raw.startswith('yolo:') else raw)


def get_model_path(filename: str) -> str:
    """
    Retourne le chemin absolu d'un modèle YOLO.
    Supporte les formats PyTorch (.pt) et ONNX (.onnx).

    Une RÉSOLUTION, jamais un téléchargement (2026-11-06) : le repli `auto_download_model` tirait
    un poids officiel absent par une adresse figée, sans empreinte, hors de la route. Un modèle
    absent s'installe par la route avant d'être lu (`ctx.ensure_model`, `spec_for_catalog_row`).

    Recherche dans l'ordre:
    1. Chemin direct si path contient des séparateurs (type/specialty/model.pt)
    2. Si type/model.pt n'existe pas, recherche dans les sous-dossiers de type/
    3. Racine MODELS_ROOT
    4. Sous-dossiers par type (detect/, segment/, etc.)
    5. Sous-dossiers spécialisés (detect/faces/, detect/faces&plates/, etc.)

    Args:
        filename: Nom du fichier modèle. Formats acceptés:
            - 'model.pt' ou 'model.onnx' (recherche dans tous les dossiers)
            - 'detect/model.pt' (recherche dans le type detect et ses sous-dossiers)
            - 'detect/faces/model.pt' (chemin exact avec spécialité)

    Returns:
        Chemin absolu vers le fichier modèle
    """
    def is_model_file(path: str) -> bool:
        """Check if path is a valid model file."""
        return os.path.isfile(path) and any(path.endswith(ext) for ext in MODEL_EXTENSIONS)

    # Si le chemin contient déjà un séparateur, utiliser directement
    if '/' in filename or '\\' in filename:
        path = os.path.join(MODELS_ROOT, filename.replace('/', os.sep))
        if is_model_file(path):
            return path

        # Si le chemin est type/model.pt (un seul séparateur) et n'existe pas,
        # rechercher dans les sous-dossiers de type/
        parts = filename.replace('\\', '/').split('/')
        if len(parts) == 2:
            model_type, model_name = parts
            type_dir = os.path.join(MODELS_ROOT, model_type)
            if os.path.isdir(type_dir):
                # Rechercher dans les sous-dossiers spécialisés
                for subdir in os.listdir(type_dir):
                    subdir_path = os.path.join(type_dir, subdir)
                    if os.path.isdir(subdir_path):
                        specialty_path = os.path.join(subdir_path, model_name)
                        if is_model_file(specialty_path):
                            logger.info(f"Model found in specialty folder: {subdir}/{model_name}")
                            return specialty_path
        return path

    # Rechercher d'abord dans la racine (compatibilité ascendante)
    root_path = os.path.join(MODELS_ROOT, filename)
    if is_model_file(root_path):
        return root_path

    # Rechercher dans les sous-dossiers par type
    for model_type in MODEL_TYPES:
        type_dir = os.path.join(MODELS_ROOT, model_type)

        # Vérifier directement dans le dossier type
        type_path = os.path.join(type_dir, filename)
        if is_model_file(type_path):
            return type_path

        # Rechercher dans les sous-dossiers spécialisés (faces/, faces&plates/, etc.)
        if os.path.isdir(type_dir):
            for subdir in os.listdir(type_dir):
                subdir_path = os.path.join(type_dir, subdir)
                if os.path.isdir(subdir_path):
                    specialty_path = os.path.join(subdir_path, filename)
                    if is_model_file(specialty_path):
                        return specialty_path

    # Si non trouvé, retourner le chemin racine (pour compatibilité)
    logger.warning(f"Model {filename} not found — install it through the model manager")
    return root_path

def get_yolo_class_choices(model_filename: str = "yolov8n.pt"):
    """
    Les classes d'un modèle YOLO, lues au CATALOGUE (`capabilities.classes`, que la découverte
    tire des métadonnées des poids, dans l'ordre de leurs index) — jamais en chargeant le modèle
    (2026-11-06 : la page de l'anonymizer chargeait `yolov8n.pt` à chaque ouverture, et le
    retéléchargeait hors de la route s'il manquait).
    """
    from wama.model_manager.models import AIModel
    row = AIModel.objects.filter(model_key=catalogue_key_for(model_filename)).only(
        'capabilities').first()
    names = (row.capabilities or {}).get('classes') if row is not None else None
    if not names:
        # Valeurs par défaut si le catalogue ne connaît pas le modèle
        return [('0', 'Face'), ('1', 'Plate')]
    return [(str(index), str(name).capitalize()) for index, name in enumerate(names)]

#: Les cibles de CONFIDENTIALITÉ, en tête de ce qu'on propose de flouter.
PRIVACY_CLASSES = ('face', 'plate')


def get_all_class_choices():
    yolo_choices = get_yolo_class_choices()

    fixed_classes = [(name, name.capitalize()) for name in PRIVACY_CLASSES]
    all_classes = fixed_classes + [
        (lbl, lbl) for _, lbl in yolo_choices if lbl.lower() not in ['face', 'plate']
    ]
    return all_classes


def list_available_models() -> List[str]:
    """
    List model files available in AI-models/anonymizer/models--ultralytics--yolo directory.
    Returns filenames from root directory only (for backward compatibility).
    """
    if not os.path.isdir(MODELS_ROOT):
        return []
    return sorted([
        f for f in os.listdir(MODELS_ROOT)
        if os.path.isfile(os.path.join(MODELS_ROOT, f)) and f.endswith('.pt') and not f.startswith('.')
    ])


# `list_models_by_type` et `get_model_choices_grouped` RETIRÉES le 2026-09-27 : les menus de
# modèle de l'anonymizer (volet et modale) viennent du CATALOGUE (source `catalog`, bornée par le
# mode, groupée par tâche) — ces listes par DOSSIER n'avaient plus d'appelant (REMOVAL_LEDGER R76).
