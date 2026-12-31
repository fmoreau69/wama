"""LE moteur de recherche des listes (2026-12-29) — `utils/search_terms.py` et son jumeau `common/js/wama-search.js`.

Demande de Fabien : *« un seul moteur de recherche commun partout dans wama »*, branché sur la traduction, et la
recherche d'une page dans les menus de l'en-tête. Ce qui est gardé ici : une seule règle des deux côtés, aucune
recherche écrite à côté, ce qui part à la traduction, et la liste que cherchent les menus."""
import json
import re
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from wama.common.utils import search_terms

BASE = Path(settings.BASE_DIR)
JS = BASE / 'wama/common/static/common/js'
TRANSLATE = 'wama.common.utils.translator.TranslatorService.translate'

#: (texte, tapé, traductions, répond ?) — la règle, lue par les DEUX côtés.
RULES = (
    ('Vélo rouge.png', 'velo', [], True),                       # sans accents
    ('Rapport final 2026', '2026 rapport', [], True),            # dans n'importe quel ordre
    ('Rapport final 2026', 'rapport 2025', [], False),
    ('portable', 'table', [], True),                             # ce qui est tapé répond par morceaux
    ('Pine Tree 02', 'arbre', ['tree'], True),
    ('Pine trees', 'arbre', ['tree'], True),                     # au pluriel près
    ('Street light', 'arbre', ['tree'], False),                  # une traduction répond par mot entier
    ('Carotte', 'voiture', ['car'], False),
    ('car_front.jpg', 'voiture', ['car'], True),
    ('Une chose', '', [], False),
)


def _v8():
    from py_mini_racer import MiniRacer
    ctx = MiniRacer()
    ctx.eval('var window = this; var timers = [];'
             'function setTimeout(fn) { timers.push(fn); return timers.length; }'
             'function clearTimeout(i) { if (i) { timers[i - 1] = null; } }')
    ctx.eval((JS / 'wama-search.js').read_text(encoding='utf-8'))
    return ctx


class OneRuleTest(SimpleTestCase):

    def test_the_server_and_the_browser_answer_alike(self):
        ctx = _v8()
        for text, query, also, expected in RULES:
            with self.subTest(text=text, query=query):
                self.assertIs(expected, search_terms.matches(text, query, also))
                self.assertIs(expected, ctx.eval(
                    f'WamaSearch.matches({json.dumps(text)}, {json.dumps(query)}, {json.dumps(also)})'))

    def test_a_translation_adds_its_answers_and_a_newer_word_wins(self):
        """The typed word answers at once ; its translation joins at the end of the typing, and the one of a
        word already replaced is dropped."""
        ctx = _v8()
        ctx.eval("""
          var asked = [], redrawn = 0;
          window.WamaApp = {csrfToken: function () { return 't'; }, csrfFetch: function (url, token, opts) {
            var q = JSON.parse(opts.body).q; asked.push(q);
            return Promise.resolve({ok: true, json: function () { return {also: [{arbre: 'tree', chien: 'dog'}[q]]}; }}); }};
          var s = WamaSearch.session({onTerms: function () { redrawn++; }});
          function endTyping() { timers.splice(0).forEach(function (fn) { if (fn) { fn(); } }); }
          s.set('arb'); s.set('arbre'); var before = s.answers('Pine Tree'); endTyping();""")
        self.assertEqual([False, True, 'aussi : tree', 1, ['arbre']], json.loads(ctx.eval(
            "JSON.stringify([before, s.answers('Pine Tree'), s.said(), redrawn, asked])")))
        ctx.eval("s.set('chien'); timers.splice(0).forEach(function (fn) { if (fn) { fn(); } }); ")
        self.assertEqual('aussi : dog', ctx.eval('s.said()'))
        self.assertEqual('', ctx.eval("s.set('arbres verts'); s.said()"), 'never the translation of another word')
        self.assertEqual('aussi : tree', ctx.eval("s.set('ARBRE'); s.said()"), 'a known word is not asked again')
        self.assertEqual(2, ctx.eval('asked.length'))
        self.assertEqual([False, 'arbré', 'aussi : tree'], json.loads(ctx.eval(
            "JSON.stringify([s.set('arbré'), s.q, s.said()])")), 'the same word keeps its translation, in the spelling typed last')
        # A word that is also the name of an inherited property is a word like another.
        self.assertEqual(['', False], json.loads(ctx.eval(
            "s.set('constructor'); JSON.stringify([s.said(), s.answers('Pine Tree')])")))

    def test_a_service_that_did_not_answer_is_asked_again(self):
        ctx = _v8()
        ctx.eval("""
          var asked = 0, up = false;
          window.WamaApp = {csrfToken: function () { return 't'; }, csrfFetch: function () { asked++;
            return Promise.resolve({ok: true, json: function () { return up ? {also: ['tree']} : {also: [], unanswered: true}; }}); }};
          var got; WamaSearch.terms('arbre'); """)
        ctx.eval("up = true; WamaSearch.terms('arbre').then(function (also) { got = also; });")
        self.assertEqual([2, ['tree']], json.loads(ctx.eval('JSON.stringify([asked, got])')))

    def test_a_list_of_people_sends_no_name_to_the_translator(self):
        ctx = _v8()
        ctx.eval("var s = WamaSearch.session({translate: false}); s.set('Dupont');")
        self.assertEqual(0, ctx.eval('timers.length'))
        # Read where a bar INVITES a person's name, in every page (2026-12-29) : a list of two pages missed two others.
        invites = re.compile(r"{% include 'common/_(?:filter_bar|toolbar)\.html'[^%]*placeholder='[^']*"
                             r"(?:personne|propriétaire|membre|un compte|utilisateur)[^']*'[^%]*%}")
        bars = [(path.name, bar) for root in ('wama', 'wama_lab', 'wama_data')
                for path in (BASE / root).rglob('*.html') for bar in invites.findall(path.read_text(encoding='utf-8'))]
        # No template writes one any more (step ④) : the pattern is proved on a bar written here.
        self.assertTrue(invites.search("{% include 'common/_filter_bar.html' with placeholder='Chercher une personne' %}"))
        self.assertEqual([], [name for name, bar in bars if "translate='0'" not in bar])
        # The pages of the common form (`catalog_page.html`, 2026-12-30) say theirs in their VIEW, `translate` beside it.
        told = re.compile(r"""^(?=.*placeholder)(?=.*(?:personne|propriétaire|membre|un compte|utilisateur)).*(?:\n.*){0,3}""", re.M)
        views = [(path.parent.name, found) for root in ('wama', 'wama_lab', 'wama_data')
                 for path in (BASE / root).rglob('*views.py') for found in told.findall(path.read_text(encoding='utf-8'))]
        # Accounts : the users and the usage limits, both of that form since step ④.
        self.assertGreaterEqual([name for name, _ in views].count('accounts'), 2)
        self.assertIn('common', {name for name, _ in views})
        self.assertEqual([], [name for name, found in views if "'translate': '0'" not in found])
        toolbar = (BASE / 'wama/common/templates/common/_toolbar.html').read_text(encoding='utf-8')
        self.assertIn('data-f-translate="{{ translate }}"', toolbar)

    def test_the_search_bricks_load_after_the_engine_and_are_served(self):
        page = (BASE / 'wama/templates/base.html').read_text(encoding='utf-8')
        engine = page.index("common/js/wama-search.js")
        for name in ('filemanager/js/filemanager.js', 'common/js/media-picker.js', 'common/js/wama-binders.js',
                     'common/js/wama-filter-bar.js', 'common/js/wama-nav-search.js'):
            self.assertGreater(page.index(f"static_v '{name}'"), engine, name)
        for name in ('wama-search.js', 'wama-nav-search.js'):
            self.assertEqual((JS / name).read_bytes(), (BASE / 'staticfiles/common/js' / name).read_bytes(), name)

    #: Une comparaison écrite à la main sur ce qui est cherché, et pourquoi elle reste.
    OWN_SEARCH = {
        'wama/accounts/templates/accounts/user_management.html': "l'annuaire de l'établissement, cherché par son serveur",
    }

    def test_no_page_compares_the_typed_word_by_itself(self):
        """`x.toLowerCase().includes(q)` : what each page wrote before the engine, without accents nor translation."""
        own = re.compile(r'\.(?:includes|indexOf)\((?:q|query|searchQuery|searched|term|needle)\)')
        found = set()
        for root in ('wama', 'wama_lab', 'wama_data'):
            for path in [*(BASE / root).rglob('*.js'), *(BASE / root).rglob('*.html')]:
                rel = path.relative_to(BASE).as_posix()
                if '/vendors/' in rel or re.search(r'_\d\d/', rel) or not own.search(
                        path.read_text(encoding='utf-8', errors='replace')):
                    continue
                found.add(rel)
        self.assertEqual(set(), found - set(self.OWN_SEARCH), 'a search beside `WamaSearch`')


class TranslatedQueryTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user('search_reader', password='x')

    def test_the_other_language_is_added_and_its_source_is_the_one_of_the_account(self):
        """The draw reads its marks by PAIR of languages : an « auto » source had none (2026-12-29)."""
        with mock.patch(TRANSLATE, return_value={'ok': True, 'text': 'Tree.', 'cached': False}) as translate:
            self.assertEqual(['tree'], search_terms.also_searched('arbre', self.user))
        self.assertEqual(('arbre', 'fr', 'en'), translate.call_args.args)
        with mock.patch(TRANSLATE, return_value={'ok': True, 'text': 'voiture', 'cached': False}) as translate:
            self.assertEqual(['voiture'], search_terms.also_searched('car', self.user))
        self.assertEqual(('car', 'en', 'fr'), translate.call_args.args)

    def test_nothing_is_added_when_the_translator_repeats_the_word_and_a_silence_is_told_apart(self):
        with mock.patch(TRANSLATE, return_value={'ok': True, 'text': 'Virtualib', 'cached': False}):
            self.assertEqual([], search_terms.also_searched('virtualib', self.user))
        # A silent service is « not answered », never « nothing to add » : the page asks again (2026-12-29).
        for word in ('arbre', 'car'):
            with self.subTest(word=word), mock.patch(TRANSLATE, return_value={'ok': False, 'error': 'down'}) as translate:
                self.assertIsNone(search_terms.also_searched(word, self.user))
                self.assertEqual(1, translate.call_count, 'asked once, not in both directions')
                self.assertEqual(word, search_terms.english_query(word, self.user), 'the search itself goes on')
        with mock.patch(TRANSLATE) as translate:
            self.assertEqual([], search_terms.also_searched('2026-12', self.user))
        translate.assert_not_called()

    def test_the_route_answers_an_account_only(self):
        url = reverse('common:api_search_terms')
        self.assertNotEqual(200, self.client.post(url, '{"q": "arbre"}', content_type='application/json').status_code)
        self.client.force_login(self.user)
        with mock.patch(TRANSLATE, return_value={'ok': True, 'text': 'tree', 'cached': False}):
            said = self.client.post(url, '{"q": "arbre"}', content_type='application/json')
        self.assertEqual({'also': ['tree'], 'unanswered': False}, said.json())
        with mock.patch(TRANSLATE, return_value={'ok': False, 'error': 'down'}):
            said = self.client.post(url, '{"q": "arbre"}', content_type='application/json')
        self.assertEqual({'also': [], 'unanswered': True}, said.json())

    def test_a_served_list_applies_the_translations_it_is_sent(self):
        """The journal, the RAG and the files of the user : `also` in the address, the rule of the engine."""
        from wama.common.services.journal import _retenu
        from wama.common.services.user_files import find_user_files
        from wama.media_library.models import UserAsset
        app = mock.Mock(app='imager', statut_attr='')
        self.assertTrue(_retenu('Pine Tree', app, 'all', 'arbre', ['tree']))
        self.assertFalse(_retenu('Street', app, 'all', 'arbre', ['tree']))
        for name in ('Pine Tree', 'Street'):
            UserAsset.objects.create(user=self.user, name=name, asset_type='image', file=f'{name}.png')
        self.client.force_login(self.user)
        for params, expected in (({'q': 'arbre'}, []), ({'q': 'arbre', 'also': 'tree'}, ['Pine Tree']),
                                 ({'q': 'tree pine'}, ['Pine Tree'])):
            with self.subTest(params=params):
                said = self.client.get(reverse('media_library:api_list'), params).json()
                self.assertEqual(expected, [a['name'] for a in said['assets']])
        self.assertEqual(0, find_user_files(self.user, 'zzqq')['count'])
        from wama.common.memory.index import list_rag
        from wama.common.models import RagChunk
        for n, name in enumerate(('Pine Tree', 'Street')):
            RagChunk.objects.create(user=self.user, source_id=f'doc:{n}', source_ref=name, content='x')
        self.assertEqual([], list_rag(self.user, query='arbre'))
        self.assertEqual(['Pine Tree'],
                         [d['source_ref'] for d in list_rag(self.user, query='arbre', also=['tree'])])


class MenuSearchTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.member = User.objects.create_user('menu_member', password='x')
        cls.admin = User.objects.create_superuser('menu_admin', password='x')

    def test_the_menus_search_every_page_the_account_opens_and_no_other(self):
        from wama.common.services.navigation import domain_links, navigable_pages, searched_pages
        for user in (self.member, self.admin):
            with self.subTest(user=user.username):
                pages, listed = navigable_pages(user), searched_pages(user)
                expected = {p['url'] for p in pages} | {d['url'] for p in pages
                                                        for d in domain_links(p['key'], p['url'])}
                self.assertEqual(expected, {p['url'] for p in listed})
                self.assertEqual([], [p['label'] for p in listed if not re.match(r'fa[a-z-]* fa-', p['icon'] or '')],
                                 'an entry of a menu carries its icon')
                self.client.force_login(user)
                self.assertEqual(listed, self.client.get(reverse('common:api_pages')).json()['pages'])
        self.client.logout()
        self.assertNotEqual(200, self.client.get(reverse('common:api_pages')).status_code)

    def test_both_menus_of_the_header_carry_the_field(self):
        self.client.force_login(self.member)
        page = self.client.get(reverse('common:journal')).content.decode()
        self.assertEqual(2, page.count(f'data-wama-nav-search="{reverse("common:api_pages")}"'))
        self.assertEqual(['apps', 'account'], re.findall(r'data-nav-menu="(\w*)"', page))

    def test_an_answer_names_the_menu_that_really_shows_its_page(self):
        """Confronted to the menus as they are RENDERED : they apply `nav_hide` and what the user masked on their side."""
        from wama.common.services.navigation import NAV_MENUS, searched_pages
        from wama.common.services.subscriptions import definir
        definir(self.member, 'app', 'converter', False)
        for user in (self.member, self.admin):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                shown = self.client.get(reverse('common:journal')).context
                # A domain follows its app : the sandbox sub-menu lists its apps without unfolding their domains.
                apps = {entry['url'] for group in shown['nav_apps_grouped'] for entry in group['apps'] + group['links']}
                account = {p['url'] for section in shown['account_menu'] for p in section['pages']}
                listed = searched_pages(user)
                self.assertEqual(apps, {p['url'].split('?')[0] for p in listed if p['menu'] == 'apps' and not p['note']})
                self.assertEqual(account, {p['url'] for p in listed if p['menu'] == 'account'})
                self.assertEqual([], [p['label'] for p in listed if p['place'] != NAV_MENUS.get(p['menu'], '')])
                masked = [p['url'] for p in listed if p['note']]
                self.assertEqual([reverse('converter:index')] if user == self.member else [], masked)

    def test_the_open_menu_answers_first_unless_the_name_itself_is_elsewhere(self):
        ctx = _v8()
        ctx.eval("var document = {readyState: 'loading', addEventListener: function () {}};")
        ctx.eval((JS / 'wama-nav-search.js').read_text(encoding='utf-8'))
        ctx.eval("""
          var pages = [['Journal', 'account', ''], ['Journaliser', 'apps', ''], ['Partages', 'account', 'mon studio'],
                       ['Studio photo', 'apps', ''], ['Studio son', 'apps', ''], ['Notifications', '', 'studio']]
            .map(function (p) { return {label: p[0], menu: p[1], description: p[2], aliases: []}; });
          function asks(word, menu, list) {
            var s = WamaSearch.session({translate: false}); s.set(word);
            return WamaNavSearch.arrange(WamaNavSearch.found(list || pages, s), menu).map(function (g) {
              return [g.title].concat(g.hits.map(function (h) { return h.page.label; })); }); }""")

        def asks(word, menu, pages='pages'):
            return json.loads(ctx.eval(f"JSON.stringify(asks({json.dumps(word)}, '{menu}', {pages}))"))
        elsewhere = 'Ailleurs dans WAMA'
        self.assertEqual([['', 'Journaliser'], [elsewhere, 'Journal']], asks('journa', 'apps'))
        self.assertEqual([[elsewhere, 'Journal'], ['Dans ce menu', 'Journaliser']], asks('journal', 'apps'), 'the very name')
        self.assertEqual([[elsewhere, 'Studio photo', 'Studio son', 'Notifications'], ['Dans ce menu', 'Partages']],
                         asks('studio', 'account'), 'a name before a mere description')
        self.assertEqual([[elsewhere, 'Partages']], asks('partages', 'apps'))
        self.assertEqual([['', 'Partages']], asks('partages', 'account'), 'nothing elsewhere : no title')
        self.assertEqual([], asks('rien', 'apps'))
        # A list served by the code of before the relaunch names no menu : a single run, as it was.
        self.assertEqual([['', 'Journal', 'Journaliser']], asks(
            'journal', 'apps', "pages.map(function (p) { return {label: p.label, aliases: []}; })"))
        shares = "JSON.stringify(WamaNavSearch.shares([{hits: Array(%d)}, {hits: Array(%d)}]))"
        self.assertEqual([[8, 4], [3, 9], [10, 2]], [json.loads(ctx.eval(shares % n)) for n in ((20, 20), (3, 20), (20, 2))])

    def test_the_menu_script_parses(self):
        _v8().eval('(function(){' + (JS / 'wama-nav-search.js').read_text(encoding='utf-8') + '\n})')


class QuickPreviewTest(SimpleTestCase):

    def test_the_reader_of_an_object_is_chosen_by_its_file_not_by_its_title(self):
        """Fabien, 2026-12-31 : « Renard - TRELLIS.2 » opened nothing, its title was read as a format named « 2 »."""
        brick = (JS / 'media-preview.js').read_text(encoding='utf-8')
        ctx = _v8()
        ctx.eval(re.search(r'function _formatOf\(data\) \{.*?\n    \}', brick, re.S).group(0))
        for name, url, expected in (('Renard - TRELLIS.2', '/media/a/fox_35.glb', 'glb'), ('maison v1.3', '/m/b.obj?x=1', 'obj'),
                                    ('scan.stl', '/api/item/3/', 'stl'), ('sans rien', '/api/item/3/', '')):
            with self.subTest(name=name):
                self.assertEqual(expected, ctx.eval(f'_formatOf({{name: {name!r}, url: {url!r}}})'))

    def test_a_card_offers_to_play_turn_or_read_and_an_image_needs_nothing(self):
        """Fabien, 2026-12-29 : the quick preview IN the card. The page builds its cards from the common brick,
        and holds no player of its own."""
        script = (BASE / 'wama/media_library/static/media_library/js/media-library.js').read_text(encoding='utf-8')
        self.assertEqual(1, script.count('quickPreview('), 'one place dresses a tile')
        self.assertGreaterEqual(script.count('dressMedia('), 3, 'my media and the results of a bank call it')
        self.assertNotIn('<audio', script)
        self.assertNotIn('<video', script)
        brick = (JS / 'media-preview.js').read_text(encoding='utf-8')
        table = re.search(r'const QUICK = \[(.*?)\];', brick, re.S).group(1)
        ctx = _v8()
        ctx.eval(f'var QUICK = [{table}];')
        offered = lambda mime: ctx.eval(f'QUICK.some(function (k) {{ return k[0].test({mime!r}); }})')  # noqa: E731
        for mime, expected in (('audio/wav', True), ('video/mp4', True), ('model/gltf-binary', True),
                               ('text/plain', True), ('application/pdf', True), ('image/png', False), ('', False)):
            with self.subTest(mime=mime):
                self.assertIs(expected, offered(mime))
