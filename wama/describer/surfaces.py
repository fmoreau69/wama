"""Surface du describer — DÉCLARÉE, servie par les vues communes (`common/surface_views`).

`text` (2026-12-04) : la DESCRIPTION, corrigée section par section, à côté des modifications que
propose le contrôle de cohérence (`text_proposals`) — il rendait une version corrigée entière que
rien ne permettait d'appliquer. Ce que le modèle a écrit reste dans les versions. Le résumé et la
cohérence, qui lisent la description, passent périmés (`function_specs`, `watched`) ; « Appliquer »
rejoue le contrôle.
"""
from wama.common.surfaces import BrickSlot, Surface, register_surface, validate_text


def _text_available(item) -> tuple:
    if not (item.result_text or '').strip():
        return False, "Rien à corriger : lancer d'abord la description."
    return True, ''


register_surface(Surface(
    app='describer', key='text', label='Corriger le texte',
    model='describer.Description',
    slots=(BrickSlot('text', 'text_sections', 0, 0, 12, 20, {'title': 'Description'}),
           BrickSlot('actions', 'surface_actions', 0, 0, 1, 5, zone='panel'),
           BrickSlot('proposals', 'text_proposals', 0, 5, 1, 12, zone='panel'),
           BrickSlot('versions', 'revision_history', 0, 17, 1, 4, zone='panel')),
    reads={},
    edits='result_text', validate=validate_text,
    reruns='coherence',
    available=_text_available,
    witness={'result_text': '# Témoin\n\nLa description, une section.', 'status': 'SUCCESS'}))
