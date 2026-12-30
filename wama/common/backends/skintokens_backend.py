"""SkinTokens (Tripo / VAST, MIT) — un objet 3D immobile → le même, avec un squelette. AUCUN ORM. ROADMAP §17ter.1, marche ④.

Le CODE est vendorisé (`manage.py install_library skintokens`, manifeste `manifests/libraries/skintokens.json`), avec un
correctif local (`patches/skintokens_local.diff`) : son paquet s'appelait `src`, comme celui de NAF, et les deux se seraient
heurtés dans un même worker ; l'attention passe par torch ; ses poids se lisent là où la route les a rangés, sans exécuter
ce qu'un fichier de poids contiendrait. Son Blender à lui n'est pas repris : l'objet se lit et s'écrit dans celui de WAMA
(`object3d.read_shape`, `write_skeleton`), qui garde matières et textures.

Le modèle écrit les os l'un après l'autre, puis ce que chacun tire de la peau, sur des points tirés au hasard de la surface :
chaque sommet reprend les poids des points voisins.
"""
import logging
from pathlib import Path
from typing import Optional

from django.conf import settings

from .rigging_base import RiggingBackend

logger = logging.getLogger(__name__)

TASK = 'rigging'
MODEL_KEY = 'huggingface:skintokens'
MODEL_DIR = Path(settings.MODEL_PATHS.get('vision', {}).get('skintokens')
                 or settings.AI_MODELS_DIR / 'models' / 'vision' / 'skintokens')
HF_REPO = 'VAST-AI/SkinTokens'
CODE_COMMIT = '273b691d35989d71cd17ff2895fdc735097b92d1'
#: Le modèle, l'encodeur de peau, et le dossier du réglage de Qwen3-0.6B (sa seule architecture : aucun de ses poids).
RIG = 'experiments/articulation_xl_quantization_256_token_4/grpo_1400.ckpt'
SKIN = 'experiments/skin_vae_2_10_32768/last.ckpt'
LANGUAGE = 'Qwen/Qwen3-0.6B'
_WEIGHTS = {'source': 'huggingface', 'repo': HF_REPO, 'revision': '79736cad0fd84de384d5eede659b4ebd24effe33'}
SKINTOKENS_FILES = [
    {'path': RIG, 'size': 1131603979, 'sha256': 'f4e4706a11cfb520cdde65156a0358545e4fbf8f36237aca01ea5e79d5cb5692',
     'origin': {**_WEIGHTS, 'file': RIG}},
    {'path': SKIN, 'size': 487311745, 'sha256': '4843f49e58afff88345806b94ca82e6cc9d8def6e7432e2853c677b154de0ed4',
     'origin': {**_WEIGHTS, 'file': SKIN}},
    {'path': f'{LANGUAGE}/config.json', 'size': 726,
     'sha256': '660db3b73d788119c04535e48cf9be5f55bc3100841a718637ae695b442f27dd',
     'origin': {'source': 'huggingface', 'repo': LANGUAGE, 'revision': 'c1899de289a04d12100db370d81485cdf75e47ca',
                'file': 'config.json'}},
]

#: Le tirage de ses auteurs (`demo.py`).
DRAW = {'max_length': 2048, 'top_k': 5, 'top_p': 0.95, 'temperature': 1.0, 'repetition_penalty': 2.0,
        'num_return_sequences': 1, 'num_beams': 10, 'do_sample': True}
#: La famille d'objets qu'il croit articuler : la plus générale, celle de sa démonstration.
FAMILY = 'articulation'
#: Combien d'os tirent un sommet au plus : ce que lisent un GLB et les moteurs de jeu.
INFLUENCES = 4


class SkinTokensBackend(RiggingBackend):
    """Objet 3D immobile → le même objet, articulé."""

    ENGINE = 'skintokens'
    VENDORED = True
    SUPPORTED_MODELS = ('skintokens',)
    REQUIRED_PACKAGES = ['torch', 'transformers', 'lightning', 'omegaconf', 'einops', 'diffusers', 'scipy', 'trimesh',
                         'addict']
    #: Mesuré le 2026-12-30 : 2,1 Go au plus haut (ses auteurs annoncent 14).
    recommended_vram_gb = 4.0
    description = "SkinTokens (Tripo, MIT) — donne un squelette à un objet 3D : personnage, animal, créature."

    def __init__(self):
        self._model = self._prepare = None

    def load(self, model: Optional[str] = None) -> bool:
        if self._model is not None:
            return True
        missing = [f['path'] for f in SKINTOKENS_FILES if not (MODEL_DIR / f['path']).exists()]
        if missing:
            raise RuntimeError(f"SkinTokens : {', '.join(missing)} absent(s) de {MODEL_DIR} — installer « SkinTokens » "
                               f"depuis le model manager (`pull_model {MODEL_KEY}`)")
        rig = self.import_vendored('skintokens.model.tokenrig').TokenRig.load_from_system_checkpoint(
            checkpoint_path=str(MODEL_DIR / RIG), places={'vae': str(MODEL_DIR / SKIN), 'llm': str(MODEL_DIR / LANGUAGE)})
        transform = self.import_vendored('skintokens.data.transform').Transform
        # `order` range les os d'un objet qui en a déjà : ici, jamais.
        self._prepare = transform.parse(**{key: value for key, value in rig.transform_config['predict_transform'].items()
                                           if key != 'order'})
        self._model = rig.to('cuda').eval()
        logger.info('[SkinTokens] chargé depuis %s', MODEL_DIR)
        return True

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def unload(self) -> None:
        self._model = self._prepare = None
        try:
            import gc
            import torch
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass

    def add_skeleton(self, work_object3d, output_path, seed=0, progress_callback=None) -> dict:
        """Le contrat (`rigging_base`)."""
        import numpy as np
        import torch
        from transformers import set_seed

        from wama.common.utils.object3d import read_shape, write_skeleton

        told = progress_callback or (lambda percent: None)
        shape = read_shape(work_object3d)
        told(10)
        self.load()
        told(25)
        asset_type = self.import_vendored('skintokens.rig_package.info.asset').Asset
        asset = asset_type(vertices=shape['vertices'].astype(np.float32), faces=shape['faces'])
        asset.build_normals()
        set_seed(int(seed or 0))                # le tirage des points (numpy) et celui des os (torch)
        self._prepare.apply(asset)
        sampled, normals = (torch.from_numpy(np.asarray(a)).float().to('cuda')
                            for a in (asset.sampled_vertices, asset.sampled_normals))
        with torch.inference_mode():
            drawn = self._model.generate(vertices=sampled, normals=normals, cls=FAMILY, **DRAW)
        told(85)
        skeleton = drawn.detokenize_output
        parents = [-1 if parent is None else int(parent) for parent in skeleton.parents]
        names = [name or f'bone_{number}' for number, name in enumerate(skeleton.joint_names or [None] * len(parents))]
        skin = asset_type.from_data(vertices=asset.vertices, faces=asset.faces, sampled_vertices=sampled.cpu().numpy(),
                                    sampled_skin=drawn.skin_pred.float().cpu().numpy(), parents=np.array(parents),
                                    joints=skeleton.joints).skin
        bones, weights = strongest(skin)
        write_skeleton(work_object3d, output_path, parents=parents, names=names, bones=bones, weights=weights,
                       joints=back(skeleton.joints, asset.vertices, shape['vertices']))
        told(100)
        return {'path': str(output_path), 'employed': {'seed': int(seed or 0)}, 'bones': len(parents)}


def strongest(skin):
    """Les `INFLUENCES` os qui tirent le plus chaque sommet, et leur part (de somme 1). Un sommet que rien ne tire suit la
    racine : il resterait sur place quand le reste bouge."""
    import numpy as np
    bones = np.argsort(-skin, axis=1)[:, :INFLUENCES]
    weights = np.clip(np.take_along_axis(skin, bones, axis=1), 0, None)
    held = weights.sum(1)
    weights[held <= 1e-6, 0], bones[held <= 1e-6, 0] = 1, 0
    return bones, weights / weights.sum(1, keepdims=True)


def back(points, small, real):
    """`points` du cube où le modèle range l'objet (`small`) ramenés à l'objet (`real`), dont les axes ne tournent pas."""
    import numpy as np
    low, size = small.min(0), np.ptp(small, axis=0).max()
    return (np.asarray(points, np.float64) - low) / size * np.ptp(real, axis=0).max() + real.min(0)
