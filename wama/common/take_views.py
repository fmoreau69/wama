"""Les PRISES en direct, vues de qui tient les appareils (`services/live_takes.py`, 2026-12-28) : une page, ou un
poste d'acquisition avec son jeton (`api/v1/`, 2026-12-29), par les mêmes vues.

Chaque réponse porte l'HEURE DE WAMA (`Wama-Time`, secondes) : la demande est partie avant, la réponse arrive
après, donc l'horloge d'en face se situe à la moitié de l'aller-retour près. Un paquet VIDE sert à la demander.
"""
from __future__ import annotations

import functools
import json
import time

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, UnreadablePostError
from django.views.decorators.http import require_http_methods, require_POST

from wama.common.services import live_takes, sending_computers


def _refused(exc) -> JsonResponse:
    return JsonResponse({'error': str(exc), 'expected': exc.expected}, status=exc.status)


def _timed(view):
    @functools.wraps(view)
    def timed(request, *args, **kwargs):
        response = view(request, *args, **kwargs)
        response['Wama-Time'] = f'{time.time():.6f}'
        return response
    return timed


@_timed
@login_required
@require_http_methods(['GET', 'POST'])
def takes(request):
    """GET : les prises gardées qu'aucune card n'a prises. POST `{sources}` : en ouvrir une."""
    if request.method == 'GET':
        return JsonResponse({'takes': live_takes.takes_of(request.user), 'computers': sending_computers.computers_of(request.user)})
    try:
        return JsonResponse(live_takes.open_take(request.user, json.loads(request.body or '{}').get('sources')))
    except live_takes.TakeRefused as exc:
        return _refused(exc)
    except (ValueError, AttributeError):
        return JsonResponse({'error': 'Demande illisible.'}, status=400)


@_timed
@login_required
@require_POST
def take_packet(request, take, rank):
    """Corps : les octets ; `?offset=` : où ils s'écrivent ; `?began=` : l'heure de WAMA où la source a commencé,
    avec le premier. Un corps coupé en route n'est jamais écrit."""
    try:
        offset = int(request.GET.get('offset', ''))
        began = float(request.GET['began']) if request.GET.get('began') else None
        data = request.read(live_takes.PACKET_MAX + 1)
        if len(data) <= live_takes.PACKET_MAX and len(data) != int(request.META.get('CONTENT_LENGTH') or 0):
            raise ValueError('corps incomplet')
        return JsonResponse({'size': live_takes.write_packet(request.user, take, rank, offset, data, began)})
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
def sending_computer(request, pk, gesture):
    """`stop` : finir une écoute que WAMA mène. `forget` : retirer un poste, sa clé ne vaut plus rien."""
    done = {'stop': sending_computers.ask_stop, 'forget': sending_computers.forget}[gesture](request.user, pk)
    return JsonResponse({'done': True} if done else {'error': "Ce poste n'est pas là, ou ne s'arrête que sur son PC."}, status=200 if done else 404)


@login_required
@require_POST
def take_discard(request, take):
    try:
        live_takes.discard_take(request.user, take)
    except live_takes.TakeRefused as exc:
        return _refused(exc)
    return JsonResponse({'discarded': take})
