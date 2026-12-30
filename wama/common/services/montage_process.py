"""Le process « Montage » d'une card — commun à toute app dont la card reçoit plusieurs images et vidéos à montrer l'une
après l'autre (2026-12-30, l'Editor d'abord ; `ROADMAP §34`) : elles deviennent UNE vidéo, dans l'ordre de la card.

Deux voisins qui ne font pas cela : l'« Assemblage » (`assembly_process`) garde côte à côte des pistes prises ENSEMBLE, sans
réencoder ; « réunir » (`gathered_files`) met bout à bout des fichiers de même forme. Ici les plans se SUIVENT et n'ont pas la
même forme : chacun est mis au même cadre, une image dure le temps choisi, un plan muet reçoit du silence.

  * une image seule reste une image, mise au cadre ; dès qu'il y a une vidéo ou deux fichiers, le résultat est une vidéo ;
  * ce que la card masque ou réordonne d'une vidéo (`media_cut.card_kept`) est suivi ;
  * un passage prend sur les deux plans : la durée totale raccourcit d'autant.

    ProcessSpec(MONTAGE_KEY, …, watched=MONTAGE_PARAMS)      PROCESSES = {MONTAGE_KEY: montage_step('output_file')}
"""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

MONTAGE_KEY = 'montage'
MONTAGE_LABEL = 'Montage'

#: Les réglages que le process lit sur l'élément — ceux qu'une app déclare à son schéma, sous ces noms.
MONTAGE_PARAMS = ('frame', 'fit', 'image_seconds', 'transition', 'transition_seconds', 'keep_sound')

#: `transition` → le nom du passage de ffmpeg (`xfade`). Une clé absente : la coupe franche.
TRANSITIONS = {'fade': 'fade', 'black': 'fadeblack', 'slide': 'slideleft', 'wipe': 'wipeleft'}

#: Sans vidéo pour le dire : la cadence, et le plus grand côté d'un cadre pris à une photo.
_RATE = 30.0
_LONG_SIDE = 1920
_SOUND_RATE = 48000
#: Un passage plus court ne se voit pas ; il devient une coupe franche.
_SHORTEST_S = 0.05
_TIMEOUT_S = 4 * 3600


def _even(width: float, height: float) -> tuple:
    """Le format de couleur des lecteurs demande des côtés pairs."""
    return max(2, 2 * round(width / 2)), max(2, 2 * round(height / 2))


def frame_of(chosen: str, first: tuple, still: bool) -> tuple:
    """Le cadre `(largeur, hauteur)` : celui qui est choisi (« 1920x1080 »), sinon celui du premier plan — une photo est
    ramenée à la taille d'une vidéo."""
    if 'x' in str(chosen or ''):
        width, height = (int(side) for side in str(chosen).split('x'))
        return _even(width, height)
    width, height = first
    scale = min(1.0, _LONG_SIDE / max(width, height)) if still else 1.0
    return _even(width * scale, height * scale)


def passages(durations, wanted: float) -> list:
    """La durée de chaque passage d'un plan au suivant — pure : jamais plus de la moitié du plus court des deux, sinon deux
    passages d'un même plan se chevaucheraient."""
    lengths = [min(float(wanted or 0), a / 2, b / 2) for a, b in zip(durations, durations[1:])]
    return [round(t, 3) if t >= _SHORTEST_S else 0.0 for t in lengths]


def montage_graph(shots, frame: tuple, *, fit: str = 'contain', rate: float = _RATE, transition: str = '',
                  seconds: float = 0.0, sound: bool = True) -> tuple:
    """Les arguments ffmpeg du montage, entrées comprises, et sa durée — pure. `shots` : `[{path, still, seconds, kept, sound}]`,
    dans l'ordre ; `kept` = les plages d'une vidéo qu'on garde, dans l'ordre."""
    from wama.common.utils.media_cut import range_input
    width, height = frame
    if fit == 'cover':
        framed = f'scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}'
    else:
        framed = f'scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2'
    same = f'{framed},setsar=1,fps={rate:g},format=yuv420p,settb=AVTB'
    heard = f'aresample={_SOUND_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo'
    inputs, chains, rank = [], [], 0
    for index, shot in enumerate(shots):
        length = float(shot['seconds'])
        pieces = [(0.0, length)] if shot['still'] else shot['kept']
        images = sounds = ''
        for part, (low, high) in enumerate(pieces):
            if shot['still']:
                inputs += ['-loop', '1', '-framerate', f'{rate:g}', '-t', f'{length:.3f}', '-i', shot['path']]
                opened = 0.0
            else:
                opening, opened = range_input(shot['path'], low, high, 2)
                inputs += opening
            span = f'start={low - opened:.6f}:end={high - opened:.6f}'
            # Une image et un son de la même durée, au millième : le plus court des deux est prolongé, sinon chaque plan
            # suivant se décalerait un peu plus de son son.
            chains.append(f'[{rank}:v:0]trim={span},setpts=PTS-STARTPTS,{same},tpad=stop=-1:stop_mode=clone,'
                          f'trim=duration={high - low:.6f}[v{index}_{part}]')
            images += f'[v{index}_{part}]'
            if sound:
                source = (f'[{rank}:a:0]atrim={span},asetpts=PTS-STARTPTS,{heard},apad' if shot['sound']
                          else f'anullsrc=r={_SOUND_RATE}:cl=stereo,{heard}')
                chains.append(f'{source},atrim=duration={high - low:.6f}[a{index}_{part}]')
                sounds += f'[a{index}_{part}]'
            rank += 1
        chains.append(f'{images}concat=n={len(pieces)}:v=1:a=0,settb=AVTB[v{index}]')
        if sound:
            chains.append(f'{sounds}concat=n={len(pieces)}:v=0:a=1[a{index}]')
    durations = [float(shot['seconds']) for shot in shots]
    crossed = passages(durations, seconds if transition in TRANSITIONS else 0.0)
    video, audio, total = 'v0', 'a0', durations[0]
    for index, wait in enumerate(crossed, 1):
        seen, listened = f'mv{index}', f'ma{index}'
        if wait:
            chains.append(f'[{video}][v{index}]xfade=transition={TRANSITIONS[transition]}:duration={wait}:offset={total - wait:.3f}[{seen}]')
        else:
            chains.append(f'[{video}][v{index}]concat=n=2:v=1:a=0,settb=AVTB[{seen}]')
        if sound:
            chains.append(f'[{audio}][a{index}]' + (f'acrossfade=d={wait}' if wait else 'concat=n=2:v=0:a=1') + f'[{listened}]')
        video, audio, total = seen, listened, total + durations[index] - wait
    maps = ['-map', f'[{video}]'] + (['-map', f'[{audio}]'] if sound else [])
    return [*inputs, '-filter_complex', ';'.join(chains), *maps], round(total, 3)


def _upright(path: str):
    """L'image telle qu'on la regarde : droite (l'appareil note son orientation à part), sans transparence."""
    from PIL import Image, ImageOps
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert('RGBA')
    ground = Image.new('RGB', image.size)
    ground.paste(image, mask=image.getchannel('A'))
    return ground


def _framed(image, frame: tuple, fit: str):
    from PIL import ImageOps
    return ImageOps.fit(image, frame) if fit == 'cover' else ImageOps.pad(image, frame)


def _rate_of(path: str) -> float:
    """La cadence de la première vidéo, entre 10 et 60 images par seconde ; sinon celle par défaut."""
    from wama.common.utils.media_probe import stream_layout
    try:
        high, low = next(s for s in stream_layout(path) if s[0] == 'v:0')[5].split('/')
        rate = float(high) / float(low)
    except (StopIteration, IndexError, ValueError, ZeroDivisionError):
        return _RATE
    return round(rate, 3) if 10 <= rate <= 60 else _RATE


def _seen_size(path: str, folder: str) -> tuple:
    """La taille d'une vidéo telle qu'elle s'affiche : lue sur une image décodée, donc une vidéo de téléphone tenue debout l'est."""
    from PIL import Image

    from wama.common.utils.ffmpeg_utils import run_ffmpeg
    still = os.path.join(folder, 'first.png')
    run_ffmpeg(['-i', path, '-frames:v', '1', still], timeout=120)
    with Image.open(still) as image:
        return image.size


def _shots_of(item) -> list:
    """Les plans de la card, dans son ordre. Lève `ValueError` avec la raison à montrer."""
    from wama.common.app_registry import category_of_path
    from wama.common.utils.media_cut import card_kept
    from wama.common.utils.media_probe import probe_video, stream_layout
    from wama.common.utils.port_fields import card_inputs
    shots, ranks = [], {}
    for port, value in card_inputs(item):
        path = getattr(value, 'path', '')
        if not path:
            continue
        rank = ranks[port] = ranks.get(port, -1) + 1
        name, nature = os.path.basename(str(value.name)), category_of_path(path)
        if nature == 'image':
            shots.append({'path': path, 'name': name, 'still': True, 'sound': False, 'kept': []})
            continue
        layout = {stream[0] for stream in stream_layout(path)}
        if nature != 'video' or 'v:0' not in layout:
            raise ValueError(f'« {name} » : ni image ni vidéo lisible, le montage ne peut pas la prendre.')
        cut = card_kept(item, port, rank)
        length = float(cut.get('kept_duration') or probe_video(path).get('duration') or 0)
        if length <= 0:
            raise ValueError(f'« {name} » : sa durée est illisible. La passer d\'abord par le Converter ou le Recorder.')
        shots.append({'path': path, 'name': name, 'still': False, 'sound': 'a:0' in layout, 'seconds': length,
                      'kept': cut.get('kept') or [[0.0, length]]})
    if not shots:
        raise ValueError("Cette card n'a aucune image ni vidéo à monter.")
    return shots


def montage_step(output: str = 'output_file'):
    """La GLU du process au contrat du squelette : les plans de la card en une vidéo (ou l'image seule, mise au cadre)."""
    def step(item, ctx):
        from wama.common.utils.batch_views import own_name
        from wama.common.utils.ffmpeg_utils import run_ffmpeg
        from wama.common.utils.output_naming import user_file_name
        told = {name: getattr(item, name, None) for name in MONTAGE_PARAMS}
        shots, fit = _shots_of(item), told['fit'] or 'contain'
        name = user_file_name(own_name(item) or (Path(shots[0]['name']).stem if len(shots) == 1 else 'montage'))
        with tempfile.TemporaryDirectory(prefix='wama_montage_') as folder:
            first = shots[0]
            size = _upright(first['path']).size if first['still'] else _seen_size(first['path'], folder)
            frame = frame_of(told['frame'], size, first['still'] and len(shots) > 1)
            if len(shots) == 1 and first['still']:
                rel, path = ctx.output_place('png', source_name=f'{name}.png')
                exact = 'x' in str(told['frame'] or '')
                image = _upright(first['path'])
                (_framed(image, frame, fit) if exact else image).save(path)
                ctx.console(f'Image seule : {frame[0]}×{frame[1]}' if exact else 'Image seule, à sa taille')
                return {'fields': {output: rel}, 'output_ref': rel}
            for index, shot in enumerate(shots):
                if shot['still']:
                    prepared = os.path.join(folder, f'{index:04d}.png')
                    _framed(_upright(shot['path']), frame, fit).save(prepared)
                    shot.update(path=prepared, seconds=max(0.2, float(told['image_seconds'] or 5)))
            rate = next((_rate_of(shot['path']) for shot in shots if not shot['still']), _RATE)
            sound = told['keep_sound'] is not False and any(shot['sound'] for shot in shots)
            arguments, total = montage_graph(shots, frame, fit=fit, rate=rate, transition=told['transition'] or '',
                                             seconds=told['transition_seconds'] or 0, sound=sound)
            ctx.console(f"{len(shots)} plan(s), {frame[0]}×{frame[1]}, {rate:g} images/s, {total:.1f} s")
            ctx.progress(10)
            rel, path = ctx.output_place('mp4', source_name=f'{name}.mp4')
            try:
                run_ffmpeg([*arguments, '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p',
                            *(['-c:a', 'aac', '-b:a', '192k'] if sound else []), '-movflags', '+faststart', path], timeout=_TIMEOUT_S)
            except (OSError, subprocess.SubprocessError) as exc:
                Path(path).unlink(missing_ok=True)
                raise ValueError(f"Le montage a échoué ({(getattr(exc, 'stderr', '') or str(exc)).strip()[-200:]}).") from exc
        return {'fields': {output: rel}, 'output_ref': rel}
    return step
