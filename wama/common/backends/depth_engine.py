"""Profondeur monoculaire (Depth Pro, ZoeDepth) — cycle de vie du modèle et inférence. AUCUN ORM.

Extrait de `cam_analyzer/utils/depth_estimator.py` le 2026-09-07 (coupe pur/ORM). Ce module
mélangeait deux natures : le chargement + l'inférence, qui ne touchent aucun modèle Django, et
l'orchestration de session (`session.cameras.all()`, `DepthFrame.objects`), qui ne fait que ça.
Seule la première peut suivre les backends vers le substrat transversal — c'était le dernier
des quatre « backends attachés » avec son jumeau de face_analyzer.

⚠ `settings` est lu ici, et ce n'est PAS une dépendance d'app : tous les backends lisent
`MODEL_PATHS`. La propriété qui rend un backend déplaçable est l'absence d'**ORM**, pas
l'absence de Django.

La partie ORM reste dans `utils/depth_estimator.py` et IMPORTE ce module — le sens de la
dépendance compte : l'orchestration connaît le moteur, jamais l'inverse.
"""
import logging
import math

import numpy as np
from django.conf import settings

from wama.common.external_sources import hf_platform_ref, hf_repo

logger = logging.getLogger(__name__)


# « Path d'abord, env vars ensuite, import après » (AGENTS.md §Ajout d'un nouveau modèle AI).
DEPTH_MODEL_ID = 'apple/DepthPro-hf'  # natif transformers, métrique + focale estimée, Apache-2.0
DEPTH_MODEL_DIR = (settings.MODEL_PATHS.get('vision', {}).get('depth')
                   or settings.AI_MODELS_DIR / "models" / "vision" / "depth-pro")

# Les modèles de profondeur que ce moteur sait charger — DÉCLARÉS, une ligne par modèle. La clé
# est celle du catalogue (`huggingface:<clé>`). Ajouté le 2026-09-28 : un banc sur les images du
# projet ENA (96 images, arbitres = rig connu, `CAM_ANALYZER_CHANGELOG` du jour) a montré que
# ZoeDepth-KITTI reproduit la FORME de la scène (profil de route à ±7 %) avec un facteur
# d'échelle constant, là où Depth Pro rend des cartes aberrantes sur ce rig grand-angle
# derrière vitrage. D'où le défaut.
#   • `metric_scale` : le modèle rend-il des mètres exploitables tels quels ? Sinon l'appelant
#     ANCRE l'échelle (hauteur de caméra du rig) — ce moteur ne le fait pas, il ne connaît pas
#     le véhicule ;
#   • `estimates_focal` : le post-traitement rend-il une focale ;
#   • `source_sizes` : ZoeDepth pad l'entrée, son post-traitement a besoin de la taille source ;
#   • `fp16_on_cuda` : demi-précision sur GPU (Depth Pro : oui ; ZoeDepth, 345 M : inutile) ;
#   • `max_depth` : la BORNE de profondeur à poser au chargement, quand celle que le dépôt publie est
#     fausse (None : celle du dépôt). `Intel/zoedepth-kitti` publie `{name: nyu, max_depth: 10}`, la
#     borne du modèle d'INTÉRIEUR ; ses auteurs entraînent et évaluent KITTI à 80 m. La carte entière y
#     est proportionnelle : ×8, rien d'autre (mesuré sur trois images ENA, 7,992 à 8,000). Corrigé le
#     2026-12-03 (décision de Fabien) ; avant, « mètres » faux partout (δ1 0,00 sur KITTI, DIODE, DDAD).
#     Corrigée, elle mesure en conduite pour une caméra avant (0,89 sur KITTI, 0,73 sur DDAD, jamais vu)
#     et PAS en intérieur (0,04) ni sur d'autres focales : `metric_scale` reste faux.
DEPTH_MODELS = {
    'depthpro': {
        'platform_ref': hf_platform_ref(DEPTH_MODEL_ID), 'dir': DEPTH_MODEL_DIR, 'label': 'Apple Depth Pro',
        'metric_scale': True, 'estimates_focal': True, 'source_sizes': False, 'fp16_on_cuda': True,
        'max_depth': None,
    },
    'zoedepth-kitti': {
        'platform_ref': 'huggingface:Intel/zoedepth-kitti', 'label': 'ZoeDepth (KITTI)',
        'dir': (settings.MODEL_PATHS.get('vision', {}).get('zoedepth')
                or settings.AI_MODELS_DIR / "models" / "vision" / "zoedepth"),
        'metric_scale': False, 'estimates_focal': False, 'source_sizes': True, 'fp16_on_cuda': False,
        'max_depth': 80.0,
    },
}
#   Revérifié pour l'anonymizer le 2026-11-25 (qualification : plan et rang, un CLASSEMENT) sur
#   ses images (visages en foule, rue SEQ08-01), arbitre = taille apparente d'objets de même
#   classe : paires bien classées ZoeDepth 96,2 % (1,1 s/image GPU), Depth Pro 96,3 % (6,7 s),
#   DA-V2 Small 93,1 % (0,3 s). Depth Pro ne s'impose que pour des MÈTRES (« à environ 10 m »).
#   ⚠ Les DURÉES ci-dessus sont démenties le 2026-12-01 par le banc rangé (`bench --task
#   depth-order`, WIDER FACE val, 120 images, 7 954 paires, chargement et chauffe hors temps) :
#   ZoeDepth 94,2 % en 0,37 s/image, Depth Pro 93,9 % en 0,21 s/image sur cette carte — même
#   qualité (bootstrap apparié), Depth Pro le PLUS RAPIDE. Le tirage « auto » de l'anonymizer le
#   lit désormais (`model_selector._without_costlier_twins`). Ce défaut-ci reste celui du
#   cam_analyzer, choisi pour son rig (Depth Pro aberrant derrière vitrage, banc du 28/09).
#   POURQUOI le 25/11 se trompait (remesuré le 2026-12-01 sur ses 23 images, processus neuf) : son
#   chronomètre englobait le CHARGEMENT, divisé par 23 images. Le premier `from transformers import
#   AutoModelForDepthEstimation` d'un processus coûte ~117 s (import + CUDA, à travers `/mnt/d`) ;
#   le banc chargeait Depth Pro EN PREMIER, qui l'a payé seul (≈ 129 s / 23 ≈ 6 s par image).
#   Une fois l'import fait : chargement Depth Pro 12 s, ZoeDepth 8 s ; par image 0,20 s contre
#   0,41 s ; pic mémoire graphique 3,7 Go contre 2,2. Ni un autre processus GPU, ni la taille des
#   images (326×580 à 2320×1304) n'y étaient pour quelque chose.
DEFAULT_DEPTH_MODEL = 'zoedepth-kitti'
#: Le modèle de ce moteur qui mesure en MÈTRES (`metric_scale`) — celui qu'une plage en mètres
#: exige quand le catalogue n'en propose aucun d'installé (anonymizer, 2026-12-01).
METRIC_DEPTH_MODEL = next(key for key, spec in DEPTH_MODELS.items() if spec['metric_scale'])
#: Le NOM de cette capacité au catalogue — déclaré au vocabulaire (`model_capabilities.METRIC_DEPTH`),
#: relu ici pour les lecteurs du moteur : la découverte l'écrit (`model_registry`), un tirage
#: l'exige (`requires`, l'anonymizer), le banc des mètres la départage (`detail['requirement']`).
from wama.common.utils.model_capabilities import METRIC_DEPTH as METRIC_CAPABILITY  # noqa: E402

# keep_loaded : un modèle de profondeur est coûteux à charger et identique pour toutes les
# caméras/analyses → cache module (chargé 1×, réutilisé), patron `yolopv2_segmenter._MODEL_CACHE`.
_MODEL_CACHE = {}   # (model_id, device) -> (processor, model)


def depth_model_spec(model_key=None) -> dict:
    """La déclaration d'un modèle (défaut : `DEFAULT_DEPTH_MODEL`). Clé inconnue → KeyError :
    un nom mal écrit ne doit pas retomber en silence sur un autre modèle."""
    return DEPTH_MODELS[model_key or DEFAULT_DEPTH_MODEL]


def catalog_key(model_key=None) -> str:
    """La clé de CATALOGUE d'un modèle de ce moteur (défaut : `DEFAULT_DEPTH_MODEL`) — ses lignes
    sont déclarées `huggingface:<clé>` (`model_registry._discover_depth_models`). Le chemin
    inverse, d'une clé de catalogue au modèle que le moteur charge, est celui de tous les
    backends : `backends.manager.backend_instance_for_key`, puis `MODEL_KEY` de l'instance."""
    return f'huggingface:{model_key or DEFAULT_DEPTH_MODEL}'


def is_available(model_key=None) -> bool:
    """Vrai si les poids du modèle sont présents sur disque (installés par la route du catalogue,
    ligne `huggingface:<clé>`)."""
    try:
        from pathlib import Path
        root = Path(depth_model_spec(model_key)['dir'])
        return root.exists() and any(root.rglob('*.safetensors'))
    except Exception:
        return False


def clear_model_cache():
    """Libère Depth Pro gardé en cache (keep_loaded) et rend la VRAM. À appeler avant une étape
    VRAM-critique (comme `yolopv2_segmenter.clear_model_cache`)."""
    global _MODEL_CACHE
    _MODEL_CACHE.clear()
    try:
        import gc
        import torch
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def load(device: str = 'cuda', model_key=None):
    """Charge un modèle de profondeur (keep_loaded) et retourne (processor, model, device_effectif).

    Pattern obligatoire (AGENTS.md §Ajout d'un nouveau modèle AI, corrigé le 2026-09-03) :
    `cache_dir=` passé à `from_pretrained`, et **jamais** de mutation d'environnement — elle
    emporterait les sous-dépendances du modèle hors du cache partagé (ROADMAP §5b).
    """
    spec = depth_model_spec(model_key)
    repo_id, cache = hf_repo(spec['platform_ref']), str(spec['dir'])

    import torch
    if device == 'cuda' and not torch.cuda.is_available():
        logger.warning("[profondeur] CUDA indisponible — repli CPU")
        device = 'cpu'

    _key = (repo_id, device)
    cached = _MODEL_CACHE.get(_key)
    if cached is not None:
        return cached[0], cached[1], device

    from transformers import AutoModelForDepthEstimation, AutoImageProcessor
    dtype = torch.float16 if (device == 'cuda' and spec['fp16_on_cuda']) else torch.float32
    # Chargé à la première frame quand `estimate_depth` vient avant tout `load()` du backend :
    # hors du travail, appris sous la clé du modèle (`weights_loading`, 2026-12-23).
    from .base import weights_loading
    with weights_loading(keys=[catalog_key(model_key)]):
        processor = AutoImageProcessor.from_pretrained(repo_id, cache_dir=cache)
        options = {}
        if spec['max_depth']:
            from transformers import AutoConfig
            config = AutoConfig.from_pretrained(repo_id, cache_dir=cache)
            config.bin_configurations = [{**bins, 'max_depth': spec['max_depth']}
                                         for bins in config.bin_configurations]
            options['config'] = config
        model = AutoModelForDepthEstimation.from_pretrained(
            repo_id, cache_dir=cache, torch_dtype=dtype, **options,
        ).to(device).eval()
    _MODEL_CACHE[_key] = (processor, model)
    logger.info(f"[profondeur] Chargé (cache) : {repo_id} sur {device}")
    return processor, model, device


def estimate_depth(frame_bgr, device: str = 'cuda', model_key=None):
    """Profondeur d'une frame BGR, le long de l'axe optique.

    Retourne (depth_m, focal_px) :
      - depth_m : ndarray HxW float32 — en MÈTRES si le modèle déclare `metric_scale`, sinon à un
        facteur d'échelle près que l'appelant ancre (cf. `DEPTH_MODELS`) ;
      - focal_px : focale estimée (pixels, résolution d'origine), ou None si le modèle n'en rend pas.
    Brique réutilisable (les autres usages profondeur §[E] la partagent).
    """
    import torch
    from PIL import Image
    import cv2

    spec = depth_model_spec(model_key)
    processor, model, device = load(device, model_key)
    h0, w0 = frame_bgr.shape[:2]
    image = Image.fromarray(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
    inputs = processor(images=image, return_tensors='pt')
    inputs = {k: (v.to(device=device, dtype=model.dtype) if hasattr(v, 'is_floating_point')
                  and v.is_floating_point() else (v.to(device) if hasattr(v, 'to') else v))
              for k, v in inputs.items()}
    with torch.no_grad():
        outputs = model(**inputs)
    extra = {'source_sizes': [(h0, w0)]} if spec['source_sizes'] else {}
    post = processor.post_process_depth_estimation(outputs, target_sizes=[(h0, w0)], **extra)[0]

    depth = post['predicted_depth']
    depth_m = depth.detach().float().cpu().numpy().astype(np.float32)
    def _scalar(x):
        if x is None:
            return None
        if hasattr(x, 'item'):
            try:
                return float(x.item())
            except Exception:
                return float(np.asarray(x).reshape(-1)[0])
        return float(x)

    if not spec['estimates_focal']:
        return depth_m, None
    focal_px = _scalar(post.get('focal_length', None))
    if not focal_px:
        # Selon la version transformers, seul l'angle de champ horizontal peut être fourni.
        fov_h = _scalar(post.get('field_of_view', None))
        if fov_h:
            focal_px = (w0 / 2.0) / math.tan(math.radians(fov_h) / 2.0)
    return depth_m, focal_px


def unload():
    """keep_loaded : ne libère PAS le cache (réutilisé sur les vues/analyses suivantes)."""
    return None
