"""
Backend WAMA pour le moteur **clearvoice** (ClearerVoice-Studio).

Le modèle *alibabasglab/MossFormer2_SE_48K* est un réseau de restauration vocale (speech
enhancement) à 48 kHz. Les poids (`last_best_checkpoint.pt`) sont déjà installés sur le disque
par la route WAMA ; ce backend les charge via `component_paths` sans aucun téléchargement.

Moteur : `clearvoice` (pip `clearvoice==0.1.2`).
Limites :
- Fréquence d'échantillonnage fixe : 48 kHz.
- Traitement mono (la porte `restore_audio` découpe/recompose les canaux).
- La librairie `clearvoice` gère elle-même le découpage en fenêtres internes
  (`one_time_decode_length`), mais pour éviter la saturation mémoire sur de longs fichiers,
  ce backend déclare `WINDOW_SECONDS = 20.0` (valeur recommandée par la documentation de
  MossFormer2 pour le décodage en un seul bloc).

Poids : un seul fichier `last_best_checkpoint.pt` (rôle `model`), lu par
`component_paths('huggingface:alibabasglab/MossFormer2_SE_48K')`.
Aucun téléchargement, aucune écriture dans le dossier des poids.
"""

from __future__ import annotations

import gc
import logging
import os
from pathlib import Path
from typing import Callable, Optional, Sequence

from wama.common.utils.model_components import component_paths
from wama.common.backends.audio_enhancement_base import AudioEnhancementBackend

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# Catalogue des modèles supportés par ce backend
# --------------------------------------------------------------------------- #
SUPPORTED_MODELS = {
    "alibabasglab/MossFormer2_SE_48K": {
        "model_key": "huggingface:alibabasglab/MossFormer2_SE_48K"
    }
}
# --------------------------------------------------------------------------- #


class ClearVoiceMossFormer2Backend(AudioEnhancementBackend):
    """
    Backend WAMA pour le moteur `clearvoice` (ClearerVoice-Studio), spécifiquement pour le
    modèle MossFormer2_SE_48K.

    Ce backend charge le checkpoint `last_best_checkpoint.pt` depuis le répertoire fourni par
    `component_paths` et utilise les classes internes de la librairie `clearvoice`
    (`SpeechModel` + `MossFormer2_SE_48K`) pour construire le réseau et effectuer l'inférence,
    en contournant les fonctions de téléchargement (`load_model`, `CLS_MossFormer2_SE_48K`).
    """

    ENGINE = "clearvoice"
    REQUIRED_PACKAGES = ["clearvoice"]
    PIP_PACKAGES = ["clearvoice==0.1.2"]
    name = "clearvoice_mossformer2_se_48k"
    display_name = "ClearVoice MossFormer2 SE 48K"
    recommended_vram_gb = 0.3

    #: Durée maximale (en secondes) que le moteur traite d'un bloc avant que la porte ne découpe.
    #: La documentation de MossFormer2 suggère 20 s pour le décodage en un seul bloc.
    WINDOW_SECONDS = 20.0

    def __init__(self) -> None:
        self._speech_model = None   # Instance de SpeechModel (porte decode_data)
        self._device: str | None = None
        self._args = None           # Namespace d'arguments pour le modèle

    # --------------------------------------------------------------------- #
    # Gestion du cycle de vie du modèle
    # --------------------------------------------------------------------- #

    def load(self, model: Optional[str] = None) -> bool:
        """
        Charge le modèle en mémoire.

        `model` est l'identifiant du catalogue (ex. "alibabasglab/MossFormer2_SE_48K").
        Le backend récupère le chemin du checkpoint via `component_paths` et construit
        le réseau en utilisant `SpeechModel` + `MossFormer2_SE_48K` (sans `CLS_MossFormer2_SE_48K`
        ni `load_model`, qui téléchargent).
        """
        if self.is_loaded:
            return True

        if model is None:
            raise RuntimeError("Le paramètre « model » est requis pour charger le backend.")

        if model not in SUPPORTED_MODELS:
            raise RuntimeError(f"Modèle inconnu pour ce backend : {model!r}")

        # Chemin du checkpoint
        catalog_key = SUPPORTED_MODELS[model]["model_key"]
        paths = component_paths(catalog_key)  # {role: Path}
        checkpoint_path: Path = paths["model"]  # Fichier .pt

        # Importations lourdes uniquement au moment du chargement
        import torch
        from clearvoice.networks import SpeechModel
        from clearvoice.models.mossformer2_se.mossformer2_se_wrapper import MossFormer2_SE_48K
        from clearvoice.network_wrapper import network_wrapper

        # Détermination du périphérique
        self._device = "cuda" if torch.cuda.is_available() else "cpu"

        # Construction des arguments : on reproduit `load_args_se` (lit le YAML de la librairie)
        wrapper = network_wrapper()
        wrapper.model_name = "MossFormer2_SE_48K"
        wrapper.load_args_se()

        # Surcharger les arguments critiques
        wrapper.args.checkpoint_dir = str(checkpoint_path.parent)
        wrapper.args.use_cuda = 1 if self._device == "cuda" else 0
        wrapper.args.network = "MossFormer2_SE_48K"
        wrapper.args.task = "speech_enhancement"

        # Instancier SpeechModel (base) — ne télécharge rien
        speech_model = SpeechModel(wrapper.args)
        speech_model.name = "MossFormer2_SE_48K"

        # Construire le réseau TestNet via le wrapper MossFormer2_SE_48K
        # (équivalent de `self.model = MossFormer2_SE_48K(args).model` dans CLS_MossFormer2_SE_48K)
        speech_model.model = MossFormer2_SE_48K(wrapper.args).model

        # Charger les poids manuellement (reproduction de `_load_model` sans `load_model`)
        self._load_checkpoint(speech_model.model, str(checkpoint_path))

        # Déplacer sur le périphérique et passer en mode évaluation
        speech_model.model.to(self._device)
        speech_model.model.eval()

        self._speech_model = speech_model
        self._args = wrapper.args
        return True

    @staticmethod
    def _load_checkpoint(model, checkpoint_path: str) -> None:
        """
        Charge un checkpoint .pt dans un module nn.Module, en reproduisant la logique de
        `SpeechModel._load_model` (clé 'model', gestion du préfixe 'module.').
        """
        import torch

        checkpoint = torch.load(checkpoint_path, map_location=lambda storage, loc: storage)

        # Déterminer le state_dict : clé 'model' ou le checkpoint lui-même
        if isinstance(checkpoint, dict) and 'model' in checkpoint:
            pretrained_model = checkpoint['model']
        else:
            pretrained_model = checkpoint

        state = model.state_dict()
        for key in state.keys():
            if key in pretrained_model and state[key].shape == pretrained_model[key].shape:
                state[key] = pretrained_model[key]
            elif key.replace('module.', '') in pretrained_model and \
                    state[key].shape == pretrained_model[key.replace('module.', '')].shape:
                state[key] = pretrained_model[key.replace('module.', '')]
            elif 'module.' + key in pretrained_model and \
                    state[key].shape == pretrained_model['module.' + key].shape:
                state[key] = pretrained_model['module.' + key]

        model.load_state_dict(state)

    @property
    def is_loaded(self) -> bool:
        """Indique si le modèle est déjà chargé en mémoire."""
        return self._speech_model is not None

    def unload(self) -> None:
        """Libère la mémoire occupée par le modèle."""
        if self._speech_model is not None:
            del self._speech_model
            self._speech_model = None
            self._args = None
            self._device = None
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
        Restaure la voix du fichier audio indiqué et écrit le résultat dans
        `output_path` (WAV mono 48 kHz, subtype FLOAT).

        Le fichier d'entrée est décodé via `self.read_input` qui renvoie un
        tableau `numpy.float32` mono à la fréquence attendue par le modèle (48 kHz).
        Le moteur `decode_data` attend un tableau 2D de forme (B, T) ; on reshape
        l'entrée mono 1D en (1, T) et on squeeze la sortie.
        """
        if not self.is_loaded:
            raise RuntimeError("Le backend n'est pas chargé ; appelez d'abord load().")

        if progress_callback:
            progress_callback(0)

        # Fréquence du modèle : 48 kHz
        model_sr = 48000

        # 1. Lecture de l'audio d'entrée (mono, 48 kHz, coupe comprise)
        #    read_input renvoie un numpy float32 1D de forme (T,)
        input_wave = self.read_input(work_audio, model_sr, kept)

        # 2. Reshape en 2D (1, T) : decode_data / decode_one_audio_mossformer2_se_48k
        #    attend un tableau de forme (B, T) et fait `b, t = inputs.shape`
        import numpy as np
        input_2d = input_wave.reshape(1, -1)

        # 3. Traitement via decode_data (gère le découpage interne si nécessaire)
        output_wave = self._speech_model.decode_data(input_2d)

        # S'assurer que c'est un numpy array float32 1D
        if isinstance(output_wave, np.ndarray):
            output_wave = output_wave.astype(np.float32)
        else:
            # Cas où decode_data retourne un torch.Tensor
            output_wave = output_wave.cpu().numpy().astype(np.float32)

        # Squeeze la dimension batch : (1, T) → (T,)
        output_wave = output_wave.reshape(-1)

        # 4. Sauvegarde du résultat en WAV flottant (subtype='FLOAT')
        import soundfile as sf
        sf.write(output_path, output_wave, model_sr, subtype='FLOAT')

        if progress_callback:
            progress_callback(100)

        return output_path
