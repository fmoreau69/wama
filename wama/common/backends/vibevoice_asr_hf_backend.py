"""
Backend VibeVoice-ASR-HF — transcription de parole via la librairie transformers.

Poids : snapshot HuggingFace `microsoft/VibeVoice-ASR-HF` (8 shards safetensors, ~15,5 Go en
BF16), chargé localement via `component_paths`. Le modèle est la variante Transformers-native
de VibeVoice ASR (Microsoft, 7B, Qwen2-based) : transcription, diarisation et horodatage
natifs en une passe, jusqu'à 60 min d'audio, 50+ langues, hotwords via `prompt`.

Moteur : transformers (≥5.3.0) — `VibeVoiceAsrForConditionalGeneration` + `AutoProcessor`.
Limites : nécessite ≥20 Go VRAM (BF16) ; sur CPU le chargement est possible mais très lent.
"""

import gc
import logging
from typing import Optional

from .speech_to_text_base import SpeechToTextBackend, TranscriptionResult, TranscriptionSegment

logger = logging.getLogger(__name__)

SUPPORTED_MODELS = {
    'microsoft/VibeVoice-ASR-HF': {
        'model_key': 'huggingface:microsoft/VibeVoice-ASR-HF',
    },
}


class VibeVoiceHFBackend(SpeechToTextBackend):
    """Speech-to-text via VibeVoice-ASR-HF (Transformers-native, 7B Qwen2-based)."""

    ENGINE = 'transformers'
    name = "vibevoice_hf"
    display_name = "VibeVoice ASR-HF (Transformers)"
    description = "VibeVoice-ASR 7B — diarisation + timestamps natifs, 50+ langues, 60 min."
    description_long = (
        "VibeVoice-ASR-HF (Microsoft, 7B, Qwen2-based): transcription, speaker diarisation "
        "and timestamps produced natively in a single pass. Supports up to 60 minutes of "
        "continuous audio, 50+ languages with code-switching, and custom hotwords via prompt. "
        "Requires ≥20 GB VRAM in BF16. ~15.5 GB on disk."
    )

    supports_diarization = True
    supports_timestamps = True
    supports_hotwords = True
    supports_streaming = False

    REQUIRED_PACKAGES = ['transformers']
    PIP_PACKAGES = ['transformers>=5.3.0']

    min_vram_gb = 16
    recommended_vram_gb = 20.0
    max_audio_seconds = 3600  # 60 minutes — budget tokens 64K du modèle

    def __init__(self):
        super().__init__()
        self._model = None
        self._processor = None

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def load(self, model_name: str = None) -> bool:
        """Charge le modèle VibeVoice-ASR-HF depuis les poids installés localement."""
        model = model_name or 'microsoft/VibeVoice-ASR-HF'

        if self._loaded and self._current_model == model:
            logger.info("[VibeVoiceHF] '%s' déjà chargé — réutilisation", model)
            return True

        try:
            import torch
            from transformers import AutoProcessor, VibeVoiceAsrForConditionalGeneration
            from wama.common.utils.model_components import component_paths

            if self._model is not None:
                self.unload()

            model_key = SUPPORTED_MODELS[model]['model_key']
            paths = component_paths(model_key)
            model_dir = str(paths['model'].parent)

            logger.info("[VibeVoiceHF] Chargement depuis %s", model_dir)

            # Libérer la VRAM avant chargement
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                torch.cuda.synchronize()
            gc.collect()

            # Processor (tokenizer + feature extractor) — fichiers annexes dans le même dossier
            logger.info("[VibeVoiceHF] Chargement du processor…")
            self._processor = AutoProcessor.from_pretrained(model_dir)

            # Modèle — BF16 sur GPU, float32 sur CPU ; device_map="auto" gère le multi-GPU
            use_cuda = torch.cuda.is_available()
            dtype = torch.bfloat16 if use_cuda else torch.float32
            device_map = "auto" if use_cuda else None

            logger.info("[VibeVoiceHF] Chargement du modèle (dtype=%s, device_map=%s)…",
                        dtype, device_map)
            self._model = VibeVoiceAsrForConditionalGeneration.from_pretrained(
                model_dir,
                torch_dtype=dtype,
                device_map=device_map,
            )
            self._model.eval()

            self._loaded = True
            self._current_model = model
            logger.info("[VibeVoiceHF] Modèle chargé sur %s", self._model.device)
            return True

        except Exception as e:
            logger.error("[VibeVoiceHF] Échec du chargement : %s", e, exc_info=True)
            self._model = None
            self._processor = None
            self._loaded = False
            return False

    def transcribe(self, audio_path: str, language: str = None,
                   hotwords: str = None, **kwargs) -> TranscriptionResult:
        """Transcrit un fichier audio avec diarisation et horodatage natifs."""
        if not self._loaded:
            return TranscriptionResult(success=False, text='', error='Modèle non chargé')

        import torch

        try:
            # Le modèle détecte la langue nativement ; `language` n'est pas passée au moteur.
            if language:
                logger.info("[VibeVoiceHF] Langue '%s' indiquée (détection native du modèle)", language)

            # Hotwords / contexte libre transmis comme prompt
            prompt = hotwords if hotwords else None

            # Préparer les entrées (audio + prompt optionnel)
            inputs = self._processor.apply_transcription_request(
                audio=audio_path,
                prompt=prompt,
            ).to(self._model.device, self._model.dtype)

            # Génération
            with torch.no_grad():
                output_ids = self._model.generate(**inputs)

            generated_ids = output_ids[:, inputs["input_ids"].shape[1]:]

            # Décodage au format structuré : liste de dicts {Start, End, Speaker, Content}
            parsed = self._processor.decode(generated_ids, return_format="parsed")[0]

            # Construire les segments
            segments = []
            if isinstance(parsed, list):
                for item in parsed:
                    if isinstance(item, dict):
                        seg = TranscriptionSegment(
                            speaker_id=str(item.get('Speaker', '')),
                            start_time=float(item.get('Start', 0.0)),
                            end_time=float(item.get('End', 0.0)),
                            text=item.get('Content', ''),
                        )
                        segments.append(seg)
            else:
                # Fallback : le décodage n'a pas produit de structure JSON valide
                text = str(parsed) if parsed else ''
                logger.warning("[VibeVoiceHF] Sortie non structurée, texte brut utilisé")
                segments = [TranscriptionSegment(
                    speaker_id='',
                    start_time=0.0,
                    end_time=0.0,
                    text=text,
                )]

            full_text = ' '.join(s.text for s in segments if s.text)

            return TranscriptionResult(
                success=True,
                text=full_text,
                language=language or '',
                segments=segments,
            )

        except Exception as e:
            logger.error("[VibeVoiceHF] Erreur de transcription : %s", e, exc_info=True)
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
        gc.collect()
        logger.info("[VibeVoiceHF] Modèle déchargé")

    def process(self, **kwargs):
        """Point d'entrée générique — délègue à transcribe."""
        return self.transcribe(**kwargs)
