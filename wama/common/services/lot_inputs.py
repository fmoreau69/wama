"""
Les FICHIERS d'un lot de fichiers différents : les voir, en ajouter, en retirer (2026-12-31, `CARD_DESIGN` « La card
d'entrée imbriquée », accord de Fabien du 2026-12-29 : « ajouter = une card, retirer = supprimer la sienne »).

Rien de neuf à côté des gestes de la file : une card y naît par la vue de DÉPÔT de son app, entre dans le lot par la vue
du glisser-déposer (qui refuse une autre nature), en part par la vue de sa corbeille — chacune rejouée pour la même
personne. Ce que le lot ajoute : la card qui arrive prend les réglages que TOUTES ses sœurs partagent.
"""
from __future__ import annotations

import copy
import json
import logging

logger = logging.getLogger(__name__)


def held(lot, model, user) -> dict:
    """`card_inputs.held`, pour un lot : une entrée, et un fichier par card — `rank` y est l'id de la card."""
    from wama.common.utils.batch_common import batch_elements, visible_members
    cards = visible_members(user, lot, batch_elements(lot, model))
    port, files = _work_port(cards)
    mine = lot.user_id == user.pk
    return {'app': model._meta.app_label, 'id': lot.pk, 'lot': True, 'domain': _domain(cards), 'fixed': '', 'source': None,
            'busy': '', 'arriving': False,
            'ports': [{**port, 'several': True, 'required': True, 'files': files, 'replaceable': mine,
                       'removable': mine and len(files) > 1}] if port else []}


def _domain(cards) -> str:
    from wama.common.utils.app_modes import element_domain_or_first
    return (element_domain_or_first(cards[0]) or '') if cards else ''


def _work_port(cards) -> tuple:
    """Le port de travail où les cards tiennent leur fichier, et ces fichiers. `(None, [])` : elles n'en ont pas (un lot
    de textes, de consignes)."""
    from wama.common.app_registry import category_of_path, file_natures, port_accept
    from wama.common.services import card_inputs
    from wama.common.utils.port_fields import ranked_files
    if not cards:
        return None, []
    ports = {p['id']: p for p in card_inputs._ports(cards[0]) if p.get('group') == 'travail'}
    found, files = None, []
    for card in cards:
        port, rank, value = next(((p, r, v) for p, r, v in ranked_files(card) if p in ports), (None, 0, None))
        if port is None or port != (found or port):
            continue
        found = port
        files.append({'rank': card.pk, 'path': value.name, 'nature': category_of_path(value.name),
                      'name': card_inputs.file_name(card, port, rank, value), **card_inputs._shown(value)})
    if found is None:
        return None, []
    port = ports[found]
    return {'id': found, 'label': port.get('label') or found,
            'accept': port_accept(cards[0]._meta.app_label, file_natures(port))}, files


def _replay(request, app: str, gesture: str, domain: str, args=None, data=None, files=None) -> dict:
    """La vue `gesture` de l'app, jouée pour la même personne avec ces seuls champs — sans recopier un fichier lourd,
    ni rien retenir au volet. Rend sa réponse ; lève `ValueError` avec la raison d'un refus."""
    from django.http import Http404, QueryDict
    from django.urls import resolve, reverse
    from django.utils.datastructures import MultiValueDict
    from wama.common.manifests.codegen.urls_gen import served_route
    from wama.common.utils.app_modes import route_prefix
    from wama.common.utils.param_schema import SettingsRefused
    from wama.common.utils.user_settings import replayed_gesture
    prefix = route_prefix(app, domain) if domain else ''
    route = served_route(app, gesture, args, prefix=f'{prefix}_' if prefix else '')
    if not route:
        raise ValueError("cette app ne le permet pas.")
    view, view_args, view_kwargs = resolve(reverse(f'{app}:{route}', args=args))
    one = copy.copy(request)
    one._post, one._files = QueryDict(mutable=True), MultiValueDict(files or {})
    one._post.update(data or {})
    one.gesture_place = 'batch'
    try:
        with replayed_gesture():
            response = view(one, *view_args, **view_kwargs)
    except (SettingsRefused, Http404) as refused:
        raise ValueError(str(refused) or 'introuvable.')
    try:
        payload = json.loads(response.content)
    except ValueError:
        payload = {}
    payload = payload if isinstance(payload, dict) else {}
    reason = payload.get('error') or payload.get('reason')
    if response.status_code >= 400 or payload.get('success') is False or payload.get('moved') is False:
        raise ValueError(reason or f'refusé ({response.status_code}).')
    return payload


def _shared_settings(cards) -> dict:
    """Les réglages que TOUTES les cards du lot partagent — ce qu'une card qui y entre doit porter aussi."""
    from wama.common.services.batch_settings import settings_of
    from wama.common.utils.app_modes import element_schema
    snapshots = [settings_of(card, element_schema(card)) for card in cards]
    first = snapshots[0] if snapshots else {}
    return {name: value for name, value in first.items() if all(s.get(name) == value for s in snapshots[1:])}


def add(request, lot, model, port: str, arrival: dict) -> dict:
    """UN fichier de plus : `arrival` = `{'data': …}` (désigné) ou `{'files': …}` (envoyé), sous l'id de son port. Rend
    `{id, apart}` ; `apart` : pourquoi la card reste à part (une autre nature). Lève `ValueError` : aucune card."""
    from wama.common.services.batch_settings import own_settings
    from wama.common.utils.app_modes import domain_birth_field, element_schema
    from wama.common.utils.batch_common import batch_elements
    from wama.common.utils.batch_views import write_element_settings
    app, sisters = model._meta.app_label, batch_elements(lot, model)
    domain, shared = _domain(sisters), _shared_settings(sisters)
    birth = domain_birth_field(app, domain) if domain else None
    made = _replay(request, app, 'upload', domain, data={**(dict([birth]) if birth else {}), **arrival.get('data', {})},
                   files=arrival.get('files')).get('id')
    if made in (None, ''):
        raise ValueError("l'app n'a créé aucune card.")
    try:
        _replay(request, app, 'move_to_batch', domain, [made], {'batch_id': str(lot.pk)})
    except ValueError as refused:
        return {'id': made, 'apart': str(refused)}
    card = model.objects.get(pk=made)
    mine = own_settings(card, element_schema(card))              # tirés de SON fichier : ils restent les siens
    try:
        write_element_settings(card, {k: v for k, v in shared.items() if k not in mine}, user=request.user, place='batch')
    except ValueError as refused:
        logger.info("[lot_inputs] card %s entrée dans le lot %s avec ses propres réglages : %s", made, lot.pk, refused)
    return {'id': made, 'apart': ''}


def remove(request, lot, model, pk: int) -> None:
    """La card `pk` quitte la file, par sa corbeille : son fichier est libéré. Lève `ValueError` avec la raison."""
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.utils.batch_common import batch_elements
    cards = batch_elements(lot, model)
    card = next((one for one in cards if one.pk == pk), None)
    if card is None:
        raise ValueError(f"la card #{pk} n'est pas dans ce lot.")
    if len(cards) < 2:
        raise ValueError("c'est la dernière card du lot : supprimez le lot.")
    if getattr(card, 'status', None) in OPEN_STATES:
        raise ValueError(f"la card #{pk} est en cours de traitement : arrêtez-la d'abord.")
    _replay(request, model._meta.app_label, 'delete', _domain([card]), [pk])
