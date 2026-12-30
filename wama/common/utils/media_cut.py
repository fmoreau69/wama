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


#: Ce qu'une entrée s'ouvre AVANT sa plage. Un décodeur de son (AAC) reconstruit un échantillon
#: avec le bloc qui le précède : ouverte pile au début de la plage, elle en perdait les premiers
#: échantillons (mesuré le 2026-12-14 : jusqu'à 0,08 d'écart sur les 512 premiers). Une seconde
#: rend le son du décodage continu (1 s et 3 s mesurées identiques) ; l'image, elle, repart
#: toujours de l'image clé qui précède.
PREROLL_S = 1.0

#: Les fils de décodage qu'ffmpeg donne seul à UNE entrée (`MAX_AUTO_THREADS` de libavcodec) —
#: partagés entre les entrées d'une coupe, deux au moins chacune. Mesuré le 2026-12-14 (1080p,
#: 60 s, image clé toutes les 10 s) : 60 plages à un fil, 1,1 Go et 36 s ; à deux fils (le réglage
#: retenu), 1,6 Go et 26 s (l'ancien flux unique : 4,9 Go et 9 s).
_DECODER_THREADS = min(16, os.cpu_count() or 1)
_MIN_THREADS = 2
#: Un son qui commence après l'instant zéro de sa plage : le silence qui manque devant est écrit. Laissé en trou entre deux instants, il
#: disparaît chez qui COMPTE les échantillons (un son décodé brut, le changement de vitesse, un fondu) et tout ce qui suit part en avance.
SILENT_START = 'aresample=async=1:first_pts=0'


def range_input(source: str, low: float, high: Optional[float] = None,
                threads: Optional[int] = None) -> tuple:
    """L'ENTRÉE ffmpeg qui lit `[low, high]` de `source` (secondes ; `high` None : jusqu'à la fin)
    — pure : `(arguments, ouverture)`. L'entrée s'ouvre `PREROLL_S` avant la plage (`-ss` avant
    `-i` : ffmpeg y saute, puis décode ; aucun saut au début du fichier) et se lit jusqu'à sa fin
    (`-t`) ; `ouverture` est l'instant du fichier où elle s'ouvre — ce que décode l'entrée commence
    là, d'où le `trim`/`atrim` qui taille la plage à `low - ouverture`. La règle d'ouverture de
    toute lecture d'une plage : la coupe (`cut_graph`) et la fenêtre
    (`audio_decode.decode_window`, revérification du 2026-12-14)."""
    low = float(low)
    opened = max(0.0, low - PREROLL_S)
    args = ['-threads', str(threads)] if threads is not None else []
    # Ouverte au début du fichier : aucun saut — `-ss 0` change à lui seul le début d'un son AAC
    # (mesuré : 576 échantillons différents de la lecture sans saut).
    if opened > 0:
        args += ['-ss', f'{opened:.6f}']
    if high is not None:
        args += ['-t', f'{float(high) - opened:.6f}']
    return [*args, '-i', source], opened


def cut_graph(source: str, kept: Iterable[Iterable[float]], *, video: bool, audio: bool,
              video_filters: Sequence[str] = (), audio_filters: Sequence[str] = ()) -> List[str]:
    """Les arguments ffmpeg — ENTRÉES comprises — qui gardent les plages `kept` (`[[début, fin],
    …]`, secondes de la source `source`) bout à bout, dans l'ordre reçu — pure. Ils remplacent le
    `-i <source>` du moteur : une entrée par plage, ouverte un peu avant elle (`PREROLL_S`, `-ss`
    avant `-i` : ffmpeg y saute, puis décode) et lue jusqu'à sa fin (`-t`) ; la plage y est taillée
    (`trim` / `atrim`, début compris, fin exclue) et remise à zéro, puis les morceaux se suivent
    (`concat`) : l'image et le son d'une plage restent ensemble, quelle que soit la cadence. Gardés
    tous deux, ils reculent du MÊME temps, celui de la plage : ramené chacun à SON premier instant, un
    son qui commence après l'image dans le fichier (une prise assemblée, un export) partait en avance
    d'autant (mesuré le 2026-12-30 : 0,96 s) ; le silence qui le précède est écrit.

    Une entrée par plage, et non un flux taillé N fois (jusqu'au 2026-12-14) : ffmpeg gardait alors
    en mémoire vive les images décodées d'une plage tant que ce n'était pas son tour — toute la
    vidéo, à la limite. Mesuré (1080p, deux plages, la plus tardive d'abord) : 4,2 Go sur 60 s,
    13 Go sur 180 s ; une entrée par plage : 0,5 Go dans les deux cas. La mémoire suit désormais le
    NOMBRE de plages, ~20 Mo chacune (0,8 Go pour 20, 1,6 pour 60, 4,3 pour 200 — `ROUTE §10.7.14
    ⑳`), et non plus la durée. Le résultat est le même (mesuré : image et son MP3/WAV identiques à
    l'octet, son AAC à 2e-5 près). Le prix : chaque plage redécode depuis l'image clé qui la
    précède — plus lent pour des dizaines de plages d'une vidéo à images clés espacées. Les fils de
    décodage se partagent entre les entrées (`_DECODER_THREADS`, `_MIN_THREADS`).

    Les filtres que le moteur poserait par `-vf` / `-af` (taille, rotation, normalisation…) suivent
    dans le MÊME graphe (`video_filters`, `audio_filters`) : ffmpeg refuse `-vf` à côté d'un graphe.
    Les sorties s'appellent `[v]` et `[a]`, et sont mappées ; une entrée que le moteur ajoute
    ensuite (la palette d'un GIF) porte le numéro `len(kept)`."""
    kept = [[float(low), float(high)] for low, high in kept]
    if not kept or not (video or audio):
        raise CutRefused("Rien à garder : tout le fichier est masqué.")
    threads = max(_MIN_THREADS, _DECODER_THREADS // len(kept))
    inputs, chains, joined = [], [], ''
    for index, (low, high) in enumerate(kept):
        opening, opened = range_input(source, low, high, threads)
        inputs += opening
        span = f'start={low - opened:.6f}:end={high - opened:.6f}'
        begun = f'{low - opened:.6f}/TB' if video and audio else 'STARTPTS'
        if video:
            chains.append(f'[{index}:v:0]trim={span},setpts=PTS-{begun}[v{index}]')
            joined += f'[v{index}]'
        if audio:
            filled = f',{SILENT_START}' if video else ''
            chains.append(f'[{index}:a:0]atrim={span},asetpts=PTS-{begun}{filled}[a{index}]')
            joined += f'[a{index}]'
    joined_v = ('[cv]' if video_filters else '[v]') if video else ''
    joined_a = ('[ca]' if audio_filters else '[a]') if audio else ''
    chains.append(f'{joined}concat=n={len(kept)}:v={int(video)}:a={int(audio)}{joined_v}{joined_a}')
    if video and video_filters:
        chains.append(f"[cv]{','.join(video_filters)}[v]")
    if audio and audio_filters:
        chains.append(f"[ca]{','.join(audio_filters)}[a]")
    maps = (['-map', '[v]'] if video else []) + (['-map', '[a]'] if audio else [])
    return [*inputs, '-filter_complex', ';'.join(chains), *maps]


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

    def _pick(index):
        if index % step:
            return False
        if not kept:
            return True
        position = capture.get(cv2.CAP_PROP_POS_MSEC)
        at_ms = position if position or index == 0 else index * step_ms
        return kept_time(at_ms / 1000.0, kept) is not None

    for index, image, _choice in read_frames(capture, _pick):
        yield index, image


def read_frames(capture, pick, *, skip_unreadable: bool = False):
    """La LECTURE commune d'une vidéo ouverte (`cv2.VideoCapture`) dont un moteur n'analyse que
    certaines images : `(rang, image, choix)` pour chaque rang que `pick(rang)` choisit (une valeur
    vraie, rendue telle quelle) ; les autres sont lues sans être converties (`grab` sans `retrieve`).
    Celle de `kept_frames` (une décimation, une coupe) et des passes qui choisissent leurs images
    autrement — fenêtres de temps, zones de reprise (2026-12-24, Fabien : « à réutiliser, ne pas
    réinventer »). Une image choisie qui ne se décode pas ARRÊTE la lecture (comportement de
    `kept_frames`), ou est SAUTÉE sous `skip_unreadable` — la lecture qu'une passe écrivait à la
    main avant d'emprunter celle-ci (revérification du 2026-12-26 : une seule image illisible
    coupait sinon toute la caméra, en silence)."""
    index = 0
    while capture.grab():
        choice = pick(index)
        if choice:
            ok, image = capture.retrieve()
            if ok:
                yield index, image, choice
            elif not skip_unreadable:
                return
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
