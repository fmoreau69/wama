"""Les pages du menu du COMPTE (2026-10-14, demande de Fabien) : déclarées
(`app_registry.register_account_page`), le menu en est GÉNÉRÉ, l'assistant y emmène
(`open_page`) et les lit (`get_my_calendar`, `list_my_notifications`, `list_my_shares`,
`list_my_rag`, `get_my_profile`).

La garde qui porte tout est la PARITÉ : pour chaque page déclarée et chaque sorte de compte, ce
que l'assistant et le menu proposent (`permissions.can_open_page`) est ce que la vue RÉPOND
vraiment. Une vue qui change de décorateur sans que sa déclaration suive la fait échouer.
"""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase
from django.urls import reverse

from wama import tool_api
from wama.accounts.permissions import ANONYMOUS_USERNAME, can_open_page
from wama.common.app_registry import account_pages
from wama.common.services.navigation import account_menu, find_page, navigable_pages

User = get_user_model()


def _declared_urls():
    """`{key: (access, url)}` des pages déclarées dont la route se résout."""
    out = {}
    for page in account_pages():
        if page['url_name']:
            out[page['key']] = (page['access'], reverse(page['url_name']))
    return out


class AccountPagesDeclarationTest(TestCase):

    def test_every_page_of_the_former_menu_is_declared(self):
        """Les 18 entrées du menu écrit à la main jusqu'au 2026-10-14, et la cloche."""
        keys = {p['key'] for p in account_pages()}
        self.assertTrue({'functions', 'calendar', 'journal', 'rag', 'memories', 'shares',
                         'profile', 'skills', 'users', 'apps', 'docs', 'libraries', 'licenses',
                         'models', 'backends', 'media_formats', 'registries', 'sources',
                         'notifications'} <= keys)

    def test_every_declared_page_resolves(self):
        unresolved = [p['key'] for p in account_pages() if not p['url_name']]
        self.assertEqual([], unresolved, 'a page points at a surface that is not declared')
        self.assertEqual(len(account_pages()), len(_declared_urls()))

    def test_a_page_that_is_a_surface_reads_its_route_there(self):
        by_key = {p['key']: p for p in account_pages()}
        self.assertEqual('common:registries', by_key['registries']['url_name'])
        self.assertEqual('model_manager:index', by_key['models']['url_name'])


class AccountPagesParityTest(TestCase):
    """Ce qui est proposé = ce que la vue répond, page par page, compte par compte."""

    def setUp(self):
        from wama.accounts.models import AppAccessPolicy
        self.member = User.objects.create_user('acct_member', password='x')
        self.admin = User.objects.create_superuser('acct_admin', password='x')
        self.guest, _ = User.objects.get_or_create(username=ANONYMOUS_USERNAME)
        # Un membre à qui la politique RETIRE les registres : leurs pages lui sont refusées.
        self.restricted = User.objects.create_user('acct_restricted', password='x')
        self.policy = AppAccessPolicy

    def _answers(self, user, url):
        self.client.logout()
        if user is not None:
            self.client.force_login(user)
        status = self.client.get(url).status_code
        self.assertIn(status, (200, 302, 403), f'{url} answered {status}')
        return status == 200

    def _check(self, label, user, request_user=None):
        for key, (access, url) in _declared_urls().items():
            with self.subTest(account=label, page=key):
                expected = can_open_page(request_user or user or AnonymousUser(), access, url)
                self.assertEqual(expected, self._answers(user, url),
                                 f"{key}: the assistant and the page disagree for {label}")

    def test_a_visitor(self):
        self._check('visitor', None)

    def test_a_guest_service_account(self):
        self._check('guest', self.guest)

    def test_a_member(self):
        self._check('member', self.member)

    def test_an_administrator(self):
        self._check('admin', self.admin)

    def test_a_member_whose_policy_withdraws_the_registries(self):
        self.policy.objects.create(app_id='registries', min_tier='developpeur')
        self._check('restricted member', self.restricted)


class AccountMenuTest(TestCase):

    def setUp(self):
        self.member = User.objects.create_user('menu_member', password='x')
        self.admin = User.objects.create_superuser('menu_admin', password='x')

    def test_the_menu_keeps_its_four_sections_in_order(self):
        """2026-11-12: what is MINE (unfolded, « Mon / Mes »), what I customise, what WAMA is,
        what administers it — the last three folded into sub-menus, as DECLARED."""
        menu = account_menu(self.admin)
        self.assertEqual([('Mon espace', False), ('Mon atelier', True), ('WAMA', True),
                          ('Admin', True)], [(s['label'], s['submenu']) for s in menu])
        # 2026-12-23 : « Mes discussions », the page of the `discussions` registry (Fabien :
        # « Famille + page »). 2026-12-24 : « Mes connexions » (Fabien) ; « Mes classeurs », declared
        # on 2026-12-20, was missing here.
        self.assertEqual(['Mon calendrier', 'Mon journal', 'Mon RAG', 'Mes souvenirs',
                          'Mes discussions', 'Mes classeurs', 'Mes partages', 'Mes connexions',
                          'Mon profil'],
                         [p['label'] for p in menu[0]['pages']])
        self.assertTrue(all(p['label'].startswith(('Mon ', 'Ma ', 'Mes ')) for p in menu[0]['pages']))
        # 2026-12-06 : « Mes pages » (Mon espace) and « Interfaces » merged into « Agencements ».
        # 2026-12-07 : « Thèmes », the page of the `themes` registry (`WAMA_COLLABORATION §4.8`, gap 3).
        # 2026-12-08 : « Pipelines », the page of the `pipelines` registry (§4.8, step 3).
        self.assertEqual(['Fonctions', 'Pipelines', 'Skills', 'Prononciations', 'Agencements', 'Thèmes',
                          'Applications publiées'],
                         [p['label'] for p in menu[1]['pages']])
        # 2026-12-23 (Fabien) : « Seuils et limites » joins the Admin sub-menu — it carries more and
        # more INSTANCE settings; the users page keeps its button for the limits per subject.
        # 2026-12-29 (Fabien) : « Projets », where an administrator unblocks the members or the ownership of a project.
        self.assertEqual({'Utilisateurs', 'Seuils et limites', 'Exploitation', 'Projets'},
                         {p['label'] for p in menu[3]['pages']})
        self.assertTrue(all(s['icon'] for s in menu if s['submenu']))
        # 2026-12-23 (Fabien) : « Seuils et limites » had the only uncoloured icon of the Admin
        # sub-menu — a page that declares no tint takes its section's.
        self.assertEqual({'warning'}, {p['tone'] for p in menu[3]['pages']})

    def test_a_member_sees_no_empty_section(self):
        # Counter-check: a section whose pages are all closed to the account is not rendered.
        labels = [s['label'] for s in account_menu(self.member)]
        self.assertNotIn('Admin', labels)
        self.assertEqual('Mon espace', labels[0])

    def test_the_platform_section_keeps_its_pages(self):
        """Une page par registre depuis le 2026-12-30 (`services/registry_pages`)."""
        menu = account_menu(self.admin)
        self.assertEqual(['Apps', 'Documentation', 'Librairies', 'Licences', 'Models', 'Backends',
                          'Formats médias', 'Formats de données', 'Périphériques', 'Entrées des cards', 'Jeux de données', 'Langues',
                          'Briques UI', 'Nœuds de pipeline', "Outils de l'assistant", 'Pistes de marques',
                          'Mesures internes', 'Registres', 'Sources', 'Serveurs MCP'],
                         [p['label'] for p in menu[2]['pages']])

    def test_the_bell_page_is_openable_but_not_in_the_menu(self):
        labels = [p['label'] for s in account_menu(self.admin) for p in s['pages']]
        self.assertNotIn('Mes notifications', labels)
        self.assertIsNotNone(find_page(self.admin, 'notifications')[0])

    def test_the_rendered_header_follows_the_rights(self):
        users_url = reverse('accounts:user-management')
        self.client.force_login(self.admin)
        admin_page = self.client.get(reverse('accounts:profile')).content.decode()
        self.client.force_login(self.member)
        member_page = self.client.get(reverse('accounts:profile')).content.decode()
        self.assertIn(users_url, admin_page)
        self.assertNotIn(users_url, member_page, 'a member sees the administrators entry')
        for url in (reverse('common:journal'), reverse('accounts:profile'), '/common/shares/'):
            self.assertIn(f'href="{url}"', member_page)
        self.assertIn(reverse('accounts:logout'), member_page)


class OpenAccountPageTest(TestCase):

    def setUp(self):
        self.member = User.objects.create_user('nav_member', password='x')
        self.admin = User.objects.create_superuser('nav_admin', password='x')

    def test_the_assistant_opens_an_app_on_the_domain_it_names(self):
        """2026-11-12 : « ouvre l'anonymizer sur les documents » — the address carries the domain,
        the account keeps it ; an unknown one is refused with those the app has."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.models import UserAppSetting
        from wama.common.utils.app_modes import get_domains, has_domain_tabs
        real = sorted(a for a, spec in APP_CATALOG.items() if not spec.get('sandbox'))
        several = [a for a in real if has_domain_tabs(a)]
        single = next(a for a in real if not has_domain_tabs(a))
        app, other = several[0], several[1]
        second = get_domains(app)[1]
        opened = tool_api.open_page(self.admin, app, domain=second['label'])
        self.assertTrue(opened['url'].endswith(f"?domain={second['id']}"), opened)
        self.assertEqual(second['id'], UserAppSetting.objects.get(
            user=self.admin, app=app, name='domain').value)
        refused = tool_api.open_page(self.admin, app, domain='no-such-domain')
        self.assertEqual([d['id'] for d in get_domains(app)], [d['key'] for d in refused['domains']])
        self.assertEqual([], tool_api.open_page(self.admin, single, domain='x')['domains'])
        # Counter-check: without a domain, the page opens as before and nothing is written.
        self.assertNotIn('?', tool_api.open_page(self.admin, other)['url'])
        self.assertFalse(UserAppSetting.objects.filter(user=self.admin, app=other).exists())

    def test_the_assistant_opens_a_page_of_the_account_menu(self):
        for name, url_name in (('Profil', 'accounts:profile'), ('mon journal', 'common:journal'),
                               ('mes partages', 'common:shares'), ('Documentation', 'common:docs_catalog')):
            with self.subTest(name=name):
                result = tool_api.open_page(self.member, name)
                self.assertEqual(('navigate', reverse(url_name)), (result['action'], result['url']))

    def test_an_administrators_page_is_never_offered_to_a_member(self):
        refused = tool_api.open_page(self.member, 'Users')
        self.assertIn('error', refused)
        self.assertNotIn('users', [p['key'] for p in refused['pages']])
        self.assertEqual(reverse('accounts:user-management'),
                         tool_api.open_page(self.admin, 'Users')['url'])

    def test_a_menu_name_of_a_surface_opens_that_surface_once(self):
        """« Registres » et « Models » sont des surfaces : leur libellé de menu est un alias, la
        page n'est pas listée deux fois."""
        self.assertEqual(reverse('model_manager:index'),
                         tool_api.open_page(self.member, 'Models')['url'])
        urls = [p['url'] for p in navigable_pages(self.member)]
        self.assertEqual(len(urls), len(set(urls)), 'a page is offered twice')

    def test_a_withdrawn_registry_right_closes_its_pages(self):
        from wama.accounts.models import AppAccessPolicy
        AppAccessPolicy.objects.create(app_id='registries', min_tier='developpeur')
        for name in ('Registres', 'Fonctions', 'Librairies', 'Models'):
            with self.subTest(name=name):
                self.assertIn('error', tool_api.open_page(self.member, name))
        self.assertNotIn('error', tool_api.open_page(self.member, 'Profil'), 'contre-épreuve')


class WhereTheUserIsTest(TestCase):
    """`navigation.page_at` (2026-11-28, `WAMA_HARNESS §9` S) : la page où SE TROUVE le compte,
    lue de l'adresse que son navigateur poste — l'inverse de `find_page`, sur les mêmes pages et
    le même droit. Aucun nom d'app : les pages sont celles que WAMA déclare."""

    def setUp(self):
        self.member = User.objects.create_user('here_member', password='x')
        self.admin = User.objects.create_superuser('here_admin', password='x')

    def test_every_page_an_account_can_open_is_found_from_its_address(self):
        from wama.common.services.navigation import page_at
        pages = [p for p in navigable_pages(self.admin) if p['url'] != '/']
        self.assertGreater(len(pages), 20, 'the list of pages is empty: nothing would be checked')
        for page in pages:
            with self.subTest(page=page['key']):
                found = page_at(self.admin, page['url'])
                self.assertEqual((page['key'], page['label']), (found['key'], found['label']))
                # Une page PLUS PROFONDE (édition, détail) est sa page — sauf si une autre page
                # déclarée habite déjà sous cette adresse (`/common/…`).
                deeper = page_at(self.admin, page['url'] + 'no-such-page/12/')
                self.assertEqual(page['key'], deeper['key'])

    def test_a_page_closed_to_the_account_is_not_where_it_is(self):
        from wama.common.services.navigation import page_at
        users = reverse('accounts:user-management')
        self.assertIsNotNone(page_at(self.admin, users))
        self.assertIsNone(page_at(self.member, users), "le droit est celui de `navigable_pages`")

    def test_the_domain_is_the_one_the_address_names_then_the_one_the_account_kept(self):
        from wama.common.app_registry import APP_CATALOG
        from wama.common.models import UserAppSetting
        from wama.common.services.navigation import page_at, remember_page_domain
        from wama.common.utils.app_modes import get_domains, has_domain_tabs
        real = sorted(a for a, spec in APP_CATALOG.items() if not spec.get('sandbox'))
        app = next(a for a in real if has_domain_tabs(a))
        single = next(a for a in real if not has_domain_tabs(a))
        first, second = get_domains(app)[0], get_domains(app)[1]
        url = find_page(self.admin, app)[0]['url']
        self.assertEqual(first['id'], page_at(self.admin, url)['domain']['id'])
        named = page_at(self.admin, f"{url}?domain={second['id']}")['domain']
        self.assertEqual((second['id'], second.get('label') or second['id']),
                         (named['id'], named['label']))
        # Lire où il est ne RETIENT rien (la page servie, elle, retient : `page_domain`).
        self.assertFalse(UserAppSetting.objects.filter(user=self.admin, app=app).exists())
        remember_page_domain(self.admin, app, second['id'])
        self.assertEqual(second['id'], page_at(self.admin, url)['domain']['id'])
        self.assertEqual(first['id'],
                         page_at(self.admin, f"{url}?domain={first['id']}")['domain']['id'])
        self.assertEqual(second['id'], page_at(self.admin, f'{url}?domain=no-such')['domain']['id'],
                         'un domaine inconnu est ignoré : celui du compte reste')
        self.assertNotIn('domain', page_at(self.admin, find_page(self.admin, single)[0]['url']))

    def test_the_home_menu_s_published_pages_are_pages_the_assistant_knows(self):
        """2026-12-15 (Fabien : « que l'assistant sache sur quelle page l'utilisateur est et puisse
        afficher une page sur demande ») — the presentations, reports and archives of the home menu
        were written by hand in `home.html` : the assistant could neither open them nor tell where
        the user was. They come from ONE declaration now, read by the menu and by the navigation."""
        from wama.common.reports import (ARCHIVED_PRESENTATIONS, PRESENTATIONS, REPORTS,
                                         published_pages)
        from wama.common.services.navigation import page_at
        published = published_pages()
        self.assertTrue({'presentation', 'report', 'archive'} <= {p['kind'] for p in published})
        # A declared page without its route leaves the menu instead of breaking the home : none may.
        self.assertEqual(len(PRESENTATIONS) + len(REPORTS) + len(ARCHIVED_PRESENTATIONS), len(published))
        self.client.force_login(self.member)
        home = self.client.get('/').content.decode()
        for page in published:
            with self.subTest(page=page['key']):
                self.assertIn(f'href="{page["url"]}"', home, 'the home menu is generated from it')
                self.assertEqual(page['key'], page_at(self.member, page['url'])['key'])
                self.assertEqual(page['url'], tool_api.open_page(self.member, page['label'])['url'])

    def test_the_element_an_address_designates_is_where_the_user_is(self):
        """The id an address carries is said (route name and integer only) ; an address without
        one says none — the text of the address never enters the prompt."""
        from wama.common.services.assistant_engine import _page_line
        from wama.common.services.navigation import page_at
        url = reverse('accounts:user-page', args=[self.member.pk])
        self.assertEqual({'view': 'accounts:user-page', 'id': self.member.pk},
                         page_at(self.admin, url)['element'])
        line = _page_line(self.admin, url)
        self.assertIn(f'#{self.member.pk} (route `accounts:user-page`)', line)
        self.assertNotIn('get_item_detail', line, 'no detail surface : no tool is suggested')
        self.assertNotIn('element', page_at(self.admin, reverse('accounts:user-management')))
        self.assertNotIn('element', page_at(self.admin, reverse('accounts:user-management')
                                            + 'no-such-page/12/'))

    def test_the_element_is_read_on_its_domain_s_own_surface_whatever_its_key(self):
        """2026-12-16 — the element is named with the DETAIL surface it is read on : the current
        domain's own one when that domain has its own item model (`app_modes.domain_surface`), the app
        a common route names ; a UUID key (the Lab, `<item:pk>`) is kept like a number. Derived from
        the catalogue : the first domain that declares its own routes."""
        import uuid

        from wama.common.app_registry import APP_CATALOG
        from wama.common.services.navigation import _element_at
        from wama.common.utils.app_modes import domain_surface, get_domains, route_prefix
        pair = next(((app, d['id']) for app in APP_CATALOG for d in get_domains(app)
                     if route_prefix(app, d['id'])), None)
        self.assertIsNotNone(pair, 'no domain with its own item model : the case is vacuous')
        app, domain = pair
        self.assertNotEqual(app, domain_surface(app, domain))
        for key in (42, uuid.uuid4()):
            with self.subTest(key=type(key).__name__):
                url = reverse('common:unified_detail', args=[app, key])
                self.assertEqual({'view': 'common:unified_detail', 'id': key if isinstance(key, int) else str(key),
                                  'surface': domain_surface(app, domain)},
                                 _element_at(url, 'another_page', domain))
        self.assertEqual(app, _element_at(reverse('common:unified_detail', args=[app, 7]))['surface'])

    def test_every_declared_tab_is_rendered_opened_and_read_back(self):
        """2026-12-16 — the TABS of an app page (« À propos », « Aide »…) come from ONE declaration
        (`navigation.APP_PAGE_TABS`) : the page renders them from it, `open_page` opens each by its
        label, and the address it gives is read back as that tab. An undeclared anchor is no tab."""
        from wama.common.app_registry import APP_CATALOG, surfaces
        from wama.common.services.assistant_engine import _page_line
        from wama.common.services.navigation import APP_PAGE_TABS, LANDING_TABS, page_at
        app = next(a for a in sorted(APP_CATALOG) if not APP_CATALOG[a].get('sandbox')
                   and find_page(self.admin, a)[0])
        url = find_page(self.admin, app)[0]['url']
        # Every page that says it carries them : an app of the catalogue, and each surface that
        # declares itself an app page (`register_surface(app_page=True)` : the Lab).
        tabbed = [app, *(s['app'] for s in surfaces() if s.get('app_page'))]
        self.assertGreater(len(tabbed), 1, 'no surface declares an app page : the case is vacuous')
        self.client.force_login(self.admin)
        for page in tabbed:
            address = find_page(self.admin, page)[0]['url']
            html = self.client.get(address).content.decode()
            for tab in APP_PAGE_TABS:
                with self.subTest(page=page, tab=tab['id']):
                    self.assertIn(f'id="{tab["id"]}-tab"', html, 'the page renders the declaration')
                    self.assertIn(f'data-bs-target="#{tab["id"]}-pane"', html)
                    self.assertIn(f'id="{tab["id"]}-pane"', html, 'a declared tab has its pane')
                    opened = tool_api.open_page(self.admin, page, tab=tab['label'])
                    self.assertEqual(f'{address}#{tab["id"]}-pane', opened['url'])
                    self.assertEqual({'id': tab['id'], 'label': tab['label']},
                                     page_at(self.admin, opened['url'])['tab'])
        self.assertIn('« Aide » (`help`)', _page_line(self.admin, f'{url}#help-pane'))
        self.assertNotIn('tab', page_at(self.admin, f'{url}#nope-pane'))
        self.assertLessEqual(set(LANDING_TABS), {t['id'] for t in APP_PAGE_TABS},
                             'a landing tab is one of the declared tabs')
        self.assertNotIn('tab', page_at(self.admin, f'{url}#help'), 'only a pane anchor is read')
        self.assertIn('tabs', tool_api.open_page(self.admin, app, tab='nope'))
        self.assertIn('error', tool_api.open_page(self.admin, 'Profil', tab='help'),
                      'a page without the app tabs has none to open')

    def test_the_document_read_is_where_the_user_is_and_can_be_opened(self):
        """A document of the documentation (`/common/docs/<key>/`) is said by its declared name,
        and opened by it — only if this account may read it (`docs_catalog.visible_to`)."""
        from wama.common.docs_catalog import DOCS, USER
        from wama.common.services.navigation import page_at
        public = next(d for d in DOCS if d.audience == USER)
        private = next(d for d in DOCS if d.audience != USER)
        for doc, user, seen in ((public, self.member, True), (private, self.member, False),
                                (private, self.admin, True)):
            with self.subTest(doc=doc.key, admin=user.is_superuser):
                url = reverse('common:doc_read', args=[doc.key])
                place = page_at(user, url)
                opened = tool_api.open_page(user, doc.label)
                if seen:
                    self.assertEqual({'key': doc.key, 'label': doc.label}, place['document'])
                    self.assertEqual(url, opened['url'])
                else:
                    self.assertNotIn('document', place or {})
                    self.assertIn('error', opened)

    def test_an_editing_page_of_a_card_is_its_app_page_and_opens_by_the_item(self):
        """The editing page of a card lives under `/common/surface/<app>/<key>/<pk>/` : it is the
        page of the app it names, with the element and the NAME of its page ; `open_page(item=…)`
        opens it with the rule of the card's ✎ (`surface_button`). Every declared surface."""
        from wama.common.services.navigation import element_pages, page_at
        from wama.common.surfaces import SURFACES, load_all
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.common.utils.detail_registry import DetailRegistry
        load_all()
        stranger = User.objects.create_user('here_stranger', password='x')
        seen = 0
        for found in SURFACES.values():
            if not find_page(self.admin, found.app)[0]:
                continue
            with self.subTest(surface=found.id):
                item = _instance(found.model_class(), self.admin)
                url = reverse('common:surface', args=[found.app, found.key, item.pk])
                place = page_at(self.admin, url)
                self.assertEqual(found.app, place['key'])
                self.assertNotIn('tab', page_at(self.admin, url + '#help-pane'))
                self.assertEqual(found.label, place['element']['page'])
                self.assertEqual(DetailRegistry.surface_of(found.model_class()),
                                 place['element'].get('surface'))
                pages = {p['key']: p for p in element_pages(self.admin, found.app, item.pk)['pages']}
                self.assertEqual(found.concerns(item), found.key in pages)
                if found.key in pages:
                    opened = tool_api.open_page(self.admin, found.app, item=item.pk, view=found.label)
                    ok, reason = found.can_open(item)
                    self.assertEqual(url if ok else None, opened.get('url'), opened)
                    if not ok:
                        self.assertEqual(reason, opened['error'])
                self.assertFalse(element_pages(stranger, found.app, item.pk)['item'],
                                 "another account's card is not found")
                seen += 1
        self.assertGreater(seen, 0, 'no surface : the guard would run empty')

    def test_an_address_that_names_no_page_gives_nothing(self):
        from wama.common.services.navigation import MAX_ADDRESS_LENGTH, page_at
        for address in (None, '', '/', 42, '/no-such-page/', 'http://[bad',
                        '/' + 'a' * MAX_ADDRESS_LENGTH):
            with self.subTest(address=str(address)[:30]):
                self.assertIsNone(page_at(self.admin, address))


class AccountReadingToolsTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user('read_me', password='x', first_name='Ada')
        self.other = User.objects.create_user('read_other', password='x')

    def test_each_reading_refuses_a_visitor(self):
        for tool in ('get_my_calendar', 'list_my_notifications', 'list_my_shares', 'list_my_rag',
                     'get_my_profile', 'list_my_connections'):
            with self.subTest(tool=tool):
                self.assertIn('error', getattr(tool_api, tool)(AnonymousUser()))

    def test_each_reading_is_registered_and_answers_without_arguments(self):
        for tool in ('get_my_calendar', 'list_my_notifications', 'list_my_shares', 'list_my_rag',
                     'get_my_profile', 'list_my_connections'):
            with self.subTest(tool=tool):
                self.assertIn(tool, tool_api.TOOL_REGISTRY)
                self.assertIsNone(tool_api.app_id_for_tool(tool), 'no app guards it')
                self.assertNotIn('error', tool_api.execute_tool(tool, {}, self.user))

    def test_notifications_are_the_users_own_newest_first(self):
        from wama.common.models import Notification
        Notification.objects.create(recipient=self.user, kind='job_done', title='premier')
        Notification.objects.create(recipient=self.user, kind='job_failed', title='second')
        Notification.objects.create(recipient=self.other, kind='job_done', title="d'autrui")
        out = tool_api.list_my_notifications(self.user)
        self.assertEqual(['second', 'premier'], [n['title'] for n in out['notifications']])
        self.assertEqual(2, out['unread'])
        self.assertNotIn('actions', out['notifications'][0], 'panel buttons are not tool output')

    def test_a_long_notification_names_the_call_that_reads_it_whole(self):
        """2026-12-27: the tool served the bell's bounded text, sending the model to a page it cannot open."""
        from wama.common.models import Notification
        body = 'ligne\n' * 2000 + 'fin'
        note = Notification.objects.create(recipient=self.user, kind='job_done', title='t', body=body)
        shown = tool_api.list_my_notifications(self.user)['notifications'][0]
        self.assertLess(len(shown['body']), 2000)
        self.assertIn(f'notification_id={note.pk}', shown['body'])
        whole, = tool_api.list_my_notifications(self.user, notification_id=note.pk)['notifications']
        self.assertEqual(body, whole['body'])
        self.assertIn('error', tool_api.list_my_notifications(self.other, notification_id=note.pk))
        self.assertIn('error', tool_api.list_my_notifications(self.user, notification_id='x'))

    def test_the_profile_reads_every_setting_by_its_label_and_no_secret(self):
        from wama.accounts.models import UserProfile
        UserProfile.objects.get_or_create(user=self.user)
        out = tool_api.get_my_profile(self.user)
        self.assertEqual('Ada', out['first_name'])
        self.assertEqual({'label', 'value'}, set(out['settings']['unit_system']))
        self.assertNotIn('ui_mode', out['settings'], 'the simplified mode is retired (2026-10-27)')
        self.assertIn('cloud_policy', out['settings'])
        flat = repr(out).lower()
        for secret in ('token', 'api_key', 'password'):
            self.assertNotIn(secret, flat)

    def test_the_calendar_window_is_bounded_and_dated(self):
        out = tool_api.get_my_calendar(self.user, start='2026-01-01', end='2030-01-01')
        self.assertEqual('2026-01-01', out['window']['start'][:10])
        self.assertEqual('2027-02-05', out['window']['end'][:10], 'capped at 400 days')
        self.assertIn('error', tool_api.get_my_calendar(self.user, start='2026-13-45'))

    def test_the_rag_listing_applies_the_pages_filters(self):
        from unittest import mock
        docs = [{'source_id': 'file:a', 'source_ref': 'users/1/rapport.pdf', 'fragments': 3,
                 'vectorises': 2, 'niveau': 'user', 'scope': '', 'persons': 0, 'ajoute_le': None,
                 'source_gone': False, 'shared': ''}]       # la forme de `list_rag` (2026-12-25)
        with mock.patch('wama.common.memory.index.list_rag', return_value=docs) as listing:
            out = tool_api.list_my_rag(self.user, level='user', query='rapport')
        listing.assert_called_once_with(self.user, level='user', query='rapport')
        self.assertTrue(out['documents'][0]['reindex_due'])
