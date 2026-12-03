"""
Les VERSIONS d'une card, vues de la page (2026-12-03, `WAMA_COLLABORATION §7.0`) : garder son résultat
présent, supprimer une version gardée. Adressées comme l'aperçu ; les jumelles des outils
`keep_item_version` et `delete_item_version`, sur le même service (`services/revisions.py`).

REGARDER une version n'a pas de route à elle : l'aperçu et les infos communs prennent `?version=N`. La
LISTE des versions accompagne les infos de la card, et seulement quand elle en a (`version_panel`).
"""
from __future__ import annotations

from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.views.decorators.http import require_POST


def version_panel(app_name: str, item, user) -> dict:
    """Ce que le volet montre des versions de `item` : `{rows, editable, url}` ; `{}` pour une card qui
    n'en a pas — rien ne change pour elle."""
    from django.urls import reverse

    from wama.common.services.revisions import version_rows
    from wama.common.utils.scoping import can_edit
    rows = version_rows(app_name, item)
    if not rows:
        return {}
    return {'rows': rows, 'editable': can_edit(user, item),
            'url': reverse('common:api_card_version_keep', args=[app_name, item.pk])}


def _editable_item(request, app_name: str, pk):
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.common.utils.scoping import editable_or_404
    model = PreviewRegistry.get_model(app_name) if PreviewRegistry.is_registered(app_name) else None
    if model is None:
        raise Http404("surface inconnue")
    return editable_or_404(model, request.user, pk=pk)


@login_required
@require_POST
def keep_card_version(request, app_name: str, pk):
    """GARDER le résultat présent de la card comme une version. 409 et la raison quand il n'y a rien à
    garder : la relance qui suit effacerait ce que l'utilisateur croit gardé."""
    from wama.common.services.revisions import keep_version, version_rows
    item = _editable_item(request, app_name, pk)
    try:
        kept = keep_version(app_name, item, user=request.user)
    except ValueError as refused:
        return JsonResponse({'error': str(refused)}, status=409)
    return JsonResponse({'kept': kept.number, 'versions': version_rows(app_name, item)})


@login_required
@require_POST
def delete_card_version(request, app_name: str, pk, number: int):
    """SUPPRIMER une version gardée : son contenu part, la trace du passage et la card restent."""
    from wama.common.services.revisions import delete_version, version_rows
    item = _editable_item(request, app_name, pk)
    try:
        delete_version(app_name, item, number)
    except LookupError as refused:
        return JsonResponse({'error': str(refused)}, status=404)
    return JsonResponse({'deleted': number, 'versions': version_rows(app_name, item)})
