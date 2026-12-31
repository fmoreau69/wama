"""
Transcriber Celery Workers

Background tasks for audio transcription using pluggable backends.
"""

import logging
import os
from celery import shared_task
from django.core.cache import cache
from django.db import close_old_connections

from .models import Transcript, TranscriptSegment
from wama.common.utils.console_utils import push_console_line
from wama.common.utils.task_skeleton import WAITS, ServiceNotReady

# Import backend system
try:
    from wama.common.backends.speech_to_text_base import served_passage
    from .backends import get_backend, get_available_backends, TranscriptionResult
    BACKENDS_AVAILABLE = True
except ImportError:
    BACKENDS_AVAILABLE = False

logger = logging.getLogger(__name__)


def _ingested_audio(transcript: Transcript, path: str, _name: str = '') -> list:
    """Ce que la card dit de l'audio reçu (durée affichée, codec, fréquence, canaux) — le `derive` de
    `Transcript.WAMA_INGEST` : lu au dépôt, à l'arrivée d'une adresse et quand le fichier est remplacé
    (2026-12-31). Un audio que la sonde ne lit pas ne garde rien de celui d'avant."""
    from wama.common.utils.media_probe import probe_audio
    info = probe_audio(path)
    transcript.duration_seconds = info.get('duration') or 0
    transcript.duration_display = info.get('duration_display') or ''
    transcript.properties = info.get('properties') or ''
    return ['duration_seconds', 'duration_display', 'properties']


def _set_progress(transcript: Transcript, value: int, *, force: bool = False) -> None:
    """Update transcript progress in cache and database."""
    key = f"transcriber_progress_{transcript.id}"
    current = cache.get(key)
    if current is None:
        current = Transcript.objects.filter(pk=transcript.id).values_list('progress', flat=True).first()
    if not force and current is not None and value < current and value != 0:
        value = int(current)
    cache.set(key, value, timeout=3600)
    Transcript.objects.filter(pk=transcript.id).update(progress=value)


def _set_status_message(transcript: Transcript, message: str) -> None:
    """Message d'étape courant (« action en cours ») affiché sur la card pendant le traitement.

    Stocké en cache (lecture par la vue `progress`) pour éviter d'écrire en base à chaque étape.
    """
    cache.set(f"transcriber_status_msg_{transcript.id}", message or '', timeout=3600)


def _console(user_id: int, message: str, level: str = None) -> None:
    """Send message to user's console."""
    try:
        if level is None:
            msg_lower = message.lower()
            if any(w in msg_lower for w in ['error', 'failed', '\u2717', 'erreur']):
                level = 'error'
            elif any(w in msg_lower for w in ['warning', 'attention']):
                level = 'warning'
            elif any(w in msg_lower for w in ['[debug]', '[parallel']):
                level = 'debug'
            else:
                level = 'info'
        push_console_line(user_id, message, level=level, app='transcriber')
    except Exception:
        pass


def partial_text_said(backend) -> str:
    """Ce que la card dit, pendant la transcription, du texte qu'elle va montrer : un moteur qui
    DÉCLARE rendre son texte au fil de l'eau (`supports_partial_text`, Whisper, FrWhisper) le montre
    au fur et à mesure ; un autre le rend d'un bloc — à la fin, ou passage par passage quand l'audio
    est découpé (`_transcribe_passes`). 2026-12-12 : un moteur muet laissait croire à une panne."""
    if getattr(backend, 'supports_partial_text', False):
        return "Le texte s'affiche au fur et à mesure."
    return ("Ce modèle rend son texte d'un bloc : il s'affichera à la fin (ou passage par passage "
            "pour un audio long).")


def _set_partial_text(transcript_id: int, text: str) -> None:
    """Texte partiel de transcription — BRIQUE COMMUNE (2026-08-13) : une seule clé,
    lue par l'endpoint de progression ET par le volet `?side=during` (during_preview)."""
    from wama.common.utils.preview_utils import publish_partial_text
    publish_partial_text('transcriber', transcript_id, text)


def _get_output_stem(transcript: Transcript, backend_name: str) -> str:
    """Build the output filename stem: {input_stem}_{backend}."""
    input_stem = os.path.splitext(os.path.basename(transcript.audio.name))[0]
    return f"{input_stem}_{backend_name}" if backend_name else input_stem


def _get_output_dir(transcript: Transcript) -> str:
    """Get (and create) the output directory for a transcript."""
    from wama.common.utils.media_paths import get_app_media_path
    output_dir = get_app_media_path('transcriber', transcript.user_id, 'output')
    output_dir.mkdir(parents=True, exist_ok=True)
    return str(output_dir)


def _save_output_files(transcript: Transcript, backend_name: str) -> None:
    """Save SRT (after diarization) and enriched TXT (after all steps) to output folder."""
    try:
        output_dir = _get_output_dir(transcript)
        stem = _get_output_stem(transcript, backend_name)

        # ── SRT (diarization-aware) ────────────────────────────────────────
        # Le MÊME rendu que le téléchargement (2026-12-04) : il avait le sien, sans les noms donnés
        # aux locuteurs, et une réplique de durée nulle pour un texte sans heures.
        from wama.common.utils.subtitles import render_subtitles
        from .utils.transcript_documents import subtitle_cues
        cues = subtitle_cues(transcript)
        if cues:
            srt_path = os.path.join(output_dir, f"{stem}.srt")
            with open(srt_path, 'w', encoding='utf-8') as f:
                f.write(render_subtitles(cues, 'srt'))

        # ── TXT (enriched — called AFTER summary + coherence) ─────────────
        txt_path = os.path.join(output_dir, f"{stem}.txt")
        with open(txt_path, 'w', encoding='utf-8') as f:
            # Une section par process : l'écriture du format vit avec sa relecture
            # (`transcript_documents.enriched_text`, sections = faces de l'aperçu).
            from .utils.transcript_documents import enriched_text
            f.write(enriched_text(transcript))

        _console(transcript.user_id, f"Fichiers de sortie sauvegardés: {stem}.txt / .srt")
    except Exception as e:
        _console(transcript.user_id, f"Avertissement: sauvegarde fichiers de sortie échouée ({e})")


def _save_segments(transcript: Transcript, segments) -> int:
    """
    Save transcription segments to database.

    Args:
        transcript: Transcript instance
        segments: list of `TranscriptionSegment` (the ASR output, or the same after diarization)

    Returns:
        Number of segments saved
    """
    if not segments:
        return 0

    # Delete existing segments
    TranscriptSegment.objects.filter(transcript=transcript).delete()

    # Create new segments
    segments_to_create = []
    for i, seg in enumerate(segments):
        segments_to_create.append(TranscriptSegment(
            transcript=transcript,
            speaker_id=seg.speaker_id,
            start_time=seg.start_time,
            end_time=seg.end_time,
            text=seg.text,
            confidence=seg.confidence,
            order=i
        ))

    TranscriptSegment.objects.bulk_create(segments_to_create)

    # Also save segments as JSON backup
    transcript.segments_json = [s.to_dict() for s in segments]
    transcript.save(update_fields=['segments_json'])

    return len(segments_to_create)


# ── Découpage des audios longs (chunking + recollage des timestamps) ─────────
def _split_audio_chunks(audio_path: str, chunk_seconds: float, out_dir: str, silence: float = 0.0):
    """Découpe l'audio en morceaux ≤ chunk_seconds. Retourne [(chunk_path, start_offset_s), …].
    Lecture par tranches via soundfile (un morceau en mémoire à la fois). `silence` : secondes de silence
    écrites avant et après chaque morceau (`passage_silence_seconds` du moteur) ; le décalage rendu reste
    celui de l'audio, `_without_silence` les retire des temps.

    Chaque coupe tombe au point le plus CALME des `PAUSE_SEARCH_SECONDS` qui précèdent la limite
    (`speech_activity.quietest_point`, 2026-10-02) — plus à intervalle fixe, qui tranchait un mot
    à chaque limite (limite v1 laissée ouverte, `TRANSCRIBER_CORRECTION §10.5`). Mesuré le jour
    même : LinTO, entraîné sur des énoncés de 30 s au plus, rendait la MOITIÉ des mots en une passe
    de 300 s (WER 54 %), 39 % en fenêtres de 30 s coupées dans une pause."""
    import soundfile as sf

    from wama.common.utils.speech_activity import PAUSE_SEARCH_SECONDS, quietest_point
    src = audio_path
    try:
        info = sf.info(src)
    except Exception:
        # Format non lisible par soundfile (ex. m4a) → transcode en wav (brique commune).
        from wama.common.utils.audio_decode import transcode_to_wav
        src = transcode_to_wav(audio_path, os.path.join(out_dir, "_decoded.wav"))
        info = sf.info(src)
    sr = info.samplerate
    total = info.frames
    step = max(int(chunk_seconds * sr), 1)
    chunks, idx, start = [], 0, 0
    search = int(min(PAUSE_SEARCH_SECONDS, chunk_seconds / 2) * sr)
    while start < total:
        stop = min(start + step, total)
        if stop < total and search > 0:
            low = max(stop - search, start + 1)
            tail, _ = sf.read(src, start=low, stop=stop, dtype='float32')
            at = quietest_point(tail, sr)
            if at is not None:
                stop = low + int(at * sr)
        data, _ = sf.read(src, start=start, stop=stop, dtype='float32')
        cpath = os.path.join(out_dir, f"_chunk_{idx:03d}.wav")
        if silence:
            import numpy as np
            quiet = np.zeros((int(silence * sr),) + data.shape[1:], dtype=data.dtype)
            data = np.concatenate([quiet, data, quiet])
        sf.write(cpath, data, sr)
        chunks.append((cpath, start / float(sr)))
        start, idx = stop, idx + 1
    return chunks


def _offset_segments(segments, offset: float):
    """Décale les timestamps (segment ET mots) de `offset` secondes — pour recoller un chunk."""
    for seg in segments or []:
        seg.start_time = (seg.start_time or 0) + offset
        seg.end_time = (seg.end_time or 0) + offset
        for w in (seg.words or []):
            if isinstance(w, dict):
                if w.get('start') is not None:
                    w['start'] += offset
                if w.get('end') is not None:
                    w['end'] += offset
    return segments or []


def _without_silence(result, silence: float, seconds: float):
    """Les temps d'un passage entendu entre deux silences, rendus à l'axe du passage : ramenés de
    `silence`, et tenus dans ses `seconds` (un mot daté dans le silence appartient au bord)."""
    if silence and result is not None:
        def hold(value):
            return min(max((value or 0.0) - silence, 0.0), seconds)
        for seg in result.segments or []:
            seg.start_time, seg.end_time = hold(seg.start_time), hold(seg.end_time)
            for word in seg.words or []:
                if isinstance(word, dict):
                    word.update({k: hold(word[k]) for k in ('start', 'end') if word.get(k) is not None})
    return result


def _is_remote(backend) -> bool:
    from wama.common import external_sources
    return external_sources.is_remote_provider(getattr(backend, 'ENGINE', ''))


def _completed(result, audio_path: str, duration: float, kwargs: dict):
    """Ce que tout moteur doit à la card, complété quand il ne le dit pas (2026-12-30, relecture à neuf de
    Cohere) : la LANGUE d'un passage — un moteur qui choisit seul sa langue ne la rend pas toujours (Cohere,
    FrWhisper, Kyutai, VibeVoice) ; elle se lit alors au TEXTE rendu, sinon c'est celle du plan — et le TEMPS
    d'un texte sans aucun segment daté : un segment sur la durée entendue, comme le fait le moteur NeMo, sans
    quoi l'éditeur, le SRT et les locuteurs perdent un texte que la card montre."""
    if result is None or not result.success or not (result.text or '').strip():
        return result
    if not result.language:
        from wama.common.utils.text_language import detect_text_language
        if kwargs.get('multilingual'):
            # Un bloc qui mêle les langues (VibeVoice garde le sien) : chaque segment se lit à SON texte ; trop
            # court pour en juger, il suit le précédent. Une seule langue pour tous serait fausse.
            previous = None
            for segment in result.segments or []:
                segment.language = segment.language or detect_text_language(segment.text) or previous
                previous = segment.language
        result.language = (kwargs.get('language') or detect_text_language(result.text)
                           or kwargs.get('fallback_language') or '')
    if not any((s.end_time or 0) > (s.start_time or 0) for s in result.segments or []):
        if not duration:
            from wama.common.utils.audio_decode import probe_duration_seconds
            duration = probe_duration_seconds(audio_path)
        if duration:
            from wama.common.backends.speech_to_text_base import TranscriptionSegment
            result.segments = [TranscriptionSegment(speaker_id='', start_time=0.0,
                                                    end_time=round(float(duration), 2),
                                                    text=result.text.strip())]
    return result


def _longest_pass(backend, kwargs: dict, cap):
    """La durée (s) du plus long passage que `backend` reçoit d'un bloc ; None = l'audio entier. `cap`, la
    durée que WAMA lui sert (`served_passage` : mesurée, sinon déclarée), et au plus une phrase (`spoken_language.MIXED_PASS_SECONDS`) quand
    l'audio mêle les langues (`multilingual`, 2026-12-29) : c'est ce qui tient « chaque passage est transcrit
    dans la sienne » pour un moteur qui ne lit pas cette option. Deux gardent leur bloc : celui qui
    reconnaît lui-même les locuteurs (il les numéroterait à neuf à chaque phrase ; VibeVoice suit seul les
    langues, 0,07) et un fournisseur distant (chaque passage est un appel, compté à son quota)."""
    from wama.common.utils.spoken_language import MIXED_PASS_SECONDS
    if (not kwargs.get('multilingual') or getattr(backend, 'supports_diarization', False)
            or _is_remote(backend)):
        return cap
    return min(cap or MIXED_PASS_SECONDS, MIXED_PASS_SECONDS)


def _transcribe_maybe_chunked(backend, audio_path: str, duration: float, kwargs: dict,
                              kept=None, passage=None):
    """
    Transcrit l'audio. Si sa durée dépasse la capacité du moteur (`max_audio_seconds`,
    ex. VibeVoice ~55 min) — ou une phrase, quand l'audio mêle les langues (`_longest_pass`) —, le
    DÉCOUPE en morceaux, transcrit chacun et RECOLLE les timestamps (offset = début du morceau).
    Moteurs illimités (Whisper), une seule langue → chemin direct.

    `kept` (2026-12-01, `ROUTE §10.7.14 ⑱`) : les plages que la card GARDE (sa coupe) — chacune
    est transcrite à part, comme un morceau (`_transcribe_kept`), ses temps recollés sur l'axe de
    la SOURCE : la transcription reste datée sous l'aperçu, rien de masqué n'est entendu.

    `passage` : `(durée, silence)` imposés, à la place de ceux que WAMA sert au moteur
    (`served_passage`) — les ESSAIS du réglage mesuré (`pass_length`), personne d'autre.

    Limite connue : coupes sans recouvrement, dans la pause la plus calme (`_split_audio_chunks`) → un mot
    à la frontière peut être imparfait ; et la diarisation est indépendante par morceau
    (les identifiants de locuteurs ne sont pas réconciliés d'un morceau à l'autre).
    """
    if kept:
        return _transcribe_kept(backend, audio_path, kwargs, kept)
    served, silence = passage or served_passage(backend)
    cap = _longest_pass(backend, kwargs, served)
    if cap and not duration:
        # Durée INCONNUE n'est pas « court » (2026-12-28) : 26 min passées d'un bloc à un moteur de 30 s.
        from wama.common.utils.audio_decode import probe_duration_seconds
        duration = probe_duration_seconds(audio_path)

    def heard(path, kw, seconds=0.0, around=0.0):
        result = backend.transcribe(audio_path=path, **kw)
        if around:
            import soundfile as sf
            seconds = max(sf.info(path).duration - 2 * around, 0.0)
        return _completed(_without_silence(result, around, seconds), path, seconds, kw)
    if not cap or not duration or (duration <= cap and not silence):
        return heard(audio_path, kwargs, duration)

    # Les morceaux : des copies de LECTURE, dans le dossier de travail commun (retiré même sur erreur).
    from wama.common.utils.work_dir import work_dir
    with work_dir('transcriber_chunks') as tmp:
        passes = [((lambda path: lambda kw: heard(path, kw, around=silence))(cpath), offset, 1.0)
                  for cpath, offset in _split_audio_chunks(audio_path, cap, str(tmp), silence)]
        result = _transcribe_passes(kwargs, passes)
        result.by_sentence = cap != served
        return result


def _transcribe_passes(kwargs: dict, passes):
    """Les PASSAGES d'un même audio (`(transcrire, décalage, part)` : les morceaux d'un audio trop
    long, les plages que la card garde), transcrits l'un après l'autre et RECOLLÉS en un résultat —
    une seule écriture pour les deux (revérification du 2026-12-01 : la boucle était recopiée).
    Chaque passage reçoit sa fenêtre de l'avancement (sa `part` du total) ; ses temps se recalent
    de son `décalage` (`_offset_segments`) ; s'il hésite, il reprend la langue du précédent (plus
    proche que la langue majoritaire de la sonde : une bascule dure plusieurs phrases). Un passage
    qui rend None (rien à entendre) compte dans l'avancement et se saute ; le premier en échec
    fait l'échec.

    La langue du tout est la plus PARLÉE (`dominant_language`), pas celle du premier passage
    (2026-12-04) : l'intro de deux chansons anglaises, entendue « zh », les disait chinoises. La
    card du transcriber faisait déjà ce calcul ensuite ; les appelants de `transcribe_audio`
    (paroles du composer) ne l'avaient pas.

    Le texte au fil de l'eau (`on_partial`, 2026-12-10) : celui des passages FINIS, suivi de ce
    que le passage en cours a déjà rendu — un moteur qui rend son texte d'un bloc l'affiche donc
    passage par passage."""
    from wama.common.utils.spoken_language import dominant_language
    base_progress = kwargs.pop('progress_callback', None)
    base_partial = kwargs.pop('on_partial', None)
    total = sum(share for _, _, share in passes) or 1.0
    merged, texts, lang, done, by_sentence = [], [], '', 0.0, False
    for transcribe, offset, share in passes:
        if base_progress:
            # Les passages FINIS d'abord : un moteur qui ne rend pas son avancement (Cohere, NeMo) laissait la
            # barre immobile, et l'arrêt demandé, lu ici, sans effet, sur des centaines de passages (2026-12-30).
            if done:
                base_progress(done / total)
            # Progression de CE passage [0,1] → sa fenêtre du total.
            kwargs['progress_callback'] = (
                lambda before, share: lambda r: base_progress(
                    (before + share * max(0.0, min(1.0, r))) / total)
            )(done, share)
        if base_partial:
            kwargs['on_partial'] = (lambda before: lambda text: base_partial(
                '\n'.join(before + [text]).strip()))(list(texts))
        r = transcribe(dict(kwargs))
        done += share
        if r is None:
            continue
        if not r.success:
            return r
        lang = lang or (r.language or '')
        for seg in r.segments:           # la langue de CE passage, si le moteur ne l'a pas posée
            seg.language = seg.language or r.language or None
        if 'fallback_language' in kwargs and r.language and r.text:   # un silence n'a pas de langue
            kwargs['fallback_language'] = r.language
        by_sentence = by_sentence or r.by_sentence
        merged.extend(_offset_segments(r.segments, offset))
        if r.text:
            texts.append(r.text)
            if base_partial:
                base_partial('\n'.join(texts))
    return TranscriptionResult(success=True, text='\n'.join(texts),
                               language=dominant_language(merged, fallback=lang), segments=merged,
                               by_sentence=by_sentence)


def _transcribe_kept(backend, audio_path: str, kwargs: dict, kept):
    """Les plages GARDÉES de l'audio, transcrites chacune comme un morceau (`_transcribe_passes`) :
    écrite à la fréquence et aux canaux d'origine (`audio_decode.write_kept`, de fichier à fichier,
    rien en mémoire — le moteur rééchantillonne à SON besoin), passée au moteur par le même chemin
    que l'audio entier (`_transcribe_maybe_chunked` : un moteur borné la découpe encore), ses temps
    recollés sur l'axe de la source. Le contrat des moteurs prend un FICHIER : chaque plage en est
    un, le temps de son passage — une COPIE DE LECTURE, dans le dossier de travail commun
    (`work_dir`, hors de `media/`, retiré même sur erreur), comme les morceaux d'un audio trop long."""
    import soundfile as sf
    from wama.common.utils.audio_decode import write_kept
    from wama.common.utils.work_dir import work_dir
    kept = [[float(low), float(high)] for low, high in kept]

    with work_dir('transcriber_kept') as tmp:
        def heard(rank, low, high):
            def transcribe(kw):
                path = write_kept(audio_path, [[low, high]],
                                  os.path.join(str(tmp), f'kept_{rank:03d}.wav'))
                try:
                    if not sf.info(path).frames:
                        return None
                    return _transcribe_maybe_chunked(backend, path, high - low, kw)
                finally:
                    os.remove(path)
            return transcribe

        return _transcribe_passes(kwargs, [(heard(rank, low, high), low, high - low)
                                           for rank, (low, high) in enumerate(kept)])




def _run_transcription(task, transcript_id: int, process: str = None):
    """La tâche d'item du transcriber passe par le squelette COMMUN (`run_item_task`, 2026-09-25) :
    gardes (redélivrance après crash), ingestion d'une source distante, statuts canoniques, durée
    max, chrono, console, notifications et signal d'exécution — l'app ne fournit que sa GLU.
    La progression reste écrite par `_set_progress` (clé et champ que lit le front), déclarée au
    squelette par `progress_fn` : une seule main écrit la progression.

    Depuis le 2026-10-03 la card porte un PIPELINE de process (`function_specs.PIPELINE` — six
    depuis l'import et l'alignement : transcription OU import, alignement, locuteurs, résumé,
    cohérence ; glues `PROCESSES` plus bas) : le squelette joue ceux que le lancement retient — un résultat
    encore valable n'est pas rejoué. `process` borne le lancement à UN process et à ses amonts
    périmés (▶ de la bande de la card)."""
    from wama.common.utils.task_skeleton import run_item_task
    from .function_specs import PIPELINE
    try:
        run_item_task(task, app_id='transcriber', model=Transcript, item_id=transcript_id,
                      pipeline=PIPELINE, processes=PROCESSES, model_key=_model_key,
                      notify_label='Transcriber', only=process,
                      progress_fn=lambda item, pct, msg: _set_progress(item, int(pct), force=True))
    finally:
        _release_run(transcript_id)


def transcriber_eta_key_size(t, engine: str = None):
    """(clé, taille, unité) de l'ETA d'une transcription — temps ∝ durée audio, appris sous la CLÉ
    DE CATALOGUE du modèle (celui qui a tourné, sinon celui que la card désigne) ; None sans modèle
    ni durée connus. UN lieu, partagé par la glu et la vue de progression — ROUTE §11 #37.

    2026-12-19 (`WAMA_QUALITE §10.13`, M4) : la clé était le NOM DU MOTEUR. Le tirage lit la
    vitesse par clé de catalogue (`eta_estimator.comparable_speeds`) : seul Whisper, dont les deux
    noms coïncident, était chronométré, le curseur rapide/qualité du transcriber ne lisait donc
    jamais de vitesse, et Canary et Parakeet se partageaient `transcriber:nemo` (mesuré en base).
    Le moteur reste la clé quand le modèle n'est pas connu (« auto » pas encore tiré)."""
    from wama.model_manager.services.eta_estimator import make_key
    from wama.transcriber.backends.manager import catalogue_value, engine_name_for, is_auto_value
    duration = float(t.duration_seconds or 0)
    if duration <= 0:
        return None
    model_key = t.model_key or (catalogue_value(t.backend) if t.backend else '')
    if model_key and not is_auto_value(model_key):
        return model_key, duration, 'audio_sec'
    engine = engine or t.used_backend or engine_name_for(t.backend)
    if not engine:
        return None
    return make_key('transcriber', engine), duration, 'audio_sec'


def transcribe_eta(t):
    """ETA déclarée du process `transcribe` (`ProcessSpec.eta`) : le triplet que la glu apprend
    (elle mesure le chargement à part), et si son modèle est CHAUD — lu par la règle commune
    (`eta_estimator.is_warm` : distant, ou résident selon le gouverneur) sur la clé de catalogue
    du modèle qui a tourné, sinon de celui que la card demande. La clé d'ETA, elle, est celle du
    MOTEUR, que le gouverneur ne connaît pas. Elle disait « réputé NON chargé » quel que soit
    l'état réel (2026-10-26) : le modèle ASR RESTE chargé depuis le 2026-09-25, et l'estimation lui
    ajoutait à chaque card un chargement qui n'avait pas lieu."""
    triplet = transcriber_eta_key_size(t)
    if not triplet:
        return None
    from wama.model_manager.services.eta_estimator import is_warm
    from wama.transcriber.backends.manager import catalogue_value, is_auto_value
    model_key = t.model_key or catalogue_value(t.backend)
    return (*triplet, bool(model_key) and not is_auto_value(model_key) and is_warm(model_key))


def step_eta_key_size(t, process: str, variant: str = ''):
    """(clé, taille, unité) de l'ETA d'un process SECONDAIRE de la card (nivellement, débruitage,
    alignement, locuteurs, résumé, cohérence) : ∝ durée audio, sous `transcriber:<process>[:<variante>]` ; None sans
    durée connue. Rendu par sa glu (`record_run`) et déclaré à son process."""
    duration = float(t.duration_seconds or 0)
    if duration <= 0:
        return None
    return f"transcriber:{process}{f':{variant}' if variant else ''}", duration, 'audio_sec'


def _learned_only(triplet):
    """Une clé de PROCESS n'a pas d'a priori de domaine — ceux de l'estimateur décrivent des
    modèles (0,25 s par seconde d'audio : un ASR, pas un résumé) : estimée apprise seulement."""
    return (*triplet, True, 0.0) if triplet else None


def level_eta(t):
    return _learned_only(step_eta_key_size(t, 'level'))


def denoise_eta(t):
    return _learned_only(step_eta_key_size(t, 'denoise'))


def align_eta(t):
    return _learned_only(step_eta_key_size(t, 'align'))


def diarize_eta(t):
    return _learned_only(step_eta_key_size(t, 'diarize', getattr(t, 'diarization_model', '')))


def summarize_eta(t):
    return _learned_only(step_eta_key_size(t, 'summarize', getattr(t, 'summary_type', '')))


def coherence_eta(t):
    return _learned_only(step_eta_key_size(t, 'coherence'))


@shared_task(bind=True)
def transcribe(self, transcript_id: int, process: str = None):
    """Transcription d'une card, prétraitement selon son réglage. `process` : lancement borné à ce
    process du pipeline (⚠ argument de tâche du 2026-10-03 : workers à relancer)."""
    return _run_transcription(self, transcript_id, process)


@shared_task(bind=True)
def transcribe_without_preprocessing(self, transcript_id: int, process: str = None):
    """Transcription d'une card SANS prétraitement (le réglage est remis à faux d'abord). Même
    squelette, lancé avec CETTE tâche : la garde de redélivrance lit le drapeau de SON message."""
    Transcript.objects.filter(pk=transcript_id).update(preprocess_audio=False)
    return _run_transcription(self, transcript_id, process)


def _probed(t, kept) -> tuple:
    """`(durée, decode)` qu'une sonde de l'audio écoute : sous une coupe (`kept`), la durée gardée
    et un décodeur qui lit l'axe gardé (`audio_decode.kept_window_decoder`) — la sonde répartit
    ses fenêtres sur ce que la card garde, jamais sur une plage masquée ; sinon l'audio entier.
    `t` : la card, ou la durée (s) de l'audio d'une écoute sans card."""
    if not kept:
        return float((t if isinstance(t, (int, float)) else t.duration_seconds) or 0), None
    from wama.common.utils.audio_decode import kept_window_decoder
    from wama.common.utils.intervals import total_length
    return total_length(kept), kept_window_decoder(kept)


def _vad_filter_for(t, audio_path: str, kept=None) -> bool:
    """Le réglage `vad_mode` de la card → le `vad_filter` de Whisper. En « auto », la sonde
    `speech_activity` confronte le VAD à l'énergie du signal : s'il rejette la parole (champ
    lointain), on transcrit SANS filtre. La console dit la décision DANS LES DEUX CAS, avec ses
    deux taux : jusqu'au 2026-09-30 elle ne parlait que pour couper, et un filtre gardé de
    justesse (lot #489, 75 % de l'audio retiré) ne laissait aucune trace. Une sonde qui échoue
    garde le filtre — le comportement d'avant ce réglage."""
    mode = getattr(t, 'vad_mode', 'auto') or 'auto'
    if mode in ('on', 'off'):
        return mode == 'on'
    try:
        from wama.common.utils.speech_activity import vad_rejects_speech
        duration, decode = _probed(t, kept)
        probe = vad_rejects_speech(audio_path, duration, **({'decode': decode} if decode else {}))
    except Exception as exc:
        _console(t.user_id, f"Sonde du filtre de parole impossible ({exc}) — filtre gardé.",
                 level='warning')
        return True
    heard = f"sur {probe.get('windows', '?')} passages écoutés"
    if probe['rejects']:
        _console(t.user_id,
                 f"Filtre de parole désactivé : il ne garde que {probe['vad']:.0%} de l'audio "
                 f"pour {probe['energy']:.0%} de signal actif, {heard} (parole lointaine probable).",
                 level='warning')
        return False
    _console(t.user_id, f"Filtre de parole gardé : il garde {probe['vad']:.0%} de l'audio pour "
                        f"{probe['energy']:.0%} de signal actif, {heard}.")
    return True


def language_identifier(t, ctx=None) -> str:
    """Le modèle qui écoute les langues parlées de la card `t` : son réglage `language_model`, ou le
    tirage « auto » parmi les installés de sa tâche — dans un process (`ctx`), le choix retenu au
    lancement. Rien d'installé : `spoken_language.MODEL_KEY`, le modèle d'avant le select, que la
    route installe (2026-12-14, `ROUTE §10.6` 5.5)."""
    from wama.common.utils.auto_model import model_for_task
    from wama.common.utils.spoken_language import MODEL_KEY
    from .utils.model_config import LANGUAGE_TASK
    return (model_for_task(LANGUAGE_TASK, getattr(t, 'language_model', None), item=t, ctx=ctx,
                           field='language_model')
            or MODEL_KEY)


def _language_plan(t, audio_path: str, backend, ensure_model=None, kept=None, ctx=None) -> tuple:
    """Le réglage `language_mode` de la card → (« single » | « multi », langue imposée ou None,
    langue de repli ou None).

    « auto » : la sonde écoute des fenêtres réparties sur TOUT l'audio ; deux langues entendues
    avec assurance → « multi ». « single » : une langue pour tout — imposée aux moteurs qui
    transcrivent par PASSAGES (Canary, Qwen3-ASR : sinon chacun redétecte la sienne, et Canary
    TRADUIT un passage mal détecté). Whisper décide seul d'une langue unique, comme avant. Une
    sonde qui échoue garde le comportement d'avant ce réglage.

    Rend aussi la langue de REPLI (la plus entendue par la sonde) : un moteur par passages s'en
    sert pour un passage dont la détection est incertaine ou hors de ses langues (2026-09-29) ;
    en « plusieurs », la sonde n'écoute que pour cela, et seulement pour ces moteurs.

    `ensure_model` (celui du squelette, 2026-11-02) : la sonde écoute avec le modèle
    d'identification de langue de la card (`language_identifier`), que NeMo réécoute aussi passage par
    passage — il est demandé à la ROUTE avant, HORS de l'essai : attendre son installation n'est pas
    un échec de la sonde. Un REFUS, lui, en est un (dit, et le comportement d'avant ce réglage).
    """
    return language_plan(audio_path, backend, mode=getattr(t, 'language_mode', 'auto') or 'auto',
                         duration=float(t.duration_seconds or 0), kept=kept,
                         key=lambda: language_identifier(t, ctx), ensure_model=ensure_model,
                         say=lambda text, level=None: _console(t.user_id, text, level=level))


def language_plan(audio_path: str, backend, *, mode: str = 'auto', duration: float = 0.0, kept=None,
                  key=None, ensure_model=None, say=None) -> tuple:
    """Le plan des langues d'une ÉCOUTE, avec ou sans card — le corps de `_language_plan`, qui en
    lit les réglages sur sa card. Sans card (2026-12-24, les paroles du composer : la 1re tranche
    de « Plus d'eau », chanson française, était rendue en anglais — Qwen3-ASR redétectait la langue
    de chaque tranche de 30 s, la sonde, elle, n'entend que « fr ») : `whisper_utils.transcribe_audio`
    l'appelle en « auto », avec le modèle de sonde d'avant le select (`spoken_language.MODEL_KEY`).

    `key` : le modèle de la sonde, ou de quoi le tirer (un appelable, résolu seulement si la sonde
    écoute). `say(texte, level=)` : la console de l'appelant."""
    from wama.common.utils.spoken_language import MODEL_KEY, languages_heard, probe_languages
    say = say or (lambda text, level=None: None)
    cap, _silence = served_passage(backend)
    in_passes = isinstance(cap, (int, float)) and cap > 0
    if (mode == 'multi' or mode == 'single') and not in_passes:
        return mode, None, None
    key = (key() if callable(key) else key) or MODEL_KEY
    if ensure_model is not None:
        from wama.common.utils.model_readiness import ModelInstallRefused
        try:
            # Ni nommée (elle n'est pas ce qui joue l'étape), ni en attente de la carte : elle écoute sur le processeur.
            ensure_model(key, room=False, named=False)
        except ModelInstallRefused as exc:
            say(f"Sonde des langues impossible ({exc}) — une langue par passage.", level='warning')
            return ('multi' if mode == 'multi' else 'single'), None, None
    try:
        duration, decode = _probed(duration, kept)
        heard = languages_heard(probe_languages(audio_path, duration, model_key=key,
                                                **({'decode': decode} if decode else {})))
    except Exception as exc:
        say(f"Sonde des langues impossible ({exc}) — une langue par passage.", level='warning')
        return ('multi' if mode == 'multi' else 'single'), None, None
    fallback = heard[0] if heard else None
    if mode == 'multi':
        return 'multi', None, fallback
    if mode == 'auto' and len(heard) >= 2:
        if _is_remote(backend):          # son bloc reste long (`_longest_pass`) : ne pas promettre
            say(f"Plusieurs langues entendues ({', '.join(heard)}) : ce modèle distant reçoit l'audio "
                "par longs blocs, une des langues peut manquer.", level='warning')
        else:
            say(f"Plusieurs langues entendues ({', '.join(heard)}) : chaque passage "
                "est transcrit dans la sienne.")
        return 'multi', None, fallback
    return 'single', (fallback if in_passes else None), fallback


def language_options(plan: tuple) -> dict:
    """Le plan des langues (`language_plan`) → ce que le moteur reçoit. Offert à TOUT moteur, comme
    le texte édité : celui qui ne les lit pas les ignore (les noms `whisper` et `nemo` étaient
    écrits dans la glu jusqu'au 2026-12-04)."""
    mode, forced, fallback = plan
    options = {}
    if mode == 'multi':
        options['multilingual'] = True
    elif forced:
        options['language'] = forced
    if fallback and not forced:
        options['fallback_language'] = fallback
    return options


# ── LE PIPELINE DU TRANSCRIBER : process déclarés, une tâche (ROUTE §10.6 P4 — 2026-10-03) ───
# `function_specs.PIPELINE` déclare level → denoise → transcribe → diarize → summarize /
# coherence ; chaque process a ICI sa glu, au contrat du squelette. Ce qu'un lancement partage
# entre ses process DANS un worker — le moteur chargé, les segments encore en mémoire — vit dans
# `_RUNS`, par transcript, et s'oublie en fin de livraison (`_release_run`). Un process relancé
# SEUL (▶ de la bande) ne trouve rien en mémoire : il relit ce que l'élément a gardé (segments,
# texte, audio préparé — une SORTIE de process depuis le 2026-10-21, gardée sur la card).
_RUNS: dict = {}


def _run_state(t) -> dict:
    return _RUNS.setdefault(t.pk, {})


def _forget_run(transcript_id: int) -> None:
    """La mémoire de CE processus s'oublie — aussi dans le service d'un environnement, après chaque glu
    (`environment_runner.glue_handler`, qui lit `glue.forget`)."""
    _RUNS.pop(transcript_id, None)


def _release_run(transcript_id: int) -> None:
    """Fin de LIVRAISON : la mémoire du processus s'oublie et le message d'étape s'efface."""
    _forget_run(transcript_id)
    cache.set(f"transcriber_status_msg_{transcript_id}", '', timeout=3600)


# wama:redondance-ok — le modèle tiré pour CE lancement de la card, homonyme de `model_key_of` (la clé d'un propriétaire du gouverneur)
def _model_key(t) -> str:
    """Clé de catalogue du modèle de CE lancement : celui de la card, ou le tirage « auto » de la
    brique commune — fait UNE fois par lancement (le squelette la demande avant de choisir les
    process : c'est elle qui dit si la diarisation a lieu, `function_specs._diarize_applies`)."""
    state = _run_state(t)
    if t.work_result:
        # Une card à RÉSULTAT EXISTANT ne charge aucun moteur de transcription : son « modèle »
        # est son document (`external:<fichier>`), et rien n'est tiré.
        state['drawn'] = False
        return _external_key(t)
    if 'backend_name' not in state:
        state['backend_name'], state['drawn'] = _card_model(t)
    return state['backend_name']


def _card_model(t) -> tuple:
    """(clé de catalogue, tirée ?) du modèle de la card : son réglage, ou le tirage « auto » de la
    brique commune. UN geste pour la transcription et l'écriture au fil de la lecture : celle-ci
    passait « auto » tel quel au backend tiré, qui ne savait alors pas quel modèle charger —
    mesuré le 2026-10-21 : Albert chargé sans nom, « indisponible » à chaque tour."""
    from wama.transcriber.backends.manager import catalogue_value, is_auto_value, resolve_auto_key
    name = catalogue_value(t.backend)
    drawn = is_auto_value(name)
    return (resolve_auto_key(item=t) if drawn else name), drawn


def _listened_audio(t, step: str) -> str:
    """Chemin de l'audio que le process `step` ÉCOUTE : la sortie audio du plus proche de ses
    amonts qui a eu lieu — débruitée, sinon nivelée (`AppPipeline.upstream_output`, la donnée
    suit les liens DÉCLARÉS) —, sinon l'original de la card. Jusqu'au 2026-10-21 la préparation se
    faisait ICI, dans un fichier temporaire, une fois par livraison (#2522 : nivelé deux fois)."""
    from .function_specs import PIPELINE
    # Le geste commun (`AppPipeline.input_of`) : celui des mesures de la sortie, qui jugent ce que
    # le process a ÉCOUTÉ. Sans fichier, `t.audio.path` le dit comme avant.
    return PIPELINE.input_of(t, step, 'audio') or t.audio.path


def _prepared_output(t, ctx, key: str, nature: str) -> tuple:
    """Le fichier de la sortie audio du process `key`, l'ancienne retirée d'abord — le résultat
    d'un process s'efface quand CE process est rejoué (`views._reset_for_relaunch`) : un
    nivellement qui échoue ne laisse pas l'ancien audio écouté à sa place. (chemin relatif,
    chemin absolu) par la brique commune ; la souche est celle de l'audio de la card."""
    from .function_specs import PIPELINE
    fields = PIPELINE.reset_outputs(t, (key,))
    t.save(update_fields=fields)
    return ctx.output_place('.wav', nature=nature, source_name=t.audio.name)


def _schedule_peaks(rel: str) -> None:
    """Les pics fins de l'audio préparé, par le service COMMUN (non bloquant, ne lève pas) : la
    page de correction le fait écouter et en dessine l'onde (`Surface.sources_of`)."""
    from wama.common.utils.waveform import schedule_dense_peaks
    schedule_dense_peaks(rel)


def _level_step(t, ctx):
    """Process `level` (optionnel) : la parole nivelée — chaque voix au même niveau, le niveau
    d'ensemble jamais abaissé (brique commune `speech_leveling`) —, gardée sur la card
    (`leveled_audio`). Ordre fixé par le banc des prétraitements du 2026-09-30/10-01
    (`WAMA_QUALITE §9bis`, décisions de Fabien) : le nivellement passe AVANT le débruitage, et on
    ne débruite jamais un audio non nivelé — le débruitage activé impose donc le nivellement
    (`ProcessSpec.required_by_steps`). Son échec ne fait pas échouer la card : sa ligne le dit, la
    transcription écoute l'original."""
    from wama.common.utils.speech_leveling import level_file
    if t.preprocess_audio and not t.level_speech:
        _console(t.user_id, "Débruitage demandé : la parole est d'abord nivelée "
                            "(un audio enregistré bas serait effacé par le débruiteur).")
    _set_status_message(t, "Nivellement de la parole…")
    _set_partial_text(t.id, "🎚️ Nivellement de la parole…\n")
    ctx.progress(5)
    rel, path = _prepared_output(t, ctx, 'level', 'leveled')
    level_file(t.audio.path, path)
    _schedule_peaks(rel)
    _console(t.user_id, "Nivellement de la parole ✓")
    return {'fields': {'leveled_audio': rel}, 'output_ref': rel, 'label': os.path.basename(rel),
            'eta': step_eta_key_size(t, 'level')}


#: Le REPLI du débruitage quand aucun modèle de sa tâche n'est encore installé : la route
#: l'installe (`ensure_model`) — le geste d'avant le select. Sa clé est celle que DÉCLARE son
#: moteur (`audio_enhancer_files`, 2026-11-02), plus une copie.
from wama.common.backends.audio_enhancer_files import DEEPFILTERNET_KEY as DENOISER_KEY  # noqa: E402


def denoiser(t, ctx=None) -> str:
    """Le modèle qui débruite l'audio de CETTE card : son réglage `denoise_model`, ou le tirage
    « auto » parmi les modèles installés de la tâche — dans un process (`ctx`), celui que le
    lancement a retenu (`model_for_task`, le patron du composer). Rien d'installé : le repli, que
    la route installera."""
    from wama.common.utils.auto_model import model_for_task
    from .utils.model_config import DENOISE_RESOLUTION, DENOISE_TASK
    return (model_for_task(DENOISE_TASK, getattr(t, 'denoise_model', None), item=t, ctx=ctx,
                           field='denoise_model', **DENOISE_RESOLUTION) or DENOISER_KEY)


def _denoise_step(t, ctx):
    """Process `denoise` (optionnel, interrupteur `preprocess_audio`) : l'audio NIVELÉ débruité par
    le modèle de la card (`denoiser`), gardé sur la card (`denoised_audio`). Impossible (modèle
    absent, échec), il échoue en le disant : sa ligne le montre et la transcription écoute l'audio
    nivelé."""
    from django.conf import settings
    from .function_specs import PIPELINE
    from .utils.audio_preprocessor import AudioPreprocessor
    source = PIPELINE.upstream_output(t, 'denoise', 'audio')
    if not source:
        raise RuntimeError("Aucun audio nivelé : le débruitage n'écoute jamais un audio non "
                           "nivelé (un enregistrement bas serait effacé).")
    key = denoiser(t, ctx)
    ctx.ensure_model(key)
    _set_status_message(t, "Débruitage de l'audio…")
    _set_partial_text(t.id, "🔧 Débruitage de l'audio…\n")
    ctx.progress(5)
    rel, path = _prepared_output(t, ctx, 'denoise', 'denoised')
    AudioPreprocessor().preprocess(os.path.join(settings.MEDIA_ROOT, source), path, model_key=key)
    _schedule_peaks(rel)
    _console(t.user_id, f"Débruitage ✓ ({key})")
    return {'fields': {'denoised_audio': rel}, 'output_ref': rel, 'label': os.path.basename(rel),
            'models': [key], 'eta': step_eta_key_size(t, 'denoise')}


def _segments_in_memory(t) -> list:
    """Les segments de la transcription, en objets : ceux que l'ASR vient de rendre dans ce
    lancement, sinon ceux que l'élément a gardés (`segments_json` — un process relancé seul)."""
    state = _run_state(t)
    if state.get('segments') is None:
        from wama.common.backends.speech_to_text_base import TranscriptionSegment
        state['segments'] = [
            TranscriptionSegment(
                speaker_id=s.get('speaker_id') or '', start_time=s.get('start_time') or 0.0,
                end_time=(s.get('end_time') if s.get('end_time') is not None
                          else s.get('start_time') or 0.0),
                text=s.get('text') or '', confidence=s.get('confidence'),
                words=s.get('words'), language=s.get('language'))
            for s in (t.segments_json or []) if isinstance(s, dict)]
    return state['segments']


def _transcript_fingerprint(t) -> str:
    """Empreinte de ce que la card porte comme transcription (texte + qui parle quand) : c'est
    elle qui périme résumé et cohérence quand la transcription ou ses locuteurs changent."""
    from wama.common.services.revisions import text_fingerprint
    turns = [(s.get('speaker_id') or '', s.get('start_time'), s.get('text') or '')
             for s in (t.segments_json or []) if isinstance(s, dict)]
    return text_fingerprint(repr((t.text or '', turns)))


def _transcribe_step(t, ctx):
    """Process `transcribe` : l'audio préparé par ses amonts (nivellement, débruitage) →
    chargement du moteur → ASR → sauvegarde du texte et des segments. Une exception fait passer
    la card en FAILURE (process REQUIS)."""
    import time
    from django.utils import timezone

    _console(t.user_id, f"Transcription {t.id} démarrée.")
    _set_partial_text(t.id, "🎙️ Transcription en cours...\n")
    state = _run_state(t)
    if getattr(ctx, 'model_key', None) and 'backend_name' not in state:
        # Le modèle que le LANCEMENT a retenu (le squelette le garde d'une livraison à l'autre) :
        # re-livrée avant ce process (#2522 : file GPU → file par défaut), la glu ne le retire pas.
        from wama.transcriber.backends.manager import catalogue_value, is_auto_value
        state['backend_name'] = ctx.model_key
        state['drawn'] = is_auto_value(catalogue_value(t.backend))
    try:
        # Le résultat PRÉCÉDENT s'efface ICI, quand ce process est réellement rejoué — plus au
        # clic de lancement (`views._reset_for_relaunch`) : un lancement qui ne rejoue que le
        # résumé doit retrouver la transcription. La mesure contre la référence décrivait
        # l'ancien texte : elle part avec lui (la référence, elle, reste et sera remesurée).
        TranscriptSegment.objects.filter(transcript=t).delete()
        t.text, t.language, t.used_backend, t.model_key = '', '', '', ''
        t.segments_json = None
        Transcript.objects.filter(pk=t.pk).update(text='', language='', used_backend='',
                                                  model_key='', segments_json=None)
        from wama.common.services.result_evaluation import clear
        clear('transcriber', t)

        cleaned_path = _listened_audio(t, 'transcribe')
        # Ce que la card GARDE de son audio (`cut_inputs`) : les sondes et le moteur n'entendent
        # que ces plages, et les segments restent datés sur la source (l'audio préparé, nivelé ou
        # débruité, garde l'axe de la source : la coupe s'y lit pareil).
        kept = ctx.kept_ranges('work_audio')

        if not BACKENDS_AVAILABLE:
            raise RuntimeError("Backend system not available")

        # Le MODÈLE, en clé de catalogue (route F4b ⑦) : celui de la card, ou le tirage « auto »
        # de la brique commune (`_model_key`, lu avec le CURSEUR de cette card et les distants
        # que le profil ouvre à l'automatique). Le choix est dit dans la console.
        from wama.transcriber.backends.manager import TranscriberBackendManager
        backend_name = _model_key(t)
        if state.get('drawn'):
            _console(t.user_id, f"Modèle automatique retenu : {backend_name}")
        # L'utilisateur voyage : un modèle DISTANT s'appelle avec SES droits et SA clé.
        backend = get_backend(backend_name, user=t.user)
        state['backend'] = backend
        # Le MODÈLE demandé, quand la demande en nomme un que ce moteur sert (`transcriber:
        # qwen3-asr-0.6b`) — sans lui, un moteur à plusieurs modèles chargeait son défaut.
        requested_model = TranscriberBackendManager.model_for_request(backend, backend_name)

        # Repli transparent : le modèle demandé n'a pas de moteur disponible (ex. VibeVoice KO)
        # → on le signale clairement au lieu d'un changement silencieux. `model_key`
        # (enregistré plus bas) reflète le réel.
        if backend_name and not TranscriberBackendManager.honours(backend, backend_name):
            _console(
                t.user_id,
                f"⚠ Modèle « {backend_name} » indisponible — repli sur {backend.display_name}.",
                level='warning',
            )
            _set_status_message(t, f"« {backend_name} » indisponible → {backend.display_name}")

        _console(t.user_id, f"Utilisation de {backend.display_name}...")
        ctx.progress(21)
        _set_status_message(t, f"Chargement du moteur {backend.display_name}…")
        _set_partial_text(t.id, f"📥 Chargement de {backend.display_name}...\n\n")

        # Chargement (chronométré pour l'apprentissage du seed ETA : chargement à froid).
        _t_load0 = time.time()
        if not (backend.load(requested_model) if requested_model else backend.load()):
            raise RuntimeError(f"Failed to load {backend.display_name}")
        _load_seconds = time.time() - _t_load0
        _t_proc0 = time.time()   # début du traitement réel (hors chargement)

        import torch      # ici, jamais en tête : le processus WEB importe ce module (`tests_boot_cost`)
        _console(t.user_id, f"{backend.display_name} chargé sur {'cuda' if torch.cuda.is_available() else 'cpu'}")
        ctx.progress(32)
        _set_partial_text(t.id, "🎯 Transcription en cours...\n\n" + partial_text_said(backend) + "\n")

        _set_status_message(t, "Transcription en cours…")
        _console(t.user_id, "Transcription en cours...")

        # NB : on NE passe PLUS temperature/max_tokens. En ASR on veut la REPRODUCTIBILITÉ
        # (décodage déterministe par défaut des moteurs), pas l'échantillonnage ; et le câblage
        # max_tokens était de toute façon inerte (clé attendue = max_new_tokens). Le découpage des
        # audios longs se gère par chunking interne (cf. _transcribe_maybe_chunked), pas par un plafond.
        transcribe_kwargs = {}
        if t.hotwords:
            transcribe_kwargs['hotwords'] = t.hotwords
        # Texte édité (2026-11-17) : passé comme les mots-clés, le moteur qui ne le sait pas l'ignore.
        if getattr(t, 'clean_mode', False):
            transcribe_kwargs['clean_mode'] = True
        # Filtre de parole : par CAPACITÉ déclarée (`supports_vad_filter`), plus par le nom
        # `whisper` — Albert le reçoit depuis le 2026-10-01 (même jumeau que la diarisation).
        if getattr(backend, 'supports_vad_filter', False):
            transcribe_kwargs['vad_filter'] = _vad_filter_for(t, cleaned_path, kept)
        transcribe_kwargs.update(language_options(_language_plan(
            t, cleaned_path, backend, ensure_model=ctx.ensure_model, kept=kept, ctx=ctx)))
        # Le modèle qui écoute les langues (2026-12-14) : le moteur qui réécoute passage par
        # passage (NeMo) écoute avec celui de la card — offert à tout moteur, comme ci-dessus.
        transcribe_kwargs['language_model'] = language_identifier(t, ctx)

        # Progression intermédiaire pendant l'ASR (32 → 85 % du process) → l'ETA peut s'estimer.
        def _asr_progress(ratio: float) -> None:
            ctx.progress(32 + int(round(ratio * 53)))
        transcribe_kwargs['progress_callback'] = _asr_progress
        # Le texte AU FIL DE L'EAU (2026-12-10, décision de Fabien) : offert à tout moteur, comme la
        # progression — Whisper et FrWhisper le rendent segment par segment, un moteur qui rend son
        # texte d'un bloc l'ignore (son texte paraît à la fin, ou morceau par morceau quand l'audio
        # est découpé : `_transcribe_passes`). Publié par la brique commune du texte partiel.
        # Bridé à une écriture par seconde, comme la progression l'est à ~2 % : un audio long rend
        # des centaines de segments, et le texte entier se réécrit à chacun. Le texte final est
        # publié plus bas, quoi qu'il arrive.
        shown_at = [0.0]

        def _on_partial(text: str) -> None:
            if time.time() - shown_at[0] >= 1.0:
                shown_at[0] = time.time()
                _set_partial_text(t.id, text)
        transcribe_kwargs['on_partial'] = _on_partial

        # Découpe automatiquement si l'audio dépasse la capacité du moteur (recolle les timestamps).
        result: TranscriptionResult = _transcribe_maybe_chunked(
            backend, cleaned_path, float(t.duration_seconds or 0), transcribe_kwargs, kept=kept
        )

        if not result.success:
            raise RuntimeError(result.error or "Transcription failed")

        # Chaque segment porte sa langue ; la card garde la plus PARLÉE (et plus celle du 1er
        # passage) — c'est elle que lisent résumé, cohérence, aligneur et mesure.
        from wama.common.utils.spoken_language import dominant_language, language_shares
        for seg in result.segments:
            seg.language = seg.language or result.language or None
        result.language = dominant_language(result.segments, fallback=result.language or '')
        shares = language_shares(result.segments)
        if len(shares) > 1:
            total = sum(shares.values()) or 1.0
            _console(t.user_id, "Langues entendues : " + ', '.join(
                f"{lang} {100 * sec / total:.0f} %"
                for lang, sec in sorted(shares.items(), key=lambda kv: -kv[1])))

        ctx.progress(85)

        # Sauvegarde. Le statut SUCCESS n'est PAS posé ici : le squelette le pose quand le
        # DERNIER process de la card a rendu (les process optionnels suivent).
        t.text = result.text
        t.language = result.language
        t.used_backend = backend.name
        # La clé catalogue EXACTE, lue maintenant : un `unload()` ultérieur (le gouverneur VRAM, une
        # autre tâche) efface le modèle chargé. ⚠ Cette tâche-ci ne DÉCHARGE PAS en fin de card : le
        # modèle reste résident pour la suivante — d'où des modèles de moteurs différents qui
        # cohabitent sur le GPU (cause du « illegal memory access » NeMo du 2026-10-02).
        # Un backend résolu POUR un modèle DISTANT connaît déjà sa clé exacte. ⚠ Distant seulement :
        # depuis le 2026-10-09 une instance LOCALE porte aussi la clé demandée (porte commune), mais
        # c'est le modèle CHARGÉ qui tranche pour elle (un moteur peut avoir chargé son défaut).
        resolved_for = getattr(backend, 'catalogue_key', '')
        resolved_for = (resolved_for if isinstance(resolved_for, str)
                        and TranscriberBackendManager._is_remote_key(resolved_for) else '')
        t.model_key = (resolved_for if resolved_for
                       else TranscriberBackendManager.catalogue_key_for(
                           backend.name, getattr(backend, '_current_model', '') or '',
                           requested=backend_name))

        state['segments'] = list(result.segments)
        num_segments = _save_segments(t, result.segments)
        if num_segments > 0:
            _console(t.user_id, f"{num_segments} segments sauvegardés")

        _set_partial_text(t.id, t.text)
        ctx.progress(92)
        t.save(update_fields=['text', 'language', 'used_backend', 'model_key', 'segments_json'])

        # Fichiers de sortie (TXT + SRT) — réécrits par chaque process qui change le contenu.
        _save_output_files(t, backend.name)
        ctx.progress(97)

        # Le modèle ASR RESTE chargé (décision de Fabien, 2026-09-25 — la protection de juillet
        # contre les crashs n'a plus lieu d'être) : un lot au même moteur ne le recharge plus à
        # chaque card (12-16 s mesurés pour Whisper large-v3). La VRAM se partage par le
        # gouverneur commun : reclaim local avant un gros chargement, libération à la demande.

        # Apprentissage ETA (eta_estimator) : durées RÉELLES (chargement à froid + traitement)
        # rapportées à la durée audio → affine le seed des prochains runs (par modèle × hardware).
        try:
            from wama.model_manager.services.eta_estimator import record_run
            eta = transcriber_eta_key_size(t, engine=backend.name)
            # Une phrase à la fois, un moteur est jusqu'à six fois plus lent : cette durée-là n'est pas sa
            # vitesse, que lisent le tirage « auto » et l'attente annoncée de toutes les cards (2026-12-30).
            if eta and not result.by_sentence:
                record_run(
                    eta[0], size=eta[1], unit=eta[2],
                    process_seconds=time.time() - _t_proc0,
                    load_seconds=(_load_seconds if _load_seconds >= 2.0 else None),  # cold load uniquement
                    user=t.user,
                )
        except Exception:
            pass
        # Les pics fins de l'onde de l'éditeur, par le service COMMUN (non bloquant, ne lève pas).
        if t.audio:
            from wama.common.utils.waveform import schedule_dense_peaks
            schedule_dense_peaks(t.audio.name)

        # La mesure contre la RÉFÉRENCE est faite par le squelette commun, APRÈS le SUCCESS
        # (`task_skeleton._measure_against_reference`).
        return {
            'fields': {'finished_at': timezone.now()},
            'label': getattr(t, 'filename', '') or f"transcription #{t.id}",
            'console_success': f"Transcription {t.id} terminée ({backend.display_name}) ✓",
            'models': [t.model_key] if t.model_key else None,
            'output_fingerprint': _transcript_fingerprint(t),
        }
    except ServiceNotReady as wait:            # une ATTENTE, pas une erreur : la tâche revient
        _set_partial_text(t.id, f"⏳ {wait}")
        raise
    except WAITS:                              # la place sur la carte, l'autre file : pas une erreur non plus
        raise
    except Exception as e:
        ctx.reset_progress()
        _set_partial_text(t.id, f"❌ Erreur lors de la transcription:\n\n{e}")
        raise


def _diarize_step(t, ctx):
    """Process `diarize` (optionnel) : pyannote attribue chaque segment à son locuteur — pour
    tout moteur qui ne le fait pas lui-même, lu sur la CAPACITÉ déclarée (`supports_diarization`),
    plus sur une liste de noms : la liste de mars (`whisper`, `qwen_asr`) avait laissé NeMo sans
    diarisation et aurait écarté tout moteur distant (2026-09-30). VibeVoice diarise nativement.

    Une exception ne fait pas échouer la card (process optionnel) : sa ligne le dit."""
    backend = _run_state(t).get('backend')
    if backend is not None and getattr(backend, 'supports_diarization', False):
        return {'label': 'locuteurs attribués par le moteur',
                'output_fingerprint': _transcript_fingerprint(t)}
    segments = _segments_in_memory(t)
    if not segments:              # rien à attribuer (silence, texte sans segment) : pas un échec
        return {'label': 'aucun segment à attribuer'}
    if any(isinstance(s, dict) and s.get('start_time') is None for s in (t.segments_json or [])):
        # Un document repris SANS heures (ni ancré) : pyannote attribue par le temps.
        return {'label': 'document sans heures : rien à attribuer'}
    from wama.common.backends.pyannote_diarizer import is_available as pyannote_ok, diarize
    if not pyannote_ok():
        raise RuntimeError("pyannote non disponible")
    # Le pipeline choisi sur la card (3.1 ou community-1, 2026-09-30) ; absent : la route
    # l'installe, la tâche attend.
    from wama.common.backends.pyannote_diarizer import catalogue_key_for
    ctx.ensure_model(catalogue_key_for(getattr(t, 'diarization_model', None)))
    _set_status_message(t, "Diarisation des locuteurs…")
    _console(t.user_id, "Diarisation des locuteurs (pyannote)…")
    _set_partial_text(t.id, "🔎 Identification des locuteurs…\n")
    ctx.progress(5)
    # Ce que la card GARDE de son audio (`cut_inputs`) : les locuteurs se distinguent sur ces seules
    # plages — une voix masquée ne pèse pas dans leur regroupement.
    kept = ctx.kept_ranges('work_audio')
    segments = diarize(_listened_audio(t, 'diarize'), segments,
                       model=getattr(t, 'diarization_model', None),
                       **({'kept': kept} if kept else {}))
    _run_state(t)['segments'] = segments
    _save_segments(t, segments)
    _console(t.user_id, "Diarisation terminée ✓")
    _set_partial_text(t.id, t.text)
    _save_output_files(t, t.used_backend)
    voices = len({s.speaker_id for s in segments if s.speaker_id})
    return {'label': f"{voices} voix", 'output_fingerprint': _transcript_fingerprint(t),
            'eta': step_eta_key_size(t, 'diarize', getattr(t, 'diarization_model', ''))}


def _post_llm(t, ctx) -> tuple:
    """`(clé, arguments)` du modèle de langage du résumé et de la cohérence — celui que le select
    `llm_model` de la card vaut pour CE lancement (`ctx.setting_model`, tiré une fois, le même pour
    le résumé et la cohérence) ; un distant passe par la route de la tâche, un modèle Ollama n'attend
    pas la carte ici (2026-12-10, lot #3871) — la lecture commune `llm_utils.card_llm_choice`."""
    return card_llm_call(t, ctx=ctx)


def card_llm_call(t, user=None, ctx=None) -> tuple:
    """`(clé, arguments)` du modèle de langage que la card désigne, POUR `user` (le compte de la
    card par défaut) — un seul chemin pour les process (`_post_llm`, dans son lancement) et les
    gestes de la page de correction (`views.suggest_speakers`). Clé vide : le funnel local décide."""
    from wama.common.services.protection_context import note
    from wama.common.utils.llm_utils import card_llm_choice, llm_catalog_key
    note(t)                                    # ce qui protège la card borne le modèle qui la lit
    user = user if user is not None else t.user
    _key, model, provider = card_llm_choice(t, app_id='transcriber', ctx=ctx, user=user,
                                            owner='Le Transcriber')
    return llm_catalog_key(model, provider), {'model': model, 'provider': provider, 'user': user}


def _llm_label(key: str) -> str:
    """Ce que la console nomme : le modèle tiré, ou « Ollama » (le funnel local)."""
    return key or 'Ollama'


def _summarize_step(t, ctx):
    """Process `summarize` (optionnel) : résumé structuré, ou compte-rendu de réunion — sur le
    texte que la card porte. Son échec (Ollama absent) se lit sur SA ligne ; avant, c'était un
    avertissement en console sous une card « terminée »."""
    if not t.text:                # une transcription vide (silence) n'a rien à résumer
        return {'label': 'rien à résumer'}
    _set_status_message(t, "Génération du résumé…")
    _set_partial_text(t.id, t.text + "\n\n⏳ Génération du résumé en cours…")
    from wama.common.utils.llm_utils import generate_structured_summary, generate_meeting_summary
    key, llm = _post_llm(t, ctx)
    lang = t.language or 'fr'
    if t.summary_type == 'meeting':
        _console(t.user_id, f"Génération du compte-rendu de réunion ({_llm_label(key)})…")
        # Les locuteurs identifiés par la diarisation, s'il y en a.
        speakers = list(
            TranscriptSegment.objects.filter(transcript=t)
            .exclude(speaker_id='')
            .values_list('speaker_id', flat=True)
            .distinct()
        )
        t.summary = generate_meeting_summary(t.text, language=lang, speakers=speakers or None,
                                             **llm)
        t.key_points = []
        t.action_items = []
    else:
        _console(t.user_id, f"Génération du résumé LLM ({_llm_label(key)})…")
        summary_data = generate_structured_summary(
            t.text, content_hint='transcription', language=lang, **llm,
        )
        t.summary = summary_data['summary']
        t.key_points = summary_data['key_points']
        t.action_items = summary_data['action_items']
    t.save(update_fields=['summary', 'key_points', 'action_items'])
    _console(t.user_id, "Résumé LLM généré ✓")
    _set_partial_text(t.id, t.text)
    _save_output_files(t, t.used_backend)
    return {'label': 'compte-rendu' if t.summary_type == 'meeting' else 'résumé',
            'eta': step_eta_key_size(t, 'summarize', t.summary_type),
            **({'models': [key]} if key else {})}


def _coherence_step(t, ctx):
    """Process `coherence` (optionnel) : score, remarques, et les passages douteux de TOUTE la
    transcription (2026-12-04) — lus sur les segments que la page de correction édite, rangés comme
    propositions (`text_proposals`) à accepter ou écarter une à une. `coherence_rewording` décide si
    l'IA peut proposer une autre formulation ; sinon elle signale (verbatim). Les segments signalés
    colorent aussi la bande de qualité de l'éditeur (`coh_*`)."""
    if not t.text:
        return {'label': 'rien à vérifier'}
    _set_status_message(t, "Vérification de la cohérence…")
    key, llm = _post_llm(t, ctx)
    _console(t.user_id, f"Vérification de cohérence ({_llm_label(key)})…")
    from wama.common.services import text_proposals
    from wama.common.utils.llm_utils import verify_text_coherence
    edited = t.corrected_segments_json or t.segments_json or []
    text, starts = text_proposals.segments_as_text(edited)
    coherence = verify_text_coherence(
        text if text.strip() else t.text, 'transcription', t.language or 'fr',
        rewording=t.coherence_rewording, **llm,
        on_part=lambda done, total: ctx.progress(round(90 * done / total)))
    proposals = coherence.get('proposals') or []
    t.coherence_score = coherence['score']
    t.coherence_notes = '\n'.join(coherence['notes'])
    t.coherence_suggestion = text_proposals.applied(t.text, proposals)
    t.save(update_fields=['coherence_score', 'coherence_notes', 'coherence_suggestion'])
    if text.strip():
        proposals = text_proposals.on_segments(proposals, edited, starts)
    kept = text_proposals.replace(t, 'coherence', proposals)
    _console(t.user_id, f"Cohérence vérifiée — score: {coherence['score']}/100, "
                        f"{kept} passage(s) à revoir ✓")
    segs = t.segments_json or []
    if segs:
        marks = text_proposals.segment_marks(proposals, segs)
        for rank, seg in enumerate(segs):
            seg.pop('coh_severity', None)
            seg.pop('coh_note', None)
            if rank in marks:
                seg['coh_severity'] = marks[rank]['severity']
                seg['coh_note'] = marks[rank]['note']
        t.segments_json = segs
        t.save(update_fields=['segments_json'])
    _save_output_files(t, t.used_backend)
    return {'label': f"cohérence {t.coherence_score}/100",
            'eta': step_eta_key_size(t, 'coherence'),
            **({'models': [key]} if key else {})}


def _import_step(t, ctx):
    """Process `import` : le document posé sur la card (port `work_result`) TIENT LIEU de
    transcription — il est relu, jamais retranscrit. Les segments que la card porte ne sont PAS
    effacés avant : ce sont les ancres horodatées sur lesquelles un texte sans heures se ré-ancre
    (étage A). L'étage B (aligneur acoustique) est le process suivant, `align` (`_align_step`)."""
    from django.utils import timezone
    name = os.path.basename(t.work_result.name)
    try:
        # La mesure contre la référence décrivait l'ancien texte : le squelette la refait à la fin.
        from wama.common.services.result_evaluation import clear
        clear('transcriber', t)
        ctx.progress(10)
        _import_document(t)
    except Exception as exc:
        ctx.reset_progress()
        raise ValueError(f"Résultat existant illisible : {exc}") from exc
    _run_state(t)['segments'] = None      # les process suivants relisent ce qui vient d'être écrit
    _set_partial_text(t.id, t.text)
    return {
        'fields': {'finished_at': timezone.now()},
        'label': f"document repris ({name})",
        'console_success': f"Résultat existant repris ({name}) ✓",
        'models': [t.model_key],
        'output_fingerprint': _transcript_fingerprint(t),
    }


def _align_step(t, ctx):
    """Process `align` (optionnel) : l'aligneur acoustique recale les mots dont l'heure n'a été
    qu'ESTIMÉE par l'ancrage d'un document sans heures (`_align_document`). Placé AVANT les
    locuteurs — pyannote attribue par le temps — et avant la cohérence, qui écrit ses marques sur
    les segments que l'aligneur réécrit. Il ne part qu'au LANCEMENT de la card (décision de
    Fabien, 2026-10-03) : un document posé sur une card jamais lancée ne mobilise pas le GPU.
    Un échec ne fait pas échouer la card : les heures estimées restent, sa ligne le dit."""
    _set_status_message(t, "Alignement des mots sur l'audio…")
    ctx.progress(5)
    outcome = _align_document(t, ctx)
    _run_state(t)['segments'] = None      # les process suivants relisent ce qui vient d'être écrit
    if outcome.get('skipped'):
        return {'label': outcome['skipped'], 'output_fingerprint': _transcript_fingerprint(t)}
    kept = outcome.get('failed', 0) + outcome.get('too_long', 0)
    label = f"{outcome.get('aligned', 0)} mot(s) recalé(s)" + (
        f", {kept} passage(s) estimé(s)" if kept else '')
    return {'label': label, 'models': [outcome['model_key']] if outcome.get('model_key') else None,
            'output_fingerprint': _transcript_fingerprint(t),
            'eta': step_eta_key_size(t, 'align')}


def _keep_best_version(t, fused, members, ctx):
    """Ce que le Transcriber seul sait faire de la MEILLEURE VERSION de ses variations (2026-12-21,
    marche 7 palier 4, `WAMA_QUALITE §10.12.1` points 6-7) : la poser sur la card — texte, segments,
    fichiers de sortie, langue du pivot. Le reste (membres, vote, propositions, analyse, libellé) est
    l'étape commune de fusion (`fusion_process.fusion_step`). Aucun modèle : `model_key` vide, la
    version n'est celle d'aucun."""
    from django.utils import timezone
    from wama.common.backends.speech_to_text_base import TranscriptionSegment
    pivot = next((card for card in members['kept'] if str(card.pk) == fused['pivot']), None)
    segments = [TranscriptionSegment(
        speaker_id=s.get('speaker_id') or '', start_time=s.get('start_time') or 0.0,
        end_time=s.get('end_time') or 0.0, text=s.get('text') or '', confidence=s.get('confidence'),
        words=s.get('words'), language=s.get('language')) for s in fused['segments']]
    TranscriptSegment.objects.filter(transcript=t).delete()
    t.text, t.language = fused['text'], (pivot.language if pivot else '') or t.language
    t.used_backend, t.model_key = '', ''
    t.save(update_fields=['text', 'language', 'used_backend', 'model_key'])
    _run_state(t)['segments'] = segments
    _save_segments(t, segments)
    _set_partial_text(t.id, t.text)
    _save_output_files(t, 'best_version')
    return {'fields': {'finished_at': timezone.now()}, 'output_fingerprint': _transcript_fingerprint(t)}


# La meilleure version : l'étape COMMUNE de fusion, déclinée par ce que le Transcriber garde.
from wama.common.services.fusion_process import FUSION_KEY, fusion_step  # noqa: E402
from wama.common.services.translation_process import TRANSLATION_KEY, translate_step  # noqa: E402


def _translate_step(t, ctx):
    """Process `translate` (optionnel) : l'étape COMMUNE, du texte de la card vers `translated_text` —
    puis les fichiers de sortie, que chaque process qui change le contenu réécrit."""
    from wama.common.utils.spoken_language import language_shares
    line = translate_step('text', 'translated_text',
                          shares_of=lambda item: language_shares(item.segments_json))(t, ctx)
    t.translated_text = line['fields']['translated_text']
    _set_partial_text(t.id, t.text)          # l'aperçu « pendant » montrait la traduction qui s'écrit
    _save_output_files(t, t.used_backend)
    return line


#: La glu de chaque process du pipeline (`function_specs.PIPELINE`).
PROCESSES = {'level': _level_step, 'denoise': _denoise_step, 'transcribe': _transcribe_step,
             'import': _import_step, 'align': _align_step, 'diarize': _diarize_step,
             FUSION_KEY: fusion_step(_keep_best_version),
             'summarize': _summarize_step, 'coherence': _coherence_step,
             TRANSLATION_KEY: _translate_step}
for _glue in PROCESSES.values():
    _glue.forget = _forget_run


# `enrich_transcript` (le résumé « à la demande ») RETIRÉE le 2026-11-02 — R206 : la même glu que
# `_summarize_step`, recopiée hors du squelette ; le résumé d'une transcription faite est le ▶ du
# process `summarize` (`views.start_process`).


def _anchor_words_for(t: Transcript):
    """Les mots HORODATÉS d'une sortie ASR de la MÊME audio, la clé du modèle qui les a produits, et
    la LANGUE qu'il a entendue — c'est par elle que l'étage B choisit son aligneur au catalogue.

    Dans l'ordre : la card elle-même (son résultat avant l'import, ou les ancres d'un import
    précédent — `_reset_for_relaunch` les garde pour une card à résultat existant), puis une card
    SŒUR du même utilisateur sur le même fichier (les doubles d'un lot le partagent), la plus
    récente d'abord. Jamais un résultat externe : il n'a pas entendu l'audio. `([], '', '')` sinon.
    """
    from wama.common.services.result_evaluation import EXTERNAL_PREFIX

    def words_of(item):
        return [w for s in (item.segments_json or []) if isinstance(s, dict)
                for w in (s.get('words') or []) if isinstance(w, dict)]

    # De la card elle-même, seuls les mots réellement ENTENDUS (sortie ASR, ou `exact` d'un
    # ancrage précédent) — jamais des temps déjà estimés, qui s'ancreraient sur eux-mêmes.
    own = [w for w in words_of(t) if w.get('timing') in (None, 'exact')]
    if own:
        return own, t.model_key or f'transcriber:{t.used_backend}', t.language
    siblings = (Transcript.objects.filter(user_id=t.user_id, audio=t.audio.name, status='SUCCESS')
                .exclude(pk=t.pk).exclude(model_key__startswith=EXTERNAL_PREFIX)
                .order_by('-finished_at'))
    for sibling in siblings:
        words = words_of(sibling)
        if words:
            return words, sibling.model_key or f'transcriber:{sibling.used_backend}', sibling.language
    return [], '', ''


def _outside_windows(segments, doc, tolerance: float = 10.0) -> int:
    """Tours ancrés HORS de la fenêtre que le document leur donnait (extraits Sonal) — le contrôle
    de cohérence que ces fenêtres permettent, à la tolérance près."""
    outside = 0
    for s in segments:
        window = doc.windows[s['window']] if s.get('window') is not None else None
        if window and s.get('start_time') is not None and not (
                window['start'] - tolerance <= s['start_time'] <= window['end'] + tolerance):
            outside += 1
    return outside


def _anchoring_said(report: dict, source: str, outside: int) -> str:
    said = (f"Texte ancré sur les mots de {source or 'la transcription'} : "
            f"{report['exact_ratio']:.1%} de mots retrouvés à l'identique, "
            f"{report['estimated']} estimé(s) dans la durée des mots corrigés, "
            f"{report['interpolated']} placé(s) entre voisins")
    if outside:
        said += f" — ⚠ {outside} tour(s) hors de l'extrait que le document indiquait"
    return said


def _external_key(t: Transcript) -> str:
    """La clé du « modèle » d'un résultat repris : `external:<nom du fichier>`."""
    from wama.common.services.result_evaluation import EXTERNAL_PREFIX
    return EXTERNAL_PREFIX + os.path.splitext(os.path.basename(t.work_result.name))[0]


def _import_document(t: Transcript) -> bool:
    """Fait d'une transcription produite AILLEURS (port `work_result`) le CONTENU de la card :
    texte, segments, langue, clé du « modèle ». Ne touche ni au statut ni à la progression — c'est
    l'affaire de qui l'appelle (le dépôt, ou le squelette pour la glu `_import_step`). Rend vrai
    quand des heures restent à affiner (étage B).

    Même écriture que le moteur : un document HORODATÉ (SRT, VTT) passe par `_save_segments`,
    comme une sortie ASR (lignes de segments comprises, donc SRT et aperçus). Un document SANS
    temps (Sonal, texte) n'en invente aucun : `segments_json` porte les tours avec des temps
    nuls, et aucune ligne de segment n'est créée — ce sera l'affaire de l'alignement forcé.
    La clé du « modèle » est `external:<nom du fichier>` : mesurable, jamais agrégée comme un
    modèle du parc. Lève si le document ne contient aucune parole.
    """
    from wama.common.services import process_runs
    from wama.common.services.word_anchoring import anchor_turns
    from .utils.transcript_documents import read_transcript_document

    doc = read_transcript_document(t.work_result.path)
    if not doc.segments:
        raise ValueError("aucune parole lue dans ce document (aucun label de locuteur suivi de texte)")
    segments = doc.segments
    timed = doc.is_timed
    if not timed:
        # ÉTAGE A de l'alignement : le texte sans temps s'ANCRE sur les mots d'une sortie ASR de
        # la même audio (brique commune `word_anchoring`) — sans modèle, sans retranscrire.
        words, source, language = _anchor_words_for(t)
        anchored = anchor_turns(segments, words) if words else None
        if anchored:
            segments, report = anchored
            timed = True
            t.language = t.language or language or ''
            _console(t.user_id, _anchoring_said(report, source, _outside_windows(segments, doc)))
    t.text = doc.text
    t.used_backend = 'externe'
    t.model_key = _external_key(t)
    if timed:
        _save_turns(t, segments)
    else:
        TranscriptSegment.objects.filter(transcript=t).delete()
        t.segments_json = [{k: s[k] for k in ('speaker_id', 'start_time', 'end_time', 'text')}
                           for s in doc.segments]
    t.save(update_fields=['text', 'language', 'used_backend', 'model_key', 'segments_json'])
    # Le document REMPLACE la transcription du moteur : sa ligne d'exécution n'a plus d'objet (le
    # process `transcribe` n'a pas lieu pour une card à résultat existant) — la garder la
    # montrerait « réussie » sur la card à côté de « Import ».
    process_runs.safely(lambda: process_runs.lines(t).filter(node_id='transcribe').delete())
    return _needs_acoustic_alignment(t.segments_json)


def import_existing_result(t: Transcript) -> None:
    """Le geste du DÉPÔT (brique commune, `register_evaluation(import_result=…)`) : le document
    posé devient tout de suite le résultat de la card, dans la requête, hors de tout lancement.
    ▶ le rejoue par le pipeline (process `import`, `_import_step`) — jamais l'ASR à sa place.
    Lève si le document ne contient aucune parole."""
    from django.utils import timezone

    _import_document(t)                   # un document refusé lève ICI : aucune ligne n'est écrite
    t.progress = 100
    t.status = 'SUCCESS'
    t.error_message = ''
    t.finished_at = timezone.now()
    t.save(update_fields=['progress', 'status', 'error_message', 'finished_at'])
    # La ligne du process `import` s'écrit ICI aussi : la card montre « Import ✓ » dès le dépôt,
    # et un ▶ ultérieur (résumé, locuteurs) ne ré-importe pas un document inchangé.
    _record_given_result(t, 'import',
                         f"document repris ({os.path.basename(t.work_result.name)})")
    # L'ÉTAGE B (aligneur acoustique) ne part PAS d'ici : c'est le process `align` de la card,
    # joué à son lancement — un document posé sur une card jamais lancée ne mobilise pas le GPU.


def _record_given_result(t: Transcript, key: str, label: str) -> None:
    """La ligne RÉUSSIE du process `key` pour un résultat POSÉ sur la card hors de toute tâche —
    un document repris (`import`), la transcription en direct (`transcribe`). Sa photo est celle
    des réglages de la card à cet instant : la card est à jour, et changer un réglage que le
    process surveille (le modèle, les mots-clés…) la périme comme toute transcription — ▶ rejoue
    alors le process avec les nouveaux réglages."""
    from wama.common.services import process_runs
    from .function_specs import PIPELINE
    spec = PIPELINE.spec(key)
    process_runs.safely(process_runs.start, t, spec.key, process_key=PIPELINE.function_key(spec),
                        kind='function', settings_snapshot=PIPELINE.snapshot(spec, t),
                        model_key=t.model_key)
    process_runs.safely(process_runs.succeed, t, spec.key, model_key=t.model_key,
                        output_summary={'label': label, 'fingerprint': _transcript_fingerprint(t)})


def keep_realtime_result(t: Transcript, turns, text: str) -> None:
    """Le résultat de la transcription EN DIRECT (port « En direct », `views.save_realtime`)
    devient celui de la card : ses SEGMENTS — ce que lit la page de correction — et la ligne du
    process `transcribe`, réussie.

    Horodatés (les phrases que la capture a situées sur l'enregistrement), les segments s'écrivent
    comme une sortie ASR (`_save_turns` : lignes comprises, donc SRT et aperçus). Sans heures (une
    page servie avant la capture horodatée), chaque phrase devient un tour SANS temps, comme un
    document repris sans heures : aucune heure n'est inventée.

    Avant le 2026-11-16 la card ne portait que le texte : la page de correction s'ouvrait vide,
    la card disait « Terminé 0 % » et sa bande n'avait aucune ligne de transcription (relevé par
    Fabien). La passe en direct EST la transcription de la card, faite par le moteur d'écoute du
    profil : `model_key` reste vide (un texte découpé phrase à phrase n'est pas une mesure du
    modèle), et une meilleure transcription s'obtient en relançant la card avec d'autres
    réglages (décision du 2026-10-12, `WAMA_LLM.md §1bis`)."""
    if turns:
        _save_turns(t, turns)
    else:
        lines = [line.strip() for line in (text or '').splitlines() if line.strip()]
        if lines:
            t.segments_json = [{'speaker_id': '', 'start_time': None, 'end_time': None,
                                'text': line} for line in lines]
            t.save(update_fields=['segments_json'])
    _record_given_result(t, 'transcribe', f"en direct ({t.used_backend})")


def _save_turns(t: Transcript, turns) -> int:
    """Écrit des tours horodatés (`{speaker_id, start_time, end_time, text, words}`) comme une
    sortie ASR — lignes de segments comprises : éditeur, SRT et comparaison entre moteurs les lisent."""
    from wama.common.backends.speech_to_text_base import TranscriptionSegment
    return _save_segments(t, [
        TranscriptionSegment(speaker_id=s.get('speaker_id') or '', start_time=s['start_time'],
                             end_time=s['end_time'] if s['end_time'] is not None else s['start_time'],
                             text=s['text'], words=s.get('words'))
        for s in turns])


def _needs_acoustic_alignment(segments) -> bool:
    """Un tour sans heure, ou un mot dont l'heure n'a été qu'estimée : l'étage B a de quoi faire."""
    from wama.common.services.word_anchoring import UNSURE_TIMINGS
    for s in segments or []:
        if not isinstance(s, dict):
            continue
        if s.get('start_time') is None:
            return True
        if any(isinstance(w, dict) and w.get('timing') in UNSURE_TIMINGS for w in s.get('words') or []):
            return True
    return False


def _align_document(t: Transcript, ctx=None) -> dict:
    """ÉTAGE B de l'alignement forcé — un résultat repris (port `work_result`) sans heures sûres.

    1. Des ancres : les mots déjà `exact` de la card ; s'il n'y en a aucune (aucune sortie ASR de
       cet audio), Whisper transcrit D'ABORD pour en fournir — sa sortie ne sert qu'à ancrer, le
       texte de la card reste celui du document repris ;
    2. l'aligneur acoustique du catalogue (tâche `alignment`, langue de l'audio) reprend les seuls
       mots `estimated`/`interpolated`, par fenêtres que tiennent leurs voisins sûrs — la brique
       commune `acoustic_alignment.refine` (chargement) sur `word_anchoring.refine_turns` ;
    3. écrit comme une sortie ASR. Rien ne se perd : un échec garde l'étage A, déjà enregistré.

    Rend `{'skipped': raison}` quand il n'y a rien à faire, sinon le rapport de l'aligneur et la
    clé du modèle (`model_key`). LÈVE en cas d'échec : c'est la glu du process `align`
    (`_align_step`) qui l'appelle, et sa ligne d'exécution qui le dit.
    """
    if not _needs_acoustic_alignment(t.segments_json):
        return {'skipped': 'rien à aligner'}

    from wama.common.services import acoustic_alignment
    from wama.common.services.word_anchoring import anchor_turns

    turns = [s for s in (t.segments_json or []) if isinstance(s, dict)]
    audio_path = t.audio.path
    if any(s.get('start_time') is None for s in turns):
        words, source, language = _anchor_words_for(t)
        if not words:
            _console(t.user_id, "Alignement : aucune transcription de cet audio — Whisper "
                                "transcrit d'abord pour fournir des repères…")
            if ctx is not None:
                # NOMMÉ à la route (2026-12-12, inventaire des étapes GPU d'après `d2e07c6f6`) : une
                # étape qui n'emploie pas le modèle de la card attend la place du modèle que sa glu
                # nomme — Whisper était chargé ici sans l'être, donc sans attente ni ligne.
                from .backends.manager import DEFAULT_MODEL_KEY
                ctx.ensure_model(DEFAULT_MODEL_KEY)
            asr = get_backend('whisper')
            if not asr.load():
                raise RuntimeError("Whisper indisponible")
            try:
                options = {}
                if ctx is not None:      # les langues de la card, et l'arrêt lu pendant l'écoute (2026-12-30)
                    options = language_options(_language_plan(
                        t, audio_path, asr, ensure_model=ctx.ensure_model, ctx=ctx))
                    options['progress_callback'] = lambda ratio: ctx.check_current()
                heard = _transcribe_maybe_chunked(asr, audio_path, float(t.duration_seconds or 0), options)
                if ctx is not None and heard.by_sentence:
                    ctx.unusual_pace = True
            finally:
                asr.unload()
            if not heard.success:
                raise RuntimeError(heard.error or "transcription des repères échouée")
            words = [w for s in heard.segments for w in (s.words or []) if isinstance(w, dict)]
            source, language = 'Whisper', heard.language
        anchored = anchor_turns(turns, words) if words else None
        if not anchored:
            raise RuntimeError("aucun mot horodaté sur lequel s'ancrer")
        turns, report = anchored
        t.language = t.language or language or ''
        # Gardé AVANT de demander l'aligneur : s'il s'installe ou attend la carte, la tâche revient ici et
        # l'écoute entière serait refaite à chaque fois (2026-12-30).
        _save_turns(t, turns)
        t.save(update_fields=['language'])
        _console(t.user_id, _anchoring_said(report, source, 0))

    refined = acoustic_alignment.refine(turns, audio_path, t.language, ctx=ctx,
                                        audio_end=float(t.duration_seconds or 0) or None)
    if refined is None:
        _save_turns(t, turns)
        t.save(update_fields=['language'])
        _console(t.user_id, f"Alignement acoustique : aucun aligneur au catalogue pour la langue "
                            f"« {t.language or '?'} » — les heures restent estimées.", level='warning')
        return {'skipped': 'aucun aligneur'}
    turns, report, model = refined
    _save_turns(t, turns)
    t.save(update_fields=['language'])
    _console(t.user_id, acoustic_alignment.alignment_said(report, model.name))
    return {**report, 'model_key': model.model_key}


# ── Modes d'écriture de l'éditeur : transcrire AU FIL DE LA LECTURE (2026-09-24) ─────────────
# Demande de Fabien (2026-09-23) : calquer les modes d'écriture d'une station audio (Pro Tools :
# Write / Touch / Latch) sur la correction — le modèle reste chargé pendant l'édition, et la lecture
# « écrit ». Mécanique = la boucle COMMUNE `playhead_follow` (née du mode Live du cam_analyzer) ;
# ce qui est propre ici : le modèle (l'ASR de la card), la tranche (une plage d'audio transcrite),
# et le rangement du résultat. ⚠ Le serveur N'ÉCRIT PAS la correction : il dépose ses résultats en
# cache, l'éditeur les applique (Complément) ou les propose (Touch/Latch/Write) et son auto-save
# enregistre — une seule main écrit la correction, comme pour l'outil Bornes.

#: Les modes que l'éditeur peut demander (« Lecture » = aucun, la boucle ne tourne pas) : le
#: Complément, propre à la correction, puis les modes d'enregistrement COMMUNS (Touch, Latch, Write —
#: ceux d'automation, déclarés avec les réglages dans le temps, `setting_tracks.WRITE_PASS_MODES`).
from wama.common.utils.setting_tracks import WRITE_PASS_MODES  # noqa: E402

WRITE_MODES = ('complement',) + WRITE_PASS_MODES
#: Une tranche au plus par tour : la fenêtre native de Whisper.
WRITE_SLICE_SECONDS = 30.0
#: Durée de vie des résultats et du registre de ce qui est déjà transcrit.
WRITE_TTL = 3600


def write_channel(transcript_id):
    from wama.common.services.playhead_follow import Channel
    return Channel('transcriber_write', transcript_id)


def _span_options(t, backend, audio_path: str) -> dict:
    """Ce que le moteur reçoit de la card pour une PLAGE de son audio, lu une fois par écoute : ses mots-clés,
    son filtre de parole et le texte édité, comme sa transcription (`_transcribe_step`), et
    sa langue — ou, quand elle en porte plusieurs (réglage, ou segments déjà transcrits), celle de chaque
    passage, la sienne en repli. Jusqu'au 2026-12-30, la plus parlée était imposée à chaque tranche : une
    phrase dans l'autre langue y était tue ou traduite. L'audio entier n'est pas réécouté pour cela : la card a
    déjà ses langues ; un moteur qui reconnaît celle de chaque passage le fait avec le modèle de la card."""
    from wama.common.utils.spoken_language import language_shares
    mode = getattr(t, 'language_mode', 'auto') or 'auto'
    several = mode == 'multi' or (mode == 'auto' and len(language_shares(t.segments_json)) > 1)
    known = t.language or None
    options = language_options(('multi', None, known) if several else ('single', known, None))
    if several:
        options['language_model'] = language_identifier(t)
    if t.hotwords:
        options['hotwords'] = t.hotwords
    if getattr(t, 'clean_mode', False):
        options['clean_mode'] = True
    if getattr(backend, 'supports_vad_filter', False):
        options['vad_filter'] = _vad_filter_for(t, audio_path)
    return options


def _transcribe_span(backend, audio_path: str, start: float, end: float, options: dict = None):
    """Les mots horodatés (temps ABSOLUS) qu'entend `backend` dans [start, end] de l'audio, par la règle des
    passages de la transcription (`_transcribe_maybe_chunked`, 2026-12-30 : la plage entière partait au moteur,
    30 s à Parakeet et LinTO qui en veulent 10). Les mots d'un moteur qui ne les date pas sont RÉPARTIS dans
    leur segment et le disent (`turn_words`, `interpolated`) : la plage revenait vide, marquée faite.
    `options` : `_span_options`."""
    import soundfile as sf
    from wama.common.services.word_anchoring import turn_words
    from wama.common.utils.audio_decode import write_kept
    from wama.common.utils.work_dir import work_dir

    with work_dir('transcriber_span') as folder:
        # La plage écrite de fichier à fichier, 16 kHz mono (le geste des plages coupées) : une
        # copie de lecture, dans le dossier de travail commun.
        path = write_kept(audio_path, [[start, end]], os.path.join(str(folder), 'span.wav'),
                          rate=16000, channels=1)
        if not sf.info(path).frames:
            return []
        result = _transcribe_maybe_chunked(backend, path, end - start, dict(options or {}))
    if not result.success:
        raise RuntimeError(result.error or 'transcription de la plage échouée')
    words = []
    for seg in _offset_segments(result.segments, start):
        dated = [w for w in seg.words or []
                 if isinstance(w, dict) and w.get('start') is not None and w.get('end') is not None]
        for w in dated or turn_words({'text': seg.text, 'start_time': seg.start_time,
                                      'end_time': seg.end_time if seg.end_time > seg.start_time else end}) or []:
            if start <= (w['start'] + w['end']) / 2 <= end:
                words.append({'word': w.get('word') or '', 'start': round(w['start'], 3),
                              'end': round(w['end'], 3), 'probability': w.get('probability'),
                              **({'timing': w['timing']} if w.get('timing') else {})})
    return words


@shared_task(bind=True)
def live_write_task(self, transcript_id: int):
    """La boucle des modes d'écriture : suit le curseur de l'éditeur et transcrit les plages qu'il
    demande (`wanted`) et qui ne l'ont pas encore été pour ce mode — la plus proche de la tête de
    lecture d'abord, 30 s au plus par tour. Tâche du module `workers` : file GPU.

    Cède la place dès qu'une transcription a la main (`RUNNING`, `AWAITING_RESOURCES`) : les
    transcriptions de la file passent AVANT l'écoute d'un utilisateur.
    """
    from wama.common.models import JOB_AWAITING_RESOURCES, JOB_RUNNING
    from wama.common.services.light_inputs import read_path
    from wama.common.services.playhead_follow import append_result, follow
    from wama.common.services.word_anchoring import spoken_text
    from wama.common.utils.intervals import merge_intervals, subtract_intervals

    close_old_connections()
    try:
        t = Transcript.objects.get(pk=transcript_id)
    except Transcript.DoesNotExist:
        return {'ok': False, 'error': f'Transcript {transcript_id} introuvable'}
    from wama.common.services.protection_context import note
    note(t)                                    # ce qui la protège borne le modèle qui l'écoute
    channel = write_channel(t.pk)
    state = {'backend': None, 'options': {}}

    def start():
        from .backends.manager import TranscriberBackendManager
        name = _card_model(t)[0] or None
        # Le modèle de la card (clé de catalogue) — et son utilisateur, pour un modèle distant ;
        # la variante demandée est chargée, pas le défaut du moteur.
        backend = get_backend(name, user=t.user)
        wanted = TranscriberBackendManager.model_for_request(backend, name)
        if not (backend.load(wanted) if wanted else backend.load()):
            raise RuntimeError(f"{backend.display_name} indisponible")
        state['backend'] = backend
        state['options'] = _span_options(t, backend, read_path(t.audio.name))
        _console(t.user_id, f"Écriture au fil de la lecture : {backend.display_name} chargé "
                            f"(libéré après 90 s sans lecture)")

    def should_yield():
        busy = (Transcript.objects.filter(status__in=(JOB_RUNNING, JOB_AWAITING_RESOURCES))
                .exclude(pk=t.pk).exists())
        if busy:
            _console(t.user_id, "Une transcription attend : l'écriture au fil de la lecture "
                                "s'interrompt (relancez la lecture ensuite)", level='warning')
        return busy

    def step(cursor):
        mode = cursor.get('mode')
        wanted = [[float(a), float(b)] for a, b in cursor.get('wanted') or [] if float(b) > float(a)]
        done = cache.get(channel.key('done')) or {}
        missing = subtract_intervals(wanted, done.get(mode) or [], min_len=0.5)
        if not missing:
            return False
        at = float(cursor.get('t') or 0.0)
        a, b = min(missing, key=lambda r: (r[1] < at, abs(r[0] - at)))   # devant d'abord
        b = min(b, a + WRITE_SLICE_SECONDS)
        words = _transcribe_span(state['backend'], read_path(t.audio.name), a, b, state['options'])
        append_result(channel, {'mode': mode, 'start': round(a, 3), 'end': round(b, 3),
                                'words': words, 'text': spoken_text(words)}, WRITE_TTL)
        done[mode] = merge_intervals((done.get(mode) or []) + [[a, b]])
        cache.set(channel.key('done'), done, WRITE_TTL)
        return True

    try:
        reason = follow(channel, self.request.id, step, on_start=start, should_yield=should_yield)
        if reason not in ('cooldown', 'already_running'):
            _console(t.user_id, "Écriture au fil de la lecture arrêtée — modèle libéré")
        return {'ok': True, 'reason': reason}
    except Exception as exc:
        _console(t.user_id, f"Écriture au fil de la lecture interrompue ({exc})", level='warning')
        return {'ok': False, 'error': str(exc)}
    finally:
        if state['backend'] is not None:
            try:
                state['backend'].unload()
            except Exception:
                pass


