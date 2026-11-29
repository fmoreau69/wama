"""LA COUPE D'UNE ENTRÉE — ce qu'un traitement garde d'un média que la card a coupé.

`WAMA_APP_GENERATION_ROUTE.md §10.7.14 ⑱` (marche ②fonc, 2026-11-29) : ce qu'une card MASQUE d'un
média sur la zone temporelle de son aperçu sort de son entrée. L'aperçu le saute (l'axe,
`wama-axis.js`) ; un traitement le reçoit en PLAGES : la coupe reste virtuelle jusqu'au bout, aucun
fichier n'est fabriqué. Un process qui la déclare (`ProcessSpec.cut_inputs`) lit les plages
gardées du port par `TaskContext.kept_ranges` (`card_kept` ici) et les passe à son moteur, qui
taille sa PROPRE commande — ffmpeg garde les plages dans l'encodage même qu'il fait déjà
(`cut_graph`) : un seul encodage, l'avancement suivi sur la durée gardée.

La coupe se LIT (`media_marks.card_cut` : les gestes de l'emploi du fichier, rejoués) ; rien ne se
range. Le fichier source n'est jamais modifié ; retirer les masques rend le média entier.

Ce module ne connaît ni app ni piste. (Jusqu'au soir du 2026-11-29 il FABRIQUAIT le fichier coupé,
que le moteur réencodait ensuite : deux encodages, un fichier de travail, une barre muette pendant
la fabrication — retiré à la demande de Fabien, `REMOVAL_LEDGER R258`.)
"""
from __future__ import annotations

import os
from typing import Iterable, List, Sequence


class CutRefused(ValueError):
    """Une coupe qui ne peut pas se recevoir — sa raison se DIT sur la card (le squelette en fait
    l'échec du process)."""


def cut_graph(kept: Iterable[Iterable[float]], *, video: bool, audio: bool,
              video_filters: Sequence[str] = (), audio_filters: Sequence[str] = ()) -> List[str]:
    """Les arguments ffmpeg qui gardent les plages `kept` (`[[début, fin], …]`, secondes de la
    source) bout à bout — pure. Chaque plage est taillée dans son flux (`trim` / `atrim`, début
    compris, fin exclue) et remise à zéro, puis les morceaux se suivent (`concat`) : l'image et le
    son d'une plage restent ensemble, quelle que soit la cadence de la source. Les filtres que le
    moteur poserait par `-vf` / `-af` (taille, rotation, normalisation…) suivent dans le MÊME
    graphe (`video_filters`, `audio_filters`) : ffmpeg refuse `-vf` à côté d'un graphe. Les sorties
    s'appellent `[v]` et `[a]`, et sont mappées."""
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
    joined_v = ('[cv]' if video_filters else '[v]') if video else ''
    joined_a = ('[ca]' if audio_filters else '[a]') if audio else ''
    chains.append(f'{joined}concat=n={len(kept)}:v={int(video)}:a={int(audio)}{joined_v}{joined_a}')
    if video and video_filters:
        chains.append(f"[cv]{','.join(video_filters)}[v]")
    if audio and audio_filters:
        chains.append(f"[ca]{','.join(audio_filters)}[a]")
    maps = (['-map', '[v]'] if video else []) + (['-map', '[a]'] if audio else [])
    return ['-filter_complex', ';'.join(chains), *maps]


def card_kept(card, port: str, rank: int = 0) -> dict:
    """Ce que la card GARDE de l'entrée du port `port` : `{'kept', 'duration', 'kept_duration'}` —
    les plages gardées (secondes de la source, dans son ordre), la durée de la source et celle de
    ce qui reste. {} quand la card n'en masque rien (le fichier se lit entier). Lève `CutRefused` :
    nature sans axe de temps, durée illisible, tout masqué."""
    from django.conf import settings

    from ..app_registry import category_of_path
    from ..catalog.marks import kept_ranges
    from .intervals import total_length
    from .media_marks import card_cut
    from .media_probe import probe_audio, probe_video, probe_video_format
    said = card_cut(card, port, rank)
    if not said.get('hidden'):
        return {}
    nature = category_of_path(said['rel'])
    if nature not in ('video', 'audio'):
        raise CutRefused(f"Une entrée « {nature or 'inconnue'} » ne se coupe pas dans le temps.")
    source = os.path.join(str(settings.MEDIA_ROOT), said['rel'])
    probe = probe_video if nature == 'video' and probe_video_format(source) else probe_audio
    duration = float(probe(source).get('duration') or 0)
    if duration <= 0:
        raise CutRefused("La durée de l'entrée est illisible : sa coupe ne peut pas se recevoir.")
    kept = kept_ranges(said['hidden'], duration)
    if not kept:
        raise CutRefused("Rien à garder : tout le fichier est masqué.")
    return {'kept': kept, 'duration': duration, 'kept_duration': total_length(kept)}
