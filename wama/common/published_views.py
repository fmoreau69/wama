"""Les adresses des APPS PUBLIÉES (`services/published_apps`, 2026-12-30) :

  page    GET   /app/<adresse>/                          l'app, seule — `?edit=1` : la modifier, dans WAMA
  layout  POST  /common/api/published/<adresse>/layout/<page>/   ce qu'on y dispose en la modifiant
  manage  POST  /common/api/published/manage/                publier, renommer, changer le thème, reprendre le sien, et les
                                                         gestes communs (partager, retirer)
"""
from __future__ import annotations

import json

from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.urls import resolve
from django.views.decorators.http import require_GET, require_POST

from wama.common.services import published_apps
from wama.common.utils.settings_order import in_order, page_of


@login_required
@require_GET
def published_app(request, slug: str):
    """La page de l'app ELLE-MÊME, servie à l'adresse de sa publication : sa vue est appelée telle quelle, la page de base
    lit la publication (`published_apps.current`) et ne pose pas le cadre de WAMA."""
    row = published_apps.opened(request.user, slug)
    if row is None:
        raise Http404("application publiée inconnue")
    editing = bool(request.GET.get(published_apps.EDIT)) and published_apps.may_edit(request.user, row)
    published_apps.enter(request, row, editing)
    # C'est la page de l'app, à une autre adresse : tout ce qui se lit du chemin (son nom, son domaine, ses réglages) lit la
    # sienne.
    request.path = request.path_info = published_apps.home_of(row.app)
    request.resolver_match = route = resolve(request.path_info)
    return route.func(request, *route.args, **route.kwargs)


@login_required
@require_POST
@in_order
def published_layout(request, slug: str, page: str):
    try:
        raw = None if request.GET.get('reset') else json.loads(request.body or b'{}')
        return JsonResponse(published_apps.keep_layout(request.user, slug, page, raw if raw is None or isinstance(raw, dict) else {},
                                                       page_of(request)))
    except published_apps.PublicationRefused as exc:
        return JsonResponse({'error': str(exc)}, status=exc.status)
    except ValueError as exc:
        return JsonResponse({'error': str(exc)}, status=400)


@login_required
@require_POST
def published_manage(request):
    from wama.common.views import family_gestures

    def said(act):
        return lambda user, data: {'entry': published_apps.as_dict(act(user, data), user)}
    return family_gestures(request, 'published_apps', own={
        'publish': said(lambda user, data: published_apps.publish(user, str(data.get('app') or ''), str(data.get('name') or ''))),
        'rename': said(lambda user, data: published_apps.rename(user, data.get('pk'), str(data.get('name') or ''))),
        'theme': said(lambda user, data: published_apps.set_theme(user, data.get('pk'), str(data.get('theme') or ''))),
        'retake': said(lambda user, data: published_apps.retake(user, data.get('pk')))})


@login_required
def published_apps_catalog(request):
    """« Applications publiées » (Mon atelier, registre `published_apps`) : les siennes, celles qu'on lui partage."""
    from wama.common.manifests.ownership import provenance_counts, provenance_facet
    from wama.common.utils.volet import volet
    rows = [published_apps.as_dict(row, request.user) for row in published_apps.visible_publications(request.user)
            .select_related('owner', 'scope_org_unit', 'scope_project')]
    return render(request, 'common/published_apps.html', {
        'rows': rows, 'publishable': published_apps.publishable(request.user), 'can_add': True,
        'asked_app': request.GET.get('app', ''), 'counts': provenance_counts(rows),
        'facets': [provenance_facet(row['group'] for row in rows),
                   {'cle': 'app', 'label': 'Application', 'tous': 'Toutes',
                    'options': {row['app_label']: row['app_label'] for row in rows}}],
        'placeholder': 'Rechercher (nom, application…)', 'volet': volet(medias=False, actions=False)})
