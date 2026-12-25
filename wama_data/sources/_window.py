"""
La FENÊTRE d'un flux, lue pour être TRACÉE (2026-12-25, `WAMA_DATA_WORLD §8.4`).

Deux formes, et c'est la donnée qui décide : si la fenêtre tient dans la résolution demandée, ses
échantillons RÉELS ; sinon, par tranche, le minimum et le maximum RÉELS (une pointe d'un seul
échantillon reste visible). Jamais une valeur calculée entre deux échantillons.

POURQUOI UNE LECTURE À PART du référentiel (`load`). Le référentiel charge tous les instants d'un flux :
mesuré sur une base réelle de 1,3 Go, 2,6 s pour les deux millions d'instants d'un signal, à chaque
requête. Une base SQL répond à la même question sans les rendre (0,07 s pour 30 s de signal). Un
lecteur DÉCLARE donc s'il sait lire une fenêtre (`SourceReader.window`) ; celui qui a tout en mémoire
passe par `signal_window`.

Le nom commence par `_` : la découverte des lecteurs prend tout autre module du paquet pour un format.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ..core.naming import TIME_AXES
from ..core.temporal import Signal


@dataclass
class StreamWindow:
    """Ce qu'un lecteur rend d'une fenêtre, en temps de SESSION (décalage du flux compris)."""

    stream: str
    #: Étendue du flux ENTIER — ce qui borne un zoom. `None` : le flux est vide.
    span: Optional[Tuple[float, float]] = None
    times: List[float] = field(default_factory=list)
    #: `{colonne: valeurs}` quand `raw`, sinon `{colonne: (minimums, maximums)}`, une valeur par tranche.
    columns: Dict[str, Any] = field(default_factory=dict)
    raw: bool = True
    #: Colonnes demandées qui ne sont pas des nombres : dites, jamais tracées.
    not_drawn: List[str] = field(default_factory=list)
    units: Dict[str, str] = field(default_factory=dict)
    #: Échantillons par seconde MESURÉS dans la fenêtre ; 0 si elle n'en a pas deux.
    cadence: float = 0.0


def session_bounds(span, t0: Optional[float], t1: Optional[float], offset: float) -> Tuple[float, float]:
    """Les bornes demandées (temps de session), ramenées au temps du flux ; omises, son étendue."""
    low = span[0] if t0 is None else t0 - offset
    high = span[1] if t1 is None else t1 - offset
    if high < low:
        raise ValueError(f"fenêtre inversée : de {low + offset} à {high + offset}")
    return low, high


def wanted_columns(present: Sequence[str], asked: Optional[Iterable[str]], stream: str) -> List[str]:
    """Les colonnes de mesure à lire : celles demandées, sinon toutes hors axe de temps."""
    measures = [name for name in present if name.lower() not in TIME_AXES]
    if not asked:
        return measures
    asked = list(asked)
    unknown = [name for name in asked if name not in measures]
    if unknown:
        raise ValueError(f"« {stream} » n'a pas de colonne {', '.join(unknown)} "
                         f"(présentes : {', '.join(measures) or '—'})")
    return asked


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _drawable(values: Iterable[Any]) -> Optional[list]:
    """La colonne en nombres finis (un trou reste `None`), ou `None` si elle porte autre chose."""
    out = []
    for value in values:
        if value is None:
            out.append(None)
        elif _is_number(value):
            out.append(value if math.isfinite(value) else None)
        else:
            return None
    return out


def raw_window(window: StreamWindow, names: Sequence[str], times: Sequence[float],
               rows: Sequence[Sequence[Any]], offset: float) -> StreamWindow:
    """Remplit `window` des échantillons lus : `rows[i]` porte les valeurs de `names` à `times[i]`."""
    window.raw = True
    window.times = [t + offset for t in times]
    for position, name in enumerate(names):
        values = _drawable(row[position] for row in rows)
        if values is None:
            window.not_drawn.append(name)
        else:
            window.columns[name] = values
    if len(times) > 1 and times[-1] > times[0]:
        window.cadence = (len(times) - 1) / (times[-1] - times[0])
    return window


def band_window(window: StreamWindow, names: Sequence[str], low: float, high: float, buckets: int,
                groups: Dict[int, Dict[str, Tuple[Any, Any]]], count: int, offset: float) -> StreamWindow:
    """Remplit `window` des tranches : `groups[n° de tranche][colonne] = (minimum, maximum)`. Une tranche
    sans échantillon reste un TROU : elle est posée, vide."""
    window.raw = False
    step = (high - low) / buckets
    window.times = [low + (n + 0.5) * step + offset for n in range(buckets)]
    hole = (None, None)
    for name in names:
        pairs = [groups.get(n, {}).get(name) or hole for n in range(buckets)]
        lows, highs = _drawable(p[0] for p in pairs), _drawable(p[1] for p in pairs)
        if lows is None or highs is None:
            window.not_drawn.append(name)
        else:
            window.columns[name] = (lows, highs)
    window.cadence = count / (high - low)
    return window


def signal_window(signal: Signal, offset: float, t0: Optional[float], t1: Optional[float],
                  buckets: int, columns: Optional[Iterable[str]] = None) -> StreamWindow:
    """La fenêtre d'un flux déjà en MÉMOIRE — pour un lecteur dont le fichier se lit d'un bloc."""
    name = signal.meta.name
    window = StreamWindow(stream=name, units=dict(signal.meta.units))
    if not signal.span:
        return window
    window.span = (signal.span[0] + offset, signal.span[1] + offset)
    low, high = session_bounds(signal.span, t0, t1, offset)
    first = signal.rows(0, 1) or [{}]
    names = wanted_columns(list(first[0]), columns, name)
    i0, i1 = signal.range_indices(low, high)
    if i1 - i0 <= buckets:
        # Un échantillon de plus de chaque côté : la courbe ne s'arrête pas avant les bords.
        i0, i1 = max(0, i0 - 1), min(len(signal), i1 + 1)
        rows = [[row.get(n) for n in names] for row in signal.rows(i0, i1) or []]
        return raw_window(window, names, [signal.time_at(i) for i in range(i0, i1)], rows, offset)
    groups: Dict[int, Dict[str, Tuple[Any, Any]]] = {}
    text = [n for n in names if any(isinstance(row.get(n), str) for row in signal.rows(i0, i1) or [])]
    for column in names:
        if column in text:
            continue
        # La dernière tranche de `decimate_values` exclut sa borne : l'échantillon du bord y entre ici.
        for b in signal.decimate_values(low, math.nextafter(high, math.inf), buckets, column):
            groups.setdefault(b['bucket'], {})[column] = (b['min'], b['max'])
    band_window(window, [n for n in names if n not in text], low, high, buckets, groups, i1 - i0, offset)
    window.not_drawn.extend(text)
    return window
