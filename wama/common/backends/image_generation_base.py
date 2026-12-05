"""
WAMA Imager - Base Backend Interface

Abstract base class for image generation backends.
"""

from abc import abstractmethod
from dataclasses import dataclass
from typing import List, Optional, Callable
from PIL import Image
import logging

from wama.common.backends.base import BaseModelBackend

from wama.common.external_sources import hf_repo

logger = logging.getLogger(__name__)


def enable_vae_memory_savings(pipe, label: str = "VAE") -> list:
    """Réduit le pic du DÉCODAGE VAE d'un pipeline diffusers — en ESPACE et en TEMPS. Rend la
    liste des économies réellement posées.

    UNE brique pour les backends image et vidéo (2026-09-24), après deux défauts du même geste
    écrit à la main dans chaque backend :
      • `pipe.enable_vae_tiling()` n'existe que sur les pipelines d'IMAGE : sur Wan et Mochi
        l'appel levait en silence, et le décodage non tuilé de FastWan a pris 69 min ;
      • LTX tuilait bien en ESPACE, mais pas en TEMPS : `use_framewise_decoding` vaut False par
        défaut chez `AutoencoderKLLTXVideo`, et `enable_tiling()` ne le pose pas — les 233 images
        de la génération #275 ont été décodées d'un bloc (24,6 Gio demandés, OOM à 85 %).
    On agit donc sur le VAE LUI-MÊME, et le découpage temporel est posé partout où le VAE le
    connaît (LTX, Mochi, HunyuanVideo, Cosmos…). Un échec se DIT (warning), jamais en debug.
    """
    vae = getattr(pipe, 'vae', None)
    done = []
    if vae is None:
        return done
    for method, name in (('enable_slicing', 'slicing'), ('enable_tiling', 'tiling')):
        try:
            if hasattr(vae, method):
                getattr(vae, method)()
                done.append(name)
        except Exception as exc:
            logger.warning(f"[{label}] {method} indisponible : {exc}")
    for attr in ('use_framewise_decoding', 'use_framewise_encoding'):
        if hasattr(vae, attr):
            setattr(vae, attr, True)
            done.append(attr.replace('use_', ''))
    if 'tiling' not in done:
        logger.warning(f"[{label}] décodage VAE NON tuilé — pic mémoire élevé attendu")
    else:
        logger.info(f"[{label}] économies VAE : {', '.join(done)}")
    return done


#: Multiple de taille commun aux moteurs d'image : les latents des VAE de diffusion (facteur 8) et
#: les patchs 2×2 des transformeurs FLUX / Qwen-Image exigent un multiple de 16 — qui vaut donc
#: pour tous (un multiple de 16 en est un de 8).
SIZE_MULTIPLE = 16


def size_following_reference(reference_size, requested_size, *, min_side=None, max_side=None,
                             fixed_size=None, multiple: int = SIZE_MULTIPLE,
                             round_down: bool = False) -> tuple:
    """La taille de SORTIE d'une génération guidée par une image (img2img, style) : le RATIO de
    l'image d'entrée, le PLUS GRAND CÔTÉ de la taille demandée (borné par le modèle), arrondi au
    multiple du moteur. Un modèle à taille FIXE garde la sienne (`fixed_size`) : l'entrée y est
    alors recadrée (`fit_reference`), jamais étirée. `round_down` : jamais au-dessus de la borne (un
    moteur vidéo, dont le plafond est celui de la mémoire).

    Jusqu'au 2026-11-02, l'image d'entrée était étirée à la largeur×hauteur de la card : une
    photo 4:3 générée en 896×512 sortait déformée, et Comparer la confrontait à une image d'un
    autre ratio (cards #47 et #58, constat de Fabien)."""
    if fixed_size:
        return int(fixed_size[0]), int(fixed_size[1])
    ref_w, ref_h = (int(v) for v in reference_size)
    req_w, req_h = (int(v) for v in requested_size)
    # Les bornes au sens du vocabulaire canonique (`model_capabilities.CANONICAL_CAPABILITIES`) :
    # `max_resolution` = le plus GRAND côté accepté, `min_resolution` = le plus PETIT. Un ratio
    # trop allongé pour tenir les deux garde la borne haute (la mémoire d'abord).
    longest = max(req_w, req_h)
    if max_side:
        longest = min(longest, int(max_side))
    if min_side and longest * min(ref_w, ref_h) / max(ref_w, ref_h) < int(min_side):
        longest = int(min_side) * max(ref_w, ref_h) / min(ref_w, ref_h)
        if max_side:
            longest = min(longest, int(max_side))
    if ref_w >= ref_h:
        width, height = longest, longest * ref_h / ref_w
    else:
        width, height = longest * ref_w / ref_h, longest

    def snap(value):
        steps = value / multiple
        return max(multiple, int(steps if round_down else round(steps)) * multiple)
    return snap(width), snap(height)


def bounded_size(requested_size, *, min_side=None, max_side=None,
                 multiple: int = SIZE_MULTIPLE, round_down: bool = False) -> tuple:
    """La taille demandée, dans les bornes du modèle, SANS changer son ratio — la règle de
    `size_following_reference`, l'image demandée servant de référence (texte→image).

    Jusqu'au 2026-11-04, FLUX et HunyuanImage bornaient chaque côté séparément : 1920×1080 avec un
    maximum de 1024 sortait en 1024×1024."""
    return size_following_reference(requested_size, requested_size, min_side=min_side,
                                    max_side=max_side, multiple=multiple, round_down=round_down)


def fit_reference(image: Image.Image, size) -> Image.Image:
    """L'image d'entrée mise à `size` SANS déformation : recadrée au centre au ratio cible, puis
    redimensionnée. Quand `size` suit déjà son ratio (`size_following_reference`), le recadrage
    ne retire que l'arrondi au multiple du moteur."""
    from PIL import ImageOps
    return ImageOps.fit(image, (int(size[0]), int(size[1])), Image.LANCZOS)


@dataclass
class GenerationParams:
    """Parameters for image generation."""
    prompt: str
    negative_prompt: Optional[str] = None
    model: str = "stable-diffusion-v1-5"
    width: int = 512
    height: int = 512
    steps: int = 30
    guidance_scale: float = 7.5
    seed: Optional[int] = None
    num_images: int = 1
    # ⚠ Plus d'`upscale` ici (retiré le 2026-09-30) : l'agrandissement est un réglage de SORTIE
    # de l'app, appliqué après n'importe quel backend (`output_formats.apply_output_settings`).
    # Porté par ce contrat, il n'était honoré que par `DiffusersBackend` (LANCZOS ×2) — tout
    # backend dédié l'ignorait en silence.

    # Multi-modal generation parameters
    generation_mode: str = "txt2img"  # txt2img, img2img, style2img, describe2img
    reference_image: Optional[str] = None  # Path to reference image
    image_strength: float = 0.75  # Influence of reference image (0=ignore, 1=copy)


@dataclass
class GenerationResult:
    """Result of image/video generation."""
    success: bool
    images: List[Image.Image] = None
    seed_used: Optional[int] = None
    error: Optional[str] = None
    video_frames: Optional[List] = None  # For video generation

    def __post_init__(self):
        if self.images is None:
            self.images = []


class ImageGenerationBackend(BaseModelBackend):
    """
    Abstract base class for image generation backends.

    All backends must implement this interface to be compatible
    with the WAMA Imager system.
    """

    # Backend identification
    name: str = "base"
    display_name: str = "Base Backend"

    # Supported models mapping: internal_name -> (display_name, model_id)
    SUPPORTED_MODELS: dict = {}

    #: Tous les moteurs d'image et de vidéo LISENT la graine (`GenerationParams.seed`, mesuré le
    #: 2026-10-22 sur les dix classes d'alors (imaginairy, retirée depuis — R287 — comprise) : diffusers, flux2-klein, qwen-image, supra2,
    #: cogvideox, ltx, mochi, wan, hunyuan) : la fiche le dit (`params` ∋ `seed`).
    reads_seed = True

    # ── VIDÉO : ce que la FAMILLE impose, déclaré par le moteur qui la pilote (2026-12-03) ──────
    # La tâche de l'imager l'écrivait par famille, aiguillée sur le PRÉFIXE du nom du modèle
    # (`startswith('ltx-')`…) : un modèle vidéo d'une autre source tombait dans la branche « Wan ».
    # Les faits du MODÈLE (cadence, plafond d'images, taille native) restent dans SA déclaration.
    #: Classe de paramètres d'un moteur VIDÉO (dataclass) — None : ce moteur ne rend que des images.
    PARAMS = None
    #: Grille temporelle : le moteur rend `k × FRAME_STEP + 1` images (compression de son VAE).
    #: 1 : n'importe quel nombre.
    FRAME_STEP: int = 1
    #: Vers la grille : au plus proche, ou toujours en dessous.
    FRAMES_ROUND_DOWN: bool = False
    #: Largeur et hauteur sont des multiples de ce pas (arrondies en dessous).
    SIZE_STEP: int = 1
    #: Ce moteur ne rend qu'à la taille NATIVE du modèle : la taille demandée est sans effet.
    NATIVE_SIZE_ONLY: bool = False

    @classmethod
    def video_frames(cls, seconds: float, fps: int) -> int:
        """Le nombre d'images de `seconds` à `fps`, ramené sur la grille du moteur — un pas au moins."""
        raw, step = int(seconds * fps), max(1, int(cls.FRAME_STEP))
        if step == 1:
            return max(1, raw)
        k = (raw - 1) // step if cls.FRAMES_ROUND_DOWN else round((raw - 1) / step)
        return step * max(1, k) + 1

    @classmethod
    def video_size(cls, model: str, requested, native=None) -> tuple:
        """La taille que le moteur rendra pour `requested` : la native s'il n'en connaît pas d'autre
        (`NATIVE_SIZE_ONLY`, sinon le défaut de ses paramètres), alignée sur `SIZE_STEP`, et ramenée
        sous le plus grand côté que SA table donne à ce modèle (`max_resolution`, le mot du
        vocabulaire) par la règle commune (`bounded_size`)."""
        import sys
        if cls.NATIVE_SIZE_ONLY:
            return tuple(native) if native else (cls.PARAMS.width, cls.PARAMS.height)
        # La table vit sur la classe, ou au niveau du module (la double lecture de l'inventaire).
        table = (cls.SUPPORTED_MODELS
                 or getattr(sys.modules.get(cls.__module__), 'SUPPORTED_MODELS', None) or {})
        info = table.get(model)
        longest = info.get('max_resolution') if isinstance(info, dict) else None
        return bounded_size(requested, max_side=longest, multiple=max(1, int(cls.SIZE_STEP)),
                            round_down=True)

    @classmethod
    def video_params(cls, *, model: str, seconds: float, size, fps=None, native_size=None,
                     negative_prompt=None, **offered):
        """Les paramètres d'UN passage vidéo, dans la classe que ce moteur déclare (`PARAMS`) : la
        demande de la card (durée, taille) traduite par ce que le moteur sait rendre, et les valeurs
        offertes passées PAR LEUR NOM — seules celles que la classe connaît (la règle de
        `manager.run_contract` : un moteur texte→vidéo n'a pas d'image de référence).

        `fps` : la cadence que le modèle déclare ; sans elle, celle de la classe. Un prompt négatif
        VIDE laisse jouer celui de la classe quand elle en a un."""
        import dataclasses
        fps = int(fps or cls.PARAMS.fps)
        width, height = cls.video_size(model, size, native_size)
        if negative_prompt or not getattr(cls.PARAMS, 'negative_prompt', None):
            offered['negative_prompt'] = negative_prompt
        offered.update(model=model, width=width, height=height, fps=fps,
                       num_frames=cls.video_frames(seconds, fps))
        known = {field.name for field in dataclasses.fields(cls.PARAMS)}
        return cls.PARAMS(**{name: value for name, value in offered.items() if name in known})

    def __init__(self):
        self._loaded = False
        self._device = None

    @classmethod
    @abstractmethod
    def is_available(cls) -> bool:
        """
        Check if this backend is available (dependencies installed).

        Returns:
            True if the backend can be used, False otherwise.
        """
        pass

    @abstractmethod
    def load(self, model_name: str = None) -> bool:
        """
        Load the model into memory.

        Args:
            model_name: Name of the model to load.

        Returns:
            True if loaded successfully, False otherwise.
        """
        pass

    @abstractmethod
    def generate(
        self,
        params: GenerationParams,
        progress_callback: Optional[Callable[[int], None]] = None
    ) -> GenerationResult:
        """
        Generate images based on the given parameters.

        Args:
            params: Generation parameters.
            progress_callback: Optional callback for progress updates (0-100).

        Returns:
            GenerationResult with generated images or error.
        """
        pass

    @abstractmethod
    def unload(self) -> None:
        """Unload the model from memory."""
        pass

    def process(self, **kwargs):
        """Point d'entrée métier générique (contrat commun BaseModelBackend) → délègue à generate()."""
        return self.generate(**kwargs)

    #: Aperçu « PENDANT » (2026-10-06) : récepteur posé par l'app le temps d'UNE génération
    #: (`sink.due()`, `sink(image)` — `PartialFrames.sink`). None : aucun aperçu, aucun calcul.
    preview_sink = None

    def preview_step(self, pipe, callback_kwargs, *, height: int = None, width: int = None):
        """À appeler depuis le rappel par pas d'un pipeline diffusers (`callback_on_step_end`) :
        publie l'image APPROCHÉE des latents courants si la cadence le permet. Aucun décodage
        VAE, aucune VRAM en plus (`common/utils/latent_preview`). Best-effort : un aperçu raté
        n'interrompt jamais la génération."""
        sink = self.preview_sink
        if sink is None:
            return
        try:
            if not sink.due():
                return
            from wama.common.utils.latent_preview import preview_from_pipe
            image = preview_from_pipe(pipe, (callback_kwargs or {}).get('latents'),
                                      height=height, width=width)
            if image is not None:
                sink(image)
        except Exception as exc:
            logger.debug(f"[{self.name}] aperçu des latents non publié : {exc}")

    def get_supported_models(self) -> dict:
        """
        Get the list of supported models for this backend.

        Returns:
            Dictionary mapping internal names to (display_name, model_id) tuples.
        """
        return self.SUPPORTED_MODELS

    def map_model_name(self, model_name: str) -> str:
        """
        Map a generic model name to this backend's specific model identifier.

        Args:
            model_name: Generic model name (e.g., "openjourney-v4")

        Returns:
            Backend-specific model identifier.
        """
        if model_name in self.SUPPORTED_MODELS:
            model_info = self.SUPPORTED_MODELS[model_name]
            # Support both old tuple format (name, model_id) and new dict format
            if isinstance(model_info, dict):
                return hf_repo(model_info.get("platform_ref")) or model_name
            elif isinstance(model_info, (tuple, list)) and len(model_info) >= 2:
                return model_info[1]
            else:
                return model_name

        # Default fallback
        logger.warning(f"Model '{model_name}' not found, using default")
        if self.SUPPORTED_MODELS:
            first_key = list(self.SUPPORTED_MODELS.keys())[0]
            model_info = self.SUPPORTED_MODELS[first_key]
            if isinstance(model_info, dict):
                return hf_repo(model_info.get("platform_ref")) or first_key
            elif isinstance(model_info, (tuple, list)) and len(model_info) >= 2:
                return model_info[1]

        return model_name

    @property
    def is_loaded(self) -> bool:
        """Check if a model is currently loaded."""
        return self._loaded

    @property
    def device(self) -> str:
        """Get the device being used (cpu, cuda, etc.)."""
        return self._device or "cpu"
