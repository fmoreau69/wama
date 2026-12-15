"""
WAMA Converter — Video Backend (FFmpeg)

Supported conversions: mp4, avi, mov, mkv, webm, flv, mpg, mpeg, 3gp, wmv, ts, m4v
→ mp4, webm, avi, mov, mkv, gif, mp3, wav, ogg
"""

import logging
import subprocess
from pathlib import Path
from typing import Optional, Callable

logger = logging.getLogger(__name__)


def _get_ffmpeg() -> str:
    """Return the ffmpeg binary path (reuses common video_utils logic)."""
    from wama.common.utils.video_utils import _get_ffmpeg_path
    ffmpeg = _get_ffmpeg_path()
    if not ffmpeg:
        raise RuntimeError(
            "FFmpeg introuvable. Installez FFmpeg et assurez-vous qu'il est dans le PATH."
        )
    return ffmpeg


# Output format → FFmpeg container + codec presets
_FORMAT_PRESETS = {  # wama:redondance-ok — mapping keyé par le vocabulaire qui porte une info NOUVELLE (container/codecs/flags ffmpeg par format)
    'mp4':  {'container': 'mp4',  'vcodec': 'libx264',  'acodec': 'aac',       'extra': ['-movflags', '+faststart']},
    'webm': {'container': 'webm', 'vcodec': 'libvpx-vp9','acodec': 'libopus',  'extra': []},
    'avi':  {'container': 'avi',  'vcodec': 'libxvid',  'acodec': 'mp3',        'extra': []},
    'mov':  {'container': 'mov',  'vcodec': 'libx264',  'acodec': 'aac',        'extra': ['-movflags', '+faststart']},
    'mkv':  {'container': 'matroska', 'vcodec': 'libx264', 'acodec': 'aac',    'extra': []},
    # Audio extraction formats
    'mp3':  {'container': 'mp3',  'vcodec': None,        'acodec': 'libmp3lame','extra': ['-q:a', '2']},
    'wav':  {'container': 'wav',  'vcodec': None,        'acodec': 'pcm_s16le', 'extra': []},
    'ogg':  {'container': 'ogg',  'vcodec': None,        'acodec': 'libvorbis', 'extra': []},
    # Animated GIF (special handling)
    'gif':  {'container': 'gif',  'vcodec': None,        'acodec': None,        'extra': []},
}


#: Le CODEC vidéo choisi (`video_codec`, 2026-12-15) → l'encodeur logiciel qui le produit, et les
#: conteneurs qui l'acceptent. « auto » = celui du format (`_FORMAT_PRESETS`).
_VIDEO_CODECS = {
    'h264': {'encoder': 'libx264', 'containers': ('mp4', 'mov', 'mkv')},
    'h265': {'encoder': 'libx265', 'containers': ('mp4', 'mov', 'mkv')},
    'av1':  {'encoder': 'libsvtav1', 'containers': ('mp4', 'mkv', 'webm')},
    'vp9':  {'encoder': 'libvpx-vp9', 'containers': ('mkv', 'webm')},
}
#: Les encodeurs qui lisent la VITESSE d'encodage nommée de x264 (`encoder_preset`) : SVT-AV1 et
#: libvpx ont leur propre échelle, on ne la leur traduit pas.
_NAMED_PRESET_ENCODERS = ('libx264', 'libx265')
#: La PROFONDEUR des couleurs demandée (`video_bit_depth`) → format de pixels ; « Inchangée » n'en
#: pose aucun (ffmpeg garde celui de la source quand l'encodeur l'accepte).
_PIXEL_DEPTHS = {'8': 'yuv420p', '10': 'yuv420p10le'}


def video_codec_args(fmt: str, options: dict) -> list:
    """Les arguments ffmpeg du flux VIDÉO d'une conversion vers le conteneur `fmt` : codec, qualité
    constante (CRF) ou débit cible, débit maximal, vitesse, profondeur des couleurs. Un codec que
    le conteneur n'accepte pas est REFUSÉ en le disant."""
    preset = _FORMAT_PRESETS[fmt]
    encoder = preset['vcodec']
    codec = str(options.get('video_codec') or '')
    if codec in _VIDEO_CODECS:
        spec = _VIDEO_CODECS[codec]
        if fmt not in spec['containers']:
            raise ValueError(f"Le format .{fmt} n'accepte pas le codec {codec.upper()} "
                             f"(formats possibles : {', '.join(spec['containers'])})")
        encoder = spec['encoder']
    args = ['-c:v', encoder]
    bitrate, maxrate = options.get('video_bitrate'), options.get('video_maxrate')
    if bitrate:
        # Un DÉBIT CIBLE remplace la qualité constante : le fichier pèse ce qu'on a demandé.
        args += ['-b:v', str(bitrate)]
        if encoder in _NAMED_PRESET_ENCODERS and not maxrate:
            # x264 / x265 en une passe DÉBORDENT la cible sur un fichier court sans tampon borné
            # (mesuré le 2026-12-15, 1 Mb/s demandé : 1,84 sur 3 s, 1,09 sur 12 s) ; plafonnés à
            # la cible, tampon de deux secondes : 1,19 et 1,05. SVT-AV1 et libvpx la tiennent.
            maxrate = bitrate
    else:
        args += ['-crf', str(options.get('video_quality', 23))]
        if encoder == 'libvpx-vp9' and not maxrate:
            # libvpx ne passe en qualité constante qu'avec un débit nul — celui du rendu
            # (`_VISUALLY_LOSSLESS`) ; sans lui, le CRF n'est qu'une « qualité contrainte ».
            args += ['-b:v', '0']
    if maxrate:
        # Un PLAFOND sur la qualité constante. libvpx le lit dans `-b:v` (« qualité contrainte »).
        args += (['-b:v', str(maxrate)] if encoder == 'libvpx-vp9' and not bitrate
                 else ['-maxrate', str(maxrate), '-bufsize', _double_rate(maxrate)])
    if encoder in _NAMED_PRESET_ENCODERS:
        # Vitesse d'encodage x264/x265 — un réglage du schéma (`encoder_preset`), écrit par le
        # curseur de qualité (`quality_presets`) ; il se lisait `preset`, clé qu'aucune colonne ne
        # portait (2026-11-25).
        args += ['-preset', str(options.get('encoder_preset', 'medium'))]
    if encoder == 'libx265' and fmt in ('mp4', 'mov'):
        args += ['-tag:v', 'hvc1']        # l'étiquette que les lecteurs Apple attendent
    depth = _PIXEL_DEPTHS.get(str(options.get('video_bit_depth') or ''))
    if depth:
        if encoder == 'libxvid' and depth != _PIXEL_DEPTHS['8']:
            raise ValueError("Le format .avi (Xvid) n'enregistre que 8 bits")
        args += ['-pix_fmt', depth]
    return args


def _double_rate(rate) -> str:
    """`'8M'` → `'16M'` : la mémoire tampon d'un débit maximal, deux secondes de ce débit."""
    import re
    m = re.match(r'^(\d+(?:\.\d+)?)([kKmM]?)$', str(rate))
    if not m:
        raise ValueError(f"Débit illisible : {rate!r}")
    value = float(m.group(1)) * 2
    return f"{value:g}{m.group(2)}"


#: Les réglages du SON qui le transforment : posés, la piste est réencodée ; aucun, elle est recopiée
#: quand le conteneur accepte son codec (`_AUDIO_COPYABLE`).
_AUDIO_CHANGES = ('audio_bitrate', 'sample_rate', 'channels', 'normalize', 'bit_depth')


#: Les codecs audio qu'un conteneur accepte TELS QUELS — l'audio de la source y est recopié sans
#: réencodage (2026-10-28). `None` : le conteneur prend tout (Matroska).
_AUDIO_COPYABLE = {
    'mp4':  {'aac', 'mp3', 'alac', 'ac3', 'eac3', 'opus', 'flac'},
    'mov':  {'aac', 'mp3', 'alac', 'pcm_s16le', 'pcm_s24le', 'ac3'},
    'mkv':  None,
    'webm': {'opus', 'vorbis'},
    'avi':  {'mp3', 'ac3', 'pcm_s16le'},
}

#: Options d'encodage « visuellement sans perte » par codec vidéo — un rendu ne doit rien perdre
#: de plus que le passage qu'il ne peut éviter. `mpeg4` : le codec natif de la famille de
#: `libxvid` (MPEG-4 Part 2), absent de la roue PyAV — un AVI rendu l'emploie.
_VISUALLY_LOSSLESS = {
    'libx264':    {'crf': '18', 'preset': 'slow'},
    'libvpx-vp9': {'crf': '18', 'b': '0'},
    'mpeg4':      {'qscale': '2'},
}
_RENDER_FALLBACK_VCODEC = {'libxvid': 'mpeg4'}
#: L'encodeur du GPU qui rend la MÊME qualité qu'un codec logiciel, et ses options — employé par un
#: rendu quand il s'ouvre (`video_render`), sinon le codec logiciel. Mesuré le 2026-11-25 sur
#: SEQ08-01 (813 images 1280×720) : x264 slow crf 18 → 23,3 s, 33,5 Mo, PSNR 36,7 dB ; NVENC p5
#: cq 19 → 4,1 s, 32,6 Mo, 36,7 dB (x264 medium 15,9 s ; veryfast 8,6 s, 35,9 dB).
_GPU_EQUIVALENT = {
    'libx264': ('h264_nvenc', {'preset': 'p5', 'rc': 'vbr', 'cq': '19', 'b': '0'}),
}


def rendering_encoding(fmt: str, source_audio_codec: str = ''):
    """Comment ENCODER, en un seul passage, des images rendues par une app (un floutage) dans le
    conteneur `fmt`, avec l'audio de la source — en DONNÉES, pour l'encodeur qui les emploie
    (`detections.rewrite_media`, PyAV) : `{'format', 'vcodec', 'video_options', 'pix_fmt',
    'acodec', 'audio_copy', 'muxer_options'}`, ou None si `fmt` n'est pas un conteneur vidéo de
    cette table.

    La table est CELLE des conversions (`_FORMAT_PRESETS`) : un rendu dans le format d'origine
    emploie les codecs qu'emploierait une conversion vers ce format. L'audio est RECOPIÉ quand le
    conteneur accepte son codec (`_AUDIO_COPYABLE`) — ni réencodé, ni étiré —, sinon encodé au codec
    du conteneur (2026-10-28, demande de Fabien : le moins de conversions possible, l'audio rendu
    sans désynchronisation)."""
    key = (fmt or '').lower()
    preset = _FORMAT_PRESETS.get(key)
    if not preset or not preset['vcodec']:
        return None
    vcodec = _RENDER_FALLBACK_VCODEC.get(preset['vcodec'], preset['vcodec'])
    copyable = _AUDIO_COPYABLE.get(key, set())
    codec = (source_audio_codec or '').lower()
    extra = list(preset.get('extra') or [])
    gpu = _GPU_EQUIVALENT.get(vcodec)
    return {'format': preset['container'], 'vcodec': vcodec,
            'video_options': dict(_VISUALLY_LOSSLESS.get(vcodec, {})),
            # L'encodeur du GPU de même qualité, s'il y en a un (`_GPU_EQUIVALENT`) : le rendu
            # l'essaie d'abord.
            'gpu_vcodec': gpu[0] if gpu else None,
            'gpu_video_options': dict(gpu[1]) if gpu else {},
            'pix_fmt': 'yuv420p',
            'acodec': preset['acodec'],
            'audio_copy': bool(codec) and (copyable is None or codec in copyable),
            # `-movflags +faststart` de la table : la même option, posée au multiplexeur.
            'muxer_options': ({'movflags': 'faststart'} if '-movflags' in extra else {})}


def convert_video(input_path: str, output_path: str, output_format: str,
                  options: dict = None,
                  progress_callback: Optional[Callable[[int], None]] = None,
                  kept: Optional[list] = None) -> None:
    """
    Convert a video file using FFmpeg.

    `kept` : les plages `[[début, fin], …]` de la source que la card GARDE (sa coupe,
    `ROUTE §10.7.14 ⑱`) — taillées dans CETTE commande (`media_cut.cut_graph`), image et son
    ensemble, les filtres de la conversion à la suite dans le même graphe ; l'avancement se suit
    sur la durée gardée. None : la source entière.

    Args:
        input_path: Source video file path.
        output_path: Output file path.
        output_format: Target format key (e.g. 'mp4', 'gif', 'mp3', …).
        options: Optional dict:
            - fps: target frame rate (float or int)
            - resize_w / resize_h (or width / height): target resolution (0 = keep aspect)
            - video_quality: CRF value for libx264/vp9 (0–51, lower = better; default 23)
            - encoder_preset: x264 speed/efficiency preset (default 'medium')
            - audio_bitrate: e.g. '192k'
            - gif_fps: FPS for GIF output (default 12)
            - gif_width: width for GIF output (default 480)
            - no_audio: bool — strip audio track
        progress_callback: Called with integer 0-100 during conversion.
    """
    ffmpeg    = _get_ffmpeg()
    fmt_key   = output_format.lower()
    preset    = _FORMAT_PRESETS.get(fmt_key)
    if preset is None:
        raise ValueError(f"Format vidéo non supporté : {output_format}")

    if options is None:
        options = {}

    if fmt_key == 'gif':
        _convert_to_gif(ffmpeg, input_path, output_path, options, progress_callback, kept)
        return
    if not preset['vcodec']:
        # EXTRACTION du son (mp3, wav, ogg) : par le moteur AUDIO, qui sait le débit, la
        # fréquence, la profondeur et la normalisation (2026-12-15). Cette table encodait le MP3
        # en `-q:a 2` fixe (le débit choisi ignoré) et le WAV toujours en 16 bits.
        from .audio_backend import convert_audio
        convert_audio(input_path, output_path, fmt_key, options=options,
                      progress_callback=progress_callback, kept=kept)
        return

    from wama.common.utils.media_probe import probe_audio_encoding
    source_audio = {} if options.get('no_audio') else probe_audio_encoding(input_path)
    with_audio = bool(preset['acodec']) and bool(source_audio)
    # Le SON de la source est RECOPIÉ quand rien ne le transforme et que le conteneur accepte son
    # codec (2026-12-15) — la règle du rendu (`rendering_encoding`) : il était réencodé à chaque
    # conversion, au débit par défaut de l'encodeur. Une coupe le réencode (graphe de filtres).
    copyable = _AUDIO_COPYABLE.get(fmt_key, set())
    copy_audio = (with_audio and not kept and not any(options.get(k) for k in _AUDIO_CHANGES)
                  and (copyable is None or source_audio.get('codec') in copyable))
    audio_filters, audio_args = [], []
    if with_audio and not copy_audio:
        from .audio_backend import audio_encoding
        audio_filters, audio_args = audio_encoding(preset['acodec'], options, source_audio)

    vf_parts = _build_vf(options)
    if kept:
        # La coupe : ses entrées (une par plage), et les filtres de la conversion dans le MÊME
        # graphe.
        from wama.common.utils.media_cut import cut_graph
        cmd = [ffmpeg, '-y', *cut_graph(input_path, kept, video=True, audio=with_audio,
                                        video_filters=vf_parts, audio_filters=audio_filters)]
    else:
        cmd = [ffmpeg, '-y', '-i', input_path]

    # Video codec : codec, qualité ou débit, vitesse, profondeur des couleurs
    cmd += video_codec_args(fmt_key, options)

    # Audio : recopié, ou encodé par la règle du son (`audio_encoding`), ou retiré
    if copy_audio:
        cmd += ['-c:a', 'copy']
    elif with_audio:
        cmd += audio_args
        if options.get('audio_bitrate'):
            cmd += ['-b:a', options['audio_bitrate']]
        if options.get('channels'):
            cmd += ['-ac', str(options['channels'])]
        if audio_filters and not kept:
            cmd += ['-af', ','.join(audio_filters)]
    else:
        cmd += ['-an']

    # Frame rate
    if options.get('fps'):
        cmd += ['-r', str(options['fps'])]

    # Resolution (dans le graphe de la coupe quand il y en a une)
    if vf_parts and not kept:
        cmd += ['-vf', ','.join(vf_parts)]

    # Extra container flags
    cmd += preset.get('extra', [])

    cmd.append(output_path)

    logger.info(f"FFmpeg commande : {' '.join(cmd)}")
    _run_ffmpeg(cmd, input_path, progress_callback, duration=_kept_duration(kept))
    logger.info(f"Vidéo convertie : {input_path} → {output_path} [{fmt_key.upper()}]")


def _convert_to_gif(ffmpeg: str, input_path: str, output_path: str,
                    options: dict, progress_callback, kept: Optional[list] = None):
    """Two-pass GIF conversion: palette generation + dithering. `kept` : la coupe de la card,
    taillée dans les deux passes (la palette ne lit que ce qui est gardé)."""
    import tempfile, os
    fps   = options.get('gif_fps', 12)
    width = options.get('gif_width', 480)
    look = [f"fps={fps}", f"scale={width}:-1:flags=lanczos"]
    vf_palette = ','.join([*look, 'palettegen'])
    vf_gif     = f"{','.join(look)}[x];[x][1:v]paletteuse=dither=bayer"

    with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
        palette_path = f.name

    try:
        if kept:
            # Les entrées de la coupe (une par plage), puis la palette : l'entrée `len(kept)`.
            from wama.common.utils.media_cut import cut_graph
            pass1 = cut_graph(input_path, kept, video=True, audio=False,
                              video_filters=[*look, 'palettegen'])
            cut = cut_graph(input_path, kept, video=True, audio=False, video_filters=look)
            at = cut.index('-filter_complex')
            pass2 = [*cut[:at], '-i', palette_path, '-filter_complex',
                     f'{cut[at + 1]};[v][{len(kept)}:v]paletteuse=dither=bayer[g]', '-map', '[g]']
        else:
            pass1 = ['-i', input_path, '-vf', vf_palette]
            pass2 = ['-i', input_path, '-i', palette_path, '-lavfi', vf_gif]
        # Pass 1: generate palette
        cmd1 = [ffmpeg, '-y', *pass1, palette_path]
        _run_ffmpeg(cmd1, input_path, None)

        # Pass 2: apply palette
        cmd2 = [ffmpeg, '-y', *pass2, output_path]
        _run_ffmpeg(cmd2, input_path, progress_callback, duration=_kept_duration(kept))
    finally:
        if os.path.exists(palette_path):
            os.unlink(palette_path)

    logger.info(f"GIF animé créé : {input_path} → {output_path}")


def _build_vf(options: dict) -> list:
    """Build FFmpeg -vf filter string parts from options.

    Recognised transform keys:
        rotation  : int in {0, 90, 180, 270} — counter-clockwise degrees
        flip_h    : bool — horizontal flip
        flip_v    : bool — vertical flip
    """
    parts = []
    # `resize_w` / `resize_h` : les noms du moteur IMAGE, que la sortie commune passe pour toute
    # nature (« Garder la résolution d'origine », 2026-10-16). `width` / `height` restent lus.
    w = int(options.get('resize_w') or options.get('width') or 0)
    h = int(options.get('resize_h') or options.get('height') or 0)
    try:
        cap = int(options.get('resolution_cap') or 0)
    except (TypeError, ValueError):
        cap = 0
    if w and h:
        parts.append(f"scale={w}:{h}")
    elif w:
        parts.append(f"scale={w}:-2")
    elif h:
        parts.append(f"scale=-2:{h}")
    elif cap > 0:
        # Le PLAFOND de définition (`resolution_cap`, 2026-11-19) : le CÔTÉ COURT ramené à `cap`,
        # jamais agrandi, l'autre côté suivant le ratio (pair, `-2`). Une taille explicite prime.
        parts.append(f"scale='if(gte(iw,ih),-2,min(iw,{cap}))':'if(gte(iw,ih),min(ih,{cap}),-2)'")

    # Rotation (CCW degrees) — applied after scale so the user-provided
    # dimensions refer to the source orientation
    try:
        rotation = int(options.get('rotation', 0) or 0) % 360
    except (TypeError, ValueError):
        rotation = 0
    if rotation == 90:
        parts.append("transpose=2")            # 90° CCW
    elif rotation == 180:
        parts.append("hflip")
        parts.append("vflip")
    elif rotation == 270:
        parts.append("transpose=1")            # 90° CW (= 270° CCW)

    if options.get('flip_h'):
        parts.append("hflip")
    if options.get('flip_v'):
        parts.append("vflip")
    return parts


def _kept_duration(kept: Optional[list]) -> Optional[float]:
    """La durée de ce que la coupe garde (la sortie), None sans coupe — l'avancement s'y lit."""
    if not kept:
        return None
    from wama.common.utils.intervals import total_length
    return total_length(kept)


def _run_ffmpeg(cmd: list, input_path: str,
                progress_callback: Optional[Callable[[int], None]],
                duration: Optional[float] = None) -> None:
    """Execute FFmpeg, streaming stderr for progress parsing. `duration` : celle de la SORTIE
    quand elle n'est pas celle de la source (une coupe) ; sinon la source est sondée."""
    import re
    # Brique commune (audio_decode) : passe par ffmpeg_utils (exe centralisé + adaptation
    # de chemin WSL2), là où la copie locale supprimée faisait un shutil.which brut.
    from wama.common.utils.audio_decode import probe_duration_seconds
    duration_sec = duration or probe_duration_seconds(input_path)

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
        raise RuntimeError(f"FFmpeg a échoué (code {proc.returncode}):\n{stderr_text}")


