"""
Capacité d'import : un enregistrement `.xdf` (LSL, son « LabRecorder ») — 2026-12-30, accord de Fabien (`ROADMAP §32.8`).

Le fichier porte, pour chaque flux, les instants de l'ordinateur qui l'émet et l'écart mesuré entre son horloge et celle de
l'enregistreur. Les deux se gardent séparés, comme dans le journal d'une prise (`wlive.py`) : l'instant n'est pas touché, l'écart
devient l'`offset` du flux. `pyxdf` sait aussi redresser les instants et lisser leur cadence ; on ne le lui demande PAS.
"""
from __future__ import annotations

from pathlib import Path
from statistics import median
from typing import Any, Dict, Iterable, List, Optional

from wama.common.catalog.data_types import DataType

from ..containers import TIME_AXES
from ..core.temporal import SignalMeta
from . import SourceInfo, SourceReader, StreamSpec, register_reader

_INFINITE = float('inf')


def _said(info: dict, key: str) -> str:
    """Un champ d'en-tête : `pyxdf` rend chacun dans une liste."""
    found = info.get(key) or ['']
    return str(found[0] if isinstance(found, list) else found or '').strip()


def _channels(info: dict) -> tuple:
    """`(noms, unités)` des voies : ceux que le flux déclare, sinon leur rang. Un nom d'axe de temps ou un doublon se distingue."""
    count, declared = int(_said(info, 'channel_count') or 0), []
    try:
        declared = info['desc'][0]['channels'][0]['channel'] or []
    except (KeyError, IndexError, TypeError):
        pass
    names, units = [], {}
    for i in range(count):
        one = declared[i] if i < len(declared) and isinstance(declared[i], dict) else {}
        wanted = _said(one, 'label') or ('value' if count == 1 else f'value_{i + 1}')
        wanted = f'{wanted}_value' if wanted.lower() in TIME_AXES else wanted
        free, rank = wanted, 2
        while free.lower() in {n.lower() for n in names}:          # SQLite ne distingue pas la casse
            free, rank = f'{wanted}_{rank}', rank + 1
        names.append(free)
        if _said(one, 'unit'):
            units[free] = _said(one, 'unit')
    return names, units


def _named(infos: List[dict]) -> List[str]:
    """Un nom par flux ; deux du même nom se distinguent, sinon le second effacerait le premier."""
    names = []
    for info in infos:
        wanted = _said(info, 'name') or 'flux'
        free, rank = wanted, 2
        while free in names:
            free, rank = f'{wanted} {rank}', rank + 1
        names.append(free)
    return names


def _type(info: dict) -> str:
    return DataType.EVENTS if _said(info, 'channel_format') == 'string' else DataType.TIMESERIES


class XdfReader(SourceReader):
    format = 'xdf'
    extensions = ('.xdf', '.xdfz')
    nature = 'dataset'
    description = "Enregistrement LSL (LabRecorder) : chaque flux aux instants de son ordinateur, l'écart des horloges à part"

    @staticmethod
    def _library():
        try:
            import pyxdf
        except ImportError:
            raise ValueError("La librairie « pyxdf » manque à WAMA : un administrateur l'installe (manage.py install_library pyxdf).") from None
        return pyxdf

    def probe(self, path: Path) -> SourceInfo:
        found = self._library().resolve_streams(str(path))
        infos = [{**one, 'desc': []} for one in found]
        names = [_said(i, 'name') or 'flux' for i in infos]
        names = _named(infos) if len(set(names)) < len(names) else names
        return SourceInfo(format=self.format, path=str(path), streams=names,
                          data_types={n: _type(i) for n, i in zip(names, infos)},
                          notes=f"{len(names)} flux, sur {len({_said(i, 'hostname') for i in infos})} ordinateur(s)")

    def read(self, path: Path, streams: Optional[Iterable[str]] = None,
             timestampers: Optional[Dict[str, Any]] = None) -> List[StreamSpec]:
        found, _header = self._library().load_xdf(str(path), synchronize_clocks=False, dejitter_timestamps=False, handle_clock_resets=False)
        names = _named([one['info'] for one in found])
        wanted = set(names) if streams is None else set(streams)
        if missing := wanted - set(names):
            raise ValueError(f"{', '.join(sorted(missing))} : aucun flux de ce nom dans ce fichier")
        # L'écart de CHAQUE ordinateur, une fois : la médiane de ce que l'enregistreur a mesuré pendant tout l'enregistrement.
        apart = [median(map(float, one.get('clock_values') or [0.0])) for one in found]
        starts = [float(one['time_stamps'][0]) + gap for one, gap in zip(found, apart) if len(one['time_stamps'])]
        zero = min(starts, default=0.0)
        return [self._spec(one, name, gap - zero, (timestampers or {}).get(name))
                for one, name, gap in zip(found, names, apart) if name in wanted]

    @staticmethod
    def _spec(one: dict, name: str, offset: float, stamper) -> StreamSpec:
        info, values, told = one['info'], one['time_series'], []
        columns, units = _channels(info)
        times = [float(t) for t in one['time_stamps']]
        if stamper:                                    # la personne a dit comment dater ce flux : son choix, seul
            times = [stamper.timestamp(t, i, t) for i, t in enumerate(times)]
        gaps = [float(v) for v in one.get('clock_values') or []]
        if not gaps:
            told.append("écart d'horloge jamais mesuré : ce flux est posé tel quel")
        elif max(gaps) - min(gaps) > 0.001:
            told.append(f"l'écart de son horloge a varié de {1000 * (max(gaps) - min(gaps)):.0f} ms pendant l'enregistrement")
        rate = float(_said(info, 'nominal_srate') or 0)

        def rows(i, j):
            return [dict(zip(columns, (v.item() if hasattr(v, 'item') else v for v in row))) for row in values[i:j]]
        meta = SignalMeta(name=name, data_type=_type(info), fs=rate if 0 < rate < _INFINITE else None, units=units, comments=' ; '.join(told))
        return StreamSpec(meta=meta, times=times, offset=offset, rows=rows)


register_reader(XdfReader())
