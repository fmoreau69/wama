"""
WAMA Common — transcription audio pour les apps NON-transcriber (describer).

DÉLÈGUE aux backends du transcriber depuis le 2026-08-13. Avant : ce module chargeait sa
PROPRE instance faster-whisper à CHAQUE appel puis la détruisait — un second chemin de
chargement à côté de `transcriber/backends/whisper_backend.py` (même modèle, même cache
`AI-models/models/speech/whisper` — vérifié identique —, mais ni singleton, ni VRAM
déclarée, ni hotwords). Le docstring prétendait même que le transcriber le partageait :
faux depuis longtemps, seul le describer l'importe.

Il ne reste ici que l'ADAPTATION : signature et `WhisperResult` conservés pour les
consommateurs (describer audio/vidéo n'utilisent que `.text`), exécution par
`get_backend('whisper')` — singleton géré, modèle GARDÉ chargé après l'appel (pattern
keep_loaded maison ; le reclaim du gouverneur l'évince si la VRAM manque ailleurs).

Depuis le 2026-10-13, `model_key` désigne N'IMPORTE QUEL modèle de transcription du catalogue
(le select du describer, même domaine que celui du transcriber) : résolu par le gestionnaire du
transcriber (`get_backend`), la variante demandée chargée (`model_for_request`), l'audio long
découpé par la règle du transcriber (`_transcribe_maybe_chunked`) quand le moteur a une durée
maximale. Sans clé, ou « auto », le chemin d'avant : Whisper large-v3.

Usage:
    from wama.common.utils.whisper_utils import transcribe_audio, WhisperResult

    result = transcribe_audio(audio_path)
    print(result.text, result.language, result.duration)
"""

import logging
from dataclasses import dataclass, field
from typing import List, Optional

logger = logging.getLogger(__name__)

DEFAULT_MODEL = 'large-v3'


@dataclass
class WhisperSegment:
    start: float
    end: float
    text: str
    words: list = field(default_factory=list)


@dataclass
class WhisperResult:
    text: str
    language: str
    duration: float
    segments: List[WhisperSegment] = field(default_factory=list)


def _heard(backend, audio_path: str, kwargs: dict, language, duration: float, kept, ctx):
    """L'écoute par la règle du transcriber, reprise telle quelle : le plan des langues quand une tâche
    écoute (`ctx`) sans langue donnée, le découpage — au-delà de ce que le moteur accepte, ou phrase par
    phrase quand l'audio mêle les langues — et la coupe de la card."""
    from wama.common.backends.speech_to_text_base import served_passage
    from wama.transcriber.workers import (_transcribe_maybe_chunked, language_options,
                                          language_plan)
    planned = not language and ctx is not None
    if not duration and (planned or served_passage(backend)[0]):
        from wama.common.utils.audio_decode import probe_duration_seconds
        duration = probe_duration_seconds(audio_path)
    if planned:
        kwargs.update(language_options(language_plan(
            audio_path, backend, duration=float(duration or 0), kept=kept,
            ensure_model=ctx.ensure_model,
            say=lambda text, level=None: ctx.console(text, level=level))))
    if ctx is not None:                    # l'arrêt demandé se lit pendant l'écoute, passage par passage
        kwargs['progress_callback'] = lambda ratio: ctx.check_current()
    result = _transcribe_maybe_chunked(backend, audio_path, float(duration or 0), kwargs, kept=kept)
    if ctx is not None and getattr(result, 'by_sentence', False):   # absent d'un worker pas encore relancé
        ctx.unusual_pace = True            # cette durée n'est la vitesse ni du modèle ni de l'étape
    return result


def transcribe_audio(
    audio_path: str,
    model_name: str = DEFAULT_MODEL,
    language: Optional[str] = None,
    device: str = 'auto',
    compute_type: Optional[str] = None,
    vad_filter: bool = True,
    word_timestamps: bool = True,
    beam_size: int = 5,
    model_key: Optional[str] = None,
    user=None,
    duration: float = 0.0,
    kept=None,
    ctx=None,
) -> WhisperResult:
    """
    Transcrit un fichier audio/vidéo VIA un backend de transcription du transcriber.

    Args:
        audio_path:      Chemin du fichier audio / vidéo.
        model_name:      Taille du modèle Whisper (défaut : 'large-v3') — chemin sans `model_key`.
        language:        Code ISO 639-1, ou None pour auto-détection.
        device:          IGNORÉ (délégué) — le backend choisit device et compute type.
        compute_type:    IGNORÉ (délégué) — idem.
        vad_filter:      Retirer les silences (Voice Activity Detection).
        word_timestamps: Timing mot-à-mot dans les segments.
        beam_size:       Largeur du beam search.
        model_key:       Clé de catalogue d'un modèle de transcription ; None / « auto » = Whisper
                         large-v3, comme avant.
        user:            Celui pour qui un modèle DISTANT est appelé (sa clé, ses droits) — un
                         distant sans utilisateur est refusé : il partirait avec la clé de l'instance.
        duration:        Durée de l'audio (s) : au-delà de ce qu'un moteur accepte, l'audio est
                         découpé (règle du transcriber). 0 = inconnue : elle se lit du fichier.
        kept:            La coupe d'une card en POINTAGES sur `audio_path` (`[[début, fin], …]`,
                         `TaskContext.kept_ranges`) : seules ces plages sont entendues, par la
                         route du transcriber sous une coupe (`workers._transcribe_maybe_chunked`), et les
                         segments rendus sont sur l'axe de la SOURCE. None : le fichier entier.
        ctx:             Le contexte de la tâche qui écoute (`TaskContext`) : sans `language`, le
                         moteur reçoit alors le plan des langues du transcriber, Whisper compris
                         depuis le 2026-12-30 (`workers.language_plan` : la sonde écoute tout
                         l'audio, son modèle demandé à la route) — sinon chaque passage redétecte
                         la sienne (2026-12-24 : la 1re tranche d'une chanson française rendue en
                         anglais). None : comme avant, une langue par passage.

    Returns:
        WhisperResult avec .text, .language, .duration, .segments.
        NB : .duration = fin du dernier segment (le contrat TranscriptionResult ne porte
        pas la durée du média) — aucun consommateur actuel ne la lit.

    Raises:
        RuntimeError si le chargement ou la transcription échoue.
    """
    from wama.common.utils.auto_model import is_auto
    from wama.transcriber.backends.manager import TranscriberBackendManager, get_backend

    kwargs = dict(language=language, vad_filter=vad_filter, enable_timestamps=word_timestamps,
                  beam_size=beam_size)
    if model_key and not is_auto(model_key):
        if TranscriberBackendManager._is_remote_key(model_key) and user is None:
            raise RuntimeError(f"« {model_key} » est un modèle distant : il ne s'appelle que pour "
                               "un utilisateur, avec sa clé.")
        backend = get_backend(model_key, user=user)
        wanted = TranscriberBackendManager.model_for_request(backend, model_key)
        if not (backend.load(wanted) if wanted else backend.load()):
            raise RuntimeError(f"Chargement du modèle « {model_key} » impossible")
        res = _heard(backend, audio_path, kwargs, language, duration, kept, ctx)
    else:
        backend = get_backend('whisper')
        if not backend.load(model_name):        # no-op si déjà chargé avec ce modèle
            raise RuntimeError(f"Chargement du modèle Whisper '{model_name}' impossible")
        res = _heard(backend, audio_path, kwargs, language, duration, kept, ctx)
    if not res.success:
        raise RuntimeError(res.error or 'Transcription échouée')

    segments = [
        WhisperSegment(start=s.start_time, end=s.end_time, text=s.text, words=s.words or [])
        for s in res.segments
    ]
    logger.info(f"[whisper_utils] Délégué au backend transcriber — "
                f"{len(res.text)} chars, {len(segments)} segments, lang={res.language}")
    return WhisperResult(
        text=res.text,
        language=res.language,
        duration=segments[-1].end if segments else 0.0,
        segments=segments,
    )
