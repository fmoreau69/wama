"""
Les PAGES qu'un utilisateur peut ouvrir — ce que l'assistant propose quand on lui demande
« emmène-moi sur… » (outil `open_page`, 2026-10-11), et le menu du compte (2026-10-14).

RIEN N'EST DÉCLARÉ ICI. Les pages viennent de cinq déclarations :
  • les apps du catalogue (`APP_CATALOG`, `url_name`) et les surfaces hors catalogue
    (`register_surface` : médiathèque, studio, Lab…), lues ensemble par `get_app_groups()` — ce
    qui fait déjà le menu « Applications » (`accounts/context_processors.py`). Le droit est la
    MÊME décision que celle du menu (`accessible_apps(user, all_gated_apps())`, clé `gate` pour
    une surface) ;
  • les pages du COMPTE (`register_account_page` : profil, journal, calendrier, catalogues…),
    qui font le menu du compte. Leur droit est celui de la requête RÉELLE
    (`permissions.can_open_page` : fermeture au visiteur, politique du chemin, décorateur de la
    vue) ;
  • les SCÈNES 3D (`register_scene`, 2026-10-30), avec la même décision (`scene_pages`) ;
  • les pages PUBLIÉES de l'accueil — présentations, rapports, archives
    (`common/reports.published_pages`, 2026-12-15), au droit de leur chemin (`published_entries`).

⚠ CE QUI DIFFÈRE DU MENU APPLICATIONS, et pourquoi : il applique en plus la PRÉFÉRENCE
d'affichage (une app masquée par l'utilisateur, `subscriptions.masques`) et `nav_hide`. Ce sont
des choix d'AFFICHAGE, qui ne retirent aucun droit (`PROFILES_PERMISSIONS §8`) : demander à
l'assistant d'ouvrir une app qu'on a masquée du menu doit marcher.

⚠ CE QUI N'Y EST PAS : les outils SANS page (gestionnaire de fichiers, assistant), qui n'ont
rien à ouvrir, et la déconnexion, qui est un geste et pas une page.
"""
from __future__ import annotations

import logging

from wama.common.utils.text_fold import fold

logger = logging.getLogger(__name__)


def _reverse(key: str, url_name: str) -> str | None:
    """L'adresse d'une page déclarée, ou None — une route irrésolvable est omise et DITE dans le
    journal, comme au menu (leçon « WAMA Lab disparu », 2026-07-05)."""
    from django.urls import NoReverseMatch, reverse
    try:
        return reverse(url_name)
    except NoReverseMatch:
        logger.warning("[navigation] page '%s' (%s) omise — URL irrésolvable", key, url_name)
        return None


def account_pages_for(user, allowed_apps=None) -> list:
    """Les pages du COMPTE que `user` peut ouvrir, dans l'ordre du menu : `[{'key', 'label',
    'url', 'section', 'icon', 'tone', 'color', 'menu', 'description'}]`. `allowed_apps` : la
    lecture groupée `accessible_apps` déjà faite par l'appelant."""
    from wama.accounts.permissions import can_open_page
    from wama.common.app_registry import account_pages
    from wama.common.registries import REGISTRIES

    # Une page CATALOGUE se décrit par son registre (même route) : ce que l'assistant lit pour la
    # choisir n'est pas rédigé une seconde fois. Le premier déclaré l'emporte (Skills porte deux
    # registres, `skills` et `prompts`).
    registry_text = {}
    for registry in REGISTRIES.values():
        if registry.url_name and registry.description:
            registry_text.setdefault(registry.url_name, registry.description)

    pages = []
    for page in account_pages():
        if not page['description']:
            page['description'] = registry_text.get(page['url_name'], '')
        url = _reverse(page['key'], page['url_name']) if page['url_name'] else None
        if url is None:
            if not page['url_name']:
                logger.warning("[navigation] page '%s' omise — surface '%s' non déclarée",
                               page['key'], page['surface'])
            continue
        if not can_open_page(user, page['access'], url, allowed_apps):
            continue
        pages.append({k: page[k] for k in ('key', 'label', 'section', 'icon', 'tone', 'color',
                                            'menu', 'description')} | {'url': url})
    return pages


def account_menu(user, allowed_apps=None) -> list:
    """Le menu du COMPTE de `user` : `[{'key', 'label', 'icon', 'submenu', 'pages': […]}]`, une
    entrée par section non vide, dans l'ordre déclaré (`app_registry.ACCOUNT_SECTIONS`) ; `submenu`
    dit si la section se replie en sous-menu."""
    from wama.common.app_registry import ACCOUNT_SECTIONS

    sections = {key: {'key': key, 'label': spec['label'], 'icon': spec.get('icon', ''),
                      'submenu': bool(spec.get('submenu')), 'pages': []}
                for key, spec in sorted(ACCOUNT_SECTIONS.items(), key=lambda kv: kv[1]['order'])}
    for page in account_pages_for(user, allowed_apps):
        if page['menu']:
            sections[page['section']]['pages'].append(page)
    return [s for s in sections.values() if s['pages']]


#: Le réglage qui retient, par compte et par app, le domaine de la dernière visite.
PAGE_DOMAIN_SETTING = 'domain'
#: Le paramètre d'adresse qui nomme le domaine d'une page : `/anonymizer/?domain=document`.
PAGE_DOMAIN_PARAM = 'domain'


def remember_page_domain(user, app: str, domain: str) -> bool:
    """Retient `domain` comme celui de `user` pour `app` — s'il est DÉCLARÉ par l'app. Rend False
    sinon (app sans ce domaine, visiteur sans compte) : rien n'est écrit."""
    from wama.common.utils import app_modes
    from wama.common.utils.user_settings import save_user_app_settings
    if not getattr(user, 'is_authenticated', False):
        return False
    if domain not in [d.get('id') for d in app_modes.get_domains(app)]:
        return False
    save_user_app_settings(user, app, {PAGE_DOMAIN_SETTING: domain})
    return True


def domain_links(app: str, url: str) -> list:
    """Un LIEN par domaine d'une app qui en a plusieurs : `[{'id', 'label', 'icon', 'description',
    'url'}]`, `url` étant l'adresse de la page de l'app ; [] pour un seul domaine. La lecture du
    titre de la page (`page_domain`) et du menu Applications : les mêmes liens, de la même
    déclaration (`app_modes`)."""
    from wama.common.utils import app_modes
    if not app or not app_modes.has_domain_tabs(app):
        return []
    domains = app_modes.get_domains(app)
    return [{'id': d.get('id'), 'label': d.get('label') or d.get('id'), 'icon': d.get('icon') or '',
             'description': d.get('description') or '',
             'url': f"{url}?{PAGE_DOMAIN_PARAM}={d.get('id')}"} for d in domains]


def _current_domain(user, app: str, ids: list, asked) -> tuple:
    """LA règle du domaine courant d'une page — `(courant, retenu par le compte)` : celui que
    l'adresse nomme (`asked`), sinon celui que le compte a retenu, sinon le premier déclaré.
    Lue par la page servie (`page_domain`) et par la page où se trouve l'utilisateur (`page_at`)."""
    from wama.common.utils.user_settings import get_user_app_setting
    known = bool(getattr(user, 'is_authenticated', False))
    retained = get_user_app_setting(user, app, PAGE_DOMAIN_SETTING) if known else None
    if asked in ids:
        return asked, retained
    return (retained if retained in ids else ids[0]), retained


def page_domain(request, app: str):
    """Le DOMAINE de la page d'app que sert `request` (`MODES_QUEUE_UX §2ter`, décision de Fabien
    du 2026-11-12 : le domaine se choisit AU-DESSUS de la page, le titre est le sélecteur).

    None pour une app d'un seul domaine : sa page n'a rien à choisir. Sinon
    `{'app', 'current', 'label', 'icon', 'description', 'domains': [{'id', 'label', 'icon',
    'description', 'url', 'current'}]}` — `description` : ce que le domaine fait, tel qu'il le déclare.
    Le domaine est celui que l'ADRESSE nomme (`?domain=…` — une adresse par domaine : favori,
    partage, bouton Retour), sinon celui que le compte a retenu, sinon le premier déclaré. Une
    adresse qui en nomme un le retient pour le compte ; un domaine inconnu est ignoré."""
    links = domain_links(app, request.path)
    if not links:
        return None
    ids = [d['id'] for d in links]
    user = getattr(request, 'user', None)
    asked = request.GET.get(PAGE_DOMAIN_PARAM)
    current, retained = _current_domain(user, app, ids, asked)
    if asked in ids and retained != asked:
        remember_page_domain(user, app, asked)      # sans effet pour un visiteur
    chosen = next(d for d in links if d['id'] == current)
    return {'app': app, 'current': current, 'label': chosen['label'], 'icon': chosen['icon'],
            'description': chosen['description'],
            'domains': [dict(d, current=d['id'] == current) for d in links]}


#: L'ONGLET D'ARRIVÉE d'une page d'app (2026-11-28, décision de Fabien du 25/11 : « Direct », la page
#: d'arrivée, en premier onglet — `CARD_DESIGN §11.8` exigence 6). Réglage du COMPTE, pour toutes
#: ses apps, sous la clé commune : `direct` ou `queue` (le défaut : `LANDING_TAB_DEFAULT`).
LANDING_TAB_SETTING = 'landing_tab'
LANDING_TABS = ('direct', 'queue')
#: L'onglet d'arrivée SANS réglage ni adresse : la FILE d'attente (Fabien, 2026-12-13 : « ramener par
#: défaut sur la page de la file d'attente plutôt que la page Directe tant qu'elle n'est pas prête » —
#: ce que porte Direct est à repenser, `CARD_DESIGN §11.8`). Direct reste le premier onglet, et
#: s'ouvre d'arrivée pour un compte qui l'a réglé ou une adresse qui le nomme.
LANDING_TAB_DEFAULT = 'queue'
#: Le paramètre d'adresse qui nomme l'onglet : `/transcriber/?tab=queue` (favori, lien partagé).
LANDING_TAB_PARAM = 'tab'


def landing_tab(request) -> str:
    """L'onglet sur lequel s'ouvre une page d'app : celui que l'ADRESSE nomme (`?tab=`), sinon celui
    que le compte a réglé (`set_landing_tab`), sinon `LANDING_TAB_DEFAULT` — la règle du domaine de
    la page (`page_domain`), sans retenir l'adresse : un lien vers la file ne change pas le réglage."""
    from wama.common.utils.user_settings import get_user_app_setting
    asked = request.GET.get(LANDING_TAB_PARAM) if request is not None else None
    if asked in LANDING_TABS:
        return asked
    user = getattr(request, 'user', None)
    if getattr(user, 'is_authenticated', False):
        stored = get_user_app_setting(user, 'common', LANDING_TAB_SETTING)
        if stored in LANDING_TABS:
            return stored
    return LANDING_TAB_DEFAULT


def set_landing_tab(user, tab: str) -> bool:
    """Règle l'onglet d'arrivée de `user` ; False (rien d'écrit) pour un onglet inconnu ou un
    visiteur sans compte."""
    from wama.common.utils.user_settings import get_user_app_setting, save_user_app_settings
    if tab not in LANDING_TABS or not getattr(user, 'is_authenticated', False):
        return False
    if get_user_app_setting(user, 'common', LANDING_TAB_SETTING) != tab:
        save_user_app_settings(user, 'common', {LANDING_TAB_SETTING: tab})
    return True


def navigable_pages(user) -> list:
    """Les pages que `user` a le DROIT d'ouvrir : `[{'key', 'label', 'url', 'world',
    'description', 'aliases'}]` — les apps et surfaces dans l'ordre du menu Applications, puis
    les pages du compte. Une page du compte qui renvoie à une surface déjà listée (Registres,
    Models) n'est pas répétée : son libellé de menu devient un ALIAS de la surface."""
    from wama.accounts.permissions import accessible_apps, all_gated_apps
    from wama.common.app_registry import get_app_groups

    allowed = set(accessible_apps(user, all_gated_apps()))
    pages = []

    def _add(key, spec, gate):
        if gate not in allowed:
            return
        url = _reverse(key, spec.get('url_name') or '') if spec.get('url_name') else None
        if url is None:
            return
        pages.append({'key': key, 'label': spec.get('label') or key, 'url': url,
                      'world': spec.get('world') or '',
                      'description': spec.get('description') or '', 'aliases': []})

    for group in get_app_groups():
        for name, spec in group['apps']:
            _add(name, {**spec, 'world': group['world']}, name)
        for surface in group['links']:
            _add(surface['app'], surface, surface.get('gate') or surface['app'])

    by_url = {p['url']: p for p in pages}
    for page in account_pages_for(user, allowed):
        known = by_url.get(page['url'])
        if known is not None:
            known['aliases'].append(page['label'])
            continue
        entry = {'key': page['key'], 'label': page['label'], 'url': page['url'], 'world': '',
                 'description': page['description'], 'aliases': []}
        pages.append(entry)
        by_url[entry['url']] = entry
    for entry in scene_pages(user, allowed):
        known = by_url.get(entry['url'])
        if known is not None:
            known['scene'] = True
            known['aliases'].append(entry['label'])
            continue
        pages.append(entry)
        by_url[entry['url']] = entry
    for entry in published_entries(user, allowed):
        if entry['url'] not in by_url:
            pages.append(entry)
            by_url[entry['url']] = entry
    return pages


def published_entries(user, allowed_apps=None) -> list:
    """Les pages PUBLIÉES de l'accueil que `user` peut ouvrir — présentations, rapports, archives
    (`common/reports.published_pages`, celle que lit le menu « Présentations & annexes »). Leurs
    vues n'ont pas de décorateur : seul le droit du CHEMIN s'applique (`can_open_page`, `public`).
    Jusqu'au 2026-12-15 ce menu était écrit à la main : l'assistant ne savait ni y emmener ni
    qu'on s'y trouvait."""
    from django.urls import NoReverseMatch

    from wama.accounts.permissions import can_open_page
    from wama.common.reports import published_pages

    try:
        published = published_pages()
    except NoReverseMatch:
        logger.warning("[navigation] pages publiées omises — URL irrésolvable", exc_info=True)
        return []
    kinds = {'presentation': 'Présentation', 'report': 'Rapport', 'archive': 'Archive'}
    return [{'key': p['key'], 'label': p['label'], 'url': p['url'], 'world': '',
             'description': ' — '.join(x for x in (kinds[p['kind']], p['detail']) if x),
             'aliases': []}
            for p in published if can_open_page(user, 'public', p['url'], allowed_apps)]


def scene_pages(user, allowed_apps=None) -> list:
    """Les SCÈNES 3D que `user` peut ouvrir (`common/scenes.py`, 2026-10-30 — demande de Fabien :
    « activer le mode main en 3D » depuis l'assistant, qui n'atteignait aucune scène). Chacune par
    sa déclaration — titre, description, garde — et le droit de la requête RÉELLE
    (`can_open_page` : le chemin `common/scenes` relève de la politique `registries`, puis la
    garde que la scène déclare). `scene: True` : c'est sur elles que les mains s'allument."""
    from django.urls import NoReverseMatch

    from wama.accounts.permissions import can_open_page
    from wama.common.scenes import SCENES, page_url

    pages = []
    for scene in SCENES.values():
        try:
            url = page_url(scene)
        except NoReverseMatch:
            logger.warning("[navigation] scène '%s' omise — URL irrésolvable", scene.key)
            continue
        access = 'admin' if scene.permission == 'admin' else 'account'
        if not can_open_page(user, access, url, allowed_apps):
            continue
        pages.append({'key': f'scene:{scene.key}', 'label': scene.page_title, 'url': url,
                      'world': '', 'description': scene.description, 'scene': True,
                      'aliases': [f'{scene.key} 3D', scene.kicker]})
    return pages


def find_page(user, page: str):
    """La page que `page` désigne (clé, libellé ou alias, casse et accents ignorés) parmi celles
    que `user` peut ouvrir — `(page, pages)`, `page` valant None si rien ne correspond."""
    pages = navigable_pages(user)
    wanted = _bare(fold(page))
    for entry in pages:
        names = [entry['key'], entry['label'], *entry.get('aliases', ())]
        if wanted in (_bare(fold(n)) for n in names):
            return entry, pages
    return None, pages


#: Les possessifs d'un libellé PERSONNEL du menu du compte (« Mon profil », « Mes partages ») :
#: une convention d'affichage — « profil » et « mon profil » désignent la même page (2026-11-12).
_POSSESSIVES = ('mon ', 'ma ', 'mes ')


def _bare(name: str) -> str:
    """`name` (déjà plié) sans son possessif de tête."""
    return next((name[len(p):] for p in _POSSESSIVES if name.startswith(p)), name)


#: Longueur au-delà de laquelle une adresse postée n'est pas lue (`page_at`).
MAX_ADDRESS_LENGTH = 512


def page_at(user, address) -> dict | None:
    """La page où SE TROUVE `user`, lue de l'adresse que son navigateur poste avec un tour de
    l'assistant (2026-11-28, décision de Fabien du 25/11 — `WAMA_HARNESS §9`, S) : l'inverse de
    `find_page`, sur les MÊMES pages et le MÊME droit (`navigable_pages`). Celle dont l'adresse
    est le plus long préfixe du chemin — une page d'édition (`/transcriber/…/`) est sa page d'app.

    Rend `{'key', 'label', 'description', 'world'}`, plus `'domain': {'id', 'label',
    'description'}` pour une app à plusieurs domaines (la règle de `page_domain`, sans rien
    retenir), et `'element': {'view', 'id', 'surface'?}` quand l'adresse désigne UN élément (la
    page de correction d'une transcription, l'analyse d'un document : 2026-12-15) — le nom de la
    route déclarée, la clé, la surface de détail (`_element_at`), rien d'autre ; None pour
    l'accueil, une adresse inconnue ou une page fermée à ce compte.

    ⚠ L'adresse vient du CLIENT : on n'en garde que ce qu'elle désigne dans les déclarations —
    jamais son texte (un chemin posté n'entre pas dans un prompt)."""
    from urllib.parse import parse_qs, urlsplit

    if not isinstance(address, str) or not address or len(address) > MAX_ADDRESS_LENGTH:
        return None
    try:
        parts = urlsplit(address)
    except ValueError:
        return None
    path = parts.path if parts.path.endswith('/') else parts.path + '/'
    here = None
    for entry in navigable_pages(user):
        url = entry['url']
        if url != '/' and path.startswith(url) and (here is None or len(url) > len(here['url'])):
            here = entry
    if here is None:
        return None
    place = {k: here[k] for k in ('key', 'label', 'description', 'world')}
    links = domain_links(here['key'], here['url'])
    if links:
        asked = (parse_qs(parts.query).get(PAGE_DOMAIN_PARAM) or [None])[0]
        current, _retained = _current_domain(user, here['key'], [d['id'] for d in links], asked)
        chosen = next(d for d in links if d['id'] == current)
        place['domain'] = {k: chosen[k] for k in ('id', 'label', 'description')}
    element = _element_at(parts.path, here['key'], (place.get('domain') or {}).get('id'))
    if element:
        place['element'] = element
    return place


def _element_at(path: str, page_key: str = '', domain_id: str | None = None) -> dict | None:
    """L'élément qu'une adresse désigne : `{'view': <route déclarée>, 'id': <clé>}` quand sa route
    porte UNE clé d'élément — un entier, ou un UUID (`<item:pk>`, les apps du Lab, 2026-10-31) —, plus
    `'surface'` : la clé du REGISTRE DE DÉTAIL où il se lit (2026-12-16) — celle du domaine courant
    (`app_modes.domain_surface` : `enhancer.audio`), ou l'app que nomme une route commune
    (`common:surface`, argument `app_name`) ; absente quand le registre ne la connaît pas. None sinon.
    Une valeur d'une autre forme (un nom, un chemin) n'est jamais gardée : elle vient du client."""
    import uuid

    from django.urls import Resolver404, resolve
    try:
        match = resolve(path)
    except Resolver404:
        return None
    ids = [v for v in match.kwargs.values()
           if (isinstance(v, int) and not isinstance(v, bool)) or isinstance(v, uuid.UUID)]
    if len(ids) != 1 or not match.view_name:
        return None
    element = {'view': match.view_name, 'id': str(ids[0]) if isinstance(ids[0], uuid.UUID) else ids[0]}
    named = match.kwargs.get('app_name')        # les routes communes d'un élément (`common:surface`…)
    app = named if isinstance(named, str) else page_key
    if app:
        from wama.common.utils.app_modes import domain_surface
        from wama.common.utils.detail_registry import DetailRegistry
        surface = domain_surface(app, domain_id) if domain_id else app
        if DetailRegistry.get(surface):
            element['surface'] = surface
    return element


def absolute_url(path: str) -> str:
    """L'adresse COMPLÈTE d'une page, pour une surface hors navigateur (un canal) — '' si
    l'instance ne déclare pas son adresse publique. Lit `settings.WAMA_PUBLIC_URL` et rien
    d'autre, comme la passerelle (`gateway.services`)."""
    from django.conf import settings
    base = (getattr(settings, 'WAMA_PUBLIC_URL', '') or '').strip().rstrip('/')
    return f'{base}{path}' if base else ''
