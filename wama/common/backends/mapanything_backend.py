"""MapAnything (Meta et CMU, Apache-2.0) — des photos d'un lieu → sa forme en 3D, en mètres. AUCUN ORM. ROADMAP §17ter.1, marche ⑥.

Le CODE est vendorisé (`manage.py install_library mapanything`, qui amène `uniception`, les briques de son réseau) : DINOv2,
son lecteur d'images, vient de la copie livrée avec lui, jamais de `torch.hub` (`patches/uniception_local_dinov2.diff`). Ses
POIDS sont ceux que Meta publie sous Apache-2.0 (`facebook/map-anything-apache`) ; les autres sont réservés à la recherche.

Le modèle rend, pour chaque photo, un point du lieu par pixel et la place de l'appareil. Chaque photo devient ici une nappe :
une grille posée sur ces points, la photo pour texture, trouée là où le modèle doute ou saute d'un objet à son fond.
"""
import logging
import math
from pathlib import Path
from typing import Optional

from django.conf import settings

from .place_reconstruction_base import PlaceReconstructionBackend

logger = logging.getLogger(__name__)

TASK = 'place-reconstruction'
MODEL_KEY = 'huggingface:map-anything-apache'
MODEL_DIR = Path(settings.MODEL_PATHS.get('vision', {}).get('mapanything')
                 or settings.AI_MODELS_DIR / 'models' / 'vision' / 'mapanything')
HF_REPO = 'facebook/map-anything-apache'
CODE_COMMIT = 'b9e220cd778b8559e8a868a553bc6890e684ae94'
_WEIGHTS = {'source': 'huggingface', 'repo': HF_REPO, 'revision': '00f9c245bbcb60522d1ed7f9e9d88462c6e3f38a'}
MAPANYTHING_FILES = [
    {'path': 'config.json', 'size': 5776, 'sha256': '65701d09d99ed37a21d295f0d138978b3d584ab3bccdbcb4a2853da212b676c5',
     'origin': {**_WEIGHTS, 'file': 'config.json'}},
    {'path': 'model.safetensors', 'size': 4914062480,
     'sha256': 'fa06c0fdccefc5048e072c85935d5789b1e36b307f3859033c17f9dcb9fd5201',
     'origin': {**_WEIGHTS, 'file': 'model.safetensors'}},
]

#: Combien de triangles un lieu garde au plus, toutes photos ensemble : la texture porte le détail, pas les faces.
FACES = 1_500_000


class MapAnythingBackend(PlaceReconstructionBackend):
    """Photos d'un lieu → ses nappes texturées, en mètres, d'aplomb."""

    ENGINE = 'mapanything'
    VENDORED = True
    SUPPORTED_MODELS = ('map-anything-apache',)
    REQUIRED_PACKAGES = ['torch', 'torchvision', 'hydra', 'omegaconf', 'jaxtyping', 'einops', 'huggingface_hub', 'safetensors',
                         'cv2', 'trimesh']
    recommended_vram_gb = 16.5             # 11 Go pour 12 photos, 16,2 pour 60 (mesuré le 2026-12-30)
    description = ("MapAnything (Meta, Apache-2.0) — les photos d'un lieu → ce lieu en 3D, à l'échelle : une pièce, une rue, "
                   "un carrefour. Ce qu'aucune photo ne montre reste vide.")

    def __init__(self):
        self._model = None

    def load(self, model: Optional[str] = None) -> bool:
        if self._model is not None:
            return True
        missing = [f['path'] for f in MAPANYTHING_FILES if not (MODEL_DIR / f['path']).exists()]
        if missing:
            raise RuntimeError(f"MapAnything : {', '.join(missing)} absent(s) de {MODEL_DIR} — installer « MapAnything » "
                               f"depuis le model manager (`pull_model {MODEL_KEY}`)")
        network = self.import_vendored('mapanything.models.mapanything.model').MapAnything
        self._model = network.from_pretrained(str(MODEL_DIR), strict=True).to('cuda').eval()
        logger.info('[MapAnything] chargé depuis %s', MODEL_DIR)
        return True

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def unload(self) -> None:
        self._model = None
        try:
            import gc
            import torch
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass

    def reconstruct_place(self, work_image, output_path, other_views=None, progress_callback=None) -> dict:
        """Le contrat (`place_reconstruction_base`)."""
        import numpy as np
        import torch
        import trimesh

        photos = self.views(work_image, other_views)
        told = progress_callback or (lambda percent: None)
        self.load()
        told(20)
        views = self.import_vendored('mapanything.utils.image').load_images([str(p) for p in photos])
        if len(views) != len(photos):
            raise ValueError(f'{len(photos) - len(views)} photo(s) illisible(s) (attendu : JPEG ou PNG)')
        with torch.inference_mode():
            seen = [{name: view[name][0].float().cpu().numpy() for name in ('pts3d', 'mask', 'img_no_norm', 'camera_poses')}
                    for view in self._model.infer(views, memory_efficient_inference=True)]
        told(75)
        height, width = seen[0]['mask'].shape[:2]
        step = max(1, math.ceil(math.sqrt(2 * height * width * len(seen) / FACES)))
        turn, scene = upright([view['camera_poses'] for view in seen]), trimesh.Scene()
        for number, view in enumerate(seen):
            sheet = sheet_of(view['pts3d'] @ turn.T, view['mask'].reshape(height, width) > 0.5, view['img_no_norm'], step)
            if sheet is not None:
                scene.add_geometry(sheet, node_name=f'photo_{number + 1}')
        if not scene.geometry:
            raise ValueError("aucune surface sûre dans ces photos : en prendre qui se recouvrent, nettes et bien éclairées")
        # Le point bas : le centile, pas le minimum — un seul point égaré enfoncerait le lieu entier.
        points = np.concatenate([sheet.vertices for sheet in scene.geometry.values()])
        for sheet in scene.geometry.values():
            sheet.vertices = sheet.vertices - [0, np.percentile(points[:, 1], 1), 0]
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        scene.export(output_path)
        told(100)
        size = np.percentile(points, 99, axis=0) - np.percentile(points, 1, axis=0)
        return {'path': str(output_path), 'employed': {'views': len(photos)}, 'size': [round(float(side), 2) for side in size]}


def upright(cameras):
    """La rotation (3 × 3) du repère du modèle, celui du premier appareil (Y vers le bas, Z devant), à celui d'un GLB, d'aplomb.

    Qui photographie tient l'appareil penché vers le haut ou le bas, presque jamais de côté : l'axe LARGEUR de chaque photo est
    horizontal. La verticale est la direction la plus perpendiculaire à tous ces axes ; quand les photos regardent toutes du
    même côté, ils ne la disent pas seuls, et la hauteur moyenne des photos tranche."""
    import numpy as np
    wide = np.array([camera[:3, 0] for camera in cameras], np.float64)
    high = -np.array([camera[:3, 1] for camera in cameras], np.float64).mean(0)
    up = np.linalg.solve(wide.T @ wide + 0.01 * len(wide) * np.eye(3), high)
    up /= np.linalg.norm(up)
    ahead = np.array([0.0, 0.0, 1.0]) - up[2] * up
    if np.linalg.norm(ahead) < 0.1:                     # le premier appareil regarde droit en bas ou en haut
        ahead = up[2] * (np.array([0.0, 1.0, 0.0]) - up[1] * up)
    ahead /= np.linalg.norm(ahead)
    return np.array([np.cross(ahead, up), up, -ahead])


def sheet_of(points, sure, photo, step):
    """La nappe d'une photo : une grille d'un point tous les `step` pixels, sans les cases où un pixel n'est pas `sure` ;
    None s'il n'en reste rien."""
    import numpy as np
    import trimesh
    from PIL import Image

    height, width = sure.shape
    rows, columns = np.arange(0, height, step), np.arange(0, width, step)
    across, down = np.meshgrid(columns, rows)
    kept = np.array([[sure[r:r + step + 1, c:c + step + 1].all() for c in columns[:-1]] for r in rows[:-1]], bool) \
        if step > 1 else sure[:-1, :-1] & sure[1:, :-1] & sure[:-1, 1:] & sure[1:, 1:]
    corner = (np.arange(len(rows) - 1)[:, None] * len(columns) + np.arange(len(columns) - 1))[kept]
    if not len(corner):
        return None
    below, right = corner + len(columns), corner + 1
    faces = np.concatenate([np.c_[corner, below, right], np.c_[right, below, below + 1]])
    used, faces = np.unique(faces, return_inverse=True)
    material = trimesh.visual.material.PBRMaterial(
        baseColorTexture=Image.fromarray((np.clip(photo, 0, 1) * 255).astype(np.uint8)), metallicFactor=0.0, roughnessFactor=1.0,
        doubleSided=True)
    # `uv` : l'origine de trimesh est en bas de l'image ; son export la remet en haut.
    uv = np.c_[(across.ravel() + 0.5) / width, 1 - (down.ravel() + 0.5) / height][used]
    return trimesh.Trimesh(vertices=points[down.ravel(), across.ravel()][used], faces=faces.reshape(-1, 3), process=False,
                           visual=trimesh.visual.TextureVisuals(uv=uv, material=material))
