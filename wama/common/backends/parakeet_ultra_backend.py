"""
Backend Parakeet Ultra — transcription de parole via la librairie transformers.

Poids : snapshot HuggingFace `moondream/parakeet-ultra` (1 fichier safetensors, ~1,17 Go en
F16/F32), chargé localement via `component_paths`. Le modèle est une variante post-entraînée
de `nvidia/parakeet-tdt-0.6b-v3` (Moondream, CC-BY-4.0) : même architecture (Parakeet TDT 0.6B),
même tokenizer, 25 langues européennes, horodatage natif au mot via les durées prédites (TDT).

Moteur : transformers (≥5.27.1) — `ParakeetForTDT` + `ParakeetProcessor`.
Limites : nécessite ≥1,5 Go VRAM ; sur CPU le chargement est possible mais lent.
Le snapshot ne publie ni `processor_config.json` ni `generation_config.json` : le processeur
et les paramètres de génération sont construits manuellement à partir des valeurs connues
du modèle de base `nvidia/parakeet-tdt-0.6b-v3` (mêmes réglages, confirmés par le README).

Le modèle porte une tête VAD interne (sous-échantillonneur de l'encodeur) que Photon utilise
pour découper l'audio long en segments ≤ 30 s. Dans le moteur transformers, ce découpage n'est
pas exposé comme un argument de `generate` : il est géré par la couche d'orchestration WAMA
(`max_audio_seconds` + `passage_silence_seconds`).
"""

import gc
import logging
from typing import Optional

from .speech_to_text_base import (
    SpeechToTextBackend,
    TranscriptionResult,
    TranscriptionSegment,
    segments_from_words,
    words_from_pieces,
)

logger = logging.getLogger(__name__)

SUPPORTED_MODELS = {
    'moondream/parakeet-ultra': {
        'model_key': 'huggingface:moondream/parakeet-ultra',
    },
}


class ParakeetUltraBackend(SpeechToTextBackend):
    """Speech-to-text via Parakeet Ultra (Transformers-native, 0.6B TDT, 25 langues)."""

    ENGINE = 'transformers'
    name = "parakeet_ultra"
    display_name = "Parakeet Ultra (Transformers)"
    description = "Parakeet Ultra 0.6B — 25 langues, horodatage au mot, TDT natif."
    description_long = (
        "Moondream Parakeet Ultra (post-trained from NVIDIA Parakeet TDT 0.6B v3): "
        "transcription de parole avec horodatage natif au mot (TDT), 25 langues européennes, "
        "meilleure précision que l'original sur FLEURS, bruit de fond et audio long. "
        "~1,2 Go sur disque, ~1,5 Go VRAM recommandée."
    )

    supports_diarization = False
    supports_timestamps = True
    supports_hotwords = False
    supports_streaming = False

    REQUIRED_PACKAGES = ['transformers', 'torch', 'soundfile', 'librosa']
    PIP_PACKAGES = ['transformers==5.27.1', 'torch', 'soundfile', 'librosa']

    min_vram_gb = 1.0
    recommended_vram_gb = 1.5
    max_audio_seconds = 30
    passage_silence_seconds = 0.25

    def __init__(self):
        super().__init__()
        self._model = None
        self._processor = None
        self._device = None

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def load(self, model_name: str = None) -> bool:
        """Charge le modèle Parakeet Ultra depuis les poids installés localement."""
        model = model_name or 'moondream/parakeet-ultra'

        if self._loaded and self._current_model == model:
            logger.info("[ParakeetUltra] '%s' déjà chargé — réutilisation", model)
            return True

        try:
            import torch
            from transformers import AutoTokenizer
            from transformers.models.parakeet.feature_extraction_parakeet import ParakeetFeatureExtractor
            from transformers.models.parakeet.processing_parakeet import ParakeetProcessor
            from transformers.models.parakeet.modeling_parakeet import ParakeetForTDT
            from wama.common.utils.model_components import component_paths

            if self._model is not None:
                self.unload()

            model_key = SUPPORTED_MODELS[model]['model_key']
            paths = component_paths(model_key)
            model_dir = str(paths['model'].parent)

            logger.info("[ParakeetUltra] Chargement depuis %s", model_dir)

            # Libérer la VRAM avant chargement
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                torch.cuda.synchronize()
            gc.collect()

            # Tokenizer — fichier tokenizer.json dans le dossier des poids
            logger.info("[ParakeetUltra] Chargement du tokenizer…")
            tokenizer = AutoTokenizer.from_pretrained(model_dir)

            # Feature extractor — construit manuellement (pas de preprocessor_config.json)
            # Valeurs issues du config.json (num_mel_bins=128) et du processor_config.json
            # du modèle de base nvidia/parakeet-tdt-0.6b-v3.
            logger.info("[ParakeetUltra] Construction du feature extractor…")
            feature_extractor = ParakeetFeatureExtractor(
                feature_size=128,
                sampling_rate=16000,
                hop_length=160,
                n_fft=512,
                win_length=400,
                preemphasis=0.97,
                padding_value=0.0,
            )

            # Processor — construit manuellement (pas de processor_config.json)
            logger.info("[ParakeetUltra] Construction du processeur…")
            self._processor = ParakeetProcessor(
                feature_extractor=feature_extractor,
                tokenizer=tokenizer,
                blank_token="<blank>",
                decoder_type="tdt",
            )

            # Modèle — F16 sur GPU, float32 sur CPU
            use_cuda = torch.cuda.is_available()
            dtype = torch.float16 if use_cuda else torch.float32
            self._device = 'cuda' if use_cuda else 'cpu'

            logger.info("[ParakeetUltra] Chargement du modèle (dtype=%s, device=%s)…",
                        dtype, self._device)
            self._model = ParakeetForTDT.from_pretrained(
                model_dir,
                torch_dtype=dtype,
            )
            self._model.to(self._device)
            self._model.eval()

            self._loaded = True
            self._current_model = model
            logger.info("[ParakeetUltra] Modèle chargé sur %s", self._device)
            return True

        except Exception as e:
            logger.error("[ParakeetUltra] Échec du chargement : %s", e, exc_info=True)
            self._model = None
            self._processor = None
            self._device = None
            self._loaded = False
            return False

    def transcribe(self, audio_path: str, language: str = None,
                   hotwords: str = None, **kwargs) -> TranscriptionResult:
        """Transcrit un fichier audio avec horodatage au mot (TDT)."""
        if not self._loaded:
            return TranscriptionResult(success=False, text='', error='Modèle non chargé')

        import torch
        import librosa

        try:
            # Le modèle détecte la langue nativement ; `language` n'est pas passée au moteur.
            if language:
                logger.info("[ParakeetUltra] Langue '%s' indiquée (détection native du modèle)", language)

            # Hotwords non supportés par ce moteur
            if hotwords:
                logger.warning("[ParakeetUltra] Hotwords non supportés, ignorés")

            # Charger l'audio à 16 kHz (taux du modèle)
            audio, _ = librosa.load(audio_path, sr=16000)

            # Préparer les entrées
            inputs = self._processor(
                audio,
                sampling_rate=16000,
                return_tensors="pt",
            )
            # Aligner le dtype et le device des entrées sur ceux du modèle
            inputs = inputs.to(self._model.device, dtype=self._model.dtype)

            # Génération — paramètres issus du generation_config.json du modèle de base
            with torch.no_grad():
                output = self._model.generate(
                    **inputs,
                    decoder_start_token_id=8192,
                    eos_token_id=3,
                    pad_token_id=2,
                    suppress_tokens=[8193, 8194, 8195, 8196, 8197],
                    output_attentions=False,
                    output_hidden_states=False,
                )

            # Décodage avec horodatage
            sequences = output.sequences
            durations = output.durations

            # Le processeur.decode gère le post-traitement des timestamps TDT
            decoded, timestamps = self._processor.decode(
                sequences,
                durations=durations,
                skip_special_tokens=True,
            )

            # `decoded` est une liste de chaînes (une par séquence du batch)
            # `timestamps` est une liste de listes de dicts {token, start, end} (en secondes)
            text = decoded[0] if isinstance(decoded, list) else decoded
            word_timestamps = timestamps[0] if isinstance(timestamps, list) and timestamps else []

            # Construire les segments à partir des mots horodatés
            # La librairie rend des BOUTS de mots (ex. " mo", "is") : les recoller en mots
            # complets via `words_from_pieces` avant de les regrouper en segments.
            pieces = []
            for ts in word_timestamps:
                word_text = ts.get('token', '')
                if word_text:
                    pieces.append({
                        'word': word_text,
                        'start': float(ts.get('start', 0.0)),
                        'end': float(ts.get('end', 0.0)),
                    })

            words = words_from_pieces(pieces)
            segments = segments_from_words(words, speaker_id='')

            # Si aucun mot horodaté, créer un segment unique
            if not segments and text:
                segments = [TranscriptionSegment(
                    speaker_id='',
                    start_time=0.0,
                    end_time=0.0,
                    text=text,
                )]

            # Déterminer la langue (détection native, on ne la connaît pas précisément)
            detected_language = language or ''

            return TranscriptionResult(
                success=True,
                text=text,
                language=detected_language,
                segments=segments,
            )

        except Exception as e:
            logger.error("[ParakeetUltra] Échec de la transcription : %s", e, exc_info=True)
            return TranscriptionResult(success=False, text='', error=str(e))

    def unload(self) -> None:
        """Décharge le modèle et libère la VRAM."""
        if not self._loaded:
            return

        import torch

        logger.info("[ParakeetUltra] Déchargement du modèle…")
        self._model = None
        self._processor = None
        self._device = None
        self._loaded = False
        self._current_model = None

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.synchronize()
        gc.collect()
        logger.info("[ParakeetUltra] Modèle déchargé")
