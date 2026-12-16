"""
VibeVoice ASR Backend for Transcriber

Microsoft VibeVoice ASR — LLM-based model with native:
- Speaker diarization (who spoke when)
- Precise timestamps
- context_info: hotwords, speaker names, domain terms
- Up to 60 minutes of continuous audio (64K token budget)
- 50+ languages with code-switching

Installation (from GitHub — NOT pip install vibevoice):
    git clone https://github.com/microsoft/VibeVoice.git
    cd VibeVoice
    pip install -e .

Requires: CUDA GPU with ≥16 GB VRAM (tested on 24 GB).
"""

import gc
import logging
from typing import List, Optional

from .speech_to_text_base import SpeechToTextBackend, TranscriptionResult, TranscriptionSegment

logger = logging.getLogger(__name__)

MODEL_ID = "microsoft/VibeVoice-ASR"


class VibeVoiceBackend(SpeechToTextBackend):
    """
    Speech-to-text backend using Microsoft VibeVoice ASR.

    The processor's `context_info` parameter accepts free-form text:
    hotwords, speaker names, topics, technical terms — anything that
    helps the model recognise domain-specific vocabulary.

    Output includes native speaker diarization and timestamps;
    pyannote post-processing is therefore NOT applied.
    """

    #: Moteur piloté (contrat commun) — voir BaseModelBackend.ENGINE.
    ENGINE = 'vibevoice'
    name = "vibevoice"
    display_name = "VibeVoice ASR (Microsoft)"
    description = "VibeVoice-ASR — multi-speaker, accurate, one pass. Native diarisation + timestamps."
    description_long = (
        "VibeVoice ASR (Microsoft, 7B): transcription, speaker diarisation and timestamps "
        "produced natively in a single pass (no pyannote). Ideal for multi-speaker meetings and "
        "interviews. Slow to load (~10 min). Long audio is split automatically into segments "
        "(~20 min) and stitched back (timestamps included) to stay stable within the model's "
        "context budget. ~16–24 GB VRAM."
    )

    supports_diarization = True   # native — no pyannote needed
    supports_timestamps  = True
    supports_hotwords    = True   # via context_info parameter
    supports_streaming   = False

    # Dépendances (contrat commun). PIP_PACKAGES = [] VOLONTAIREMENT : `pip install vibevoice`
    # installe un paquet TTS homonyme SANS rapport — l'installation passe par git clone +
    # `pip install -e .`. Le model_installer ne doit donc rien proposer d'automatique ici.
    REQUIRED_PACKAGES = ['vibevoice']
    PIP_PACKAGES      = []

    min_vram_gb         = 16
    recommended_vram_gb = 24
    # Le crash sur audio long (cudaErrorUnknown) était un OVERFLOW int32 du GEMM CUDA dans lm_head —
    # corrigé par patch (patches/apply_patches.py #6 : logits sur le dernier token en génération).
    # Ce chunk n'est donc plus contre le crash mais un garde-fou MÉMOIRE (KV-cache) : 20 min tient
    # large sur 24 Go. Augmentable maintenant que le crash est réglé. workers.py découpe + recolle.
    max_audio_seconds   = 1200
    # Ce que le modèle peut ÉCRIRE pour un morceau : le plafond que Microsoft publie pour ces
    # poids (`generation_config.json` de microsoft/VibeVoice-ASR-HF, leur portage Transformers :
    # `max_new_tokens` 32768 ; le snapshot de cette voie-ci n'en porte pas). Jusqu'au 2026-12-16
    # le défaut était 512, posé à la création du backend (8061cfd96) et jamais passé par le
    # worker : un morceau de 20 min s'arrêtait après ~54 s de parole, son JSON coupé tombait dans
    # le repli brut (`_regex_parse`) — mesuré sur les cards #48, #5865, #5867, #5869 ; un audio
    # court (#141, #157, 47 s) n'atteignait pas le plafond.
    max_new_tokens      = 32768

    def __init__(self):
        super().__init__()
        self._model     = None
        self._processor = None
        self._device    = None

    # ------------------------------------------------------------------
    # Availability
    # ------------------------------------------------------------------

    @classmethod
    def is_available(cls) -> bool:
        """
        Check if the VibeVoice package is installed from GitHub.

        OVERRIDE assumé du défaut commun (find_spec) : la présence du paquet ne suffit PAS à
        conclure — le `pip install vibevoice` standard installe un paquet TTS sans rapport.
        Ce backend exige : git clone + pip install -e .
        """
        # On vérifie l'EXISTENCE du fichier du modeling ASR SANS exécuter d'import : importer
        # vibevoice lance son __init__ (TensorFlow + modeling) ≈ 140 s → ça ralentissait le 1er
        # chargement de la liste des modèles (volet droit / modales) après chaque restart, et
        # déclenchait la course d'imports accelerate. find_spec top-level n'exécute PAS __init__
        # (~3 ms) ; la présence de modeling_vibevoice_asr.py distingue l'ASR du paquet TTS homonyme.
        import importlib.util
        import os
        spec = importlib.util.find_spec('vibevoice')
        if not spec or not spec.submodule_search_locations:
            return False
        root = list(spec.submodule_search_locations)[0]
        return os.path.isfile(os.path.join(root, 'modular', 'modeling_vibevoice_asr.py'))

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def load(self, model_name: str = None) -> bool:
        """
        Load VibeVoice ASR model (7B, bfloat16).

        Args:
            model_name: HuggingFace model ID (default: 'microsoft/VibeVoice-ASR').

        Returns:
            True if loaded successfully.
        """
        model_path = model_name or MODEL_ID

        if self._loaded and self._current_model == model_path:
            logger.info(f"[VibeVoice] '{model_path}' already loaded — reusing")
            return True

        try:
            import os
            import torch

            if self._model is not None:
                self.unload()

            if not torch.cuda.is_available():
                logger.error("[VibeVoice] CUDA required — no GPU detected")
                return False

            self._device = "cuda"

            # Centralised cache
            cache_dir = None
            try:
                # Étape 2 (complétée le 06/09) : dossier lu à sa SOURCE. Ces constantes dérivaient
                # déjà de `settings.MODEL_PATHS` ; l'import d'app n'ajoutait qu'une indirection —
                # et il était RELATIF, donc invisible à la 1ʳᵉ version de la garde, qui ne
                # cherchait que les imports ABSOLUS. *Une garde ne couvre que la forme qu'elle
                # sait lire.*
                from django.conf import settings
                cache_dir = str(settings.MODEL_PATHS.get('speech', {}).get('vibevoice') or '')
                logger.info(f"[VibeVoice] Cache: {cache_dir}")
            except Exception:
                pass

            # Env NON muté (ROADMAP §5b, 2026-09-04) : `cache_dir` est passé aux
            # `from_pretrained` (proc_kwargs / model_kwargs ci-dessous).

            from vibevoice.modular.modeling_vibevoice_asr import VibeVoiceASRForConditionalGeneration
            from vibevoice.processor.vibevoice_asr_processor import VibeVoiceASRProcessor

            # Free VRAM before loading the 7B model
            torch.cuda.empty_cache()
            torch.cuda.synchronize()
            gc.collect()

            # Processor — no `language_model_pretrained_name` needed;
            # the model hub config contains that reference.
            logger.info("[VibeVoice] Loading processor…")
            proc_kwargs = {}
            if cache_dir:
                proc_kwargs['cache_dir'] = cache_dir
            self._processor = VibeVoiceASRProcessor.from_pretrained(
                model_path, **proc_kwargs
            )

            # Model — bfloat16 on CUDA
            # Use torch_dtype (standard HuggingFace key), not dtype —
            # dtype=<torch.dtype> is not JSON-serializable and crashes from_pretrained.
            logger.info("[VibeVoice] Loading model (may take a few minutes)…")
            model_kwargs = {
                "torch_dtype":        torch.bfloat16,
                "device_map":         "cuda",
                "attn_implementation": "sdpa",
                "trust_remote_code":  True,
            }
            if cache_dir:
                model_kwargs['cache_dir'] = cache_dir

            self._model = VibeVoiceASRForConditionalGeneration.from_pretrained(
                model_path, **model_kwargs
            )
            self._model.eval()

            self._loaded        = True
            self._current_model = model_path
            logger.info("[VibeVoice] Model loaded ✓ (7B bfloat16)")
            return True

        except ImportError as e:
            logger.error(
                f"[VibeVoice] Import failed — install from GitHub: "
                f"git clone https://github.com/microsoft/VibeVoice && pip install -e . ({e})"
            )
            return False
        except Exception as e:
            logger.error(f"[VibeVoice] Failed to load: {e}")
            self._model     = None
            self._processor = None
            self._loaded    = False
            return False

    def unload(self) -> None:
        """Unload model and free VRAM."""
        if self._model is not None or self._processor is not None:
            logger.info("[VibeVoice] Unloading…")
            del self._model
            del self._processor
            self._model     = None
            self._processor = None
            try:
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
                    torch.cuda.synchronize()
            except Exception:
                pass
            gc.collect()
            self._loaded        = False
            self._current_model = None
            logger.info("[VibeVoice] Unloaded")

    # ------------------------------------------------------------------
    # Transcription
    # ------------------------------------------------------------------

    def transcribe(
        self,
        audio_path: str,
        language: str = None,
        hotwords: str = None,
        **kwargs,
    ) -> TranscriptionResult:
        """
        Transcribe an audio file with VibeVoice ASR.

        Args:
            audio_path: Path to the audio file (any format ffmpeg can read).
            language:   Language hint — appended to context_info if provided.
            hotwords:   Comma-separated domain terms, speaker names, etc.
                        Passed as `context_info` to the processor.
            **kwargs:
                max_new_tokens (int, default `self.max_new_tokens`)
                do_sample      (bool, default False)

        Returns:
            TranscriptionResult with native diarized segments.
        """
        if not self._loaded or self._model is None:
            if not self.load():
                return TranscriptionResult(
                    success=False, text='',
                    error="Failed to load VibeVoice model",
                )

        try:
            import torch
            logger.info(f"[VibeVoice] Transcribing: {audio_path}")

            # Build context_info string
            context_parts = []
            if hotwords and hotwords.strip():
                context_parts.append(hotwords.strip())
            if language:
                context_parts.append(f"Language: {language}")
            context_info = "\n".join(context_parts) if context_parts else None

            if context_info:
                logger.info(f"[VibeVoice] context_info: {context_info[:100]}…")

            # Process audio — context_info goes here, not to generate()
            inputs = self._processor(
                audio=audio_path,
                sampling_rate=None,      # processor auto-reads from file
                return_tensors="pt",
                padding=True,
                add_generation_prompt=True,
                context_info=context_info,
            )
            inputs = {
                k: v.to(self._model.device) if isinstance(v, torch.Tensor) else v
                for k, v in inputs.items()
            }

            # Generation parameters
            gen_kwargs = {
                "max_new_tokens": int(kwargs.get('max_new_tokens') or self.max_new_tokens),
                "do_sample":      bool(kwargs.get('do_sample', False)),
                "pad_token_id":   self._processor.pad_id,
                "eos_token_id":   self._processor.tokenizer.eos_token_id,
            }

            # Generate
            logger.info("[VibeVoice] Generating…")
            with torch.inference_mode():
                output_ids = self._model.generate(**inputs, **gen_kwargs)

            # Decode only the newly generated tokens (skip the input prompt)
            input_len = inputs['input_ids'].shape[1]
            new_tokens = output_ids[0, input_len:]
            generated_text = self._processor.decode(new_tokens, skip_special_tokens=True)

            logger.info(f"[VibeVoice] Raw output: {len(generated_text)} chars")
            if len(new_tokens) >= gen_kwargs['max_new_tokens']:
                logger.warning(f"[VibeVoice] Plafond de {gen_kwargs['max_new_tokens']} jetons "
                               f"atteint : la sortie est COUPÉE (fin du morceau non transcrite)")

            # Parse structured output using the official post-processor
            segments = self._build_segments(generated_text)
            full_text = " ".join(s.text for s in segments) if segments else generated_text.strip()

            logger.info(f"[VibeVoice] Done — {len(segments)} segments")
            return TranscriptionResult(
                success  = True,
                text     = full_text,
                language = language or '',
                segments = segments,
            )

        except Exception as e:
            import traceback
            logger.error(f"[VibeVoice] Transcription failed: {e}")
            logger.debug(traceback.format_exc())
            return TranscriptionResult(success=False, text='', error=str(e))

    # ------------------------------------------------------------------
    # Segment parsing
    # ------------------------------------------------------------------

    def _build_segments(self, generated_text: str) -> List[TranscriptionSegment]:
        """
        Parse VibeVoice structured output.

        Tries the official `post_process_transcription()` method first
        (returns dicts with start_time / end_time / speaker_id / text).
        Falls back to regex parsing if it is unavailable.
        """
        # 1) Official post-processor (preferred)
        try:
            raw_segs = self._processor.post_process_transcription(generated_text)
            if raw_segs:
                result = []
                for seg in raw_segs:
                    result.append(TranscriptionSegment(
                        speaker_id = str(seg.get('speaker_id', '')),
                        start_time = float(seg.get('start_time', 0)),
                        end_time   = float(seg.get('end_time',   0)),
                        text       = str(seg.get('text', seg.get('content', ''))).strip(),
                        confidence = None,
                    ))
                return result
        except Exception as e:
            logger.debug(f"[VibeVoice] post_process_transcription failed: {e}")

        # 1bis) Extraction JSON robuste. Le modèle émet un tableau JSON souvent PRÉFIXÉ de texte ou
        # de fences markdown → json.loads brut échoue ("Expecting value: line 1 column 1"). On isole
        # le [...] et on mappe des clés flexibles (Start/End/Speaker/Content ou start_time/…).
        json_segs = self._json_parse(generated_text)
        if json_segs:
            return json_segs

        # 2) Regex fallback — handles bracket format
        return self._regex_parse(generated_text)

    def _json_parse(self, raw: str) -> List[TranscriptionSegment]:
        """Extrait et parse un tableau JSON de segments, même entouré de texte/markdown.
        Clés tolérées : Start|start_time|start, End|end_time|end, Speaker|speaker_id|speaker,
        Content|text|content. Timestamps en secondes (float). Renvoie [] si rien d'exploitable."""
        import json
        import re
        s = raw.strip()
        s = re.sub(r'^\s*```(?:json)?\s*', '', s)   # fence markdown ouvrante
        s = re.sub(r'\s*```\s*$', '', s)            # fence fermante
        i, j = s.find('['), s.rfind(']')
        if i == -1 or j == -1 or j <= i:
            return []
        try:
            data = json.loads(s[i:j + 1])
        except Exception:
            return []
        if not isinstance(data, list):
            return []
        segments = []
        for d in data:
            if not isinstance(d, dict):
                continue
            text = str(d.get('Content', d.get('text', d.get('content', '')))).strip()
            if not text:
                continue
            try:
                start = float(d.get('Start', d.get('start_time', d.get('start', 0))) or 0)
                end = float(d.get('End', d.get('end_time', d.get('end', 0))) or 0)
            except (TypeError, ValueError):
                start, end = 0.0, 0.0
            spk = d.get('Speaker', d.get('speaker_id', d.get('speaker', '')))
            segments.append(TranscriptionSegment(
                speaker_id=str(spk), start_time=start, end_time=end,
                text=text, confidence=None,
            ))
        return segments

    def _regex_parse(self, raw: str) -> List[TranscriptionSegment]:
        """
        Regex fallback for VibeVoice output.

        Handles bracket format:
          [Speaker_1 00:00:01.234 - 00:00:05.678] Hello world
        """
        import re
        pattern = (
            r'\[([^\]]+?)\s+'
            r'(\d{2}:\d{2}:\d{2}(?:\.\d+)?)'
            r'\s*-\s*'
            r'(\d{2}:\d{2}:\d{2}(?:\.\d+)?)\]\s*'
            r'(.+?)(?=\[|$)'
        )
        matches = re.findall(pattern, raw, re.DOTALL)
        segments = []
        for speaker, t_start, t_end, text in matches:
            text = text.strip()
            if text:
                segments.append(TranscriptionSegment(
                    speaker_id = speaker.strip(),
                    start_time = self._ts_to_seconds(t_start),
                    end_time   = self._ts_to_seconds(t_end),
                    text       = text,
                    confidence = None,
                ))

        if not segments and raw.strip():
            segments.append(TranscriptionSegment(
                speaker_id = '',
                start_time = 0.0,
                end_time   = 0.0,
                text       = raw.strip(),
                confidence = None,
            ))
        return segments

    @staticmethod
    def _ts_to_seconds(ts: str) -> float:
        """Convert HH:MM:SS[.mmm] string to seconds."""
        try:
            parts = ts.split(':')
            if len(parts) == 3:
                return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
            if len(parts) == 2:
                return int(parts[0]) * 60 + float(parts[1])
            return float(ts)
        except (ValueError, IndexError):
            return 0.0
