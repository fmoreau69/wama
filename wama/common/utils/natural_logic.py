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
Un connecteur s'ajoute ici quand un lecteur s'en sert — aujourd'hui l'exception seule.
"""
import re

#: Connecteur → les mots qui le disent. `except` : « A SAUF B ».
WORDS = {
    'except': (
        # français
        r"sauf", r"hormis", r"except[ée]e?s?", r"[àa] part(?! of\b)", r"mais pas", r"[àa] l['’]exception",
        r"en dehors", r"autres? que",
        # anglais (ce qu'écrit aussi un modèle de langue)
        r"except(?:ing)?(?: for)?", r"excluding", r"apart from", r"other than", r"but not", r"but the", r"besides",
        # autres langues d'interface fréquentes
        r"au(?:ß|ss)er", r"salvo", r"excepto", r"eccetto", r"tranne",
    ),
}
_SAID = {name: re.compile(r"(?<!\w)(?:" + '|'.join(words) + r")(?!\w)", re.IGNORECASE)
         for name, words in WORDS.items()}


def says(text: str, connector: str) -> bool:
    """`text` dit-il ce connecteur ? (« les visages sauf le mien » → `except`)"""
    return bool(_SAID[connector].search(str(text or '')))
