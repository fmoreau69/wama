"""
La PROTECTION d'un élément, vue de la page (`ROADMAP §16.4bis`) — le sous-menu « Protection » d'une card, d'un
lot, d'une sélection, d'un classeur ou d'une ligne de registre, et la pastille de ce qui est protégé. Jumelles
des outils `read_item_protection` et `set_item_protection`, sur le même service (`services/protection.py`), qui
décide seul.
"""
from __future__ import annotations

import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from wama.common.services import protection
from wama.common.services.binders import BinderRefused

#: Combien d'éléments une requête désigne au plus (une file entière tient largement dedans).
MOST = 1000


def _asked(request) -> tuple:
    """`(coordonnées, corps)` d'une demande `{elements: [[famille, nature, clé], …], …}`."""
    data = json.loads(request.body or '{}')
    coords = [tuple(c) for c in data.get('elements') or []]
    if any(len(c) != 3 for c in coords) or len(coords) > MOST:
        raise ValueError
    return coords, data


@login_required
@require_POST
def read(request):
    """Ce qui est PROTÉGÉ parmi ces éléments : `{protected: [[famille, nature, clé, niveau, libellé], …]}` —
    seulement ce que le compte voit. Une lecture, en POST : une file entière ne tient pas dans une adresse.
    Avec `detail` (UN élément) : tout ce que son sous-menu montre (`protection.describe`)."""
    try:
        coords, data = _asked(request)
        found = protection.elements_of(request.user, coords)
    except (ValueError, TypeError, AttributeError, BinderRefused):
        return JsonResponse({'error': "Éléments illisibles."}, status=400)
    if data.get('detail'):
        if len(coords) != 1 or not found:
            return JsonResponse({'error': "Élément introuvable, ou qui ne se protège pas."}, status=404)
        return JsonResponse(protection.describe(next(iter(found.values())), request.user))
    levels = {id(item): level for item, level in protection.protected_elements(found.values())}
    return JsonResponse({'known': [list(coord) for coord in found], 'protected': [[*coord, levels[id(item)], protection.LABELS[levels[id(item)]]]
                                       for coord, item in found.items() if id(item) in levels]})


@login_required
@require_POST
def ask(request):
    """Corps JSON `{elements: [coordonnée]}` : DEMANDER que la protection de cet élément, tenue par un autre,
    soit levée (`protection_requests.ask`) — jumelle de l'outil `request_protection_lift`."""
    from wama.common.services import protection_requests
    try:
        coords, _data = _asked(request)
        found = protection.elements_of(request.user, coords)
    except (ValueError, TypeError, AttributeError, BinderRefused):
        return JsonResponse({'error': "Demande illisible."}, status=400)
    if len(coords) != 1 or not found:
        return JsonResponse({'error': "Élément introuvable, ou qui ne se protège pas."}, status=404)
    try:
        return JsonResponse({'success': True, **protection_requests.ask(request.user, next(iter(found.values())))})
    except protection.ProtectionRefused as exc:
        return JsonResponse({'error': str(exc)}, status=exc.status)


@login_required
@require_POST
def write(request):
    """Corps JSON `{elements, level}` ('' : ne plus protéger) : le geste du PROPRIÉTAIRE, sur un élément ou une
    sélection. Tout ou rien : un refus nomme sa raison, et rien n'est changé."""
    from django.db import transaction
    try:
        coords, data = _asked(request)
        found = protection.elements_of(request.user, coords)
    except (ValueError, TypeError, AttributeError, BinderRefused):
        return JsonResponse({'error': "Demande illisible."}, status=400)
    if not coords or len(found) != len(set(coords)):
        return JsonResponse({'error': "Élément introuvable, ou qui ne se protège pas."}, status=404)
    try:
        with transaction.atomic():
            done = [protection.set_level(request.user, item, str(data.get('level') or ''))
                    for item in found.values()]
    except protection.ProtectionRefused as exc:
        return JsonResponse({'error': str(exc)}, status=exc.status)
    return JsonResponse({'success': True, 'count': len(done), **(done[0] if len(done) == 1 else {})})
