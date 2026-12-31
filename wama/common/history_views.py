"""
L'HISTORIQUE d'une card, vu de la page (`WAMA_COLLABORATION §7.0bis`, 2026-12-09) — la liste de ses
gestes, défaire, rétablir : sur toute la card (Ctrl+Z / Ctrl+Y) ou sur une seule de ses pistes. Adressé
comme l'aperçu ; jumeau des outils `get_item_history` et `undo_item_gestures`, sur le même service
(`services/card_history.py`).

⚠ Ce ne sont PAS les versions (`version_views.py`) : une version est un état gardé de la card, elle
n'entre jamais dans l'historique.
"""
from __future__ import annotations

import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods


def _int(value, default: int) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def history_panel(app_name: str, item, user) -> dict:
    """Ce que le volet montre de l'historique de `item` — la jumelle de `version_panel` (décision 6 du
    2026-12-08 : « deux briques au volet droit, contextuelles […] la card cliquée montre les siennes ») :
    `{url, total, undo, redo, editable}`, et `{}` pour une card sans geste — la brique de l'historique
    ne paraît qu'une fois un geste fait. La liste elle-même se lit à `url` (la route de l'historique),
    comme la ligne de temps ; défaire et rétablir y restent à qui peut CHANGER la card, elle ou sa
    version (mode « Modification »)."""
    from django.urls import reverse

    from wama.common.services import card_history
    from wama.common.utils.scoping import can_change
    found = card_history.totals(item)
    if not found['total']:
        return {}
    return {'url': reverse('common:api_card_history', args=[app_name, item.pk]), 'total': found['total'],
            'undo': found['undo'], 'redo': found['redo'], 'editable': bool(can_change(user, item))}


def _upstream_question(item, process: str) -> dict:
    """La question d'avant le ▶ de l'étape `process` (`AppPipeline.upstream_question`) ; `{}` pour
    la card entière, une card sans pipeline, ou rien à demander."""
    if not process:
        return {}
    from wama.common.services.process_pipeline import pipeline_of
    pipeline = pipeline_of(item)
    return pipeline.upstream_question(item, process, pipeline.requested_model(item)) if pipeline else {}


@login_required
@require_http_methods(['GET', 'POST'])
def card_history(request, app_name: str, pk):
    """GET : la liste des gestes de la card, du plus récent (`?limit=&offset=`), et combien on peut en
    défaire et en rétablir, piste par piste. `?relaunch=1&process=<clé>` : ce que la relance (de ce
    process, ou de la card entière) régénère parmi les cibles de l'historique (`card_history.regenerated`),
    et, pour le ▶ d'un process, ce qu'il doit DEMANDER avant de rejouer un amont périmé (`upstreams`,
    `AppPipeline.upstream_question` — `{}` quand il n'y a rien à demander).
    POST, corps JSON `{action: undo|redo, target?, count?, every?, confirm?}` : défaire (rétablir) le
    dernier geste de la card — ou de la piste `target` —, `count` gestes, ou tous (`every`) ; `{action: to,
    seq, confirm?}` : le clic sur une ligne de la liste, la card revenue à l'état juste après ce geste
    (`card_history.go_to`) ; `{action:
    settle, targets, confirm?}` : la remise à zéro ciblée d'avant une relance (`card_history.settle`). Il faut
    pouvoir CHANGER la card (`changeable_or_404` : en « Modification », le geste va à sa version). 409 et `confirm` quand le geste est celui d'un autre
    compte ; 400 et la raison quand il n'y a rien à faire."""
    from wama.common.services import card_history as history
    from wama.common.utils.media_marks import EditRefused
    from wama.common.utils.preview_utils import _viewed_item
    from wama.common.services.access_requests import record_collaborator_gesture
    from wama.common.services.forks import writing
    from wama.common.utils.scoping import can_edit, changeable_or_404
    from wama.common.version_views import _model_or_404
    if request.method == 'GET':
        item, refusal = _viewed_item(request, app_name, pk)
        if refusal is not None:
            return refusal
        if request.GET.get('relaunch'):
            process = str(request.GET.get('process') or '')
            # `keep=1` : la réponse « ne pas rejouer les amonts » est déjà donnée — ce que la
            # relance régénère se lit sans eux, et la question ne se repose pas.
            kept = bool(process and request.GET.get('keep'))
            return JsonResponse({'app': app_name, 'id': item.pk,
                                 **history.regenerated(item, process, keep_upstreams=kept),
                                 'upstreams': {} if kept else _upstream_question(item, process)})
        listed = history.entries(item, limit=_int(request.GET.get('limit'), history.PAGE) or history.PAGE,
                                 offset=_int(request.GET.get('offset'), 0), removed=can_edit(request.user, item))
        return JsonResponse({'app': app_name, 'id': item.pk, **listed, 'targets': history.counts(item)})
    item = changeable_or_404(_model_or_404(app_name), request.user, pk=pk)
    if can_edit(request.user, item):
        record_collaborator_gesture(request.user, item, 'regle')
    try:
        asked = json.loads(request.body or b'{}')
    except ValueError:
        asked = None
    if isinstance(asked, dict) and asked.get('action') == 'settle' and isinstance(asked.get('targets'), list):
        try:
            with writing(request.user, item) as own:
                settled = history.settle(own, [str(t) for t in asked['targets']], user=request.user,
                                         confirm=bool(asked.get('confirm')))
        except history.NeedsConfirm as asking:
            return JsonResponse({'app': app_name, 'id': item.pk, 'confirm': str(asking),
                                 'authors': asking.authors}, status=409)
        return JsonResponse({'app': app_name, 'id': own.pk, 'settled': settled,
                             'counts': history.counts(own)})
    if not isinstance(asked, dict) or asked.get('action') not in ('undo', 'redo', 'to'):
        return JsonResponse({'error': "Corps attendu : {action: undo|redo, target?, count?, every?}, "
                                      "{action: to, seq} ou {action: settle, targets}."}, status=400)
    try:
        with writing(request.user, item) as own:        # refusé : aucune version ne naît pour lui
            if asked['action'] == 'to':
                done = history.go_to(own, _int(asked.get('seq'), 0), user=request.user,
                                     confirm=bool(asked.get('confirm')))
            else:
                done = history.step(own, redo=asked['action'] == 'redo', target=str(asked.get('target') or ''),
                                    count=_int(asked.get('count'), 1) or 1, every=bool(asked.get('every')),
                                    user=request.user, confirm=bool(asked.get('confirm')))
    except history.NeedsConfirm as asking:
        return JsonResponse({'app': app_name, 'id': item.pk, 'confirm': str(asking),
                             'authors': asking.authors}, status=409)
    except (EditRefused, ValueError) as refused:
        # Une reconstruction refusée par sa porte (une image clé hors des bornes du réglage) se DIT.
        return JsonResponse({'app': app_name, 'id': item.pk, 'error': str(refused)}, status=400)
    return JsonResponse({'app': app_name, 'id': own.pk, **done})
