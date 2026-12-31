"""
DEUX PERSONNES ont changé la même chose en même temps (`WAMA_COLLABORATION §2.4`, marche 2, 2026-12-31) :
*« montrer la différence et laisser choisir »*, au lieu de refuser et de faire recharger.

La page envoie ce qu'elle a (`mine`) et l'état d'où elle partait (`base`) ; le serveur tient l'état présent
(`theirs`). Ce qui ne se touche pas s'ajoute de lui-même ; ce qui se touche se MONTRE, passage par passage, et la
personne choisit. Rien n'est jamais écrasé sans l'avoir dit. La même lecture que « qui a écrit quoi »
(`edit_authors.differences`), pour un texte comme pour une donnée ; aucune app ici.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re

from wama.common.services.edit_authors import SHOWN, WORDS, _short, differences, readable

MINE, THEIRS, BOTH = 'mine', 'theirs', 'both'


def _plain(value):
    """La même donnée, un nombre entier écrit d'une seule façon (`1.0` de la base, `1` du navigateur)."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {key: _plain(one) for key, one in value.items()}
    if isinstance(value, list):
        return [_plain(one) for one in value]
    return value


def _written(value) -> str:
    return value if isinstance(value, str) else json.dumps(_plain(value), ensure_ascii=False, sort_keys=True)


def _touch(one, two) -> bool:
    """Deux changements du même endroit : ils se recouvrent, ou l'un s'insère au bord ou dans l'autre."""
    a, b, c, d = one[0], one[1], two[0], two[1]
    if a == b or c == d:
        return c <= a <= d if a == b else a <= c <= b
    return a < d and c < b


def _in_string(raw: str, at: int) -> bool:
    inside, i = False, 0
    while i < at:
        if raw[i] == '\\':
            i += 1
        elif raw[i] == '"':
            inside = not inside
        i += 1
    return inside


def _side(text: str, base: str, ops: list, low: int, high: int) -> str:
    """Le passage `[low, high)` de la base, tel qu'un des deux l'a écrit."""
    out, at = [], low
    for start, end, there, there_end, _neutral in ops:
        out.append(base[at:start])
        out.append(text[there:there_end])
        at = end
    out.append(base[at:high])
    return ''.join(out)


def _clusters(mine: list, theirs: list) -> list:
    """`[(changements à moi, changements des autres)]`, dans l'ordre : ceux qui se touchent ensemble."""
    left = sorted([(op, 0) for op in mine] + [(op, 1) for op in theirs], key=lambda one: (one[0][0], one[0][1]))
    out = []
    for op, side in left:
        last = out[-1] if out else None
        if last and any(_touch(op, other) for other in last[1 - side]):
            last[side].append(op)
        else:
            out.append(([], []))
            out[-1][side].append(op)
    # Un changement large peut en toucher plusieurs de l'autre, arrivés dans des groupes voisins.
    merged = []
    for group in out:
        last = merged[-1] if merged else None
        if last and (any(_touch(a, b) for a in last[0] for b in group[1])
                     or any(_touch(a, b) for a in group[0] for b in last[1])):
            last[0].extend(group[0])
            last[1].extend(group[1])
        else:
            merged.append(group)
    return merged


def _said(raw: str) -> str:
    """Un morceau de donnée dit à une personne ; des nombres (un cadre, une borne) n'ont pas de mots : leur écriture."""
    words = '' if re.match(r'\[[-\d]', raw) else readable(raw)
    return words or re.sub(r'["{}\[\]]', '', raw).strip(' ,')


def _conflict(old: str, mine: str, theirs: str, at: tuple, kind: str, both: bool) -> dict:
    said = _said if kind == 'json' else str
    key = hashlib.sha1('\0'.join((repr(at), old, mine, theirs)).encode('utf-8')).hexdigest()[:12]
    return {'id': key, 'old': _short(said(old), SHOWN), 'mine': _short(said(mine), SHOWN),
            'theirs': _short(said(theirs), SHOWN), 'both': both}


def _by_writing(base: str, mine: str, theirs: str, kind: str, at: tuple, choices: dict) -> tuple:
    """Deux ÉCRITURES réunies, passage par passage : `(texte, passages à choisir)`."""
    ours, others = differences(base, mine, kind), differences(base, theirs, kind)
    out, end, asked = [], 0, []
    for rank, (group, facing) in enumerate(_clusters(ours, others)):
        group.sort(key=lambda op: op[:2])
        facing.sort(key=lambda op: op[:2])
        ops = group + facing
        low, high = min(op[0] for op in ops), max(op[1] for op in ops)
        out.append(base[end:low])
        end = high
        here, there = _side(mine, base, group, low, high), _side(theirs, base, facing, low, high)
        if not facing or here == there:
            out.append(here)
            continue
        if not group:
            out.append(there)
            continue
        both = low == high and (kind == 'text' or _in_string(base, low))
        one = _conflict(base[low:high], here, there, (*at, rank), kind, both)
        chosen = choices.get(one['id'])
        if chosen == BOTH and both:
            out.append(there + ('' if there[-1:].isspace() or here[:1].isspace() else ' ') + here)
        elif chosen in (MINE, THEIRS):
            out.append(here if chosen == MINE else there)
        else:
            asked.append(one)
            out.append(there)
    return ''.join(out) + base[end:], asked


# ── Une donnée : par clé, puis élément par élément ───────────────────────────────────────────────

class _Gone:
    """Ce qui n'est pas (ou plus) là, d'un des trois côtés."""


GONE = _Gone()
#: Au-delà, deux suites d'éléments changés ne se rapprochent plus un à un : l'écriture les réunit.
MAX_PAIRED = 900


def _same(one, two) -> bool:
    return one is two or (one is not GONE and two is not GONE and _written(one) == _written(two))


def _likeness(one, two) -> float:
    """À quel point deux éléments sont le même, changé : 1 identique, 0 sans rapport."""
    if isinstance(one, dict) and isinstance(two, dict):
        keys = set(one) | set(two)
        return sum(_likeness(one[k], two[k]) for k in keys if k in one and k in two) / len(keys) if keys else 1.0
    if isinstance(one, str) and isinstance(two, str):
        return 1.0 if one == two else difflib.SequenceMatcher(None, one.split(), two.split(), autojunk=False).ratio()
    if _number(one) and _number(two):
        return 1 / (1 + abs(one - two))
    if isinstance(one, list) and isinstance(two, list) and len(one) == len(two) and one:
        return sum(map(_likeness, one, two)) / len(one)
    return 1.0 if _same(one, two) else 0.0


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _measure(value) -> bool:
    """Une mesure : un nombre, ou une suite de nombres (un cadre)."""
    return _number(value) or (isinstance(value, list) and bool(value) and all(map(_number, value)))


def _paired(before: list, after: list):
    """`[(rang avant, rang après)]` des éléments qui se répondent, dans l'ordre ; None quand il y en a trop."""
    if len(before) == len(after) and (len(before) == 1 or len(before) ** 2 > MAX_PAIRED):
        return [(i, i) for i in range(len(before))]
    if len(before) * len(after) > MAX_PAIRED:
        return None
    like = [[_likeness(one, two) for two in after] for one in before]
    best = [[0.0] * (len(after) + 1) for _ in range(len(before) + 1)]
    for i in reversed(range(len(before))):
        for j in reversed(range(len(after))):
            met = like[i][j] + best[i + 1][j + 1] if like[i][j] >= 0.4 else 0.0
            best[i][j] = max(met, best[i + 1][j], best[i][j + 1])
    pairs, i, j = [], 0, 0
    while i < len(before) and j < len(after):
        if like[i][j] >= 0.4 and best[i][j] == like[i][j] + best[i + 1][j + 1]:
            pairs.append((i, j))
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            i += 1
        else:
            j += 1
    return pairs


def _aligned(base: list, side: list):
    """Ce que `side` a fait de la liste `base` : `(ce que devient chaque élément, {rang: éléments ajoutés avant lui})`."""
    became, added = [GONE] * len(base), {}
    first, second = [_written(one) for one in base], [_written(one) for one in side]
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, first, second, autojunk=False).get_opcodes():
        pairs = [(i, i) for i in range(i2 - i1)] if tag == 'equal' else _paired(base[i1:i2], side[j1:j2])
        if pairs is None:
            return None
        met = 0
        for i, j in [*pairs, (i2 - i1, j2 - j1)]:
            if j > met:
                added.setdefault(i1 + i, []).extend(side[j1 + met:j1 + j])
            met = j + 1
            if i < i2 - i1:
                became[i1 + i] = side[j1 + j]
    return became, added


def _ask(base, mine, theirs, at: tuple, choices: dict, asked: list):
    """L'un ou l'autre : ce que la personne a choisi, sinon la question."""
    raw = [_written(one) if one is not GONE else '' for one in (base, mine, theirs)]
    one = _conflict(*raw, at, 'json', False)
    if all(isinstance(side, dict) and all(map(_measure, side.values())) for side in (base, mine, theirs)):   # des bornes
        for side, held in zip(('old', 'mine', 'theirs'), (base, mine, theirs)):
            one[side] = ' · '.join(f'{WORDS.get(k, k)} : {_said(_written(v))}' for k, v in held.items())
    name = next((step for step in reversed(at) if isinstance(step, str)), '')
    if name and all(isinstance(one, list) or _number(one) or isinstance(one, bool) for one in (mine, theirs)):
        for side in ('old', 'mine', 'theirs'):
            one[side] = f'{WORDS.get(name, name)} : {one[side]}' if one[side] else ''
    chosen = choices.get(one['id'])
    if chosen in (MINE, THEIRS):
        return mine if chosen == MINE else theirs
    asked.append(one)
    return theirs


def _join(base, mine, theirs, at: tuple, choices: dict, asked: list):
    """L'état qui porte ce que les deux ont fait de `base` ; `asked` reçoit ce qui se touche."""
    if _same(mine, theirs) or _same(mine, base):
        return theirs
    if _same(theirs, base):
        return mine
    sides = (mine, theirs)
    if all(isinstance(one, dict) for one in sides):
        held = base if isinstance(base, dict) else {}
        out, bounds = {}, _bounds(held, mine, theirs) if at else {}
        if bounds:
            bounds = _ask(*({k: side[k] for k in bounds} for side in (held, mine, theirs)), at, choices, asked)
        for key in [*theirs, *(k for k in mine if k not in theirs)]:
            here = [side.get(key, GONE) for side in (held, mine, theirs)]
            if any(isinstance(one, list) and one and not _measure(one) for one in here):    # une liste vidée peut n'être plus écrite
                here = [[] if one is GONE else one for one in here]
            value = bounds[key] if key in bounds else _join(*here, (*at, key), choices, asked)
            if value is not GONE:
                out[key] = value
        return out
    if all(isinstance(one, list) and not any(_number(v) for v in one) for one in sides):      # un cadre se garde entier
        return _join_lists(base if isinstance(base, list) else [], mine, theirs, at, choices, asked)
    if all(isinstance(one, str) for one in sides):
        text, more = _by_writing(base if isinstance(base, str) else '', mine, theirs, 'text', at, choices)
        asked.extend(more)
        return text
    return _ask(base, mine, theirs, at, choices, asked)


def _bounds(base: dict, mine: dict, theirs: dict) -> dict:
    """Les mesures d'UN élément que les deux ont déplacées sans tomber d'accord (le début par l'un, la fin par l'autre) :
    elles se gardent ensemble, d'un seul des deux — réunies, un segment finirait avant de commencer."""
    keys = [k for k in base if all(k in side and _measure(side[k]) for side in (base, mine, theirs))]
    if not all(any(not _same(side[k], base[k]) for k in keys) for side in (mine, theirs)):
        return {}
    apart = {k: None for k in keys if not _same(mine[k], theirs[k])}
    return apart if len(apart) > 1 else {}


def _join_lists(base: list, mine: list, theirs: list, at: tuple, choices: dict, asked: list):
    ours, others = _aligned(base, mine), _aligned(base, theirs)
    if ours is None or others is None:                      # une liste refaite (« Compacter ») : par l'écriture
        text, more = _by_writing(_written(base), _written(mine), _written(theirs), 'json', at, choices)
        try:
            joined = json.loads(text)
        except ValueError:
            return _ask(base, mine, theirs, at, choices, asked)
        asked.extend(more)
        return joined
    out, spent = [], -1
    for i in range(len(base) + 1):
        if i < len(base):
            # Un même élément refait ET entouré d'ajouts par les deux (un segment coupé à deux endroits) : l'un ou l'autre.
            cut = [[side[1].get(i, []) if i > spent else [], [] if side[0][i] is GONE else [side[0][i]], side[1].get(i + 1, [])]
                   for side in (ours, others)]
            if all((before or after) and not _same(one, [base[i]]) for before, one, after in cut):
                blocks = [before + one + after for before, one, after in cut]
                if not _same(*blocks):
                    blocks[1] = _ask([base[i]], *blocks, (*at, i), choices, asked)
                out += blocks[1]
                spent = i + 1
                continue
        here, there = (ours[1].get(i, []), others[1].get(i, [])) if i > spent else ([], [])
        out += there if _same(here, there) else there + here      # deux éléments ajoutés au même endroit : les deux
        if i < len(base):
            value = _join(base[i], ours[0][i], others[0][i], (*at, i), choices, asked)
            if value is not GONE:
                out.append(value)
    return out


def merge(base, mine, theirs, choices: dict = None) -> dict:
    """`{'value'}` : l'état qui porte les changements des deux ; ou `{'conflicts': [{id, old, mine, theirs, both}]}` :
    ce qui se touche et n'a pas de choix dans `choices` (`{id: 'mine' | 'theirs' | 'both'}`). Un choix fait sur un
    état qui a bougé depuis ne porte plus le même `id` : il se redemande. Un texte se réunit mot à mot ; une donnée
    clé par clé, une liste élément par élément — ajouter une zone et en retirer une autre ne se touchent pas. Pure."""
    choices, asked = choices or {}, []
    if isinstance(theirs, str) and isinstance(mine, str):       # un texte pas encore écrit : parti de rien
        value, asked = _by_writing(base if isinstance(base, str) else '', mine, theirs, 'text', (), choices)
    else:
        value = _join(base, mine, theirs, (), choices, asked)
    return {'conflicts': asked} if asked else {'value': value}
