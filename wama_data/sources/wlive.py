"""
Capacité d'import : le journal d'une acquisition en direct (`.wlive`, `core/live_log.py`).

La card d'une prise l'assemble en `.wdat` ; ce lecteur le rend aussi lisible seul — la copie qu'un poste a gardée
quand le réseau manquait s'importe comme n'importe quel enregistrement.
"""
from __future__ import annotations

from array import array
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from ..containers import TIME_AXES
from ..core.live_log import EXTENSION, LiveLog, LogStream, read_log
from ..core.naming import SOURCE_TIME
from ..core.pulses import retime
from ..core.temporal import SignalMeta
from . import SourceInfo, SourceReader, StreamSpec, register_reader


def stream_spec(stream: LogStream, offset: float, name: str = '') -> StreamSpec:
    """Un flux du journal au contrat des lecteurs : ses instants tels que sa source les a donnés, `offset` à part."""
    # Une mesure qui s'appelle « time » n'est pas l'axe : l'écrivain ne garderait pas sa colonne. `source_time` est
    # celle des instants d'avant un recalage.
    names = []
    for column in stream.columns:
        wanted = f'{column}_value' if column.lower() in TIME_AXES or column.lower() == SOURCE_TIME else column
        free, rank = wanted, 2
        while free.lower() in {n.lower() for n in names}:          # SQLite ne distingue pas la casse
            free, rank = f'{wanted}_{rank}', rank + 1
        names.append(free)
    said = [] if stream.stamped == 'source' else ["daté à la réception : la source ne date pas ses données"]
    if stream.numbered is False:                   # `SignalMeta.losses` : ne pas savoir compter se dit
        said.append("la source ne numérote pas ses données : ce qu'elle a perdu avant le poste est inconnu")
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


_SLICE = 65536


def read_again(times, line, base):
    """Des instants du poste relus par `line` (`live_log.steady_line`), toujours à l'échelle du poste : `base`, l'écart du
    journal, s'y ajoute comme avant."""
    pairs, found = [{'time': here - base, 'other_time': there} for there, here in line], array('d')
    for first in range(0, len(times), _SLICE):       # par tranches : des heures à 1 kHz ne passent pas en liste
        found.extend(retime(times[first:first + _SLICE], pairs)['times'])
    return found


def corrected(spec: StreamSpec, line, base) -> StreamSpec:
    """Un flux dont le temps est relu ; celui de sa source reste, dans la colonne que `pulse_retime` emploie."""
    own, rows, told = spec.times, spec.rows, "dérive de l'horloge corrigée, instants d'origine dans « source_time »"
    return replace(spec, meta=replace(spec.meta, units={**spec.meta.units, SOURCE_TIME: 's'},
                                      comments=' ; '.join(filter(None, (spec.meta.comments, told)))),
                   times=read_again(own, line, base),
                   rows=lambda i, j: [{**row, SOURCE_TIME: t} for row, t in zip(rows(i, j), own[i:j])])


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
        start, line = starts_at(log) or 0.0, log.correction()
        base = log.offset()[0] if line else 0.0
        zero = read_again([start], line, base)[0] if line else start      # seul, un journal commence à zéro
        found = []
        for stream in log.streams:
            if stream.name in wanted:
                stamper = (timestampers or {}).get(stream.name)
                if stamper:                          # la personne a dit comment dater ce flux : son choix, seul
                    stream.times = [stamper.timestamp(t, i, t) for i, t in enumerate(stream.times)]
                if line and not stamper and len(stream.times) and not stream.other_clock:
                    found.append(corrected(stream_spec(stream, -zero), line, base))
                else:
                    found.append(stream_spec(stream, offset_of(log, stream, -start, start) if len(stream.times) else -start))
        return found


register_reader(LiveReader())
