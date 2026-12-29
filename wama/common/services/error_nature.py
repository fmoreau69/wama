"""
De quoi une erreur par mot est FAITE — sa nature, et le taux « cohérence » à côté du « verbatim ».

Demande de Fabien (2026-12-28) : *« Comment distinguer un vrai mot manquant d'un mot de liaison, une
hésitation, une onomatopée, etc pour la distinction verbatim/cohérence ? »*. Le WER (`text_metrics`)
compte un « euh » oublié comme un nom propre perdu. C'est juste pour un verbatim ; ça ne dit pas si le
SENS est là.

CE QUE CE MODULE FAIT :
  • il range chaque erreur du WER — les mêmes opérations, le même compte — sous UNE nature
    (`error_natures`) : la somme des natures est toujours le nombre d'erreurs du WER ;
  • il rend le taux « cohérence » : hésitations, onomatopées et répétitions immédiates retirées des
    DEUX côtés. Les acquiescements y RESTENT (un « oui » qui répond à une question est une
    information) et se lisent à part, dans leur nature ;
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

from dataclasses import dataclass
from typing import List, NamedTuple, Optional, Sequence

from wama.common.services.text_metrics import ErrorRate, _error_rate, comparable_words

#: Version des listes et des règles : une mesure gardée sous une autre version se recalcule.
#: `speech_v2` (2026-12-29) : un vrai mot écrit « euh » compte pour ce mot ; un mot dit deux fois et perdu
#: les deux fois est un mot perdu ; une hésitation déplacée ou voisine d'une erreur reste une hésitation, et
#: n'empêche pas de voir une répétition (« je euh je ») ; « mm » après un nombre est une unité.
VOCABULARY_VERSION = 'speech_v2'

HESITATION = 'hesitation'
REPETITION = 'repetition'
ACKNOWLEDGEMENT = 'acknowledgement'
SPELLING = 'spelling'
LINK = 'link'
MISSING = 'missing_passage'
LOOP = 'loop'
CONTENT = 'content'

#: Les natures, de la plus bénigne à la plus grave — l'ordre d'affichage.
NATURES = (
    (HESITATION, 'Hésitations, onomatopées'),
    (REPETITION, 'Répétitions'),
    (ACKNOWLEDGEMENT, 'Acquiescements, mots d’appui'),
    (SPELLING, 'Même mot, écrit autrement'),
    (LINK, 'Mots de liaison'),
    (MISSING, 'Passages manquants'),
    (LOOP, 'Mot répété en boucle par le moteur'),
    (CONTENT, 'Mots porteurs de sens'),
)
NATURE_LABELS = dict(NATURES)

#: Ce que « cohérence » ne compte pas.
MINOR_NATURES = (HESITATION, REPETITION)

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


def _words(text: str) -> frozenset:
    return frozenset(text.split())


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
        real_doubles=_words('nous vous faire'), units=_words('mm ha'), language='fr'),
    'en': Vocabulary(
        hesitations=_words('uh um uhm er erm hm hmm mm mhm ah oh huh'),
        acknowledgements=_words('yeah yep yes ok okay'),
        link_words=_words(
            'the a an of to and or but in on at by for with from as if so than that this these those it its '
            'i you he she we they me him her us them my your his our their is are was were be been am do '
            'does did have has had not no s t re ve ll d m there'),
        real_doubles=_words('that had'), units=_words('mm'), language='en'),
}


def vocabulary_of(language: Optional[str]) -> Optional[Vocabulary]:
    """Le vocabulaire déclaré d'une langue (« fr », « fr-FR »), None si elle n'en a pas."""
    return VOCABULARIES.get((language or '').replace('_', '-').split('-')[0].lower())


# ── Les règles ──────────────────────────────────────────────────────────────────────────────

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
    kept: List[str] = []
    looped, empty = _looped(words), _hesitations(words, vocabulary)
    for at, word in enumerate(words):
        if at in looped:
            kept.append(word)
            continue
        if at in empty:
            continue
        kept.append(word)
        for span in range(REPEAT_SPAN, 0, -1):
            if _same_twice(kept, len(kept) - 2 * span, span, vocabulary):
                del kept[-span:]
                break
    return kept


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
    # Combien de mots de suite manquent autour de chaque mot retiré (ou rendu par une hésitation).
    run, size = {}, {}
    for at in sorted(op.src_pos for op in operations if op.tag == 'delete' or (
            op.tag == 'replace' and op.dest_pos in blank)):
        run[at] = run.get(at - 1, at)
        size[run[at]] = size.get(run[at], 0) + 1

    def nature(op) -> str:
        said = reference[op.src_pos] if op.tag != 'insert' else None
        written = result[op.dest_pos] if op.tag != 'delete' else None
        if op.tag != 'delete' and op.dest_pos in looped:
            return LOOP
        both = [word for word, real in ((said, op.src_pos not in empty), (written, op.dest_pos not in blank))
                if word is not None and real]
        if not both:
            return HESITATION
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

def error_natures(reference: str, result: str, language: Optional[str]) -> Optional[dict]:
    """La décomposition du WER de `result` contre `reference`, et le taux « cohérence » ; None quand
    la langue n'a pas de vocabulaire, ou la référence pas de mots.

    `natures` : une ligne par nature, dans l'ordre de `NATURES`, zéros compris — `errors` se somme au
    nombre d'erreurs du WER. `coherence` : le compte complet, comme celui du WER."""
    vocabulary = vocabulary_of(language)
    said, written = comparable_words(reference, language), comparable_words(result, language)
    if vocabulary is None or not said:
        return None
    counts = {key: {'delete': 0, 'replace': 0, 'insert': 0} for key, _label in NATURES}
    for op, nature in _operations(said, written, vocabulary):
        counts[nature][op.tag] += 1
    coherence: ErrorRate = _error_rate(coherent_words(said, vocabulary),
                                       coherent_words(written, vocabulary), 'word')
    return {
        'vocabulary': VOCABULARY_VERSION,
        'reference_length': len(said),
        'natures': [{'key': key, 'label': label, 'errors': sum(counts[key].values()),
                     'deletions': counts[key]['delete'], 'substitutions': counts[key]['replace'],
                     'insertions': counts[key]['insert']} for key, label in NATURES],
        'coherence': {'label': 'Taux d’erreur par mot, cohérence', **coherence.as_dict()},
    }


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
