"""
WAMA Synthesizer — le texte prêt à dire.

Le TEXTE d'un document se lit par le lecteur commun (`document_text.read_text`, 2026-12-01) :
`extract_text_from_file` vivait ici (PyPDF2), un des quatre lecteurs du même texte — l'avatarizer
et l'aperçu commun l'importaient depuis l'app. Reste le nom de la préparation à la parole, que
six appelants gardent (`clean_text_for_tts`, délégué à la brique commune `tts_text`).
"""

from wama.common.utils.tts_text import text_for_speech


def clean_text_for_tts(text: str) -> str:
    """Prépare un texte pour la synthèse vocale — DÉLÈGUE à la brique commune.

    ⚠ Le corps vivait ici jusqu'au 2026-09-26, et il retirait les URL, les e-mails et les
    espaces multiples : rien de faux, mais il ignorait les EMOJIS et les RESPIRATIONS, qui
    étaient écrites dans `wama/views.py` sous le MÊME NOM de fonction. Le synthesizer, dont
    tout le métier est de lire un document à voix haute, lisait donc les listes à puces d'un
    trait et faisait verbaliser les pictogrammes par espeak.

    Les six appelants de ce nom sont conservés (rien à réécrire chez eux) ; ce qu'ils appellent
    est désormais la chaîne complète. Nouveau comportement pour eux : pause en fin de ligne non
    ponctuée, retrait des emojis, aplatissement du Markdown.
    """
    return text_for_speech(text)
