"""
Les FICHIERS d'une card, par une route (2026-12-31, `CARD_DESIGN` « La card d'entrée imbriquée ») : les voir, les
remplacer, en ajouter, en retirer. Adressée comme l'aperçu ; jumelle des outils `get_item_files` et
`change_item_files`, sur le même service (`services/card_inputs.py`).
"""
from __future__ import annotations

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse


@login_required
def card_inputs(request, app_name: str, pk):
    """GET : ce que la card a reçu, port par port, et ce qui peut s'y changer (`card_inputs.held`).
    POST : les fichiers, téléversés ou désignés sous l'id de leur port — le contrat du dépôt
    (`media_paths.received_port`). `rank` nomme celui qu'on remplace sur une entrée qui en garde plusieurs ;
    `remove=<port>` avec `rank` le retire. 409 quand la card ne peut pas les prendre, la raison en clair ;
    `new_cards` dit que ces fichiers feraient de nouvelles cards."""
    from wama.common.services import card_inputs as inputs
    from wama.common.services.forks import writing
    from wama.common.utils.media_paths import received_port
    from wama.common.utils.scoping import changeable_or_404, visible_or_404
    from wama.common.version_views import _model_or_404
    model = _model_or_404(app_name)
    if request.method == 'GET':
        return JsonResponse(inputs.held(visible_or_404(model, request.user, pk=pk)))
    if request.method != 'POST':
        return JsonResponse({'error': 'GET ou POST.'}, status=405)
    card = changeable_or_404(model, request.user, pk=pk)
    rank = request.POST.get('rank', '')
    rank = int(rank) if rank.isdigit() else None
    gone = request.POST.get('remove', '')
    try:
        given = {}
        if gone:
            inputs.check(card, gone, [])
        else:
            for port in [p['id'] for p in inputs.held(card)['ports']]:
                received = received_port(request, request.user, app_name, port)
                if received.refusal:
                    raise inputs.InputsRefused(received.refusal)
                if received:
                    inputs.check(card, port, received)          # tout se juge avant que rien ne s'écrive
                    given[port] = received
            if not given:
                raise inputs.InputsRefused(inputs.fixed_reason(card) or "Aucun fichier reçu pour cette card.")
        with writing(request.user, card) as own:
            done = [inputs.change(own, gone, rank=rank, remove=True, user=request.user)] if gone else [
                inputs.change(own, port, received, rank=rank, user=request.user) for port, received in given.items()]
    except inputs.InputsRefused as refused:
        return JsonResponse({'error': str(refused), 'new_cards': refused.new_cards}, status=409)
    return JsonResponse({**inputs.held(own), 'changed': done})
