"""
La JOINTURE de portions non contiguës d'un signal — cœur sans Django ni pandas, des listes de
flottants (comme `calculation.py`).

    La question (Fabien, 2026-12-20, `WAMA_DATA_WORLD §11.8bis` point 5) : « la jointure peut rendre
    un traitement complètement différent selon la jointure ; conserve-t-on l'intégrité des données ? »

Trois façons de joindre, trois fonctions — la méthode se DÉCLARE, elle n'est jamais implicite :

  • JUXTAPOSER (`take` seul) : les échantillons des segments, à leur temps d'ORIGINE. Le trou entre
    deux segments est une absence. Rien n'est perdu ni changé ; les calculs se font par segment
    (`calculation.per_segment`).
  • CONCATÉNER (`take` + `on_continuous_time`) : les mêmes échantillons sur un temps CONTINU, le
    temps d'origine gardé à côté. Aucune valeur ne change ; un calcul glissant voit désormais les
    deux côtés d'une jonction comme voisins.
  • RACCORDER (`blend_joints`) : les valeurs voisines d'une jonction CHANGENT pour effacer le saut.
    Les lignes touchées le disent, la colonne d'origine reste.

DEUX RÈGLES QUI NE SONT PAS DES DÉTAILS

  1. **Un échantillon n'est pris qu'UNE fois.** Deux segments qui se recouvrent, ou qui partagent une
     borne (une fin est INCLUSE en Data, `segmentation.states`), le donnent au premier — un doublon
     compterait deux fois la même mesure dans toute statistique. Ce que le recouvrement ôte à un
     segment est rendu (`trimmed`), jamais tu.
  2. **Le temps continu ne dépend que des SEGMENTS, jamais du signal.** Raccorder le dernier
     échantillon d'un segment au premier du suivant (au pas du signal) donnerait un temps différent
     à chaque cadence : deux flux du même enregistrement, concaténés sur les mêmes segments, ne
     seraient plus alignés entre eux.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .calculation import _croissants
from .values import missing

#: Comment effacer le saut d'une jonction.
JOINT_METHODS = ('blend', 'smooth', 'interpolate')
#: Leur nom, à côté du vocabulaire (comme `pulses.POLARITY_NAMES`).
JOINT_METHOD_NAMES = {
    'blend': 'Fondu (le saut réparti de part et d’autre)',
    'smooth': 'Lissage (moyenne glissante)',
    'interpolate': 'Interpolation (ligne droite)',
}


def pieces(segments: Sequence[Dict[str, Any]], *, spacing_s: float = 0.0) -> List[Dict[str, Any]]:
    """Les morceaux DISJOINTS des segments, dans l'ordre du temps.

    Chacun porte `rank` (le rang du segment dans la table reçue, à partir de 1), `name`, `start` et
    `end` (None : ouvert), `trimmed` (les secondes ôtées par un segment précédent qui le recouvre) et
    `at` : l'instant où il COMMENCE sur le temps continu, qui part de 0 et laisse `spacing_s` entre deux
    morceaux (`on_continuous_time` y lit un instant).

    Un segment entièrement recouvert par un précédent ne donne aucun morceau ; un segment sans début
    est refusé : on ne saurait pas ce qu'il prend.
    """
    if spacing_s < 0:
        raise ValueError("l'espace entre deux segments ne peut pas être négatif")
    for rank, segment in enumerate(segments, start=1):
        if missing(segment.get('start')):
            raise ValueError(f"le segment {rank} n'a pas de début")
    ordered = sorted(enumerate(segments, start=1), key=lambda pair: (pair[1]['start'], pair[0]))
    out: List[Dict[str, Any]] = []
    reached: Optional[float] = None       # jusqu'où les morceaux précédents ont pris
    clock = 0.0                           # où en est le temps continu
    for rank, segment in ordered:
        start = segment['start']
        end = None if missing(segment.get('end')) else segment['end']
        if end is not None and end < start:
            raise ValueError(f"le segment {rank} finit avant de commencer ({end} < {start})")
        begin = start if reached is None else max(start, reached)
        if reached is not None and end is not None and end <= reached and start < reached:
            continue
        name = segment.get('name')
        out.append({'rank': rank, 'name': '' if missing(name) else str(name), 'start': begin, 'end': end,
                    'trimmed': begin - start, 'at': clock})
        if end is None:
            break                         # ouvert : tout ce qui suit est à lui
        reached = end
        clock = clock + (end - begin) + spacing_s
    return out


def on_continuous_time(t: float, part: Dict[str, Any]) -> float:
    """L'instant `t` d'un morceau, lu sur le temps continu : où le morceau y commence, plus le temps
    écoulé depuis son début. ⚠ Dans CET ordre : ajouter un décalage déjà arrondi (`at - start`) faisait
    reculer le temps de 2e-15 s à une jonction sur quatre tirages (mesuré le 2026-12-26), et tout calcul
    glissant refuse un temps qui recule. Ainsi la fin d'un morceau est exactement le début du suivant."""
    return part['at'] + (t - part['start'])


def take(times: Sequence[float], parts: Sequence[Dict[str, Any]]) -> List[Tuple[int, int]]:
    """Les plages d'indices `(premier, dernier exclu)` des échantillons de chaque morceau — bornes
    incluses, un échantillon partagé par deux morceaux restant au premier."""
    _croissants(times)
    ts = list(times)
    out, taken = [], 0
    for part in parts:
        lo = max(taken, bisect_left(ts, part['start']))
        hi = max(lo, len(ts) if part['end'] is None else bisect_right(ts, part['end']))
        out.append((lo, hi))
        taken = hi
    return out


def blend_joints(times: Sequence[float], values: Sequence[Any], origins: Sequence[Any], window_s: float,
                 method: str = 'blend') -> Tuple[List[Any], List[bool], List[Dict[str, Any]]]:
    """Efface le saut de chaque JONCTION — là où `origins` (le segment d'origine de chaque ligne)
    change — sur `window_s` secondes, la moitié de chaque côté.

      blend        le saut est réparti : de part et d'autre, l'écart est ramené au milieu et décroît
                   en ligne droite jusqu'au bord de la fenêtre. La forme locale du signal reste ;
      smooth       chaque valeur devient la moyenne de ce qui l'entoure, sur une demi-fenêtre ;
      interpolate  une ligne droite d'un bord de la fenêtre à l'autre : la forme locale est perdue.

    La fenêtre ne dépasse jamais les deux segments qu'elle raccorde : dans un segment plus court
    qu'une demi-fenêtre, elle s'arrête au milieu quand une autre jonction attend de l'autre côté.
    Une valeur absente reste absente. Rend `(valeurs, touchées, jonctions)` — `touchées` : les
    lignes dont la valeur a CHANGÉ ; `jonctions` : l'instant, le saut d'origine, le nombre de lignes
    changées. Une jonction dont un côté n'a aucune valeur est rendue avec un saut None, sans y toucher.
    """
    if method not in JOINT_METHODS:
        raise ValueError(f"raccord inconnu : {method!r} (admis : {', '.join(JOINT_METHODS)})")
    if window_s <= 0:
        raise ValueError("la fenêtre de raccord doit être une durée strictement positive (en secondes)")
    if not len(times) == len(values) == len(origins):
        raise ValueError("temps, valeurs et segments d'origine de longueurs différentes")
    _croissants(times)
    ts, source = list(times), list(values)
    out, touched, joints = list(source), [False] * len(source), []
    cuts = [i for i in range(1, len(ts)) if origins[i] != origins[i - 1]]
    bounds = [0] + cuts + [len(ts)]
    half = window_s / 2.0
    for k, cut in enumerate(cuts):
        first, last = bounds[k], bounds[k + 2]          # les deux segments que la jonction relie
        left_t, right_t = ts[cut - 1], ts[cut]
        left_span = min(half, (left_t - ts[first]) / (2.0 if k else 1.0))
        right_span = min(half, (ts[last - 1] - right_t) / (2.0 if k + 2 < len(bounds) - 1 else 1.0))
        lo = max(first, bisect_left(ts, left_t - left_span))
        hi = min(last, bisect_right(ts, right_t + right_span))
        left = [i for i in range(lo, cut) if not missing(source[i])]
        right = [i for i in range(cut, hi) if not missing(source[i])]
        joint = {'time': right_t, 'jump': None, 'changed': 0}
        joints.append(joint)
        if not left or not right:
            continue
        a, b = left[-1], right[0]
        jump = source[b] - source[a]
        joint['jump'] = jump
        for i in left + right:
            if method == 'blend':
                span, away, side = ((left_span, ts[a] - ts[i], 0.5) if i < cut
                                    else (right_span, ts[i] - ts[b], -0.5))
                weight = 1.0 - away / span if span > 0 else 1.0
                value = source[i] + side * jump * max(0.0, weight)
            elif method == 'smooth':
                span = range(max(first, bisect_left(ts, ts[i] - half / 2.0)),
                             min(last, bisect_right(ts, ts[i] + half / 2.0)))
                near = [source[j] for j in span if not missing(source[j])]
                value = sum(near) / len(near)
            else:
                start, end = left[0], right[-1]
                width = ts[end] - ts[start]
                share = (ts[i] - ts[start]) / width if width > 0 else 0.5
                value = source[start] + (source[end] - source[start]) * share
            if value != source[i]:
                out[i], touched[i] = value, True
                joint['changed'] += 1
    return out, touched, joints
