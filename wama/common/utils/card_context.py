"""LE CONTEXTE D'UNE CARD — ce que lisent les process qui analysent (2026-12-02).

Décision de Fabien (`WAMA_MEMORY` 4ᵉ surface) : *« ajouter des fichiers contextuels directement dans
la card sans pour autant les ajouter à son RAG »*, et *« un sélecteur en modale à partir du RAG dans
la card d'entrée v4 des apps »*. Les deux gestes remplissent le MÊME port, `context_document`
(`app_modes.INPUT_TYPES`, marqué `context`) : un fichier déposé, ou le texte d'un document du RAG
choisi (`wama-rag-pick.js`), rangé comme un `.txt`. La card garde donc son contexte tel qu'il était
au moment du choix, et la duplication, le retrait et la copie d'une card le portent sans une ligne
de plus (`port_fields`, table commune des entrées).

Ce module TROUVE les fichiers de contexte d'une card ; il ne les LIT pas lui-même. La lecture est
celle des fichiers de référence d'une consigne (`reference_comprehension.comprehend_files`, le hook
de la PromptPipeline) : texte d'un document, description d'une image, budget par fichier et global,
un fichier illisible ignoré, ce qui est pris dit en console — une seule règle pour « des fichiers
joints à un appel » (revérification du 2026-12-02 : la première version la recopiait). Un process
d'analyse (ceux du Describer, premier client, sauf la transcription) demande `card_context(élément)`
et passe son texte à la fonction de `llm_utils` qui l'appelle (`context=`, `llm_utils.with_context`).
Une app née d'un manifeste (le Writer) le lit par sa consigne : `reference_field` d'une cible de
`PROMPT_TARGETS`, sous la même règle d'emploi (`llm_utils.CONTEXT_RULE`).
Il ne connaît aucune app : les ports lus sont ceux que le vocabulaire marque `context` et que le
modèle de l'élément range.
"""
from __future__ import annotations


def context_ports(model) -> list:
    """Les ports de CONTEXTE que le modèle d'élément range (table commune ou colonne), dans l'ordre
    du vocabulaire."""
    from wama.common.app_registry import is_context_token
    from wama.common.utils.app_modes import INPUT_TYPES
    from wama.common.utils.port_fields import port_field, table_ports
    model = model if isinstance(model, type) else type(model)
    held = set(table_ports(model))
    return [token for token in INPUT_TYPES
            if is_context_token(token) and (token in held or port_field(model, token))]


def context_files(element) -> list:
    """Les fichiers de contexte de `element` (`FieldFile`), port par port, dans l'ordre des rangs."""
    from wama.common.utils.port_fields import port_files
    return [value for port in context_ports(element) for value in port_files(element, port)]


def card_context(element, *, console=None, language: str = 'fr') -> str:
    """Le contexte de `element`, en un bloc de texte prêt à donner au modèle — '' sans contexte.
    La lecture et ses bornes sont celles de `comprehend_files` ; `console` (celle du process,
    `ctx.console`) reçoit ce qu'elle dit. Ne lève jamais."""
    from wama.common.utils.reference_comprehension import comprehend_files
    paths = []
    for value in context_files(element):
        try:
            paths.append(value.path)
        except Exception:                           # stockage sans chemin local : ignoré
            continue
    return comprehend_files(paths, language=language, console=console) if paths else ''
