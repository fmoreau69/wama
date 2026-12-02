"""LE CONTEXTE D'UNE CARD — ce que lisent les process qui analysent (2026-12-02).

Décision de Fabien (`WAMA_MEMORY` 4ᵉ surface) : *« ajouter des fichiers contextuels directement dans
la card sans pour autant les ajouter à son RAG »*, et *« un sélecteur en modale à partir du RAG dans
la card d'entrée v4 des apps »*. Les deux gestes remplissent le MÊME port, `context_document`
(`app_modes.INPUT_TYPES`, marqué `context`) : un fichier déposé, ou le texte d'un document du RAG
choisi (`wama-rag-pick.js`), rangé comme un `.txt`. La card garde donc son contexte tel qu'il était
au moment du choix, et la duplication, le retrait et la copie d'une card le portent sans une ligne
de plus (`port_fields`, table commune des entrées).

Ce module en est la LECTURE, une fois pour toutes les apps : un process d'analyse (le résumé et la
cohérence du Describer, premier client) demande `card_context(élément)` et passe son texte à la
fonction de `llm_utils` qui l'appelle (`context=`, `llm_utils.with_context`). Il ne connaît aucune
app : les ports lus sont ceux que le vocabulaire marque `context` et que le modèle de l'élément
range. Un document qui ne se lit pas comme un texte est nommé, pas lu.
"""
from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

#: Le texte de contexte gardé au plus pour un appel : un modèle de langage local lit ~8 000
#: caractères de source (`llm_utils.generate_meeting_summary`) ; le contexte n'en prend pas plus.
CONTEXT_MAX_CHARS = 8_000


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


def card_context(element, *, max_chars: int = CONTEXT_MAX_CHARS, console=None) -> dict:
    """Le contexte de `element` : `{'text', 'sources', 'truncated'}` — chaque document sous son nom
    (`### <nom>`), dans l'ordre des rangs ; `sources` les nomme tous, `truncated` dit qu'une borne a
    coupé. `{'text': '', 'sources': [], 'truncated': False}` sans contexte. Ne lève jamais : un
    document illisible est nommé dans `sources` et sauté. `console` (celle du process,
    `ctx.console`) : ce qui est lu y est DIT, une ligne — rien sans contexte."""
    found = _read_context(element, max_chars)
    if console is not None and found['sources']:
        console(f"Contexte de la card : {', '.join(found['sources'])}"
                + (' (tronqué)' if found['truncated'] else ''))
    return found


def _read_context(element, max_chars: int) -> dict:
    from pathlib import Path

    from wama.common.utils.port_fields import input_rows, port_files
    from wama.common.utils.reference_comprehension import TEXT_DOCUMENT_EXTS, read_document_text

    parts, sources, used, truncated = [], [], 0, False
    for port in context_ports(element):
        names = {getattr(row.file, 'name', ''): row.original_name for row in input_rows(element, port)}
        for value in port_files(element, port):
            name = names.get(getattr(value, 'name', '')) or os.path.basename(getattr(value, 'name', ''))
            sources.append(name)
            if used >= max_chars:
                truncated = True
                continue
            try:
                path = Path(value.path)
                text = (read_document_text(path) if path.suffix.lower() in TEXT_DOCUMENT_EXTS
                        else '') or ''
            except Exception as e:              # fichier absent, dépendance manquante : sauté, nommé
                logger.warning('[card_context] %s illisible : %s', name, e)
                text = ''
            text = text.strip()
            if not text:
                continue
            room = max_chars - used
            if len(text) > room:
                text, truncated = text[:room] + '…', True
            parts.append(f'### {name}\n{text}')
            used += len(text)
    return {'text': '\n\n'.join(parts), 'sources': sources, 'truncated': truncated}
