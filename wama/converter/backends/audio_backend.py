"""
WAMA Converter — Audio Backend (FFmpeg)

Supported conversions: mp3, wav, flac, ogg, m4a, aac, opus, wma, aiff, aif
→ mp3, wav, flac, ogg, m4a, aac, opus
"""

import logging
import subprocess
from typing import Optional, Callable

logger = logging.getLogger(__name__)


# Output format → FFmpeg codec + container settings
_AUDIO_PRESETS = {  # wama:redondance-ok — préréglages ffmpeg par format (info nouvelle)
    'mp3':  {'acodec': 'libmp3lame', 'container': 'mp3',  'quality_flag': '-q:a',  'default_quality': '2'},
    'wav':  {'acodec': 'pcm_s16le',  'container': 'wav',  'quality_flag': None,    'default_quality': None},
    'flac': {'acodec': 'flac',       'container': 'flac', 'quality_flag': None,    'default_quality': None},
    'ogg':  {'acodec': 'libvorbis',  'container': 'ogg',  'quality_flag': '-q:a',  'default_quality': '5'},
    'm4a':  {'acodec': 'aac',        'container': 'ipod', 'quality_flag': '-b:a',  'default_quality': '192k'},
    'aac':  {'acodec': 'aac',        'container': 'adts', 'quality_flag': '-b:a',  'default_quality': '192k'},
    'opus': {'acodec': 'libopus',    'container': 'opus', 'quality_flag': '-b:a',  'default_quality': '128k'},
}

#: Les fréquences qu'un ENCODEUR accepte, quand il ne les accepte pas toutes (le MP3 s'arrête à
#: 48 kHz ; libopus ne connaît que ces cinq-là). Un codec absent les accepte toutes.
_RATES = {
    'libmp3lame': (8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000),
    'libopus': (8000, 12000, 16000, 24000, 48000),
}

#: La PROFONDEUR demandée (`bit_depth`, 2026-12-15) → format d'échantillon ffmpeg, codec PCM du
#: WAV, et bits bruts du FLAC (qui range 24 bits dans un conteneur de 32). Le FLAC n'enregistre
#: ni le flottant ni 32 bits entiers.
_DEPTHS = {
    '16':  {'sample_fmt': 's16', 'pcm': 'pcm_s16le', 'flac_bits': 16},
    '24':  {'sample_fmt': 's32', 'pcm': 'pcm_s24le', 'flac_bits': 24},
    '32':  {'sample_fmt': 's32', 'pcm': 'pcm_s32le', 'flac_bits': None},
    '32f': {'sample_fmt': 'flt', 'pcm': 'pcm_f32le', 'flac_bits': None},
}
#: Les codecs dont la profondeur est un réglage — WAV et FLAC ; un codec avec perte n'en a pas.
DEPTH_CODECS = ('pcm_s16le', 'flac')


def audio_encoding(acodec: str, options: dict, source: dict) -> tuple:
    """`(filtres, arguments de codec)` d'un flux audio encodé en `acodec` — LA règle d'encodage
    du son, celle d'un fichier audio et celle de la piste d'une vidéo (`video_backend`).

    `source` : `media_probe.probe_audio_encoding` de l'entrée. Ce qui n'est pas demandé reste celui
    de la SOURCE (Fabien, 2026-12-15 : « Inchangée » partout) :
      • la fréquence : `sample_rate` demandée, sinon celle de la source dès qu'un filtre la
        changerait — `loudnorm` rend du 192 kHz. Rééchantillonnée par soxr en précision 24 bits
        (`precision=24`), pas par le rééchantillonneur de ffmpeg par défaut. Pas 28 : mesuré le
        2026-12-15, derrière `loudnorm` (qui rend de très petites trames) la précision 28 tombait
        à 0,003× le temps réel — 3 s de son en plus de 12 min ; 24 bits : 0,2 s, et ~144 dB de
        rapport signal/bruit, au-delà de toute écoute ;
      • la profondeur (WAV, FLAC) : `bit_depth` demandée, sinon celle de la source sans perte ;
        réduite avec un tramage (`dither_method=triangular`), jamais tronquée.
    Une fréquence ou une profondeur que le format n'enregistre pas est REFUSÉE en le disant."""
    filters = ['loudnorm=I=-23:TP=-1:LRA=7'] if options.get('normalize') else []
    codec_args = []
    supported = _RATES.get(acodec)
    rate = int(options.get('sample_rate') or 0)
    if rate and supported and rate not in supported:
        raise ValueError(f"{rate} Hz : fréquence que ce format n'enregistre pas "
                         f"(possibles : {', '.join(str(r) for r in supported)} Hz)")
    if not rate and filters:
        # La normalisation rééchantillonne : on revient à la fréquence de la source, ou à la plus
        # haute que le format enregistre quand il ne l'accepte pas.
        rate = source.get('sample_rate') or 0
        if rate and supported and rate not in supported:
            rate = max(supported)
    depth = ''
    if acodec in DEPTH_CODECS:
        asked = str(options.get('bit_depth') or '')
        depth = asked if asked in _DEPTHS else source.get('depth') or ''
        if depth == '32f' and acodec == 'flac' and not asked:
            depth = '24'                 # le plus fin que le FLAC enregistre
        if acodec == 'flac' and depth and not _DEPTHS[depth]['flac_bits']:
            raise ValueError("Le FLAC n'enregistre que 16 ou 24 bits — choisir le WAV pour "
                             "32 bits")
    resample = []
    if rate:
        resample += [str(rate), 'resampler=soxr', 'precision=24']
    if depth:
        spec = _DEPTHS[depth]
        resample += [f"osf={spec['sample_fmt']}", 'dither_method=triangular']
        if acodec == 'flac':
            codec_args += ['-sample_fmt', spec['sample_fmt'],
                           '-bits_per_raw_sample', str(spec['flac_bits'])]
        else:
            acodec = spec['pcm']
    if resample:
        filters.append('aresample=' + ':'.join(resample))
    return filters, ['-c:a', acodec, *codec_args]


def convert_audio(input_path: str, output_path: str, output_format: str,
                  options: dict = None,
                  progress_callback: Optional[Callable[[int], None]] = None,
                  kept: Optional[list] = None) -> None:
    """
    Convert an audio file using FFmpeg.

    `kept` : les plages `[[début, fin], …]` de la source que la card GARDE (sa coupe,
    `ROUTE §10.7.14 ⑱`) — taillées dans CETTE commande (`media_cut.cut_graph`), la
    normalisation à la suite dans le même graphe ; l'avancement se suit sur la durée gardée.
    None : la source entière.

    Args:
        input_path: Source audio file path.
        output_path: Output file path.
        output_format: Target format key (e.g. 'mp3', 'flac', 'opus', …).
        options: Optional dict:
            - audio_bitrate: e.g. '192k' (overrides default_quality for bitrate-based codecs)
            - audio_quality: e.g. '2' (overrides default_quality for VBR codecs like mp3/vorbis)
            - sample_rate: e.g. 44100, 48000 (absent : celle de la source)
            - bit_depth: '16', '24', '32', '32f' — WAV et FLAC (absent : celle de la source)
            - channels: 1 (mono) or 2 (stereo)
            - normalize: bool — apply loudnorm filter
        progress_callback: Called with integer 0–100.
    """
    from wama.common.utils.video_utils import _get_ffmpeg_path
    ffmpeg = _get_ffmpeg_path()
    if not ffmpeg:
        raise RuntimeError("FFmpeg introuvable. Installez FFmpeg et assurez-vous qu'il est dans le PATH.")

    if options is None:
        options = {}

    fmt_key = output_format.lower()
    preset  = _AUDIO_PRESETS.get(fmt_key)
    if preset is None:
        raise ValueError(f"Format audio non supporté : {output_format}")

    from wama.common.utils.media_probe import probe_audio_encoding
    af_parts, codec_args = audio_encoding(preset['acodec'], options,
                                          probe_audio_encoding(input_path))
    if kept:
        # La coupe : ses entrées (une par plage), et les filtres du son dans le MÊME graphe.
        from wama.common.utils.media_cut import cut_graph
        cmd = [ffmpeg, '-y', *cut_graph(input_path, kept, video=False, audio=True,
                                        audio_filters=af_parts)]
    else:
        cmd = [ffmpeg, '-y', '-i', input_path]

    # Audio codec (et, pour le WAV et le FLAC, la profondeur — `audio_encoding`)
    cmd += codec_args

    # Quality / bitrate — un DÉBIT se pose par `-b:a`, quel que soit le codec (2026-12-15) : il
    # passait par le drapeau propre du format, `-q:a` pour mp3 et vorbis, une échelle VBR 0-9 que
    # « 320k » sature — mesuré : un MP3 demandé à 320 kbps sortait à 38 kbps, et tout MP3 rendu au
    # cran « Équilibré » (224k) aussi. Un format sans perte (`quality_flag` None) n'a pas de débit.
    if options.get('audio_bitrate') and preset['quality_flag']:
        cmd += ['-b:a', options['audio_bitrate']]
    elif options.get('audio_quality') and preset['quality_flag']:
        cmd += [preset['quality_flag'], str(options['audio_quality'])]
    elif preset['quality_flag'] and preset['default_quality']:
        cmd += [preset['quality_flag'], preset['default_quality']]

    # Channels
    if options.get('channels'):
        cmd += ['-ac', str(options['channels'])]

    # Normalisation (EBU R128), fréquence et profondeur — dans le graphe de la coupe quand il y
    # en a une. La fréquence passe par le filtre (soxr), plus par `-ar`.
    if af_parts and not kept:
        cmd += ['-af', ','.join(af_parts)]

    # No video stream
    cmd += ['-vn']

    # Container format
    cmd += ['-f', preset['container']]
    cmd.append(output_path)

    logger.info(f"FFmpeg audio commande : {' '.join(cmd)}")
    from wama.common.utils.intervals import total_length
    _run_ffmpeg_audio(cmd, input_path, progress_callback,
                      duration=total_length(kept) if kept else None)
    logger.info(f"Audio converti : {input_path} → {output_path} [{fmt_key.upper()}]")


def _run_ffmpeg_audio(cmd: list, input_path: str,
                      progress_callback: Optional[Callable[[int], None]],
                      duration: Optional[float] = None) -> None:
    """Execute FFmpeg for audio, parsing stderr for progress. `duration` : celle de la SORTIE
    quand elle n'est pas celle de la source (une coupe) ; sinon la source est sondée."""
    import re
    duration_sec = duration or _probe_audio_duration(input_path)

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    stderr_lines = []
    for line in proc.stderr:
        stderr_lines.append(line)
        if progress_callback and duration_sec and 'time=' in line:
            m = re.search(r'time=(\d+):(\d+):(\d+)\.(\d+)', line)
            if m:
                h, mn, s, cs = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
                elapsed = h * 3600 + mn * 60 + s + cs / 100.0
                pct = min(99, int(elapsed / duration_sec * 100))
                progress_callback(pct)

    proc.wait()
    if proc.returncode != 0:
        stderr_text = ''.join(stderr_lines[-20:])
        raise RuntimeError(f"FFmpeg audio a échoué (code {proc.returncode}):\n{stderr_text}")


def _probe_audio_duration(input_path: str) -> Optional[float]:
    """Durée audio (s) — brique commune media_probe (audit 2026-07-06 : la copie locale
    passait par shutil.which seul, sans la sélection WSL2-vs-Windows de ffmpeg_utils)."""
    from wama.common.utils.media_probe import probe_audio
    return probe_audio(input_path).get('duration') or None
