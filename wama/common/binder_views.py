"""
Les CLASSEURS, vus de la page (`WAMA_COLLABORATION §4.9`, étape 1, 2026-12-24) — leur page, l'arbre du
volet gauche, « Classer dans… » d'une card, d'un lot, d'une sélection ou d'une ligne de registre, et le
filtre d'une file. Jumelles des outils `list_my_binders`, `list_binder_kinds`, `read_binder`, `manage_my_binder`,
`file_in_binder` et `launch_binder`, sur les mêmes services (`services/binders.py`, `binder_launch.py`), qui décident seuls.
"""
from __future__ import annotations

import json

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from wama.accounts.views import admin_required
from wama.common.services import binders
from wama.common.utils.volet import VOLET_AUCUN, volet

#: Combien d'éléments une requête désigne au plus (une file entière tient largement dedans).
MOST = 1000


def _coords(elements) -> list:
    """Les coordonnées demandées ; au-delà de `MOST`, un refus — jamais une part traitée en silence."""
    found = [tuple(c) for c in elements or []]
    if len(found) > MOST:
        raise binders.BinderRefused(f"Au plus {MOST} éléments à la fois ({len(found)} demandés).")
    return found


def _refused(exc) -> JsonResponse:
    return JsonResponse({'error': str(exc), **({'statement': exc.statement} if exc.statement else {})},
                        status=exc.status)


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


def _sharing_notice(user, action, data, coords) -> str:
    """Le texte à faire valider avant ce geste, '' s'il ne donne rien de neuf à voir."""
    from wama.common.services.binder_sharing import notice
    target = data.get('pk') if action == 'file' else data.get('parent') if action in ('create', 'move') else None
    if not target:
        return ''
    return notice(user, binders.binder_of(user, target), coords,
                  rows=[binders.binder_of(user, data.get('pk'))] if action == 'move' else (),
                  name=' '.join(str(data.get('name') or '').split()) if action == 'create' else '')


@login_required
@require_POST
def act(request):
    """Un GESTE, corps JSON `{action, …}` : `create` (name, parent?, tone?, kind?, subject?, elements?), `update` (pk,
    name?, tone?), `kind` (pk, kind, subject? | new_name?), `move` (pk, parent?), `delete` (pk), `file` / `unfile` (pk, elements), `filter`
    (pk?, surface?). `consent` : le consentement validé, quand un classeur PARTAGÉ reçoit un élément qui
    porte une personne (409 et `statement` sans lui). `agreed` : la personne a lu avec qui elle partage ; sans
    lui, un geste qui donne à voir répond 409 et `confirm`, le texte à faire valider (`binder_sharing.notice`)."""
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
    consent = data.get('consent') is True
    try:
        if data.get('agreed') is not True and (text := _sharing_notice(user, action, data, coords)):
            return JsonResponse({'error': text, 'confirm': text}, status=409)
        if action == 'create':
            with transaction.atomic():
                row = binders.create(user, data.get('name'), parent=data.get('parent'),
                                     tone=data.get('tone') or '', kind=data.get('kind') or '',
                                     subject=data.get('subject') or '')
                done = {'pk': row.pk, **(binders.file(user, row.pk, coords, consent=consent)
                                         if coords else {})}
        elif action == 'update':
            done = {'pk': binders.update(user, pk, name=data.get('name'), tone=data.get('tone')).pk}
        elif action == 'kind':
            done = {'pk': binders.set_kind(user, pk, data.get('kind'), data.get('subject') or '',
                                           new_name=data.get('new_name') or '').pk}
        elif action == 'move':
            row = binders.move(user, pk, data.get('parent'), consent=consent)
            done = {'pk': row.pk, 'still_shared': row.still_shared, 'not_shared': row.not_shared}
        elif action == 'delete':
            done = binders.delete(user, pk)
        elif action == 'file':
            done = binders.file(user, pk, coords, consent=consent)
        elif action == 'unfile':
            done = binders.unfile(user, pk, coords)
        elif action == 'filter':
            done = {'filter': binders.set_filter(user, pk, surface=str(data.get('surface') or ''))}
        else:
            return JsonResponse({'error': f'Action inconnue : {action!r}'}, status=400)
    except binders.BinderRefused as exc:
        return _refused(exc)
    return JsonResponse({'success': True, **done})


@login_required
@require_POST
def project_members(request):
    """Les membres d'un projet, depuis la fiche de son classeur (2026-12-29). Corps JSON `{action, project, person,
    role?, agreed?}` : `set` ajoute ou change le rôle, `remove` retire (ou en sort soi-même). Jumelle de l'outil
    `manage_project_member`, sur le même service (`services/projects.py`) ; 409 et `confirm` : la règle d'`act`."""
    from wama.common.services import projects
    try:
        data = json.loads(request.body or '{}')
        gesture = {'set': projects.set_member, 'remove': projects.remove_member}[data['action']]
        more = {'role': str(data.get('role') or '')} if data['action'] == 'set' else {}
        code, person = str(data['project']), str(data['person'])
    except (ValueError, TypeError, AttributeError, KeyError):
        return JsonResponse({'error': "Demande illisible."}, status=400)
    try:
        return JsonResponse({'success': True, **gesture(request.user, code, person, agreed=data.get('agreed') is True, **more)})
    except projects.ProjectRefused as exc:
        return JsonResponse({'error': str(exc), **({'confirm': str(exc)} if exc.confirm else {})}, status=exc.status)


@login_required
@require_POST
def project_update(request):
    """Le nom et la description d'un projet, depuis la fiche de son classeur (2026-12-29). Corps JSON `{project, name?,
    description?}` ; jumelle de l'outil `update_project`, sur le même service (`services/projects.update`)."""
    from wama.common.services import projects
    try:
        data = json.loads(request.body or '{}')
        code, wanted = str(data['project']), {k: str(data[k]) for k in ('name', 'description') if data.get(k) is not None}
    except (ValueError, TypeError, AttributeError, KeyError):
        return JsonResponse({'error': "Demande illisible."}, status=400)
    try:
        return JsonResponse({'success': True, **projects.update(request.user, code, **wanted)})
    except projects.ProjectRefused as exc:
        return JsonResponse({'error': str(exc)}, status=exc.status)


@login_required
@require_POST
def project_transfer(request):
    """La propriété d'un projet, depuis sa fiche (2026-12-29). Corps JSON `{project, person, agreed?}` : la PROPOSER à un
    membre ; `{project, cancel: true}` : retirer la proposition. Jumelle de l'outil `transfer_project`
    (`services/projects.transfer`) ; 409 et `confirm` : la règle d'`act`. Le membre répond par la page de la demande."""
    from wama.common.services import projects
    try:
        data = json.loads(request.body or '{}')
        code, cancel = str(data['project']), data.get('cancel') is True
        person = '' if cancel else str(data['person'])
    except (ValueError, TypeError, AttributeError, KeyError):
        return JsonResponse({'error': "Demande illisible."}, status=400)
    try:
        done = (projects.cancel_transfer(request.user, code) if cancel
                else projects.transfer(request.user, code, person, agreed=data.get('agreed') is True))
    except projects.ProjectRefused as exc:
        return JsonResponse({'error': str(exc), **({'confirm': str(exc)} if exc.confirm else {})}, status=exc.status)
    return JsonResponse({'success': True, **done})


@admin_required
@require_GET
def projects_page(request, pk=None):
    """« Projets » (menu Admin, 2026-12-29, décision de Fabien) : tous les projets, ou la fiche de l'un d'eux (`pk`) —
    pour débloquer un membre, un rôle ou la propriété. Jumelle de l'outil `read_project`."""
    from django.shortcuts import get_object_or_404

    from wama.common.models import Project
    from wama.common.services import projects
    from wama.common.services.binder_kinds import shown
    page = {'volet': VOLET_AUCUN}
    if pk is not None:
        project = get_object_or_404(Project.objects.select_related('owner', 'lead', 'owner_org'), pk=pk)
        return render(request, 'common/project.html', {**page, 'sheet': shown(projects.sheet(request.user, project))})
    from wama.common.services.registry_pages import entries_context
    listed = projects.listed(request.user)
    rows = [{'id': str(p['pk']), 'name': p['name'],
             'badges': [('À débloquer', 'ochre', "Ni propriétaire ni responsable désigné dont le compte soit actif")] if p['blocked'] else [],
             'text': f"{'À ' + p['owner'] if p['owner'] else 'Sans propriétaire'} — {p['members']} membre{'s' if p['members'] > 1 else ''}",
             'link': (reverse('common:project', args=[p['pk']]), 'Ouvrir sa fiche', 'fas fa-arrow-up-right-from-square'),
             'facets': {'state': 'À débloquer' if p['blocked'] else 'Suivi'}, 'sorts': {'members': p['members']}} for p in listed]
    return render(request, 'common/projects.html', {
        **entries_context(rows, facets=(('state', 'État', 'Tous'),), sorts=(('members:desc', 'Le plus de membres'),),
                          placeholder='Rechercher (projet, propriétaire…)'),
        'translate': '0', 'blocked': sum(1 for p in listed if p['blocked']), 'volet': volet(medias=False, actions=False)})


@login_required
@require_http_methods(['GET', 'POST'])
def launch(request, pk):
    """« Tout lancer » du classeur `pk` (`binder_launch`) — GET : ce que chaque périmètre lancerait ; POST, corps
    JSON `{scope?, agreed?}` : le lancer. Refaire une card déjà réussie se fait valider : 409 et `confirm`, le
    texte, tant que `agreed` n'est pas envoyé (`binder_launch.notice`) — la règle d'`act`."""
    from wama.common.services import binder_launch
    try:
        data = json.loads(request.body or '{}') if request.method == 'POST' else {}
        scope, agreed = data.get('scope'), data.get('agreed') is True
    except (ValueError, AttributeError):
        return JsonResponse({'error': "Demande illisible."}, status=400)
    try:
        if request.method == 'GET':
            return JsonResponse(binder_launch.plan(request.user, pk))
        if not agreed and (text := binder_launch.notice(request.user, pk, scope)):
            return JsonResponse({'error': text, 'confirm': text}, status=409)
        return JsonResponse({'success': True, **binder_launch.launch(request.user, pk, scope)})
    except binders.BinderRefused as exc:
        return _refused(exc)


def _binders_list(request):
    """La LISTE des classeurs : les siens, dans l'ordre de leur arbre, puis ceux qu'il a reçus — une page de liste comme les
    autres, la provenance en facette."""
    from wama.common.manifests.ownership import PROVENANCE_GROUPS, provenance_counts, provenance_facet
    from wama.common.services.journal import TRIS
    rows = [{**b, 'group': PROVENANCE_GROUPS[group]} for group, received in (('mine', False), ('shared', True))
            for b in binders.tree(request.user, received=received)]
    return render(request, 'common/binders.html', {
        'rows': rows, 'counts': provenance_counts(rows), 'facets': [
            provenance_facet(row['group'] for row in rows), {'cle': 'type', 'label': 'Type', 'tous': 'Tous'}],
        'sort_options': [('order:asc', "Ordre de l'arbre"), ('name:asc', TRIS['name']), ('count:desc', 'Le plus remplis')],
        'placeholder': 'Rechercher (classeur, propriétaire…)', 'translate': '0', 'volet': volet(medias=False, actions=False)})


@login_required
@require_GET
def binders_page(request, pk=None):
    """« Mes classeurs » : l'arbre, ceux qu'on a REÇUS, et le classeur ouvert (`pk`) avec son contenu par
    famille — un classeur reçu se lit, ses gestes restent à son auteur."""
    try:
        opened = binders.readable_binder(request.user, pk) if pk is not None else None
    except binders.BinderRefused as exc:
        return render(request, 'common/binder.html',
                      {'missing': str(exc), 'translate': '0', 'volet': volet(medias=False, actions=False)}, status=exc.status)
    if opened is None:
        return _binders_list(request)
    mine = opened.user_id == request.user.pk
    tree = binders.tree(request.user, received=not mine)
    here = next((b for b in tree if b['pk'] == opened.pk), None)
    by_pk = {b['pk']: b for b in tree}
    trail, parent = [], here['parent'] if here else None
    while parent is not None:
        trail.insert(0, {'label': by_pk[parent]['name'], 'url': reverse('common:binder', args=[parent])})
        parent = by_pk[parent]['parent']
    from wama.common.services.binder_kinds import sheet_of
    items = [{**item, 'group': group['label']} for group in binders.contents(request.user, opened.pk)
             for item in group['items']]
    return render(request, 'common/binder.html', {
        'volet': volet(medias=False, actions=False), 'sheet': sheet_of(request.user, opened), 'opened': here,
        'trail': trail, 'tones': binders.Binder.TONES, 'mine': mine,
        'inside': [b for b in tree if here is not None and b['parent'] == here['pk']],
        'items': items, 'facets': [{'cle': 'family', 'label': 'Famille', 'tous': 'Toutes'}],
        'placeholder': 'Rechercher dans ce classeur…', 'translate': '0'})
