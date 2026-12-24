"""
Les CLASSEURS, vus de la page (`WAMA_COLLABORATION §4.9`, étape 1, 2026-12-24) — leur page, l'arbre du
volet gauche, « Classer dans… » d'une card, d'un lot, d'une sélection ou d'une ligne de registre, et le
filtre d'une file. Jumelles des outils `list_my_binders`, `list_binder_kinds`, `read_binder`, `manage_my_binder` et
`file_in_binder`, sur le même service (`services/binders.py`), qui décide seul.
"""
from __future__ import annotations

import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from wama.common.services import binders
from wama.common.utils.volet import volet

#: Combien d'éléments une requête désigne au plus (une file entière tient largement dedans).
MOST = 1000


def _coords(elements) -> list:
    """Les coordonnées demandées ; au-delà de `MOST`, un refus — jamais une part traitée en silence."""
    found = [tuple(c) for c in elements or []]
    if len(found) > MOST:
        raise binders.BinderRefused(f"Au plus {MOST} éléments à la fois ({len(found)} demandés).")
    return found


def _refused(exc) -> JsonResponse:
    return JsonResponse({'error': str(exc)}, status=exc.status)


@login_required
@require_GET
def state(request):
    """`?surface=` : ce que la file montre des classeurs (`binders.queue_state`) ; sans `surface`,
    l'arbre et le filtre qui vaut partout."""
    return JsonResponse(binders.queue_state(request.user, request.GET.get('surface') or ''))


@login_required
@require_GET
def kinds(request):
    """Les types de classeur, et ce que le compte peut y désigner (`binder_kinds.offered`)."""
    from wama.common.services.binder_kinds import offered
    return JsonResponse({'kinds': offered(request.user)})


@login_required
@require_POST
def filed(request):
    """Corps JSON `{elements: [[famille, nature, clé], …]}` : l'arbre, et combien de ces éléments chaque
    classeur contient déjà — les coches du sous-menu. Une lecture, en POST : une sélection entière ne
    tient pas dans une adresse."""
    try:
        coords = _coords(json.loads(request.body or '{}').get('elements'))
        found = binders.filed_in(request.user, coords)
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({'error': "Éléments illisibles."}, status=400)
    except binders.BinderRefused as exc:
        return _refused(exc)
    counts: dict = {}
    for holders in found.values():
        for pk in holders:
            counts[pk] = counts.get(pk, 0) + 1
    return JsonResponse({'binders': [{**b, 'filed': counts.get(b['pk'], 0)}
                                     for b in binders.tree(request.user)], 'asked': len(coords)})


@login_required
@require_POST
def act(request):
    """Un GESTE, corps JSON `{action, …}` : `create` (name, parent?, tone?, elements?), `update` (pk,
    name?, tone?), `kind` (pk, kind, subject? | new_name?), `move` (pk, parent?), `delete` (pk), `file` / `unfile` (pk, elements), `filter`
    (pk?, surface?)."""
    try:
        data = json.loads(request.body or '{}')
        coords = _coords(data.get('elements'))
        if any(len(c) != 3 for c in coords):
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({'error': "Demande illisible."}, status=400)
    except binders.BinderRefused as exc:
        return _refused(exc)
    user, pk, action = request.user, data.get('pk'), data.get('action')
    try:
        if action == 'create':
            row = binders.create(user, data.get('name'), parent=data.get('parent'),
                                 tone=data.get('tone') or '')
            done = {'pk': row.pk, **(binders.file(user, row.pk, coords) if coords else {})}
        elif action == 'update':
            done = {'pk': binders.update(user, pk, name=data.get('name'), tone=data.get('tone')).pk}
        elif action == 'kind':
            done = {'pk': binders.set_kind(user, pk, data.get('kind'), data.get('subject') or '',
                                           new_name=data.get('new_name') or '').pk}
        elif action == 'move':
            done = {'pk': binders.move(user, pk, data.get('parent')).pk}
        elif action == 'delete':
            done = binders.delete(user, pk)
        elif action == 'file':
            done = binders.file(user, pk, coords)
        elif action == 'unfile':
            done = {'removed': binders.unfile(user, pk, coords)}
        elif action == 'filter':
            done = {'filter': binders.set_filter(user, pk, surface=str(data.get('surface') or ''))}
        else:
            return JsonResponse({'error': f'Action inconnue : {action!r}'}, status=400)
    except binders.BinderRefused as exc:
        return _refused(exc)
    return JsonResponse({'success': True, **done})


@login_required
@require_GET
def binders_page(request, pk=None):
    """« Mes classeurs » : l'arbre, et le classeur ouvert (`pk`) avec son contenu par famille."""
    try:
        opened = binders.binder_of(request.user, pk) if pk is not None else None
    except binders.BinderRefused as exc:
        return render(request, 'common/binders.html',
                      {'tree': binders.tree(request.user), 'missing': str(exc),
                       'tones': binders.Binder.TONES, 'volet': volet(medias=False, actions=False)},
                      status=exc.status)
    tree = binders.tree(request.user)
    here = next((b for b in tree if opened is not None and b['pk'] == opened.pk), None)
    by_pk = {b['pk']: b for b in tree}
    trail, parent = [], here['parent'] if here else None
    while parent is not None:
        trail.insert(0, by_pk[parent])
        parent = by_pk[parent]['parent']
    from wama.common.services.binder_kinds import sheet_of
    return render(request, 'common/binders.html', {
        'volet': volet(medias=False, actions=False),
        'sheet': sheet_of(request.user, opened) if opened is not None else {}, 'tree': tree, 'opened': here, 'trail': trail, 'tones': binders.Binder.TONES,
        'inside': [b for b in tree if here is not None and b['parent'] == here['pk']],
        'groups': binders.contents(request.user, opened.pk) if opened is not None else []})
