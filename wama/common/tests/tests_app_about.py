"""« À PROPOS » et « AIDE » of every app — DECLARED once, DERIVED for the rest (2026-11-02, Fabien's
request : « Les "À propos" et "Aide" de toutes les applications sont à revérifier […] le corps
pourrait aussi se mettre à jour en fonction des déclarations des modèles utilisés »).

Measured before : the ten apps and the two Lab apps rewrote both tabs in HTML (≈ 2000 lines) and
recopied their models in it — retired models were still presented (imager).

What is held :
  1. no app template rewrites these tabs (`about_content`, `help_content`, `about_models`) ;
  2. every app of the catalogue and every Lab app DECLARES its summary and features
     (`common/app_about.ABOUT`), and every line it cites (`# verified:`) names a file that exists ;
  3. no declaration and no catalogue description names a model of the catalogue — the engines
     are DERIVED (`app_about.engines`, the reading of « Modèles et publications ») ;
  4. the fragments : the About tab shows the declared summary, the derived facts and the ORIGIN
     — a sandbox app names ALL its developers (Fabien's decision, same day) — ; a closed app is
     not readable ; the Help tab shows the app's own help after the common gestures ;
  5. the developers of a sandbox app : whoever regenerates it joins them, and the access rule
     reads them all ;
  6. the published REPORTS about an app (`common/reports.py`) are linked from its About tab, with
     the date their generator wrote in the page (Fabien, 2026-11-03).
"""
import html
import json
import re
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from wama.common import app_about

ROOT = Path(settings.BASE_DIR)
LAB_APPS = ('cam_analyzer', 'face_analyzer')
OVERRIDDEN = re.compile(r'{%-?\s*block\s+(about_content|help_content|about_models)\b')


def _real_apps():
    from wama.common.app_registry import APP_CATALOG
    return sorted(a for a, spec in APP_CATALOG.items() if not (spec or {}).get('sandbox'))


class NoAppRewritesTheTabsTest(SimpleTestCase):

    def test_no_versioned_app_template_overrides_about_or_help(self):
        from wama.common.sandbox import LABEL_RE
        offenders = []
        for base in ('wama', 'wama_lab'):
            for path in (ROOT / base).rglob('templates/**/*.html'):
                rel = path.relative_to(ROOT).as_posix()
                if LABEL_RE.match(path.relative_to(ROOT / base).parts[0]) or '/common/templates/' in rel:
                    continue                 # a twin is generated ; the common template defines them
                if OVERRIDDEN.search(path.read_text(encoding='utf-8', errors='replace')):
                    offenders.append(rel)
        self.assertEqual([], offenders, 'un onglet se DÉCLARE dans common/app_about.py')


class EveryAppStatesItsAboutTest(SimpleTestCase):

    def test_every_app_and_lab_app_has_a_summary_and_features(self):
        for app in _real_apps() + list(LAB_APPS):
            with self.subTest(app=app):
                mine = app_about.ABOUT.get(app) or {}
                self.assertTrue(mine.get('summary'))
                self.assertGreaterEqual(len(mine.get('features') or ()), 3)
                for item in list(mine.get('features') or ()) + list(mine.get('help') or ()):
                    self.assertEqual({'title', 'text'}, set(item))

    def test_every_cited_line_names_a_file_that_exists(self):
        source = (ROOT / 'wama' / 'common' / 'app_about.py').read_text(encoding='utf-8')
        cited = re.findall(r'verified: ([\w/.\-]+\.(?:py|html|js|md))', source)
        self.assertGreater(len(cited), 100)
        self.assertEqual([], sorted({c for c in cited if not (ROOT / c).is_file()}))

    def test_the_long_description_is_the_declared_summary(self):
        from wama.common.app_registry import APP_CATALOG
        for app in _real_apps():
            with self.subTest(app=app):
                self.assertEqual(app_about.ABOUT[app]['summary'], APP_CATALOG[app]['description_long'])


#: Names of catalogue models that are also ordinary words of the declarations' language : a feature
#: « coupe et fusion au clavier » is not the model `fusion`.
COMMON_WORDS = {'fusion'}


def _catalogue_model_names() -> set:
    """The names of the catalogue's models, from their VERSIONED manifests — short forms of 5
    characters or more (`app_about.short_name`), lower case."""
    names = set()
    for path in (ROOT / 'manifests' / 'models').glob('*.json'):
        data = json.loads(path.read_text(encoding='utf-8'))
        for value in (data.get('name'), (data.get('key') or '').split(':')[-1]):
            short = app_about.short_name(value or '').strip().lower()
            if len(short) >= 5 and not short.isdigit() and short not in COMMON_WORDS:
                names.add(short)
    return names


class NoDeclarationNamesAModelTest(SimpleTestCase):

    def test_no_declared_or_catalogue_text_cites_a_model_of_the_catalogue(self):
        from wama.common.app_registry import APP_CATALOG
        names = _catalogue_model_names()
        self.assertGreater(len(names), 50, 'the catalogue corpus is read')
        texts = []
        for app, mine in app_about.ABOUT.items():
            texts.append((app, mine.get('summary') or ''))
            texts += [(app, f"{i['title']} {i['text']}") for i in
                      list(mine.get('features') or ()) + list(mine.get('help') or ())]
        texts += [(app, spec.get('description') or '') for app, spec in APP_CATALOG.items()
                  if not (spec or {}).get('sandbox')]
        found = sorted({(app, n) for app, text in texts for n in names
                        if re.search(r'(?<![\w-])' + re.escape(n) + r'(?![\w-])', text.lower())})
        self.assertEqual([], found, 'un moteur se DÉRIVE du catalogue, il ne s\'écrit pas')

    def test_a_short_name_keeps_what_a_chip_can_show(self):
        self.assertEqual('Qwen Image 2 (20B)', app_about.short_name('Qwen Image 2 (20B) — #1 open source'))
        self.assertEqual('chandra-ocr-2-GGUF',
                         app_about.short_name('hf.co/SandLogicTechnologies/chandra-ocr-2-GGUF:Q6_K'))

    def test_a_catalogue_key_is_named_by_its_model_never_by_its_source(self):
        from wama.common.utils.derived_cards import role_label, variation_role
        for key, shown in (('transcriber:whisper', 'whisper'), ('ollama:qwen3.5:4b', 'qwen3.5'),
                           ('huggingface:aihpi/FrWhisper', 'FrWhisper'), ('qwen3.5:4b', 'qwen3.5')):
            with self.subTest(key=key):
                self.assertEqual(shown, app_about.short_name(key))
                self.assertEqual(f'{shown} · mode=fast', role_label(variation_role(key, [('mode', 'fast')])))


#: A reference to the CONSTRUCTION of WAMA : a doc section, a doc, a code name, a glue hole.
CONSTRUCTION_REFERENCE = re.compile(r'§\s*\d|\bROADMAP\b|\bROUTE\b|`[^`]+`|\bWAMA_[A-Z]{3,}|TROU DE GLU')
#: The fields of an app manifest that the interface SHOWS (the `tool_api` texts speak to a model).
DISPLAYED_FIELD = re.compile(r'\.(label|description|help|placeholder|summary|title|text|empty_text|tooltip)$')


def _strings(value, path=''):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _strings(v, f'{path}.{k}')
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _strings(v, f'{path}[{i}]')
    elif isinstance(value, str):
        yield path, value


class NoDisplayedTextCitesTheConstructionTest(SimpleTestCase):
    """2026-11-05 : the Writer's description ended in « Cas d'épreuve de la route « app de zéro »
    (ROADMAP §21.5, ROUTE §10.5) », shown in its About tab, the menu and the assistant's intake ;
    the Translator's named a code brick. An app's texts say what it does for its USER — the
    construction trace lives in the construction docs. Held on every app manifest of the corpus
    (real apps and apps born from a manifest), the About declarations and the catalogue."""

    def test_no_displayed_text_of_an_app_cites_a_doc_or_a_code_name(self):
        from wama.common.app_registry import APP_CATALOG
        texts = []
        for folder in ('apps', 'app_drafts'):
            for path in sorted((ROOT / 'manifests' / folder).glob('*.json')):
                manifest = json.loads(path.read_text(encoding='utf-8'))
                texts += [(f'{folder}/{path.name}{p}', s) for p, s in _strings(manifest)
                          if '.tool_api' not in p and DISPLAYED_FIELD.search(p)]
        self.assertGreater(len(texts), 300, 'the corpus is read')
        texts += [(f'ABOUT.{app}{p}', s) for app, mine in app_about.ABOUT.items()
                  for p, s in _strings(mine)]
        texts += [(f'APP_CATALOG.{app}.description', spec.get('description') or '')
                  for app, spec in APP_CATALOG.items()]
        self.assertEqual([], [(where, text[:120]) for where, text in texts
                              if CONSTRUCTION_REFERENCE.search(text)])

    def test_the_guard_sees_the_trace_it_was_written_for(self):
        """Counter-proof : the sentence of the Writer's manifest before the fix."""
        self.assertTrue(CONSTRUCTION_REFERENCE.search("Cas d'épreuve (ROADMAP §21.5, ROUTE §10.5)."))
        self.assertTrue(CONSTRUCTION_REFERENCE.search('dans son format (brique `translator.translate_document`)'))
        self.assertFalse(CONSTRUCTION_REFERENCE.search('Rédige un CV à partir d’un document de référence.'))


def _account(name, tier='utilisateur', role=''):
    from django.contrib.auth.models import Group
    from wama.accounts.models import UserProfile
    from wama.accounts.permissions import GROUP_PREFIX
    user = get_user_model().objects.create_user(name, password='x', first_name=name.title())
    UserProfile.objects.update_or_create(user=user, defaults={'account_tier': tier})
    if role:
        user.groups.add(Group.objects.get_or_create(name=GROUP_PREFIX + role)[0])
    return get_user_model().objects.get(pk=user.pk)


class FragmentsTest(TestCase):

    def setUp(self):
        self.user = _account('about_reader', role='recherche')

    def test_the_about_tab_shows_the_declaration_and_the_derived_facts(self):
        self.client.force_login(self.user)
        groups = [{'label': 'Modèle de transcription',
                   'models': [{'name': 'Moteur Témoin — longue description', 'key': 'x',
                               'description': '', 'platform_url': '', 'publications': []}]}]
        with mock.patch('wama.common.services.model_publications.app_models', return_value=groups):
            page = self.client.get(reverse('common:app_about', args=['transcriber'])).content.decode()
        from django.utils.html import escape
        self.assertIn(escape(app_about.ABOUT['transcriber']['summary']), page)
        self.assertIn(escape(app_about.ABOUT['transcriber']['features'][0]['title']), page)
        # The derived engine, as a CHIP of the body (short name) — the full name also appears in
        # « Modèles et publications » below, which must not make this check pass on its own.
        self.assertIn('data-about-engines', page)
        self.assertIn('<i class="fas fa-microchip"></i>Moteur Témoin</span>', page)
        self.assertIn('Application de WAMA', page)
        self.assertIn('Modèles et publications', page)             # the full list follows
        # « Écouter » (2026-12-06) : the card is read, its technical chips are not.
        self.assertIn('data-about-app="transcriber" data-wama-listen="text"', page)
        self.assertRegex(page, r'<div data-wama-listen-skip>\s*<p class="wama-about-section-title">En bref')

    def test_a_closed_app_is_not_readable(self):
        self.client.force_login(_account('about_plain'))
        with mock.patch('wama.accounts.permissions.accessible', return_value=False):
            self.assertEqual(404, self.client.get(reverse('common:app_about', args=['imager'])).status_code)
            self.assertEqual(404, self.client.get(reverse('common:app_help', args=['imager'])).status_code)

    def test_the_help_tab_shows_the_own_help_then_the_common_gestures(self):
        self.client.force_login(self.user)
        from django.utils.html import escape
        page = self.client.get(reverse('common:app_help', args=['transcriber'])).content.decode()
        self.assertIn(escape(app_about.ABOUT['transcriber']['help'][0]['title']), page)
        self.assertIn('Les gestes communs', page)
        self.assertIn('menu « … » les réaligne', page)            # batches : the transcriber has them
        self.assertIn('<div class="info-card" data-wama-listen="text">', page)

    def test_a_lab_app_and_a_twin_read_their_declaration(self):
        # The world is READ (app_identity) and named by its declared label, never cited here.
        from wama.common.app_registry import app_world, world_label
        self.assertEqual(world_label(app_world('face_analyzer')), app_about.origin('face_analyzer')['world'])
        self.assertNotEqual(app_about.origin('face_analyzer')['world'], app_about.origin('transcriber')['world'])
        self.assertTrue(app_about.about_facts('face_analyzer', groups=[])['links'])
        from wama.common.app_registry import APP_CATALOG
        with mock.patch.dict(APP_CATALOG, {'reader_42': {**APP_CATALOG['reader'], 'sandbox': True,
                                                         'generated_from': 'reader'}}):
            self.assertEqual('reader', app_about.declaration_key('reader_42'))
            self.assertEqual(app_about.ABOUT['reader']['features'],
                             app_about.about_facts('reader_42', groups=[])['features'])


class ReportsTest(TestCase):
    """« Ajouter des liens vers les rapports d'évaluation des modèles depuis les pages À propos »
    (Fabien, 2026-11-03) : a report names the apps it is about, the About tab reads it."""

    def test_every_report_names_apps_that_have_an_about_tab_and_a_readable_date(self):
        from wama.common.reports import REPORTS, report_date
        for slug, entry in REPORTS.items():
            with self.subTest(report=slug):
                # `apps` is always DECLARED ; empty for a transversal report, which no About tab carries.
                self.assertIn('apps', entry)
                self.assertEqual([], [a for a in entry['apps'] if a not in app_about.ABOUT])
                # The generator writes the date at the end of the envelope's subtitle
                # (`scripts/reports/report_shell.html`) : a page that stops doing so is seen here.
                self.assertRegex(report_date(slug), r'\d{4}$')

    def test_the_about_tab_links_the_reports_of_its_app_and_only_those(self):
        self.client.force_login(_account('about_reports', role='recherche'))
        with mock.patch('wama.common.services.model_publications.app_models', return_value=[]):
            page = self.client.get(reverse('common:app_about', args=['transcriber'])).content.decode()
            other = self.client.get(reverse('common:app_about', args=['reader'])).content.decode()
        from wama.common.reports import report_date
        self.assertIn('data-about-reports', page)
        self.assertIn('href="%s"' % reverse('report', args=['transcription']), page)
        self.assertIn(report_date('transcription'), page)
        self.assertNotIn(reverse('report', args=['anonymizer']), page)
        self.assertNotIn('data-about-reports', other)

    def test_a_twin_and_a_lab_app_show_the_reports_of_their_declaration(self):
        from wama.common.app_registry import APP_CATALOG
        with mock.patch.dict(APP_CATALOG, {'anonymizer_42': {**APP_CATALOG['anonymizer'], 'sandbox': True,
                                                             'generated_from': 'anonymizer'}}):
            self.assertEqual(['anonymizer'], [r['slug'] for r in app_about.reports('anonymizer_42')])
        self.assertEqual(['cam-analyzer', 'cam-analyzer-exports'],
                         [r['slug'] for r in app_about.reports('cam_analyzer')])


def _shell():
    """The envelope filler of the report generators (`scripts/` is not a package : loaded by path)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('shell_page', ROOT / 'scripts' / 'reports' / 'shell_page.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ReportsStateWhatTheyEvaluateTest(SimpleTestCase):
    """A model's internal measure leads to the report that presents it (Fabien, 2026-11-05). The
    REPORT says what it evaluates, in its page, like its date — written by its generator
    (`fill_shell(evaluations=)`), read by WAMA (`reports.report_evaluations`)."""

    def test_what_the_generator_writes_is_what_wama_reads(self):
        import tempfile
        from wama.common.reports import _page_facts
        evaluations = {'huggingface:org/Model « x »': ['internal_wer_text_v2'],
                       'anonymizer:yolo:a.pt': ['internal_miss_face_boxes_iou50_v1']}
        page = _shell().fill_shell(title='T', kicker='K', sub='S · généré le 1 novembre 2026', comment='',
                                   foot='F', body='<p>b</p>', evaluations=evaluations)
        with tempfile.NamedTemporaryFile('w', suffix='.html', encoding='utf-8', delete=False) as f:
            f.write(page)
        try:
            self.assertEqual(('généré le 1 novembre 2026', evaluations), _page_facts(f.name, 0.0))
        finally:
            Path(f.name).unlink()
        self.assertNotIn('{{', page, 'the page is a Django template : nothing may read as a tag')

    def test_the_model_reports_name_catalogue_models_and_internal_scales(self):
        from wama.common.reports import REPORTS, report_evaluations
        keys = {json.loads(p.read_text(encoding='utf-8')).get('key')
                for p in (ROOT / 'manifests' / 'models').glob('*.json')}
        for slug in ('transcription', 'anonymizer', 'translation'):
            with self.subTest(report=slug):
                declared = report_evaluations(slug)
                self.assertTrue(declared, 'a model evaluation states the models it measures')
                self.assertEqual([], sorted(set(declared) - keys))
                self.assertEqual([], [s for v in declared.values() for s in v
                                      if not re.fullmatch(r'internal_[a-z_]+_[a-z0-9_]+', s)])
        self.assertEqual({}, report_evaluations('cam-analyzer'), 'a pipeline analysis measures no model')
        self.assertEqual({}, report_evaluations('cam-analyzer-exports'), 'a column dictionary measures no model')
        self.assertEqual({}, report_evaluations('licensing'), 'a licensing brief measures no model')
        self.assertEqual((), REPORTS['licensing']['apps'], 'transversal : it is about no app in particular')
        self.assertEqual(set(REPORTS), {'transcription', 'anonymizer', 'cam-analyzer', 'cam-analyzer-exports',
                                        'licensing', 'translation'},
                         'a new report : say here whether it evaluates models')

    def test_the_transcription_report_says_what_its_errors_are_made_of(self):
        """2026-12-28 (Fabien : le tableau de nature des erreurs dans le rapport) : the generated block names
        EVERY nature as the measure does, both rates, and what « cohérence » must not be compared to."""
        from wama.common.reports import REPORTS
        from wama.common.services.error_nature import NATURE_LABELS
        page = (ROOT / 'wama' / 'templates' / REPORTS['transcription']['template']).read_text(encoding='utf-8')
        block = re.search(r'<!-- GENERATED:natures -->(.*?)<!-- /GENERATED:natures -->', page, re.S)
        self.assertIsNotNone(block, 'scripts/reports/build_transcription_natures.py')
        said = html.unescape(block.group(1))
        self.assertEqual([], [label for label in NATURE_LABELS.values() if f'<td>{label}</td>' not in said])
        for needed in ('« verbatim »', '« cohérence »', 'provisoires', "banc extérieur"):
            self.assertIn(needed, said)

    def test_a_table_with_gaps_is_compared_extent_by_extent(self):
        """2026-12-28 : one chart on what EVERY model measured was down to a single pair of languages out of
        28 — each extent has its own, with every model that covers it ; a model alone compares to nobody."""
        import runpy
        groups = runpy.run_path(str(Path(settings.BASE_DIR) / 'scripts/reports/shell_page.py'))['coverage_groups']
        self.assertEqual([(['a', 'b', 'c'], ['m1', 'm2']), (['a'], ['m1', 'm2', 'm3', 'm4'])], groups({
            'm1': dict.fromkeys('abc'), 'm2': dict.fromkeys('abc'), 'm3': dict.fromkeys('ad'),
            'm4': dict.fromkeys('a'), 'none': {}}))

    def test_a_report_that_reads_a_scale_is_rebuilt_by_its_declared_builder(self):
        """2026-12-24 (Fabien : un rapport « qui se complète au fur et à mesure ») : le banc régénère
        les rapports qui LISENT l'échelle qu'il vient de ranger — par leur générateur déclaré, qui
        existe ; un générateur en échec se dit au journal et n'arrête jamais la mesure."""
        from wama.common import reports
        readers = {slug: e for slug, e in reports.REPORTS.items() if e.get('reads')}
        self.assertIn('translation', readers)
        for slug, entry in readers.items():
            self.assertTrue((ROOT / entry['builder']).is_file(), slug)
        with mock.patch('runpy.run_path') as run:
            # Under the test runner : nothing — the page lives in the code tree.
            self.assertEqual([], reports.rebuild_reports_reading('translation_chrf_gap'))
            run.assert_not_called()
            with self.settings(WAMA_RUNNING_TESTS=False):
                self.assertEqual(['translation'], reports.rebuild_reports_reading('translation_chrf_gap'))
                self.assertEqual([], reports.rebuild_reports_reading('some_other_scale'))
        self.assertTrue(run.call_args.args[0].endswith('build_translation_report.py'))
        with mock.patch('runpy.run_path', side_effect=RuntimeError('boom')), \
                self.settings(WAMA_RUNNING_TESTS=False), \
                self.assertLogs('wama.common.reports', 'WARNING'):
            self.assertEqual([], reports.rebuild_reports_reading('translation_chrf_gap'))

    def test_each_model_receives_the_reports_that_evaluate_it(self):
        from wama.common import reports
        pages = {'transcription': {'m:a': ['internal_wer_text_v2']},
                 'anonymizer': {'m:a': ['internal_miss_face_boxes_iou50_v1'], 'm:b': ['internal_x_v1']}}
        with mock.patch.object(reports, 'report_evaluations', side_effect=lambda s: pages.get(s, {})):
            found = reports.reports_evaluating(['m:a', 'm:c'])
        self.assertEqual({'m:a'}, set(found))
        self.assertEqual([('transcription', ['internal_wer_text_v2']),
                          ('anonymizer', ['internal_miss_face_boxes_iou50_v1'])],
                         [(r['slug'], r['scales']) for r in found['m:a']])
        self.assertEqual('/reports/anonymizer/', found['m:a'][1]['url'])


def _report_module(name):
    """A module of the report generators, loaded by path with its siblings importable (`scripts/` is not a
    package : the generators put `scripts/reports` on the path)."""
    import importlib.util
    import sys
    folder = str(ROOT / 'scripts' / 'reports')
    if folder not in sys.path:
        sys.path.insert(0, folder)
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / 'reports' / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ReportSchemasTest(SimpleTestCase):
    """Explanatory schemas in the reports (Fabien, 2026-12-21 : « des schémas, dessins, graphiques simples
    à comprendre, homogènes dans leur forme et style »). ONE grammar (`schema_drawing.py`), its colours read
    from the envelope's tokens ; each app DECLARES its schemas (`<app>_schemas.SCHEMAS`) with what they
    explain. That a schema's numbers come from the brick of its measure is the app's own test (cam_analyzer :
    `tests_pass_lines.LandmarkSchemaTest`)."""

    def schema_modules(self):
        return [_report_module(p.stem) for p in sorted((ROOT / 'scripts' / 'reports').glob('*_schemas.py'))]

    def test_every_declared_schema_draws_named_svg_without_a_written_colour_and_is_attached(self):
        import xml.etree.ElementTree as ET
        modules = self.schema_modules()
        self.assertTrue(modules, 'at least the cam_analyzer declares its schemas')
        for module in modules:
            with self.subTest(module=module.__name__):
                self.assertEqual([], module.unresolved(), 'every attachment names a declared pass, family, result')
                for schema in module.SCHEMAS:
                    drawings = schema.draw()
                    self.assertTrue(drawings)
                    for drawing in drawings:
                        root = ET.fromstring(drawing)
                        self.assertTrue(root.get('aria-label'))
                        self.assertEqual([], re.findall(r'#[0-9a-fA-F]{3,8}\b', drawing),
                                         'a schema names a token, never a colour')

    def test_the_envelope_defines_every_schema_token_in_both_themes(self):
        sources = ''.join(p.read_text(encoding='utf-8') for p in (ROOT / 'scripts' / 'reports').glob('*.py'))
        used = set(re.findall(r'var\((--sch-[a-z-]+)\)', sources))
        shell = (ROOT / 'scripts' / 'reports' / 'report_shell.html').read_text(encoding='utf-8')
        light, dark = shell.split('@media (prefers-color-scheme:dark)', 1)
        self.assertTrue(used)
        for theme, css in (('light', light), ('dark', dark)):
            with self.subTest(theme=theme):
                self.assertEqual(set(), {t for t in used if f'{t}:' not in css})


class ModelsAndPublicationsLinkTheirReportTest(TestCase):

    def test_a_model_row_carries_the_report_that_evaluates_it_and_the_fragment_links_it(self):
        from wama.common.services.model_publications import _model_rows
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='about:evaluated', name='Évalué', source='transcriber')
        AIModel.objects.create(model_key='about:plain', name='Sans rapport', source='transcriber')
        evaluated = {'about:evaluated': [{'slug': 'transcription', 'label': 'Évaluation témoin',
                                          'date': 'version du 2 octobre 2026',
                                          'url': '/reports/transcription/', 'scales': []}]}
        with mock.patch('wama.common.reports.reports_evaluating', return_value=evaluated):
            rows = _model_rows(['about:evaluated', 'about:plain'], set())
        self.assertEqual(['Évaluation témoin'], [r['label'] for r in rows[0]['reports']])
        self.assertEqual([], rows[1]['reports'])
        from django.template.loader import render_to_string
        html = render_to_string('common/_about_models.html', {'groups': [{'label': 'G', 'models': rows}]})
        self.assertEqual(1, html.count('data-model-report'))
        self.assertIn('href="/reports/transcription/"', html)


class TheRealRegistryIsNeverWrittenByATestTest(SimpleTestCase):
    """2026-11-02, vécu : un test qui simulait la LECTURE du registre des bacs à sable, pas son
    ÉCRITURE, a remplacé le vrai `wama/sandbox_apps.json` par ses lignes témoins. Le « vrai »
    registre est ici un fichier JETABLE (`_REAL_REGISTRY_PATH` redirigé) : la garde se prouve
    sans jamais exposer le vrai fichier."""

    def test_the_real_registry_rejects_a_write_a_redirected_one_takes_it(self):
        import tempfile
        from wama.common import sandbox
        with tempfile.TemporaryDirectory() as tmp:
            real, other = Path(tmp) / 'real.json', Path(tmp) / 'other.json'
            real.write_text('[]', encoding='utf-8')
            with mock.patch.object(sandbox, '_REAL_REGISTRY_PATH', real), \
                    mock.patch.object(sandbox, 'REGISTRY_PATH', real):
                with self.assertRaises(PermissionError):
                    sandbox.save_registry([{'label': 'x_01'}])
            self.assertEqual('[]', real.read_text(encoding='utf-8'), 'left untouched')
            with mock.patch.object(sandbox, '_REAL_REGISTRY_PATH', real), \
                    mock.patch.object(sandbox, 'REGISTRY_PATH', other):
                sandbox.save_registry([{'label': 'x_01'}])
            self.assertIn('x_01', other.read_text(encoding='utf-8'))


class SandboxDevelopersTest(TestCase):
    """« Si plusieurs utilisateurs participent à la génération d'une application, l'ensemble des
    utilisateurs doit apparaître » (Fabien, 2026-11-02)."""

    def setUp(self):
        self.registry = [{'label': 'notes_01', 'generated_from': '', 'created_by': 'about_dev_a'}]
        writes = []

        def save(entries):
            self.registry = [dict(e) for e in entries]
            writes.append(entries)
        for patch in (mock.patch('wama.common.sandbox.load_registry',
                                 side_effect=lambda: [dict(e) for e in self.registry]),
                      mock.patch('wama.common.sandbox.save_registry', side_effect=save)):
            patch.start()
            self.addCleanup(patch.stop)
        self.writes = writes
        self.dev_a = _account('about_dev_a', 'developpeur')
        self.dev_b = _account('about_dev_b', 'developpeur')

    def test_whoever_takes_part_joins_the_developers_once(self):
        from wama.common.sandbox import app_contributors, record_contributor
        self.assertTrue(record_contributor('notes_01', 'about_dev_b'))
        self.assertFalse(record_contributor('notes_01', 'about_dev_b'), 'once')
        self.assertFalse(record_contributor('notes_01', ''), 'nobody')
        self.assertEqual(['about_dev_a', 'about_dev_b'], app_contributors('notes_01'))

    def test_the_access_rule_and_the_about_tab_read_all_of_them(self):
        from wama.accounts.app_access import can_grant, sandbox_decision, sandbox_owners
        from wama.common.sandbox import record_contributor
        owners = sandbox_owners()
        self.assertFalse(sandbox_decision(self.dev_b, 'notes_01', owners, set()))
        record_contributor('notes_01', 'about_dev_b')
        owners = sandbox_owners()
        self.assertTrue(sandbox_decision(self.dev_b, 'notes_01', owners, set()))
        self.assertTrue(can_grant(self.dev_b, 'notes_01'))
        from wama.common.app_registry import APP_CATALOG
        with mock.patch.dict(APP_CATALOG, {'notes_01': {'label': 'Notes', 'sandbox': True}}):
            self.assertEqual(['About_Dev_A', 'About_Dev_B'], app_about.origin('notes_01')['developers'])

    def test_regenerating_through_the_assistant_records_the_developer(self):
        from wama.common.services import dev_tools
        from wama.common.sandbox import app_contributors
        admin = _account('about_admin', 'admin')
        with mock.patch.object(dev_tools, 'start_job', return_value={'job_id': 'x'}):
            dev_tools.dev_sandbox(admin, 'substitute', app='notes_01', target='params')
            refused = dev_tools.dev_sandbox(self.dev_b, 'substitute', app='notes_01', target='params')
        self.assertEqual('forbidden', refused.get('error'), 'not one of its developers')
        self.assertEqual(['about_dev_a', 'about_admin'], app_contributors('notes_01'))
