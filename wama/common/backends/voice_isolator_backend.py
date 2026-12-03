"""
Backend WAMA pour le moteur **inworld‑voice‑isolation**.

Le modèle *inworld/voice-isolator* possède deux checkpoints :
- `denoiser.safetensors`  (mode offline, meilleure qualité)
- `denoiser_realtime.safetensors` (mode streaming, latence réduite)

Ce backend charge le checkpoint *offline* depuis le répertoire fourni par
`component_paths('huggingface:inworld/voice-isolator')` et utilise la classe
publique `inworld.voice_isolation.VoiceIsolator` pour isoler la voix d’un
signal mono à 48 kHz.  
Il ne télécharge aucun fichier ; les poids sont déjà installés sur le disque.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional, Sequence

from wama.common.utils.model_components import component_paths
from wama.common.backends.audio_enhancement_base import AudioEnhancementBackend

# --------------------------------------------------------------------------- #
# Catalogue des modèles supportés par ce backend
# --------------------------------------------------------------------------- #
SUPPORTED_MODELS = {
    "inworld/voice-isolator": {
        "model_key": "huggingface:inworld/voice-isolator"
    }
}
# --------------------------------------------------------------------------- #


class InworldVoiceIsolationBackend(AudioEnhancementBackend):
    """
    Backend WAMA qui encapsule la bibliothèque ``inworld‑voice‑isolation``.
    Il charge le checkpoint *offline* et expose la méthode ``enhance`` du
    contrat ``AudioEnhancementBackend``.
    """

    # métadonnées requises par le contrat commun
    ENGINE = "inworld-voice-isolation"
    REQUIRED_PACKAGES = ["inworld"]
    PIP_PACKAGES = ["inworld-voice-isolation==1.0.0"]
    name = "inworld_voice_isolator"
    display_name = "Inworld Voice Isolator"
    recommended_vram_gb = 0.6

    def __init__(self) -> None:
        self._isolator = None          # instance de VoiceIsolator
        self._device: str | None = None

    # --------------------------------------------------------------------- #
    # Gestion du cycle de vie du modèle
    # --------------------------------------------------------------------- #
    def load(self, model: Optional[str] = None) -> bool:
        """
        Charge le modèle en mémoire.

        ``model`` est l’identifiant du catalogue (ex. ``"inworld/voice-isolator"``).
        Le backend récupère le chemin du checkpoint via ``component_paths`` et
        construit un ``VoiceIsolator`` en mode *offline*.
        """
        if self.is_loaded:
            return True

        if model is None:
            raise RuntimeError("Le paramètre « model » est requis pour charger le backend.")

        if model not in SUPPORTED_MODELS:
            raise RuntimeError(f"Modèle inconnu pour ce backend : {model!r}")

        # Chemin du checkpoint « offline‑model »
        catalog_key = SUPPORTED_MODELS[model]["model_key"]
        paths = component_paths(catalog_key)          # {role: Path}
        checkpoint_path: Path = paths["offline-model"]  # fichier .safetensors

        # Importations lourdes uniquement au moment du chargement
        import torch
        from inworld.voice_isolation.isolator import VoiceIsolator, load_model

        self._device = "cuda" if torch.cuda.is_available() else "cpu"

        # Construction du réseau à partir du fichier de poids
        network = load_model(str(checkpoint_path), self._device)

        # Instanciation du wrapper de la bibliothèque
        self._isolator = VoiceIsolator(
            model=network,
            device=self._device,
            mode="offline",          # on utilise le checkpoint de haute qualité
        )
        return True

    @property
    def is_loaded(self) -> bool:
        """Indique si le modèle est déjà chargé en mémoire."""
        return self._isolator is not None

    def unload(self) -> None:
        """Libère la mémoire occupée par le modèle."""
        if self._isolator is not None:
            # La bibliothèque ne propose pas de méthode explicite de libération ;
            # on supprime l’instance et on force le ramasse‑miettes.
            del self._isolator
            self._isolator = None
            self._device = None
            import gc

            gc.collect()

    # --------------------------------------------------------------------- #
    # Méthode métier du contrat
    # --------------------------------------------------------------------- #
    def enhance(
        self,
        work_audio: str,
        output_path: str,
        progress_callback: Optional[Callable[[int], None]] = None,
        kept: Optional[Sequence] = None,
    ) -> str:
        """
        Isole la voix du fichier audio indiqué et écrit le résultat dans
        ``output_path`` (WAV mono 48 kHz).

        Le fichier d’entrée est décodé via ``self.read_input`` qui renvoie un
        tableau ``numpy.float32`` mono à la fréquence attendue par le modèle
        (48 kHz).  La fonction de sauvegarde provient de la bibliothèque
        ``inworld.voice_isolation.audio.save_audio``.
        """
        if not self.is_loaded:
            raise RuntimeError("Le backend n’est pas chargé ; appelez d’abord load().")

        # 1️⃣ Lecture de l’audio d’entrée
        if progress_callback:
            progress_callback(0)

        # Le modèle attend 48 kHz ; la fréquence est fournie par la bibliothèque.
        from inworld.voice_isolation.audio import SR as MODEL_SR

        input_wave = self.read_input(work_audio, MODEL_SR, kept)  # numpy.float32 mono

        # 2️⃣ Isolation de la voix
        # La méthode ``isolate`` accepte un tableau numpy ou torch et la fréquence.
        voice = self._isolator.isolate(input_wave, MODEL_SR)  # retourne torch.Tensor ou np.ndarray

        # 3️⃣ Sauvegarde du résultat
        from inworld.voice_isolation.audio import save_audio

        save_audio(output_path, voice, MODEL_SR, subtype="FLOAT")

        if progress_callback:
            progress_callback(100)

        return output_path
