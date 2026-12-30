"""
De quoi une erreur par mot est FAITE — sa nature, et le taux « cohérence » à côté du « verbatim ».

Demande de Fabien (2026-12-28) : *« Comment distinguer un vrai mot manquant d'un mot de liaison, une
hésitation, une onomatopée, etc pour la distinction verbatim/cohérence ? »*. Le WER (`text_metrics`)
compte un « euh » oublié comme un nom propre perdu. C'est juste pour un verbatim ; ça ne dit pas si le
SENS est là.

CE QUE CE MODULE FAIT :
  • il range chaque erreur du WER — les mêmes opérations, le même compte — sous UNE nature
    (`error_natures`) : la somme des natures est toujours le nombre d'erreurs du WER ;
  • il rend les taux DÉRIVÉS (`RATES`, 2026-12-30), chacun déclaré par ce qu'il compte :
      – « cohérence » : sans hésitations, onomatopées, répétitions immédiates, phrases écrites un peu
        plus loin ni graphies admises. Les acquiescements y RESTENT (un « oui » qui répond à une
        question est une information) et se lisent à part, dans leur nature ;
      – « parole claire » : la même chose sans les acquiescements, là où UNE seule personne parle. Il
        demande une référence horodatée ;
    un taux est toujours la somme des natures qu'il compte, sur les mots de la référence qu'il compte ;
  • il dit si deux textes ne diffèrent que d'un PETIT ÉCART (`only_minor`), pour trier les propositions
    et l'accord des versions d'une page de correction.

CE QU'IL NE FAIT PAS : il ne change pas le WER (`text_v2` reste le verbatim) et n'est pas une échelle
de modèle — aucun tirage ne le lit. Un taux « cohérence » ne se compare ni au verbatim d'un autre
moteur, ni à un banc tiers.

LES MOTS DE LIAISON NE S'ÉCARTENT JAMAIS EN BLOC : « pas », « sans », « ne » en sont, et leur perte
inverse le sens.

Le VOCABULAIRE est déclaré par langue (`VOCABULARIES`), écrit à la main et PROVISOIRE : il s'étend
d'un mot trouvé ; l'étendre change les comptes, donc change `VOCABULARY_VERSION`. Une langue non
déclarée n'est pas classée (`None`) — jamais avec les mots d'une autre.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Mapping, NamedTuple, Optional, Sequence

from wama.common.services.text_metrics import comparable_words

#: Version des listes et des règles : une mesure gardée sous une autre version se recalcule.
#: `speech_v2` (2026-12-29) : un vrai mot écrit « euh » compte pour ce mot ; un mot dit deux fois et perdu
#: les deux fois est un mot perdu ; une hésitation déplacée ou voisine d'une erreur reste une hésitation, et
#: n'empêche pas de voir une répétition (« je euh je ») ; « mm » après un nombre est une unité.
#: `speech_v3` (2026-12-30) : une phrase écrite un peu plus loin et une graphie admise ont leur nature
#: (chacune comptait comme des mots faux), et le taux « parole claire » s'ajoute.
VOCABULARY_VERSION = 'speech_v3'

HESITATION = 'hesitation'
REPETITION = 'repetition'
ACKNOWLEDGEMENT = 'acknowledgement'
EQUIVALENT = 'equivalent'
MOVED = 'moved'
SPELLING = 'spelling'
LINK = 'link'
MISSING = 'missing_passage'
LOOP = 'loop'
CONTENT = 'content'

#: Les natures, de la plus bénigne à la plus grave — l'ordre d'affichage.
NATURES = (
    (HESITATION, 'Hésitations, onomatopées'),
    (REPETITION, 'Répétitions'),
    (EQUIVALENT, 'Même mot, autre graphie admise'),
    (MOVED, 'Même phrase, écrite un peu plus loin'),
    (ACKNOWLEDGEMENT, 'Acquiescements, mots d’appui'),
    (SPELLING, 'Même mot, écrit autrement'),
    (LINK, 'Mots de liaison'),
    (MISSING, 'Passages manquants'),
    (LOOP, 'Mot répété en boucle par le moteur'),
    (CONTENT, 'Mots porteurs de sens'),
)
NATURE_LABELS = dict(NATURES)

#: Un PETIT ÉCART entre deux textes (`only_minor`, `contradicted`) — la règle des propositions et de
#: l'accord des versions, pas celle d'un taux : là, une graphie ou une place se choisit, donc se montre.
MINOR_NATURES = (HESITATION, REPETITION)

COHERENCE_RATE, CLEAR_RATE = 'coherence', 'clear_speech'


@dataclass(frozen=True)
class Rate:
    """Un taux d'erreur par mot, DÉCLARÉ par ce qu'il ne compte pas."""

    key: str
    label: str
    #: Son nom court, sur la ligne d'un lot et en tête de colonne.
    short: str
    #: Ce qu'il dit, en une phrase : l'infobulle du lot et la légende du tableau.
    hint: str
    ignored: tuple = ()
    #: Ne compte que les mots dits par une seule personne à la fois (demande une référence horodatée).
    single_voice: bool = False

    def counts(self, nature: str) -> bool:
        return nature not in self.ignored


#: Les taux dérivés du compte strict. Le « verbatim » n'en est pas un : c'est le WER lui-même, qui compte
#: toutes les natures.
RATES = (
    Rate(CLEAR_RATE, 'Parole claire (une personne à la fois)', 'parole claire',
         'Là où une seule personne parle, sans hésitations, répétitions, acquiescements, graphies admises '
         'ni phrases écrites un peu plus loin.',
         ignored=(HESITATION, REPETITION, EQUIVALENT, MOVED, ACKNOWLEDGEMENT), single_voice=True),
    Rate(COHERENCE_RATE, 'Taux d’erreur par mot, cohérence', 'cohérence',
         'Sans hésitations, onomatopées, répétitions, graphies admises ni phrases écrites un peu plus loin ; '
         'les acquiescements restent comptés.',
         ignored=(HESITATION, REPETITION, EQUIVALENT, MOVED)),
)
RATE_BY_KEY = {rate.key: rate for rate in RATES}

#: Un passage manquant : autant de mots de suite, dits et absents du résultat.
MISSING_RUN = 5
#: Deux mots dont l'écriture se ressemble autant sont le même mot écrit autrement (accord, terminaison).
SPELLING_RATIO = 75
#: Une répétition immédiate porte sur 1 à 3 mots (« je je », « c'est c'est »).
REPEAT_SPAN = 3
#: Dit autant de fois de suite, ce n'est plus de la parole, c'est un moteur qui boucle : toujours compté.
#: Mesuré le 2026-12-28 : aucune des références (3 réunions, 3 entretiens) ne répète plus de 8 fois ;
#: Canary a écrit « la » 391 fois de suite, que « cohérence » effaçait (42,5 % → 26,6 %).
LOOP_TIMES = 10
#: Une phrase DÉPLACÉE : au moins deux mots de suite, dont un qui porte du sens, perdus ici et écrits à
#: moins de tant de mots de là. Mesuré le 2026-12-30 : quand deux personnes se répondent, le moteur écrit
#: l'une après l'autre ce que la référence entrelace ; chaque mot comptait DEUX erreurs.
MOVED_RUN, MOVED_REACH = 2, 40


@dataclass(frozen=True)
class Vocabulary:
    """Les mots d'une langue qui ne portent pas, seuls, le sens d'une phrase. Écrits comme
    `comparable_words` les rend : minuscules, élisions coupées (« l'été » → « l », « été »)."""

    hesitations: frozenset
    acknowledgements: frozenset
    link_words: frozenset
    #: Doubles qui sont de la grammaire, pas une répétition (« nous nous sommes »).
    real_doubles: frozenset = frozenset()
    #: Écrits comme une hésitation, mais des UNITÉS juste après un nombre (« 50 mm », « 3 ha »).
    units: frozenset = frozenset()
    language: str = ''
    #: {graphie: sa forme commune} : deux façons admises d'écrire LE MÊME mot. Un mot prononcé autrement
    #: (« ouais » pour « oui ») ou accordé autrement n'en est pas une.
    variants: Mapping[str, str] = field(default_factory=dict)


def _words(text: str) -> frozenset:
    return frozenset(text.split())


def _variants(*groups: str) -> dict:
    """« événement évènement » : des graphies d'un même mot, la première étant la forme commune."""
    return {word: group.split()[0] for group in groups for word in group.split()}


VOCABULARIES = {
    'fr': Vocabulary(
        hesitations=_words('euh heu euhm hum hm hmm mh mhm mm mmh ah oh eh hé ha ouh ouf pff pfff hop bah'),
        acknowledgements=_words('ouais oui ok okay accord ben hein quoi voilà bon enfin bref'),
        link_words=_words(
            'le la les l un une des de du d à au aux et ou en y que qu qui dont il ils elle elles on je j tu '
            't me m te se s nous vous lui leur leurs ce c ça cela cet cette ces mon ma mes ton ta tes son sa '
            'ses notre nos votre vos est a ai as ont sont était dans sur sous chez entre vers par pour avec '
            'sans si mais donc or '
            'ni car ne n pas plus alors là puis comme où très'),
        real_doubles=_words('nous vous faire'), units=_words('mm ha'), language='fr',
        # Les petits nombres : `text2num` laisse en lettres un « deux » isolé, le moteur écrit « 2 ».
        variants=_variants('événement évènement', 'événements évènements', 'etc etcetera etcétéra', 'km kilomètre kilomètres',
                           'energy nrj', '1e premier 1er', '1re première 1ère', '2 deux', '3 trois', '4 quatre',
                           '5 cinq', '6 six', '7 sept', '8 huit', '9 neuf', '10 dix')),
    'en': Vocabulary(
        hesitations=_words('uh um uhm er erm hm hmm mm mhm ah oh huh'),
        acknowledgements=_words('yeah yep yes ok okay'),
        link_words=_words(
            'the a an of to and or but in on at by for with from as if so than that this these those it its '
            'i you he she we they me him her us them my your his our their is are was were be been am do '
            'does did have has had not no s t re ve ll d m there'),
        real_doubles=_words('that had'), units=_words('mm'), language='en',
        variants=_variants('etc etcetera', 'km kilometer kilometers kilometre kilometres', '2 two', '3 three', '4 four',
                           '5 five', '6 six', '7 seven', '8 eight', '9 nine', '10 ten')),
}


def vocabulary_of(language: Optional[str]) -> Optional[Vocabulary]:
    """Le vocabulaire déclaré d'une langue (« fr », « fr-FR »), None si elle n'en a pas."""
    return VOCABULARIES.get((language or '').replace('_', '-').split('-')[0].lower())


# ── Les règles ──────────────────────────────────────────────────────────────────────────────

#: « 20e », « 20ème », « 20ième » : le même ordinal.
_ORDINAL = re.compile(r'^(\d+)(?:e|è|[eè]me|i[eè]me)$')


def _common_form(word: str, vocabulary: Vocabulary) -> str:
    """La forme commune d'un mot : deux mots qui la partagent sont le même, écrit de deux façons admises."""
    return vocabulary.variants.get(word) or _ORDINAL.sub(r'\1e', word)


def _moved(reference: Sequence[str], result: Sequence[str], operations: Sequence['_Op'],
           vocabulary: Vocabulary) -> tuple:
    """`(places de la référence, places du résultat)` des mots d'une phrase DÉPLACÉE : une suite perdue ici
    et ajoutée, mot pour mot, un peu plus loin. Chaque mot ajouté ne sert qu'une fois, et la plus longue
    suite l'emporte. Des mots de liaison seuls (« et de ») n'en sont pas une : ils se retrouvent partout."""
    written_at = {op.src_pos: op.dest_pos for op in operations if op.tag != 'insert'}
    added = {op.dest_pos for op in operations if op.tag != 'delete'}
    light = vocabulary.link_words | vocabulary.hesitations | vocabulary.acknowledgements
    places = {}
    for at in sorted(added):
        places.setdefault(result[at], []).append(at)
    from_, to = set(), set()
    for start in sorted(written_at):
        if start in from_:
            continue
        best = (0, 0)
        for there in places.get(reference[start], ()):
            if abs(there - written_at[start]) > MOVED_REACH:
                continue
            size = 0
            while (start + size in written_at and start + size not in from_ and there + size in added
                   and there + size not in to and reference[start + size] == result[there + size]):
                size += 1
            best = max(best, (size, -there))
        size, there = best[0], -best[1]
        if size >= MOVED_RUN and any(word not in light for word in reference[start:start + size]):
            from_.update(range(start, start + size))
            to.update(range(there, there + size))
    return from_, to


def _hesitations(words: Sequence[str], vocabulary: Vocabulary) -> frozenset:
    """Les PLACES des hésitations et onomatopées. « mm » qui suit un nombre (en chiffres ou en lettres) est
    une unité, donc un vrai mot : dans le doute, un mot se montre, il ne se masque pas."""
    found, before = set(), ''
    for at, word in enumerate(words):
        if word in vocabulary.hesitations and not (word in vocabulary.units and before and all(
                part.isdigit() for part in comparable_words(before, vocabulary.language))):
            found.add(at)
        else:
            before = word
    return frozenset(found)


def _same_twice(words: Sequence[str], at: int, span: int, vocabulary: Vocabulary) -> bool:
    """`words[at:at+span]` est-il dit deux fois de suite, sans que ce soit de la grammaire ni un
    nombre (« 2 2 » est un numéro, pas une hésitation) ?"""
    first = words[at:at + span]
    if at < 0 or len(first) < span or list(first) != list(words[at + span:at + 2 * span]):
        return False
    if any(word.isdigit() for word in first):
        return False
    return not (span == 1 and first[0] in vocabulary.real_doubles)


def _repeated(words: Sequence[str], at: int, vocabulary: Vocabulary, gone: frozenset = frozenset()) -> bool:
    """Le mot `at` appartient-il à une répétition immédiate — l'une ou l'autre des deux fois ?
    L'alignement peut retirer la première comme la seconde. `gone` : les places que l'autre texte n'a pas ;
    quand il n'a AUCUNE des fois où le mot est dit, la première est un mot perdu, pas une répétition."""
    for span in range(1, REPEAT_SPAN + 1):
        if any(_same_twice(words, start, span, vocabulary) for start in range(at - 2 * span + 1, at + 1)):
            first = last = at
            while first >= span and words[first - span] == words[at]:
                first -= span
            while last + span < len(words) and words[last + span] == words[at]:
                last += span
            if at != first or any(place not in gone for place in range(first, last + 1, span)):
                return True
    return False


def _spoken(words: Sequence[str], vocabulary: Vocabulary) -> tuple:
    """`(mots, {place: rang})` sans les hésitations : « je euh je pense » répète « je », comme pour
    `coherent_words`."""
    empty = _hesitations(words, vocabulary)
    kept = [at for at in range(len(words)) if at not in empty]
    return [words[at] for at in kept], {at: rank for rank, at in enumerate(kept)}


def _looped(words: Sequence[str]) -> set:
    """Les places des mots pris dans une BOUCLE : 1 à 3 mots redits au moins `LOOP_TIMES` fois."""
    found = set()
    for span in range(1, REPEAT_SPAN + 1):
        start = 0                                  # début de la suite où chaque mot redit celui d'avant
        for at in range(span, len(words) + 1):
            if at < len(words) and words[at] == words[at - span]:
                continue
            if at - start >= LOOP_TIMES * span:
                found.update(range(start, at))
            start = at - span + 1
    return found


def coherent_words(words: Sequence[str], vocabulary: Vocabulary) -> List[str]:
    """Les mots que « cohérence » compare : sans hésitations ni onomatopées, une répétition immédiate
    réduite à une fois. Une BOUCLE reste entière : c'est un défaut du moteur, pas de la parole."""
    return [words[at] for at in _coherent_places(words, vocabulary)]


def _coherent_places(words: Sequence[str], vocabulary: Vocabulary) -> List[int]:
    """Les PLACES des mots de `coherent_words`."""
    kept: List[str] = []
    places: List[int] = []
    looped, empty = _looped(words), _hesitations(words, vocabulary)
    for at, word in enumerate(words):
        if at in empty and at not in looped:
            continue
        kept.append(word)
        places.append(at)
        if at in looped:
            continue
        for span in range(REPEAT_SPAN, 0, -1):
            if _same_twice(kept, len(kept) - 2 * span, span, vocabulary):
                del kept[-span:], places[-span:]
                break
    return places


class _Op(NamedTuple):
    """Une erreur du WER : la même que `Levenshtein.editops`, sur une place de chaque texte."""
    tag: str
    src_pos: int
    dest_pos: int


#: Au-delà de tant de cases (mots de l'un × mots de l'autre), un passage garde l'alignement tel quel.
REALIGNED_CELLS = 40_000


def _realigned(said: Sequence[str], written: Sequence[str], real_said: Sequence[bool],
               real_written: Sequence[bool]) -> List[_Op]:
    """Un passage différent, réaligné avec AUTANT d'erreurs mais le moins de vrais mots touchés : « euh
    sorti » écrit « parti » est « sorti » mal écrit et un « euh » oublié, pas l'inverse. `real_*` : chaque
    mot est-il un vrai mot (pas une hésitation) ?"""
    unit = len(said) + len(written) + 1                      # une erreur pèse plus que tous les vrais mots

    def weight(*real) -> int:
        return unit + any(real)

    costs = [[0] * (len(written) + 1) for _ in range(len(said) + 1)]
    for i in range(len(said) + 1):
        for j in range(len(written) + 1):
            if i or j:
                costs[i][j] = min(
                    ([costs[i - 1][j] + weight(real_said[i - 1])] if i else [])
                    + ([costs[i][j - 1] + weight(real_written[j - 1])] if j else [])
                    + ([costs[i - 1][j - 1] + (0 if said[i - 1] == written[j - 1]
                                               else weight(real_said[i - 1], real_written[j - 1]))]
                       if i and j else []))
    found, i, j = [], len(said), len(written)
    while i or j:
        if i and j:
            same = said[i - 1] == written[j - 1]
            if costs[i][j] == costs[i - 1][j - 1] + (0 if same else weight(real_said[i - 1], real_written[j - 1])):
                i, j = i - 1, j - 1
                if not same:
                    found.append(_Op('replace', i, j))
                continue
        if i and costs[i][j] == costs[i - 1][j] + weight(real_said[i - 1]):
            i -= 1
            found.append(_Op('delete', i, j))
        else:
            j -= 1
            found.append(_Op('insert', i, j))
    return found[::-1]


def _aligned(reference: Sequence[str], result: Sequence[str], vocabulary: Vocabulary) -> List[_Op]:
    """Les erreurs du WER, une par une. Entre des alignements qui en comptent autant, chaque passage qui
    porte une hésitation prend celui qui touche le moins de vrais mots (`_realigned`). Une hésitation
    commune ne coupe pas un passage : ce n'est pas un repère (« hum je » écrit « je hum »)."""
    from rapidfuzz.distance import Levenshtein
    found, passage = [], []
    empty, blank = _hesitations(reference, vocabulary), _hesitations(result, vocabulary)

    def close():
        if all(code.tag == 'equal' for code in passage):
            return passage.clear()
        a, b, c, d = passage[0].src_start, passage[-1].src_end, passage[0].dest_start, passage[-1].dest_end
        said, written = reference[a:b], result[c:d]
        real_said, real_written = [at not in empty for at in range(a, b)], [at not in blank for at in range(c, d)]
        if len(said) * len(written) <= REALIGNED_CELLS and not all((*real_said, *real_written)):
            found.extend(_Op(op.tag, a + op.src_pos, c + op.dest_pos)
                         for op in _realigned(said, written, real_said, real_written))
        else:
            for code in (code for code in passage if code.tag != 'equal'):
                for shift in range(max(code.src_end - code.src_start, code.dest_end - code.dest_start)):
                    found.append(_Op(code.tag, code.src_start + (0 if code.tag == 'insert' else shift),
                                     code.dest_start + (0 if code.tag == 'delete' else shift)))
        passage.clear()

    for code in Levenshtein.opcodes(list(reference), list(result)):
        if code.tag == 'equal' and any(
                at not in empty for at in range(code.src_start, code.src_end)):
            close()
        else:
            passage.append(code)
    close()
    return found


def _operations(reference: Sequence[str], result: Sequence[str], vocabulary: Vocabulary) -> list:
    """`[(opération, nature)]` pour chaque erreur du WER, dans l'ordre du texte. Un vrai mot en face d'une
    hésitation (« treize » écrit « euh ») se lit comme CE mot, perdu ou ajouté — ce que `coherent_words`
    compte aussi : l'hésitation, elle, ne compte pas."""
    from rapidfuzz import fuzz
    operations = _aligned(reference, result, vocabulary)
    looped = _looped(result)
    empty, blank = _hesitations(reference, vocabulary), _hesitations(result, vocabulary)
    # Les places de chaque texte que l'autre n'a pas.
    lost = {op.src_pos for op in operations if op.tag != 'insert'}
    added = {op.dest_pos for op in operations if op.tag != 'delete'}
    sides = [(spoken, ranks, frozenset(ranks[at] for at in gone if at in ranks))
             for (spoken, ranks), gone in ((_spoken(reference, vocabulary), lost), (_spoken(result, vocabulary), added))]
    moved_from, moved_to = _moved(reference, result, operations, vocabulary)
    # Combien de mots de suite manquent autour de chaque mot retiré (ou rendu par une hésitation).
    run, size = {}, {}
    for at in sorted(op.src_pos for op in operations if op.src_pos not in moved_from and (
            op.tag == 'delete' or (op.tag == 'replace' and (op.dest_pos in blank or op.dest_pos in moved_to)))):
        run[at] = run.get(at - 1, at)
        size[run[at]] = size.get(run[at], 0) + 1

    def nature(op) -> str:
        said = reference[op.src_pos] if op.tag != 'insert' else None
        written = result[op.dest_pos] if op.tag != 'delete' else None
        if op.tag != 'delete' and op.dest_pos in looped:
            return LOOP
        gone_elsewhere = said is not None and op.src_pos in moved_from
        come_from_elsewhere = written is not None and op.dest_pos in moved_to
        # Un mot déplacé en face d'un autre : c'est l'AUTRE, perdu ou ajouté, qui dit la nature.
        both = [word for word, real in (
                    (said, op.src_pos not in empty and not gone_elsewhere),
                    (written, op.dest_pos not in blank and not come_from_elsewhere))
                if word is not None and real]
        if not both:
            return MOVED if gone_elsewhere or come_from_elsewhere else HESITATION
        if len(both) == 2 and _common_form(said, vocabulary) == _common_form(written, vocabulary):
            return EQUIVALENT
        if any(word in vocabulary.acknowledgements for word in both):
            return ACKNOWLEDGEMENT
        if len(both) == 2:
            if fuzz.ratio(said, written) >= SPELLING_RATIO:
                return SPELLING
            return LINK if all(word in vocabulary.link_words for word in both) else CONTENT
        missing = both[0] is said
        (spoken, ranks, gone), at = (sides[0], op.src_pos) if missing else (sides[1], op.dest_pos)
        if _repeated(spoken, ranks[at], vocabulary, gone):
            return REPETITION
        if missing and size[run[at]] >= MISSING_RUN:
            return MISSING
        return LINK if both[0] in vocabulary.link_words else CONTENT

    return [(op, nature(op)) for op in operations]


# ── Ce que lisent les autres ────────────────────────────────────────────────────────────────

def overlapped_words(segments: Optional[Sequence[dict]], language: Optional[str]) -> Optional[tuple]:
    """`(mots, [bool])` : chaque mot de la référence est-il dit PENDANT qu'une autre personne parle ? None
    quand elle ne permet pas de le savoir : une réplique sans temps, ou deux répliques qui se chevauchent
    sans qu'on sache qui parle.

    Le temps d'un mot est réparti dans sa réplique (`speaker_id`, `start_time`, `end_time`, `text`) : une
    longue réplique coupée d'un « oui » n'est pas tout entière à plusieurs voix."""
    said = [s for s in segments or () if comparable_words(s.get('text') or '', language)]
    if not said or not all(isinstance(s.get(edge), (int, float)) for s in said for edge in ('start_time', 'end_time')):
        return None
    words, flags = [], []
    ordered = sorted(range(len(said)), key=lambda at: said[at]['start_time'])
    others = {at: [] for at in ordered}
    for rank, at in enumerate(ordered):
        for next_at in ordered[rank + 1:]:
            if said[next_at]['start_time'] >= said[at]['end_time']:
                break
            speakers = said[at].get('speaker_id'), said[next_at].get('speaker_id')
            if not all(speakers):
                return None
            if speakers[0] != speakers[1]:
                others[at].append(said[next_at])
                others[next_at].append(said[at])
    for at, segment in enumerate(said):
        mine = comparable_words(segment['text'], language)
        step = (segment['end_time'] - segment['start_time']) / len(mine)
        for rank, word in enumerate(mine):
            middle = segment['start_time'] + step * (rank + 0.5)
            words.append(word)
            flags.append(any(o['start_time'] <= middle < o['end_time'] for o in others[at]))
    return words, flags


def _voices(said: Sequence[str], overlapped: Optional[tuple]) -> Optional[list]:
    """Les marques d'`overlapped_words` posées sur les mots MESURÉS : les répliques, lues une à une,
    n'écrivent pas toujours un nombre comme le texte entier. Un mot sans correspondant prend la marque du
    mot d'avant."""
    if overlapped is None:
        return None
    from rapidfuzz.distance import Levenshtein
    words, flags = overlapped
    if list(words) == list(said):
        return list(flags)
    found = [None] * len(said)
    for code in Levenshtein.opcodes(list(said), list(words)):
        if code.tag == 'equal':
            found[code.src_start:code.src_end] = flags[code.dest_start:code.dest_end]
    last = next((flag for flag in found if flag is not None), False)
    for at, flag in enumerate(found):
        last = found[at] = last if flag is None else flag
    return found


def error_natures(reference: str, result: str, language: Optional[str],
                  segments: Optional[Sequence[dict]] = None) -> Optional[dict]:
    """La décomposition du WER de `result` contre `reference`, et les taux dérivés (`RATES`) ; None quand
    la langue n'a pas de vocabulaire, ou la référence pas de mots. `segments` : les répliques de la
    référence, pour savoir quand deux personnes parlent à la fois (`overlapped_words`).

    `natures` : une ligne par nature, dans l'ordre de `NATURES`, zéros compris — `errors` se somme au
    nombre d'erreurs du WER, `rate` à son taux ; `counted_in` : les taux dérivés qui la comptent ;
    `overlapped` : ses erreurs faites pendant que deux personnes parlent (None si on ne le sait pas).
    Un taux dérivé a le compte complet du WER ; « parole claire » vaut None sans répliques horodatées."""
    vocabulary = vocabulary_of(language)
    said, written = comparable_words(reference, language), comparable_words(result, language)
    if vocabulary is None or not said:
        return None
    shared = _voices(said, overlapped_words(segments, language))
    found = [(op.tag, nature, bool(shared and shared[min(op.src_pos, len(said) - 1)]))
             for op, nature in _operations(said, written, vocabulary)]

    def tally(kept) -> dict:
        counts = {'delete': 0, 'replace': 0, 'insert': 0}
        for tag, _nature, _shared in kept:
            counts[tag] += 1
        return {'errors': sum(counts.values()), 'deletions': counts['delete'],
                'substitutions': counts['replace'], 'insertions': counts['insert']}

    lines = []
    for key, label in NATURES:
        mine = [one for one in found if one[1] == key]
        counts = tally(mine)
        lines.append({'key': key, 'label': label, **counts, 'rate': round(counts['errors'] / len(said), 4),
                      'overlapped': None if shared is None else sum(one[2] for one in mine),
                      'counted_in': [rate.key for rate in RATES if rate.counts(key)]})
    places = _coherent_places(said, vocabulary)
    rates = {}
    for rate in RATES:
        if rate.single_voice and shared is None:
            rates[rate.key] = None
            continue
        counts = tally(one for one in found if rate.counts(one[1]) and not (rate.single_voice and one[2]))
        length = sum(1 for at in places if not (rate.single_voice and shared[at])
                     and (rate.counts(ACKNOWLEDGEMENT) or said[at] not in vocabulary.acknowledgements))
        rates[rate.key] = {'label': rate.label, 'unit': 'word', **counts, 'reference_length': length,
                           'hypothesis_length': length - counts['deletions'] + counts['insertions'],
                           'rate': round(counts['errors'] / length, 4) if length else None}
    return {'vocabulary': VOCABULARY_VERSION, 'reference_length': len(said), 'natures': lines,
            'overlapped_words': None if shared is None else sum(shared), **rates}


def only_minor(before: str, after: str, language: Optional[str]) -> bool:
    """Un PETIT ÉCART (ou aucun) : de `before` à `after` ne changent que des hésitations ou des
    répétitions, ou l'écriture des MÊMES mots (casse, ponctuation, « 6 » pour « six »). La seule règle,
    pour les propositions comme pour l'accord des versions. Dans une langue sans vocabulaire déclaré,
    une hésitation ne se reconnaît pas : seuls les mêmes mots en sont un."""
    if comparable_words(before) == comparable_words(after):
        return True
    vocabulary = vocabulary_of(language)
    if vocabulary is None:
        return False
    # Le texte que « cohérence » compare, pas la nature de chaque erreur : l'alignement peut en ranger une à
    # côté. Les acquiescements se lisent à part, un « oui » de moins est une information.
    said, written = comparable_words(before, language), comparable_words(after, language)
    return coherent_words(said, vocabulary) == coherent_words(written, vocabulary) and (
        [word for word in said if word in vocabulary.acknowledgements]
        == [word for word in written if word in vocabulary.acknowledgements])


def minor_words(words: Sequence[str], language: Optional[str]) -> set:
    """Les rangs des mots qui ne portent, seuls, qu'un petit écart : une hésitation, ou l'une des deux
    fois d'une répétition. Un acquiescement (« oui », « d'accord ») n'en est jamais un."""
    vocabulary = vocabulary_of(language)
    if vocabulary is None:
        return set()
    spoken, ranks = _spoken(words, vocabulary)
    return {at for at, word in enumerate(words) if at not in ranks or (
        word not in vocabulary.acknowledgements and _repeated(spoken, ranks[at], vocabulary))}


def contradicted(before: Sequence[str], after: Sequence[str], language: Optional[str]) -> set:
    """Les rangs des mots de `before` à la place desquels `after` a perdu ou mis un VRAI mot : une
    hésitation n'est plus un petit écart quand l'autre texte dit « treize » là où elle est."""
    vocabulary = vocabulary_of(language)
    if vocabulary is None:
        return set()
    return {op.src_pos for op, nature in _operations(before, after, vocabulary)
            if op.tag != 'insert' and nature not in MINOR_NATURES}
