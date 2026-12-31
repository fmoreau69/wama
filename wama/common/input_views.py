"""
Les FICHIERS d'une card, par une route (2026-12-31, `CARD_DESIGN` « La card d'entrée imbriquée ») : les voir, les
remplacer, en ajouter, en retirer. Adressée comme l'aperçu ; jumelle des outils `get_item_files` et
`change_item_files`, sur le même service (`services/card_inputs.py`).
"""
from __future__ import annotations

from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse


@login_required
def card_inputs(request, app_name: str, pk):
    """GET : ce que la card a reçu, port par port, et ce qui peut s'y changer (`card_inputs.held`) ; `?pane=1` y joint
    `html`, l'onglet « Éléments d'entrée » prêt à poser.
    POST : les fichiers, téléversés ou désignés sous l'id de leur port — le contrat du dépôt
    (`media_paths.received_port`). `rank` nomme celui qu'on remplace sur une entrée qui en garde plusieurs ;
    `remove=<port>` avec `rank` le retire, ou plusieurs `remove=<port>:<rang>`, avec ou sans fichiers.
    `start=<secondes>` règle le départ d'une piste ajoutée à un morceau ; ses pistes, la card du morceau les reçoit sous
    l'entrée `added_parts.PORT`, et `remove=<cette entrée>:<card>` en retire une par sa corbeille.
    `address=<port>:<adresse>` le télécharge en arrière-plan, la card garde le sien jusque-là. 409 quand la card ne
    peut pas les prendre, la raison en clair ; `new_cards` dit que ces fichiers feraient de nouvelles cards."""
    from wama.common.services import added_parts, card_history, card_inputs as inputs
    from wama.common.services.forks import writing
    from wama.common.utils.media_paths import received_port
    from wama.common.utils.scoping import changeable_or_404, visible_or_404
    from wama.common.version_views import _model_or_404
    model = _model_or_404(app_name)
    if request.method == 'GET':
        card = visible_or_404(model, request.user, pk=pk)
        payload = inputs.held(card)
        try:
            changeable_or_404(model, request.user, pk=pk)
        except Http404:
            payload = inputs.read_only(payload)
        if request.GET.get('pane'):
            payload['html'] = _pane(request, app_name, payload)
        return JsonResponse(payload)
    if request.method != 'POST':
        return JsonResponse({'error': 'GET ou POST.'}, status=405)
    card = changeable_or_404(model, request.user, pk=pk)
    if 'start' in request.POST:
        try:
            return JsonResponse(added_parts.set_start(card, request.POST['start'], user=request.user,
                                                      place=card_history.page_place(request.POST.get('place'), 'settings')))
        except inputs.InputsRefused as refused:
            return JsonResponse({'error': str(refused)}, status=409)
    rank = request.POST.get('rank', '')
    rank = int(rank) if rank.isdigit() else None
    gone = []
    for one in filter(None, request.POST.getlist('remove')):
        port, _sep, at = one.partition(':')
        gone.append((port, int(at) if at.isdigit() else rank))
    parts = [at for port, at in gone if port == added_parts.PORT]
    gone = [one for one in gone if one[0] != added_parts.PORT]
    try:
        given = {}
        for port in [p['id'] for p in inputs.held(card)['ports']]:
            received = received_port(request, request.user, app_name, port)
            if received.refusal:
                raise inputs.InputsRefused(received.refusal)
            if received:
                given[port] = received
        addresses = [one.partition(':')[::2] for one in request.POST.getlist('address') if one.partition(':')[2]]
        if not given and not gone and not addresses and not parts:
            raise inputs.InputsRefused(inputs.fixed_reason(card) or "Aucun fichier reçu pour cette card.")
        with writing(request.user, card) as own:
            for port, address in addresses:
                inputs.check(own, port, ())
            cards = _parts_to_remove(own, parts)
            done = inputs.change_all(own, given, gone, rank=rank, user=request.user)
        for part in cards:
            _remove_part(request, part)
        for port, address in addresses:
            inputs.fetch_address(own, port, address, user=request.user)
    except inputs.InputsRefused as refused:
        return JsonResponse({'error': str(refused), 'new_cards': refused.new_cards}, status=409)
    own = model.objects.get(pk=own.pk)                       # ses pistes ont pu changer : rien de retenu
    return JsonResponse({**inputs.held(own), 'changed': done, 'removed': [part.pk for part in cards]})


def _parts_to_remove(source, asked) -> list:
    """Les pistes ajoutées désignées par leur card, jugées avant que rien ne change."""
    from wama.common.services import added_parts
    from wama.common.services.card_inputs import InputsRefused, busy_reason
    held = {part.pk: part for part in added_parts.parts_of(source)} if asked else {}
    for pk in asked:
        if pk not in held:
            raise InputsRefused(f"La card #{pk} n'est pas une {type(source).PART_NOUNS[0]} ajoutée à celle-ci."
                                if pk else "Dites laquelle retirer : le numéro de sa card (`rank`).")
        if reason := busy_reason(source) or busy_reason(held[pk]):
            raise InputsRefused(reason)
    return [held[pk] for pk in dict.fromkeys(asked)]


def _remove_part(request, part) -> None:
    """Par la corbeille de sa card : son fichier est libéré, jamais effacé."""
    from wama.common.services.card_inputs import InputsRefused
    from wama.common.services.lot_inputs import _domain, _replay
    try:
        _replay(request, part._meta.app_label, 'delete', _domain([part]), [part.pk])
    except ValueError as refused:
        raise InputsRefused(str(refused))


@login_required
def lot_inputs(request, surface: str, pk: int):
    """Les fichiers d'un LOT de fichiers différents (`services/lot_inputs`), au même contrat que ceux d'une card : GET les
    rend, un par card ; POST en ajoute (une card chacun) et en retire (`remove=<port>:<card>` : sa card quitte la file).
    Outil : `add_file_to_batch`. Un refus n'arrête pas les autres : `{added, removed, apart: [{name, reason}], refused: [{name, reason}]}`."""
    from django.shortcuts import get_object_or_404
    from wama.common.services import lot_inputs as lots
    from wama.common.utils.batch_common import batch_model_for_app
    from wama.common.utils.media_paths import designation_field
    from wama.common.utils.scoping import visible_or_404
    from wama.common.version_views import _model_or_404
    model, batch_model = _model_or_404(surface), batch_model_for_app(surface)
    if batch_model is None:
        raise Http404(surface)
    if request.method == 'GET':
        payload = lots.held(visible_or_404(batch_model, request.user, pk=pk), model, request.user)
        if request.GET.get('pane'):
            payload['html'] = _pane(request, surface, payload)
        return JsonResponse(payload)
    if request.method != 'POST':
        return JsonResponse({'error': 'GET ou POST.'}, status=405)
    lot = get_object_or_404(batch_model, pk=pk, user=request.user)
    done = {'added': [], 'removed': [], 'apart': [], 'refused': []}
    for port in [p['id'] for p in lots.held(lot, model, request.user)['ports']]:
        arrivals = [(path.rsplit('/', 1)[-1], {'data': {designation_field(port): path}})
                    for path in request.POST.getlist(designation_field(port)) if path]
        arrivals += [(one.name, {'files': {port: [one]}}) for one in request.FILES.getlist(port)]
        for name, arrival in arrivals:
            try:
                made = lots.add(request, lot, model, port, arrival)
            except ValueError as refused:
                done['refused'].append({'name': name, 'reason': str(refused)})
                continue
            done['added'].append(made['id'])
            if made['apart']:
                done['apart'].append({'name': name, 'reason': made['apart']})
    for one in filter(None, request.POST.getlist('remove')):
        card = one.rpartition(':')[2]
        try:
            lots.remove(request, lot, model, int(card) if card.isdigit() else 0)
            done['removed'].append(int(card))
        except ValueError as refused:
            done['refused'].append({'name': f'#{card}', 'reason': str(refused)})
    if not done['added'] and not done['removed']:
        reasons = ' ; '.join(f"{r['name']} : {r['reason']}" for r in done['refused'])
        return JsonResponse({**done, 'error': reasons or "Aucun fichier reçu pour ce lot."}, status=409)
    return JsonResponse({'id': lot.pk, 'lot': True, **done})


def _pane(request, surface: str, payload: dict) -> str:
    """L'onglet « Éléments d'entrée » : les ports de la card d'entrée (`input_slots`), chacun avec ce qu'il tient."""
    from django.template.loader import render_to_string
    from wama.common.templatetags.wama_actions import input_slots
    slots = {slot['id']: slot for slot in input_slots(payload['app'], payload['domain'] or None)}
    ports = []
    for held in payload['ports']:
        slot = slots.get(held['id']) or {k: v for k, v in slots.get(held.get('like'), {}).items()
                                         if k in ('library_type', 'library_type_label', 'library_prefer', 'library_prefer_label')}
        if held['files'] or held['replaceable']:
            ports.append({**held, **slot, 'required': held['required'], 'active': not ports})
    work = next((p for p in ports if not payload.get('lot') and p.get('group') == 'travail' and p['replaceable'] and p['files']), None)
    said = '' if work is None else 'Une seule card : celle-ci.' if not work['several'] else (
        f"Une seule card : elle garde {'son fichier' if len(work['files']) == 1 else 'ses %d fichiers' % len(work['files'])}"
        ", dans l'ordre.")
    return render_to_string('common/_card_inputs.html', {
        'card': payload, 'ports': ports, 'work': said,
        'prefix': f"held-{'lot-' if payload.get('lot') else ''}{surface.replace('.', '-')}-{payload['id']}-"}, request=request)
