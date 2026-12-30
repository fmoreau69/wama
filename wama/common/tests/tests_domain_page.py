"""Les DOMAINES d'une page — onglets, bascule, barre de progression par domaine (2026-11-01).

Étape ② de l'alignement des domaines (`ROUTE §11 #42`, plan accepté par Fabien : « le domaine
n'est qu'un niveau de structure qui contient des sous-structures »). Mesuré avant : à partir de
deux domaines, l'imager et l'enhancer rebranchaient la page à la main, chacun à sa façon —
onglets Bootstrap et script de bascule à l'imager, `WamaModes` et un `switchDomain` en ligne à
l'enhancer ; la barre de progression du second domaine recopiée en HTML (sans ETA, sans marque de
brique), démarrée par un `init` écrit dans le JS de l'app ; huit pages posaient l'adresse de leur
barre à la main (`WAMA_GLOBAL_PROGRESS_URL`).

Ce que ce fichier tient :
  • la barre lit son adresse et sa clé de la déclaration (`queue_context`), par la règle de la file ;
  • la pièce rend une barre par domaine, qui démarre seule ;
  • la page d'un domaine est montrée par une pièce (`_domain_tabs.html`, `WamaModes` : volets de
    file, réglages du volet) ; depuis le 2026-11-12 le domaine se choisit AU-DESSUS de la page —
    le socle le lit de l'adresse, le retient par compte, et le titre est le sélecteur
    (`navigation.page_domain`, `_page_domain.html`) : plus de seconde ligne d'onglets ;
  • aucune page d'app ni aucun script d'app ne refait l'une ou l'autre à côté.
V8 vient de `py_mini_racer` (AGENTS.md §JS) : les tests qui l'exécutent sautent sans lui.
"""
import importlib.util
import json
import re
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from wama.common import app_registry
from wama.common.services.mecanismes_scan import code_only
from wama.common.templatetags.wama_actions import queue_context
from wama.common.utils.volet import direct_bricks
from wama.common.tests.tests_cap_from_js import FAKE_DOM
from wama.common.tests.tests_poller_js import HARNESS
from wama.common.utils.app_modes import get_domains

HAS_V8 = importlib.util.find_spec('py_mini_racer') is not None
ROOT = Path(settings.BASE_DIR)
JS = ROOT / 'wama' / 'common' / 'static' / 'common' / 'js'
REAL_APPS = sorted(a for a, s in app_registry.APP_CATALOG.items() if not s.get('sandbox'))
MULTI = [a for a in REAL_APPS if len(get_domains(a)) > 1]


def _page(app):
    path = ROOT / 'wama' / app / 'templates' / app / 'index.html'
    return code_only(f'wama/{app}/index.html', path.read_text(encoding='utf-8'))


class ProgressIsReadFromTheDeclarationTest(SimpleTestCase):
    """L'adresse et la clé de la barre d'un domaine — la règle de la file (`queue_context`)."""

    def test_domains_that_share_their_routes_read_one_answer_by_their_key(self):
        for domain in ('image', 'video'):
            ctx = queue_context('imager', domain)
            self.assertEqual(reverse('imager:global_progress'), ctx['progress_url'])
            self.assertEqual(domain, ctx['progress_key'])

    def test_a_domain_with_its_own_routes_reads_its_own_progress(self):
        audio = queue_context('enhancer', 'audio')
        self.assertEqual(reverse('enhancer:audio_global_progress'), audio['progress_url'])
        self.assertEqual('', audio['progress_key'])
        media = queue_context('enhancer', 'image_video')
        self.assertEqual(reverse('enhancer:global_progress'), media['progress_url'])
        self.assertEqual('', media['progress_key'], 'the media queue has the routes to itself')

    def test_every_app_reads_the_route_it_serves(self):
        from wama.common.manifests.codegen.urls_gen import served_route
        for app in REAL_APPS:
            with self.subTest(app=app):
                self.assertEqual(reverse(f"{app}:{served_route(app, 'global_progress')}"),
                                 queue_context(app)['progress_url'])


class ProgressPieceRenderTest(SimpleTestCase):

    def test_a_domain_bar_carries_its_address_its_domain_and_its_queue(self):
        html = render_to_string('common/_global_progress.html',
                                {'app': 'imager', 'domain': 'video', 'queue_id': 'vq'})
        self.assertIn(f'data-progress-url="{reverse("imager:global_progress")}"', html)
        self.assertIn('data-progress-key="video"', html)
        self.assertIn('data-progress-queue="vq"', html)
        self.assertIn('data-wama-brick-domain="video"', html)
        for part in ('globalStatus', 'globalProgressStats', 'globalProgressPct',
                     'globalProgressBar', 'globalEta'):
            self.assertIn(f'id="{part}-video"', html, 'two bars on a page, two sets of ids')
        for cls in ('wama-gp-bar', 'wama-gp-stats', 'wama-gp-pct', 'wama-gp-eta'):
            self.assertIn(cls, html)

    def test_a_single_domain_bar_keeps_the_standard_ids(self):
        html = render_to_string('common/_global_progress.html', {'app': 'reader'})
        self.assertIn('id="globalProgressBar"', html)
        self.assertIn(f'data-progress-url="{reverse("reader:global_progress")}"', html)
        self.assertNotIn('data-progress-key', html)

    def test_without_the_app_the_bar_waits_for_the_page_address(self):
        """La forme d'avant (jumelles non régénérées) : aucune adresse portée."""
        html = render_to_string('common/_global_progress.html', {})
        self.assertIn('id="globalProgressBar"', html)
        self.assertNotIn('data-progress-url', html)


class EveryPageIsThePiecesTest(SimpleTestCase):
    """Aucune page d'app, aucun script d'app ne refait la bascule ni la barre à côté des pièces."""

    def test_every_app_page_mounts_the_bar_with_its_app(self):
        for app in REAL_APPS:
            with self.subTest(app=app):
                code = _page(app)
                bars = re.findall(r"include 'common/_global_progress\.html'([^%]*)%", code)
                self.assertTrue(bars, 'no progress bar')
                for bar in bars:
                    self.assertIn(f"app='{app}'", bar)
                self.assertNotIn('WAMA_GLOBAL_PROGRESS_URL', code)
                self.assertNotIn('wama-progress-track', code, 'a progress bar written by hand')

    def test_a_page_with_several_domains_has_one_bar_one_pane_and_settings_per_domain(self):
        self.assertEqual(['anonymizer', 'enhancer', 'imager'], MULTI)   # document : 2026-11-02
        for app in MULTI:
            with self.subTest(app=app):
                code = _page(app)
                self.assertIn(f"include 'common/_domain_tabs.html' with app='{app}'", code)
                self.assertNotIn('data-bs-toggle="tab"', code, 'domain tabs written by hand')
                for domain in get_domains(app):
                    d = domain['id']
                    self.assertRegex(code, rf"_global_progress\.html' with app='{app}' domain='{d}' "
                                           rf"queue_id='[\w-]+'")
                    self.assertRegex(code, rf'class="tab-pane[^"]*"[^>]*data-domain="{d}"')
                    self.assertIn(f'data-domain-settings="{d}"', code)

    def test_no_app_page_rewrites_its_title_its_icon_or_its_subtitle(self):
        """2026-11-14 : dix pages réécrivaient leur titre à la main, plus long que le libellé
        déclaré (« Media Anonymizer », « AI Image & Video Generation ») — le socle lit la
        déclaration (`APP_CATALOG` : libellé, icône, description), le générateur ne l'écrit plus."""
        found = []
        for app in REAL_APPS:
            for page in sorted((ROOT / 'wama' / app / 'templates' / app).glob('*.html')):
                code = code_only(page.as_posix(), page.read_text(encoding='utf-8'))
                found += [f'{app}/{page.name} : {block}'
                          for block in ('app_title', 'app_icon', 'app_description')
                          if f'block {block} ' in code]
        self.assertEqual([], found)
        generator = (ROOT / 'wama' / 'common' / 'manifests' / 'codegen'
                     / 'templates_gen.py').read_text(encoding='utf-8')
        self.assertNotIn('block app_title', generator)

    def test_no_app_script_starts_a_bar_or_switches_the_domains(self):
        found = []
        for app in REAL_APPS:
            for script in sorted((ROOT / 'wama' / app / 'static').rglob('*.js')):
                rel = script.relative_to(ROOT).as_posix()
                code = code_only(rel, script.read_text(encoding='utf-8', errors='ignore'))
                for written in ('WamaGlobalProgress.init', 'bootstrap.Tab', "'shown.bs.tab'",
                                'data-domain-settings'):
                    if written in code:
                        found.append(f'{rel} : {written}')
        self.assertEqual([], found, '\n'.join(found))

    def test_the_generator_writes_the_same_line(self):
        source = (ROOT / 'wama' / 'common' / 'manifests' / 'codegen'
                  / 'templates_gen.py').read_text(encoding='utf-8')
        self.assertIn("include 'common/_global_progress.html' with app='{app}'", source)
        self.assertNotIn('window.WAMA_GLOBAL_PROGRESS_URL =', source)


class TheNightlyGesturesSweepEveryDomainTest(SimpleTestCase):
    """The gestures of the night measure EVERY domain of a page, each opened by its address
    (`ui_smoke.discoverable_pages`, `?domain=`) — not the one the test account remembered from the
    scenario before (2026-11-17, « on balaye les apps, on balaye les domaines »)."""

    def test_every_domain_of_every_app_is_a_page_of_its_own(self):
        from wama.common.services.ui_smoke import discoverable_apps, discoverable_pages
        pages = discoverable_pages()
        keys = [key for _app, _path, key in pages]
        self.assertEqual(len(keys), len(set(keys)), 'two pages share a scenario prefix')
        several = 0
        for app, path in discoverable_apps():
            domains = [d['id'] for d in get_domains(app)]
            mine = [(p, k) for a, p, k in pages if a == app]
            with self.subTest(app=app):
                if len(domains) < 2:
                    self.assertEqual([(path, app)], mine)
                    continue
                several += 1
                self.assertEqual([f'{path}?domain={d}' for d in domains], [p for p, _k in mine])
                # Every domain prefixes its ids, the first one included (ROUTE §10.6 4.5 D4).
                self.assertEqual([f'{app}.{d}' for d in domains], [k for _p, k in mine])
        self.assertGreater(several, 0, 'no app of the park has several domains')

    def test_a_scenario_is_registered_for_every_domain_page(self):
        from wama.common.services import nightly_tests
        from wama.common.services.ui_smoke import discoverable_pages
        nightly_tests.load_scenarios()
        ids = {s.id for s in nightly_tests.REGISTRY}
        for _app, _path, key in discoverable_pages():
            with self.subTest(page=key):
                self.assertIn(f'{key}.ui', ids)

    def test_a_scenario_measures_the_element_of_its_page_domain(self):
        """The runner reads the domain a scenario's id names (`nightly_tests.scenario_domain`), and
        the instruments measure THAT domain's element (`ui_smoke._element_surface`) — the audio page
        of the enhancer counted image elements before (2026-11-17, a false green)."""
        from wama.common.services import nightly_tests
        from wama.common.services.ui_smoke import _element_surface, discoverable_pages
        from wama.common.utils.app_modes import domain_surface
        seen = 0
        for app, _path, key in discoverable_pages():
            sc = nightly_tests.Scenario(id=f'{key}.ui', app=app, stage='ui', description='',
                                        run=lambda ctx: (True, ''))
            domain = nightly_tests.scenario_domain(sc)
            with self.subTest(page=key):
                # Every domain page names its domain, the first one included (2026-12-15).
                self.assertEqual(key[len(app) + 1:] if key != app else '', domain)
                nightly_tests.current_page_domain = domain
                try:
                    self.assertEqual(domain_surface(app, domain) if domain else app,
                                     _element_surface(app))
                finally:
                    nightly_tests.current_page_domain = ''
            seen += bool(domain)
        self.assertGreater(seen, 0)
        # The runner sets it for the run, the FIRST domain included, and leaves nothing behind.
        for domain in [d['id'] for d in get_domains('enhancer')]:
            sc = nightly_tests.Scenario(id=f'enhancer.{domain}.x', app='enhancer', stage='ui',
                                        description='', run=lambda ctx, d=domain: (
                                            nightly_tests.current_page_domain == d, 'domain'))
            with self.subTest(domain=domain):
                self.assertTrue(nightly_tests.run_one(sc, {}).ok)
                self.assertEqual('', nightly_tests.current_page_domain)

    def test_the_history_of_a_renamed_scenario_follows_it(self):
        """The page of the FIRST domain was `<app>.<geste>` until 2026-12-15 (D4) : its verdicts,
        written under that id, follow it (`nightly_tests.former_scenario_id`) — the most recent of
        both wins ; no other id has a former one."""
        import tempfile

        from wama.common.services import nightly_tests
        from wama.common.services.ui_smoke import discoverable_pages
        nightly_tests.load_scenarios()
        by_id = {s.id: s for s in nightly_tests.REGISTRY}
        renamed = 0
        for app, _path, key in discoverable_pages():
            first = (get_domains(app) or [{}])[0].get('id')
            sc = by_id.get(f'{key}.ui')
            with self.subTest(page=key):
                self.assertIsNotNone(sc)
                expected = f'{app}.ui' if key == f'{app}.{first}' else ''
                self.assertEqual(expected, nightly_tests.former_scenario_id(sc))
                renamed += bool(expected)
        self.assertGreater(renamed, 0)
        for sc in nightly_tests.REGISTRY:
            former = nightly_tests.former_scenario_id(sc)
            with self.subTest(scenario=sc.id):
                self.assertNotIn(former, by_id, 'a former id is still a registered one')

        sc = next(s for s in nightly_tests.REGISTRY
                  if s.enabled and nightly_tests.former_scenario_id(s))
        former = nightly_tests.former_scenario_id(sc)

        def line(*reports):
            with tempfile.TemporaryDirectory() as folder:
                for i, (stamp, sid, ok) in enumerate(reports):
                    (Path(folder) / f'nightly_{i}.json').write_text(json.dumps({
                        'generated_at': stamp, 'results': [{'scenario_id': sid, 'ok': ok}]}),
                        encoding='utf-8')
                grid = nightly_tests._compute_functional_grid(Path(folder))
            return next(row for row in grid[sc.app]['scenarios'] if row['id'] == sc.id)

        old = line(('2026-12-01T00:00', former, False))
        self.assertFalse(old['never_run'])
        self.assertFalse(old['ok'])
        self.assertTrue(line(('2026-12-01T00:00', former, False),
                             ('2026-12-16T00:00', sc.id, True))['ok'])
        self.assertFalse(line(('2026-12-20T00:00', former, False),
                              ('2026-12-16T00:00', sc.id, True))['ok'])
        self.assertTrue(line(('2026-12-01T00:00', 'another.id', False))['never_run'])

    def test_a_file_made_to_arrive_is_one_the_page_domain_takes(self):
        """« Envoyer vers… » and a pasted URL make a file ARRIVE : on a domain page, its witness is
        of a nature THAT domain accepts (`ui_smoke._page_domain_extensions`) — an image sent from
        the audio page created an image element, and the page saw none (2026-11-18)."""
        from wama.common.app_registry import APP_CATALOG, category_of_path
        from wama.common.services import nightly_tests
        from wama.common.services.ui_smoke import _page_domain_extensions, discoverable_pages
        from wama.common.utils.app_modes import accepts, sent_file_domain
        seen = 0
        for app, _path, key in discoverable_pages():
            exts = list((APP_CATALOG.get(app) or {}).get('input_extensions') or ())
            domain = nightly_tests.scenario_domain(nightly_tests.Scenario(
                id=f'{key}.x', app=app, stage='ui', description='', run=lambda ctx: (True, '')))
            nightly_tests.current_page_domain = domain
            try:
                kept = _page_domain_extensions(app, exts)
                outside = _page_domain_extensions(app, exts, outside_card=True)
            finally:
                nightly_tests.current_page_domain = ''
            with self.subTest(page=key):
                if not domain:
                    self.assertEqual(exts, kept)
                    continue
                self.assertTrue(set(kept) <= set(exts))
                self.assertTrue(all(category_of_path(f"x.{e.lstrip('.')}") in accepts(app, domain)
                                    for e in kept), kept)
                # Outside the card, the SERVER's rule (`sent_file_domain`, the domain the import
                # answers) : every extension that lands here, and only those.
                self.assertEqual([e for e in exts
                                  if sent_file_domain(app, f"x.{e.lstrip('.')}") == domain], outside)
                seen += len(kept) < len(exts)
        self.assertGreater(seen, 0, 'a domain page keeps only part of its app extensions')

    def test_a_lot_mounted_on_a_domain_page_is_of_that_domain(self):
        """The sources of a lot mounted on a domain page (`ui_smoke._lot_source_extension`) are of a
        nature THAT domain takes, chosen by the witness rule in the app's declared order ; a domain
        that takes no file (a typed entry) follows the app's rule. Until 2026-12-15 the first
        domain's page followed the app's rule : the image page of the enhancer mounted a `.wav` lot."""
        from wama.common.services.ui_smoke import (_lot_source_extension, WITNESS_WRITERS,
                                                   discoverable_pages)
        from wama.common.utils.app_modes import domain_nature
        from wama.common.app_registry import APP_CATALOG
        measured = 0
        for app, _path, key in discoverable_pages():
            if key == app:
                continue
            domain = key[len(app) + 1:]
            declared = [e if e.startswith('.') else f'.{e}'
                        for e in (APP_CATALOG.get(app) or {}).get('input_extensions') or ()]
            taken = [e for e in declared if domain_nature(app, domain, f'x{e}')]
            ext = _lot_source_extension(app, domain)
            with self.subTest(page=key):
                self.assertIn(ext, WITNESS_WRITERS)
                if taken and any(e in WITNESS_WRITERS for e in taken):
                    self.assertEqual(next(e for e in taken if e in WITNESS_WRITERS), ext)
                    measured += 1
                elif not taken:
                    self.assertEqual(_lot_source_extension(app, ''), ext)
        self.assertGreater(measured, 0)

    def test_two_pages_never_share_a_capture(self):
        """The `.ui` scenario of each page names its capture and reference by the PAGE
        (`check_app_page(page=…)`) : the pages of two domains, the calendar and the journal, wrote
        the same `<app>.png` and compared to one reference until 2026-12-15."""
        from unittest import mock

        from wama.common.services import nightly_tests, ui_smoke
        nightly_tests.load_scenarios()
        # The scenarios `register_ui_scenarios` writes : one per page, and the transverse pages of
        # « Mon espace » (the other `.ui` scenarios are not page captures and are never run here).
        page_ids = {f'{key}.ui' for _a, _p, key in ui_smoke.discoverable_pages()}
        page_ids |= {'common.calendar.ui', 'common.journal.ui'}
        shots = {}
        with mock.patch.object(ui_smoke, 'check_app_page',
                               lambda app, path, selector=None, page='': (True, page or app)):
            for sc in nightly_tests.REGISTRY:
                if sc.id in page_ids:
                    shots[sc.id] = sc.run({})[1]
        self.assertEqual(page_ids, set(shots))
        self.assertGreater(len(shots), 10)
        self.assertEqual(len(shots), len(set(shots.values())),
                         sorted(s for s in shots.values() if list(shots.values()).count(s) > 1))
        for sid, shot in shots.items():
            with self.subTest(scenario=sid):
                self.assertEqual(sid[:-len('.ui')], shot, 'the capture is named by its page')

    def test_the_instruments_read_cards_in_the_shown_pane(self):
        """A page with several domains carries every domain's pane, the hidden ones included: an
        instrument that reads cards, batches, the entry card or the queue from the whole document
        measures a pane the page does not show (2026-11-18 : the audio page of the enhancer saw the
        image batches, mounted nothing and found no visible ⧉). Each such read goes through the
        shown pane (`ui_smoke.PAGE_ROOT_JS`, `_page_scope`)."""
        from wama.common.services import ui_smoke
        whole_page = re.compile(
            r"document\.querySelector(?:All)?\(['\"](?:\.wama-card(?!-menu|-organiser)|\[data-id\]|"
            r"\.batch-group\[data-batch-id|\[data-wama-dnd\]|\[data-wama-nic\]|\[data-wama-depot|"
            r"button\[title\$=\"URL\"\]|\.wama-port-pane|"
            r"input\[type=file\]\[webkitdirectory\])"
            # The same read from Python : the entry card's field, unscoped (inline or on its line).
            r"|(?:query_selector\(|^\s*)f?['\"]\[data-wama-nic\] input")
        root = Path(ui_smoke.__file__).parent
        found = []
        for path in sorted(root.glob('ui_smoke*.py')):
            for n, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                # A read that WANTS every pane says so (the second queue of `queue_search`).
                if whole_page.search(line) and '/* every pane */' not in line:
                    found.append(f'{path.name}:{n}')
        self.assertEqual([], found)
        self.assertIn(".tab-pane[data-domain].active", ui_smoke.PAGE_ROOT_JS)
        # The shown pane is written INLINE in module-level snippets (strings that cannot all be
        # concatenated) : each copy is exactly `PAGE_ROOT_JS`, so none can drift on its own.
        drifted = []
        for path in sorted(root.glob('ui_smoke*.py')):
            for n, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                if ("document.querySelector('.tab-pane[data-domain]" in line
                        and ui_smoke.PAGE_ROOT_JS not in line):
                    drifted.append(f'{path.name}:{n}')
        self.assertEqual([], drifted)
        # « Ajouter » of a batch bar is read by ONE rule (`_batch_create_button`) : the bare id is
        # the first domain's bar, hidden on another domain's page (2026-11-18, URL import).
        bare = [f'{p.name}:{n}' for p in sorted(root.glob('ui_smoke*.py'))
                for n, line in enumerate(p.read_text(encoding='utf-8').splitlines(), 1)
                if "'#batchCreateOnlyBtn'" in line]
        self.assertEqual(1, len(bare), bare)

    def test_the_page_of_a_domain_is_the_page_asked_for(self):
        """The arrival check compares the PATH: the page of a domain is asked with its query."""
        from wama.common.services.ui_smoke import _verdict_d_arrivee
        self.assertIsNone(_verdict_d_arrivee('http://x/enh/?domain=audio', '', 200, '/enh/?domain=audio'))


class TheServedPageCarriesTheDomainsTest(TestCase):
    """Sur la page SERVIE : un hôte d'onglets, une barre par domaine, chacune son adresse."""

    def _get(self, app):
        from wama.common.tests.tests_endpoints import EveryEndpointAnswersTest
        self.client.force_login(EveryEndpointAnswersTest._account_for(self, app))
        r = self.client.get(reverse(f'{app}:index'))
        self.assertEqual(200, r.status_code)
        return r.content.decode(errors='replace')

    def test_each_domain_of_a_page_has_its_bar(self):
        for app in MULTI:
            with self.subTest(app=app):
                html = self._get(app)
                self.assertIn(f'data-wama-domain-tabs="{app}"', html)
                for domain in get_domains(app):
                    ctx = queue_context(app, domain['id'])
                    self.assertRegex(html, rf'id="globalStatus-{domain["id"]}"[^>]*'
                                           rf'data-progress-url="{re.escape(ctx["progress_url"])}"')

    def test_a_single_domain_page_has_one_bar_with_its_address(self):
        for app in sorted(set(REAL_APPS) - set(MULTI)):
            with self.subTest(app=app):
                html = self._get(app)
                self.assertEqual(1, html.count('data-wama-brick="global_progress"'))
                self.assertIn(f'data-progress-url="{queue_context(app)["progress_url"]}"', html)
                self.assertNotIn('data-wama-domain-tabs', html)
                self.assertNotIn('data-wama-page-domain', html, 'nothing to choose: no selector')

    def test_the_title_of_a_page_is_the_label_of_its_app(self):
        for app in REAL_APPS:
            with self.subTest(app=app):
                html = self._get(app)
                spec = app_registry.APP_CATALOG[app]
                heading = re.search(r'<h1 class="display-4 mb-3">(.*?)</h1>', html, re.S).group(1)
                self.assertIn(spec['label'], heading)
                self.assertIn(f'class="{spec["icon"]}"', heading)
                self.assertNotIn('data-wama-page-domain', heading, 'the title stays short')

    def test_the_title_of_a_page_with_several_domains_is_their_selector(self):
        """Un LIEN par domaine SOUS le titre (2026-11-14 : un clic, titre court — le menu du
        12/11 en demandait deux), celui de la page marqué — et le premier déclaré tant que le
        compte n'a rien choisi."""
        for app in MULTI:
            with self.subTest(app=app):
                html = self._get(app)
                self.assertNotIn('wama-page-domain-toggle', html, 'one click: links, not a menu')
                domains = get_domains(app)
                self.assertIn(f'data-wama-page-domain="{domains[0]["id"]}" data-app="{app}"', html)
                index = reverse(f'{app}:index')
                for domain in domains:
                    self.assertIn(f'href="{index}?domain={domain["id"]}"', html)
                    self.assertIn(f'data-domain-count="{domain["id"]}"', html)
                self.assertRegex(html, rf'href="{re.escape(index)}\?domain={domains[0]["id"]}" '
                                       r'aria-current="page"')
                for other in domains[1:]:
                    self.assertNotRegex(html, rf'href="{re.escape(index)}\?domain={other["id"]}" '
                                              r'aria-current="page"')

    def test_the_page_and_its_about_tab_say_what_the_domain_does(self):
        """Sous-titre et À propos PAR domaine : la phrase que le domaine déclare, et l'À propos du
        domaine de la page (celui que le compte a retenu), pas de l'app entière."""
        from wama.common.tests.tests_endpoints import EveryEndpointAnswersTest
        for app in MULTI:
            with self.subTest(app=app):
                account = EveryEndpointAnswersTest._account_for(self, app)
                self.client.force_login(account)
                second = get_domains(app)[1]
                page = self.client.get(reverse(f'{app}:index'), {'domain': second['id']})
                html = page.content.decode(errors='replace')
                self.assertIn('data-wama-page-domain-what', html)
                self.assertIn(second['description'].replace("'", '&#x27;'), html)
                about = self.client.get(reverse('common:app_about', args=[app]))
                self.assertEqual(200, about.status_code)
                self.assertIn(f'data-about-domain="{second["id"]}"',
                              about.content.decode(errors='replace'))

    def test_the_applications_menu_offers_the_domains_of_an_app_with_several(self):
        """« Arriver directement au bon domaine » : les liens du titre, dans le menu Applications."""
        from wama.common.services.navigation import domain_links
        app = MULTI[0]
        html = self._get(app)
        index = reverse(f'{app}:index')
        self.assertIn(f'id="navDomains-{app}"', html)
        for link in domain_links(app, index):
            self.assertIn(f'href="{link["url"]}" data-nav-domain="{link["id"]}"', html)
        # Contre-épreuve : une app d'un seul domaine garde son entrée simple.
        single = sorted(set(REAL_APPS) - set(MULTI))[0]
        self.assertEqual([], domain_links(single, reverse(f'{single}:index')))
        self.assertNotIn(f'id="navDomains-{single}"', html)

    def test_the_address_names_the_domain_and_the_account_keeps_it(self):
        from wama.common.models import UserAppSetting
        from wama.common.tests.tests_endpoints import EveryEndpointAnswersTest
        app = MULTI[0]
        account = EveryEndpointAnswersTest._account_for(self, app)
        self.client.force_login(account)
        index, (first, second) = reverse(f'{app}:index'), [d['id'] for d in get_domains(app)][:2]
        named = self.client.get(index, {'domain': second}).content.decode(errors='replace')
        self.assertIn(f'data-wama-page-domain="{second}"', named)
        self.assertEqual(second, UserAppSetting.objects.get(user=account, app=app, name='domain').value)
        # Sans rien dans l'adresse, la page s'ouvre sur le domaine RETENU par le compte.
        again = self.client.get(index).content.decode(errors='replace')
        self.assertIn(f'data-wama-page-domain="{second}"', again)
        # Contre-épreuve : un domaine que l'app ne déclare pas est ignoré, et rien n'est écrit.
        unknown = self.client.get(index, {'domain': 'no-such'}).content.decode(errors='replace')
        self.assertIn(f'data-wama-page-domain="{second}"', unknown)
        self.assertEqual(second, UserAppSetting.objects.get(user=account, app=app, name='domain').value)
        self.assertNotEqual(first, second)

    def test_every_app_page_has_direct_first_and_opens_on_its_queue(self):
        """« Direct » en PREMIER onglet de toute app (décisions de Fabien des 25 et 28/11), sa brique
        de page servie ; mais la page s'ouvre sur la FILE tant que Direct n'est pas prête (Fabien,
        2026-12-13)."""
        for app in sorted(REAL_APPS):
            with self.subTest(app=app):
                html = self._get(app)
                tabs = re.findall(r'id="(\w+)-tab"', html[html.index('id="appTabs"'):])
                self.assertEqual('direct', tabs[0])
                self.assertRegex(html, r'class="nav-link active" id="queue-tab"')
                self.assertRegex(html, r'class="tab-pane fade show active" id="queue-pane"')
                self.assertNotRegex(html, r'class="nav-link active" id="direct-tab"')
                self.assertIn('common/js/wama-direct.js', html)
                # Ce que Direct reçoit vient de la DÉCLARATION (`volet.DIRECT_BRICKS`), une case par brique.
                for brick in direct_bricks():
                    self.assertIn(f'data-direct-slot="{brick}"', html)

    def test_direct_receives_only_centre_bricks_of_the_registry(self):
        """Une clé inconnue du registre, ou une section du volet (sans marque à suivre), n'a pas de
        case : seules les briques du CENTRE se prêtent à Direct."""
        from unittest import mock
        from wama.common.utils import volet
        self.assertEqual(['entry_card'], direct_bricks())
        with mock.patch.object(volet, 'DIRECT_BRICKS', ('entry_card', 'no_such_brick', 'item_preview')):
            self.assertEqual(['entry_card'], volet.direct_bricks())

    def test_the_account_or_the_address_names_the_tab_a_page_opens_on(self):
        """L'onglet d'arrivée : l'adresse (`?tab=`), sinon le réglage du compte, sinon la file
        (`LANDING_TAB_DEFAULT`, 2026-12-13) — la règle du domaine, sans retenir l'adresse."""
        from wama.common.services.navigation import landing_tab, set_landing_tab
        from wama.common.tests.tests_endpoints import EveryEndpointAnswersTest
        app = sorted(REAL_APPS)[0]
        account = EveryEndpointAnswersTest._account_for(self, app)
        self.client.force_login(account)
        index = reverse(f'{app}:index')
        nothing = type('R', (), {'GET': {}, 'user': type('U', (), {'is_authenticated': False})()})()
        self.assertEqual('queue', landing_tab(nothing), 'no setting, no address : the queue')
        self.assertTrue(set_landing_tab(account, 'direct'))
        direct = self.client.get(index).content.decode(errors='replace')
        self.assertRegex(direct, r'class="nav-link active" id="direct-tab"')
        self.assertRegex(direct, r'class="tab-pane fade show active" id="direct-pane"')
        named = self.client.get(index, {'tab': 'queue'}).content.decode(errors='replace')
        self.assertRegex(named, r'class="nav-link active" id="queue-tab"')
        self.assertRegex(self.client.get(index).content.decode(errors='replace'),
                         r'class="nav-link active" id="direct-tab"', 'the address is not kept')
        # Contre-épreuve : un onglet inconnu n'est ni écrit ni suivi.
        self.assertFalse(set_landing_tab(account, 'nowhere'))
        request = type('R', (), {'GET': {'tab': 'nowhere'}, 'user': account})()
        self.assertEqual('direct', landing_tab(request))

    def test_the_arrival_of_a_file_tells_the_server_which_domain_received_it(self):
        """« Envoyer vers » retenait le domaine dans le navigateur ; il le dit au serveur."""
        from wama.common.models import UserAppSetting
        from wama.common.tests.tests_endpoints import EveryEndpointAnswersTest
        app = MULTI[0]
        account = EveryEndpointAnswersTest._account_for(self, app)
        self.client.force_login(account)
        second = get_domains(app)[1]['id']
        route = reverse('common:api_page_domain')
        self.assertEqual(200, self.client.post(route, {'app': app, 'domain': second}).status_code)
        self.assertEqual(second, UserAppSetting.objects.get(user=account, app=app, name='domain').value)
        for refused in ({'app': app, 'domain': 'no-such'}, {'app': 'no-such', 'domain': second}, {}):
            with self.subTest(refused=refused):
                self.assertEqual(400, self.client.post(route, refused).status_code)
        self.assertEqual(1, UserAppSetting.objects.filter(user=account, name='domain').count())
        self.assertIn("'/common/api/page-domain/'", (JS / 'wama-app-base.js').read_text(encoding='utf-8'))


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class DomainSwitchTest(SimpleTestCase):
    """`WamaModes.showDomain` / `domainTabs` (wama-modes.js), exécutés en V8 sur une page factice."""

    PAGE = """
    function el(attrs) { return Object.assign({classList: classList(), style: {}, dataset: {}}, attrs); }
    var panes = [el({dataset: {domain: 'image'}}), el({dataset: {domain: 'video'}})];
    panes[0].classList.add('active'); panes[0].classList.add('show');
    var sets = [el({dataset: {domainSettings: 'image'}}), el({dataset: {domainSettings: 'video'}})];
    var badge = el({textContent: ''});
    var events = [], listeners = {}, chosen = null;
    var queueBadge = el({textContent: '12'});
    function CustomEvent(t, o) { this.type = t; this.detail = (o || {}).detail; }
    document.addEventListener = function (t, f) { (listeners[t] = listeners[t] || []).push(f); };
    document.dispatchEvent = function (e) { events.push(e.type);
        (listeners[e.type] || []).forEach(function (f) { f(e); }); };
    document.querySelectorAll = function (sel) {
        if (sel === '.tab-pane[data-domain]') return panes;
        if (sel === '[data-domain-settings]') return sets;
        if (sel === '[data-domain-count="video"]') return [badge];
        if (sel === '#queueCount') return [queueBadge];
        return []; };
    // Ce que le SOCLE rend dans le titre : le domaine choisi par le serveur (ou rien).
    document.querySelector = function (sel) {
        return sel === '[data-wama-page-domain]' ? chosen : null; };
    var host = {dataset: {wamaDomainTabs: 'imager'}, innerHTML: '',
                querySelectorAll: function () { return []; },
                querySelector: function (s) { return s.indexOf('data-domain-count') >= 0 ? badge : null; },
                addEventListener: function () {}};
    var SCHEMA = {domains: [{id: 'image', label: 'Image', modes: []},
                            {id: 'video', label: 'Vidéo', modes: []}]};
    function fetch() { return Promise.resolve({json: function () { return SCHEMA; }}); }
    """

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM + self.PAGE)
        self.v8.eval((JS / 'wama-app-base.js').read_text(encoding='utf-8'))
        self.v8.eval('var WamaApp = window.WamaApp;')   # `window` est l'objet global d'une page
        self.v8.eval((JS / 'wama-modes.js').read_text(encoding='utf-8'))

    def _js(self, expr):
        return json.loads(self.v8.eval(f'JSON.stringify({expr})'))

    STATE = ('[panes[0].classList.contains("active"), panes[1].classList.contains("active"),'
             ' sets[0].style.display, sets[1].style.display]')

    def test_showing_a_domain_shows_its_panes_and_its_settings_only(self):
        self.v8.eval("window.WamaModes.showDomain('video');")
        self.assertEqual([False, True, 'none', ''], self._js(self.STATE))

    def test_the_page_shows_the_domain_the_base_chose_without_any_tab(self):
        """2026-11-12 : le serveur choisit (adresse, sinon compte) ; la page montre, et compte."""
        self.v8.eval("chosen = {dataset: {app: 'imager', wamaPageDomain: 'video'}};"
                     " window.WamaModes.domainTabs(host);")
        self.assertEqual([False, True, 'none', ''], self._js(self.STATE))
        self.assertIn('wama:domain-change', self._js('events'))
        self.assertEqual('', self._js('host.innerHTML'), 'no second row of tabs')
        self.v8.eval("document.dispatchEvent(new CustomEvent('wama:domain-stats',"
                     " {detail: {domain: 'video', total: 7}}));")
        self.assertEqual(7, self._js('badge.textContent'), 'the count goes to the title menu')
        self.assertEqual(7, self._js('queueBadge.textContent'), 'the queue tab counts THIS domain')
        self.v8.eval("document.dispatchEvent(new CustomEvent('wama:domain-stats',"
                     " {detail: {domain: 'image', total: 5}}));")
        self.assertEqual(7, self._js('queueBadge.textContent'), 'another domain leaves it alone')
        self.assertEqual({'app': 'imager', 'domain': 'video'}, self._js('window.WamaModes.pageDomain()'))

    def test_a_page_from_a_server_not_restarted_yet_keeps_its_tabs(self):
        """Un script servi est lu aussitôt copié, le serveur web à sa relance seulement : entre
        les deux, la page n'a pas de domaine choisi — sans onglets, on ne pourrait plus en changer."""
        self.v8.eval("window.WamaModes.domainTabs(host);")
        self.assertIn('wm-domain', self._js('host.innerHTML'))
        self.assertNotIn('wm-mode', self._js('host.innerHTML'), 'the page tabs render no mode switch')
        self.assertIsNone(self._js('window.WamaModes.pageDomain()'))


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class BarsStartThemselvesTest(SimpleTestCase):
    """`wama-global-progress.js` démarre chaque barre sur l'adresse qu'elle porte."""

    PAGE = """
    function part() { return {style: {}, classList: classList(), textContent: ''}; }
    function root(domain, key, active) {
        var parts = {'.wama-gp-bar': part(), '.wama-gp-stats': part(), '.wama-gp-pct': part(),
                     '.wama-gp-eta': null};
        var pane = {classList: classList()};
        if (active) pane.classList.add('active');
        return {style: {}, parts: parts, pane: pane,
                dataset: {progressUrl: '/imager/global-progress/', progressKey: key,
                          progressDomain: domain, progressQueue: domain + 'Queue'},
                querySelector: function (s) { return parts[s]; },
                closest: function () { return pane; }};
    }
    // L'onglet montré est le PREMIER : la barre du domaine caché répond après lui.
    var bars = [root('image', 'image', true), root('video', 'video', false)];
    var stats = [];
    function CustomEvent(t, o) { this.type = t; this.detail = (o || {}).detail; }
    document.dispatchEvent = function (e) { if (e.type === 'wama:domain-stats') stats.push(e.detail); };
    document.querySelectorAll = function (sel) {
        return sel.indexOf('data-progress-url') >= 0 ? bars : []; };
    """

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM + HARNESS)
        self.v8.eval((JS / 'wama-app-base.js').read_text(encoding='utf-8'))
        self.v8.eval('var WamaApp = window.WamaApp;' + self.PAGE)
        self.v8.eval((JS / 'wama-global-progress.js').read_text(encoding='utf-8'))
        self.v8.eval("answer({image: {total: 4, done: 1}, video: {total: 2, done: 2}});")

    def _js(self, expr):
        return json.loads(self.v8.eval(f'JSON.stringify({expr})'))

    def test_each_bar_reads_its_domain_from_one_answer(self):
        self.assertEqual(['/imager/global-progress/'], self._js('calls'))
        self.assertEqual(['25%', '100%'], self._js(
            "[bars[0].parts['.wama-gp-bar'].style.width, bars[1].parts['.wama-gp-bar'].style.width]"))

    def test_the_counts_of_the_page_are_those_of_the_shown_domain(self):
        self.assertEqual({'total': 4, 'done': 1, 'running': 0, 'failed': 0, 'stale': 0},
                         self._js('window.WamaQueueStats'),
                         'the hidden image queue overwrote the counts of the shown one')

    def test_an_arranged_page_still_counts_its_shown_domain(self):
        """Disposées en briques, les barres ont quitté leur onglet : `closest` ne le trouve plus
        (2026-12-24 : l'anonymizer disposé écrivait 7, 0, 7, 0… à chaque relevé)."""
        self.v8.eval("""
            window.WamaQueueStats = undefined; calls.length = 0;
            var panes = {image: bars[0].pane, video: bars[1].pane};
            bars.forEach(function (bar) { bar.closest = function () { return null; }; });
            document.querySelector = function (sel) {
                var m = /data-domain="(\\w+)"/.exec(sel); return m ? panes[m[1]] : null; };""")
        self.v8.eval((JS / 'wama-global-progress.js').read_text(encoding='utf-8'))
        self.v8.eval("answer({image: {total: 4, done: 1}, video: {total: 2, done: 2}});")
        self.assertEqual(4, self._js('window.WamaQueueStats').get('total'),
                         'out of its tab, the hidden queue overwrote the counts of the shown one')

    def test_a_button_of_an_arranged_page_only_reads_the_queue_of_its_domain(self):
        """« Lancer / Effacer la file » d'une page disposée : barre et file ont quitté leur onglet, leur
        marque de brique dit leur domaine — sinon le bouton d'un domaine lisait les deux files."""
        self.v8.eval("""
            var marked = function (domain) {
                var host = {dataset: {wamaBrickDomain: domain}};
                return {domain: domain, dataset: {}, addEventListener: function () {},
                        closest: function (s) { return s === '[data-wama-brick-domain]' ? host : null; }}; };
            var queues = [marked('image'), marked('video')];
            document.addEventListener = document.addEventListener || function () {};
            document.querySelectorAll = function (s) { return s === '[data-wama-dnd]' ? queues : []; };
            window.WamaBinders = {shown: function (q) { return {name: 'c', ids: [q.domain]}; }};
            var WamaBinders = window.WamaBinders;""")
        self.v8.eval((JS / 'queue-actions.js').read_text(encoding='utf-8'))
        self.assertEqual([['image'], ['video']], self._js(
            "queues.map(function (q) { return window.WamaQueueActions.shownInQueue(marked(q.domain)).ids; })"))
        # 2026-12-25 : a chosen status or a search narrow the queue like a binder does ; a whole queue
        # says nothing, and the page then speaks of the whole queue.
        self.v8.eval("""
            window.WamaBinders.shown = function () { return null; };
            window.WamaQueue = {narrowedBy: function (q) { return q.domain === 'image' ? ['la recherche'] : []; },
                                visibleCards: function (q) { return [q.domain + '1']; }};
            var WamaQueue = window.WamaQueue;""")
        self.assertEqual([{'name': 'la recherche', 'ids': ['image1']}, None], self._js(
            "queues.map(function (q) { return window.WamaQueueActions.shownInQueue(marked(q.domain)); })"))

    def test_each_bar_tells_the_count_of_its_domain(self):
        self.assertEqual([{'domain': 'image', 'total': 4}, {'domain': 'video', 'total': 2}],
                         self._js('stats'))


class LeftLayoutsOfTheTestAccountTest(TestCase):
    """2026-12-24 : un geste de disposition coupé laissait la page en briques au compte de test, et les
    autres gestes, qui lisent une page jamais disposée, se sautaient."""

    def test_a_layout_nobody_touches_any_more_is_dropped_and_a_live_one_is_kept(self):
        from datetime import timedelta
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        from wama.common.models import UserAppSetting
        from wama.common.services.ui_smoke import _drop_left_layouts
        account = get_user_model().objects.create_user('left_layouts')
        rows = [('one', 'panel_layout', 2), ('one', 'surface_layout.page', 2), ('two', 'panel_layout', 0), ('one', 'domain', 2)]
        for app, name, hours in rows:
            row = UserAppSetting.objects.create(user=account, app=app, name=name, value={})
            UserAppSetting.objects.filter(pk=row.pk).update(updated_at=timezone.now() - timedelta(hours=hours))
        self.assertEqual(2, _drop_left_layouts(account))
        self.assertEqual({('two', 'panel_layout'), ('one', 'domain')},
                         set(UserAppSetting.objects.filter(user=account).values_list('app', 'name')))


class ConsoleByDomainTest(TestCase):
    """2026-11-12 : la Console de la page d'un domaine ne mêle plus les lignes d'un autre — une
    ligne porte le domaine de l'élément traité, posé par le squelette à l'ouverture de la tâche."""

    #: Any app name: the console reads the lines' own marks, no declaration.
    APP = 'witness_app'

    def setUp(self):
        import uuid
        from wama.common.utils import console_utils
        # Un tampon par test : celui d'un compte survit au test (cache du processus).
        self.USER = 10 ** 9 + uuid.uuid4().int % 10 ** 9
        self.console = console_utils
        self.addCleanup(console_utils.set_line_domain, '')
        console_utils.set_line_domain('')
        console_utils.push_console_line(self.USER, 'whole app', app=self.APP)
        console_utils.set_line_domain('video')
        console_utils.push_console_line(self.USER, 'a video line', app=self.APP)
        console_utils.set_line_domain('image')
        console_utils.push_console_line(self.USER, 'an image line', app=self.APP)

    def _shown(self, **kwargs):
        return [line['msg'] for line in self.console.get_console_lines(self.USER, **kwargs)
                if line['msg'] in ('whole app', 'a video line', 'an image line')]

    def test_the_page_of_a_domain_shows_its_lines_and_those_of_the_whole_app(self):
        self.assertEqual(['whole app', 'an image line'], self._shown(app=self.APP, domain='image'))
        self.assertEqual(['whole app', 'a video line'], self._shown(app=self.APP, domain='video'))

    def test_without_a_domain_or_across_all_apps_nothing_is_set_aside(self):
        every = ['whole app', 'a video line', 'an image line']
        self.assertEqual(every, self._shown(app=self.APP))
        self.assertEqual(every, self._shown(app='all', domain='image'))

    def test_a_line_can_name_its_domain_and_a_task_never_inherits_the_last_one(self):
        self.console.push_console_line(self.USER, 'an image line', app=self.APP, domain='image')
        self.console.set_line_domain('')                     # ce que fait la tâche suivante
        self.console.push_console_line(self.USER, 'whole app', app=self.APP)
        last = self.console.get_console_lines(self.USER, app=self.APP)[-1]
        self.assertEqual(('whole app', ''), (last['msg'], last['domain']))

    def test_a_task_line_is_shown_on_the_page_of_its_app_and_domain_only(self):
        """Every declared card of an app with several domains: what its task writes (`set_console_domain`
        then `TaskContext.console`, under the surface the task runs as) is shown on the page of its app
        and domain, and not on another domain's. Under the surface (`audio_enhancer`), with no domain,
        it was shown on NO page (2026-12-14, second review)."""
        from types import SimpleNamespace
        from wama.common.utils import task_skeleton
        from wama.common.utils.app_modes import element_domain, get_domains, has_domain_tabs, surface_app
        from wama.common.utils.detail_registry import DetailRegistry
        exercised = set()
        for surface in DetailRegistry.registered_apps():
            app, model = surface_app(surface), DetailRegistry.get(surface)['model']
            card = model(pk=1)
            domain = element_domain(card) if has_domain_tabs(app) else None
            if not domain:
                continue
            others = [d['id'] for d in get_domains(app) if d['id'] != domain]
            line = f'line of {surface}'
            with self.subTest(surface=surface):
                task_skeleton.set_console_domain(surface, card)
                task_skeleton.TaskContext.console(SimpleNamespace(user_id=self.USER, app_id=surface), line)
                shown = [x['msg'] for x in self.console.get_console_lines(self.USER, app=app, domain=domain)]
                self.assertIn(line, shown)
                for other in others:
                    self.assertNotIn(line, [x['msg'] for x in self.console.get_console_lines(
                        self.USER, app=app, domain=other)])
                exercised.add(surface != app)
        self.assertEqual({True, False}, exercised,
                         'both a surface named after its app and a domain surface must be exercised')

    def test_the_page_asks_for_its_domain(self):
        script = (JS / 'console.js').read_text(encoding='utf-8')
        self.assertIn("params.push('domain=' + encodeURIComponent(chosen.domain));", script)
        self.assertNotIn('data-wama-page-domain', script, 'the mark is read once, by WamaApp.pageDomain')
        self.client.force_login(__import__('django.contrib.auth', fromlist=['x']).get_user_model()
                                .objects.create_user('console_domain', password='x'))
        answer = self.client.get(reverse('common:console'), {'app': self.APP, 'domain': 'image'})
        self.assertEqual(200, answer.status_code)
