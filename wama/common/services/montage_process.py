"""Le process « Montage » d'une card — commun à toute app dont la card reçoit plusieurs images et vidéos à montrer l'une
après l'autre (2026-12-30, l'Editor d'abord ; `ROADMAP §34`) : elles deviennent UNE vidéo, dans l'ordre de la card.

Deux voisins qui ne font pas cela : l'« Assemblage » (`assembly_process`) garde côte à côte des pistes prises ENSEMBLE, sans
réencoder ; « réunir » (`gathered_files`) met bout à bout des fichiers de même forme. Ici les plans se SUIVENT et n'ont pas la
même forme : chacun est mis au même cadre, une image dure le temps choisi, un plan muet reçoit du silence.

  * une image seule reste une image, mise au cadre ; dès qu'il y a une vidéo ou deux fichiers, le résultat est une vidéo ;
  * ce que la card masque ou réordonne d'une vidéo est suivi, sur les ports que le process déclare (`cut_inputs`) ;
  * un plan est un nombre ENTIER d'images, son son dure ce temps exact : coupés chacun à sa durée, l'image et le son
    s'écartaient à chaque plan (mesuré le 2026-12-30 : une demi-seconde au bout de vingt) ;
  * dans un plan, le son garde l'écart qu'il a avec l'image dans son fichier ;
  * une transition prend sur les deux plans : la durée totale raccourcit d'autant.

    ProcessSpec(MONTAGE_KEY, …, watched=MONTAGE_PARAMS, cut_inputs=(<le port>,))      PROCESSES = {MONTAGE_KEY: montage_step('output_file')}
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

#: `transition` → le nom de la transition de ffmpeg (`xfade`). Une clé absente : la coupe franche.
TRANSITIONS = {'fade': 'fade', 'black': 'fadeblack', 'slide': 'slideleft', 'wipe': 'wipeleft'}

#: Sans vidéo pour le dire : la cadence, et le plus grand côté d'un cadre pris à une photo.
_RATE = 30.0
_LONG_SIDE = 1920
_SOUND_RATE = 48000
#: Une transition plus courte ne se voit pas ; elle devient une coupe franche.
_SHORTEST_S = 0.05
_TIMEOUT_S = 4 * 3600
#: Chaque plan, chaque plage gardée ouvre son fichier, tous ensemble : la mémoire suit leur nombre, et la taille du
#: cadre (mesuré en 1920x1080, avec un fondu : 60 Mo chacun). Le nombre permis en 1920x1080 ; quatre fois moins en 4K.
MOST_PIECES = 150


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


def frames_in(seconds: float, rate: float) -> int:
    """Le nombre d'images d'une durée, une au moins — pure."""
    return max(1, round(float(seconds) * rate))


def transition_frames(lengths, wanted: float, rate: float) -> list:
    """La durée, en images, de chaque transition d'un plan au suivant (`lengths` : celles des plans) — pure : jamais plus de la
    moitié du plus court des deux, sinon deux transitions d'un même plan se chevaucheraient."""
    asked = float(wanted or 0) * rate
    found = [int(min(round(asked), a // 2, b // 2)) for a, b in zip(lengths, lengths[1:])]
    return [n if n / rate >= _SHORTEST_S else 0 for n in found]


def montage_graph(shots, frame: tuple, *, fit: str = 'contain', rate: float = _RATE, transition: str = '',
                  seconds: float = 0.0, sound: bool = True) -> tuple:
    """Les arguments ffmpeg du montage, entrées comprises, et sa durée — pure. `shots` : `[{path, still, seconds, kept, sound}]`,
    dans l'ordre ; `kept` = les plages d'une vidéo qu'on garde, dans l'ordre."""
    from wama.common.utils.media_cut import SILENT_START, range_input
    width, height = frame
    if fit == 'cover':
        framed = f'scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}'
    else:
        framed = f'scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2'
    same = f'{framed},setsar=1,fps=fps={rate:g}:start_time=0,format=yuv420p,settb=AVTB'
    heard = f'aresample={_SOUND_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo'
    inputs, chains, lengths, rank = [], [], [], 0
    for index, shot in enumerate(shots):
        length = float(shot['seconds'])
        pieces = [(0.0, length)] if shot['still'] else shot['kept']
        joined, count = '', 0
        for part, (low, high) in enumerate(pieces):
            if shot['still']:
                inputs += ['-threads', '1', '-loop', '1', '-framerate', f'{rate:g}', '-t', f'{length:.3f}', '-i', shot['path']]
                opened = 0.0
            else:
                opening, opened = range_input(shot['path'], low, high, 2)
                inputs += opening
            span = f'start={low - opened:.6f}:end={high - opened:.6f}'
            # Le plus court des deux est prolongé jusqu'à cette durée : la dernière image tenue, du silence.
            frames, begun = frames_in(high - low, rate), f'{low - opened:.6f}/TB'
            chains.append(f'[{rank}:v:0]trim={span},setpts=PTS-{begun},{same},tpad=stop=-1:stop_mode=clone,'
                          f'trim=end_frame={frames}[v{index}_{part}]')
            joined, count = joined + f'[v{index}_{part}]', count + frames
            if sound:
                if shot['sound']:                  # lu à part : ensemble, les images attendent en mémoire le son du plan suivant
                    inputs, rank = [*inputs, '-vn', *opening], rank + 1
                source = (f'[{rank}:a:0]atrim={span},asetpts=PTS-{begun},{SILENT_START},{heard},apad' if shot['sound']
                          else f'anullsrc=r={_SOUND_RATE}:cl=stereo,{heard}')
                chains.append(f'{source},atrim=duration={frames / rate:.6f}[a{index}_{part}]')
                joined += f'[a{index}_{part}]'
            rank += 1
        chains.append(f'{joined}concat=n={len(pieces)}:v=1:a={int(sound)}[v{index}]' + (f'[a{index}]' if sound else ''))
        lengths.append(count)
    crossed = [n / rate for n in transition_frames(lengths, seconds if transition in TRANSITIONS else 0.0, rate)]
    video, audio, total = 'v0', 'a0', lengths[0] / rate
    for index, wait in enumerate(crossed, 1):
        seen, listened = f'mv{index}', f'ma{index}'
        if wait:
            # `xfade` veut deux plans à la même base de temps ; `concat` en rend une autre.
            chains.append(f'[{video}]settb=AVTB[{seen}a];[v{index}]settb=AVTB[{seen}b];'
                          f'[{seen}a][{seen}b]xfade=transition={TRANSITIONS[transition]}:duration={wait:.6f}:offset={max(0.0, total - wait - .5 / rate):.6f}[{seen}]')
            if sound:
                chains.append(f'[{audio}][a{index}]acrossfade=d={wait:.6f}[{listened}]')
        elif sound:
            chains.append(f'[{video}][{audio}][v{index}][a{index}]concat=n=2:v=1:a=1[{seen}][{listened}]')
        else:
            chains.append(f'[{video}][v{index}]concat=n=2:v=1:a=0[{seen}]')
        video, audio, total = seen, listened, total + lengths[index] / rate - wait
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


def _shots_of(item, ctx) -> list:
    """Les plans de la card, dans son ordre ; un fichier posé deux fois fait deux plans. Lève `ValueError` avec la raison à montrer."""
    from wama.common.app_registry import category_of_path
    from wama.common.utils.intervals import total_length
    from wama.common.utils.media_probe import probe_video, stream_layout
    from wama.common.utils.port_fields import ranked_files
    shots, first = [], {}
    for port, rank, value in ranked_files(item):
        path = value.path
        name, nature = os.path.basename(str(value.name)), category_of_path(path)
        if nature == 'image':
            shots.append({'path': path, 'name': name, 'still': True, 'sound': False, 'kept': []})
            continue
        layout = {stream[0] for stream in stream_layout(path)}
        if nature != 'video' or 'v:0' not in layout:
            raise ValueError(f'« {name} » : ni image ni vidéo lisible, le montage ne peut pas la prendre.')
        # Un fichier posé deux fois n'a qu'une piste sur la card : ce qui y est masqué l'est partout.
        kept = ctx.kept_ranges(port, first.setdefault((port, value.name), rank))
        length = total_length(kept) if kept else float(probe_video(path).get('duration') or 0)
        if length <= 0:
            raise ValueError(f'« {name} » : sa durée est illisible. La passer d\'abord par le Converter ou le Recorder.')
        shots.append({'path': path, 'name': name, 'still': False, 'sound': 'a:0' in layout, 'seconds': length,
                      'kept': kept or [[0.0, length]]})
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
        shots, fit = _shots_of(item, ctx), told['fit'] or 'contain'
        name = user_file_name(own_name(item) or (Path(shots[0]['name']).stem if len(shots) == 1 else 'montage'))
        with tempfile.TemporaryDirectory(prefix='wama_montage_') as folder:
            first = shots[0]
            size = _upright(first['path']).size if first['still'] else _seen_size(first['path'], folder)
            frame = frame_of(told['frame'], size, first['still'] and len(shots) > 1)
            most = int(MOST_PIECES * min(1.0, 1920 * 1080 / (frame[0] * frame[1])))
            if (pieces := sum(len(shot['kept']) or 1 for shot in shots)) > most:
                raise ValueError(f'{pieces} plans et plages gardées : un montage en {frame[0]}×{frame[1]} en prend {most} au plus. En faire '
                                 'plusieurs, puis les monter ensemble.')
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
            ctx.progress(5)
            rel, path = ctx.output_place('mp4', source_name=f'{name}.mp4')
            try:
                run_ffmpeg([*arguments, '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p',
                            *(['-c:a', 'aac', '-b:a', '192k'] if sound else []), '-movflags', '+faststart', path], timeout=_TIMEOUT_S,
                           progress=lambda part: ctx.progress(5 + round(94 * part)), seconds=total)
            except (OSError, subprocess.SubprocessError) as exc:
                Path(path).unlink(missing_ok=True)
                raise ValueError(f"Le montage a échoué ({(getattr(exc, 'stderr', '') or str(exc)).strip()[-200:]}).") from exc
            except BaseException:                          # arrêté, ou remplacé par un autre lancement
                Path(path).unlink(missing_ok=True)
                raise
        return {'fields': {output: rel}, 'output_ref': rel}
    return step
