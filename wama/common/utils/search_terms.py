"""
LE moteur de recherche de WAMA, côté serveur — ce qu'une requête cherche, et ce qui y répond.

Demande de Fabien (2026-12-29) : *« Il faut brancher toutes les recherches sur le service de
traduction […] un seul moteur de recherche commun partout dans wama »*. Mesuré ce jour-là : quatre
règles de comparaison dans le navigateur (sous-chaîne d'un tenant dans la barre commune, les modèles et
les fonctions ; mots dans n'importe quel ordre dans l'explorateur et les classeurs), autant côté serveur,
et une traduction pour les seules images des files. « arbre » ne trouvait pas « tree », « mediatheque » ne
trouvait pas « Médiathèque » dans un catalogue.

LA RÈGLE, la même des deux côtés (`common/js/wama-search.js`, jumeau gardé par
`tests_search_engine`) :
  • ce qui est TAPÉ — chaque mot est dans le texte, n'importe où et dans n'importe quel ordre, casse et
    accents ignorés (`answers`) ;
  • ce qui en est TRADUIT — chaque mot y est un mot ENTIER, au pluriel près (`says`) : « car », traduit de
    « voiture », ne doit pas ramener « carte ».
Une traduction s'AJOUTE à la requête, elle ne la remplace pas : un nom propre, un nom de fichier ou un mot
déjà anglais restent cherchés tels quels.

CE QUI NE SE TRADUIT PAS : une liste de PERSONNES (comptes, annuaire : `data-f-translate="0"` sur la
barre), un identifiant (chiffres, chemin, adresse, clé de modèle), une phrase (`worth_translating`).
"""
from __future__ import annotations

import logging
import re

from .text_fold import fold

logger = logging.getLogger(__name__)

#: La langue de la recherche — celle de WAMA (décision de Fabien, 2026-12-19 : « l'indexation doit être
#: systématiquement et complètement en anglais, sinon on mélange les langues »).
SEARCH_LANGUAGE = 'en'

#: Une requête attend sa traduction au plus ce temps ; au-delà, elle est cherchée telle quelle. Modèle déjà
#: chargé : ~0,13 s ; à froid, le chargement de translategemma:12b s'y ajoute (27 s, 2026-12-19).
TRANSLATE_TIMEOUT_S = 60

#: Ce qu'une requête de recherche peut avoir de mots pour être traduite : au-delà, c'est une phrase.
MAX_WORDS = 6
MIN_CHARS, MAX_CHARS = 3, 60

#: Traductions qu'une page peut demander en plus de sa requête (`also_asked`).
MAX_ALSO = 3

#: Les mots-outils qu'une traduction ajoute (« cabane en hiver » → « cabin in winter ») : exigés, ils
#: écarteraient « Winter cabin ». Ils ne se retirent que de la TRADUCTION, jamais de ce qui est tapé.
_TOOL_WORDS = frozenset(
    'a an the of in on at to for and or with by from '
    'un une des de du d la le les l en et ou au aux dans sur pour avec par'.split())

_WORD = re.compile(r'[^\W\d_]+|\d+')


def words(text) -> list:
    """Les mots d'un texte, comparables : « Chat_noir01.jpg » → chat, noir, 01, jpg."""
    return _WORD.findall(fold(text))


def answers(text, query) -> bool:
    """`text` répond-il à ce qui est TAPÉ ? Chaque mot y est, n'importe où. Faux pour une requête vide."""
    folded, asked = fold(text), fold(query).split()
    return bool(asked) and all(word in folded for word in asked)


def _same_word(a: str, b: str) -> bool:
    short, long = sorted((a, b), key=len)
    return long in (short, short + 's', short + 'es', short + 'x')


def says(text, translated) -> bool:
    """`text` dit-il ce qui a été TRADUIT ? Chaque mot y est un mot entier, au pluriel près."""
    said, asked = words(text), words(translated)
    return bool(asked) and all(any(_same_word(word, held) for held in said) for word in asked)


def matches(text, query, also=()) -> bool:
    """LA règle : la requête tapée, ou l'une de ses traductions."""
    return answers(text, query) or any(says(text, other) for other in also or ())


def also_asked(params) -> list:
    """Les traductions qu'une page joint à sa requête (`?q=arbre&also=tree`), bornées."""
    return [text[:MAX_CHARS] for text in params.getlist('also') if text.strip()][:MAX_ALSO]


def worth_translating(query) -> bool:
    """Des MOTS, pas un identifiant ni une phrase."""
    query = (query or '').strip()
    return (MIN_CHARS <= len(query) <= MAX_CHARS and len(query.split()) <= MAX_WORDS
            and not re.search(r'[\d/\\@.:_#*<>|]', query))


def account_language(user) -> str:
    return getattr(getattr(user, 'profile', None), 'preferred_language', None) or 'fr'


def _translated(query, source, target, user) -> str:
    """`query` traduite par le service commun, '' si elle ne l'a pas été. La CASSE se garde : un modèle met
    une majuscule aux noms (« Gesicht » → « Face »), et le vecteur d'une image n'est pas le même (31 réponses
    contre 24 pour « face », mesuré le 2026-12-19)."""
    from .translator import TranslatorService
    try:
        result = TranslatorService(user=user).translate(query, source, target, timeout=TRANSLATE_TIMEOUT_S)
    except Exception:
        logger.warning('[search] traduction de la requête impossible', exc_info=True)
        return ''
    text = (result.get('text') or '').strip().strip('.').strip() if result.get('ok') else ''
    if not text:
        logger.info('[search] requête non traduite : %s', result.get('error'))
        return ''
    return text.lower() if query == query.lower() else text


def _in_english(query: str, user) -> str:
    """`query` dans la langue de la recherche, '' si le service n'a pas répondu."""
    from .detection_attributes import already_english
    if already_english(query):
        return query
    language = account_language(user)
    return _translated(query, 'auto' if language == SEARCH_LANGUAGE else language, SEARCH_LANGUAGE, user)


def english_query(query: str, user=None) -> str:
    """`query` dans la langue de la recherche, la requête telle quelle si rien ne la traduit : la recherche
    dégrade, elle n'échoue pas.

    La langue d'origine DITE est celle du COMPTE (2026-12-29) : un mot seul n'a pas de langue détectable, et
    « auto » privait la requête de la note par paire de langues du tirage. Mesuré sur huit traducteurs :
    « voiture » en auto rendait « carro » (qwen3.5:4b), en français « car » ; un mot d'une troisième langue
    passe quand même (« Gesicht » → « face » chez les huit, le français annoncé).

    Ce qui n'est fait que de mots anglais CONNUS ne se traduit pas (`already_english`) : « car » relu comme
    du français devenait « because » (mesuré le 2026-12-04, et le 2026-12-19)."""
    return _in_english(query, user) or query


def also_searched(query: str, user=None) -> list | None:
    """Ce qu'une recherche cherche EN PLUS de `query` : sa traduction en anglais — ou, si elle est déjà
    anglaise, dans la langue du compte : les catalogues de WAMA disent « arbre », les fichiers et les banques
    disent « tree ». [] quand rien ne s'ajoute, None quand le service n'a pas répondu : la page redemandera."""
    query = (query or '').strip()
    if not worth_translating(query):
        return []
    language, english = account_language(user), _in_english(query, user)
    if not english:
        return None
    other = english
    if fold(english) == fold(query):
        if language == SEARCH_LANGUAGE:
            return []
        other = _translated(query, SEARCH_LANGUAGE, language, user)
        if not other:
            return None
    kept = ' '.join(w for w in re.split(r"[\s'’]+", other) if fold(w) not in _TOOL_WORDS)
    if not kept or len(kept) > MAX_CHARS or set(words(kept)) <= set(words(query)):
        return []
    return [kept]
