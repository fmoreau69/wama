"""
Backend Cohere Transcribe 2 — transcription de parole via la librairie transformers.

Poids : snapshot HuggingFace `CohereLabs/cohere-transcribe-2.0` (model.safetensors, ~4 Go en
BF16), chargé localement via `component_paths`. Le modèle est un Conformer encoder-decoder
(2B paramètres) de Cohere Labs : transcription 14 langues, détection de langue automatique,
horodatage mot-à-mot (10 ms), modes verbatim/clean, forced alignment.

Moteur : transformers (5.27.1) — `AutoModelForSpeechSeq2Seq` + `AutoProcessor`
(`CohereAsrV2ForConditionalGeneration` / `CohereAsrV2Processor`).
Limites : ~5,2 Go VRAM pour 5 min d'audio, ~9,2 Go pour 26 min (mesuré 2026-12-29) ;
`max_audio_seconds = 1800` pour que le worker découpe au-delà. Pas de diarisation,
pas de hotwords, pas de streaming.
"""

import gc
import logging
from typing import Optional

from .speech_to_text_base import (SpeechToTextBackend, TranscriptionResult,
                                  TranscriptionSegment, segments_from_words)

logger = logging.getLogger(__name__)

SUPPORTED_MODELS = {
    'CohereLabs/cohere-transcribe-2.0': {
        'model_key': 'huggingface:CohereLabs/cohere-transcribe-2.0',
    },
}


class CohereTranscribeBackend(SpeechToTextBackend):
    """Speech-to-text via Cohere Transcribe 2 (Transformers, 2B Conformer encoder-decoder)."""

    ENGINE = 'transformers'
    name = "cohere_transcribe"
    display_name = "Cohere Transcribe 2 (Transformers)"
    description = "Cohere Transcribe 2 — 14 langues, horodatage mot-à-mot 10 ms, verbatim/clean."
    description_long = (
        "Cohere Transcribe 2 (Cohere Labs, 2B, Conformer encoder-decoder) : transcription "
        "14 langues avec détection automatique, horodatage mot-à-mot à 10 ms, modes "
        "verbatim et clean, forced alignment. ~4 Go sur disque, ~5,2 Go VRAM pour 5 min "
        "d'audio. Apache 2.0."
    )

    supports_diarization = False
    supports_timestamps = True
    supports_hotwords = False
    supports_streaming = False
    supports_clean_mode = True

    REQUIRED_PACKAGES = ['transformers']
    PIP_PACKAGES = ['transformers==5.27.1']

    min_vram_gb = 4
    recommended_vram_gb = 5.2
    max_audio_seconds = 1800  # 30 min — mesuré 2026-12-29 : 5,2 Go/5 min, 9,2 Go/26 min

    def __init__(self):
        super().__init__()
        self._model = None
        self._processor = None

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def load(self, model_name: str = None) -> bool:
        """Charge le modèle Cohere Transcribe 2 depuis les poids installés localement."""
        model = model_name or 'CohereLabs/cohere-transcribe-2.0'

        if self._loaded and self._current_model == model:
            logger.info("[CohereTranscribe] '%s' déjà chargé — réutilisation", model)
            return True

        try:
            import torch
            from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor
            from wama.common.utils.model_components import component_paths

            if self._model is not None:
                self.unload()

            model_key = SUPPORTED_MODELS[model]['model_key']
            paths = component_paths(model_key)
            model_dir = str(paths['model'].parent)

            logger.info("[CohereTranscribe] Chargement depuis %s", model_dir)

            # Libérer la VRAM avant chargement
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                torch.cuda.synchronize()
            gc.collect()

            # Processor (feature extractor + tokenizer + alignment tokenizer)
            logger.info("[CohereTranscribe] Chargement du processor…")
            self._processor = AutoProcessor.from_pretrained(model_dir)

            # Modèle — BF16 sur GPU, float32 sur CPU
            use_cuda = torch.cuda.is_available()
            dtype = torch.bfloat16 if use_cuda else torch.float32
            device_map = "auto" if use_cuda else None

            logger.info("[CohereTranscribe] Chargement du modèle (dtype=%s, device_map=%s)…",
                        dtype, device_map)
            self._model = AutoModelForSpeechSeq2Seq.from_pretrained(
                model_dir,
                torch_dtype=dtype,
                device_map=device_map,
            )
            self._model.eval()

            self._loaded = True
            self._current_model = model
            logger.info("[CohereTranscribe] Modèle chargé sur %s", self._model.device)
            return True

        except Exception as e:
            logger.error("[CohereTranscribe] Échec du chargement : %s", e, exc_info=True)
            self._model = None
            self._processor = None
            self._loaded = False
            return False

    def transcribe(self, audio_path: str, language: str = None,
                   hotwords: str = None, **kwargs) -> TranscriptionResult:
        """Transcrit un fichier audio avec horodatage mot-à-mot."""
        if not self._loaded:
            return TranscriptionResult(success=False, text='', error='Modèle non chargé')

        import torch

        try:
            # Langue : None = détection automatique par le modèle
            if language:
                logger.info("[CohereTranscribe] Langue '%s' indiquée", language)

            # Hotwords non supportées par ce modèle
            if hotwords:
                logger.info("[CohereTranscribe] Hotwords ignorées (non supportées)")

            # Mode de transcription : clean_mode (contrat) → transcript_mode (moteur)
            clean_mode = kwargs.get('clean_mode', False)
            transcript_mode = 'clean' if clean_mode else 'verbatim'

            # Préparer les entrées (audio + langue + mode)
            inputs = self._processor.apply_transcription_request(
                audio_path,
                language=language,
                transcript_mode=transcript_mode,
            ).to(self._model.device, dtype=self._model.dtype)

            # Génération avec logits d'alignement pour l'horodatage mot-à-mot
            with torch.no_grad():
                outputs = self._model.generate(**inputs, return_alignment_logits=True)

            # Décodage du texte (rejoint les chunks de l'audio long)
            transcripts = self._processor.decode(
                outputs.sequences,
                skip_special_tokens=True,
                audio_chunk_index=inputs["audio_chunk_index"],
            )
            text = transcripts[0] if isinstance(transcripts, list) else transcripts

            # Horodatage mot-à-mot via alignement forcé
            segments = []
            try:
                ts_input = transcripts if isinstance(transcripts, list) else [transcripts]
                timestamps = self._processor.align_word_timestamps(
                    ts_input,
                    outputs.alignment_logits,
                    inputs["attention_mask"],
                    language=language,
                    audio_chunk_index=inputs["audio_chunk_index"],
                )
                ts = timestamps[0] if isinstance(timestamps, list) else timestamps
                chunks = ts.get('chunks', [])
                if chunks:
                    words = [
                        {'word': c['text'], 'start': c['timestamp'][0], 'end': c['timestamp'][1]}
                        for c in chunks
                    ]
                    segments = segments_from_words(words, speaker_id='')
            except Exception as e:
                logger.warning("[CohereTranscribe] Horodatage indisponible : %s", e)
                segments = [TranscriptionSegment(
                    speaker_id='', start_time=0.0, end_time=0.0, text=text)]

            return TranscriptionResult(
                success=True,
                text=text,
                language=language or '',
                segments=segments,
            )

        except Exception as e:
            logger.error("[CohereTranscribe] Échec de la transcription : %s", e, exc_info=True)
            return TranscriptionResult(success=False, text='', error=str(e))

    def unload(self) -> None:
        """Décharge le modèle et libère la VRAM."""
        if self._model is not None:
            del self._model
            self._model = None
        if self._processor is not None:
            del self._processor
            self._processor = None
        self._loaded = False
        self._current_model = None
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                torch.cuda.synchronize()
        except ImportError:
            pass
        logger.info("[CohereTranscribe] Modèle déchargé")
