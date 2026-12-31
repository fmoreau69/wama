"""Les APPS PUBLIÉES — une app finalisée, seule à sa propre adresse (`WAMA_VOLETS` « L'app publiée » ; construit le
2026-12-30).

Fabien, 2026-12-08 : *« une application finalisée (un peu comme une application standalone, on ne verrait pas
l'environnement de wama […]) via une url particulière »* ; 2026-12-30 : l'agencement et le thème qui le suit y sont figés,
*« uniquement pour les utilisateurs. Le développeur peut déverrouiller et remodifier »*.

Une publication (`common.PublishedApp`) est une ligne d'auteur comme un thème ou un agencement : elle naît PRIVÉE, se
partage par la modale commune, se retire par le geste commun. Elle porte ce que son auteur a donné aux pages de l'app
(leurs agencements) et son thème, relevés à la publication. RIEN n'y est recopié de l'app : son adresse sert la page de
l'app elle-même (`published_views`), sans le cadre de WAMA.

  - l'ACCÈS : la partager ouvre l'app comme un partage en LECTURE (`accounts.app_access.granted_apps` lit `opened_to`) —
    un partage n'a pas deux règles ;
  - le CADRE : `current(request)`, la publication dans laquelle s'affiche la page en cours, lue par la page de base, les
    dispositions (`volet.layout_config`, `surface_views`) et le thème (`context_processors.theme`) ;
  - QUI la modifie : son auteur et un administrateur, `?edit=1` — la page revient dans WAMA, cadenas compris, et ce
    qu'on y dispose se garde sur la publication.
"""
from __future__ import annotations

from dataclasses import dataclass

from django.db import DatabaseError, transaction

from wama.common.utils.request_memo import memo_per_page

from .owned_gestures import OwnedGestures, Refused

#: Dans quelle publication la personne se trouve : ses pages d'édition s'ouvrent dans le même cadre. Quitté dès qu'une
#: page de WAMA s'affiche (`context_processors.published_app`).
SESSION_KEY = 'wama_published_app'
#: L'adresse qui rend la page modifiable à qui le peut.
EDIT = 'edit'


class PublicationRefused(Refused):
    """Refus MOTIVÉ — le motif est destiné à l'utilisateur."""


def visible_publications(user):
    from wama.common.models import PublishedApp, catalogue_visible_q
    return PublishedApp.objects.filter(catalogue_visible_q(user, owner_field='owner', model=PublishedApp))


GESTURES = OwnedGestures(visible_publications, "Application publiée inconnue.", PublicationRefused)
_row, share, delete = GESTURES.row, GESTURES.share, GESTURES.delete


def promote(user, pk):
    """Elle ne devient jamais système : rendue PUBLIQUE, elle s'ouvre à tous, et reste à qui la tient à jour."""
    raise PublicationRefused("Une application publiée ne devient pas système : partagez-la à tous, elle reste à vous.")


# ── À qui elle s'ouvre ───────────────────────────────────────────────────────────────────────────

@memo_per_page
def _served(app: str = '') -> list:
    """Les publications qui SERVENT, la plus récente d'abord : celles dont l'auteur peut encore partager l'app — un
    développeur qui ne l'est plus, une app retirée, et l'adresse se ferme. Lues dans un point de sauvegarde : tant que la
    migration n'est pas jouée, il n'y en a aucune."""
    from wama.accounts.app_access import can_grant
    from wama.common.models import PublishedApp
    try:
        with transaction.atomic():
            rows = list(PublishedApp.objects.filter(**({'app': app} if app else {})).select_related('owner')
                        .order_by('-updated_at', '-pk'))
    except DatabaseError:
        return []
    return [row for row in rows if row.owner is not None and row.owner.is_active and can_grant(row.owner, row.app)]


def _shared_with(user, rows) -> list:
    from wama.common.models import PublishedApp, scoped_visible_q
    if not rows:
        return []
    seen = set(PublishedApp.objects.filter(scoped_visible_q(user, owner_field='owner', model=PublishedApp),
                                           pk__in=[row.pk for row in rows]).values_list('pk', flat=True))
    return [row for row in rows if row.pk in seen]


def opened_to(user) -> frozenset:
    """Les apps qu'une publication partagée avec `user` lui ouvre."""
    if not getattr(user, 'pk', None):
        return frozenset()
    return frozenset(row.app for row in _shared_with(user, _served()) if row.owner_id != user.pk)


def may_edit(user, row) -> bool:
    """Son auteur et un administrateur — tant qu'ils peuvent partager l'app."""
    from wama.accounts.app_access import can_grant
    from wama.accounts.permissions import is_admin_tier
    return (row.owner_id == getattr(user, 'pk', None) or is_admin_tier(user)) and can_grant(user, row.app)


def opened(user, slug: str):
    """La publication `slug` si elle s'ouvre à `user`, sinon None."""
    row = next((r for r in _served() if r.slug == slug), None)
    if row is None or not (may_edit(user, row) or _shared_with(user, [row])):
        return None
    return row


def only_by_publication(user, app: str):
    """La publication par laquelle SEULE `user` a l'app `app` — aucune politique, aucun partage de l'app elle-même ne la
    lui ouvre —, sinon None. Il ne connaît alors de l'app que cette page, figée."""
    from wama.accounts.app_access import granted_apps, sandbox_owners
    from wama.accounts.permissions import _app_open_by_policy
    found = _shared_with(user, _served(app))
    if (not found or _app_open_by_policy(user, app, None, sandbox_owners())
            or app in granted_apps(user, publications=False)):
        return None
    return found[0]


# ── La page en cours ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Shown:
    """La publication dans laquelle une page s'affiche. `editing` : à qui la modifie, le cadre de WAMA revient."""
    row: object
    editing: bool = False

    @property
    def frame(self) -> bool:
        """La page est-elle seule, sans le cadre de WAMA ?"""
        return not self.editing

    @property
    def url(self) -> str:
        return address(self.row)

    def layout(self, page: str, declared) -> dict:
        """La disposition de `page` dans la publication : la sienne, pas celle du compte."""
        return dict(layout_of(self.row, page, declared), stored=self.editing)

    def page_config(self, page: str, declared, layout: dict) -> dict:
        """Ce que la page lit de sa disposition (`volet.layout_config`). Figée, rien ne s'y range ni ne s'enregistre, ni
        au compte ni au navigateur ; à qui la modifie, le cadenas l'ouvre et l'enregistre ICI."""
        from wama.common.utils.volet import is_arranged, served_layout
        served = served_layout(declared, layout)
        if not self.editing:
            served['arranging'] = {'locked': 'none', 'open': 'none'}
        return {'layout': served, 'arranged': is_arranged(layout), 'propose': None, 'reset_to': None,
                'key': f'wama.published.{self.row.slug}.{page}' if self.editing else '',
                'url': self.layout_url(page) if self.editing else ''}

    def layout_url(self, page: str) -> str:
        from django.urls import reverse
        return reverse('common:published_layout', args=[self.row.slug, page])

    def card_state(self, user, page: str) -> dict:
        """Les cards de la publication (`card_layout.card_state`) : la densité ou l'agencement de qui l'a publiée."""
        from wama.common.utils import card_layout
        state = card_layout.card_state(user, page, seen=_cards_of(self.row, stored=self.editing))
        if self.editing:
            url = self.layout_url(card_layout.CARD_PAGE)
            state['config'].update(url=url, reset_url=f'{url}?reset=1')
        else:
            state['config']['may'] = dict.fromkeys(('resize', 'move', 'all'), False)
        return state


def app_of_page(request) -> str:
    """L'app à qui est la page en cours — une page d'édition la dit dans son adresse, comme `/common/surface/<app>/…`."""
    from wama.accounts.permissions import app_id_for_path
    match = getattr(request, 'resolver_match', None)
    if match is None:
        return ''
    if match.view_name in ('common:surface', 'common:surface_data'):
        return match.kwargs.get('app', '')
    return app_id_for_path(request.path_info) or ''


def current(request):
    """La publication (`Shown`) dans laquelle s'affiche la page de `request`, ou None : celle qu'on vient d'ouvrir à son
    adresse (`published_views`), celle qu'on n'a pas quittée, ou la seule par laquelle ce compte a l'app."""
    if request is None:
        return None
    if not hasattr(request, '_wama_published'):
        request._wama_published = _find(request)
    return request._wama_published


def _find(request):
    app, user = app_of_page(request), getattr(request, 'user', None)
    rows = _served(app) if app and user is not None else []
    if not rows or request.path_info == home_of(app):
        return None
    held = getattr(request, 'session', {}).get(SESSION_KEY) or {}
    row = next((r for r in rows if r.slug == held.get('slug')), None)
    if row is not None and opened(user, row.slug):
        return Shown(row, bool(held.get('editing')) and may_edit(user, row))
    row = only_by_publication(user, app)
    return Shown(row) if row is not None else None


def enter(request, row, editing: bool) -> None:
    request._wama_published = Shown(row, editing)
    request.session[SESSION_KEY] = {'slug': row.slug, 'editing': editing}


def leave(request) -> None:
    """Une page de WAMA s'affiche : on n'est plus dans une publication."""
    session = getattr(request, 'session', None)
    if session is not None and SESSION_KEY in session and request.headers.get('sec-fetch-mode') == 'navigate':
        del session[SESSION_KEY]


def entrance(user, path: str) -> str:
    """L'adresse où mener qui ouvre la page de l'app dans WAMA alors qu'il ne l'a que publiée ; '' sinon."""
    from wama.accounts.permissions import app_id_for_path
    app = app_id_for_path(path) or ''
    if not app or path != home_of(app) or not _served(app):
        return ''
    row = only_by_publication(user, app)
    return address(row) if row is not None else ''


# ── Ce qu'elle porte ─────────────────────────────────────────────────────────────────────────────

def address(row) -> str:
    from django.urls import reverse
    return reverse('published_app', args=[row.slug])


def home_of(app: str) -> str:
    """L'adresse de l'app DANS WAMA ; '' si elle n'a pas de page."""
    from django.urls import NoReverseMatch, reverse

    from wama.common.app_registry import app_identity
    try:
        return reverse(app_identity(app).get('url_name') or f'{app}:index')
    except NoReverseMatch:
        return ''


def pages_of(app: str) -> list:
    """Les pages de l'app qui s'agencent : la sienne, puis ses pages d'édition (`volet.app_pages`)."""
    from wama.common.app_registry import app_identity
    from wama.common.utils.volet import app_pages, page_key_of
    return [page_key_of(app_identity(app).get('url_name') or f'{app}:index'), *(row['id'] for row in app_pages(app)['edit'])]


#: Ce qui dit d'où vient une disposition, pas ce qu'elle est.
_ORIGIN = ('stored', 'validated', 'chosen', 'mark')


def _taken(user, app: str) -> dict:
    """Les agencements que `user` donne aux pages de l'app, FIGÉS — le défaut compris : un agencement par défaut validé
    plus tard ne change pas une app publiée."""
    from wama.common.utils.volet import layout_home
    out = {}
    for page in pages_of(app):
        home = layout_home(page, user)
        if home is not None:
            out[home['page']] = dict({k: v for k, v in home['layout']().items() if k not in _ORIGIN}, frozen=True)
    return {**out, **_cards_taken(user)}


def _cards_taken(user) -> dict:
    """Les cards telles que `user` les voit : son agencement s'il se montre, sinon sa densité."""
    from wama.common.utils import card_layout
    seen = card_layout.reading(user)
    return {card_layout.CARD_PAGE: {
        'density': seen['density'],
        'layout': {k: v for k, v in seen['layout'].items() if k not in _ORIGIN} if seen['own'] else None}}


def _cards_of(row, stored: bool = False) -> dict:
    """Ce que `card_layout.card_state` lit des cards de la publication (la forme de `card_layout.reading`)."""
    from wama.common.utils import card_layout
    from wama.common.utils.volet import declaration
    kept = (row.layouts or {}).get(card_layout.CARD_PAGE) or {}
    own = bool(kept.get('layout'))
    return {'density': kept.get('density') or card_layout.default_density(), 'own': own, 'arranged': 'stored' if own else '',
            'layout': dict(card_layout.with_inputs(
                layout_of(row, card_layout.CARD_PAGE, declaration(card_layout.CARD_PAGE))), stored=stored and own)}


def layout_of(row, page: str, declared) -> dict:
    """L'agencement que la publication porte pour `page`, relu par la règle commune ; la page a changé au point de ne plus
    le lire : celui qu'elle déclare."""
    from wama.common.surfaces import clean_layout
    from wama.common.utils.card_layout import CARD_PAGE
    from wama.common.utils.volet import declared_layout_of
    kept = (row.layouts or {}).get(page) or {}
    kept = kept.get('layout') if page == CARD_PAGE else kept
    if not kept:
        return declared_layout_of(declared)
    try:
        return dict(clean_layout(declared, kept), frozen=True, stored=False)
    except ValueError:
        return declared_layout_of(declared)


def keep_layout(user, slug: str, page: str, raw: dict | None, sender: str = '') -> dict:
    """Garde sur la publication la disposition `raw` de `page` — jugée comme celle d'un compte (`volet.checked_layout`), et
    la réponse de `volet.keep_sent`, empreinte comprise : une page ouverte ailleurs ne l'écrase pas en silence. None : elle
    reprend la disposition que la page déclare (« Par défaut »)."""
    from wama.common.utils import card_layout
    from wama.common.utils.volet import arranged_by, arranged_elsewhere, checked_layout, layout_home, layout_mark
    home = layout_home(page, user)
    cards = page == card_layout.CARD_PAGE
    with transaction.atomic():
        row = _editable(user, slug=slug, locked=True)
        if home is None or not (cards or home['page'] in pages_of(row.app)):
            raise PublicationRefused("Page inconnue.", status=404)
        page = home['page']
        now = _cards_of(row, stored=True)['layout'] if cards else dict(layout_of(row, page, home['declaration']), stored=True)
        where = f'published:{row.pk}:{page}'
        if raw is not None and arranged_elsewhere(where, raw.get('mark'), layout_mark(now), sender):
            return {'ok': False, 'error': "cette page a été réorganisée ailleurs (un autre onglet) — rechargez-la pour "
                                          "repartir de là."}
        try:
            layout = checked_layout(home, raw) if raw is not None else None
        except ValueError as exc:
            raise PublicationRefused(str(exc))
        kept = dict(layout, frozen=True) if layout else None
        if cards:
            kept = {'density': _cards_of(row)['density'], 'layout': kept}
        row.layouts = {**(row.layouts or {}), page: kept or {}}
        row.save(update_fields=['layouts', 'updated_at'])
    done = dict(layout_of(row, page, home['declaration']), stored=True)
    if cards:
        state = Shown(row, editing=True).card_state(user, None)
        return {'ok': True, 'layout': done, 'mark': state['config']['mark'], 'card': {**state['config'], 'css': state['css']}}
    arranged_by(where, sender, layout_mark(done))
    return {'ok': True, 'layout': layout or done, 'mark': layout_mark(done)}


def _editable(user, pk=None, slug: str = '', locked: bool = False):
    from wama.common.models import PublishedApp
    rows = PublishedApp.objects.select_for_update() if locked else PublishedApp.objects
    row = rows.filter(**({'slug': slug} if slug else {'pk': pk if str(pk).isdigit() else -1})).first()
    if row is None or not may_edit(user, row):
        raise PublicationRefused("Application publiée inconnue, ou qui n'est pas à vous.", status=404)
    return row


# ── Les gestes ───────────────────────────────────────────────────────────────────────────────────

def may_publish(user) -> bool:
    """A-t-il une app à publier ? Un administrateur, l'auteur d'une app du bac à sable."""
    from wama.accounts.app_access import can_grant, sandbox_owners
    from wama.accounts.permissions import is_admin_tier
    return is_admin_tier(user) or any(can_grant(user, app) for app in sandbox_owners())


def publishable(user) -> list:
    """Les apps que `user` peut publier : celles qu'il peut partager (`app_access.can_grant` : son auteur, un
    administrateur), et qui ont une page."""
    from wama.accounts.app_access import app_title, can_grant, sandbox_owners
    from wama.common.app_registry import APP_CATALOG
    return [{'app': app, 'label': app_title(app)} for app in dict.fromkeys([*APP_CATALOG, *sandbox_owners()])
            if can_grant(user, app) and home_of(app)]


def _free_slug(name: str, app: str) -> str:
    from django.utils.text import slugify

    from wama.common.models import PublishedApp
    base = slugify(name)[:56] or slugify(app)
    taken = set(PublishedApp.objects.filter(slug__startswith=base).values_list('slug', flat=True))
    return next(s for s in (base, *(f'{base}-{n}' for n in range(2, len(taken) + 3))) if s not in taken)


def publish(user, app: str, name: str = ''):
    """PUBLIE l'app `app` : sa page seule, à son adresse, avec l'agencement que `user` donne à ses pages et son thème. Elle
    naît privée ; la partager l'ouvre."""
    from wama.accounts.app_access import app_title, can_grant
    from wama.common.models import PublishedApp
    if not can_grant(user, app) or not home_of(app):
        raise PublicationRefused("Vous ne pouvez publier qu'une application dont vous êtes l'auteur ; celles de WAMA, un "
                                 "administrateur.", status=403)
    name = (name or '').strip()[:96] or app_title(app)
    with transaction.atomic():
        return PublishedApp.objects.create(owner=user, app=app, name=name, slug=_free_slug(name, app),
                                           layouts=_taken(user, app), theme=_look(user))


def _look(user, choice: str | None = None) -> dict:
    """Le thème choisi, FIGÉ, et l'allure des briques de `user`."""
    from wama.common import themes
    from wama.common.utils.volet import brick_opacity
    return {**themes.frozen_theme(user, choice), 'brick_opacity': brick_opacity(user)}


def retake(user, pk):
    """REPREND l'agencement et le thème que `user` a dans WAMA aujourd'hui — l'autre voie que de la modifier sur place."""
    row = _editable(user, pk)
    row.layouts, row.theme = _taken(user, row.app), _look(user)
    row.save(update_fields=['layouts', 'theme', 'updated_at'])
    return row


def rename(user, pk, name: str):
    """Son nom ; son adresse, déjà donnée, ne change pas."""
    row = _editable(user, pk)
    name = (name or '').strip()[:96]
    if not name:
        raise PublicationRefused("Donnez-lui un nom.")
    row.name = name
    row.save(update_fields=['name', 'updated_at'])
    return row


def set_theme(user, pk, choice: str):
    """Le thème que verront ses utilisateurs, parmi ceux que le Profil propose à `user`."""
    row = _editable(user, pk)
    try:
        row.theme = _look(user, choice)
    except ValueError as exc:
        raise PublicationRefused(str(exc))
    row.save(update_fields=['theme', 'updated_at'])
    return row


def theme_choices(user) -> list:
    from wama.common import themes
    return [{'value': key, 'label': label} for key, label in themes.choices()] + [
        {'value': row['value'], 'label': f"{row['name']} (charte)"} for row in themes.charter_choices(user)]


def as_dict(row, user) -> dict:
    """Ce qu'une page montre d'une publication : l'app, son adresse, sa provenance et ses gestes."""
    from wama.accounts.app_access import app_title
    from wama.common.manifests.ownership import provenance_of
    editable = may_edit(user, row)
    return {'pk': row.pk, 'slug': row.slug, 'name': row.name, 'app': row.app, 'app_label': app_title(row.app),
            'url': address(row), 'edit_url': f'{address(row)}?{EDIT}=1' if editable else '', 'can_edit': editable,
            'theme': (row.theme or {}).get('value', ''), 'theme_label': (row.theme or {}).get('label', ''),
            'serves': row.pk in {r.pk for r in _served(row.app)}, 'updated_at': row.updated_at,
            **provenance_of(row, user), 'can_promote': False, 'can_request_promotion': False}
