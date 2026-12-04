"""
Deux textes EN REGARD, ce qui diffère marqué de chaque côté (2026-12-04, « Comparer » deux versions d'une
card). Pur : ni Django, ni base.

À ne pas confondre avec `services/text_proposals.changes`, qui FABRIQUE des propositions de correction à
partir des désaccords de deux lectures (sans la casse ni la ponctuation) : ici on ne propose rien, on montre
deux résultats tels qu'ils sont.
"""
from __future__ import annotations

import difflib
import re

_WORD = re.compile(r'\w+|[^\w\s]')
#: Où une ligne du tableau peut s'arrêter : une fin de ligne, ou une fin de phrase suivie d'un blanc.
_STOP = '.!?…'
_ENDED = re.compile(r'\n\s*$|[.!?…]\s+$')
#: Au-delà (en mots), les mots les plus fréquents ne servent plus à ancrer la comparaison : une
#: transcription de deux heures se compare en une seconde au lieu de minutes.
_LONG = 2000
#: Au-delà, la comparaison se fait phrase à phrase : mot à mot, 60 000 mots prenaient douze secondes.
_TOO_LONG = 30000
_SENTENCE = re.compile(r'[^\s.!?…][^\n.!?…]*[.!?…]*|[.!?…]+')


def aligned_rows(first: str, second: str) -> list:
    """`[{same, first, second}]` : les deux textes découpés en lignes qui se correspondent — au plus une
    phrase, ou une ligne du texte, tant que les deux s'accordent à cet endroit. `first` et `second` sont des
    morceaux `[texte, différent]`, dans l'ordre. Un écart d'espaces n'en est pas un ; la casse et la
    ponctuation en sont."""
    first, second = first or '', second or ''
    a, b = list(_WORD.finditer(first)), list(_WORD.finditer(second))
    if max(len(a), len(b)) > _TOO_LONG:
        a, b = list(_SENTENCE.finditer(first)), list(_SENTENCE.finditer(second))
    matcher = difflib.SequenceMatcher(None, *([' '.join(m.group().split()) for m in units] for units in (a, b)),
                                      autojunk=max(len(a), len(b)) > _LONG)
    rows, left, right = [], [], []

    def piece(text, words, start, end, changed):
        """Les mots `start:end` avec les blancs qui les suivent, jusqu'au mot d'après."""
        if start == end:
            return []
        stop = words[end].start() if end < len(words) else len(text)
        return [[text[words[start].start():stop], changed]]

    def close():
        if left or right:
            rows.append({'same': not any(changed for _t, changed in left + right),
                         'first': list(left), 'second': list(right)})
            left.clear()
            right.clear()

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag != 'equal':
            left += piece(first, a, i1, i2, True)
            right += piece(second, b, j1, j2, True)
            if all(not side or _ENDED.search(side[-1][0]) for side in (left, right)):
                close()                        # des phrases entières : ce qui suit est une autre ligne
            continue
        begun = 0
        for step in range(i2 - i1):
            after = first[a[i1 + step].end():a[i1 + step + 1].start()] if i1 + step + 1 < len(a) else '\n'
            if '\n' in after or (after and a[i1 + step].group()[-1] in _STOP):
                left += piece(first, a, i1 + begun, i1 + step + 1, False)
                right += piece(second, b, j1 + begun, j1 + step + 1, False)
                close()
                begun = step + 1
        left += piece(first, a, i1 + begun, i2, False)
        right += piece(second, b, j1 + begun, j2, False)
    close()
    return rows
