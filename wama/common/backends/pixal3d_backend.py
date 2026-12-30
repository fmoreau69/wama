"""Pixal3D (Tencent ARC, MIT) — une photo détourée → objet 3D à matières, plus fidèle à la photo. AUCUN ORM. ROADMAP §17ter.1.

Bâti sur TRELLIS.2 : mêmes étapes, mêmes extensions, même export, d'où `Trellis2Backend`. Ce qu'il ajoute : chaque case du
volume lit le pixel de la photo où elle se projette. Il lui faut donc l'ANGLE DE VUE de l'appareil. Ses auteurs l'estiment par
MoGe-2, dont les poids sont non commerciaux : il n'est pas chargé, `_view_angle` le remplace.

Le CODE est vendorisé (`manifests/libraries/pixal3d.json`), avec un correctif (`patches/pixal3d_local.diff` : aucun détourage
chargé). Il requiert `naf` (Valeo.ai, Apache-2.0), qui agrandit les descripteurs de la photo : `torch.hub` le tirait au premier
usage, il se range par la route, et son correctif (`patches/naf_torch_attention.diff`) remplace `natten`, une extension à
compiler, par l'attention de torch (sorties égales à 1e-6 près, 2026-12-30).

⚠ `nvdiffrast`, qui pose la texture, est sous licence NVIDIA : recherche et évaluation NON commerciales.
"""
import math
from pathlib import Path

from django.conf import settings

from .trellis2_backend import TRELLIS2_FILES, Trellis2Backend

MODEL_KEY = 'huggingface:pixal3d'
MODEL_DIR = Path(settings.MODEL_PATHS.get('vision', {}).get('pixal3d')
                 or settings.AI_MODELS_DIR / 'models' / 'vision' / 'pixal3d')
HF_REPO = 'TencentARC/Pixal3D'
REVISION = 'b0cb2e1b794cab9aa0ac38a95d794a4d9337437f'
ENCODER = 'facebook/dinov3-vitl16-pretrain-lvd1689m'
#: Tailles et empreintes publiées par le Hub (LFS), petits fichiers mesurés le 2026-12-30 à ce commit. Les poids `_mv`
#: (plusieurs photos aux caméras connues) ne sont pas déclarés : ce moteur en lit une.
_FILES = (
    ('pipeline.json', 4068,
     '1647217de06e32477702d14895e826fea73497d94537b809a53637f13482a237'),
    ('ckpts/ss_flow_img_dit_1_3B_64_bf16.json', 503,
     '2b3ef4c63b72a3de8adf745bd9d9d36b7960bdd7ba3740a6fa4d18fea6c475dd'),
    ('ckpts/ss_flow_img_dit_1_3B_64_bf16.safetensors', 5359822584,
     '6d0147bb347eb61fa81c304cc68c7fd69d447e91870357a549b47e1d0fd77242'),
    ('ckpts/ss_dec_conv3d_16l8_fp16.json', 245,
     '646781293f1cda74720de85d1cef50a957fb4aebd9a4bd014e454e32f2330ac5'),
    ('ckpts/ss_dec_conv3d_16l8_fp16.safetensors', 147591972,
     '1c76d4a40519aa2d711cc263a8404105231ac26db31d946bed48b84fee79009a'),
    ('ckpts/shape_dec_next_dc_f16c32_fp16.json', 678,
     '5f1b856dffce79466fb18f5f0eefc08f08c673b24b3c05b20359c0b6d318a209'),
    ('ckpts/shape_dec_next_dc_f16c32_fp16.safetensors', 948490494,
     'e3b718d3e43e4f8780e9a24ac6fff231811a67e3b058e336e10fe654c911d581'),
    ('ckpts/slat_flow_img2shape_dit_1_3B_512_bf16.json', 535,
     '2f7b736e8535aae96e7c41e8d123c24a14ee809fc25bea76eeac72643d21b997'),
    ('ckpts/slat_flow_img2shape_dit_1_3B_512_bf16.safetensors', 5546764048,
     '63569838c1da93f010e2fa805b202ecf802cc758830230abac202a81b70e5b45'),
    ('ckpts/slat_flow_img2shape_dit_1_3B_1024_bf16.json', 535,
     'f47fca56311959a643e8cfd2750229a2c53cbab0027406d8426cd564ce4fb5bc'),
    ('ckpts/slat_flow_img2shape_dit_1_3B_1024_bf16.safetensors', 5546764048,
     '3e6d1df0e62bc5bc863320d1d63d6b996235eef4abb8b851e878c88f316369f1'),
    ('ckpts/tex_dec_next_dc_f16c32_fp16.json', 705,
     '22074e4ab5b28e2b72d33a3fe61bf416134b89e12d0fc5c729f37da75da0c4d1'),
    ('ckpts/tex_dec_next_dc_f16c32_fp16.safetensors', 948458812,
     '97ea69addea2ecd9312910f5f548234665eef51c088386180b7cd5b258645e3c'),
    ('ckpts/slat_flow_imgshape2tex_dit_1_3B_1024_bf16.json', 535,
     'f18455729d08d2ce7ef809f947ffa47f6f468b3bcf8a86473e8c326e80128ac2'),
    ('ckpts/slat_flow_imgshape2tex_dit_1_3B_1024_bf16.safetensors', 5546960656,
     '65df179ad02f9e92bc18335d7861fadd95f268e6249217352468dd83cb79d1d0'),
)
PIXAL3D_FILES = [
    {'path': path, 'size': size, 'sha256': sha256,
     'origin': {'source': 'huggingface', 'repo': HF_REPO, 'revision': REVISION, 'file': path}}
    for path, size, sha256 in _FILES
] + [f for f in TRELLIS2_FILES if f['origin']['repo'] == ENCODER] + [
    {'path': 'naf_release.pth', 'size': 2664431, 'sha256': 'c096c1ab2217a5c3ac136365f721685e2201379cb69d509cfb0261183847c98f',
     'origin': {'source': 'github', 'release': 'valeoai/NAF:model', 'file': 'naf_release.pth'}}]

PIPELINES = {1024: '1024_cascade', 1536: '1536_cascade'}
RESOLUTION = 1024
#: Comment chaque étape lit la photo : son côté en pixels, celui du volume, et la taille des descripteurs agrandis.
READINGS = {'ss': (512, 16, None), 'shape_512': (512, 32, 512), 'shape_1024': (1024, 64, 512), 'tex_1024': (1024, 64, 1024)}
#: L'angle de vue supposé d'une photo d'objet, en degrés.
VIEW_ANGLE = 30.0


#: Jusqu'où une photo prise de haut (ou de bas) penche l'objet, en degrés ; et à quelle distance du sol, en part de la taille
#: de l'objet, un point le touche encore.
MOST_TILT, TOUCHING = 50.0, 0.015


def standing_turn(points):
    """La rotation (4 × 4) qui pose l'objet sur ses appuis, hauteur en Y ; l'identité s'il n'en a pas de nets.

    Le modèle rend l'objet dans le repère de l'APPAREIL : une photo prise de haut le rend penché d'autant. Parmi les faces de
    l'enveloppe tournées vers le bas, on retient celle où l'objet repose le plus largement (quatre roues, quatre pieds)."""
    import numpy as np
    from scipy.spatial import ConvexHull, QhullError

    down, still = np.array([0.0, -1.0, 0.0]), np.eye(4)
    try:
        hull = ConvexHull(points)
    except QhullError:
        return still
    corners, size, best, widest = np.asarray(points)[hull.vertices], np.ptp(points, axis=0).max(), None, 0.0
    normals = hull.equations[hull.equations[:, :3] @ down > np.cos(np.radians(MOST_TILT))][:, :3]
    for normal in np.unique(normals.round(3), axis=0):
        normal = normal / np.linalg.norm(normal)
        height = corners @ normal
        feet = corners[height > height.max() - TOUCHING * size]
        side = np.cross(normal, [1.0, 0.0, 0.0])
        side /= np.linalg.norm(side)
        try:
            area = ConvexHull(np.c_[feet @ side, feet @ np.cross(normal, side)]).volume if len(feet) > 2 else 0.0
        except QhullError:                                                  # des appuis alignés : une arête, pas un sol
            continue
        if area > widest:
            best, widest = normal, area
    if best is None or widest < 0.1 * ConvexHull(corners[:, [0, 2]]).volume:
        return still
    axis, cosine = np.cross(best, down), best @ down
    cross = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    still[:3, :3] += cross + cross @ cross / (1 + cosine)
    return still


class Pixal3DBackend(Trellis2Backend):
    """Photo détourée → maillage GLB à matières, chaque case du volume lisant son pixel."""

    KEY, NAME, WEIGHTS, FILES = MODEL_KEY, 'Pixal3D', MODEL_DIR, PIXAL3D_FILES
    PIPELINES, RESOLUTION = PIPELINES, RESOLUTION
    ENGINE = 'pixal3d'
    SUPPORTED_MODELS = ('pixal3d',)
    REQUIRED_PACKAGES = [*Trellis2Backend.REQUIRED_PACKAGES, 'einops']
    description = ('Pixal3D (Tencent ARC, MIT) — une photo détourée → objet 3D avec ses matières, fidèle à la photo ; plausible, '
                   'non métrique. Texture posée par nvdiffrast (NVIDIA, usage non commercial).')
    recommended_vram_gb = 18.0
    STEPS = {'sample_sparse_structure': 25, 'sample_shape_slat': 45, 'get_proj_cond_shape': 50, 'sample_tex_slat': 75}
    TURN = ((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1))

    def _build(self, weights: Path):
        import torch
        self.import_vendored('pixal3d.modules.attention.config').set_backend('sdpa')
        self.import_vendored('pixal3d.modules.sparse.config').set_attn_backend('sdpa')
        pipeline = self.import_vendored('pixal3d.pipelines.pixal3d_image_to_3d').Pixal3DImageTo3DPipeline.from_pretrained(
            str(weights))
        naf = self.import_vendored('src.model.naf').NAF()
        naf.load_state_dict(torch.load(weights / 'naf_release.pth', map_location='cpu', weights_only=True))
        reader = self.import_vendored('pixal3d.trainers.flow_matching.mixins.image_conditioned_proj').DinoV3ProjFeatureExtractor
        encoder = None
        for stage, (side, grid, enlarged) in READINGS.items():
            reading = reader(str(weights / ENCODER), image_size=side, grid_resolution=grid,
                             use_naf_upsample=enlarged is not None, naf_target_size=enlarged).eval()
            encoder = reading.model = encoder or reading.model          # le même encodeur aux quatre étapes, gardé une fois
            reading.naf_model = naf.eval().requires_grad_(False)
            setattr(pipeline, f'image_cond_model_{stage}', reading)
        return pipeline

    def _view_angle(self, image) -> float:
        return VIEW_ANGLE

    def _reading(self, image) -> dict:
        """La caméra : son angle, et la distance d'où l'objet, recadré, remplit la photo."""
        angle = math.radians(self._view_angle(image))
        return {'camera_params': {'camera_angle_x': angle, 'distance': 0.5 / math.tan(angle / 2), 'mesh_scale': 1.0}}

    def _placed(self, made):
        made = super()._placed(made)
        made.apply_transform(standing_turn(made.vertices))
        return made
