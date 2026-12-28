"""
Les VERSIONS d'une card, vues de la page (2026-12-03, `WAMA_COLLABORATION §7.0`) : garder son résultat
présent — celui d'une card, ou de chaque card d'un lot —, reprendre une version, la supprimer. Adressées
comme l'aperçu ; les jumelles des outils `keep_item_version`, `keep_batch_versions`, `restore_item_version`
et `delete_item_version`, sur le même service (`services/revisions.py`).

REGARDER une version n'a pas de route à elle : l'aperçu, les infos et le ⬇ communs prennent `?version=N`. La
LISTE des versions accompagne les infos de la card, et seulement quand elle en a (`version_panel`). En
COMPARER deux (2026-12-04) en a une : elle réunit deux états de la card, pour qui peut la voir.
"""
from __future__ import annotations

from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET, require_POST


# L'adresse du ⬇ d'une card par sa surface vit avec les liens du ⬇ (`export_formats`).
from wama.common.utils.export_formats import download_address


def version_panel(app_name: str, item, user) -> dict:
    """Ce que le volet montre des versions de `item` : `{rows, editable, deletable, url, compare, download}` — celles
    qu'on en a gardées —, et `people`, celles des AUTRES en mode « Modification » (`fork_review.rows`). `{}` pour une card
    qui n'a ni les unes ni les autres — rien ne change pour elle. Supprimer reste au propriétaire (E2)."""
    from django.urls import reverse

    from wama.common.services import fork_review
    from wama.common.services.revisions import version_rows, versions_on
    from wama.common.utils.scoping import can_edit
    # Désactivées, les versions ne se montrent pas (2026-12-13) : elles restent, réactiver les rend.
    rows = version_rows(app_name, item) if versions_on(app_name, item) else []
    people = fork_review.rows(app_name, item, user)
    if not rows:
        return {'rows': [], 'people': people} if people else {}
    return {'rows': rows, 'people': people, 'editable': can_edit(user, item),
            'compare': reverse('common:api_card_versions_compare', args=[app_name, item.pk]),
            'deletable': getattr(item, 'user_id', None) == getattr(user, 'pk', None),
            'url': reverse('common:api_card_version_keep', args=[app_name, item.pk]),
            'download': download_address(app_name, item)}


def _model_or_404(app_name: str):
    from wama.common.utils.preview_registry import PreviewRegistry
    model = PreviewRegistry.get_model(app_name) if PreviewRegistry.is_registered(app_name) else None
    if model is None:
        raise Http404("surface inconnue")
    return model


@require_GET
def compare_card_versions(request, app_name: str, pk):
    """Deux états de la card en regard — `?first=2&second=5` ; 0 : son résultat présent. Ce qui change de
    l'un à l'autre et leurs deux résultats (`version_compare.compared`), pour la visionneuse commune.
    `?with=<pk>` : une AUTRE card autour de la même originale — la version d'une personne (`fork_review.facing`).
    Jumelle de l'outil `compare_item_versions`."""
    from wama.common.services import fork_review
    from wama.common.services.version_compare import compared, compared_cards
    from wama.common.utils.preview_utils import _viewed_item
    item, refusal = _viewed_item(request, app_name, pk)
    if refusal is not None:
        return refusal
    other = None
    if request.GET.get('with'):
        other, refusal = _viewed_item(request, app_name, request.GET['with'])
        if refusal is not None:
            return refusal
    try:
        if other is not None:
            return JsonResponse(compared_cards(app_name, fork_review.facing(request.user, item, other), request))
        first, second = (int(request.GET.get(name) or 0) for name in ('first', 'second'))
        return JsonResponse(compared(app_name, item, first, second, request))
    except LookupError as refused:
        return JsonResponse({'error': str(refused)}, status=404)
    except ValueError as refused:
        return JsonResponse({'error': str(refused)}, status=400)


@login_required
@require_POST
def keep_card_version(request, app_name: str, pk):
    """GARDER le résultat présent de la card comme une version. 409 et la raison quand il n'y a rien à
    garder : la relance qui suit effacerait ce que l'utilisateur croit gardé."""
    from wama.common.services.revisions import keep_version, version_rows
    from wama.common.utils.scoping import editable_or_404
    item = editable_or_404(_model_or_404(app_name), request.user, trace='regle', pk=pk)
    try:
        kept = keep_version(app_name, item, user=request.user)
    except ValueError as refused:
        return JsonResponse({'error': str(refused)}, status=409)
    return JsonResponse({'kept': kept.number, 'versions': version_rows(app_name, item)})


#: Ce que la route de l'interrupteur lit comme « activées » (le menu de card poste un `FormData`).
_ON_WORDS = {'true': True, '1': True, 'false': False, '0': False}


@login_required
def switch_card_versions(request, app_name: str, pk):
    """L'INTERRUPTEUR des versions d'une card (2026-12-13, décision de Fabien : « un bouton Activer dans le
    menu contextuel des versions ») — jumelle de l'outil `set_item_versions`.
      • POST `{on}` : qui peut MODIFIER la card l'active ou la désactive ; désactiver n'efface rien ;
      • GET `?ids=1,2,…` (`pk` 0) : `{on: [ids]}` parmi les cards que le compte peut voir — UNE requête
        pour que le menu de card de toute une file sache lesquelles les ont activées."""
    from wama.common.services.revisions import set_versions, versions_on_ids
    from wama.common.utils.scoping import editable_or_404, listable_by
    model = _model_or_404(app_name)
    if request.method == 'GET':
        ids = [i for i in (request.GET.get('ids') or '').split(',') if i.strip()][:500]
        try:
            seen = list(listable_by(model.objects.filter(pk__in=ids), request.user))
        except (ValueError, TypeError):
            return JsonResponse({'error': "Identifiants illisibles."}, status=400)
        return JsonResponse({'app': app_name, 'on': sorted(versions_on_ids(app_name, seen))})
    if request.method != 'POST':
        return JsonResponse({'error': 'GET ou POST.'}, status=405)
    on = _ON_WORDS.get(str(request.POST.get('on', '')).lower())
    if on is None:
        return JsonResponse({'error': "Dire `on` : true ou false."}, status=400)
    item = editable_or_404(model, request.user, trace='regle', pk=pk)
    try:
        return JsonResponse(set_versions(app_name, item, on))
    except ValueError as refused:
        return JsonResponse({'error': str(refused)}, status=409)


@login_required
@require_POST
def keep_batch_versions(request, surface: str, pk: int):
    """GARDER une version de CHAQUE card réussie d'un lot — le même geste, card par card : les versions
    restent celles des cards. Rend combien, et pourquoi les autres n'en ont pas."""
    from wama.common.services import revisions
    from wama.common.utils.batch_common import batch_elements, batch_model_for_app, visible_members
    from wama.common.utils.scoping import editable_or_404
    batch_model, work_model = batch_model_for_app(surface), _model_or_404(surface)
    if batch_model is None:
        raise Http404("cette surface n'a pas de lot")
    batch = editable_or_404(batch_model, request.user, trace='regle', pk=pk)
    res = revisions.keep_versions(
        surface, visible_members(request.user, batch, batch_elements(batch, work_model)), user=request.user)
    if not res['kept']:
        return JsonResponse({**res, 'error': "Aucune card de ce lot n'a de résultat à garder."}, status=409)
    return JsonResponse(res)


@login_required
@require_POST
def restore_card_version(request, app_name: str, pk, number: int):
    """REPRENDRE une version : elle redevient le résultat de la card, qui est remplacé — `keep_present` en
    fait d'abord une version. 409 et la raison quand la card n'est pas en état de la recevoir."""
    from wama.common.services.revisions import restore_version, version_rows
    from wama.common.utils.scoping import editable_or_404
    item = editable_or_404(_model_or_404(app_name), request.user, trace='regle', pk=pk)
    try:
        restore_version(app_name, item, number, user=request.user,
                        keep_present=request.POST.get('keep_present') == 'true')
    except LookupError as refused:
        return JsonResponse({'error': str(refused)}, status=404)
    except ValueError as refused:
        return JsonResponse({'error': str(refused)}, status=409)
    item.refresh_from_db()
    return JsonResponse({'restored': number, 'versions': version_rows(app_name, item)})


@login_required
@require_POST
def take_card_version(request, app_name: str, pk):
    """REPRENDRE la version d'une autre personne (`version`, sa card) : l'originale devient ce qu'elle est — `keep_present`
    garde d'abord son résultat présent. Au propriétaire seul. Jumelle de l'outil `take_person_version`."""
    from wama.common.services.fork_review import take_back
    from wama.common.utils.scoping import owned_or_404
    item, version = owned_or_404(_model_or_404(app_name), request.user, pk=pk), request.POST.get('version') or ''
    if not version.isdigit():
        return JsonResponse({'error': "Dire `version` : la card de la personne."}, status=400)
    try:
        take_back(request.user, item, int(version), keep_present=request.POST.get('keep_present') == 'true')
    except LookupError as refused:
        return JsonResponse({'error': str(refused)}, status=404)
    except ValueError as refused:
        return JsonResponse({'error': str(refused)}, status=409)
    return JsonResponse({'taken': int(version)})


@login_required
@require_POST
def delete_card_version(request, app_name: str, pk, number: int):
    """SUPPRIMER une version gardée : son contenu part, la trace du passage et la card restent. Réservé au
    propriétaire, comme toute suppression."""
    from wama.common.services.revisions import delete_version, version_rows
    from wama.common.utils.scoping import owned_or_404
    item = owned_or_404(_model_or_404(app_name), request.user, pk=pk)
    try:
        delete_version(app_name, item, number)
    except LookupError as refused:
        return JsonResponse({'error': str(refused)}, status=404)
    return JsonResponse({'deleted': number, 'versions': version_rows(app_name, item)})
