"""
Le JOURNAL d'une acquisition en direct (`.wlive`, 2026-12-29, `ROADMAP §32.8`) — cœur sans Django.

Fabien, 2026-12-29 : *« Les données qui arrivent sont bufferisées et écrites dans le fichier. Si les données
n'arrivent plus elles ne sont plus écrites. Les timestamps appartiennent à la source d'acquisition […] et ne sont
pas inventés à la réception de la donnée. »*

Un fichier de texte auquel on n'ajoute qu'à la fin, une ligne par fait : coupé n'importe où, il se lit jusqu'à sa
dernière ligne entière. Le `.wdat` est une base, écrite d'un coup et complète (`containers.write`) ; elle ne se
remplit pas au fil d'un réseau. Le journal la précède, et la card le garde : le `.wdat` se refait depuis lui.

    {"wlive": 1, "software": "…"}                       la première ligne
    {"stream": {"name": "speed", "columns": [["value", "m/s"]], "rate": 100, "type": "timeseries",
                "stamped": "source"}}                   un flux ; son RANG est celui de sa déclaration
    {"clock": [t_poste, t_wama, erreur]}                une mesure : l'heure de WAMA quand le poste disait t_poste
    [0, 1287, 5321.402, [12.7]]                         flux, numéro d'ordre, instant, valeurs

UN JOURNAL = UNE HORLOGE : celle qui date ses échantillons. Deux postes font deux journaux. Les instants gardés
sont ceux de la source, jamais corrigés ; l'écart avec WAMA est une DONNÉE à côté (`clock`), mesurée pendant toute
la prise : c'est ce qui rend une dérive visible au lieu de la perdre. Une source qui ne date pas ses données est
datée par le poste qui les reçoit, et le dit (`stamped: reception`).
"""
from __future__ import annotations

import json
import math
from array import array
from bisect import bisect_left, bisect_right
from pathlib import Path
from typing import List, Optional, Tuple

EXTENSION = '.wlive'
VERSION = 1
#: Qui date les échantillons d'un flux.
STAMPED = ('source', 'reception')
#: Un échantillon daté plus loin que cela de toute mesure d'horloge n'est pas à l'horloge mesurée.
FAR_S = 86400.0
#: L'écart change-t-il d'un coup ? Plus que ses erreurs, une demi-seconde, et deux dix-millièmes du temps passé (un quartz dérive moins).
_JUMP_S, _DRIFT_AT_MOST = 0.5, 0.0002


def _real(value) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def line(fact) -> bytes:
    """Un fait du journal, prêt à être ajouté. Une valeur non finie s'écrit absente : le JSON n'a pas de `NaN`."""
    if isinstance(fact, list) and len(fact) == 4:
        fact = [*fact[:3], [None if isinstance(v, float) and not math.isfinite(v) else v for v in fact[3]]]
    return json.dumps(fact, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8') + b'\n'


class LogStream:
    """Un flux du journal : sa déclaration, ses instants, et OÙ se lit chaque ligne — les valeurs restent au fichier,
    relues par tranche : quatre heures à 1 kHz tiennent en 230 Mo au lieu de 3 Go."""

    def __init__(self, declared: dict, path: Path):
        self._path = path
        self.name = str(declared['name'])
        pairs = [(c, '') if isinstance(c, str) else (str(c[0]), str((c[1] if len(c) > 1 else '') or ''))
                 for c in declared.get('columns') or []]
        self.columns = [name for name, _unit in pairs]
        self.units = {name: unit for name, unit in pairs if unit}
        self.rate = _real(declared.get('rate')) or None
        self.type = str(declared.get('type') or 'timeseries')
        self.stamped = declared.get('stamped') if declared.get('stamped') in STAMPED else 'source'
        self.times, self._places = array('d'), array('q')
        self.undated = 0
        self._last, self._head, self._gaps, self._kept = None, None, [], 0
        #: Aucun de ses instants n'est à l'horloge mesurée : sa place est inconnue.
        self.other_clock = False

    def add(self, sequence, instant, values, place: int) -> None:
        if isinstance(sequence, int):
            self._count(sequence)
        instant = _real(instant)
        if instant is None or not isinstance(values, list):
            self.undated += 1                      # sans instant, un échantillon n'a pas de place : compté, dit
            return
        self.times.append(instant)
        self._places.append(place)

    def _count(self, sequence: int) -> None:
        """Un numéro sauté manque, jusqu'à ce qu'il arrive en retard. Un numéro déjà passé ouvre une seconde suite : la
        source a recommencé à compter, ou ce sont des copies — la première suite reprend alors où elle en était."""
        if self._last is None or sequence == self._last + 1:
            pass
        elif self._head is not None and sequence > self._head:       # des copies : ce qu'elles sautaient ne manque pas
            del self._gaps[self._kept:]
            if sequence > self._head + 1:
                self._gaps.append((self._head + 1, sequence - 1))
        elif sequence <= self._last:
            for rank in range(len(self._gaps) - 1, -1, -1):
                first, last = self._gaps[rank]
                if first <= sequence <= last:
                    self._gaps[rank:rank + 1] = [g for g in ((first, sequence - 1), (sequence + 1, last)) if g[0] <= g[1]]
                    return
            if self._head is None:
                self._head, self._kept = self._last, len(self._gaps)
        else:
            self._gaps.append((self._last + 1, sequence - 1))
        self._last = sequence
        if self._head is not None and sequence > self._head:
            self._head = None

    @property
    def losses(self) -> int:
        return sum(last - first + 1 for first, last in self._gaps)

    def keep(self, first: int, last: int) -> None:
        """Ne garde que les lignes `first` à `last` (exclue) ; les autres sont comptées sans instant."""
        self.undated += len(self.times) - (last - first)
        self.times, self._places = self.times[first:last], self._places[first:last]

    def in_order(self) -> None:
        """Les échantillons rangés par instant : un appareil peut livrer en retard ce qu'il a daté juste."""
        if any(b < a for a, b in zip(self.times, self.times[1:])):
            order = sorted(range(len(self.times)), key=self.times.__getitem__)
            self.times = array('d', (self.times[i] for i in order))
            self._places = array('q', (self._places[i] for i in order))

    def values(self, first: int, last: int) -> List[list]:
        """Les valeurs des lignes `first` à `last` (exclue), dans l'ordre des instants."""
        found = []
        with open(self._path, 'rb') as source:
            for place in self._places[first:last]:
                source.seek(place)
                found.append(json.loads(source.readline())[3])
        return found


class LiveLog:
    def __init__(self):
        self.software, self.streams = '', []
        #: `(t_poste, t_wama, erreur)`, dans l'ordre du poste.
        self.clock: List[Tuple[float, float, float]] = []
        self.unread = 0
        #: Ce que le relais a remarqué pendant la prise (`{"said": texte}`).
        self.said: List[str] = []
        #: De combien l'horloge du poste a sauté pendant la prise (remise à l'heure), en secondes ; 0 sinon.
        self.jump = 0.0

    def confront(self) -> None:
        """Les échantillons et les mesures, qui doivent être à LA MÊME horloge. Un instant ISOLÉ, séparé de tous ceux
        du journal par plus d'un jour, est écarté et compté : gardé, il emporterait l'origine de toute la prise. Un poste
        resté des jours hors réseau n'en a aucun : ses flux, ensemble, vont de proche en proche jusqu'à la mesure. Un flux
        dont aucun instant n'est dans cette plage est daté par une autre horloge : gardé entier, et dit."""
        if not self.clock:
            return
        first, last, grows = self.clock[0][0], self.clock[-1][0], True

        def near(times):
            return bisect_left(times, first - FAR_S), bisect_right(times, last + FAR_S)
        while grows:
            grows = False
            for times in (s.times for s in self.streams):
                low, high = near(times)
                if low < high and (times[low] < first or times[high - 1] > last):
                    first, last, grows = min(first, times[low]), max(last, times[high - 1]), True
        for stream in self.streams:
            low, high = near(stream.times)
            stream.other_clock = bool(len(stream.times)) and low == high
            if low < high:
                stream.keep(low, high)

    @property
    def other_clock(self) -> bool:
        """Aucun flux n'est à l'horloge mesurée : aucune mesure ne vaut pour ce journal."""
        held = [s.other_clock for s in self.streams if len(s.times)]
        return bool(held) and all(held)

    def offset(self) -> Optional[Tuple[float, float]]:
        """`(écart, erreur)` : ce qu'on AJOUTE à un instant du poste pour avoir l'heure de WAMA, par la mesure la
        plus précise. None si le poste n'a jamais pu mesurer."""
        if not self.clock or self.other_clock:
            return None
        there, here, error = min(self.clock, key=lambda m: m[2])
        return here - there, error

    def drift(self) -> Optional[Tuple[float, float, float]]:
        """`(dérive, erreur, durée)`, en secondes : de combien l'écart a changé entre le début et la fin, par la
        meilleure mesure de chaque bout. None avec moins de deux mesures."""
        if len(self.clock) < 2 or self.other_clock:
            return None
        side = max(1, len(self.clock) // 5)
        first, last = (min(part, key=lambda m: m[2]) for part in (self.clock[:side], self.clock[-side:]))
        return (last[1] - last[0]) - (first[1] - first[0]), first[2] + last[2], last[0] - first[0]


def read_log(path, samples: bool = True) -> LiveLog:
    """Lit un journal. `samples=False` : ses déclarations et ses mesures d'horloge seulement."""
    log = LiveLog()
    with open(Path(path), 'rb') as source:
        try:
            head = json.loads(source.readline())
            version = head['wlive']
        except (ValueError, KeyError, TypeError):
            raise ValueError("ce fichier n'est pas un journal d'acquisition de WAMA, ou il est vide") from None
        if version != VERSION:
            raise ValueError(f"journal d'acquisition en version {version}, inconnue ici")
        log.software = str(head.get('software') or '')
        after = source.tell()
        for raw in source:
            place, after = after, after + len(raw)
            if not raw.endswith(b'\n'):
                break                              # la ligne en cours d'écriture, ou coupée avec le réseau
            if raw.startswith(b'[') and not samples:
                continue
            try:
                fact = json.loads(raw)
                if isinstance(fact, list):
                    rank, sequence, instant, values = fact
                    if not isinstance(rank, int) or rank < 0:
                        raise IndexError(rank)
                    log.streams[rank].add(sequence, instant, values, place)
                elif 'stream' in fact:
                    log.streams.append(LogStream(fact['stream'], Path(path)))
                elif 'clock' in fact:
                    measure = tuple(_real(v) for v in fact['clock'])
                    if len(measure) == 3 and None not in measure and measure[2] >= 0:
                        log.clock.append(measure)
                elif 'said' in fact:
                    log.said.append(str(fact['said']))
            except (ValueError, KeyError, IndexError, TypeError):
                log.unread += 1
                if raw.startswith(b'{"stream"'):      # son rang reste pris : les suivants gardent le leur
                    log.streams.append(LogStream({'name': 'flux illisible'}, Path(path)))
    for stream in log.streams:
        stream.in_order()
    for (there, here, error), (then, now, other) in zip(log.clock, log.clock[1:]):
        change, passed = (then - there) - (now - here), max(abs(then - there), abs(now - here))
        if abs(change) > max(error + other + _JUMP_S + _DRIFT_AT_MOST * passed, abs(log.jump)):
            log.jump = change
    log.clock.sort()
    log.confront()
    return log
