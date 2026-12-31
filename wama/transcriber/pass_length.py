"""
La DURÉE DES PASSAGES d'un moteur de transcription, mesurée modèle par modèle — le réglage que le
transcriber déclare au mécanisme commun (`model_manager/services/engine_tuning.py`), qui mène les essais,
décide et garde le relevé. Ici : ce que le moteur déclare, comment un extrait s'écoute, et le banc.

Pourquoi une mesure (demande de Fabien, 2026-12-31) : Parakeet v3 et Parakeet Ultra ont la MÊME
configuration, au bit près, et l'un veut des passages de 10 s, l'autre de 60 s — rien de ce que publie un
modèle ne le dit. Ce qui se déduit : un moteur qui fait lui-même ses fenêtres (Whisper, FrWhisper) reçoit
l'audio entier ; un moteur qui reconnaît les locuteurs garde le plus long bloc, il les numéroterait à neuf à
chaque passage ; un modèle distant garde ce que son fournisseur accepte.
"""
import os
import time

from wama.common.backends.speech_to_text_base import PASS_LENGTH

BENCHMARK = 'speech_passages_v1'
#: Secondes. Cinq minutes suffisent à départager ces durées ; au-delà, seule la mémoire change.
LENGTHS = (10, 30, 60, 120, 300)
SILENCES = (0.0, 0.25)
#: Les enregistrements du banc : trois réunions (micros proches, plusieurs voix) et trois entretiens de
#: terrain — les deux façons dont une transcription se présente au labo. SUMM-RE 008a est écartée partout.
RECORDINGS = ('summ-re_test_007a_ECRH', 'summ-re_test_012c_EBPZ', 'summ-re_test_013c_EAPD',
              'cfpp_all_record-4', 'cfpp_all_record-5', 'cfpp_all_record-8')


def declared(row):
    """`(durée, silence)` que déclare le backend de la ligne `row`, None quand elle se déduit."""
    from wama.common import external_sources
    from wama.common.backends.manager import backend_for_model
    from wama.common.backends.speech_to_text_base import declared_passage
    engine = backend_for_model(row)
    if (engine is None or getattr(engine, 'supports_diarization', False)
            or external_sources.is_remote_provider(getattr(engine, 'ENGINE', ''))):
        return None
    seconds, silence = declared_passage(engine, row.model_key)
    return (float(seconds), silence) if seconds else None


def told(seconds, silence) -> str:
    around = f"{silence:g} s de silence autour".replace('.', ',') if silence else 'sans silence autour'
    return f"passages de {seconds:g} s, {around}"


def touches(card, before, after) -> bool:
    """La card a-t-elle été découpée autrement qu'elle ne le serait maintenant ? Un audio qui mêle les
    langues passe par phrases, quel que soit ce réglage."""
    languages = {s.get('language') for s in card.segments_json or [] if isinstance(s, dict)} - {None, ''}
    if len(languages) > 1:
        return False
    return before[1] != after[1] or float(card.duration_seconds or 0) > min(before[0], after[0])


def hear(model_key: str, extract: dict, seconds: float, silence: float) -> dict:
    """Un extrait du banc, entendu par le modèle en passages de `seconds` — dans son environnement."""
    from wama.common.services.environment_runner import model_environment, run_call
    environment = model_environment(model_key)
    if environment:
        return run_call(environment, _hear, [model_key, extract, seconds, silence], model_key=model_key)
    return _hear(model_key, extract, seconds, silence)


def _hear(model_key: str, extract: dict, seconds: float, silence: float) -> dict:
    """`{errors, words, size, seconds, growth_gb}` : le chemin d'une card (même porte, même découpage), la langue
    de l'extrait donnée comme la sonde la donne."""
    import soundfile as sf
    import torch

    from wama.common.services.text_metrics import word_error_rate
    from wama.common.utils.audio_decode import decode_window
    from wama.common.utils.work_dir import work_dir

    from .backends.manager import TranscriberBackendManager
    from .workers import _transcribe_maybe_chunked, get_backend
    backend = get_backend(model_key)
    if not TranscriberBackendManager.honours(backend, model_key):
        raise RuntimeError(f"« {model_key} » indisponible : aucun moteur ne le sert ici")
    wanted = TranscriberBackendManager.model_for_request(backend, model_key)
    if not (backend.load(wanted) if wanted else backend.load()):
        raise RuntimeError(f"« {model_key} » ne se charge pas")
    begin, end = float(extract['start']), float(extract['end'])
    resident = 0
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()
        resident = torch.cuda.memory_allocated()
    with work_dir('pass_length') as folder:
        path = os.path.join(str(folder), 'extract.wav')
        samples, rate = decode_window(media_path(extract['audio']), 16000, begin, end - begin)
        sf.write(path, samples, rate)
        started = time.perf_counter()
        result = _transcribe_maybe_chunked(backend, path, len(samples) / rate,
                                           {'language': extract['language']}, passage=(seconds, silence))
        elapsed = time.perf_counter() - started
    if not result.success:
        raise RuntimeError(result.error or 'transcription en échec')
    growth = (torch.cuda.max_memory_allocated() - resident) / 1024 ** 3 if torch.cuda.is_available() else 0.0
    score = word_error_rate(reference_text(extract), result.text or '', extract['language'])
    return {'errors': score.substitutions + score.deletions + score.insertions,
            'words': score.reference_length, 'size': round(end - begin, 2),
            'seconds': round(elapsed, 2), 'growth_gb': round(growth, 3)}


# ── le banc : des plages d'enregistrements déjà en médiathèque système ────────────────────────

def media_path(name: str) -> str:
    from django.conf import settings
    return os.path.join(str(settings.MEDIA_ROOT), name)


def reference_text(extract: dict) -> str:
    """Le mot à mot de la plage, relu de la transcription du corpus : le banc ne la recopie pas."""
    from .utils.transcript_documents import read_transcript_document
    segments = read_transcript_document(media_path(extract['reference'])).segments
    return ' '.join(s['text'] for s in sorted(segments, key=lambda s: s['start_time'])
                    if s['start_time'] >= extract['start'] and s['end_time'] <= extract['end'])


def longest_span(segments: list, longest: float) -> tuple:
    """`(début, fin)` de la plus longue plage de tête, `longest` secondes au plus, qui ne coupe la parole de
    personne : aucune phrase n'enjambe sa fin."""
    timed = sorted((float(s['start_time']), float(s['end_time'])) for s in segments)
    begin = timed[0][0]
    ends = [end for _start, end in timed if end - begin <= longest
            and not any(low < end < high for low, high in timed)]
    if not ends:
        raise ValueError(f"aucune plage de {longest:g} s au plus sans phrase coupée")
    return round(begin, 3), round(max(ends), 3)


def build_reference() -> dict:
    """La référence du banc, tirée de la médiathèque système (`asr_eval_corpus` y range les corpus)."""
    from wama.media_library.models import SystemAsset

    from .utils.transcript_documents import read_transcript_document
    entries = []
    for name in RECORDINGS:
        audio = SystemAsset.objects.get(name=name).file.name
        reference = SystemAsset.objects.get(name=f'{name}_reference').file.name
        segments = read_transcript_document(media_path(reference)).segments
        start, end = longest_span(segments, max(LENGTHS))
        entry = {'name': name, 'audio': audio, 'reference': reference, 'start': start, 'end': end,
                 'language': 'fr'}
        entry['words'] = len(reference_text(entry).split())
        entries.append(entry)
    return {'name': BENCHMARK, 'entries': entries}


def register() -> None:
    from wama.model_manager.services.engine_tuning import Tuning, register_tuning
    here = 'wama.transcriber.pass_length'
    register_tuning(Tuning(
        key=PASS_LENGTH, label='Durée des passages', task='transcription', benchmark=BENCHMARK,
        unit='audio_sec', rungs=LENGTHS, options=SILENCES, declared=f'{here}:declared', measure=f'{here}:hear',
        told=f'{here}:told', touches=f'{here}:touches'))
