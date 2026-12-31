"""Scénarios nocturnes `ui` — ce qu'un PARTAGE ouvre, au navigateur (2026-12-30, `WAMA_COLLABORATION §3bis`).

Fabien : *« la surcharge des droits sur le cas spécifique que le partage permet »* — lecture, modification, collaboration.
Les tests Python tiennent la règle (`tests_app_access`, `tests_declared_pipelines`, `tests_published_apps`) ; ces gestes
tiennent ce que la personne VOIT et peut cliquer, de part et d'autre :

  1. une APP du bac à sable, partagée depuis sa card avec un compte sans aucun rôle : elle s'ouvre, dit son mode, et le
     partage retiré, se referme ;
  2. un PIPELINE du Studio dans chaque mode : ses résultats seuls, sa propre version, le même pipeline à deux ;
  3. une app PUBLIÉE : seule et figée pour qui la reçoit, déverrouillée pour qui l'a publiée.

Deux comptes de test : `wama_pw_smoke`, à qui le niveau administrateur est PRÊTÉ (`_admin_session`), partage ;
`wama_ui_smoke_v3` reçoit. Tout ce qui naît ici porte un nom témoin et part dans le `finally`.
"""
from .ui_smoke import BASE_URL, _drop_new_sessions, _exiger_la_page, _in_plain_thread, _session_keys, open_session
from .ui_smoke_accounts import PAGE_TIMEOUT_MS, _admin_session
from .ui_smoke_matching import _bilan
from .ui_smoke_menus import _console, _ouvrir, _until

RECIPIENT = 'wama_ui_smoke_v3'
WITNESS = 'wama_temoin_partage'


def _two_accounts(gesture):
    """Joue `gesture(owner, owner_token, person, person_token)` entre les deux comptes ; niveau et sessions rendus."""
    from django.contrib.auth import get_user_model

    from wama.accounts.permissions import set_account_tier
    from wama.common.services.nightly_tests import SkipScenario
    person = get_user_model().objects.filter(username=RECIPIENT, is_active=True).first()
    before, granted = _session_keys(), _admin_session()
    if granted is None:
        raise SkipScenario('compte de test absent')
    owner, tier, session = granted
    try:
        if person is None:
            raise SkipScenario(f'compte de test `{RECIPIENT}` absent')
        return _bilan(gesture(owner, session.session_key, person, open_session(person).session_key))
    finally:
        set_account_tier(owner, tier)
        _drop_new_sessions(before)


def _open(page, path: str) -> int:
    """Ouvre `path` ; rend le statut de la page d'ARRIVÉE, ou lève si ce n'est pas elle."""
    resp = page.goto(BASE_URL + path, wait_until='load', timeout=PAGE_TIMEOUT_MS)
    wrong = _exiger_la_page(page, resp, path)
    if wrong:
        raise AssertionError(wrong[1])
    return resp.status


def _reads(page, path: str) -> tuple:
    """`(statut, adresse d'arrivée)` d'une page demandée sans l'afficher : un refus d'accès renvoie ailleurs."""
    return tuple(page.evaluate("url => fetch(url, {credentials: 'same-origin'}).then(r => [r.status, new URL(r.url).pathname])", path))


def check_app_share():
    """(ok, détail) — 1."""
    from playwright.sync_api import sync_playwright

    from wama.accounts.app_access import KIND_APP, sandbox_owners
    from wama.accounts.models import AccessGrant
    from wama.accounts.permissions import accessible
    from wama.common.services.nightly_tests import SkipScenario

    def gesture(owner, owner_token, person, person_token):
        app = next((label for label in sorted(sandbox_owners()) if not accessible(person, 'app', label)), None)
        if app is None:
            raise SkipScenario('aucune app du bac à sable fermée au compte de test')
        lines = lambda: AccessGrant.objects.filter(subject_type=AccessGrant.SUBJECT_USER, subject_id=person.pk,   # noqa: E731
                                                   kind=KIND_APP, element_id=app, granted_by=owner)
        verdicts, address = [], f'/{app}/'
        try:
            with sync_playwright() as p:
                nav, page, errors = _ouvrir(p, owner_token, accept=False)
                other, theirs, their_errors = _ouvrir(p, person_token, accept=False)
                try:
                    _open(theirs, '/common/apps/')
                    verdicts.append((_reads(theirs, address)[1] != address and not theirs.locator('[data-app-shared]').count(),
                                     f'avant le partage, « {app} » est fermée à la personne'))
                    _open(page, '/common/apps/')
                    page.locator(f'[data-app-access-grant="{app}"]').first.click()
                    box = page.locator('.wama-confirm.show')
                    box.wait_for(state='visible', timeout=10000)
                    modes = box.locator('[data-confirm-choice] option, select option').evaluate_all('all => [...new Set(all.map(o => o.value))]')
                    verdicts.append((modes == ['read', 'fork', 'collaborate'], f'la fenêtre offre les trois modes ({modes})'))
                    box.locator('select').first.select_option('fork')
                    box.locator('[data-confirm-input]').fill(person.get_username())
                    box.locator('[data-confirm-ok]').click()
                    kept = _until(lambda: _in_plain_thread(lambda: lines().filter(level='fork').exists()), page)
                    verdicts.append((kept, 'le partage en modification est gardé'))
                    _open(theirs, '/common/apps/')
                    badge = theirs.locator('[data-app-shared="fork"]').count()
                    born = theirs.locator(f'[data-app-fork="{app}"], [data-app-own-version]').count()
                    verdicts.append((badge >= 1 and born >= 1, f'sa card dit « Modification » et offre sa propre version ({badge}, {born})'))
                    verdicts.append((_open(theirs, address) == 200, "l'app s'ouvre, sans aucun rôle"))
                    _in_plain_thread(lambda: lines().update(state=AccessGrant.STATE_REVOKED))
                    verdicts.append((_reads(theirs, address)[1] != address, 'le partage retiré, elle se referme'))
                    verdicts += [_console(errors), _console(their_errors)]
                finally:
                    nav.close()
                    other.close()
        finally:
            lines().delete()
        return verdicts
    return _two_accounts(gesture)


def _node_with_a_choice(*persons) -> tuple:
    """`(nœud, réglage)` — la première app que ces comptes peuvent poser au Studio et dont le schéma déclare un réglage à
    choisir dans une liste, toujours montré, et qui ne dépend pas des modèles installés."""
    from wama.common.services.nightly_tests import SkipScenario
    from wama.studio.services.node_params import node_schema
    from wama.studio.services.palette import base_nodes
    offered = [base_nodes(person) for person in persons]
    for key in sorted(offered[0]):
        if offered[0][key].get('kind') is None and all(key in nodes for nodes in offered):
            for param in (node_schema(key) or {}).get('params') or []:
                if param.get('type') == 'select' and not param.get('show_if') and param.get('options_source') != 'catalog':
                    return key, param['name']
    raise SkipScenario('aucune app du Studio, ouverte aux deux comptes, ne déclare de réglage à choix')


def _change_and_save(page, setting: str) -> str:
    """Change ce réglage du nœud d'app, AU CLAVIER (le Studio ne retient qu'un geste de la personne), et enregistre ; rend
    la valeur choisie."""
    where = f'#studioInspectorBody select[name="{setting}"]'
    page.wait_for_selector('.studio-node[data-node="n2"]', timeout=60000)
    page.locator('.studio-node[data-node="n2"] .studio-node-head').click(position={'x': 30, 'y': 10})
    page.wait_for_function("where => (document.querySelector(where) || {options: []}).options.length > 1", arg=where, timeout=20000)
    field = page.locator(where)
    field.focus()
    page.keyboard.press('ArrowDown')
    chosen = field.input_value()
    page.keyboard.press('Tab')
    page.wait_for_timeout(400)
    with page.expect_response(lambda r: '/studio/api/pipelines/' in r.url and r.request.method == 'POST', timeout=20000):
        page.click('#studioSaveBtn')
    page.wait_for_timeout(300)
    return chosen


def check_pipeline_share():
    """(ok, détail) — 2. Rien ne s'exécute : les exécutions en commun se gardent dans `tests_declared_pipelines`."""
    from playwright.sync_api import sync_playwright

    from wama.common.models import LineageLink, ObjectGrant
    from wama.common.services.sharing import share_with_person
    from wama.studio.models import StudioPipeline

    def gesture(owner, owner_token, person, person_token):
        name, verdicts = f'{WITNESS}_pipeline', []
        app, setting = _node_with_a_choice(person, owner)
        rows = lambda: StudioPipeline.objects.filter(name__startswith=name)                                       # noqa: E731
        graph = {'nodes': [{'id': 'n1', 'app': 'media_import', 'x': 40, 'y': 60, 'params': {}},
                           {'id': 'n2', 'app': app, 'x': 320, 'y': 60, 'params': {}}],
                 'links': [{'from': 'n1', 'to': 'n2'}]}
        clean = lambda: (ObjectGrant.objects.filter(object_type='studio.StudioPipeline',                          # noqa: E731
                                                    object_id__in=list(rows().values_list('pk', flat=True))).delete(),
                         LineageLink.objects.filter(gesture='pipeline.fork', user=person).delete(), rows().delete())
        clean()
        row = StudioPipeline.objects.create(user=owner, name=name, graph=graph)
        share = lambda mode: _in_plain_thread(lambda: share_with_person(owner, row, StudioPipeline, person, mode))   # noqa: E731
        kept = lambda pk: _in_plain_thread(lambda: next(                                                         # noqa: E731
            n['params'].get(setting) for n in StudioPipeline.objects.get(pk=pk).graph['nodes'] if n['id'] == 'n2'))
        card = f'.wama-cat-card:has(h4:has-text("{name}"))'
        try:
            with sync_playwright() as p:
                nav, page, errors = _ouvrir(p, person_token, accept=False)
                try:
                    share('read')
                    _open(page, '/studio/pipelines/')
                    seen = [page.locator(f'{card} {inner}').count() for inner in
                            ('[data-pipeline-mode="read"]', '[data-pipeline-results]', 'a[href*="?pipeline="]')]
                    verdicts.append((seen == [1, 1, 0], f'en lecture : ses résultats, et rien pour l’ouvrir ({seen})'))
                    verdicts.append((_reads(page, f'/studio/api/pipelines/{row.pk}/')[0] == 403, 'en lecture : son graphe se refuse'))

                    share('fork')
                    _open(page, '/studio/pipelines/')
                    page.locator(f'{card} a[href*="?pipeline="]').click()
                    page.wait_for_load_state('load')
                    chosen = _change_and_save(page, setting)
                    own = _in_plain_thread(lambda: rows().filter(user=person).first())
                    verdicts.append((own is not None and bool(chosen) and (kept(row.pk), kept(own.pk)) == (None, chosen),
                                     f'en modification : ses changements vont à SA version, l’original ne bouge pas ({chosen} ; original : {kept(row.pk)})'))
                    _open(page, '/studio/pipelines/')
                    told = page.locator(f'{card}:has-text("Votre version de")').count()
                    verdicts.append((told == 1, f'la page dit de quoi c’est la version ({told})'))
                    _in_plain_thread(lambda: rows().filter(user=person).delete())

                    share('collaborate')
                    page.evaluate("() => localStorage.removeItem('wama_studio_draft')")
                    _open(page, '/studio/pipelines/')
                    page.locator(f'{card} a[href*="?pipeline="]').click()
                    page.wait_for_load_state('load')
                    chosen = _change_and_save(page, setting)
                    alone = _in_plain_thread(lambda: rows().count()) == 1
                    verdicts.append((alone and kept(row.pk) == chosen != '', f'en collaboration : le pipeline lui-même change ({chosen} : {kept(row.pk)})'))
                    page.evaluate("() => localStorage.removeItem('wama_studio_draft')")
                    # Le refus du graphe en lecture (403) écrit sa ligne à la console : voulue.
                    verdicts.append(_console([e for e in errors if '403 (' not in str(e)]))
                finally:
                    nav.close()
        finally:
            clean()
        return verdicts
    return _two_accounts(gesture)


#: Ce que la page montre du cadre de WAMA : la barre du haut, l'explorateur, le bandeau de qui modifie, le cadenas.
_FRAME_JS = """() => [...['.top_nav', '#filemanager-sidebar', '#wamaPublishedBar']
    .map(where => !!document.querySelector(where)), !!document.querySelector('[data-wama-layout-lock], #wamaLayoutLock')]"""


def check_published_app(screenshot=None):
    """(ok, détail) — 3. L'app publiée est la première app ouverte à la personne : la publier n'en change pas l'accès."""
    from playwright.sync_api import sync_playwright

    from wama.accounts.permissions import accessible
    from wama.common.models import ObjectGrant, PublishedApp
    from wama.common.services.nightly_tests import SkipScenario
    from wama.common.services.published_apps import home_of, publishable
    from wama.common.services.sharing import share_with_person

    def gesture(owner, owner_token, person, person_token):
        name, verdicts = f'{WITNESS} publiée', []
        app = next((found['app'] for found in publishable(owner) if accessible(person, 'app', found['app'])), None)
        if app is None:
            raise SkipScenario('aucune app publiable n’est ouverte au compte de test')
        rows = lambda: PublishedApp.objects.filter(name__startswith=WITNESS)                                      # noqa: E731
        clean = lambda: (ObjectGrant.objects.filter(object_type='common.PublishedApp',                            # noqa: E731
                                                    object_id__in=list(rows().values_list('pk', flat=True))).delete(), rows().delete())
        clean()
        try:
            with sync_playwright() as p:
                nav, page, errors = _ouvrir(p, owner_token, accept=False)
                other, theirs, their_errors = _ouvrir(p, person_token, accept=False)
                try:
                    _open(page, f'/common/published/?app={app}#add=published_app')
                    chosen = page.input_value('#paNew [name="app"]')
                    page.fill('#paNew [name="name"]', name)
                    with page.expect_navigation(wait_until='load', timeout=PAGE_TIMEOUT_MS):
                        page.click('#paNew [type="submit"]')
                    row = _in_plain_thread(lambda: rows().first())
                    verdicts.append((row is not None and chosen == app, f'« Publier » la crée, sur l’app demandée ({chosen})'))
                    if row is None:
                        return verdicts
                    address = f'/app/{row.slug}/'
                    _open(theirs, home_of(app))
                    verdicts.append((_reads(theirs, address)[0] == 404, 'elle naît privée : la personne ne l’a pas'))
                    _in_plain_thread(lambda: share_with_person(owner, row, PublishedApp, person, 'read'))
                    status = _open(theirs, address)
                    shown = theirs.evaluate(_FRAME_JS)
                    drop = theirs.locator('input[type="file"]').count()
                    verdicts.append((status == 200 and shown[:3] == [False] * 3 and drop >= 1,
                                     f'partagée, elle s’ouvre seule, sans le cadre de WAMA ({shown}, {drop} dépôt)'))
                    config = theirs.evaluate("() => { const e = document.getElementById('wama-layout-config') || "
                                             "document.querySelector('script[id*=\"layout\"]'); return e ? e.textContent : ''; }")
                    verdicts.append((not theirs.locator('.wama-layout-unlocked').count() and '/api/published/' not in config,
                                     'rien ne s’y range ni ne s’y enregistre'))
                    if screenshot:
                        theirs.screenshot(path=screenshot)
                    _open(theirs, f'{address}?edit=1')
                    verdicts.append((theirs.evaluate(_FRAME_JS)[:3] == [False] * 3, '`?edit=1` ne déverrouille rien à qui la reçoit'))

                    _open(page, f'{address}?edit=1')
                    verdicts.append((page.evaluate(_FRAME_JS)[:3] == [True] * 3, 'à qui l’a publiée, le cadre et son bandeau reviennent'))
                    themes = page.locator('#wamaPublishedTheme option').evaluate_all('all => all.map(o => o.value)')
                    current = page.input_value('#wamaPublishedTheme')
                    theme = next(t for t in themes if t != current)
                    with page.expect_navigation(wait_until='load', timeout=PAGE_TIMEOUT_MS):
                        page.select_option('#wamaPublishedTheme', theme)
                    verdicts.append((page.input_value('#wamaPublishedTheme') == theme, f'son thème se change là ({current} → {theme})'))
                    look = "() => document.documentElement.outerHTML.slice(0, 700)"
                    before = theirs.evaluate(look)
                    _open(theirs, address)
                    verdicts.append((theirs.evaluate(look) != before, 'et la personne le reçoit'))
                    _open(page, home_of(app))
                    verdicts.append((page.evaluate(_FRAME_JS)[:3] == [True, True, False], 'dans WAMA, l’app n’a pas bougé'))
                    verdicts += [_console(errors), _console([e for e in their_errors if '404 (' not in str(e)])]
                finally:
                    nav.close()
                    other.close()
        finally:
            clean()
        return verdicts
    return _two_accounts(gesture)


def register_share_scenarios():
    """Enregistre `common.app_share`, `studio.pipeline_share` et `common.published_app`."""
    from wama.common.services.nightly_tests import register
    register(id='common.app_share', app='common', stage='ui',
             description='Partager une app du bac à sable avec un compte sans rôle : trois modes offerts, elle s’ouvre et '
                         'offre sa propre version, le partage retiré elle se referme — zéro erreur JS',
             run=lambda ctx: check_app_share(), timeout_s=180, vram_gb=0.0)
    register(id='studio.pipeline_share', app='studio', stage='ui',
             description='Recevoir un pipeline dans chaque mode : ses résultats seuls, sa propre version, le même '
                         'pipeline à deux — rien ne s’exécute, zéro erreur JS',
             run=lambda ctx: check_pipeline_share(), timeout_s=240, vram_gb=0.0)
    register(id='common.published_app', app='common', stage='ui',
             description='Une app publiée : seule et figée pour qui la reçoit, déverrouillée pour qui l’a publiée, son '
                         'thème changé là et reçu partout — zéro erreur JS',
             run=lambda ctx: check_published_app(), timeout_s=240, vram_gb=0.0)
