"""
Audio Preprocessing Module for WAMA Transcriber
================================================
Prétraitement IA avant transcription Whisper.

Remplace l'ancien pipeline (pydub normalize + noisereduce / spectral-gating) qui
dégradait souvent l'ASR (artefacts « musical noise », perte d'énergie de parole).
On s'appuie désormais sur le débruitage IA **DeepFilterNet** de l'enhancer
(discriminatif, préserve la structure de parole → sûr pour l'ASR), suivi d'une
mise au format ASR minimale : 16 kHz mono + normalisation crête légère.

Pas de couche de correction supplémentaire : le sur-traitement nuit à l'ASR.
Modern Whisper étant robuste au bruit, ce prétraitement reste OPTIONNEL.

Le backend DeepFilterNet est un singleton partagé (keep_loaded) : aucun
rechargement entre fichiers d'un batch, et il cohabite avec l'ASR (Whisper) en
VRAM (<1 Go). Voir wama/common/backends/audio_enhancement_base.restore_audio.
"""

import os
import logging

import numpy as np
import librosa
import soundfile as sf

logger = logging.getLogger(__name__)

_ASR_SR = 16000  # entrée native de Whisper


class AudioPreprocessor:
    """Prétraitement audio IA (un modèle `audio-enhance`, DeepFilterNet par défaut) + mise au format
    ASR."""

    def __init__(self, target_sr=_ASR_SR, noise_reduction=0.5, stationary=False):
        # `noise_reduction` / `stationary` : conservés pour compat d'API. L'ancien
        # spectral-gating (noisereduce) est remplacé par le débruitage IA et ces
        # paramètres ne sont plus utilisés.
        self.target_sr = target_sr or _ASR_SR

    def preprocess(self, input_path, output_path=None, model_key=None):
        """Débruite (IA) puis met l'audio au format ASR. Retourne le chemin de sortie.
        `model_key` : le modèle `audio-enhance` qui débruite (le select de la card, 2026-12-14),
        DeepFilterNet sans lui."""
        if not os.path.exists(input_path):
            raise FileNotFoundError(f"Le fichier {input_path} n'existe pas")

        if output_path is None:
            base = os.path.splitext(os.path.basename(input_path))[0]
            output_path = os.path.join(os.path.dirname(input_path), f"{base}_cleaned.wav")

        from wama.common.backends.audio_enhancer_files import DEEPFILTERNET_KEY
        model_key = model_key or DEEPFILTERNET_KEY
        logger.info(f"Prétraitement audio ({model_key}) : {input_path}")

        # 1) Débruitage IA par le modèle de la card (instance gardée chargée). Le débruitage
        # est un PROCESS déclaré depuis le 2026-10-21 (`function_specs`, `denoise`) : impossible,
        # il ÉCHOUE en le disant — sa ligne le montre, la transcription écoute l'audio nivelé.
        # Jusque-là il rendait l'audio non débruité en silence (un avertissement au journal).
        # Le MODÈLE porte son moteur ; le backend s'en dérive (2026-09-07) : le préprocesseur
        # demande « le backend de cette clé », plus une classe par chemin.
        from wama.common.backends.audio_enhancement_base import restore_audio
        from wama.common.backends.manager import backend_for_key
        backend = backend_for_key(model_key)
        if backend is None or not backend.is_available():
            raise RuntimeError(f"« {model_key} » indisponible : l'audio n'est pas débruité")
        tmp_denoised = output_path + ".dfn.wav"
        try:
            # mono=True : l'étape 2 reconvertit de toute façon en 16 kHz mono, donc
            # débruiter en stéréo ne change RIEN au résultat ASR et double la RAM
            # (un 2 h 21 stéréo à 48 kHz = 3,3 Go rien qu'en entrée). Gratuit. C'est un geste de
            # la porte (`restore_audio` mélange la source en UN canal, pour tout moteur) : sans
            # lui, elle débruiterait chaque canal pour les garder (2026-12-14).
            restore_audio(model_key, input_path, tmp_denoised, mono=True)
            source = tmp_denoised

            # 2) Mise au format ASR : 16 kHz mono + normalisation crête légère
            y, _ = librosa.load(source, sr=self.target_sr, mono=True)
            peak = float(np.max(np.abs(y))) if y.size else 0.0
            if peak > 0:
                y = y * (0.97 / peak)  # crête ~-0.26 dBFS, évite la saturation
            sf.write(output_path, y, self.target_sr, subtype='PCM_16')
        finally:
            if tmp_denoised and os.path.exists(tmp_denoised):
                try:
                    os.remove(tmp_denoised)
                except OSError:
                    pass

        logger.info(f"Prétraitement terminé : {output_path}")
        return output_path

    def preprocess_batch(self, input_files, output_dir=None, keep_originals=True):
        """Prétraite plusieurs fichiers. Retourne la liste des chemins traités."""
        processed = []
        for f in input_files:
            try:
                out = None
                if output_dir:
                    base = os.path.splitext(os.path.basename(f))[0]
                    out = os.path.join(output_dir, f"{base}_cleaned.wav")
                processed.append(self.preprocess(f, out))
            except Exception as e:
                logger.error(f"Erreur prétraitement {f} : {e}")
        return processed


def preprocess_audio_file(input_path, output_path=None, **kwargs):
    """Helper : prétraite rapidement un fichier audio."""
    return AudioPreprocessor(**kwargs).preprocess(input_path, output_path)
