"""
Backend VIDÉO du describer — extraction d'images (ffmpeg) + légendes (BLIP par défaut, ou le
modèle de vision désigné) + transcription de la piste son (Whisper par défaut, ou le modèle
désigné). Les deux premières étapes sont aussi les process `frames` et `transcribe` du pipeline
(`caption_frames`, `transcribe_track`).

Contrat commun « texte » (voir `image_backend`) :
    callable(input_path, options=dict, progress_callback=fn, partial_callback=fn,
             console=fn) -> str

Traduit de `utils/video_describer.py` (2026-09-03, marche B1) — mêmes moteurs, signature
ORM-free. `extract_frames` garde son contrat `dest_dir` FOURNI PAR L'APPELANT (leçon
2026-08-25 : la fonction qui créait son mkdtemp ne le nettoyait jamais).
"""

import os
import logging
import subprocess
import tempfile

from wama.common.utils.param_schema import sampling_of

logger = logging.getLogger(__name__)


def _noop(*_a, **_k):
    return None


def caption_frames(input_path: str, options: dict = None, progress_callback=None,
                   partial_callback=None, console=None, duration: float = None,
                   kept=None) -> list:
    """Les légendes des images-clés d'une vidéo — l'étape `frames` du pipeline
    (`function_specs.PIPELINE`) : `[{frame, time, description}]`. Une image toutes les 10 s,
    18 au plus (l'intervalle s'allonge au-delà de 3 min), décrites par BLIP sous « auto » ou par
    le modèle de vision désigné (`options['vision_model']`).

    `kept` (2026-12-01) : les plages que la card GARDE — les images se tirent sur leur seule durée
    (`extract_frames`), et chaque légende est datée sur l'axe de la SOURCE (`media_cut.source_time`),
    celui de l'aperçu."""
    options = options or {}
    progress = progress_callback or _noop
    partial = partial_callback or _noop
    console = console or _noop
    if kept:
        from wama.common.utils.intervals import total_length
        duration = total_length(kept)
    elif duration is None:
        duration = get_video_duration(input_path)

    # Extract frames (1 frame every 10 seconds, max 18 frames for 3-minute video)
    frame_interval = 10
    max_frames = 18

    if duration > max_frames * frame_interval:
        frame_interval = int(duration / max_frames)

    console(f"Extracting frames (1 every {frame_interval}s)...")
    partial("Extracting video frames...")
    progress(20)

    from .model_choice import BLIP_KEY, vision_for
    chosen = vision_for(options)

    # Brique COMMUNE `work_dir` : les images extraites ne survivent pas au bloc, et le
    # dossier part avec elles — y compris si l'analyse lève.
    from wama.common.utils.work_dir import work_dir
    with work_dir('describer_frames') as travail:
        frames = extract_frames(input_path, frame_interval, max_frames, dest_dir=str(travail),
                                **({'kept': kept} if kept else {}))
        console(f"Extracted {len(frames)} frames")

        progress(30)
        console("Analyzing frames with AI...")
        partial("Analyzing visual content...")

        if chosen and chosen != BLIP_KEY:
            captions = describe_frames_with(chosen, frames, progress, console,
                                            sampling=sampling_of(options, 'vision_'),
                                            interval=frame_interval,
                                            context=options.get('context') or '',
                                            user=options.get('user'))
        else:
            from .model_choice import BLIP_READS_NO_CONTEXT, say_context_unread
            say_context_unread(options, console, BLIP_READS_NO_CONTEXT)
            captions = describe_frames(frames, progress, console, interval=frame_interval)
    if kept:
        from wama.common.utils.media_cut import source_time
        for caption in captions:
            at = source_time(caption['time'], kept)
            caption['time'] = int(at) if at == int(at) else round(at, 1)
    return captions


def instant_of(rank: int, interval: float):
    """L'INSTANT (secondes) de l'image de rang `rank` (depuis 0) tirée par `fps=1/interval` : le
    MILIEU de son intervalle. Mesuré le 2026-11-25 sur une vidéo dont la luminance dit le temps —
    pour 1 image toutes les 2 s puis toutes les 5 s, ffmpeg rend l'image de (rang + ½) × intervalle,
    à une image près. Les légendes annonçaient `rang × 10` : 5 s trop tôt dans le cas courant, et
    sans rapport avec la vidéo dès que l'intervalle s'allonge (au-delà de 3 min)."""
    value = (rank + 0.5) * interval
    return int(value) if value == int(value) else round(value, 1)


def describe_video(input_path: str, options: dict = None,
                   progress_callback=None, partial_callback=None, console=None) -> str:
    """Décrit une vidéo (images-clés + piste audio) — contrat commun « texte ».

    `options['frame_captions']` et `options['transcript']` (2026-10-13) : ce que les process
    `frames` et `transcribe` ont déjà rendu — repris tels quels. Absents (appel du contrat seul,
    la jumelle), ils sont faits ici."""
    options = options or {}
    progress = progress_callback or _noop
    partial = partial_callback or _noop
    console = console or _noop

    output_style = options.get('output_style') or 'detailed'
    output_language = options.get('output_language') or 'fr'
    max_length = int(options.get('max_length') or 500)

    console("Processing video file...")
    progress(15)

    try:
        # Get video duration — sous une coupe de la card, la durée GARDÉE (`options['duration']`,
        # posée par la glu, 2026-12-01) : la description dit ce que la card emploie.
        duration = options.get('duration') or get_video_duration(input_path)
        console(f"Video duration: {int(duration)}s")

        frame_descriptions = options.get('frame_captions')
        if frame_descriptions is None:
            frame_descriptions = caption_frames(input_path, options, progress, partial, console,
                                                duration=duration)
        frame_descriptions = frame_descriptions or []

        progress(60)

        # Select LLM model once for all downstream calls
        from .model_choice import llm_for
        llm_model, llm_provider = llm_for(options, 'video', output_style)
        console(f"Modèle LLM : {llm_model}")

        # Extract and transcribe audio
        audio_transcript = options.get('transcript')
        if audio_transcript is None:
            audio_transcript = ""
            if has_audio(input_path):
                console("Traitement de la piste audio…")
                partial("Transcription audio…")
                audio_transcript = transcribe_track(input_path, options.get('asr_model'), console)
        # Le compte-rendu de réunion, qui lit la parole ENTIÈRE, est un type de résumé (process
        # `summarize`, 2026-10-13) : la description, elle, condense toujours.
        if audio_transcript:
            audio_transcript = condense_transcript(
                audio_transcript, max_length // 2, output_language=output_language,
                llm_model=llm_model, llm_provider=llm_provider,
                llm_sampling=sampling_of(options, 'llm_'), context=options.get('context') or '',
                user=options.get('user'))
        progress(75)

        # Combine visual and audio descriptions
        console("Generating video summary...")
        partial("Combining visual and audio analysis...")

        result = combine_descriptions(
            frame_descriptions,
            audio_transcript,
            duration,
            output_style,
            max_length
        )

        progress(90)
        console("Video description generated successfully")
        # La langue de sortie est rendue par le process commun « Traduction » (2026-12-21,
        # `translation_process`) : les légendes des images-clés restent dans la langue du légendeur.
        return result

    except Exception as e:
        logger.exception(f"Error describing video: {e}")
        raise


def get_video_duration(file_path: str) -> float:
    """Get video duration in seconds."""
    try:
        from wama.common.utils.ffmpeg_utils import get_ffprobe_exe, adapt_path_for_ffmpeg
        _fp = get_ffprobe_exe()
        result = subprocess.run(
            [_fp, '-v', 'error', '-show_entries', 'format=duration',
             '-of', 'default=noprint_wrappers=1:nokey=1', adapt_path_for_ffmpeg(file_path, _fp)],
            capture_output=True, text=True, timeout=30
        )
        if result.returncode == 0:
            return float(result.stdout.strip())
    except Exception as e:
        logger.warning(f"Could not get duration: {e}")

    return 60.0  # Default to 1 minute


def extract_frames(file_path: str, interval: int, max_frames: int, dest_dir: str = None,
                   kept=None) -> list:
    """Extrait des images du film, une toutes les `interval` secondes, dans `dest_dir`.

    `kept` (2026-12-01, `ROUTE §10.7.14 ⑱`) : les plages que la card GARDE — les images se tirent
    dans ces seules plages mises bout à bout, par le graphe commun de la coupe
    (`media_cut.cut_graph`, la cadence à sa suite) ; leurs instants sont ceux de l'axe gardé.

    ⚠ `dest_dir` est FOURNI PAR L'APPELANT depuis le 2026-08-25. Auparavant la fonction
    créait son propre `mkdtemp` et ne le nettoyait pas — sans même annoncer de contrat.
    L'appelant retirait les FICHIERS un à un mais JAMAIS le dossier : chaque description de
    vidéo laissait un `describer_frames_*` vide dans le temporaire du système, définitivement.
    Et si l'analyse des images levait, rien n'était nettoyé du tout — ni fichiers, ni dossier.
    ⚠ Autre fuite du même bloc : quand ffmpeg sortait en erreur, les images DÉJÀ écrites
    n'étaient pas collectées (la boucle ne tourne que sur `returncode == 0`) — donc jamais
    supprimées non plus.
    """
    frames = []
    temp_dir = dest_dir or tempfile.mkdtemp(prefix="describer_frames_")

    try:
        # Use ffmpeg to extract frames
        output_pattern = os.path.join(temp_dir, "frame_%04d.jpg")

        from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe, adapt_path_for_ffmpeg
        _ff = get_ffmpeg_exe()
        source = adapt_path_for_ffmpeg(file_path, _ff)
        if kept:
            from wama.common.utils.media_cut import cut_graph
            pick = cut_graph(source, kept, video=True, audio=False,
                             video_filters=[f'fps=1/{interval}'])
        else:
            pick = ['-i', source, '-vf', f'fps=1/{interval}']
        cmd = [
            _ff,
            *pick,
            '-frames:v', str(max_frames),
            '-q:v', '2',
            adapt_path_for_ffmpeg(output_pattern, _ff),
            '-y', '-hide_banner', '-loglevel', 'error'
        ]

        result = subprocess.run(cmd, capture_output=True, timeout=120)

        if result.returncode == 0:
            # Collect extracted frames
            for i in range(1, max_frames + 1):
                frame_path = os.path.join(temp_dir, f"frame_{i:04d}.jpg")
                if os.path.exists(frame_path):
                    frames.append(frame_path)

    except Exception as e:
        logger.warning(f"Frame extraction failed: {e}")

    return frames


def describe_frames(frames: list, progress=None, console=None, interval: float = 10) -> list:
    """Describe each frame using BLIP. `interval` : les secondes entre deux images tirées, pour
    dater chaque légende (`instant_of`)."""
    if not frames:
        return []
    progress = progress or _noop
    console = console or _noop

    try:
        from . import get_blip
        from PIL import Image

        blip = get_blip()
        blip.load()

        descriptions = []
        for i, frame_path in enumerate(frames):
            try:
                # Update progress
                progress(30 + int((i / len(frames)) * 25))

                # Load and process frame
                image = Image.open(frame_path).convert('RGB')
                caption = blip.process(image=image, max_new_tokens=50, num_beams=3)
                descriptions.append({
                    'frame': i + 1,
                    'time': instant_of(i, interval),
                    'description': caption.strip()
                })

            except Exception as e:
                logger.warning(f"Error describing frame {i}: {e}")
                continue

        return descriptions

    except Exception as e:
        logger.exception(f"Error in frame description: {e}")
        return []


def has_audio(file_path: str) -> bool:
    """Check if video has audio track."""
    try:
        from wama.common.utils.ffmpeg_utils import get_ffprobe_exe, adapt_path_for_ffmpeg
        _fp = get_ffprobe_exe()
        result = subprocess.run(
            [_fp, '-v', 'error', '-select_streams', 'a',
             '-show_entries', 'stream=codec_type', '-of', 'csv=p=0', adapt_path_for_ffmpeg(file_path, _fp)],
            capture_output=True, text=True, timeout=10
        )
        return 'audio' in result.stdout.lower()
    except Exception:
        return False


def describe_frames_with(model: str, frames: list, progress=None, console=None,
                         sampling=None, interval: float = 10, context: str = '',
                         user=None) -> list:
    """Légende chaque image-clé avec le modèle de vision DÉSIGNÉ (`model` : sa clé de catalogue,
    d'Ollama ou distante — `user`, le compte pour lequel il s'appelle) — même forme que
    `describe_frames` (BLIP). Une image sans réponse d'un modèle LOCAL est sautée, comme BLIP ;
    aucune réponse du tout est une erreur dite (un modèle désigné n'est jamais remplacé en
    silence). Un DISTANT qui échoue arrête tout de suite (2026-12-24) : son refus (quota, clé,
    profil) vaut pour les images suivantes, et l'appelant passe au modèle d'après. `sampling` :
    les réglages de tirage de la card (`sampling_of(options, 'vision_')`), None = ceux du modèle ;
    `context` : le contexte de la card, donné à chaque légende (2026-12-03)."""
    if not frames:
        return []
    progress = progress or _noop
    console = console or _noop
    from .image_backend import _describe_with_vision_model, _vision_prompt
    from .model_choice import is_remote
    # Légendes BRÈVES en anglais, comme celles de BLIP : la rédaction et la traduction en aval
    # les traitent de la même façon.
    prompt = _vision_prompt('brief', 'en', model)
    console(f"Images-clés décrites par {model}…")
    descriptions, reason = [], ''
    for i, frame_path in enumerate(frames):
        progress(30 + int((i / len(frames)) * 25))
        caption, reason = _describe_with_vision_model(model, frame_path, prompt, sampling, context,
                                                      user=user)
        if not caption:
            logger.warning(f"{model} : aucune légende pour l'image {i} ({reason})")
            if is_remote(model):
                raise RuntimeError(f"Le modèle de vision « {model} » s'est arrêté à l'image-clé "
                                   f"{i + 1} sur {len(frames)} : {reason}")
            continue
        descriptions.append({'frame': i + 1, 'time': instant_of(i, interval),
                             'description': caption.strip()})
    if not descriptions:
        raise RuntimeError(f"Le modèle de vision « {model} » n'a décrit aucune image : {reason}")
    return descriptions


def transcribe_track(file_path: str, asr_model: str = None, console=None, user=None,
                     kept=None, ctx=None) -> str:
    """Le texte parlé de la piste son d'une vidéo — l'étape `transcribe` du pipeline pour une
    vidéo. La piste est extraite (16 kHz mono), puis transcrite par le modèle retenu
    (`audio_backend.transcribe_speech`). Une piste illisible ou une transcription en échec rend
    '' : la description se fait alors sans le son, comme avant le pipeline.

    `kept` (2026-12-01) : les plages que la card GARDE — l'extraction n'en prend que le son, bout à
    bout, par l'écriture commune du son gardé (`audio_decode.write_kept`). `ctx` : la tâche qui écoute."""
    console = console or _noop
    from wama.common.utils.task_skeleton import ServiceNotReady
    from wama.common.utils.work_dir import work_dir

    try:
        # La piste, entière ou ce que la card en garde : l'écriture commune du son (16 kHz mono) —
        # une copie de LECTURE, dans le dossier de travail commun, retiré à la sortie du bloc.
        with work_dir('describer_track') as folder:
            from wama.common.utils.audio_decode import write_kept
            try:
                temp_audio = write_kept(file_path, kept or None,
                                        os.path.join(str(folder), 'track.wav'),
                                        rate=16000, channels=1, timeout=120)
            except subprocess.CalledProcessError:
                return ""

            from .audio_backend import transcribe_speech
            if kept:
                from wama.common.utils.intervals import total_length
                duration = total_length(kept)
            else:
                duration = get_video_duration(file_path)
            return transcribe_speech(temp_audio, asr_model, user=user, console=console,
                                     duration=duration, ctx=ctx)

    except ServiceNotReady:
        raise                       # la route installe la sonde des langues : la tâche attend
    except Exception as e:
        logger.warning(f"Audio processing failed: {e}")
        console(f"Avertissement : piste son non transcrite ({e})")
        return ""


def condense_transcript(transcript: str, max_words: int, output_language: str = 'fr',
                        llm_model: str = '', llm_provider: str = None,
                        llm_sampling=None, context: str = '', user=None) -> str:
    """La piste son, telle que la description d'une vidéo la cite : un transcript trop long pour
    elle (`max_words`) est résumé par le LLM, tronqué si le LLM ne répond pas.

    `llm_model` : l'appelant réel passe toujours le modèle résolu (`model_choice.llm_for`). Vide →
    résolution `modele_par_defaut()` — plus JAMAIS de nom en dur ici (l'ancien défaut
    `qwen3.5:9b` a survécu au refactor du 04/08 puis désigné un modèle retiré le 26/08).
    `user` : le compte de la card, pour un modèle distant (`llm_utils.chat_for_user`)."""
    if not transcript or len(transcript.split()) <= max_words:
        return transcript
    if not llm_model:
        from wama.common.utils.llm_utils import modele_par_defaut
        llm_model = modele_par_defaut()
    try:
        from wama.common.utils.llm_utils import generate_structured_summary
        summary_data = generate_structured_summary(
            transcript, content_hint='audio',
            language=output_language, model=llm_model, provider=llm_provider, context=context,
            user=user, temperature=(llm_sampling or {}).get('temperature'),
            seed=(llm_sampling or {}).get('seed'),
            top_p=(llm_sampling or {}).get('top_p'),
        )
        return summary_data['summary']
    except Exception as e:
        logger.warning(f"Ollama summarization failed, using truncated transcript: {e}")
        words = transcript.split()[:max_words]
        return ' '.join(words) + '…'


def combine_descriptions(frame_descriptions: list, audio_summary: str,
                         duration: float, output_style: str, max_length: int) -> str:
    """Combine visual and audio descriptions into final result."""
    parts = []

    # Video info
    from wama.common.utils.durations import format_clock    # l'horloge commune (2026-11-19)
    duration_str = format_clock(duration)

    if output_style == 'scientific':
        parts.append(f"Video Analysis Report\n{'='*50}\n")
        parts.append(f"Duration: {duration_str}\n")
        parts.append(f"Frames analyzed: {len(frame_descriptions)}\n\n")

    # Visual description
    if frame_descriptions:
        if output_style == 'bullet_points':
            parts.append("Visual content:\n")
            for fd in frame_descriptions[:10]:  # Limit to 10 key frames
                parts.append(f"- [{fd['time']}s] {fd['description']}")
            parts.append("")
        elif output_style == 'scientific':
            parts.append("Visual Content Analysis:\n")
            for fd in frame_descriptions:
                parts.append(f"  Frame {fd['frame']} ({fd['time']}s): {fd['description']}")
            parts.append("")
        else:
            # Summarize frame descriptions
            unique_descriptions = list(set(fd['description'] for fd in frame_descriptions))
            visual_summary = '. '.join(unique_descriptions[:5])
            parts.append(f"Visual content: {visual_summary}")
            parts.append("")

    # Audio description
    if audio_summary:
        if output_style == 'bullet_points':
            parts.append("Audio content:\n")
            sentences = audio_summary.split('. ')
            for s in sentences[:5]:
                if s.strip():
                    parts.append(f"- {s.strip()}")
        elif output_style == 'scientific':
            parts.append(f"Audio Transcript Summary:\n{audio_summary}")
        else:
            parts.append(f"Audio: {audio_summary}")

    # Final formatting
    result = '\n'.join(parts)

    # Ensure not too long
    if len(result.split()) > max_length:
        words = result.split()[:max_length]
        result = ' '.join(words) + '...'

    if output_style == 'scientific':
        result += f"\n\n---\nGenerated by WAMA Describer using AI-based video analysis."

    return result.strip()
