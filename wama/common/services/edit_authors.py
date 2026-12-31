"""
QUI A ÉCRIT QUOI dans ce qu'une page d'édition montre (`WAMA_COLLABORATION §6.1`, 2026-12-31).

Rien de neuf n'est rangé : l'HISTORIQUE de la card (`card_history`) garde déjà chaque enregistrement d'une
page d'édition — son auteur, sa date, son lieu, sa différence. Ce module le REJOUE jusqu'à l'état présent et
en tire, passage par passage, qui l'a écrit et ce qu'il remplace. Il ne connaît ni app, ni page, ni brique :
un texte ou une donnée JSON, la même lecture (la donnée se rejoue dans son écriture canonique, celle que
l'historique range, puis ses passages se rendent par leur CHEMIN dans la valeur).

Un CHANGEMENT (`Change`) est un passage continu d'UN auteur, avec ce qu'il remplace. Les règles :
  • ce que la même personne écrit d'affilée n'en fait qu'un (l'enregistrement part toutes les secondes) ;
  • un passage revenu à ce qu'il remplaçait n'est plus un changement — remettre l'ancien l'efface ;
  • un passage ACCEPTÉ n'est plus en couleur ; ce qui y est écrit ensuite est un changement neuf ;
  • l'assistant est un auteur à part (§6.1 : « l'IA est un auteur comme un autre »).

L'accord se range sur le geste (`gesture['accepted']`, `{rang de la différence: [qui, quand]}`) : il vaut pour
tous ceux qui partagent la card. « Remettre l'ancien » n'est PAS une annulation sélective (`§7.0bis`,
décision 2) : c'est une correction de plus, un geste ordinaire de l'historique.

Un champ réécrit hors de l'historique (un process relancé) : la chaîne des empreintes s'arrête là, ce qui est
avant est l'original — sans couleur.
"""
from __future__ import annotations

import bisect
import difflib
import json
import re

#: Combien de gestes on rejoue au plus : au-delà, les plus anciens sont l'original.
REPLAYED = 2000
#: Le début de ce qu'on rejoue n'avance que par pas de tant de gestes : le rejeu gardé vaut encore entre deux.
REPLAY_STEP = 500
#: À partir de combien de gestes le rejeu se garde une heure : la suite ne rejoue que les nouveaux.
KEPT_FROM = 40
#: Au-delà de ce produit de tailles, deux passages ne se comparent plus mot à mot.
MAX_COMPARED = 2_000_000
#: Au-delà de tant de caractères repris d'un coup, l'historique ne détaille pas.
REWRITTEN = 40_000
#: Combien de changements l'un sur l'autre se gardent au même endroit.
NESTED = 40
#: Ce qu'on montre d'un passage, avant ou après.
SHOWN = 300

_TEXT_TOKEN = re.compile(r'\s+|\w+|[^\w\s]')
_JSON_TOKEN = re.compile(r'\\u[0-9a-fA-F]{4}|\\.|-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|\s+|\w+|[^\w\s]')
_CHUNK = re.compile(r'[^\n}]*(?:\n|\}(?:, )?)|[^\n}]+')
_NUMBER = re.compile(r'-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\Z')
_LEX = re.compile(r'"(?:[^"\\]|\\.)*"|[\[\]{},:]|[^\s\[\]{},:"]+')
_ESCAPED = re.compile(r'\\u[0-9a-fA-F]{4}|\\.|.', re.S)

#: Le nom qu'une personne lit pour une clé d'une donnée éditée — les noms COMMUNS des marques
#: (`catalog/marks`) ; une clé absente d'ici se dit telle quelle.
WORDS = {'text': 'texte', 'speaker_id': 'locuteur', 'start_time': 'début', 'end_time': 'fin', 'label': 'étiquette',
         'box': 'cadre', 'reviewed': 'relu', 'i': 'image', 'added': 'ajout', 'removed': 'retrait'}

#: Un ÉTAT de relecture posé en passant (« revu ») : il se montre — qui a relu —, il ne se compte pas comme un
#: changement à relire.
STATES = ('reviewed',)


# ── Comparer deux états ──────────────────────────────────────────────────────────────────────────

def _token_key(token: str, kind: str):
    """Deux écritures d'un même nombre (`1.0`, `1`) ne sont pas un changement."""
    return float(token) if kind == 'json' and _NUMBER.match(token) else token


def _opcodes(a: list, b: list, autojunk: bool):
    return difflib.SequenceMatcher(None, a, b, autojunk=autojunk).get_opcodes()


def _offsets(parts: list, start: int) -> list:
    out = [start]
    for part in parts:
        out.append(out[-1] + len(part))
    return out


def _by_words(a: str, b: str, at: int, there: int, kind: str, in_text) -> list:
    """Les différences de deux passages, mot à mot : `[début, fin, début', fin', neutre]`, `neutre` pour un
    nombre écrit autrement. Deux différences que seul un blanc sépare n'en font qu'une. `in_text(place)` : cette place
    d'une donnée est-elle dans un texte ?"""
    pattern = _JSON_TOKEN if kind == 'json' else _TEXT_TOKEN
    first, second = pattern.findall(a), pattern.findall(b)
    if len(first) * len(second) > MAX_COMPARED:
        return [[at, at + len(a), there, there + len(b), False]]
    here, other = _offsets(first, at), _offsets(second, there)
    out = []
    for tag, i1, i2, j1, j2 in _opcodes([_token_key(t, kind) for t in first],
                                        [_token_key(t, kind) for t in second], False):
        if tag == 'equal':
            for i, j in zip(range(i1, i2), range(j1, j2)):
                if first[i] != second[j]:             # un nombre écrit autrement ; dans un texte, c'est un changement
                    out.append([here[i], here[i + 1], other[j], other[j + 1], not in_text(here[i])])
            continue
        last = out[-1] if out else None
        between = a[last[1] - at:here[i1] - at] if last else None
        if last and not last[4] and between and between.isspace() and '\n' not in between:
            last[1], last[3] = here[i2], other[j2]
        else:
            out.append([here[i1], here[i2], other[j1], other[j2], False])
    return out


def differences(before: str, after: str, kind: str = 'text') -> list:
    """Les passages qui diffèrent entre deux états, dans l'ordre : `[début, fin, début', fin', neutre]`. D'abord
    la seule plage qui change, puis par ligne (ou par élément d'une donnée), puis mot à mot. Pure."""
    from wama.common.services.card_history import changed_span
    start, end_b, end_a = changed_span(before, after)
    if start == end_b and start == end_a:
        return []

    def in_word(text, i):
        return 0 <= i < len(text) and (text[i].isalnum() or text[i] == '_' or (kind == 'json' and text[i] in '.\\'))
    # Jusqu'aux mots entiers : « bonjour » → « bonsoir » est un mot changé, pas « jour » → « soir ».
    if in_word(before, start) or in_word(after, start):
        while in_word(before, start - 1):
            start -= 1
    if in_word(before, end_b - 1) or in_word(after, end_a - 1):
        while in_word(before, end_b) and end_a < len(after):
            end_b += 1
            end_a += 1
    a, b = before[start:end_b], after[start:end_a]
    chunks_a, chunks_b = _CHUNK.findall(a), _CHUNK.findall(b)
    here, there = _offsets(chunks_a, start), _offsets(chunks_b, start)
    strings = None

    def in_text(at):
        nonlocal strings
        if strings is None:
            strings = [m.span() for m in _LEX.finditer(before) if m.group()[0] == '"']
        i = bisect.bisect_right(strings, (at, len(before) + 1)) - 1
        return i >= 0 and at < strings[i][1]
    out = []
    for tag, i1, i2, j1, j2 in _opcodes(chunks_a, chunks_b, True):
        if tag == 'equal':
            continue
        pairs = ([(i, i + 1, j, j + 1) for i, j in zip(range(i1, i2), range(j1, j2))]
                 if i2 - i1 == j2 - j1 else [(i1, i2, j1, j2)])
        for p1, p2, q1, q2 in pairs:
            out += _by_words(''.join(chunks_a[p1:p2]), ''.join(chunks_b[q1:q2]), here[p1], there[q1], kind, in_text)
    return out


# ── Rejouer l'historique ─────────────────────────────────────────────────────────────────────────

class Change:
    """Un passage continu d'un auteur : `size` ce qu'il mesure, `old` ce qu'il remplace (`[(texte, Change|None)]`),
    `members` les différences de l'historique qui l'ont fait (`(rang du geste, rang de la différence)`)."""
    __slots__ = ('author', 'at', 'size', 'old', 'members', 'accepted', 'depth', 'id')

    def __init__(self, author, at, size, old, members, accepted=None):
        self.depth = 1 + max((change.depth for _text, change in old if change is not None), default=0)
        if self.depth > NESTED:                     # le même mot réécrit tour à tour : le plus ancien n'a plus d'auteur
            old, self.depth = [(_text(old), None)], 1
        self.author, self.at, self.size, self.old = author, at, size, old
        self.members, self.accepted = members, accepted
        self.id = '{}.{}'.format(*members[0])       # et ce qu'il dit, une fois l'état connu (`_named`)


def _push(out: list, n: int, change):
    if change is None and not n:
        return
    if out and out[-1][1] is change:
        out[-1][0] += n
    else:
        out.append([n, change])


def _text(old: list) -> str:
    return ''.join(text for text, _change in old)


def _settled(old: list, now: str):
    """Les morceaux d'origine quand le passage est REVENU à ce qu'il remplaçait — au besoin à ce que
    remplaçait ce qu'il remplace —, None sinon."""
    for _depth in range(12):
        if _text(old) == now:
            return old
        opened = []
        for text, change in old:
            opened += change.old if change is not None and change.size == len(text) else [(text, change)]
        if opened == old:
            return None
        old = opened
    return None


def _grouped(pieces: list, ops: list, author: str, accepted: dict) -> list:
    """Les différences d'un geste, `[début, fin, début', fin', neutre, rangs]` : celles qui tombent dans un même
    passage déjà écrit par `author` n'en font qu'une — ce passage est repris d'un bloc."""
    own, at = [], 0
    for size, change in pieces:
        if change is not None and change.author == author and change.accepted is None and change.size == size:
            own.append((at, at + size))
        at += size
    starts, out = [start for start, _end in own], []
    for rank, (i1, i2, j1, j2, neutral) in enumerate(ops):
        last = out[-1] if out else None
        if last and own and not last[4] and not accepted.get(str(rank)) and not accepted.get(str(last[5][-1])):
            k = bisect.bisect_right(starts, last[1]) - 1
            if k >= 0 and own[k][1] >= i1:
                last[1], last[3] = i2, j2
                last[5].append(rank)
                continue
        out.append([i1, i2, j1, j2, neutral, [rank]])
    # Un mot repris AU MILIEU de son propre passage : le passage entier est repris, il ne se coupe pas en trois.
    for n, (i1, i2, j1, j2, neutral, ranks) in enumerate(out):
        k = bisect.bisect_right(starts, i1) - 1
        if neutral or k < 0 or own[k][1] < i2 or accepted.get(str(ranks[0])):
            continue
        low, high = own[k]
        if (n and out[n - 1][1] > low) or (n + 1 < len(out) and out[n + 1][0] < high):
            continue
        out[n][:4] = [low, high, j1 - (i1 - low), j2 + (high - i2)]
    return out


def advance(pieces: list, before: str, after: str, ops: list, author: str, at, seq: int, accepted: dict) -> list:
    """Les morceaux `[longueur, Change|None]` de `after`, d'après ceux de `before` et les différences `ops`
    écrites par `author`. `accepted` : `{rang de la différence: [qui, quand]}` du geste. Pure."""
    queue, out = [list(piece) for piece in pieces if piece[0] or piece[1] is not None], []
    queue.reverse()
    pos = 0

    def take(n):
        """Les morceaux de ce qui va jusqu'à `n` caractères plus loin — sans les retraits posés à la fin."""
        nonlocal pos
        taken = []
        while n > 0:
            size, change = queue.pop()
            if size > n:
                queue.append([size - n, change])
                size = n
            taken.append((before[pos:pos + size], change))
            pos += size
            n -= size
        return taken

    def mine(piece):
        size, change = piece
        return (change is not None and change.author == author and change.accepted is None
                and new_accepted is None and change.size == size)

    for i1, i2, j1, j2, neutral, ranks in _grouped(pieces, ops, author, accepted):
        new_accepted = accepted.get(str(ranks[0]))
        for text, change in take(i1 - pos):
            _push(out, len(text), change)
        if neutral:
            held = take(i2 - i1)
            owner = held[0][1] if held else None
            if owner is not None:
                owner.size += (j2 - j1) - (i2 - i1)
            _push(out, j2 - j1, owner)
            continue
        old, joined, left = [], [], 0
        # Ce que la même personne vient d'écrire juste avant : un seul passage.
        if out and mine(out[-1]):
            left, change = out.pop()
            old += change.old
            joined.append(change)
        while queue and not queue[-1][0]:                       # un retrait posé exactement ici
            if not mine(queue[-1]):
                _push(out, 0, queue.pop()[1])
                continue
            change = queue.pop()[1]
            old += change.old
            joined.append(change)
        remaining = i2 - i1
        while remaining > 0:
            if mine(queue[-1]) and queue[-1][0] <= remaining:
                size, change = queue.pop()
                old += change.old
                joined.append(change)
                pos += size
                remaining -= size
            elif mine(queue[-1]):                                # la fin de son propre passage reste : il est repris entier
                size, change = queue.pop()
                old += change.old
                joined.append(change)
                pos += size
                right, remaining = size - remaining, 0
                break
            elif not queue[-1][0]:                               # un retrait d'un autre, à l'intérieur
                old.append(('', queue.pop()[1]))
            else:
                (piece,) = take(min(remaining, queue[-1][0]))
                old.append(piece)
                remaining -= len(piece[0])
        else:
            right = 0
        if not right and queue and mine(queue[-1]):
            right, change = queue.pop()
            pos += right
            old += change.old
            joined.append(change)
        now = after[j1 - left:j2 + right]
        home = _settled(old, now)
        if home is not None:
            for text, change in home:
                _push(out, len(text), change)
            continue
        members = [m for change in joined for m in change.members] + [(seq, rank) for rank in ranks]
        _push(out, len(now), Change(author, at, len(now), old, sorted(members), new_accepted))
    for text, change in take(len(before) - pos):
        _push(out, len(text), change)
    while queue:
        _push(out, *queue.pop())
    return out


def author_of(user_id, place: str, gesture=None) -> str:
    """La clé d'un auteur : `ai` pour l'assistant — son geste le reste une fois descendu sur la version de quelqu'un
    (`by_assistant`) —, `u<compte>` pour une personne, `?` pour un compte disparu."""
    return 'ai' if place == 'assistant' or (gesture or {}).get('by_assistant') else f'u{user_id}' if user_id else '?'


def signature(rows: list) -> str:
    """Ce qui fait qu'un rejeu déjà fait vaut encore : les mêmes gestes, les mêmes accords."""
    import hashlib
    held = json.dumps([(row[0], row[1], row[2], (row[4] or {}).get('accepted')) for row in rows], sort_keys=True)
    return hashlib.sha1(held.encode('utf-8')).hexdigest()


def replay(text: str, rows: list, kind: str, known: dict = None) -> list:
    """Les morceaux de l'état présent `text`, d'après les gestes `rows` (`[(rang, compte, lieu, date, geste)]`,
    dans l'ordre). Remonte la chaîne des différences tant que leurs empreintes se suivent. `known` : un rejeu
    déjà fait, `{count, signature, state, pieces}` — seuls les gestes d'après lui se rejouent. Pure."""
    from wama.common.services.card_history import _digest
    chain, state, pieces = [], text, None
    expected = _digest(text)
    held = known if known and known['count'] <= len(rows) and known['signature'] == signature(rows[:known['count']]) else None
    for row in reversed(rows):
        if held and len(rows) - len(chain) == held['count'] and state == held['state']:
            pieces = [list(piece) for piece in held['pieces']]
            break
        patch = (row[4] or {}).get('patch') or {}
        sha = patch.get('sha') or ['', '']
        at, new = int(patch.get('at') or 0), patch.get('new', '')
        if sha[1] != expected or state[at:at + len(new)] != new:
            break
        state = state[:at] + patch.get('old', '') + state[at + len(new):]
        expected = sha[0]
        chain.append(row)
    pieces = pieces or [[len(state), None]]
    for seq, user_id, place, at, gesture in reversed(chain):
        patch = gesture['patch']
        after = state[:patch['at']] + patch.get('new', '') + state[patch['at'] + len(patch.get('old', '')):]
        whole = gesture.get('back')                              # « remettre l'ancien » : ce passage-là, d'un bloc
        ops = ([[whole[0], whole[0] + whole[1], whole[0], whole[0] + whole[2], False]] if whole
               else differences(state, after, kind))
        pieces = advance(pieces, state, after, ops, author_of(user_id, place, gesture), at, seq, gesture.get('accepted') or {})
        state = after
    return pieces


# ── Une donnée : du texte de l'historique aux chemins de la valeur ───────────────────────────────

def leaves(raw: str):
    """Les feuilles d'une donnée écrite en JSON canonique : `(chemin, début, fin, est un texte)` — un texte
    sans ses guillemets. Pure."""
    stack, key_next = [], False
    for m in _LEX.finditer(raw):
        token = m.group()
        if token in '[{':
            stack.append([token, 0 if token == '[' else None])
            key_next = token == '{'
        elif token in ']}':
            stack.pop()
            key_next = False
        elif token == ',':
            if stack[-1][0] == '[':
                stack[-1][1] += 1
            else:
                key_next = True
        elif token == ':':
            key_next = False
        elif key_next:
            stack[-1][1] = json.loads(token)
        else:
            string = token[0] == '"'
            yield ([step for _open, step in stack], m.start() + string, m.end() - string, string)


def _units(raw: str, offsets: list) -> list:
    """Des places dans un texte écrit en JSON, rendues en places dans le texte LU — comptées comme le
    navigateur (unités UTF-16)."""
    out, at, read = [], 0, 0
    wanted = iter(sorted(set(offsets)))
    found, target = {}, next(wanted, None)
    for m in _ESCAPED.finditer(raw):
        while target is not None and target <= at:
            found[target] = read
            target = next(wanted, None)
        if target is None:
            break
        at = m.end()
        read += 2 if ord(m.group()[0]) > 0xFFFF else 1
    while target is not None:
        found[target] = read
        target = next(wanted, None)
    for offset in offsets:
        out.append(found[offset])
    return out


def _plain_units(text: str, offsets: list) -> list:
    if text.isascii():
        return list(offsets)
    wide = [i for i, c in enumerate(text) if ord(c) > 0xFFFF]
    return [offset + bisect.bisect_left(wide, offset) for offset in offsets]


def _unquoted(raw: str) -> str:
    try:
        return json.loads(f'"{raw}"')
    except ValueError:
        return raw


def _said_value(raw: str) -> str:
    """Une feuille qui n'est pas un texte, dite à une personne."""
    return {'true': 'oui', 'false': 'non', 'null': '—'}.get(raw, raw)


def readable(raw: str) -> str:
    """Les mots d'un morceau de donnée (un segment ajouté, une étiquette) : ses textes, sans l'écriture."""
    if '": ' not in raw:
        return _unquoted(raw)
    found = re.findall(r': "((?:[^"\\]|\\.)*)"', raw)
    return ' '.join(_unquoted(one) for one in found if one)


def _short(text: str, limit: int = SHOWN) -> str:
    text = str(text)
    return text if len(text) <= limit else text[:limit - 1] + '…'


def _leaf_at(found: list, starts: list, start: int, end: int):
    """La feuille de `found` qui contient tout le passage `[start, end)`, None s'il en déborde."""
    i = bisect.bisect_right(starts, start) - 1
    return found[i] if i >= 0 and end <= found[i][2] else None


# ── Dire une différence en une phrase ────────────────────────────────────────────────────────────

def _phrase(old: str, new: str, what: str = '') -> str:
    old, new = _short(' '.join(old.split()), 60), _short(' '.join(new.split()), 60)
    head = f'{what} : ' if what else ''
    if old and new:
        return f'{head}« {old} » → « {new} »'
    return f'{head}ajouté « {new} »' if new else f'{head}retiré « {old} »' if old else ''


def sentence(before: str, after: str, kind: str = 'text') -> str:
    """Ce qu'un enregistrement a changé, en une phrase courte, pour l'historique et la page « Partages » : le
    premier passage qui se lit, et combien d'autres. '' quand rien ne se dit. Pure."""
    from wama.common.services.card_history import changed_span
    start, end_b, end_a = changed_span(before, after)
    if end_b - start + end_a - start > REWRITTEN:       # dite pendant l'écriture : jamais un long calcul
        return 'une grande partie réécrite'
    ops = [op for op in differences(before, after, kind) if not op[4]]
    told = []
    if kind == 'text':
        told = [(0, _phrase(before[a:b], after[c:d])) for a, b, c, d, _n in ops[:20]]
    elif ops:
        now, was = list(leaves(after)), list(leaves(before))
        now_at, was_at = [leaf[1] for leaf in now], [leaf[1] for leaf in was]
        for a, b, c, d, _n in ops[:20]:
            leaf, former = _leaf_at(now, now_at, c, d), _leaf_at(was, was_at, a, b)
            if leaf and former:
                name = next((step for step in reversed(leaf[0]) if isinstance(step, str)), '')
                word = '' if name == 'text' else WORDS.get(name, name)
                if leaf[3] and former[3]:
                    told.append((0 if name == 'text' else 1, _phrase(_unquoted(before[a:b]), _unquoted(after[c:d]), word)))
                else:
                    told.append((2, _phrase(_said_value(before[former[1]:former[2]]),
                                            _said_value(after[leaf[1]:leaf[2]]), word)))
            else:
                told.append((1, _phrase(readable(before[a:b]), readable(after[c:d]))))
    told = [one for one in told if one[1]]
    if not told:
        return ''
    more = len(ops) - 1
    return min(told, key=lambda one: one[0])[1] + (f' (et {more} autre{"s" if more > 1 else ""})' if more else '')


# ── Ce que la page montre ────────────────────────────────────────────────────────────────────────

def _spans(pieces: list) -> list:
    out, at = [], 0
    for size, change in pieces:
        if change is not None:
            out.append((at, at + size, change))
        at += size
    return out


def _rows(card, field: str) -> list:
    from wama.common.models import CardGesture
    from wama.common.services import card_history
    if not card_history.ready():
        return []
    rows = (card_history._rows(card).filter(target=card_history.edit_target(field),
                                            state__in=(CardGesture.FROZEN, CardGesture.DONE))
            .order_by('-seq').values_list('seq', 'user_id', 'place', 'created_at', 'gesture')[:REPLAYED + REPLAY_STEP])
    rows = list(rows)[::-1]
    if len(rows) == REPLAYED + REPLAY_STEP:
        first = -(-rows[0][0] // REPLAY_STEP) * REPLAY_STEP
        rows = [row for row in rows if row[0] >= first]
    return rows


def _named(text: str, spans: list) -> list:
    """`spans`, chaque changement nommé par son premier geste ET par ce qu'il dit : si son auteur a continué, c'est un
    autre nom — on n'accepte ni ne défait ce qu'on n'a pas lu."""
    from django.utils.crypto import salted_hmac
    said = {}
    for start, end, change in spans:
        said.setdefault(id(change), (change, []))[1].append(text[start:end])
    for change, parts in said.values():
        # Signé : ce qui a été retiré ne se devine pas depuis le nom.
        held = salted_hmac('edit-change', '\0'.join((_text(change.old), *parts)).encode('utf-8', 'surrogatepass')).hexdigest()
        change.id = '{}.{}-{}'.format(*change.members[0], held[:8])
    return spans


def _state(card, field: str, value) -> tuple:
    """`(texte, sorte, passages)` de l'état présent du champ : `passages` = `[(début, fin, Change)]`."""
    from wama.common.surface_views import _history_text
    text, kind = _history_text(value), 'text' if isinstance(value, str) else 'json'
    rows = _rows(card, field)
    if not rows:
        return text, kind, []
    if len(rows) < KEPT_FROM:
        return text, kind, _named(text, _spans(replay(text, rows, kind)))
    from django.core.cache import cache
    key = f'wama:edit-replay:{card._meta.label}:{card.pk}:{field}'
    pieces = replay(text, rows, kind, cache.get(key))
    cache.set(key, {'count': len(rows), 'signature': signature(rows), 'state': text, 'pieces': pieces}, 3600)
    return text, kind, _named(text, _spans(pieces))


def _people(keys, viewer) -> dict:
    from django.contrib.auth import get_user_model
    ids = {int(key[1:]) for key in keys if key[0] == 'u'}
    names = {u.pk: u.get_full_name() or u.username for u in get_user_model().objects.filter(pk__in=ids)}
    out = {}
    for key in keys:
        pk = int(key[1:]) if key[0] == 'u' else None
        out[key] = {'key': key, 'name': 'Assistant' if key == 'ai' else names.get(pk, 'Un ancien compte'),
                    'me': pk is not None and pk == getattr(viewer, 'pk', None)}
    return out


def told(card, field: str, value, viewer, since=None, *, removed: bool = False) -> dict:
    """Qui a écrit quoi dans `value`, l'état présent du champ `field` : `{people, changes, marks}`.
      • `people` : `[{key, name, me, colour, count}]`, dans l'ordre de leur première modification — la même
        couleur (1 à 8) pour tout le monde ;
      • `changes` : `{id: {by, at, old, new, whole, accepted, fresh, placed, quiet}}` — `whole` : le passage est
        d'un seul tenant, l'ancien peut être remis ; `fresh` : écrit par un autre depuis `since` ; `quiet` : un
        état de relecture (`STATES`), montré sans être compté ; `removed=False` (qui ne peut pas corriger) : sans ce
        qui a été retiré, qui n'est plus dans ce qu'on lui montre ;
      • `marks` : `[{path, runs: [[début, fin, id]]}]` pour un texte, `[{path, id}]` pour une autre valeur."""
    text, kind, spans = _state(card, field, value)
    parts, changes = {}, {}
    for start, end, change in spans:
        parts.setdefault(change.id, []).append((start, end))
    order = {}
    for change in sorted({id(c): c for _s, _e, c in spans}.values(), key=lambda c: c.members[0]):
        order.setdefault(change.author, len(order) % 8 + 1)
    marks = []
    if kind == 'text':
        if spans:
            flat = _plain_units(text, [n for start, end, _c in spans for n in (start, end)])
            marks.append({'path': [], 'runs': [[flat[2 * i], flat[2 * i + 1], change.id]
                                               for i, (_s, _e, change) in enumerate(spans)]})
        placed, single, states = set(parts), {}, {}
    else:
        placed, single, states = set(), {}, {}
        found = list(leaves(text)) if spans else []
        starts = [leaf[1] for leaf in found]
        per_leaf = {}
        for start, end, change in spans:
            i = max(0, bisect.bisect_right(starts, start) - 1)
            only = _leaf_at(found, starts, start, end)
            if only:
                single[change.id] = only
            while i < len(found) and found[i][1] <= end:
                _path, lo, hi, string = found[i]
                if (start < hi and end > lo) or (start == end and lo <= start <= hi and string):
                    per_leaf.setdefault(i, []).append((max(start, lo), min(end, hi), change))
                    placed.add(change.id)
                    states.setdefault(change.id, set()).add(_path[-1] in STATES if _path else False)
                i += 1
        for i in sorted(per_leaf):
            path, lo, hi, string = found[i]
            if string:
                flat = _units(text[lo:hi], [n - lo for start, end, _c in per_leaf[i] for n in (start, end)])
                marks.append({'path': path, 'runs': [[flat[2 * n], flat[2 * n + 1], change.id]
                                                     for n, (_s, _e, change) in enumerate(per_leaf[i])]})
            else:
                marks.append({'path': path, 'id': max((c for _s, _e, c in per_leaf[i]), key=lambda c: c.members[-1]).id})
    people = _people(list(order), viewer)
    for key, colour in order.items():
        people[key].update(colour=colour, count=0)
    for start, end, change in spans:
        if change.id in changes:
            continue
        old, new = _text(change.old), ''.join(text[a:b] for a, b in parts[change.id])
        if kind == 'json':
            leaf = single.get(change.id)
            if leaf and not leaf[3]:
                old = _said_value(text[leaf[1]:start] + old + text[end:leaf[2]])
                new = _said_value(text[leaf[1]:leaf[2]])
            else:
                old, new = readable(old), readable(new)
        quiet = states.get(change.id) == {True} or (kind == 'json' and change.id not in placed and not old and not new)
        fresh = bool(since and change.at > since and not people[change.author]['me'])
        changes[change.id] = {'by': change.author, 'at': change.at.isoformat(timespec='seconds'), 'old': _short(old) if removed else '',
                              'new': _short(new), 'whole': len(parts[change.id]) == 1,
                              'placed': change.id in placed, 'fresh': fresh, 'quiet': quiet,
                              'accepted': _accepted_said(change.accepted)}
        people[change.author]['count'] += change.accepted is None and not quiet
    return {'people': list(people.values()), 'changes': changes, 'marks': marks}


def _accepted_said(accepted):
    return None if accepted is None else {'by': accepted[0], 'at': accepted[1]}


# ── Trancher ─────────────────────────────────────────────────────────────────────────────────────

def decide(card, field: str, value, ids, user, *, accept: bool = True) -> tuple:
    """ACCEPTE (ou, `accept=False`, rouvre) les changements `ids` de l'état présent, ceux qu'on a lus. L'accord se
    range sur les gestes qui les ont faits. À appeler la card verrouillée. Rend combien ont changé d'état, et combien
    d'`ids` ne désignent plus rien (leur auteur a continué depuis)."""
    from django.utils import timezone

    from wama.common.services import card_history
    _text_now, _kind, spans = _state(card, field, value)
    by_id = {change.id: change for _s, _e, change in spans}
    if not any(one in by_id for one in ids):
        raise ValueError("Ce passage a changé depuis : relisez-le avant d'en décider.")
    picked = [c for c in by_id.values() if c.id in ids and (c.accepted is None) == accept]
    if not accept:                          # accepté d'un bloc, rouvert d'un bloc : écrit en plusieurs fois, il se relit en morceaux
        together = {tuple(c.accepted[2:]) for c in picked} - {()}
        picked += [c for c in by_id.values() if c.accepted and tuple(c.accepted[2:]) in together and c not in picked]
    said = [user.get_full_name() or user.username, timezone.now().isoformat(timespec='seconds')]
    wanted = {}
    for change in picked:
        for seq, rank in change.members:
            wanted.setdefault(seq, {})[str(rank)] = [*said, change.id]
    for row in card_history._rows(card).filter(target=card_history.edit_target(field), seq__in=wanted):
        held = dict(row.gesture.get('accepted') or {})
        for rank in wanted[row.seq]:
            if accept:
                held[rank] = wanted[row.seq][rank]
            else:
                held.pop(rank, None)
        row.gesture = {**row.gesture, 'accepted': held}
        row.save(update_fields=['gesture'])
    if picked:
        touched(card)
    return len(picked) if accept else len({tuple(c.accepted[2:]) or c.id for c in picked}), sum(one not in by_id for one in ids)


def put_back(card, field: str, value, change_id: str):
    """La valeur où le changement `change_id` rend ce qu'il remplaçait, et la plage `[début, longueur, longueur']`
    que le geste garde (`back`). Lève `ValueError` en disant pourquoi quand ce n'est plus possible."""
    text, kind, spans = _state(card, field, value)
    held = [(start, end, change) for start, end, change in spans if change.id == change_id]
    if not held:
        raise ValueError("Ce passage a changé depuis : il n'y a plus rien à remettre.")
    if len(held) > 1:
        raise ValueError("Quelqu'un a écrit depuis à l'intérieur de ce passage : reprenez-le à la main, ou "
                         "revenez en arrière dans l'historique.")
    start, end, change = held[0]
    old = _text(change.old)
    back = text[:start] + old + text[end:]
    if kind == 'text':
        return back, [start, end - start, len(old)]
    try:
        return json.loads(back), [start, end - start, len(old)]
    except ValueError:
        raise ValueError("Ce passage ne se remet pas seul : revenez en arrière dans l'historique.") from None


# ── Suivre en direct ─────────────────────────────────────────────────────────────────────────────

def _stamp_key(card) -> str:
    return f'wama:edit-authors:{card._meta.label}:{card.pk}'


def touched(card) -> None:
    """Un accord posé ou rouvert ne laisse pas de geste : les pages ouvertes l'apprennent par cette marque."""
    import time

    from django.core.cache import cache
    cache.set(_stamp_key(card), time.time(), 24 * 3600)


def mark(card) -> str:
    """La marque du dernier mouvement de ce que les pages d'édition montrent de cette card — un geste fait,
    défait ou rétabli, un accord. Une page qui l'a déjà n'a rien à relire. Une requête."""
    from django.core.cache import cache
    from django.db.models import Max

    from wama.common.services import card_history
    if not card_history.ready():
        return ''
    top = card_history._rows(card).filter(target__startswith=card_history.EDIT_PREFIX).aggregate(
        top=Max('acted'), last=Max('created_at'))
    return f'{top["top"] or 0}:{top["last"].timestamp() if top["last"] else 0}:{cache.get(_stamp_key(card)) or 0}'


#: Combien de temps on retient la dernière visite d'une page d'édition.
VISIT_S = 180 * 24 * 3600


def visited(card, user, page: str):
    """La visite d'AVANT de `user` sur cette page (None la première fois), et celle-ci est notée."""
    from django.core.cache import cache
    from django.utils import timezone
    key = f'wama:edit-visit:{card._meta.label}:{card.pk}:{page}:{user.pk}'
    before = cache.get(key)
    cache.set(key, timezone.now(), VISIT_S)
    return before
