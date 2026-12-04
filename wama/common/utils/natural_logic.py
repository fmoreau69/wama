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
    # « TOUT sauf B » : rien de nommé n'est demandé (« tout le monde sauf… » nomme des personnes ; « avant
    # tout, sauf… » et « dans toute la vidéo, sauf… » ne disent pas quoi flouter).
    'everything': {
        'fr': (r"(?<!avant )(?<!après )(?<!malgré )(?<!en )tout(?: le reste| ce qu(?:i |e |['’])[^,;.]{1,40}?)?",
               r"(?<!dans )(?<!sur )(?<!de )toute (?:l['’]image|la (?:photo|vidéo|scène))",
               r"l['’]image (?:entière|complète)", r"la (?:photo|vidéo|scène) (?:entière|complète)"),
        'en': (r"(?<!them )(?:everything|anything|all)(?: else)?(?: visible)?"
               r"(?: (?:in|on) the (?:image|picture|photo|video|frame|scene))?",
               r"(?<!in )(?<!in the )(?:the )?(?:whole|entire|full) (?:image|picture|photo|video|frame|scene)"),
        '': (r"alles", r"todo", r"tutto", r"tudo"),
    },
}
#: Ce qui peut se glisser entre « tout » et « sauf » : le geste demandé (« tout flouter sauf… », « tout doit être
#: flouté sauf… », « everything must be blurred except… »).
_GESTURE = (r"(?: (?:doit|devra|est|sera|must|should|is))?(?: (?:être|be))?"
            r"(?: (?:flout|anonymis|masqu|cach|pixel|brouill|blur|anonymi[sz]|hidden|mask)\w*)?")
#: Ce qui ne dit une exception qu'après « tout ».
_AFTER_EVERYTHING = (r"but", r"besides", r"save(?: for)?", r"menos")


def _any(*groups) -> str:
    return '(?:' + '|'.join(word for words in groups for word in words) + ')'


_SAID = {
    'except': re.compile(rf"(?<!\w){_any(*WORDS['except'].values())}(?!\w)", re.IGNORECASE),
    'everything': re.compile(rf"(?<!\w){_any(*WORDS['everything'].values())}{_GESTURE}\W{{1,5}}"
                             rf"{_any(*WORDS['except'].values(), _AFTER_EVERYTHING)}(?!\w)", re.IGNORECASE),
}


def says(text: str, connector: str) -> bool:
    """`text` dit-il ce connecteur ? (« les visages sauf le mien » → `except` ; « tout flouter sauf les
    visages » → `everything`)"""
    return bool(_SAID[connector].search(' '.join(str(text or '').split())))
