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
  • il dit la nature d'une différence entre deux textes (`difference_nature`), pour trier les
    propositions d'une page de correction avec les mêmes noms.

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
from typing import List, Optional, Sequence

from wama.common.services.text_metrics import ErrorRate, _error_rate, comparable_words

#: Version des listes et des règles : une mesure gardée sous une autre version se recalcule.
VOCABULARY_VERSION = 'speech_v1'

HESITATION = 'hesitation'
REPETITION = 'repetition'
ACKNOWLEDGEMENT = 'acknowledgement'
SPELLING = 'spelling'
LINK = 'link'
MISSING = 'missing_passage'
LOOP = 'loop'
CONTENT = 'content'

#: Les natures, de la plus bénigne à la plus grave — l'ordre d'affichage ET celui qui tranche quand une
#: différence en porte plusieurs (`difference_nature`).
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
_GRAVITY = {key: rank for rank, (key, _label) in enumerate(NATURES)}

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


def _words(text: str) -> frozenset:
    return frozenset(text.split())


VOCABULARIES = {
    'fr': Vocabulary(
        hesitations=_words('euh heu euhm hum hm hmm mh mhm mm mmh ah oh eh hé ha ouh ouf pff pfff hop bah'),
        acknowledgements=_words('ouais oui ok okay ben hein quoi voilà bon enfin bref'),
        link_words=_words(
            'le la les l un une des de du d à au aux et ou en y que qu qui dont il ils elle elles on je j tu '
            't me m te se s nous vous lui leur leurs ce c ça cela cet cette ces mon ma mes ton ta tes son sa '
            'ses notre nos votre vos est a ai as ont sont était dans sur sous chez entre vers par pour avec '
            'sans si mais donc or '
            'ni car ne n pas plus alors là puis comme où très'),
        real_doubles=_words('nous vous')),
    'en': Vocabulary(
        hesitations=_words('uh um uhm er erm hm hmm mm mhm ah oh huh'),
        acknowledgements=_words('yeah yep yes ok okay'),
        link_words=_words(
            'the a an of to and or but in on at by for with from as if so than that this these those it its '
            'i you he she we they me him her us them my your his our their is are was were be been am do '
            'does did have has had not no s t re ve ll d m there'),
        real_doubles=_words('that had')),
}


def vocabulary_of(language: Optional[str]) -> Optional[Vocabulary]:
    """Le vocabulaire déclaré d'une langue (« fr », « fr-FR »), None si elle n'en a pas."""
    return VOCABULARIES.get((language or '').replace('_', '-').split('-')[0].lower())


# ── Les règles ──────────────────────────────────────────────────────────────────────────────

def _same_twice(words: Sequence[str], at: int, span: int, vocabulary: Vocabulary) -> bool:
    """`words[at:at+span]` est-il dit deux fois de suite, sans que ce soit de la grammaire ni un
    nombre (« 2 2 » est un numéro, pas une hésitation) ?"""
    first = words[at:at + span]
    if at < 0 or len(first) < span or list(first) != list(words[at + span:at + 2 * span]):
        return False
    if any(word.isdigit() for word in first):
        return False
    return not (span == 1 and first[0] in vocabulary.real_doubles)


def _repeated(words: Sequence[str], at: int, vocabulary: Vocabulary) -> bool:
    """Le mot `at` appartient-il à une répétition immédiate — l'une ou l'autre des deux fois ?
    L'alignement peut retirer la première comme la seconde."""
    return any(_same_twice(words, start, span, vocabulary)
               for span in range(1, REPEAT_SPAN + 1)
               for start in range(at - 2 * span + 1, at + 1))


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
    looped = _looped(words)
    for at, word in enumerate(words):
        if at in looped:
            kept.append(word)
            continue
        if word in vocabulary.hesitations:
            continue
        kept.append(word)
        for span in range(REPEAT_SPAN, 0, -1):
            if _same_twice(kept, len(kept) - 2 * span, span, vocabulary):
                del kept[-span:]
                break
    return kept


def _operations(reference: Sequence[str], result: Sequence[str], vocabulary: Vocabulary) -> list:
    """`[(opération, nature)]` pour chaque erreur du WER, dans l'ordre du texte."""
    from rapidfuzz import fuzz
    from rapidfuzz.distance import Levenshtein
    operations = Levenshtein.editops(list(reference), list(result))
    looped = _looped(result)
    # Combien de mots de suite manquent autour de chaque mot retiré.
    run, size = {}, {}
    for at in sorted(op.src_pos for op in operations if op.tag == 'delete'):
        run[at] = run.get(at - 1, at)
        size[run[at]] = size.get(run[at], 0) + 1

    def nature(op) -> str:
        said = reference[op.src_pos] if op.tag != 'insert' else None
        written = result[op.dest_pos] if op.tag != 'delete' else None
        both = [word for word in (said, written) if word is not None]
        if op.tag != 'delete' and op.dest_pos in looped:
            return LOOP
        if any(word in vocabulary.hesitations for word in both):
            return HESITATION
        if any(word in vocabulary.acknowledgements for word in both):
            return ACKNOWLEDGEMENT
        if op.tag == 'replace':
            if fuzz.ratio(said, written) >= SPELLING_RATIO:
                return SPELLING
            return LINK if all(word in vocabulary.link_words for word in both) else CONTENT
        words, at = (reference, op.src_pos) if op.tag == 'delete' else (result, op.dest_pos)
        if _repeated(words, at, vocabulary):
            return REPETITION
        if op.tag == 'delete' and size[run[at]] >= MISSING_RUN:
            return MISSING
        return LINK if both[0] in vocabulary.link_words else CONTENT

    return [(op.tag, nature(op)) for op in operations]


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
    for tag, nature in _operations(said, written, vocabulary):
        counts[nature][tag] += 1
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


def difference_nature(before: str, after: str, language: Optional[str]) -> Optional[str]:
    """La nature de ce qui change de `before` à `after` — la plus GRAVE quand il y en a plusieurs.
    '' quand les deux disent les mêmes mots (casse, ponctuation) ; None pour une langue sans
    vocabulaire. `MINOR_NATURES` dit celles que « cohérence » ne montre pas."""
    vocabulary = vocabulary_of(language)
    if vocabulary is None:
        return None
    found = {nature for _tag, nature in _operations(
        comparable_words(before, language), comparable_words(after, language), vocabulary)}
    return max(found, key=_GRAVITY.get) if found else ''


def only_minor(before: str, after: str, language: Optional[str]) -> bool:
    """Un PETIT ÉCART (ou aucun) : de `before` à `after` ne changent que des hésitations ou des
    répétitions, ou l'écriture des MÊMES mots (casse, ponctuation, « 6 » pour « six »). La seule règle,
    pour les propositions comme pour l'accord des versions. Dans une langue sans vocabulaire déclaré,
    une hésitation ne se reconnaît pas : seuls les mêmes mots en sont un."""
    if comparable_words(before) == comparable_words(after):
        return True
    return difference_nature(before, after, language) in ('', *MINOR_NATURES)


def minor_word(words: Sequence[str], at: int, language: Optional[str]) -> bool:
    """Le mot `at` ne porte-t-il, seul, qu'un petit écart : une hésitation, ou l'une des deux fois
    d'une répétition ? Un acquiescement (« oui », « d'accord ») n'en est jamais un."""
    vocabulary = vocabulary_of(language)
    if vocabulary is None:
        return False
    return words[at] in vocabulary.hesitations or (
        words[at] not in vocabulary.acknowledgements and _repeated(words, at, vocabulary))
