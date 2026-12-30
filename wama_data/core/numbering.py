"""
Compter ce qui MANQUE dans une suite numérotée par sa source — cœur sans Django, commun aux lecteurs d'enregistrements
(le journal d'une prise en direct, le `.rec` de RTMaps).
"""
from __future__ import annotations

from typing import List, Optional, Tuple


class Numbering:
    """Un numéro sauté manque, jusqu'à ce qu'il arrive en retard. Un numéro déjà passé ouvre une seconde suite : la
    source a recommencé à compter, ou ce sont des copies — la première suite reprend alors où elle en était."""

    def __init__(self):
        self._last: Optional[int] = None
        self._head: Optional[int] = None
        self._gaps: List[Tuple[int, int]] = []
        self._kept = 0

    def add(self, sequence: int) -> None:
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
