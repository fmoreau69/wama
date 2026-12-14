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
from typing import Iterable, List, Optional, Sequence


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


def kept_shifts(kept: Iterable[Iterable[float]]) -> List[tuple]:
    """Chaque plage gardée avec son DÉCALAGE : `(début, fin, décalage)`, où `décalage` est ce qu'il
    faut retirer à un temps de la source pour le placer sur l'axe de ce qui est gardé (les plages
    mises bout à bout depuis 0) — pure."""
    shifts, elapsed = [], 0.0
    for low, high in kept:
        low, high = float(low), float(high)
        shifts.append((low, high, low - elapsed))
        elapsed += high - low
    return shifts


def kept_time(t: float, kept: Iterable[Iterable[float]]) -> Optional[float]:
    """Le temps `t` de la SOURCE placé sur l'axe de ce qui est gardé ; None quand `t` tombe dans
    une plage masquée (début de plage compris, fin exclue, comme `cut_graph`) — pure. Le geste
    d'un moteur qui lit la source entière et n'en RENDRA que les plages gardées (le rendu image
    par image : `video_render`)."""
    t = float(t)
    for low, high, shift in kept_shifts(kept):
        if low <= t < high:
            return t - shift
    return None


def source_time(t: float, kept: Iterable[Iterable[float]]) -> float:
    """Le temps `t` de l'axe de ce qui est gardé ramené sur l'axe de la SOURCE — pure. Le geste
    d'un moteur qui a lu les plages gardées bout à bout (`cut_graph`) et DATE ses résultats : ils
    se rangent sur l'axe de la source, celui de l'aperçu et des marques. Au-delà de la fin, la fin
    de la dernière plage."""
    t, shifts = float(t), kept_shifts(kept)
    for low, high, shift in shifts:
        if t < high - shift:
            return t + shift
    return shifts[-1][1] if shifts else t


def source_ranges(kept: Iterable[Iterable[float]], start: float,
                  end: Optional[float] = None) -> List[List[float]]:
    """Les plages de la SOURCE que couvre `[start, end]` de l'axe de ce qui est gardé (`end`
    None : jusqu'au bout) — pure. Une fenêtre (ou un tour de parole) qui enjambe une coupe donne
    deux plages, une de chaque côté. Le geste d'un moteur qui a lu les plages gardées bout à bout
    et range un INTERVALLE sur l'axe de la source."""
    start = float(start)
    out = []
    for low, high, shift in kept_shifts(kept):
        a = max(low, start + shift)
        b = high if end is None else min(high, float(end) + shift)
        if b > a:
            out.append([a, b])
    return out


def kept_spans(spans: Iterable[Iterable[float]], kept: Iterable[Iterable[float]]) -> List[List[float]]:
    """Des intervalles de la SOURCE (`[(début, fin)]`, les segments d'un résultat daté) placés sur
    l'axe de ce qui est gardé, rognés aux plages gardées — pure. Ce qui tombe dans une plage
    masquée disparaît ; un intervalle qui enjambe une coupe en donne deux."""
    shifts = kept_shifts(kept)
    out = []
    for begin, finish in spans:
        if begin is None or finish is None:
            continue
        for low, high, shift in shifts:
            a, b = max(low, float(begin)), min(high, float(finish))
            if b > a:
                out.append([a - shift, b - shift])
    return out


def kept_frames(capture, kept=None, step: int = 1):
    """Les images qu'un moteur ANALYSE d'une vidéo ouverte (`cv2.VideoCapture`) : `(rang, image)`,
    le rang étant celui de l'image DANS LA SOURCE (les détections s'y rangent). Une image sur
    `step` (la décimation) et, sous une coupe (`kept`, les plages gardées), seulement celles qui y
    tombent — sur le temps que le conteneur donne à l'image (`CAP_PROP_POS_MSEC`, comme le rendu
    `video_render`), son rang à la cadence moyenne à défaut. Les autres sont lues sans être
    décodées (`grab`)."""
    import cv2
    kept = [list(span) for span in kept or ()]
    step = max(1, int(step or 1))
    step_ms = 1000.0 / float(capture.get(cv2.CAP_PROP_FPS) or 25.0)
    index = 0
    while capture.grab():
        if not index % step:
            masked = False
            if kept:
                position = capture.get(cv2.CAP_PROP_POS_MSEC)
                at_ms = position if position or index == 0 else index * step_ms
                masked = kept_time(at_ms / 1000.0, kept) is None
            if not masked:
                ok, image = capture.retrieve()
                if not ok:
                    return
                yield index, image
        index += 1


def card_kept(card, port: str, rank: int = 0) -> dict:
    """Ce que la card GARDE de l'entrée du port `port` : `{'kept', 'duration', 'kept_duration'}` —
    les plages gardées (secondes de la source, dans l'ordre du MONTAGE : celui de la source, sauf
    quand une piste a été réordonnée — `catalog/marks.ordered_kept`), la durée de la source et
    celle de ce qui reste. {} quand la card n'en masque ni n'en réordonne rien (le fichier se lit
    entier). Lève `CutRefused` : nature sans axe de temps, durée illisible, tout masqué."""
    from ..app_registry import category_of_path
    from ..catalog.marks import kept_ranges, ordered_kept
    from ..services.light_inputs import read_path
    from .intervals import total_length
    from .media_marks import card_cut
    from .media_probe import probe_audio, probe_video, probe_video_format
    said = card_cut(card, port, rank)
    if not said.get('hidden') and not said.get('order'):
        return {}
    nature = category_of_path(said['rel'])
    if nature not in ('video', 'audio'):
        raise CutRefused(f"Une entrée « {nature or 'inconnue'} » ne se coupe pas dans le temps.")
    source = read_path(said['rel'])
    probe = probe_video if nature == 'video' and probe_video_format(source) else probe_audio
    duration = float(probe(source).get('duration') or 0)
    if duration <= 0:
        raise CutRefused("La durée de l'entrée est illisible : sa coupe ne peut pas se recevoir.")
    kept = ordered_kept(kept_ranges(said['hidden'], duration), said.get('order') or ())
    if not kept:
        raise CutRefused("Rien à garder : tout le fichier est masqué.")
    return {'kept': kept, 'duration': duration, 'kept_duration': total_length(kept)}
