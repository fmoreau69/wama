"""
Un texte coupé là où la place manque — UNE règle, pour qui l'affiche, le publie ou le ressert à un
modèle (2026-12-27).

Elle était écrite trois fois (rapport d'une tâche, cloche, canaux), avec le même défaut : couper au
DERNIER saut de ligne sans plancher ne gardait que le titre d'un texte fait d'un seul long paragraphe.
La coupure est toujours DITE, avec l'endroit où lire la suite : un texte coupé en silence se lit comme
un texte entier — et un modèle en a INVENTÉ la suite (2026-10-30, fil Discord n° 43).
"""
FENCE = '```'


def open_fence(text: str) -> str:
    """L'ouverture du bloc de code encore OUVERT à la fin de `text` (« ```python »), ou ''. Une ligne
    qui ouvre et ferme son bloc (« ```pip install x``` ») n'ouvre rien."""
    opened = ''
    for line in text.split('\n'):
        line = line.strip()
        if not line.startswith(FENCE):
            continue
        if opened:
            opened = ''
        elif FENCE not in line[len(FENCE):]:
            opened = line
    return opened


def cut_text(text: str, limit: int, rest) -> str:
    """`text` entier s'il tient dans `limit` ; sinon son début — au dernier saut de ligne, au dernier
    espace si ce saut perdrait plus de la moitié —, un bloc de code ouvert refermé, puis
    `rest(<nombre de caractères laissés>)`, la phrase qui dit où lire la suite."""
    text = text or ''
    if len(text) <= limit:
        return text
    head = text[:limit]
    at = max(head.rfind('\n'), 0)
    if at < limit // 2:
        at = head.rfind(' ')
    cut = head[:at] if at >= limit // 2 else head
    closing = f'\n{FENCE}' if open_fence(cut) else ''
    return f'{cut}{closing}\n\n… ({rest(len(text) - len(cut))})'
