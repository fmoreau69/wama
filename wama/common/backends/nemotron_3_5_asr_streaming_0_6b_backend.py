"""
Backend Nemotron 3.5 ASR Streaming — transcription multilingue via transformers.

Poids : snapshot HuggingFace `nvidia/nemotron-3.5-asr-streaming-0.6b`
(model.safetensors, ~2,4 Go en F32), chargé localement via `component_paths`.
Le modèle est un FastConformer-CacheAware-RNNT 600 M paramètres (NVIDIA) :
transcription multilingue (40 locales), ponctuation et majuscules natives,
détection automatique de langue, horodatage au niveau du token (durations RNNT).

Moteur : transformers (≥5.13.0) — `AutoModelForRNNT` + `AutoProcessor`.
Limites : ~6,8 Go VRAM en F32 ; sur CPU le chargement est possible mais lent.
Le modèle est conçu pour le streaming (chunks configurables) mais fonctionne
en batch pour la transcription d'un fichier complet.
"""

import gc
import logging
import re
from typing import Optional

from .speech_to_text_base import (SpeechToTextBackend, TranscriptionResult,
                                  TranscriptionSegment, segments_from_words,
                                  words_from_pieces)

logger = logging.getLogger(__name__)

SUPPORTED_MODELS = {
    'nvidia/nemotron-3.5-asr-streaming-0.6b': {
        'model_key': 'huggingface:nvidia/nemotron-3.5-asr-streaming-0.6b',
        'max_audio_seconds': 300,
    },
}

# Tag de langue émis en mode auto : <xx-XX> après la ponctuation terminale.
_LANG_TAG_RE = re.compile(r'<([a-z]{2})-([A-Z]{2})>')


def _first_str(result) -> str:
    """`processor.decode` sur un batch rend une LISTE de chaînes (une par item) ;
    on n'a qu'un seul audio : on prend le premier élément."""
    if isinstance(result, (list, tuple)):
        return result[0] if result else ''
    return result if isinstance(result, str) else str(result)


class Nemotron35ASRBackend(SpeechToTextBackend):
    """Speech-to-text via Nemotron 3.5 ASR Streaming (Transformers, RNNT, 40 locales)."""

    ENGINE = 'transformers'
    name = "nemotron35_asr"
    display_name = "Nemotron 3.5 ASR Streaming (Transformers)"
    description = "NVIDIA Nemotron 3.5 ASR — 40 locales, RNNT streaming, horodatage token."
    description_long = (
        "NVIDIA Nemotron 3.5 ASR Streaming (600M, FastConformer-CacheAware-RNNT): "
        "multilingual transcription across 40 language-locales with native punctuation, "
        "capitalization, and automatic language detection. Word-level timestamps via RNNT "
        "durations. Designed for low-latency streaming but runs in batch mode here. "
        "~6.8 GB VRAM in F32. ~2.4 GB on disk."
    )

    supports_diarization = False
    supports_timestamps = True
    supports_hotwords = False
    supports_streaming = True

    REQUIRED_PACKAGES = ['transformers']
    PIP_PACKAGES = ['transformers>=5.13.0']

    min_vram_gb = 4
    recommended_vram_gb = 6.8
    max_audio_seconds = 300

    def __init__(self):
        super().__init__()
        self._model = None
        self._processor = None

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def load(self, model_name: str = None) -> bool:
        """Charge le modèle Nemotron 3.5 ASR depuis les poids installés localement."""
        model = model_name or 'nvidia/nemotron-3.5-asr-streaming-0.6b'

        if self._loaded and self._current_model == model:
            logger.info("[Nemotron35ASR] '%s' déjà chargé — réutilisation", model)
            return True

        try:
            import torch
            from transformers import AutoModelForRNNT, AutoProcessor
            from wama.common.utils.model_components import component_paths

            if self._model is not None:
                self.unload()

            model_key = SUPPORTED_MODELS[model]['model_key']
            paths = component_paths(model_key)
            model_dir = str(paths['model'].parent)

            logger.info("[Nemotron35ASR] Chargement depuis %s", model_dir)

            # Libérer la VRAM avant chargement
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                torch.cuda.synchronize()
            gc.collect()

            # Processor (tokenizer + feature extractor) — fichiers annexes dans le même dossier
            logger.info("[Nemotron35ASR] Chargement du processor…")
            self._processor = AutoProcessor.from_pretrained(model_dir)

            # Modèle — F32 (précision native du snapshot)
            use_cuda = torch.cuda.is_available()
            device_map = "auto" if use_cuda else None

            logger.info("[Nemotron35ASR] Chargement du modèle (device_map=%s)…", device_map)
            self._model = AutoModelForRNNT.from_pretrained(
                model_dir,
                device_map=device_map,
            )
            self._model.eval()

            # Poser la borne de durée du modèle chargé sur l'instance
            self.max_audio_seconds = SUPPORTED_MODELS[model].get('max_audio_seconds', 300)

            self._loaded = True
            self._current_model = model
            logger.info("[Nemotron35ASR] Modèle chargé sur %s", self._model.device)
            return True

        except Exception as e:
            logger.error("[Nemotron35ASR] Échec du chargement : %s", e, exc_info=True)
            self._model = None
            self._processor = None
            self._loaded = False
            return False

    def transcribe(self, audio_path: str, language: str = None,
                   hotwords: str = None, **kwargs) -> TranscriptionResult:
        """Transcrit un fichier audio avec horodatage au niveau du token (RNNT durations)."""
        if not self._loaded:
            return TranscriptionResult(success=False, text='', error='Modèle non chargé')

        import torch
        from transformers.audio_utils import load_audio

        try:
            # Hotwords non supportés par ce modèle
            if hotwords:
                logger.info("[Nemotron35ASR] Hotwords ignorés (non supportés)")

            # Langue : None → 'auto' (détection), sinon le code/la locale passée
            lang = language if language else 'auto'
            if language:
                logger.info("[Nemotron35ASR] Langue conditionnée : '%s'", lang)
            else:
                logger.info("[Nemotron35ASR] Détection automatique de langue")

            sampling_rate = self._processor.feature_extractor.sampling_rate
            audio = load_audio(audio_path, sampling_rate=sampling_rate)

            # Préparer les entrées
            inputs = self._processor(
                audio,
                sampling_rate=sampling_rate,
                language=lang,
                return_tensors="pt",
            )
            inputs = inputs.to(self._model.device, dtype=self._model.dtype)

            # Génération RNNT
            with torch.no_grad():
                output = self._model.generate(**inputs, return_dict_in_generate=True)

            sequences = output.sequences
            durations = getattr(output, 'durations', None)

            # Décodage — avec durations pour l'horodatage token
            token_timestamps = None
            if durations is not None:
                decoded = self._processor.decode(
                    sequences,
                    durations=durations,
                    skip_special_tokens=True,
                )
                # decode retourne (text_list, timestamps_list) quand durations est fourni
                if isinstance(decoded, tuple):
                    text = _first_str(decoded[0])
                    token_timestamps = decoded[1]
                else:
                    text = _first_str(decoded)
                    token_timestamps = None
            else:
                text = _first_str(self._processor.decode(sequences, skip_special_tokens=True))
                token_timestamps = None

            # En mode auto, extraire le tag de langue <xx-XX> émis après la ponctuation
            detected_language = ''
            if lang == 'auto':
                raw = self._processor.decode(sequences, skip_special_tokens=False)
                raw_str = _first_str(raw)
                match = _LANG_TAG_RE.search(raw_str)
                if match:
                    detected_language = match.group(1)
                    # Retirer le tag du texte propre
                    text = _LANG_TAG_RE.sub('', text).strip()

            # Construire les segments depuis les timestamps token
            segments = []
            if token_timestamps:
                # token_timestamps : liste (par item du batch) de listes de
                # {"token": str, "start": float, "end": float} (en secondes)
                pieces = token_timestamps[0] if token_timestamps else []
                # Mapper "token" → "word" pour words_from_pieces
                mapped = [{'word': p['token'], 'start': p['start'], 'end': p['end']}
                          for p in pieces]
                words = words_from_pieces(mapped)
                segments = segments_from_words(words, speaker_id='')

            if not segments and text:
                # Fallback : un seul segment sans horodatage
                segments = [TranscriptionSegment(
                    speaker_id='',
                    start_time=0.0,
                    end_time=0.0,
                    text=text.strip(),
                )]

            # Poser la langue détectée sur les segments
            if detected_language:
                for seg in segments:
                    seg.language = detected_language

            full_text = text.strip() if text else ' '.join(s.text for s in segments if s.text)

            return TranscriptionResult(
                success=True,
                text=full_text,
                language=detected_language or (language or ''),
                segments=segments,
            )

        except Exception as e:
            logger.error("[Nemotron35ASR] Échec de la transcription : %s", e, exc_info=True)
            return TranscriptionResult(success=False, text='', error=str(e))

    def unload(self) -> None:
        """Décharge le modèle et libère la mémoire."""
        if not self._loaded:
            return

        import torch

        self._model = None
        self._processor = None
        self._loaded = False
        self._current_model = None

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.synchronize()
        gc.collect()

        logger.info("[Nemotron35ASR] Modèle déchargé")
