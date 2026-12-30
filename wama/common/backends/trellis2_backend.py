"""TRELLIS.2 (Microsoft, MIT) — une photo détourée → objet 3D à matières (GLB). AUCUN ORM. ROADMAP §17ter.1, marche ②.

Le CODE est vendorisé (`manage.py install_library trellis2`, manifeste `manifests/libraries/trellis2.json`), avec un
correctif local (`patches/trellis2_local.diff`) : l'encodeur d'image se lit à côté des autres poids, aucun détourage n'est
chargé (RMBG-2.0 est non commercial ; la photo arrive déjà détourée), et l'attention creuse sait passer par torch. Ses quatre extensions CUDA
(`cumesh`, `flex_gemm`, `nvdiffrast`, `o_voxel`) se construisent par la route, avec le compilateur qu'elles requièrent
(`cuda_toolchain`). ⚠ `nvdiffrast`, qui pose la texture, est sous licence NVIDIA : recherche et évaluation NON commerciales.

Les POIDS viennent de trois dépôts du Hub (`TRELLIS2_FILES`, pilote `files`), chacun rangé sous son propre nom comme
`Pipeline.from_pretrained` les cherche ; l'encodeur DINOv3 est à accès accordé (jeton du Hub).

Flash Attention n'est pas nécessaire. L'attention pleine savait déjà passer par torch, la creuse seulement par Flash Attention
ou xformers, et le xformers du venv est construit sans CUDA (essayé le 2026-12-30) : la variante torch vient de Pixal3D (MIT).
"""
import logging
from pathlib import Path
from typing import Optional

from django.conf import settings

from .image_to_3d_base import ImageTo3DBackend

logger = logging.getLogger(__name__)

MODEL_KEY = 'huggingface:trellis2'
MODEL_DIR = Path(settings.MODEL_PATHS.get('vision', {}).get('trellis2')
                 or settings.AI_MODELS_DIR / 'models' / 'vision' / 'trellis2')
HF_REPO = 'microsoft/TRELLIS.2-4B'
#: (dépôt du Hub, commit, ((fichier, taille, empreinte), …)) — tailles et empreintes publiées par le Hub (LFS), les petits
#: fichiers mesurés le 2026-12-30 à ce commit. Les encodeurs du dépôt ne servent qu'à l'entraînement : pas déclarés.
_SOURCES = (
    ('microsoft/TRELLIS.2-4B', 'af44b45f2e35a493886929c6d786e563ec68364d', (
        ('pipeline.json', 4186,
         '222c359ab1ed9bc6735a640a34f95d47f8681b9bc4aaa101bfb80274676253c6'),
        ('ckpts/ss_flow_img_dit_1_3B_64_bf16.json', 467,
         '6cdfb636854f60ffcadd8c49244169cd449f34c5ccdb55b5ff7c04678f9c399e'),
        ('ckpts/ss_flow_img_dit_1_3B_64_bf16.safetensors', 2584426920,
         'ca01377c485bec418076d38ee80166d32dc776d744f2553b835cba1e97a7abf6'),
        ('ckpts/shape_dec_next_dc_f16c32_fp16.json', 678,
         '5f1b856dffce79466fb18f5f0eefc08f08c673b24b3c05b20359c0b6d318a209'),
        ('ckpts/shape_dec_next_dc_f16c32_fp16.safetensors', 948490494,
         'e3b718d3e43e4f8780e9a24ac6fff231811a67e3b058e336e10fe654c911d581'),
        ('ckpts/slat_flow_img2shape_dit_1_3B_512_bf16.json', 458,
         'ddbd7a1d34ce9a8e7af2f6ef9ae686d9ab49f69e62dacb98d8409b511cdbd5e2'),
        ('ckpts/slat_flow_img2shape_dit_1_3B_512_bf16.safetensors', 2584574424,
         'ec5e0917ef9b7e25ad51dffc7d19687a42019871f94239f2fa7f86264c55b70f'),
        ('ckpts/slat_flow_img2shape_dit_1_3B_1024_bf16.json', 458,
         '7ebd6d367393f52fee9e92c2b3d727a9026a338549c6a6fa84c7ea122140ffdd'),
        ('ckpts/slat_flow_img2shape_dit_1_3B_1024_bf16.safetensors', 2584574424,
         '07cd0596f634c5adc1890023d16023afc5eed02fb84b22bb23aff5bf0030fbbd'),
        ('ckpts/tex_dec_next_dc_f16c32_fp16.json', 705,
         '22074e4ab5b28e2b72d33a3fe61bf416134b89e12d0fc5c729f37da75da0c4d1'),
        ('ckpts/tex_dec_next_dc_f16c32_fp16.safetensors', 948458812,
         '97ea69addea2ecd9312910f5f548234665eef51c088386180b7cd5b258645e3c'),
        ('ckpts/slat_flow_imgshape2tex_dit_1_3B_512_bf16.json', 458,
         '3093796257a62f838d2e5578ac4580ca3b7d88d10b87d348065d3fdfcc4c2077'),
        ('ckpts/slat_flow_imgshape2tex_dit_1_3B_512_bf16.safetensors', 2584672728,
         '8371aa1c5d13be79dcd5ddfd2cf3835e902e204dc34427169a1c702828e1a94d'),
        ('ckpts/slat_flow_imgshape2tex_dit_1_3B_1024_bf16.json', 458,
         '31f4fdad9974930e5e9324ac9dfb6ef7de6b30cea51854ba515ef827a8d353b2'),
        ('ckpts/slat_flow_imgshape2tex_dit_1_3B_1024_bf16.safetensors', 2584672728,
         '580401269059a339b8318ab9ced459a13ba63391721c83a6c383198c29e77686'),
    )),
    ('microsoft/TRELLIS-image-large', '25e0d31ffbebe4b5a97464dd851910efc3002d96', (
        ('ckpts/ss_dec_conv3d_16l8_fp16.json', 245,
         '646781293f1cda74720de85d1cef50a957fb4aebd9a4bd014e454e32f2330ac5'),
        ('ckpts/ss_dec_conv3d_16l8_fp16.safetensors', 147591972,
         '1c76d4a40519aa2d711cc263a8404105231ac26db31d946bed48b84fee79009a'),
    )),
    ('facebook/dinov3-vitl16-pretrain-lvd1689m', 'ea8dc2863c51be0a264bab82070e3e8836b02d51', (
        ('config.json', 745,
         '135ecd23e34a70b6fbed8b083fdecb319b7e3a54e3d849258bbe4ddcf1783bb5'),
        ('model.safetensors', 1212559808,
         'dcb2e45127cccbf1601e5f42fef165eea275c8e5213197e8dcf3f48822718179'),
        ('LICENSE.md', 7503,
         '25d122eb8f5b880fd23c736fb6ea8018ee45c12237e00b8a86d14c653904999e'),
    )),
)
TRELLIS2_FILES = [
    {'path': file if repo == HF_REPO else f'{repo}/{file}', 'size': size, 'sha256': sha256,
     'origin': {'source': 'huggingface', 'repo': repo, 'revision': revision, 'file': file}}
    for repo, revision, files in _SOURCES for file, size, sha256 in files]

#: La finesse se choisit parmi les volumes que le modèle a appris (côté, en cases) ; au-dessus de 512 il part d'une forme
#: grossière et l'affine. `RESOLUTION` : celle de ses auteurs, quand personne ne l'a réglée.
PIPELINES = {512: '512', 1024: '1024_cascade', 1536: '1536_cascade'}
RESOLUTION = 1024
#: Ce que l'objet garde à l'export : ses faces, et le côté de sa texture. Le code amont en laisse un million, en 4096 : des
#: fichiers de cent mégaoctets, pour un objet qu'on pose dans une scène.
FACES, TEXTURE = 300_000, 2048


def _going_home(network):
    """La descente de la carte de `network`, sans copie : ses poids ne changent pas, ceux de la mémoire vive sont toujours
    bons. Le code amont les recopiait à chaque étape, et le processus passait de 15 à plus de 30 Go (mesuré le 2026-12-30)."""
    at_home = [(held, held.data) for held in network.parameters()]

    def cpu():
        for held, data in at_home:
            held.data = data
        return network
    return cpu


class Trellis2Backend(ImageTo3DBackend):
    """Photo détourée → maillage GLB, avec sa couleur, son métal et sa rugosité. Un modèle bâti sur ce code (Pixal3D) en
    reprend tout, sauf ce qu'il déclare et son chargement (`_build`)."""

    #: Ce qu'un modèle de la famille déclare : ses poids, son nom, ce que son pipeline sait remplir.
    KEY, NAME, WEIGHTS, FILES = MODEL_KEY, 'TRELLIS.2', MODEL_DIR, TRELLIS2_FILES
    PIPELINES, RESOLUTION = PIPELINES, RESOLUTION

    ENGINE = 'trellis2'
    VENDORED = True
    SUPPORTED_MODELS = ('trellis2',)
    REQUIRED_PACKAGES = ['torch', 'transformers', 'trimesh', 'cv2', 'easydict', 'plyfile', 'zstandard', 'cumesh',
                         'flex_gemm', 'nvdiffrast', 'o_voxel']
    recommended_vram_gb = 14.0
    description = ('TRELLIS.2 (Microsoft, MIT) — une photo détourée → objet 3D avec ses matières ; plausible, non métrique. '
                   'Texture posée par nvdiffrast (NVIDIA, usage non commercial).')

    #: Où en est l'objet quand une étape du pipeline finit (il n'en dit rien lui-même) — `load` les y accroche.
    STEPS = {'sample_sparse_structure': 25, 'sample_shape_slat': 50, 'sample_shape_slat_cascade': 55, 'sample_tex_slat': 75}

    #: La rotation (4 × 4) du repère du modèle à celui d'un GLB, si l'export ne la fait pas.
    TURN = None

    def __init__(self):
        self._pipeline = None
        self._told = lambda percent: None

    def _weights_dir(self) -> Path:
        missing = [f['path'] for f in self.FILES if not (self.WEIGHTS / f['path']).exists()]
        if missing:
            raise RuntimeError(f"{self.NAME} : {', '.join(missing[:3])}… absent(s) de {self.WEIGHTS} — installer "
                               f"« {self.NAME} » depuis le model manager (`pull_model {self.KEY}`)")
        return self.WEIGHTS

    def _build(self, weights: Path):
        # Les deux réglages d'attention se lisent à l'APPEL : les poser après l'import suffit, sans variable de processus.
        self.import_vendored('trellis2.modules.attention.config').set_backend('sdpa')
        self.import_vendored('trellis2.modules.sparse.config').set_attn_backend('sdpa')
        pipelines = self.import_vendored('trellis2.pipelines.trellis2_image_to_3d')
        return pipelines.Trellis2ImageTo3DPipeline.from_pretrained(str(weights))

    def load(self, model: Optional[str] = None) -> bool:
        if self._pipeline is not None:
            return True
        weights = self._weights_dir()
        pipeline = self._build(weights)
        # `low_vram` (défaut amont) : chaque réseau ne monte sur la carte que le temps de son étape.
        pipeline.cuda()
        readers = [value for name, value in vars(pipeline).items() if name.startswith('image_cond_model')]
        for network in (*pipeline.models.values(), *(r if hasattr(r, 'parameters') else r.model for r in readers)):
            network.cpu = _going_home(network)
        for step, percent in self.STEPS.items():
            setattr(pipeline, step, self._telling(getattr(pipeline, step), percent))
        self._pipeline = pipeline
        logger.info('[%s] chargé depuis %s', self.NAME, weights)
        return True

    @property
    def is_loaded(self) -> bool:
        return self._pipeline is not None

    def unload(self) -> None:
        self._pipeline = None
        try:
            import gc
            import torch
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass

    def reconstruct_object(self, work_image, output_path, other_views=None, resolution=None, seed=0,
                           progress_callback=None) -> dict:
        """Le contrat (`image_to_3d_base`) : UNE photo, DÉTOURÉE — sans fond transparent, rien ne dit où est l'objet, et le
        modèle sculpterait le décor. `resolution` : ramenée au volume appris le plus proche au-dessus (`PIPELINES`)."""
        import numpy as np
        from PIL import Image

        (image_path,) = self.views(work_image, other_views)
        image = Image.open(image_path)
        if image.mode != 'RGBA' or np.asarray(image)[:, :, 3].min() == 255:
            raise ValueError("ce modèle lit une photo détourée (fond transparent) : détourer l'objet d'abord")
        told = self._told = progress_callback or (lambda percent: None)
        side = next((s for s in sorted(self.PIPELINES) if s >= int(resolution or self.RESOLUTION)), max(self.PIPELINES))
        self.load()
        told(10)
        mesh = self._pipeline.run(image, seed=int(seed or 0), pipeline_type=self.PIPELINES[side], **self._reading(image))[0]
        told(80)
        from o_voxel.postprocess import to_glb
        made = to_glb(
            vertices=mesh.vertices, faces=mesh.faces, attr_volume=mesh.attrs, coords=mesh.coords, attr_layout=mesh.layout,
            voxel_size=mesh.voxel_size, aabb=[[-0.5, -0.5, -0.5], [0.5, 0.5, 0.5]], decimation_target=FACES,
            texture_size=TEXTURE, remesh=True, remesh_band=1, remesh_project=0)
        made = self._placed(made)
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        made.export(output_path)
        told(100)
        return {'path': str(output_path), 'employed': {'resolution': side, 'seed': int(seed or 0)}}

    def _reading(self, image) -> dict:
        """Ce que le pipeline demande de plus sur la photo."""
        return {}

    def _placed(self, made):
        """L'objet dans le repère d'un GLB : debout, hauteur en Y."""
        if self.TURN is not None:
            made.apply_transform(self.TURN)
        return made

    def _telling(self, step, percent):
        """L'étape `step`, qui dit `percent` au rappel du lancement en cours quand elle a fini."""
        def played(*args, **kwargs):
            result = step(*args, **kwargs)
            self._told(percent)
            return result
        return played
