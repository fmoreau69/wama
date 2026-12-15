"""The « Lot » tab of the v4 input card (2026-09-29, Fabien's decision — CARD_DESIGN §11.11).

A batch file is not a PORT: a port is an input of a Studio node (`studio_node_ports`), carried by
manifests and pipelines, while each line of a batch file fills a WHOLE card — work file, prompt,
reference, output, settings, schedule (`BATCH_FORMAT.md`). So the card gets a tab rendered like
the ports and derived from the app's `has_batch` declaration, never declared among the ports.

What is held here:
  * the tab exists iff the app declares `has_batch`, and is never a port;
  * the lot format and the batch template left the work tile — `#batchTemplateLink` (a nightly
    gesture contract) exists exactly ONCE, in the Lot pane;
  * `WamaBatchImport` registers under the base of its bar, previews a file the user DECLARED to
    be a lot (a `.pdf` included) and SAYS a refusal, while the implicit path (a file dropped on
    the work port) still stays silent — that silence is what lets it fall back to a direct upload.

⚠ `py_mini_racer` is only installed in venv_win: the V8 tests SKIP under venv_linux.
"""
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase

ROOT = Path(settings.BASE_DIR)
SERVED = ROOT / 'staticfiles'
TOUCHED = ['common/js/batch-import.js', 'common/js/wama-input-slots.js', 'common/js/wama-import.js',
           'common/css/wama-input-slots.css']

WORK_PORT = {'id': 'work_file', 'label': 'Fichier', 'group': 'travail', 'types': ['image'],
             'multi': True, 'required': True, 'description': 'texte'}


def _render(app, **extra):
    context = {'app_id': app, 'collapsible': True, 'file_input_id': 'f', 'drop_zone_id': 'z',
               'folder_input_id': 'd', 'formats_label': 'x',
               'batch_template_url': '/tpl/', 'show_batch_bar': True, **extra}
    with patch('wama.common.app_registry.app_input_ports', return_value=[WORK_PORT]):
        return render_to_string('common/_new_item_card_v4.html', context)


class LotFileFormatTest(SimpleTestCase):
    """The Lot tab declares the intent — it does not lift the FORMAT contract (2026-09-30): a PNG
    posted as a lot was read as text by the imager (6 « prompts » made of bytes)."""

    def test_a_binary_is_never_a_lot_file(self):
        from wama.common.utils.batch_parsers import batch_file_refusal
        self.assertIn('PNG', batch_file_refusal('photo.png').upper())
        self.assertEqual('', batch_file_refusal('lot.txt'))
        self.assertEqual('', batch_file_refusal('LOT.CSV'))

    def test_every_reading_of_the_lot_formats_is_the_declaration_of_the_lot_mechanism(self):
        """ONE declaration (`SUPPORTED_BATCH_EXTENSIONS`), read by every way a lot comes in — the
        catalog, the gate of the views, the reader, the page (2026-12-15, Fabien : « On a un
        mécanisme qui gère les lots […] il faut s'aligner dessus ») : the imager added JSON and YAML
        of its own, six pages wrote their list (`REMOVAL_LEDGER R299`)."""
        import os
        import tempfile

        from wama.common.app_registry import TEXT_EXTENSIONS
        from wama.common.utils.batch_parsers import (SUPPORTED_BATCH_EXTENSIONS, batch_file_refusal,
                                                     extract_batch_file_text)
        self.assertEqual(tuple('.' + e for e in SUPPORTED_BATCH_EXTENSIONS), TEXT_EXTENSIONS)
        for name in ('prompts.json', 'prompts.yaml', 'prompts.yml', 'page.html'):
            with self.subTest(name=name):
                self.assertTrue(batch_file_refusal(name))
                with tempfile.TemporaryDirectory() as folder:
                    path = os.path.join(folder, name)
                    with open(path, 'w', encoding='utf-8') as handle:
                        handle.write('["un phare"]')
                    with self.assertRaises(ValueError):
                        extract_batch_file_text(path)

    def test_no_page_writes_its_own_list_of_lot_formats(self):
        """The detection on drop reads the declaration (`window.WAMA_LOT_FORMATS`) : no page of a
        real app, nor the generator, hands its own list to the brick (`batchExtensions`). The
        sandbox twins are left out, as in `tests_designation_js` : they are not versioned and are
        regenerated from their source (`app_sandbox substitute <twin> static`)."""
        from wama.common.app_registry import APP_CATALOG
        twins = {app for app, spec in APP_CATALOG.items()
                 if spec.get('generated_from') or spec.get('sandbox')}
        offenders = []
        pages = [p for folder in ('wama', 'wama_lab', 'wama_data') for pattern in ('*.js', '*.html')
                 for p in (ROOT / folder).rglob(pattern)]
        generators = list((ROOT / 'wama' / 'common' / 'manifests' / 'codegen').glob('*.py'))
        for path in pages + generators:
            if {'vendors', 'vendor'} & set(path.parts) or twins & set(path.parts):
                continue
            try:
                text = path.read_text(encoding='utf-8')
            except (OSError, UnicodeDecodeError):
                continue
            if 'batchExtensions:' in text or 'batchExtensions :' in text:
                offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual([], offenders)

    def test_the_imager_preview_rejects_an_image_posted_as_a_lot(self):
        from django.contrib.auth import get_user_model
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import RequestFactory
        from django.urls import reverse
        from wama.imager.views import batch_preview
        png = SimpleUploadedFile('photo.png', b'\x89PNG\r\n\x1a\n' + b'\x00' * 32, 'image/png')
        request = RequestFactory().post(reverse('imager:batch_preview'), {'batch_file': png})
        request.user = get_user_model()(username='lot_format_witness')   # never saved
        response = batch_preview(request)
        self.assertEqual(400, response.status_code)
        self.assertIn('lot', response.content.decode('utf-8').lower())


class LotTabTemplateTest(TestCase):

    def _catalog(self, has_batch):
        from wama.common.app_registry import APP_CATALOG
        entry = {'label': 'Witness', 'input_types': ('image',), 'output_types': ('image',),
                 'has_batch': has_batch}
        return patch.dict(APP_CATALOG, {'app_lot_witness': entry})

    def test_the_tab_comes_from_the_has_batch_declaration(self):
        with self._catalog(True):
            declared = _render('app_lot_witness')
        with self._catalog(False):
            silent = _render('app_lot_witness')
        self.assertIn('data-port-tab="lot"', declared)
        self.assertIn('data-port-pane="lot"', declared)
        self.assertNotIn('data-port-tab="lot"', silent)

    def test_the_tab_names_the_lot_FILE_not_the_lot(self):
        """A lot also comes from several work files (CARD_DESIGN §11.11 G, 2026-10-20): the tab is
        the one of the lot FILE, and says so."""
        with self._catalog(True):
            html = _render('app_lot_witness')
        start = html.index('data-port-tab="lot"')
        tab = html[start:html.index('</span>', html.index('data-port-count', start))]
        self.assertIn('Fichier de lot', tab)

    def test_the_lot_is_never_a_port(self):
        from wama.common.app_registry import APP_CATALOG, studio_node_ports
        for app, spec in APP_CATALOG.items():
            if spec.get('has_batch'):
                with self.subTest(app=app):
                    ids = [p.get('id') for p in (studio_node_ports(app) or {}).get('inputs') or []]
                    self.assertNotIn('lot', ids)

    def test_the_batch_template_link_exists_once_and_in_the_lot_pane(self):
        with self._catalog(True):
            html = _render('app_lot_witness')
        self.assertEqual(1, html.count('id="batchTemplateLink"'))
        self.assertGreater(html.index('id="batchTemplateLink"'), html.index('data-port-pane="lot"'))

    def test_without_the_tab_the_template_link_stays_under_the_work_tile(self):
        """An app without `has_batch` keeps its previous display exactly."""
        with self._catalog(False):
            html = _render('app_lot_witness')
        self.assertEqual(1, html.count('id="batchTemplateLink"'))

    def test_the_lot_input_accepts_every_format_the_server_reads(self):
        from wama.common.utils.batch_parsers import SUPPORTED_BATCH_EXTENSIONS
        with self._catalog(True):
            html = _render('app_lot_witness', card_id='c')
        start = html.index('id="c-lot-input"')
        tag = html[html.rindex('<input', 0, start):html.index('>', start)]
        for ext in SUPPORTED_BATCH_EXTENSIONS:
            self.assertIn('.' + ext, tag)

    def test_every_page_receives_the_lot_formats_of_the_mechanism(self):
        """`window.WAMA_LOT_FORMATS` (`base.html`), what the detection on drop reads, is the
        declaration — not a list of the brick, nor of a page."""
        import json

        from django.contrib.auth import get_user_model

        from wama.common.utils.batch_parsers import SUPPORTED_BATCH_EXTENSIONS
        self.client.force_login(get_user_model().objects.create_user('lot_formats_page', password='x'))
        html = self.client.get('/').content.decode('utf-8')
        marker = 'window.WAMA_LOT_FORMATS = '
        self.assertIn(marker, html)
        start = html.index(marker) + len(marker)
        self.assertEqual(list(SUPPORTED_BATCH_EXTENSIONS),
                         json.loads(html[start:html.index(';</script>', start)]))

    def test_the_lot_pane_speaks_to_the_bar_of_its_own_card(self):
        """Two lot bars on one page (the imager's video card): each pane names ITS base."""
        with self._catalog(True):
            html = _render('app_lot_witness', batch_bid='vidBatch')
        self.assertIn('data-lot-base="vidBatch"', html)
        self.assertIn('id="vidBatchDetectBar"', html)


BATCH_ENV = r"""
var events = [], toasts = [], fetchReply = null;
function El(id) { this.id = id; this.style = { display: 'none' }; this.textContent = '';
  this.innerHTML = ''; this.addEventListener = function () {}; this.insertAdjacentHTML = function () {};
  this.dispatchEvent = function (ev) { events.push([ev.type, ev.detail]); }; }
var els = {};
var document = { readyState: 'complete', addEventListener: function () {},
                 getElementById: function (id) { return els[id] || (els[id] = new El(id)); } };
function CustomEvent(type, o) { this.type = type; this.detail = o.detail; }
function FormData() { this.append = function () {}; }
var window = { WamaApp: { toast: function (m, k) { toasts.push([k, m]); } } };
var console = { error: function () {} };
function fetch() { return Promise.resolve({ json: function () { return Promise.resolve(fetchReply); } }); }
"""


class LotBatchImportJsTest(SimpleTestCase):

    def _ctx(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter les briques')
        ctx = MiniRacer()
        ctx.eval(BATCH_ENV)
        ctx.eval((SERVED / 'common/js/batch-import.js').read_text(encoding='utf-8'))
        ctx.eval("var a = WamaBatchImport({batchPreviewUrl: '/p', batchCreateUrl: '/c', csrfToken: 't'});")
        return ctx

    def _run(self, ctx, reply, call):
        ctx.eval(f'events = []; toasts = []; fetchReply = {reply}; var r;'
                 f' {call}.then(function (x) {{ r = x; }}, function (e) {{ r = "REJECT " + e; }});')
        for _ in range(3):
            ctx.eval('0')                                    # drain the microtasks
        return ctx.eval('JSON.stringify({r: r, events: events, toasts: toasts})')

    def test_the_touched_files_parse_and_are_served_as_written(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        for rel in TOUCHED:
            with self.subTest(file=rel):
                source = ROOT / 'wama' / 'common' / 'static' / rel
                self.assertEqual(source.read_bytes(), (SERVED / rel).read_bytes())
                if rel.endswith('.js'):
                    MiniRacer().eval('(function(){' + source.read_text(encoding='utf-8') + '\n})')

    def test_the_detection_on_drop_guesses_only_the_formats_the_page_received(self):
        """`isBatch` reads `window.WAMA_LOT_FORMATS` (the mechanism's declaration, `base.html`) :
        a `.md` is guessed as a lot when it is declared, never from a list of the brick."""
        import json
        ctx = self._ctx()
        md = "{name: 'consignes.md', type: 'text/markdown'}"
        ctx.eval("window.WAMA_LOT_FORMATS = ['txt'];"
                 " var narrow = WamaBatchImport({idBase: 'nBatch', batchPreviewUrl: '/p', batchCreateUrl: '/c', csrfToken: 't'});")
        self.assertIs(False, json.loads(self._run(ctx, '{count: 2, items: []}', f'narrow.detectAndHandle({md})'))['r'])
        ctx.eval("window.WAMA_LOT_FORMATS = ['txt', 'md'];"
                 " var wide = WamaBatchImport({idBase: 'wBatch', batchPreviewUrl: '/p', batchCreateUrl: '/c', csrfToken: 't'});")
        self.assertIs(True, json.loads(self._run(ctx, '{count: 2, items: []}', f'wide.detectAndHandle({md})'))['r'])
        # Un binaire n'est jamais DEVINÉ comme lot, même déclaré : la garde de type MIME l'écarte.
        pdf = "{name: 'consignes.pdf', type: 'application/pdf'}"
        ctx.eval("window.WAMA_LOT_FORMATS = ['pdf'];"
                 " var binary = WamaBatchImport({idBase: 'bBatch', batchPreviewUrl: '/p', batchCreateUrl: '/c', csrfToken: 't'});")
        self.assertIs(False, json.loads(self._run(ctx, '{count: 2, items: []}', f'binary.detectAndHandle({pdf})'))['r'])

    def test_each_instance_registers_under_the_base_of_its_bar(self):
        ctx = self._ctx()
        ctx.eval("var v = WamaBatchImport({idBase: 'vidBatch', batchPreviewUrl: '/p', batchCreateUrl: '/c', csrfToken: 't'});")
        self.assertTrue(ctx.eval('WamaBatchImport.instances.batch === a && WamaBatchImport.instances.vidBatch === v'))

    def test_a_declared_lot_is_previewed_even_as_a_pdf_and_the_bar_says_so(self):
        import json
        out = json.loads(self._run(self._ctx(), '{count: 3, items: []}',
                                   "a.previewFile({name: 'lot.pdf', type: 'application/pdf'})"))
        self.assertIs(True, out['r'])
        self.assertEqual([['wama:batch-shown', {'base': 'batch', 'count': 3, 'name': 'lot.pdf'}]],
                         out['events'])

    def test_a_declared_lot_that_yields_nothing_is_SAID(self):
        import json
        out = json.loads(self._run(self._ctx(), "{count: 0, warnings: ['ligne 1 : introuvable']}",
                                   "a.previewFile({name: 'lot.csv', type: 'text/csv'})"))
        self.assertIs(False, out['r'])
        self.assertEqual(1, len(out['toasts']), out)
        self.assertEqual('error', out['toasts'][0][0])
        self.assertIn('ligne 1 : introuvable', out['toasts'][0][1])

    def test_a_port_tile_rejects_with_the_import_rule_and_any_type_accepts_all(self):
        """`WamaImport.accepts` is the ONE rule (the v4 port tile uses it on drop). « Any
        type » used to be read as « a type starting with star-slash », i.e. no file at all."""
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        ctx = MiniRacer()
        ctx.eval('var window = this; var document = {};')
        ctx.eval((SERVED / 'common/js/wama-import.js').read_text(encoding='utf-8'))
        ctx.eval("function inp(a) { return { getAttribute: function () { return a; } }; }"
                 "var mp3 = {name: 'a.mp3', type: 'audio/mpeg'}, txt = {name: 'a.txt', type: 'text/plain'};")
        self.assertTrue(ctx.eval("WamaImport.accepts(inp('audio/*'), mp3)"))
        self.assertFalse(ctx.eval("WamaImport.accepts(inp('audio/*'), txt)"))
        self.assertTrue(ctx.eval("WamaImport.accepts(inp('.mp3,.wav'), mp3)"))
        self.assertTrue(ctx.eval("WamaImport.accepts(inp('*/*'), txt)"))
        self.assertTrue(ctx.eval("WamaImport.accepts(inp(''), txt)"))

    def test_the_implicit_path_still_stays_silent_on_a_pdf(self):
        """Counter-proof: a PDF dropped on the WORK port is a document to process, not a lot."""
        import json
        out = json.loads(self._run(self._ctx(), '{count: 3, items: []}',
                                   "a.detectAndHandle({name: 'doc.pdf', type: 'application/pdf'})"))
        self.assertIs(False, out['r'])
        self.assertEqual([], out['events'])
        self.assertEqual([], out['toasts'])


class PortTabsRowTest(TestCase):
    """Two card v4 details reported by the avatarizer session (2026-09-30)."""

    def test_the_library_tile_names_the_category_not_its_key(self):
        from wama.common.templatetags import wama_actions
        slots = {s['id']: s for s in wama_actions.input_slots('avatarizer')}
        labels = {s.get('library_type_label') for s in slots.values() if s.get('library_type') == '3d'}
        self.assertEqual({'Objets 3D'}, labels or {'Objets 3D'})
        audio = [s for s in slots.values() if s.get('library_type') == 'audio']
        self.assertTrue(all(s['library_type_label'] == 'Audio' for s in audio))
        page = Path(settings.BASE_DIR, 'wama/common/templates/common/_new_item_card_v4.html').read_text(
            encoding='utf-8')
        self.assertNotIn('filtrée : {{ p.library_type }}', page)

    def test_the_tabs_stay_on_one_line_and_the_lot_tab_never_shrinks(self):
        css = Path(settings.BASE_DIR, 'wama/common/static/common/css/wama-input-slots.css').read_text(
            encoding='utf-8')
        self.assertIn('flex-wrap: nowrap', css.split('.wama-port-tabs {', 1)[1].split('}', 1)[0])
        self.assertIn('flex-shrink: 0', css.split('.wama-port-tab.wama-port-tab-lot {', 1)[1].split('}', 1)[0])
