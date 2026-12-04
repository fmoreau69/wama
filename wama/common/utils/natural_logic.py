"""Les OPÉRATEURS LOGIQUES dits en langage naturel (2026-12-03, demande de Fabien : rapprocher « sauf… » des
connecteurs de BIND — « un mécanisme commun d'opérateurs logiques en langage naturel »).

Deux moitiés, chacune à son domicile :
  • la LOGIQUE — l'arbre ET / OU / XOR / NON, validé à la déclaration, évalué sur des masques — est celle du
    monde Data (`wama_data.core.conditions`, portée de BIND). Une exception y est `ET(A, NON(B))`
    (`conditions.but_not`), que les masques portent sur des lignes de temps ou sur des objets détectés ;
  • les MOTS qui la disent sont ici. Un mot logique se reconnaît SANS modèle de langue : c'est une liste
    fermée, et la reconnaître ainsi permet de ne rien changer aux phrases qui n'en portent pas
    (`prompt_skills.applicable` : la règle d'une consigne système n'est donnée qu'à qui s'en sert).

Ce que disent les mots ENTRE les opérateurs (« les visages du premier plan ») reste au modèle de langue.
Un connecteur s'ajoute ici quand un lecteur s'en sert — aujourd'hui l'exception, et son « tout sauf ».
"""
import re

#: Connecteur → langue → les mots qui le disent (`''` : les autres langues d'interface). `except` : « A SAUF B » ;
#: `everything` : « TOUT », que `says` ne reconnaît que SUIVI d'une exception (« TOUT SAUF B »).
#: L'anglais est à part : c'est la langue d'une consigne COMPRISE, que `detection_attributes` découpe.
WORDS = {
    'except': {
        'fr': (r"sauf", r"hormis", r"except[ée]e?s?", r"à part",
               r"a part(?= (?:le|la|les|celui|celles?|ceux|mon|ma|mes|moi|ces?|cette|l['’]))",
               r"mais pas", r"[àa] l['’](?:exception|exclusion)", r"en dehors", r"autres? que"),
        'en': (r"except(?:ing)?(?: for)?", r"excluding", r"apart from", r"other than", r"but not", r"but the",
               r"but mine"),
        '': (r"au(?:ß|ss)er", r"salvo", r"excepto", r"eccetto", r"tranne"),
    },
    # « TOUT sauf B » : rien de nommé n'est demandé (« tout le monde sauf… » nomme des personnes).
    'everything': {
        'fr': (r"tout(?: le reste)?(?: (?:dans|sur) (?:l['’]image|la (?:photo|vidéo)))?",
               r"toute (?:l['’]image|la (?:photo|vidéo|scène))",
               r"l['’]image (?:entière|complète)", r"la (?:photo|vidéo|scène) (?:entière|complète)"),
        'en': (r"(?:everything|anything)(?: else)?(?: visible)?(?: (?:in|on) the (?:image|picture|photo|video|frame|scene))?",
               r"(?:the )?(?:whole|entire|full) (?:image|picture|photo|video|frame|scene)"),
        '': (r"alles", r"todo", r"tutto", r"tudo"),
    },
}
#: Le geste demandé, avant « tout » (« merci de flouter tout sauf… ») ou après lui (« tout doit être flouté sauf… »).
_DOES = r"(?:flou|anonymis|anonymiz|masqu|mask|cach|pixel|brouill|blur|hid|occult|noirc|effac|gomm)\w*"
_ASKING = (rf"(?:{_DOES}|rends?|rendre|merci|de|que|je|veux|voudrais|il|faut|veuillez|peux|pourrais|tu|svp|please|can|could"
           r"|you|i|want|to|make)")
_GESTURE = (rf"(?: (?:doit|devra|est|sera|soit|must|should|is|needs? to|has to))?(?: (?:être|be|devenir))?"
            rf"(?: (?:à|entièrement|completely))?(?: {_DOES})?")
#: Ce qui ne dit une exception qu'après « tout ».
_AFTER_EVERYTHING = (r"but", r"besides", r"save(?: for)?", r"menos")
#: Dits d'un LIEU autant que d'une exception (« les personnes en dehors du véhicule ») : un texte compris qui n'en
#: garde aucune n'a rien perdu.
_ALSO_A_PLACE = re.compile(r"(?<!\w)en dehors(?!\w)", re.IGNORECASE)


def _any(*groups) -> str:
    return '(?:' + '|'.join(word for words in groups for word in words) + ')'


_SAID = {
    'except': re.compile(rf"(?<!\w){_any(*WORDS['except'].values())}(?!\w)", re.IGNORECASE),
    # En TÊTE de phrase, le geste seul avant « tout » : un objet nommé avant lui (« les visages pendant toute la
    # vidéo, sauf… ») ou une négation (« ne floute rien du tout sauf… ») et ce n'est plus « tout sauf ».
    'everything': re.compile(rf"^\W*(?:{_ASKING}\W+)*{_any(*WORDS['everything'].values())}{_GESTURE}\W{{1,5}}"
                             rf"{_any(*WORDS['except'].values(), _AFTER_EVERYTHING)}(?!\w)", re.IGNORECASE),
}
_WHOLE = re.compile(_any(WORDS['everything']['en']) + r"|all|image|(?:all |any |every )?(?:visible )?(?:objects?|things?|areas?)", re.IGNORECASE)


def is_everything(text: str) -> bool:
    """`text`, une demande COMPRISE, ne nomme-t-elle que « tout » (« everything », « the whole image ») ?"""
    return bool(_WHOLE.fullmatch(' '.join(str(text or '').split())))


def surely_excepts(text: str) -> bool:
    """`text` dit-il une exception, et rien d'autre par les mêmes mots (`_ALSO_A_PLACE`) ?"""
    return says(_ALSO_A_PLACE.sub(' ', str(text or '')), 'except')


def says(text: str, connector: str) -> bool:
    """`text` dit-il ce connecteur ? (« les visages sauf le mien » → `except` ; « tout flouter sauf les
    visages » → `everything`)"""
    return bool(_SAID[connector].search(' '.join(str(text or '').split())))
