"""Les PRISES en direct, vues de la page qui tient les appareils (`services/live_takes.py`, 2026-12-28)."""
from __future__ import annotations

import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, UnreadablePostError
from django.views.decorators.http import require_http_methods, require_POST

from wama.common.services import live_takes


def _refused(exc) -> JsonResponse:
    return JsonResponse({'error': str(exc), 'expected': exc.expected}, status=exc.status)


@login_required
@require_http_methods(['GET', 'POST'])
def takes(request):
    """GET : les prises gardées qu'aucune card n'a prises. POST `{sources}` : en ouvrir une."""
    if request.method == 'GET':
        return JsonResponse({'takes': live_takes.takes_of(request.user)})
    try:
        return JsonResponse(live_takes.open_take(request.user, json.loads(request.body or '{}').get('sources')))
    except live_takes.TakeRefused as exc:
        return _refused(exc)
    except (ValueError, AttributeError):
        return JsonResponse({'error': 'Demande illisible.'}, status=400)


@login_required
@require_POST
def take_packet(request, take, rank):
    """Corps : les octets ; `?offset=` : où ils s'écrivent. Un corps coupé en route n'est jamais écrit."""
    try:
        offset = int(request.GET.get('offset', ''))
        data = request.read(live_takes.PACKET_MAX + 1)
        if len(data) <= live_takes.PACKET_MAX and len(data) != int(request.META.get('CONTENT_LENGTH') or 0):
            raise ValueError('corps incomplet')
        return JsonResponse({'size': live_takes.write_packet(request.user, take, rank, offset, data)})
    except live_takes.TakeRefused as exc:
        return _refused(exc)
    except (ValueError, UnreadablePostError):
        return JsonResponse({'error': 'Morceau reçu incomplet.'}, status=400)


@login_required
@require_POST
def take_finish(request, take):
    """`{partial}` : ce qui est arrivé, sans rien ranger (le poste a encore la suite)."""
    try:
        partial = json.loads(request.body or '{}').get('partial') is True
        return JsonResponse(live_takes.finish_take(request.user, take, partial))
    except live_takes.TakeRefused as exc:
        return _refused(exc)
    except (ValueError, AttributeError):
        return JsonResponse({'error': 'Demande illisible.'}, status=400)


@login_required
@require_POST
def take_discard(request, take):
    try:
        live_takes.discard_take(request.user, take)
    except live_takes.TakeRefused as exc:
        return _refused(exc)
    return JsonResponse({'discarded': take})
