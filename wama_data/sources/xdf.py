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

from ..core.naming import data_columns, free_name
from ..core.temporal import SignalMeta
from . import SourceInfo, SourceReader, StreamSpec, register_reader

_INFINITE = float('inf')
#: Deux écarts plus éloignés, sur un même ordinateur : il a redémarré, son horloge n'est plus la même.
_SAME_CLOCK_S = 1.0


def _said(info: dict, key: str) -> str:
    """Un champ d'en-tête : `pyxdf` rend chacun dans une liste."""
    found = info.get(key) or ['']
    return str(found[0] if isinstance(found, list) else found or '').strip()


def _channels(info: dict) -> tuple:
    """`(noms, unités)` des voies : ceux que le flux déclare, sinon leur rang."""
    count, declared = int(_said(info, 'channel_count') or 0), []
    try:
        declared = info['desc'][0]['channels'][0]['channel'] or []
    except (KeyError, IndexError, TypeError):
        pass
    ways = [declared[i] if i < len(declared) and isinstance(declared[i], dict) else {} for i in range(count)]
    names = data_columns(_said(one, 'label') or ('value' if count == 1 else f'value_{i + 1}') for i, one in enumerate(ways))
    return names, {name: _said(one, 'unit') for name, one in zip(names, ways) if _said(one, 'unit')}


def _named(infos: List[dict]) -> List[str]:
    """Un nom par flux ; deux du même nom se distinguent, sinon le second effacerait le premier."""
    taken = set()
    return [free_name(_said(info, 'name') or 'flux', taken, ' ') for info in infos]


def _clocks(found: List[dict]) -> List[List[float]]:
    """Pour chaque flux, les écarts mesurés de l'horloge de SON ordinateur, tous flux réunis : un ordinateur n'a qu'une horloge.
    Un flux que l'enregistreur n'a pas eu le temps de mesurer prend ceux de ses voisins, et deux flux du même ordinateur
    reçoivent le même écart au lieu d'être déplacés l'un par rapport à l'autre."""
    own = [[float(v) for v in one.get('clock_values') or []] for one in found]
    hosts, groups = [_said(one['info'], 'hostname') or f'?{rank}' for rank, one in enumerate(found)], {}
    for host, values in zip(hosts, own):
        if values:
            same = next((g for g in groups.setdefault(host, []) if abs(median(g) - median(values)) <= _SAME_CLOCK_S), None)
            if same is None:
                groups[host].append(list(values))
            else:
                same.extend(values)

    def clock_of(host, values):
        held = groups.get(host, [])
        if values:
            return min(held, key=lambda g: abs(median(g) - median(values)))
        return held[0] if len(held) == 1 else []       # redémarré, et jamais mesuré : laquelle de ses horloges ?
    return [clock_of(host, values) for host, values in zip(hosts, own)]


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
        clocks = _clocks(found)
        apart = [median(values or [0.0]) for values in clocks]
        starts = [float(one['time_stamps'][0]) + gap for one, gap in zip(found, apart) if len(one['time_stamps'])]
        zero = min(starts, default=0.0)
        return [self._spec(one, name, gap - zero, gaps, (timestampers or {}).get(name))
                for one, name, gap, gaps in zip(found, names, apart, clocks) if name in wanted]

    @staticmethod
    def _spec(one: dict, name: str, offset: float, gaps: List[float], stamper) -> StreamSpec:
        info, values, told = one['info'], one['time_series'], []
        columns, units = _channels(info)
        times = [float(t) for t in one['time_stamps']]
        if stamper:                                    # la personne a dit comment dater ce flux : son choix, seul
            times = [stamper.timestamp(t, i, t) for i, t in enumerate(times)]
        if not gaps:
            told.append("écart de l'horloge de son ordinateur jamais mesuré : ce flux est posé tel quel, sa place est à vérifier")
        elif max(gaps) - min(gaps) > 0.001:
            told.append(f"l'écart de son horloge a varié de {1000 * (max(gaps) - min(gaps)):.0f} ms pendant l'enregistrement")
        rate = float(_said(info, 'nominal_srate') or 0)

        def rows(i, j):
            return [dict(zip(columns, (v.item() if hasattr(v, 'item') else v for v in row))) for row in values[i:j]]
        meta = SignalMeta(name=name, data_type=_type(info), fs=rate if 0 < rate < _INFINITE else None, units=units, comments=' ; '.join(told))
        return StreamSpec(meta=meta, times=times, offset=offset, rows=rows)


register_reader(XdfReader())
