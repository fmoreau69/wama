"""
DEUX PERSONNES ont changé la même chose en même temps (`WAMA_COLLABORATION §2.4`, marche 2, 2026-12-31) :
*« montrer la différence et laisser choisir »*, au lieu de refuser et de faire recharger.

La page envoie ce qu'elle a (`mine`) et l'état d'où elle partait (`base`) ; le serveur tient l'état présent
(`theirs`). Ce qui ne se touche pas s'ajoute de lui-même ; ce qui se touche se MONTRE, passage par passage, et la
personne choisit. Rien n'est jamais écrasé sans l'avoir dit. La même lecture que « qui a écrit quoi »
(`edit_authors.differences`), pour un texte comme pour une donnée ; aucune app ici.
"""
from __future__ import annotations

import bisect
import difflib
import hashlib
import json
import re
from collections import Counter

from wama.common.services.edit_authors import WORDS, _short, differences, readable

MINE, THEIRS, BOTH = 'mine', 'theirs', 'both'
#: Ce qu'on montre d'un passage à choisir : tout, sauf un document entier — on ne choisit pas ce qu'on n'a pas lu.
CHOSEN_FROM = 20_000


class _Asks(list):
    """Les passages à choisir ; `choices` : les choix déjà faits ; `words` : le nom qu'une personne lit pour une clé."""

    def __init__(self, choices=None, words=None):
        super().__init__()
        self.choices, self.words = choices or {}, words or WORDS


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
    return {'id': key, 'old': _short(said(old), CHOSEN_FROM), 'mine': _short(said(mine), CHOSEN_FROM),
            'theirs': _short(said(theirs), CHOSEN_FROM), 'both': both}


def _by_writing(base: str, mine: str, theirs: str, kind: str, at: tuple, asks: _Asks) -> tuple:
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
        chosen = asks.choices.get(one['id'])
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


def _all_words(value) -> list:
    if isinstance(value, str):
        return value.split()
    held = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return [word for one in held for word in _all_words(one)]


def _said_words(value, words: dict) -> list:
    """Les mots du TEXTE d'éléments, sans leurs étiquettes : un segment coupé porte deux fois son locuteur."""
    if isinstance(value, list):
        return [word for one in value for word in _said_words(one, words)]
    return [word for key, held in value.items() if words.get(key) == WORDS['text'] for word in _all_words(held)] \
        if isinstance(value, dict) else _all_words(value)


def _took_over(one, was, source, now, words: dict) -> bool:
    """`one` (qui était `was`) a-t-il repris ce que `source`, devenu `now`, n'a plus — une de ses bornes, ou de ses
    mots ? Un segment coupé, deux segments réunis. `GONE` : pas là avant, plus là après."""
    if isinstance(one, dict) and isinstance(source, dict) and not (was is GONE and now is GONE):
        without = lambda other, key, value: other is GONE or not isinstance(other, dict) or not _same(other.get(key, GONE), value)
        if any(_measure(value) and key in one and _same(one[key], value) and without(was, key, value) and without(now, key, value)
               for key, value in source.items()):
            return True
    gained = Counter(_all_words(one)) - Counter(_all_words(was))
    lost = Counter(_all_words(source)) - Counter(_all_words(now))
    return (sum(gained.values()) > 1 and 2 * sum((gained & lost).values()) >= sum(gained.values())
            or _across(one, was, source, now, words))


def _across(one, was, source, now, words: dict) -> bool:
    """Des mots du TEXTE de `source` sont-ils passés à `one` — un seul suffit —, ou ont-ils une borne neuve en commun ? Deux
    locuteurs échangés, tous les temps décalés n'en sont pas."""
    if not isinstance(one, dict) or not isinstance(source, dict):
        return False
    before, after = ({} if side is GONE else side for side in (was, now))
    for key in one:
        if words.get(key) != WORDS['text']:
            continue
        held, own, theirs, left = (Counter(_all_words(side.get(key))) for side in (one, before, source, after))
        gained, lost = held - own, theirs - left
        both = sum((gained & lost).values())
        if both and (2 * both >= sum(gained.values()) or 2 * both >= sum(lost.values()) and (both > 1 or now is GONE)):
            return True
    moved = [{new[key] for key in old if _number(old[key]) and _number(new.get(key)) and old[key] != new[key]}
             for old, new in ((before, one), (source, after))]
    return len(moved[0]) == 1 and moved[0] == moved[1]


def _recut(before: list, after: list, pairs: list, words: dict) -> list:
    """`[(a, b, c, d)]` : les éléments `[a, b)` d'avant sont devenus ENSEMBLE les éléments `[c, d)`."""
    there, back = dict(pairs), {j: i for i, j in pairs}
    took_over = _across if len(pairs) == len(before) == len(after) else _took_over
    blocks, firsts = [], [i for i, _j in pairs]
    for i, source in enumerate(before):
        met, past = bisect.bisect_left(firsts, i), bisect.bisect_right(firsts, i)
        low = pairs[met - 1][1] if met else 0
        high = pairs[past][1] if past < len(pairs) else len(after) - 1
        for j in range(low, high + 1):
            if there.get(i) != j and took_over(after[j], before[back[j]] if j in back else GONE,
                                               source, after[there[i]] if i in there else GONE, words):
                olds, news = [i, back.get(j, i)], [j, there.get(i, j)]
                blocks.append([min(olds), max(olds) + 1, min(news), max(news) + 1])
    grown = True
    while grown:                                    # ce qui se recouvre, ou se répond d'un bloc à l'autre, n'en fait qu'un
        grown, held = False, []
        for a, b, c, d in sorted(blocks):
            for i, j in pairs:
                if (a <= i < b) != (c <= j < d):
                    a, b, c, d, grown = min(a, i), max(b, i + 1), min(c, j), max(d, j + 1), True
            if held and (a < held[-1][1] or c < held[-1][3]):
                last = held[-1]
                last[:] = [min(last[0], a), max(last[1], b), min(last[2], c), max(last[3], d)]
                grown = True
            else:
                held.append([a, b, c, d])
        blocks = held
    return [tuple(block) for block in blocks]


def _aligned(base: list, side: list, words: dict):
    """Ce que `side` a fait de la liste `base` : `(ce que devient chaque élément, {rang: éléments ajoutés avant lui},
    {rang: (rang de fin, ce qu'ils sont devenus ensemble)})`."""
    became, added, recut = [GONE] * len(base), {}, {}
    first, second = [_written(one) for one in base], [_written(one) for one in side]
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, first, second, autojunk=False).get_opcodes():
        before, after = base[i1:i2], side[j1:j2]
        pairs = [(i, i) for i in range(i2 - i1)] if tag == 'equal' else _paired(before, after)
        if pairs is None:
            return None
        blocks = _recut(before, after, pairs, words) if tag == 'replace' else []
        steps = blocks + [(i, i + 1, j, j + 1) for i, j in pairs if not any(a <= i < b for a, b, _c, _d in blocks)]
        met = 0
        for a, b, c, d in [*sorted(steps), (len(before), None, len(after), None)]:
            if c > met:
                added.setdefault(i1 + a, []).extend(after[met:c])
            met = d
            if (a, b, c, d) in blocks:
                recut[i1 + a] = (i1 + b, after[c:d])
            elif b is not None:
                became[i1 + a] = after[c]
    return became, added, recut


def _told_apart(sides: list, words: dict) -> list:
    """Des éléments (un segment, une zone) dits avec CE QUI LES DISTINGUE : deux segments aux mêmes mots n'ont peut-être pas
    la même fin, ou l'un est « relu ». Une clé qui vaut partout la même chose ne se dit pas."""
    rows = [side if isinstance(side, list) else [] if side is GONE else [side] for side in sides]
    keys = list(dict.fromkeys(key for row in rows for one in row for key in one))
    shown = [key for key in keys if words.get(key) == WORDS['text']
             or len({_written(one[key]) if key in one else '' for row in rows for one in row}) > 1]

    def told(key, value):
        said = 'oui' if value is True else 'non' if value is False else _said(_written(value))
        return said if words.get(key) == WORDS['text'] else f'{words.get(key, key)} : {said}'
    return ['\n'.join(' · '.join(told(key, one[key]) for key in shown if key in one) for one in row) for row in rows]


def _elements(side) -> bool:
    return side is GONE or isinstance(side, dict) or isinstance(side, list) and all(isinstance(one, dict) for one in side)


def _ask(base, mine, theirs, at: tuple, asks: _Asks):
    """L'un ou l'autre : ce que la personne a choisi, sinon la question."""
    raw = [_written(one) if one is not GONE else '' for one in (base, mine, theirs)]
    one = _conflict(*raw, at, 'json', False)
    if all(isinstance(side, dict) and all(map(_measure, side.values())) for side in (base, mine, theirs)):   # des bornes
        for side, held in zip(('old', 'mine', 'theirs'), (base, mine, theirs)):
            one[side] = ' · '.join(f'{asks.words.get(k, k)} : {_said(_written(v))}' for k, v in held.items())
    name = next((step for step in reversed(at) if isinstance(step, str)), '')
    if name and all(isinstance(one, list) or _number(one) or isinstance(one, bool) for one in (mine, theirs)):
        for side in ('old', 'mine', 'theirs'):
            one[side] = f'{asks.words.get(name, name)} : {one[side]}' if one[side] else ''
    if len({one['old'], one['mine'], one['theirs']}) < 3 and at and all(map(_elements, (base, mine, theirs))):
        for side, said in zip(('old', 'mine', 'theirs'), _told_apart([base, mine, theirs], asks.words)):
            one[side] = _short(said, CHOSEN_FROM)
    chosen = asks.choices.get(one['id'])
    if chosen in (MINE, THEIRS):
        return mine if chosen == MINE else theirs
    asks.append(one)
    return theirs


def _join(base, mine, theirs, at: tuple, asks: _Asks):
    """L'état qui porte ce que les deux ont fait de `base` ; `asks` reçoit ce qui se touche."""
    if _same(mine, theirs) or _same(mine, base):
        return theirs
    if _same(theirs, base):
        return mine
    sides = (mine, theirs)
    if all(isinstance(one, dict) for one in sides):
        held = base if isinstance(base, dict) else {}
        out, bounds = {}, _bounds(held, mine, theirs) if at else {}
        if bounds:
            bounds = _ask(*({k: side[k] for k in bounds} for side in (held, mine, theirs)), at, asks)
        for key in [*theirs, *(k for k in mine if k not in theirs)]:
            here = [side.get(key, GONE) for side in (held, mine, theirs)]
            if any(isinstance(one, list) and one and not _measure(one) for one in here):    # une liste vidée peut n'être plus écrite
                here = [[] if one is GONE else one for one in here]
            value = bounds[key] if key in bounds else _join(*here, (*at, key), asks)
            if value is not GONE:
                out[key] = value
        return out
    if all(isinstance(one, list) and not any(_number(v) for v in one) for one in sides):      # un cadre se garde entier
        return _join_lists(base if isinstance(base, list) else [], mine, theirs, at, asks)
    if all(isinstance(one, str) for one in sides):
        text, more = _by_writing(base if isinstance(base, str) else '', mine, theirs, 'text', at, asks)
        asks.extend(more)
        return text
    return _ask(base, mine, theirs, at, asks)


def _bounds(base: dict, mine: dict, theirs: dict) -> dict:
    """Les mesures d'UN élément que les deux ont déplacées sans tomber d'accord (le début par l'un, la fin par l'autre) :
    elles se gardent ensemble, d'un seul des deux — réunies, un segment finirait avant de commencer."""
    keys = [k for k in base if all(k in side and _measure(side[k]) for side in (base, mine, theirs))]
    if not all(any(not _same(side[k], base[k]) for k in keys) for side in (mine, theirs)):
        return {}
    apart = {k: None for k in keys if not _same(mine[k], theirs[k])}
    return apart if len(apart) > 1 else {}


def _join_lists(base: list, mine: list, theirs: list, at: tuple, asks: _Asks):
    ours, others = _aligned(base, mine, asks.words), _aligned(base, theirs, asks.words)
    if ours is None or others is None:                      # une liste refaite (« Compacter ») : par l'écriture
        text, more = _by_writing(_written(base), _written(mine), _written(theirs), 'json', at, asks)
        try:
            joined = json.loads(text)
        except ValueError:
            return _ask(base, mine, theirs, at, asks)
        asks.extend(more)
        return joined
    asked = len(asks)
    out = _walk(base, ours, others, at, asks)
    if asks.choices and len(asks) == asked:                 # un choix a pu séparer ce qui avait bougé ensemble : le tout se redemande
        astray = _astray(base, mine, theirs, out, asks.words)
        if astray:
            out = _walk(base, ours, others, at, asks, _around(base, (ours, others), astray, asks.words))
    return out


def _around(base: list, sides: tuple, astray: set, words: dict) -> tuple:
    """La plus petite suite d'éléments de `base` où ces mots étaient, ou sont arrivés d'un côté ou de l'autre."""
    met = [i for i, one in enumerate(base) if not astray.isdisjoint(_said_words(one, words))]
    for became, added, recut in sides:
        met += [i for i, one in enumerate(became) if not astray.isdisjoint(_said_words(one, words))]
        met += [near for i, ones in added.items() if not astray.isdisjoint(_said_words(ones, words)) for near in (i - 1, i)]
        met += [near for i, (end, ones) in recut.items() if not astray.isdisjoint(_said_words(ones, words)) for near in (i, end - 1)]
    low, high = max(0, min(met)), min(len(base), max(met) + 1)
    for _became, _added, recut in sides * 2:
        for start, (end, _ones) in recut.items():
            if start < high and low < end:
                low, high = min(low, start), max(high, end)
    return low, high


def _walk(base: list, ours: tuple, others: tuple, at: tuple, asks: _Asks, whole: tuple = (-1, -1)) -> list:
    """Les deux listes réunies, élément par élément ; `whole` : une suite tranchée d'un seul tenant."""
    out, i = [], 0
    while True:
        here, there = ours[1].get(i, []), others[1].get(i, [])
        out += there if _same(here, there) else there + here      # deux éléments ajoutés au même endroit : les deux
        if i == len(base):
            return out
        end = whole[1] if i == whole[0] else i
        for k in range(i, len(base)):                       # ce que l'un ou l'autre a recoupé d'un seul tenant
            if k > i and k >= end:
                break
            end = max(end, *(side[2][k][0] if k in side[2] else 0 for side in (ours, others)))
        if end > i:
            out += _join_recut(base[i:end], *(_block(side, i, end) for side in (ours, others)), (*at, i), asks)
            i = end
            continue
        value = _join(base[i], ours[0][i], others[0][i], (*at, i), asks)
        if value is not GONE:
            out.append(value)
        i += 1


def _block(side: tuple, start: int, end: int) -> list:
    """Ce que les éléments `[start, end)` de la base sont devenus d'un côté (`_aligned`)."""
    (became, added, recut), out, i = side, [], start
    while i < end:
        if i > start:
            out += added.get(i, [])
        if i in recut:
            i, parts = recut[i]
            out += parts
        else:
            out += [became[i]] if became[i] is not GONE else []
            i += 1
    return out


def _join_recut(base: list, mine: list, theirs: list, at: tuple, asks: _Asks) -> list:
    """Des éléments que l'un des deux a RECOUPÉS (un segment coupé, deux réunis). Ce que l'autre y a changé sans toucher à
    ce qui se partage (un locuteur, une étiquette) vaut pour chaque morceau ; sinon, l'un ou l'autre — jamais un passage
    en double, jamais une correction perdue sans le dire."""
    if _same(mine, theirs) or _same(mine, base):
        return theirs
    if _same(theirs, base):
        return mine
    if len(base) == len(mine) == len(theirs):                 # une frontière déplacée : élément par élément si rien ne se touche
        apart = _Asks(None, asks.words)
        joined = [_join(*sides, (*at, n), apart) for n, sides in enumerate(zip(base, mine, theirs))]
        if not apart and not _astray(base, mine, theirs, joined, asks.words, False):
            return joined
    if len(base) == 1 and isinstance(base[0], dict):
        for swapped, parts, other in ((False, mine, theirs), (True, theirs, mine)):
            if len(parts) > 1 and len(other) == 1 and all(isinstance(one, dict) for one in (*parts, *other)):
                parts, left = _spread(base[0], parts, other[0])
                if not left:
                    return parts
                mine, theirs = (other, parts) if swapped else (parts, other)
                break
    return _ask(base, mine, theirs, at, asks)


def _astray(base: list, mine: list, theirs: list, joined: list, words: dict, chosen: bool = True) -> set:
    """Les mots que ces éléments réunis ont perdus alors que les deux les gardent, ou qu'ils portent en trop. `chosen` : un
    choix a été fait, ce qu'il écarte n'est pas perdu, ce qu'il garde n'est pas de trop."""
    was, ours, others, now = (Counter(_said_words(side, words)) for side in (base, mine, theirs, joined))
    most = lambda w: max(ours[w], others[w]) if chosen or ours[w] == others[w] and now[w] == ours[w] else 0
    return {w for w in {*was, *ours, *others}
            if not min(ours[w], others[w]) <= now[w] <= max(most(w), ours[w] + others[w] - was[w])}


def _spread(base: dict, parts: list, other: dict) -> tuple:
    """Les morceaux `parts` de `base` portant ce que `other` y a changé, et les clés qui n'ont pas pu l'être."""
    parts, left = [dict(part) for part in parts], []
    for key in [*other, *(k for k in base if k not in other)]:
        value = other.get(key, GONE)
        if _same(value, base.get(key, GONE)):
            continue
        if not all(_same(part.get(key, GONE), base.get(key, GONE)) for part in parts):
            left.append(key)
            continue
        for part in parts:
            if value is GONE:
                part.pop(key, None)
            else:
                part[key] = value
    return parts, left


def merge(base, mine, theirs, choices: dict = None, words: dict = None) -> dict:
    """`{'value'}` : l'état qui porte les changements des deux ; ou `{'conflicts': [{id, old, mine, theirs, both}]}` :
    ce qui se touche et n'a pas de choix dans `choices` (`{id: 'mine' | 'theirs' | 'both'}`). Un choix fait sur un
    état qui a bougé depuis ne porte plus le même `id` : il se redemande. Un texte se réunit mot à mot ; une donnée
    clé par clé, une liste élément par élément — ajouter une zone et en retirer une autre ne se touchent pas. `words` :
    le nom de chaque clé (`edit_authors.field_names_of`). Pure."""
    asks = _Asks(choices, words)
    if isinstance(theirs, str) and isinstance(mine, str):       # un texte pas encore écrit : parti de rien
        value, asked = _by_writing(base if isinstance(base, str) else '', mine, theirs, 'text', (), asks)
        asks.extend(asked)
    else:
        value = _join(base, mine, theirs, (), asks)
    return {'conflicts': list(asks)} if asks else {'value': value}
