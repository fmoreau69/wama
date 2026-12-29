"""
Capacité d'import : le journal d'une acquisition en direct (`.wlive`, `core/live_log.py`).

La card d'une prise l'assemble en `.wdat` ; ce lecteur le rend aussi lisible seul — la copie qu'un poste a gardée
quand le réseau manquait s'importe comme n'importe quel enregistrement.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from ..containers import TIME_AXES
from ..core.live_log import EXTENSION, LiveLog, LogStream, read_log
from ..core.temporal import SignalMeta
from . import SourceInfo, SourceReader, StreamSpec, register_reader


def stream_spec(stream: LogStream, offset: float, name: str = '') -> StreamSpec:
    """Un flux du journal au contrat des lecteurs : ses instants tels que sa source les a donnés, `offset` à part."""
    # Une mesure qui s'appelle « time » n'est pas l'axe : l'écrivain ne garderait pas sa colonne.
    names = []
    for column in stream.columns:
        wanted = f'{column}_value' if column.lower() in TIME_AXES else column
        free, rank = wanted, 2
        while free.lower() in {n.lower() for n in names}:          # SQLite ne distingue pas la casse
            free, rank = f'{wanted}_{rank}', rank + 1
        names.append(free)
    said = [] if stream.stamped == 'source' else ["daté à la réception : la source ne date pas ses données"]
    if stream.undated:
        said.append(f"{stream.undated} échantillon(s) sans instant, ou datés loin de la prise, écartés")
    meta = SignalMeta(name=name or stream.name, data_type=stream.type, fs=stream.rate, losses=stream.losses,
                      units={new: stream.units[old] for old, new in zip(stream.columns, names) if old in stream.units},
                      comments=' ; '.join(said))
    return StreamSpec(meta=meta, times=stream.times, offset=offset,
                      rows=lambda i, j: [dict(zip(names, values)) for values in stream.values(i, j)])


def starts_at(log: LiveLog) -> Optional[float]:
    """Le premier instant du journal, à l'horloge de son poste."""
    return min((stream.times[0] for stream in log.streams
                if len(stream.times) and (log.other_clock or not stream.other_clock)), default=None)


def offset_of(log: LiveLog, stream: LogStream, base: float, start: float) -> float:
    """Ce qu'on ajoute aux instants de ce flux : `base`, celui du journal ; un flux qu'une autre horloge date
    commence avec les autres (`start`), faute de savoir."""
    if stream.other_clock and not log.other_clock:
        return base + start - stream.times[0]
    return base


class LiveReader(SourceReader):
    format = 'wlive'
    extensions = (EXTENSION,)
    nature = 'dataset'
    description = "Journal d'une acquisition en direct, écrit au fil de l'eau (LSL, RTMaps, tout relais de WAMA)"

    def probe(self, path: Path) -> SourceInfo:
        log = read_log(path, samples=False)
        known, drift = log.offset(), log.drift()
        clock = "horloge jamais mesurée" if known is None else f"horloge mesurée {len(log.clock)} fois"
        if drift and abs(drift[0]) > drift[1]:
            clock += f", dérive de {1000 * drift[0]:.0f} ms"
        return SourceInfo(format=self.format, path=str(path), streams=[s.name for s in log.streams],
                          attributes={'software': log.software} if log.software else {},
                          data_types={s.name: s.type for s in log.streams},
                          columns={s.name: list(s.columns) for s in log.streams},
                          notes=f"{len(log.streams)} flux ; {clock}")

    def read(self, path: Path, streams: Optional[Iterable[str]] = None,
             timestampers: Optional[Dict[str, Any]] = None) -> List[StreamSpec]:
        log = read_log(path)
        wanted = {s.name for s in log.streams} if streams is None else set(streams)
        if missing := wanted - {s.name for s in log.streams}:
            raise ValueError(f"{', '.join(sorted(missing))} : aucun flux de ce nom dans ce journal")
        start = starts_at(log) or 0.0                # seul, un journal commence à zéro
        found = []
        for stream in log.streams:
            if stream.name in wanted:
                if stamper := (timestampers or {}).get(stream.name):
                    stream.times = [stamper.timestamp(t, i, t) for i, t in enumerate(stream.times)]
                found.append(stream_spec(stream, offset_of(log, stream, -start, start) if len(stream.times) else -start))
        return found


register_reader(LiveReader())
