"""What can be ADDED in WAMA is declared once (`common/additions.py`, 2026-12-29): every « + » reads it — the title of a
brick, of a page, the menu of the header, the assistant — and every addition really opens somewhere."""
import json
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from wama.common import additions
from wama.common.app_registry import account_pages, surfaces
from wama.common.registries import MIXED, OWNED, REGISTRIES
from wama.common.surfaces import BRICKS

#: Registries whose rows belong to accounts and whose page offers no « + » — each with its reason. It only shrinks.
WITHOUT_ADDITION = {
    'models': 'reserved: a model is installed by its route',
    'functions': 'written by the assistant and its role, no form yet',
    'pipelines': 'born in the Studio, by saving one',
    'discussions': 'born by talking to the assistant',
    'prompt_keywords': 'added from the prompt field of a card',
    'page_layouts': 'born by arranging a page, or proposed from its padlock',
    'memories': 'written by the assistant, or by a card',
}


class AdditionsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser('additions-admin', password='x')
        cls.plain = get_user_model().objects.create_user('additions-plain', password='x')

    def _declared(self):
        for r in REGISTRIES.values():
            yield f'registry {r.key}', r.adds, r.url_name
        for page in account_pages():
            yield f"page {page['key']}", page['adds'], page['url_name']
        for page in surfaces():
            yield f"surface {page['app']}", page.get('adds', ()), page['url_name']
        for brick in BRICKS.values():
            yield f'brick {brick.key}', brick.adds, ''

    def test_every_addition_is_declared_once_and_offered_somewhere(self):
        used = set()
        for who, keys, _route in self._declared():
            self.assertLessEqual(set(keys), set(additions.ADDITIONS), who)
            used |= set(keys)
        for key, row in additions.ADDITIONS.items():
            self.assertTrue(row.group or key in used, f'{key} is offered nowhere')
        with self.assertRaises(ValueError):
            additions.register(next(iter(additions.ADDITIONS.values())))

    def test_a_registry_whose_rows_belong_to_accounts_says_how_one_is_added(self):
        silent = {r.key for r in REGISTRIES.values() if r.provenance in (OWNED, MIXED) and not r.adds}
        self.assertEqual(set(WITHOUT_ADDITION), silent, 'declare `adds`, or say why not')

    def test_a_page_that_holds_an_addition_form_says_so_in_its_title(self):
        """2026-12-30 — the media library folded its form and its title had no « + » : the only list page so.
        A form RESERVED to some accounts is no addition (`additions.py` : the MCP servers)."""
        held = [page for page in (*account_pages(), *surfaces()) if 'catalog_addition' in page.get('centre', ())
                and 'catalog_addition' not in (page.get('centre_access') or {})]
        self.assertGreaterEqual(len(held), 5)
        self.assertEqual([], [page['url_name'] for page in held if not additions.of_page(page['url_name'])])

    def test_the_form_of_the_page_comes_before_the_common_window(self):
        """2026-12-30 — « + » on the media library opened the window offered everywhere, not the form it holds."""
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        script = (Path(settings.BASE_DIR) / 'wama/common/static/common/js/wama-additions.js').read_text(encoding='utf-8')
        for held, opened in (('true', 'form'), ('false', 'window')):
            ctx = MiniRacer()
            ctx.eval("var window = this, opened = ''; function addEventListener() {}"
                     "var form = {classList: {contains: function () { return false; }}, scrollIntoView: function () {},"
                     "  querySelectorAll: function () { return []; }, focus: function () { opened = 'form'; }};"
                     "var document = {addEventListener: function () {}, getElementById: function () {"
                     "    return {textContent: JSON.stringify([{key: 'media', opener: 'media', url: '/x/'}])}; },"
                     "  querySelector: function () { return " + held + " ? form : null; }};" + script +
                     "; WamaAdditions.on('media', function () { opened = 'window'; }); WamaAdditions.run('media');")
            self.assertEqual(opened, ctx.eval('opened'))

    def test_every_addition_opens_by_a_script_or_by_a_form_of_its_page(self):
        root = Path(settings.BASE_DIR)
        taken = set()
        for path in [*root.glob('wama/*/static/**/js/*.js'), *root.glob('wama_*/**/static/**/js/*.js')]:
            taken |= set(re.findall(r"WamaAdditions\.on\('([\w-]+)'", path.read_text(encoding='utf-8')))
        self.client.force_login(self.admin)
        offers = additions.offered(self.admin)
        self.assertGreater(len(offers), 8)
        for row in offers:
            page = self.client.get(row['url'].partition('#')[0])
            self.assertEqual(200, page.status_code, row['key'])
            self.assertTrue(row['opener'] in taken or f'data-addition-form="{row["key"]}"' in page.content.decode(), row['key'])
        self.assertLessEqual(taken, {row.opener or key for key, row in additions.ADDITIONS.items()}, 'a script takes an unknown addition')

    def test_the_title_of_each_page_and_the_header_offer_what_is_declared(self):
        for account in (self.admin, self.plain):
            self.client.force_login(account)
            offers = {row['key']: row for row in additions.offered(account)}
            for route in sorted({route for _who, keys, route in self._declared() if keys and route}):
                answer = self.client.get(reverse(route))
                if answer.status_code != 200:
                    self.assertIs(self.plain, account, route)
                    continue
                html = answer.content.decode()
                wanted = ' '.join(key for key in additions.of_page(route) if key in offers)
                titles = re.findall(r'<h[12][^>]*>(?:(?!</h[12]>).)*?is-inline"><button type="button" data-wama-adds="([^"]*)"', html, re.S)
                self.assertEqual([wanted] if wanted else [], titles, route)
                self.assertEqual(1, html.count('data-wama-adds=""'), 'the menu of the header')
                served = json.loads(re.search(r'id="wama-additions"[^>]*>(.*?)</script>', html, re.S)[1])
                self.assertEqual(list(offers), [row['key'] for row in served], route)
        plain, admin = ({row['key'] for row in additions.offered(who)} for who in (self.plain, self.admin))
        self.assertEqual({'sandbox_app', 'published_app'}, admin - plain, 'who develops only')

    def test_a_visitor_adds_nothing_and_the_menu_follows_its_groups(self):
        from django.contrib.auth.models import AnonymousUser

        from wama.accounts.permissions import ANONYMOUS_USERNAME
        guest, _made = get_user_model().objects.get_or_create(username=ANONYMOUS_USERNAME)
        for nobody in (None, AnonymousUser(), guest):
            self.assertEqual([], additions.offered(nobody), nobody)
        self.assertNotIn('data-wama-adds', self.client.get('/').content.decode())
        groups = [row['group'] for row in additions.offered(self.admin) if row['group']]
        self.assertEqual(groups, sorted(groups, key=additions.GROUPS.index))
        self.assertEqual(set(additions.GROUPS), set(groups))

    def test_the_assistant_opens_the_window_of_an_addition(self):
        from wama.tool_api import open_page
        for row in additions.offered(self.plain):
            for name in (f"add-{row['key']}", row['label']):
                self.assertEqual(row['url'], open_page(self.plain, name).get('url'), name)
        refused = open_page(self.plain, 'add-sandbox_app')
        self.assertIn('error', refused)
        self.assertNotIn('add-sandbox_app', [a['key'] for a in refused['additions']])
