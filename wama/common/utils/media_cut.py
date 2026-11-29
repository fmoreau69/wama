"""LA COUPE MATÉRIALISÉE — l'entrée d'une card telle qu'elle l'a coupée, pour un traitement.

`WAMA_APP_GENERATION_ROUTE.md §10.7.14 ⑱` (marche ②fonc, 2026-11-29) : ce qu'une card MASQUE d'un
média sur la zone temporelle de son aperçu sort de son entrée. L'aperçu le saute (l'axe,
`wama-axis.js`) ; un traitement le reçoit par cette étape COMMUNE, écrite une fois : elle fabrique
le fichier que la card emploie réellement — les plages gardées, bout à bout, dans l'ordre de la
source — et le rend à la glu qui le demande (`TaskContext.input_path`, pour un process qui déclare
`ProcessSpec.cut_inputs`). Le fichier source n'est jamais modifié ; retirer les masques rend le
média entier.

La coupe se LIT (`media_marks.card_cut` : les gestes de l'emploi du fichier, rejoués) ; rien ne se
range. Le fichier matérialisé est un fichier de TRAVAIL du lancement : écrit dans un dossier
temporaire, retiré par le squelette dès que le process a rendu — il ne s'accumule pas à côté des
médias, et une coupe changée ne laisse rien derrière elle.

Ce module ne connaît ni app ni piste. Une app dont le résultat se DATE sur l'axe de la source (une
transcription, des détections) ne passe pas par lui : ses marques ne tomberaient plus sous
l'aperçu — elle recevra les plages gardées elles-mêmes (reste nommé à la route).
"""
from __future__ import annotations

import os
from typing import Iterable, List, Optional

#: La recette ffmpeg d'une vidéo coupée : un fichier de TRAVAIL, que le traitement relit — H.264
#: sans perte visible (CRF 14), son sans perte (FLAC), en Matroska (tout codec, toute cadence).
VIDEO_CUT_ARGS = ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '14', '-c:a', 'flac',
                  '-f', 'matroska']
#: … et d'un audio coupé : FLAC, sans perte.
AUDIO_CUT_ARGS = ['-c:a', 'flac', '-f', 'flac']
#: L'extension du fichier matérialisé, par nature.
CUT_EXTENSIONS = {'video': '.mkv', 'audio': '.flac'}
#: Le préfixe du dossier temporaire d'une coupe matérialisée.
TEMP_PREFIX = 'wama_cut_'
#: Durée max de la fabrication (une vidéo de deux heures se réencode en entier).
TIMEOUT_S = 4 * 3600


class CutRefused(ValueError):
    """Une coupe qui ne peut pas se matérialiser — sa raison se DIT sur la card (le squelette en
    fait l'échec du process)."""


def cut_graph(kept: Iterable[Iterable[float]], *, video: bool, audio: bool) -> List[str]:
    """Les arguments ffmpeg qui gardent les plages `kept` (`[[début, fin], …]`, secondes de la
    source) bout à bout — pure. Chaque plage est taillée dans son flux (`trim` / `atrim`, début
    compris, fin exclue) et remise à zéro, puis les morceaux se suivent (`concat`) : l'image et le
    son d'une plage restent ensemble, quelle que soit la cadence de la source."""
    kept = [[float(low), float(high)] for low, high in kept]
    if not kept or not (video or audio):
        raise CutRefused("Rien à garder : tout le fichier est masqué.")
    chains, joined = [], ''
    for index, (low, high) in enumerate(kept):
        span = f'start={low:.6f}:end={high:.6f}'
        if video:
            chains.append(f'[0:v:0]trim={span},setpts=PTS-STARTPTS[v{index}]')
            joined += f'[v{index}]'
        if audio:
            chains.append(f'[0:a:0]atrim={span},asetpts=PTS-STARTPTS[a{index}]')
            joined += f'[a{index}]'
    outs = ('[v]' if video else '') + ('[a]' if audio else '')
    chains.append(f'{joined}concat=n={len(kept)}:v={int(video)}:a={int(audio)}{outs}')
    maps = (['-map', '[v]'] if video else []) + (['-map', '[a]'] if audio else [])
    return ['-filter_complex', ';'.join(chains), *maps]


def _streams(source: str, nature: str) -> tuple:
    """`(a une image, a un son, durée)` du fichier, par les sondes communes (`media_probe`). Un
    audio ne garde que son son (la pochette d'un MP3 est un flux d'image)."""
    from .media_probe import probe_audio, probe_audio_format, probe_video, probe_video_format
    has_audio = bool(probe_audio_format(source))
    if nature == 'audio':
        return False, has_audio, float(probe_audio(source).get('duration') or 0)
    has_video = bool(probe_video_format(source))
    duration = float((probe_video(source) if has_video else probe_audio(source)).get('duration') or 0)
    return has_video, has_audio, duration


def materialize(source: str, hidden: Iterable[Iterable[float]], *, nature: str,
                folder: Optional[str] = None, timeout: int = TIMEOUT_S) -> dict:
    """Fabrique le fichier `source` SANS ses plages `hidden` (`[[début, fin], …]`, triées) :
    `{'path', 'kept', 'duration', 'kept_duration'}` — le chemin du fichier écrit (dans `folder`,
    sinon un dossier temporaire neuf, à retirer par l'appelant : `release`), les plages gardées,
    la durée de la source et celle de ce qui reste. `nature` : `video` ou `audio`
    (`app_registry.category_of_path`). Lève `CutRefused` : nature sans axe de temps, durée
    illisible, tout masqué, ou ffmpeg en échec."""
    import tempfile

    from ..catalog.marks import kept_ranges
    from .intervals import total_length
    from .video_compat import _transcode
    if nature not in CUT_EXTENSIONS:
        raise CutRefused(f"Une entrée « {nature or 'inconnue'} » ne se coupe pas dans le temps.")
    has_video, has_audio, duration = _streams(source, nature)
    if duration <= 0:
        raise CutRefused("La durée de l'entrée est illisible : sa coupe ne peut pas se préparer.")
    kept = kept_ranges(hidden, duration)
    recipe = cut_graph(kept, video=has_video, audio=has_audio) + (
        VIDEO_CUT_ARGS if has_video else AUDIO_CUT_ARGS)
    folder = folder or tempfile.mkdtemp(prefix=TEMP_PREFIX)
    stem = os.path.splitext(os.path.basename(source))[0]
    target = os.path.join(folder, f"{stem}.cut{CUT_EXTENSIONS['video' if has_video else 'audio']}")
    if not _transcode(source, target, recipe, timeout=timeout):
        raise CutRefused("La coupe de l'entrée n'a pas pu se préparer (ffmpeg en échec).")
    return {'path': target, 'kept': kept, 'duration': duration, 'kept_duration': total_length(kept)}


def cut_input(card, port: str, rank: int = 0) -> dict:
    """L'entrée du port `port` de la card, MATÉRIALISÉE telle qu'elle l'a coupée (`materialize`),
    ou {} quand la card n'en masque rien (le fichier se lit tel quel). Lève `CutRefused`."""
    from django.conf import settings

    from ..app_registry import category_of_path
    from .media_marks import card_cut
    said = card_cut(card, port, rank)
    if not said.get('hidden'):
        return {}
    source = os.path.join(str(settings.MEDIA_ROOT), said['rel'])
    return materialize(source, said['hidden'], nature=category_of_path(said['rel']))


def release(path: str) -> None:
    """Retire un fichier matérialisé AVEC le dossier temporaire que `materialize` lui a créé —
    reconnu à son préfixe : un fichier rangé ailleurs (un dossier donné par l'appelant, un
    original) n'est jamais touché. Ne lève jamais."""
    import shutil
    try:
        folder = os.path.dirname(os.path.abspath(path))
        if os.path.basename(folder).startswith(TEMP_PREFIX):
            shutil.rmtree(folder, ignore_errors=True)
    except Exception:
        pass
