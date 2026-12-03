"""
WAMA Enhancer — Audio Speech Enhancement Backend

Engines:
  - Resemble Enhance (MIT): dual-stage denoising + enhancement, 44.1kHz output
  - DeepFilterNet 3 (MIT): real-time noise suppression, 48kHz, ultra-fast

Poids des deux moteurs : DÉCLARÉS (`audio_enhancer_files`), installés par la route, lus dans
leur dossier — aucun moteur ne télécharge (DeepFilterNet 3 et Resemble Enhance, 2026-11-02).
⚠ Cet en-tête disait que `HF_HUB_CACHE` était posé avant l'import de resemble_enhance : la
mutation est retirée depuis le 2026-09-04 (ROADMAP §5b).
"""

import gc
import logging
import os
from typing import Literal, Optional

from wama.common.backends.audio_enhancement_base import AudioEnhancementBackend

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# torchaudio 2.9+ compatibility patch (TorchCodec → soundfile shim)
# ---------------------------------------------------------------------------

def _patch_torchaudio_compat() -> None:
    """
    torchaudio 2.9 replaced load/save/info with TorchCodec (requires FFmpeg).
    deepfilternet also needs torchaudio.backend.common (removed in 2.0).

    BRIQUE COMMUNE depuis 2026-08-17 (`common/utils/torchaudio_compat.py`) — le corps
    inline historique en était la source ; le service TTS (Coqui) portait une 2e copie.
    Called once at module import so both ResembleEnhance and DeepFilterNet benefit.
    """
    from wama.common.utils.torchaudio_compat import patch_torchaudio_soundfile
    patch_torchaudio_soundfile(stub_backend_common=True, patch_info=True, patch_save=True)


# Apply at import time so both backends benefit
_patch_torchaudio_compat()


# ---------------------------------------------------------------------------
# Torch 2.x / deepspeed compatibility patch
# ---------------------------------------------------------------------------

def _patch_torch_elastic() -> None:
    """
    deepspeed is incompatible with torch 2.x and is only used by resemble_enhance
    for training configuration — never called during inference.

    Strategy: install a meta-path finder that intercepts ALL deepspeed.* imports
    and returns stub modules, so resemble_enhance loads without error.
    """
    import sys
    if any(f.__class__.__name__ == '_DeepSpeedMockFinder' for f in sys.meta_path):
        return  # already installed

    import types
    import importlib.abc
    import importlib.machinery
    from unittest.mock import MagicMock

    _shared_mm = MagicMock()

    class _DeepSpeedMockLoader(importlib.abc.Loader):
        def create_module(self, spec):
            return None  # default module object

        def exec_module(self, module):
            module.__path__    = []
            module.__version__ = '0.0.0-mock'
            # Any attribute access (class names, functions, …) returns MagicMock
            module.__getattr__ = lambda name: _shared_mm

    class _DeepSpeedMockFinder(importlib.abc.MetaPathFinder):
        _loader = _DeepSpeedMockLoader()

        def find_spec(self, fullname, path, target=None):
            if fullname == 'deepspeed' or fullname.startswith('deepspeed.'):
                return importlib.machinery.ModuleSpec(
                    fullname, self._loader, is_package=True
                )
            return None

    sys.meta_path.insert(0, _DeepSpeedMockFinder())
    logger.debug("[audio_enhancer] deepspeed mock finder installed (all deepspeed.* → stubs)")


# ---------------------------------------------------------------------------
# Model files — DÉCLARÉS, installés par la route
# ---------------------------------------------------------------------------

# Les fichiers des deux moteurs sont DÉCLARÉS dans un module léger (la découverte du catalogue le
# lit sans payer l'import de torch que ce module-ci fait) ; la route les installe.
from wama.common.backends.audio_enhancer_files import (  # noqa: E402
    DEEPFILTERNET_KEY, RESEMBLE_KEY, engine_folder, engine_installed, engine_model_dir,
)


def _require_installed(key: str, name: str) -> None:
    """Fichiers absents : on le DIT et on nomme la route — le moteur ne télécharge jamais. Une
    tâche demande le modèle AVANT d'arriver ici (`ctx.ensure_model(<clé>)`, ou le modèle de la
    card par le squelette), qui l'installe et la fait attendre ; une commande, par
    `install_and_wait`."""
    if not engine_installed(key):
        raise RuntimeError(
            f"{name} n'est pas installé ({engine_folder(key)}) — il s'installe par le model "
            f"manager (ligne « {key} »).")


# ---------------------------------------------------------------------------
# Resemble Enhance backend
# ---------------------------------------------------------------------------

class ResembleEnhanceBackend(AudioEnhancementBackend):
    """
    Resemble Enhance — dual-stage speech enhancement (MIT).

    Stage 1 — Denoiser:  CRUSE-based noise separation
    Stage 2 — Enhancer:  diffusion-based bandwidth extension (44.1 kHz output)

    VRAM: 4–6 GB  |  Speed: fast

    NB : backend SANS état persistant — les poids se chargent par appel dans re_denoise/re_enhance
    (la librairie les garde en cache par dossier et appareil, `load_enhancer` sous `@cache`).
    `load()` ne fait que réchauffer (vérifier l'import) ; `unload()` est un no-op honnête.

    Poids : les fichiers DÉCLARÉS (`audio_enhancer_files.RESEMBLE_FILES`), installés par la route
    et passés à la librairie par leur dossier (`run_dir=`) — sans lui, elle clonait le dépôt du Hub
    dans son propre paquet (R208).
    """

    #: Moteur piloté : celui que ses lignes de catalogue déclarent (`composition.runtime.engine`).
    #: La classe est au contrat de la tâche `audio-enhance` depuis le 2026-12-02 ; tout appelant
    #: l'atteint par la clé du modèle (`audio_enhancement_base.restore_audio`).
    ENGINE = 'resemble-enhance'
    REQUIRED_PACKAGES = ['resemble_enhance']
    recommended_vram_gb = 6.0
    description = "Resemble Enhance — débruitage + extension de bande (diffusion), MIT."

    def __init__(self):
        # ⚠ MUTATION RETIRÉE le 2026-09-04 (ROADMAP §5b) — elle ne routait RIEN : `resemble_enhance`
        # ne consulte jamais le cache HF. Le téléchargement qu'elle laissait faire (`git clone` du
        # dépôt DANS LE PAQUET, `enhancer/download.py`) est retiré à son tour le 2026-11-02 (R208) :
        # la librairie reçoit le dossier que la route a installé.
        self._warm = False

    @classmethod
    def is_available(cls) -> bool:
        try:
            _patch_torch_elastic()
            import resemble_enhance  # noqa: F401
            return True
        except (ImportError, Exception):
            return False

    # ── Contrat BaseModelBackend ─────────────────────────────────────────────
    def load(self, model: Optional[str] = None) -> bool:
        """Réchauffe (vérifie l'import des fonctions). Le modèle réel se charge par appel."""
        self._load_resemble()
        self._warm = True
        return True

    @property
    def is_loaded(self) -> bool:
        return self._warm

    def unload(self) -> None:
        # Pas de modèle persistant à libérer (chargement par appel) ; on réinitialise l'état.
        self._warm = False
        gc.collect()

    def process(self, **kwargs):
        """Point d'entrée générique → délègue à enhance()."""
        return self.enhance(**kwargs)

    def _get_device(self) -> str:
        try:
            import torch
            return "cuda" if torch.cuda.is_available() else "cpu"
        except ImportError:
            return "cpu"

    def _load_resemble(self):
        """Import resemble_enhance after applying the torch 2.x compatibility patch — once its
        declared files are known to be installed (the only door : `load()` and `enhance()`)."""
        _require_installed(RESEMBLE_KEY, 'Resemble Enhance')
        _patch_torch_elastic()
        from resemble_enhance.enhancer.inference import denoise as re_denoise, enhance as re_enhance
        return re_denoise, re_enhance

    def enhance(
        self,
        work_audio: str,
        output_path: str,
        progress_callback=None,
        kept=None,
        mode: Literal["both", "denoise", "enhance"] = "both",
        denoising_strength: float = 0.5,
        quality: int = 64,
    ) -> str:
        """
        Enhance speech audio with Resemble Enhance.

        `kept` : les plages gardées de la card (sa coupe) — seules elles sont traitées, bout à
        bout ; None ou [] : le fichier entier.

        Args:
            work_audio:         Path to input audio file (the port's name, the contract's)
            output_path:        Path to output WAV file
            mode:               'both' (denoise+enhance), 'denoise', 'enhance'
            denoising_strength: tau parameter 0.0–1.0 (denoising amount)
            quality:            Number of function evaluations, NFE (32=fast, 64=balanced, 128=best)
            progress_callback:  Optional 0–100 progress function

        Returns:
            output_path on success
        """
        import torchaudio  # already patched at module load; import for local reference

        device = self._get_device()
        nfe = int(quality or 64)
        mode = str(mode or 'both')
        denoising_strength = float(denoising_strength or 0.0)
        logger.info(f"[ResembleEnhance] device={device}, mode={mode}, nfe={nfe}, tau={denoising_strength}")

        if progress_callback:
            progress_callback(10)

        # Load audio — sous une coupe de la card, ses seules plages gardées, bout à bout, à la
        # fréquence d'origine (`decode_kept`, aucun fichier).
        if kept:
            import torch

            from wama.common.utils.audio_decode import decode_kept, native_audio
            sr = native_audio(work_audio)[0]
            audio = torch.from_numpy(decode_kept(work_audio, sr, kept, channels=1))
        else:
            audio, sr = torchaudio.load(work_audio)
        logger.info(f"[ResembleEnhance] Input: sr={sr}, shape={audio.shape}")

        # Mono
        if audio.shape[0] > 1:
            audio = audio.mean(dim=0, keepdim=True)

        # Squeeze to 1-D tensor (resemble_enhance expects shape [T])
        dwav = audio.squeeze(0)

        if progress_callback:
            progress_callback(20)

        # Import AFTER patching torch 2.x compat ; the weights folder is the one the ROUTE
        # installed — a `run_dir` given, the library never calls its `download()`.
        re_denoise, re_enhance = self._load_resemble()
        run_dir = engine_model_dir(RESEMBLE_KEY)

        if mode == "denoise":
            logger.info("[ResembleEnhance] Denoising only…")
            out_wav, out_sr = re_denoise(dwav, sr, device, run_dir=run_dir)
        elif mode == "enhance":
            logger.info("[ResembleEnhance] Enhancing only (no denoising)…")
            out_wav, out_sr = re_enhance(dwav, sr, device, nfe=nfe, solver="midpoint", tau=0.0,
                                         run_dir=run_dir)
        else:  # both
            logger.info("[ResembleEnhance] Denoise + Enhance…")
            out_wav, out_sr = re_enhance(dwav, sr, device, nfe=nfe, solver="midpoint",
                                         tau=denoising_strength, run_dir=run_dir)

        if progress_callback:
            progress_callback(85)

        # Save output
        import soundfile as sf
        import numpy as np

        out_np = out_wav.cpu().numpy() if hasattr(out_wav, 'cpu') else np.array(out_wav)
        sf.write(output_path, out_np, int(out_sr))
        logger.info(f"[ResembleEnhance] Saved to {output_path} (sr={out_sr})")

        if progress_callback:
            progress_callback(100)

        return output_path


# ---------------------------------------------------------------------------
# DeepFilterNet 3 backend
# ---------------------------------------------------------------------------

class DeepFilterNetBackend(AudioEnhancementBackend):
    """
    DeepFilterNet 3 — real-time speech noise suppression (MIT).

    Ultra-fast, <1 GB VRAM, supports up to 48 kHz, streaming-capable.
    Garde le modèle en mémoire (keep_loaded) : la porte commune tient UNE instance par classe
    (`manager.backend_instance_for_key`), partagée par l'enhancer, le transcriber et le converter.
    """

    #: Moteur piloté : celui que ses lignes de catalogue déclarent (`composition.runtime.engine`).
    #: La classe est au contrat de la tâche `audio-enhance` depuis le 2026-12-02 ; tout appelant
    #: l'atteint par la clé du modèle (`audio_enhancement_base.restore_audio`).
    ENGINE = 'deepfilternet'
    REQUIRED_PACKAGES = ['df']
    recommended_vram_gb = 1.0
    description = "DeepFilterNet 3 — débruitage temps réel (discriminatif), MIT."

    def __init__(self):
        self._model = None
        self._df_state = None

    @classmethod
    def is_available(cls) -> bool:
        # Override try-import : 'df' peut être présent (find_spec) mais échouer sur sa lib native.
        try:
            import df  # noqa: F401
            return True
        except Exception as e:
            logger.warning("[DeepFilterNet] import df failed: %s", e)
            return False

    # ── Contrat BaseModelBackend ─────────────────────────────────────────────
    def load(self, model: Optional[str] = None) -> bool:
        """Charge le modèle (idempotent) et retourne l'état de chargement."""
        self._ensure_loaded()
        return self.is_loaded

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def process(self, **kwargs):
        """Point d'entrée générique → délègue à enhance()."""
        return self.enhance(**kwargs)

    def _ensure_loaded(self):
        if self._model is None:
            logger.info("[DeepFilterNet] Loading model…")
            # Les fichiers DÉCLARÉS, installés par la route (`DEEPFILTERNET_FILES`). Absents, on le
            # DIT (`_require_installed`) — le moteur ne télécharge jamais lui-même.
            _require_installed(DEEPFILTERNET_KEY, 'DeepFilterNet 3')
            from df import init_df
            # Un CHEMIN : `get_model_basedir` ne télécharge que pour un NOM de modèle publié
            # (`df/enhance.py:92-98`). `log_file=None` : la librairie écrivait son `enhance.log`
            # DANS le dossier du modèle, à côté des fichiers déclarés.
            self._model, self._df_state, _ = init_df(str(engine_model_dir(DEEPFILTERNET_KEY)),
                                                     log_file=None)
            logger.info("[DeepFilterNet] Model loaded ✓")

    # ── Garde-fou mémoire (2026-07-25) ───────────────────────────────────────
    # `load_audio()` charge le fichier ENTIER à 48 kHz, tous canaux, et `df_enhance()`
    # traite tout le signal en UN appel (STFT/ERB sur la totalité). Sur un 2 h 21 stéréo :
    # 3,3 Go rien que pour l'entrée, ~13,7 Go de RSS au pic → **OOM killer**, worker `gpu`
    # (pool solo) tué net, sans traceback, file `gpu` sans consommateur. Constaté le
    # 2026-07-25 sur la transcription #176 (dmesg : anon-rss 14385544 kB, VM WSL2 = 15 Go).
    # Au-delà du seuil on bascule en fenêtrage disque→disque : RAM bornée à une fenêtre,
    # quelle que soit la durée. DFN est un modèle TEMPS RÉEL (trames de 20 ms) : le
    # découpage lui est fidèle — contrairement à la diarisation, dont le clustering de
    # locuteurs est global (fenêtrage annulé au commit 6cc37ec, ne pas confondre).
    LONG_AUDIO_THRESHOLD_S = 600.0   # 10 min → fenêtrage
    WINDOW_S = 120.0                 # durée traitée par passe
    WINDOW_OVERLAP_S = 0.5           # recouvrement fondu (pas de clic aux jointures)

    def enhance(
        self,
        work_audio: str,
        output_path: str,
        progress_callback=None,
        kept=None,
        mono: bool = False,
    ) -> str:
        """
        Enhance speech audio with DeepFilterNet 3.

        `kept` : les plages gardées de la card (sa coupe) — seules elles sont traitées, bout à
        bout ; le seuil du fenêtrage se lit sur leur durée. None ou [] : le fichier entier.

        Args:
            work_audio:        Path to input audio file
            output_path:       Path to output WAV file
            progress_callback: Optional 0–100 progress function
            mono:              True → downmix mono AVANT débruitage (moitié moins de RAM,
                               et sans aucune perte pour un appelant qui finit en mono —
                               ex. le prétraitement ASR du transcriber, qui reconvertit
                               en 16 kHz mono juste après).

        Returns:
            output_path on success

        Note: au-delà de LONG_AUDIO_THRESHOLD_S, le traitement passe en fenêtré et la
        sortie est MONO (contrainte de `decode_window`) — seule façon de borner la RAM.
        """
        self._ensure_loaded()

        if progress_callback:
            progress_callback(20)

        from wama.common.utils.audio_decode import probe_duration_seconds
        from wama.common.utils.intervals import total_length
        duration = probe_duration_seconds(work_audio) or 0.0
        heard = total_length(kept) if kept else duration
        if heard > self.LONG_AUDIO_THRESHOLD_S:
            if not mono:
                logger.warning(f"[DeepFilterNet] Son long ({heard / 60:.0f} min) → "
                               "débruitage fenêtré, sortie MONO (garde-fou mémoire)")
            return self._enhance_windowed(work_audio, output_path, duration, progress_callback,
                                          kept=kept)

        from df.enhance import enhance as df_enhance, load_audio, save_audio

        # Load at model sample rate — sous une coupe, ses seules plages gardées, bout à bout, avec
        # les canaux du fichier (`decode_kept`, aucun fichier).
        if kept:
            import torch

            from wama.common.utils.audio_decode import decode_kept, native_audio
            channels = native_audio(work_audio)[1]
            audio = torch.from_numpy(decode_kept(work_audio, self._df_state.sr(), kept,
                                                 channels=channels))
        else:
            audio, _ = load_audio(work_audio, sr=self._df_state.sr())
        if mono and audio.shape[0] > 1:
            audio = audio.mean(dim=0, keepdim=True)
        logger.info(f"[DeepFilterNet] Input: sr={self._df_state.sr()}, shape={audio.shape}")

        if progress_callback:
            progress_callback(40)

        enhanced = df_enhance(self._model, self._df_state, audio, pad=True)

        if progress_callback:
            progress_callback(85)

        save_audio(output_path, enhanced, self._df_state.sr())
        logger.info(f"[DeepFilterNet] Saved to {output_path}")

        if progress_callback:
            progress_callback(100)

        return output_path

    def _enhance_windowed(self, work_audio: str, output_path: str, duration: float,
                          progress_callback=None, kept=None) -> str:
        """
        Débruitage d'un long média par fenêtres, disque → disque (RAM constante). Sous une coupe
        (`kept`), les fenêtres se prennent DANS chaque plage gardée, qui se suivent dans la sortie
        (le fondu reste à l'intérieur d'une plage : une coupe est une jointure franche).

        Décodage fenêtré par la brique COMMUNE `audio_decode.decode_window` (ffmpeg, seek
        avant `-i`) — pas de décodeur maison, et pas de torchcodec (cassé, cf.
        `memory/reference_torchcodec_broken.md`). Écriture incrémentale via soundfile :
        le signal débruité complet n'est jamais tenu en mémoire non plus.

        Les fenêtres se recouvrent de WINDOW_OVERLAP_S, recollées en fondu enchaîné
        linéaire : pas de discontinuité audible aux jointures.
        """
        import numpy as np
        import soundfile as sf
        import torch
        from df.enhance import enhance as df_enhance
        from wama.common.utils.audio_decode import decode_window

        sr = self._df_state.sr()
        overlap_n = int(self.WINDOW_OVERLAP_S * sr)
        fade_in = np.linspace(0.0, 1.0, overlap_n, dtype=np.float32) if overlap_n else None
        ranges = [[float(low), float(high)] for low, high in kept] if kept else [[0.0, duration]]
        treated = sum(high - low for low, high in ranges)
        n_windows = sum(max(1, int(np.ceil((high - low) / self.WINDOW_S))) for low, high in ranges)
        logger.info(f"[DeepFilterNet] Fenêtrage : {treated:.0f} s → {n_windows} fenêtre(s) "
                    f"de {self.WINDOW_S:.0f} s (sr={sr}, mono) — RAM bornée")

        done = 0.0
        with sf.SoundFile(output_path, 'w', samplerate=sr, channels=1, subtype='PCM_16') as out:
            for low, high in ranges:
                prev_tail = None   # queue de la fenêtre précédente, en attente de fondu
                start = low
                while start < high:
                    has_next = (start + self.WINDOW_S) < high
                    # Sans coupe, la dernière fenêtre lit jusqu'au bout du fichier (la durée sondée
                    # peut être un peu courte) ; dans une plage gardée, jamais au-delà de sa fin.
                    span = (self.WINDOW_S + self.WINDOW_OVERLAP_S if has_next or not kept
                            else high - start)
                    chunk, _ = decode_window(work_audio, target_sr=sr, start_s=start,
                                             duration_s=span, mono=True)
                    if chunk.size == 0:
                        break

                    # .copy() : decode_window renvoie une vue np.frombuffer NON inscriptible
                    # (torch.from_numpy prévient alors d'un comportement indéfini si la lib
                    # écrivait dedans). Copie d'une fenêtre = ~23 Mo, négligeable.
                    enhanced = df_enhance(self._model, self._df_state,
                                          torch.from_numpy(chunk.copy()).unsqueeze(0), pad=True)
                    y = enhanced.squeeze(0).detach().cpu().numpy().astype(np.float32)

                    # Fondu enchaîné avec la queue réservée par la fenêtre précédente.
                    if prev_tail is not None and y.size:
                        n = min(prev_tail.size, y.size)
                        out.write(y[:n] * fade_in[:n] + prev_tail[:n] * (1.0 - fade_in[:n]))
                        y = y[n:]

                    # Réserve la zone de recouvrement pour le fondu de la fenêtre suivante.
                    if has_next and overlap_n and y.size > overlap_n:
                        prev_tail = y[-overlap_n:].copy()
                        y = y[:-overlap_n]
                    else:
                        prev_tail = None

                    out.write(y)
                    done += min(self.WINDOW_S, high - start)
                    start += self.WINDOW_S

                    if progress_callback:
                        progress_callback(40 + int(45 * min(1.0, done / max(treated, 1e-6))))

        logger.info(f"[DeepFilterNet] Saved to {output_path} (fenêtré)")
        if progress_callback:
            progress_callback(100)
        return output_path

    def unload(self):
        self._model = None
        self._df_state = None
        gc.collect()


# ── TRANSITION jusqu'à la régénération des jumelles (2026-12-03) ─────────────────────────────
# WAMA est relancé : plus rien du code réel n'appelle ces deux noms. Les jumelles `enhancer_01`
# et `converter_01` (glu COPIÉE à leur naissance) les appellent encore — ils délèguent à la porte
# par le modèle (`restore_audio`), donc aucun moteur n'y est choisi en dur.
# ⚠ Le commentaire du 2026-12-02 disait « à retirer après la relance : aucun appelant dans le code
# de l'arbre » — faux pour les jumelles (mesuré : `enhancer_01/backends/audio_backend.py`,
# `enhancer_01/nightly_scenarios.py`, `converter_01/utils/cross_app.py`). À RETIRER quand elles
# sont régénérées depuis la glu portée.

def get_deepfilternet_backend():
    """Transition : l'instance partagée de DeepFilterNet — celle de la porte commune (une par
    classe, `manager.backend_instance_for_key`)."""
    from wama.common.backends.manager import backend_instance_for_key
    return backend_instance_for_key(DEEPFILTERNET_KEY)


def run_audio_enhancement(input_path: str, output_path: str, engine: str = "resemble",
                          mode: str = "both", denoising_strength: float = 0.5, quality: int = 64,
                          progress_callback=None, kept=None) -> str:
    """Transition : l'ancien aiguillage par identifiant de moteur, rendu à la porte par CLÉ
    (`audio_enhancement_base.restore_audio`). Un identifiant nu se lit dans l'espace de
    l'enhancer, comme la colonne d'un élément d'avant la route F4b."""
    from wama.common.backends.audio_enhancement_base import restore_audio
    from wama.common.utils.model_keys import catalog_key
    return restore_audio(catalog_key(engine, 'enhancer'), input_path, output_path,
                         progress_callback=progress_callback, kept=kept, mode=mode,
                         denoising_strength=denoising_strength, quality=quality)
