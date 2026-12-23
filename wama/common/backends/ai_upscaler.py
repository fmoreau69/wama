"""
AI Upscaler module - Simplified integration of QualityScaler for Django.

This module provides a simplified interface to AI upscaling models
based on the QualityScaler project by Djdefrag.

Original: https://github.com/Djdefrag/QualityScaler
License: MIT
"""

import os
import cv2
import numpy as np
from typing import Optional, Tuple
import logging

from wama.common.backends.base import BaseModelBackend

logger = logging.getLogger(__name__)

#: Modèles que ce backend sait exécuter — LITTÉRAL au niveau module, la forme que lit
#: l'inventaire (`backend_inventory`, par AST) pour départager deux backends d'un même moteur.
#: ⚠ S'appelait `MODELS_INFO` jusqu'au 2026-09-30, et n'était donc lu par personne : tant
#: qu'`AIUpscaler` était le SEUL backend `onnxruntime`, la règle « un seul candidat » suffisait.
#: Le 29/09, un second backend `onnxruntime` est arrivé (Supra2-IMG) — la résolution des 7
#: upscalers est tombée à None (règle 3 : plusieurs candidats, aucun ne déclare le modèle), et
#: l'upscale d'image de l'enhancer avec elle. Mesuré en portant l'agrandissement de sortie.
#: La branche « config centralisée » qui précédait ce littéral était MORTE : elle importait un
#: `.model_config` qui n'existe pas dans le substrat (constat du 21/09, cf. `__init__`).
SUPPORTED_MODELS = {  # wama:redondance-ok — même inventaire que enhancer/utils/model_config (un backend n'importe pas son app)
    'RealESR_Gx4': {
        'scale': 4,
        'vram_usage': 2.5,
        'description': 'Fast general-purpose 4x upscaler',
        'file': 'RealESR_Gx4_fp16.onnx'
    },
    'RealESR_Animex4': {
        'scale': 4,
        'vram_usage': 2.5,
        'description': 'Fast anime-oriented 4x upscaler',
        'file': 'RealESR_Animex4_fp16.onnx'
    },
    'BSRGANx2': {
        'scale': 2,
        'vram_usage': 0.75,
        'description': 'High-quality 2x upscaler',
        'file': 'BSRGANx2_fp16.onnx'
    },
    'BSRGANx4': {
        'scale': 4,
        'vram_usage': 0.75,
        'description': 'High-quality 4x upscaler',
        'file': 'BSRGANx4_fp16.onnx'
    },
    'RealESRGANx4': {
        'scale': 4,
        'vram_usage': 2.5,
        'description': 'Highest quality 4x upscaler (slow)',
        'file': 'RealESRGANx4_fp16.onnx'
    },
    'IRCNN_Mx1': {
        'scale': 1,
        'vram_usage': 4.0,
        'description': 'Medium denoising (no upscaling)',
        'file': 'IRCNN_Mx1_fp16.onnx'
    },
    'IRCNN_Lx1': {
        'scale': 1,
        'vram_usage': 4.0,
        'description': 'Strong denoising (no upscaling)',
        'file': 'IRCNN_Lx1_fp16.onnx'
    },
    # ── Modèles INSTALLÉS par la chaîne de prospection (2026-10-06) ──────────────────────
    # L'entrée NOMME le modèle (la clé de cette table est l'identifiant que `backend_for_model`
    # compare) et désigne sa ligne de catalogue, `model_key` — le champ de `pyannote_diarizer`,
    # qui sert de même un modèle déclaré et un modèle installé. RIEN d'autre : son facteur
    # (`capabilities.scale`), sa VRAM et son fichier (composant `model`) sont au REGISTRE, lus au
    # chargement. Les sept modèles ci-dessus portent leurs faits ici parce qu'ils tournent sans
    # base (converter, repli d'aide de l'enhancer) ; un modèle installé, lui, n'existe que par
    # sa ligne — les recopier ferait une seconde vérité.
    'onnx-community/swin2SR-realworld-sr-x4-64-bsrgan-psnr-ONNX': {
        'model_key': 'huggingface:onnx-community/swin2SR-realworld-sr-x4-64-bsrgan-psnr-ONNX',
    },
    # Poids publiés dans une VERSION GitHub (pilote `github`, 2026-10-07) : la clé de cette table
    # est l'identifiant que compare `backend_for_model` — le DERNIER segment de la clé
    # `github:owner/repo:tag`, donc le tag (`model_keys.backend_model_id`).
    '4xNomosUni_span_multijpg': {
        'model_key': 'github:Phhofm/models:4xNomosUni_span_multijpg',
    },
    # Restauration 1x (bruit, compression, flou léger) — tâche `denoise` par décision de Fabien
    # (2026-10-10) : le jugement du LLM variait d'un passage à l'autre.
    '1xgaterv3_r_restore': {
        'model_key': 'github:Phhofm/models:1xgaterv3_r_restore',
    },
}


def _default_models_dir() -> str:
    """Dossier des poids ONNX : `settings.MODEL_PATHS['upscaling']['onnx']` (posé UNE fois au
    démarrage), repli sur l'ancien chemin historique hors Django."""
    try:
        from django.conf import settings
        d = settings.MODEL_PATHS.get('upscaling', {}).get('onnx')
        if d:
            return str(d)
    except Exception:
        pass
    from wama.settings import BASE_DIR
    return os.path.join(BASE_DIR, 'AI-models', 'enhancer', 'onnx')


def _catalogued_facts(model_key: str) -> dict:
    """`{scale, vram_usage}` d'un agrandisseur INSTALLÉ, lus sur sa ligne de catalogue : le
    facteur est sa capacité `scale` (posée par le manifeste — `role_utils.enforce_task_facts`),
    la VRAM celle du registre. Un modèle sans ligne, ou sans facteur, LÈVE en le disant : le
    tuilage en dépend, et un facteur deviné rendrait une image découpée faux."""
    from wama.common.utils.model_components import ComponentsUnavailable
    from wama.model_manager.models import AIModel
    row = AIModel.objects.filter(model_key=model_key).only('capabilities', 'vram_gb').first()
    if row is None:
        raise ComponentsUnavailable(f"{model_key} : absent du catalogue")
    scale = (row.capabilities or {}).get('scale')
    if not scale:
        raise ValueError(f"{model_key} : aucune capacité `scale` au catalogue — le manifeste du "
                         f"modèle doit la porter (rôle `model`, puis Valider)")
    return {'scale': int(scale), 'vram_usage': float(row.vram_gb or 0.0)}


def _declared_padding(model_path: str) -> int:
    """Multiple auquel l'entrée doit être COMPLÉTÉE, tel que le modèle le DÉCLARE dans son
    `preprocessor_config.json` (`do_pad` + `pad_size`), 0 sinon — à côté du graphe ou à la racine
    du snapshot (`onnx/model.onnx`).

    Vécu le 2026-10-14 (Swin2SR, au banc DIV2K puis dans l'app) : un transformeur à fenêtres
    découpe l'image en carreaux de 8 px — une entrée 510×339 tombait sur `Reshape
    /swin2sr/patch_unembed` et onnxruntime levait. Le prétraitement d'origine
    (`Swin2SRImageProcessor`) complète en symétrique vers le bas et la droite ; on fait de même,
    et la sortie est recadrée. Les agrandisseurs convolutifs ne déclarent rien : inchangés."""
    import json
    from pathlib import Path
    graph = Path(model_path)
    for folder in (graph.parent, graph.parent.parent):
        config = folder / 'preprocessor_config.json'
        if config.is_file():
            try:
                declared = json.loads(config.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                return 0
            return int(declared.get('pad_size') or 0) if declared.get('do_pad') else 0
    return 0


class AIUpscaler(BaseModelBackend):
    """
    AI-based image upscaler using ONNX Runtime.

    Supports multiple GPU backends:
    - CUDA (Linux/WSL with NVIDIA GPU) - recommended for Linux
    - DirectML (Windows with GPU) - recommended for Windows
    - CoreML (macOS)
    - CPU (fallback)

    The appropriate backend is automatically selected based on availability.

    This is a simplified version of QualityScaler's AI_upscale class,
    adapted for Django/Celery integration.
    """

    # ── Contrat commun (BaseModelBackend) — raccordé le 2026-09-06 ───────────────
    # Cette classe EST un moteur (onnxruntime), elle avait juste sa propre forme. Le
    # raccordement n'ajoute aucune logique : les quatre membres délèguent à ce qui existait.
    # Ce qu'il apporte : le moteur devient VISIBLE du registre, ses 7 modèles peuvent enfin
    # déclarer un moteur qui se résout, et le gouverneur de ressources voit sa VRAM —
    # l'upscaling n'était comptabilisé nulle part.
    #: Moteur piloté : c'est `onnxruntime` qui exécute (`ort.InferenceSession`), pas nous.
    ENGINE = 'onnxruntime'
    REQUIRED_PACKAGES = ['onnxruntime']
    #: Nom pip DIFFÉRENT du nom d'import, et dépendant de la plateforme (cf. le message
    #: d'erreur du module) : GPU sous Linux, DirectML sous Windows.
    PIP_PACKAGES = ['onnxruntime-gpu']
    description = ("Upscaling image/vidéo par modèles ONNX (RealESRGAN, BSRGAN, IRCNN, et les "
                   "agrandisseurs installés par la prospection)")

    @property
    def is_loaded(self) -> bool:
        return self.session is not None

    def load(self, model=None, **kwargs) -> bool:
        """`model` est ignoré : le modèle est choisi à la CONSTRUCTION (`model_name`), parce
        qu'il détermine l'échelle et le prétraitement. Le contrat tolère ce cas — c'est la
        même situation que DeepFace."""
        self._load_model()
        return self.is_loaded

    def unload(self) -> None:
        self.close()

    def process(self, image=None, **kwargs):
        """Point d'entrée du contrat — délègue au verbe métier historique."""
        return self.upscale_image(image, **kwargs)

    def __init__(
        self,
        model_name: str = 'RealESR_Gx4',
        models_dir: Optional[str] = None,
        device_id: int = 0,
        tile_size: int = 0,
    ):
        """
        Initialize the AI Upscaler.

        Args:
            model_name: Name of the AI model to use
            models_dir: Directory containing ONNX models (auto-detected if None)
            device_id: GPU device ID (0=first GPU, 1=second GPU, etc.)
            tile_size: Size of tiles for processing large images (0=auto)
        """
        self.model_name = model_name
        self.device_id = device_id
        self.tile_size = tile_size

        # Get model info
        if model_name not in SUPPORTED_MODELS:
            raise ValueError(f"Unknown model: {model_name}")

        self.model_info = SUPPORTED_MODELS[model_name]
        if not self.model_info.get('file'):
            # Modèle INSTALLÉ : ses faits sont ceux de sa ligne de catalogue (cf. la table).
            self.model_info = {**self.model_info, **_catalogued_facts(self.model_info['model_key'])}
        self.scale_factor = self.model_info['scale']

        # Find models directory
        if models_dir is None:
            # ⚠ Mesuré le 2026-09-21 : l'ancienne branche « config centralisée » importait un
            # `.model_config` qui n'existe pas dans le substrat (il vit dans l'app,
            # `enhancer/utils/model_config.py`, qu'un backend ne doit pas importer :
            # tests_backend_inventory) — elle ne s'exécutait jamais, retirée le 2026-09-30.
            # Les poids vivent à `MODEL_PATHS['upscaling']['onnx']` — la même source que l'app
            # lit. Chemin par les settings, une fois (règle AGENTS « le modèle par cache_dir=… »).
            models_dir = _default_models_dir()

        self.models_dir = models_dir
        if self.model_info.get('file'):
            self.model_path = os.path.join(models_dir, self.model_info['file'])
        else:
            # Modèle du catalogue : son fichier est le composant DÉCLARÉ (un manque lève avec
            # son rôle — `ComponentsUnavailable`), jamais un chemin reconstruit ici.
            from wama.common.utils.model_components import component_paths
            self.model_path = str(component_paths(self.model_info['model_key'])['model'])

        # Check if model exists
        if not os.path.exists(self.model_path):
            logger.warning(f"Model file not found: {self.model_path}")
            logger.info(f"Please download models from QualityScaler repository")
        self.pad_multiple = _declared_padding(self.model_path)

        # ONNX Runtime session (lazy loading)
        self.session = None

    def _load_model(self):
        """Lazy load the ONNX model."""
        if self.session is not None:
            return

        try:
            import onnxruntime as ort

            # Brique commune (2026-09-29) : la liste de fournisseurs vivait ici, un second
            # backend onnxruntime l'aurait recopiée. TensorRT reste volontairement hors liste
            # (CUDA plus compatible, comme avant).
            from wama.common.utils.onnx_utils import onnx_providers
            providers = onnx_providers(self.device_id)

            # Create inference session — à la première image quand le chemin vidéo n'a pas appelé
            # `load()` : le chargement ne compte pas dans le travail (`weights_loading`, 2026-12-23).
            with self.loading_weights():
                self.session = ort.InferenceSession(
                    self.model_path,
                    providers=providers
                )

            # Log which provider is actually being used
            actual_providers = self.session.get_providers()
            logger.info(f"Loaded model: {self.model_name}")
            logger.info(f"Active providers: {actual_providers}")

        except ImportError:
            raise ImportError(
                "onnxruntime is required for AI upscaling. "
                "Install it with: pip install onnxruntime-gpu (Linux) or onnxruntime-directml (Windows)"
            )
        except Exception as e:
            raise RuntimeError(f"Failed to load model {self.model_name}: {e}")

    def upscale_image(
        self,
        image: np.ndarray,
        blend_factor: float = 0.0,
    ) -> np.ndarray:
        """
        Upscale an image using AI.

        Args:
            image: Input image (BGR, uint8)
            blend_factor: Blend with original (0.0=full AI, 1.0=original)

        Returns:
            Upscaled image (BGR, uint8)
        """
        # Load model if not already loaded
        self._load_model()

        # Get input dimensions
        h, w = image.shape[:2]

        # Determine if tiling is needed
        if self.tile_size > 0:
            max_size = self.tile_size
        else:
            # Auto-calculate tile size based on VRAM
            # Simplified: use 512 for low VRAM models, 1024 for high VRAM
            max_size = 512 if self.model_info['vram_usage'] < 2.0 else 1024

        # Use tiling if image is large
        if max(h, w) > max_size:
            logger.info(f"Using tiled upscaling (tile size: {max_size})")
            upscaled = self._upscale_with_tiling(image, max_size)
        else:
            upscaled = self._upscale_simple(image)

        # Apply blending if requested
        if blend_factor > 0 and self.scale_factor > 1:
            original_resized = cv2.resize(
                image,
                (upscaled.shape[1], upscaled.shape[0]),
                interpolation=cv2.INTER_LANCZOS4
            )
            upscaled = cv2.addWeighted(
                upscaled,
                1.0 - blend_factor,
                original_resized,
                blend_factor,
                0
            )

        return upscaled

    def _upscale_simple(self, image: np.ndarray) -> np.ndarray:
        """Upscale image without tiling."""
        # Entrée complétée au multiple DÉCLARÉ par le modèle (`_declared_padding`) — ici, donc
        # pour l'image entière comme pour chaque tuile ; la sortie est recadrée plus bas.
        h, w = image.shape[:2]
        m = self.pad_multiple
        if m > 1 and (h % m or w % m):
            image = np.pad(image, ((0, -h % m), (0, -w % m), (0, 0)), mode='symmetric')

        # Convert BGR to RGB
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

        # Normalize to [0, 1]
        normalized = rgb.astype(np.float32) / 255.0

        # Add batch dimension and transpose to NCHW
        input_tensor = np.transpose(normalized, (2, 0, 1))[np.newaxis, ...]

        # Run inference
        output = self.session.run(None, {self.session.get_inputs()[0].name: input_tensor})[0]

        # Remove batch dimension and transpose back to HWC — and drop the padding, if any
        output = np.transpose(output[0], (1, 2, 0))[:h * self.scale_factor, :w * self.scale_factor]

        # Denormalize and clip
        output = np.clip(output * 255.0, 0, 255).astype(np.uint8)

        # Convert RGB back to BGR
        bgr = cv2.cvtColor(output, cv2.COLOR_RGB2BGR)

        return bgr

    def _upscale_with_tiling(
        self,
        image: np.ndarray,
        tile_size: int,
        overlap: int = 16
    ) -> np.ndarray:
        """
        Upscale large image using tile-based approach.

        Args:
            image: Input image
            tile_size: Size of each tile
            overlap: Overlap between tiles to avoid seams

        Returns:
            Upscaled image
        """
        h, w = image.shape[:2]
        output_h = h * self.scale_factor
        output_w = w * self.scale_factor

        # Create output image
        output = np.zeros((output_h, output_w, 3), dtype=np.uint8)

        # Calculate tile positions
        stride = tile_size - overlap
        y_positions = list(range(0, h, stride))
        x_positions = list(range(0, w, stride))

        # Ensure we cover the entire image
        if y_positions[-1] + tile_size < h:
            y_positions.append(h - tile_size)
        if x_positions[-1] + tile_size < w:
            x_positions.append(w - tile_size)

        # Process each tile
        for y in y_positions:
            for x in x_positions:
                # Extract tile with boundary checks
                y_end = min(y + tile_size, h)
                x_end = min(x + tile_size, w)
                tile = image[y:y_end, x:x_end]

                # Upscale tile
                upscaled_tile = self._upscale_simple(tile)

                # Place in output (with proper overlap handling)
                out_y = y * self.scale_factor
                out_x = x * self.scale_factor
                out_y_end = out_y + upscaled_tile.shape[0]
                out_x_end = out_x + upscaled_tile.shape[1]

                # Simple placement (could be improved with blending)
                output[out_y:out_y_end, out_x:out_x_end] = upscaled_tile

        return output

    def close(self):
        """Release resources."""
        if self.session is not None:
            del self.session
            self.session = None


#: Le débruiteur d'image de REPLI : celui que la route installe quand aucun n'est installé — une CLÉ
#: de catalogue, déclarée une fois. (`IMAGE_…` : le transcriber nomme déjà `DENOISER_KEY` son
#: débruiteur AUDIO, DeepFilterNet.)
IMAGE_DENOISER_KEY = 'enhancer:IRCNN_Mx1'


def image_denoiser(item=None, app_id=None, requested=None, ctx=None, field=None) -> str:
    """Clé de catalogue du débruiteur de la passe « débruitage » d'une image (avant un
    agrandissement, ou seule) : celui que la card DÉSIGNE (`requested`, son réglage `field` —
    2026-12-14, `ROUTE §10.6` 5.5), sinon TIRÉ par sa tâche parmi les installés, selon le curseur
    de la card `item` — dans un process (`ctx`), le choix retenu au lancement. Décision de Fabien,
    2026-12-04 — il était nommé en dur ; ce qui départage les candidats est la mesure du banc
    (`bench --task denoise`). La glu demande cette clé à la route (`ctx.ensure_model`) avant de la
    passer."""
    from wama.common.utils.auto_model import model_for_task
    from wama.common.utils.output_formats import IMAGE_DENOISER_SPEC
    refinements = {k: v for k, v in IMAGE_DENOISER_SPEC.items() if k != 'task'}
    return (model_for_task(IMAGE_DENOISER_SPEC['task'], requested, item=item, ctx=ctx, field=field,
                           app_id=app_id, **refinements)
            or IMAGE_DENOISER_KEY)


def upscaler_for_key(model: str, tile_size: int = 0):
    """L'upscaler prêt du modèle `model`, sa CLASSE résolue par le CATALOGUE (`backend_for_key` :
    le modèle porte son moteur, la classe s'en dérive) — aucune classe nommée par l'appelant.
    `model` est une clé de catalogue ; un identifiant nu (une ligne d'avant la route F4b) se lit
    dans l'espace de l'enhancer. Le backend reçoit l'identifiant de SON vocabulaire
    (`backend_model_id` : une version GitHub les sépare). Une clé absente ou sans moteur déclaré
    est une erreur DITE, pas un repli.

    Remontée de l'enhancer (`media_backend._upscaler_for`, 2ᵉ adoptant de `backend_for_key` le
    2026-09-07) au commun le 2026-12-03 : le converter et `upscale_image_file` sans fabrique
    construisaient `AIUpscaler` en direct."""
    from wama.common.backends.manager import backend_for_key
    from wama.common.utils.model_keys import backend_model_id, catalog_key
    key = catalog_key(model, 'enhancer')
    backend_class = backend_for_key(key)
    if backend_class is None:
        raise RuntimeError(
            f"Modèle « {model} » : aucun backend résolu depuis le catalogue "
            f"({key} absent, ou sans moteur déclaré)")
    return backend_class(model_name=backend_model_id(key), tile_size=tile_size)


def upscale_image_file(
    input_path: str,
    output_path: str,
    model_name: str = 'RealESR_Gx4',
    denoise='',
    blend_factor: float = 0.0,
    progress_callback=None,
    factory=None,
) -> Tuple[int, int]:
    """
    Upscale an image file.

    Args:
        input_path: Path to input image
        output_path: Path to save output image
        model_name: AI model to use
        denoise: clé du débruiteur passé AVANT l'agrandissement (`image_denoiser(item)`, que la glu
                 tire et demande à la route) ; True = tiré ici, sans card ; vide = aucun
        blend_factor: Blend factor with original
        progress_callback: Optional callback(progress_percent)
        factory: callable(model_name) -> upscaler, pour un appelant qui a DÉJÀ résolu la
                 classe (le post-traitement de sortie) ; sans lui, la classe vient du catalogue
                 (`upscaler_for_key`) — plus jamais `AIUpscaler` nommé en direct (2026-12-03).

    Returns:
        Tuple of (output_width, output_height)
    """
    make = factory or upscaler_for_key
    if progress_callback:
        progress_callback(10)

    # Read input image
    image = cv2.imread(input_path)
    if image is None:
        raise ValueError(f"Could not read image: {input_path}")

    if progress_callback:
        progress_callback(20)

    # Apply denoising if requested
    if denoise:
        denoiser_key = denoise if isinstance(denoise, str) else image_denoiser()
        logger.info("Applying denoising with %s", denoiser_key)
        denoiser = upscaler_for_key(denoiser_key)
        image = denoiser.upscale_image(image)
        denoiser.close()

    if progress_callback:
        progress_callback(40)

    # Upscale
    logger.info(f"Upscaling with {model_name}")
    upscaler = make(model_name)
    upscaled = upscaler.upscale_image(image, blend_factor=blend_factor)
    upscaler.close()

    if progress_callback:
        progress_callback(80)

    # Save output
    cv2.imwrite(output_path, upscaled)

    if progress_callback:
        progress_callback(100)

    return upscaled.shape[1], upscaled.shape[0]  # width, height
