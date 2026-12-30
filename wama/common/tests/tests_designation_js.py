"""La DÉSIGNATION côté navigateur (2026-09-28, étape 1 de la card v4) : la tuile Médiathèque et
le glisser depuis l'arbre POINTENT un fichier au lieu de le re-téléverser.

Ce qui se vérifie ici, sur les briques SERVIES, avec V8 (un `.js` ne casse jamais à la
compilation Python — `AGENTS.md` §JS) :
  * les modules touchés se parsent ;
  * `WamaImport` poste `<champ>__designated` (le chemin) et JAMAIS le fichier, ne teste pas une
    désignation comme lot, remet une désignation au PORT en mode attache, et retrouve la voie
    d'import d'une card par l'id de sa zone ou de son input ;
  * `WamaApp.appendFile` / `appendInput` postent fichier OU désignation ;
  * le suffixe est le même en JS et en Python (`media_paths.DESIGNATION_SUFFIX`).

Même patron que `tests_toast.py`. ⚠ `py_mini_racer` n'est installé que dans venv_win : ces
tests SKIPPENT sous venv_linux.
"""
import json
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from wama.common.utils.media_paths import DESIGNATION_SUFFIX

ROOT = Path(settings.BASE_DIR)
SERVED = ROOT / 'staticfiles'
TOUCHED = ['common/js/wama-import.js', 'common/js/wama-app-base.js', 'common/js/media-picker.js',
           'common/js/wama-input-slots.js', 'common/js/wama-input-match.js',
           'imager/js/input_card.js', 'avatarizer/js/index.js', 'composer/js/index.js',
           'filemanager/js/filemanager.js']

#: De quoi instancier `WamaImport` sans navigateur : éléments, FormData et XHR OBSERVÉS.
FAKE_ENV = """
var window = this; var posted = []; var attached = []; var batchTested = [];
function FormData() { this.entries = []; }
FormData.prototype.append = function (k, v) { this.entries.push([k, (v && v.name) ? 'FILE:' + v.name : v]); };
function XMLHttpRequest() { this.upload = { addEventListener: function () {} }; }
XMLHttpRequest.prototype.open = function (m, u) { this.url = u; };
XMLHttpRequest.prototype.setRequestHeader = function () {};
XMLHttpRequest.prototype.send = function (fd) {
  posted.push(fd.entries); this.status = 200; this.statusText = 'OK';
  this.responseText = '{"id": 7}'; this.onload(); };
var elements = {};
function el(id, accept) { return elements[id] = { id: id, dataset: {}, files: [],
  getAttribute: function (k) { return k === 'accept' ? (accept || '') : null; },
  addEventListener: function () {}, querySelector: function () { return null; },
  dispatchEvent: function () {} }; }
var document = { readyState: 'complete', getElementById: function (id) { return elements[id] || null; },
                 addEventListener: function () {} };
window.WamaApp = { designateInto: function (input, items) { [].concat(items).forEach(function (f) { attached.push([input.id, f.designation]); }); return true; },
                   injectFiles: function () { return true; } };
window.location = { reload: function () {} };
"""


def _mini_racer(test):
    try:
        from py_mini_racer import MiniRacer
    except ImportError:
        test.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter les briques')
    return MiniRacer()


class DesignationJsTest(SimpleTestCase):

    def test_the_touched_modules_parse(self):
        ctx = _mini_racer(self)
        for rel in TOUCHED:
            with self.subTest(module=rel):
                src = (SERVED / rel).read_text(encoding='utf-8')
                ctx.eval('(function(){' + src + '\n})')          # parse sans exécuter

    def test_the_served_copies_match_their_sources(self):
        for rel in TOUCHED:
            app = rel.split('/')[0]
            source = ROOT / 'wama' / app / 'static' / rel
            with self.subTest(module=rel):
                self.assertEqual(source.read_bytes(), (SERVED / rel).read_bytes())

    def _import(self, extra_cfg=''):
        ctx = _mini_racer(self)
        src = (SERVED / 'common/js/wama-import.js').read_text(encoding='utf-8')
        ctx.eval(FAKE_ENV)
        # L'envoi et la lecture des identifiants sont ceux de la brique commune (2026-11-25) : les
        # VRAIES fonctions, servies, sur le faux XHR ci-dessus.
        base = (SERVED / 'common/js/wama-app-base.js').read_text(encoding='utf-8')
        ctx.eval(''.join(re.search(r'\n  function ' + n + r'\(.*?\n  }\n', base, re.S).group(0)
                         for n in ('responseIds', 'postWithProgress', 'uploadProgress', 'uploadProgressDone'))
                 + "WamaApp.responseIds = responseIds; WamaApp.postWithProgress = postWithProgress;"
                   " WamaApp.uploadProgress = uploadProgress; WamaApp.uploadProgressDone = uploadProgressDone;")
        ctx.eval(src)
        ctx.eval("el('dz'); el('fi'); el('port', 'audio/*');"
                 "var api = WamaImport({uploadUrl: '/up/', csrfToken: 't', dropZoneId: 'dz',"
                 " fileInputId: 'fi', afterImport: function () {},"
                 " batch: {detectAndHandle: function (f) { batchTested.push(f.name); return false; }}"
                 + extra_cfg + "});")
        return ctx

    def test_a_file_of_a_connected_folder_is_received_only_where_the_way_says_so(self):
        """2026-12-30 — a file dragged from a connected folder onto the media library was refused (« cette page ne
        déclare pas d'application ») : the explorer asked for an app before the import way of the page."""
        for extra, connected in (('', False), (', connected: true', True)):
            ctx = self._import(extra)
            self.assertTrue(ctx.eval("api.receives([{path: 'users/3/temp/a.png'}])"))
            self.assertEqual(connected, ctx.eval("api.receives([{path: 'users/3/a.png'}, {path: 'mounts/5/b.png'}])"))
        explorer = (SERVED / 'filemanager/js/filemanager.js').read_text(encoding='utf-8')
        self.assertIn('(app || (zoneWay && zoneWay.receives(dragFiles)))', explorer)
        self.assertRegex((SERVED / 'common/js/library-add.js').read_text(encoding='utf-8'), r'connected:\s+true')

    def test_what_the_server_queues_is_said_even_if_nothing_is_created_yet(self):
        """The copy of a connected file answers 202 without an id : its message was handed to `afterImport`, never
        called without a created element (2026-12-30)."""
        ctx = self._import()
        ctx.eval("var said = []; WamaApp.toast = function (text, kind) { said.push([text, kind]); };"
                 "XMLHttpRequest.prototype.send = function () { this.status = 202; this.statusText = 'Accepted';"
                 " this.responseText = '{\"queued\": true, \"message\": \"Copie en cours\"}'; this.onload(); };"
                 "api.handleDesignations([{path: 'users/3/a.png'}]);")
        self.assertEqual([['Copie en cours', 'info']], json.loads(ctx.eval('JSON.stringify(said)')))

    def test_a_designation_is_posted_by_path_never_as_a_file(self):
        # Les DEUX portées de lot : `single` (défaut) et `each` (enhancer, synthesizer, imager,
        # composer). Une 1ʳᵉ version ne jouait que la première — la contre-épreuve sur la branche
        # `each` est restée verte : la garde était aveugle à la moitié des apps.
        for scope in ('single', 'each'):
            with self.subTest(batch_scope=scope):
                ctx = self._import(f", batchScope: '{scope}'")
                ctx.eval("api.handleDesignations([{path: 'users/3/temp/talk.wav'}]);")
                posted = json.loads(ctx.eval('JSON.stringify(posted)'))
                self.assertEqual(1, len(posted), 'une requête, à la vue d’upload de la card')
                fields = dict(posted[0])
                self.assertEqual('users/3/temp/talk.wav', fields.get('file' + DESIGNATION_SUFFIX))
                self.assertNotIn('file', fields, 'aucun fichier téléversé pour une désignation')
                self.assertEqual([], json.loads(ctx.eval('JSON.stringify(batchTested)')),
                                 'une désignation n’est jamais testée comme lot (pas de contenu)')

    def test_a_file_a_port_takes_is_never_read_as_a_lot(self):
        """Fabien, 2026-12-15 : « Un .txt fourni au synthesizer sur son port work […] doit être pris
        comme un texte, pas comme un lot. On a fait 2 ports séparés justement pour retirer
        l'ambiguïté. » Le fichier de lot a son onglet ; seul ce qu'aucun port ne prend se lit comme
        lot (un texte posé sur une zone d'images)."""
        for scope in ('single', 'each'):
            with self.subTest(batch_scope=scope):
                ctx = self._import(f", batchScope: '{scope}'")
                ctx.eval("el('fi', '.txt,.pdf');"
                         "api.handleFiles([{name: 'discours.txt', type: 'text/plain', size: 4}]);")
                self.assertEqual([], json.loads(ctx.eval('JSON.stringify(batchTested)')),
                                 'the work port takes it: a work file, never a lot')
                ctx.eval("el('fi', 'image/*');"
                         "api.handleFiles([{name: 'prompts.txt', type: 'text/plain', size: 4}]);")
                self.assertEqual(['prompts.txt'], json.loads(ctx.eval('JSON.stringify(batchTested)')),
                                 'no port takes it: its structure is read')

    def test_a_real_file_still_goes_as_a_file(self):
        """Contre-épreuve : le dépôt ordinaire est inchangé."""
        ctx = self._import()
        ctx.eval("api.handleFiles([{name: 'a.wav', type: 'audio/wav', size: 4}]);")
        fields = dict(json.loads(ctx.eval('JSON.stringify(posted)'))[0])
        self.assertEqual('FILE:a.wav', fields.get('file'))
        self.assertNotIn('file' + DESIGNATION_SUFFIX, fields)

    def test_in_attach_mode_a_designation_joins_the_port(self):
        ctx = self._import(", attach: ['port']")
        ctx.eval("api.handleDesignations([{path: 'users/3/temp/melody.wav', type: 'audio/wav'}]);")
        self.assertEqual([['port', 'users/3/temp/melody.wav']],
                         json.loads(ctx.eval('JSON.stringify(attached)')))
        self.assertEqual([], json.loads(ctx.eval('JSON.stringify(posted)')),
                         'en mode attache, rien ne part avant la création')

    def _on_a_card(self, depot):
        """`attach: 'card'` (2026-10-19) sur une card dont la forme d'entrée est `depot` : une
        désignation audio, et ce qui en sort — `[ports qui l'ont reçue, requêtes envoyées]`. Les
        ports se lisent par la brique de la card, chargée comme sur la page."""
        ctx = self._import(", attach: 'card'")
        self._load_slots(ctx)
        ctx.eval("var card = fakeCard('" + depot + "', [fakePane('melody', 'file', 'port')]);"
                 "elements.dz.closest = function () { return card; };"
                 "api.handleDesignations([{path: 'users/3/temp/melody.wav', type: 'audio/wav'}]);")
        return json.loads(ctx.eval('JSON.stringify([attached, posted.length])'))

    #: Une card v4 sans navigateur : des panes qui répondent à `getAttribute`, une card qui ne rend
    #: que ceux que le sélecteur des ports FICHIER retient (le live et le lot n'en sont pas).
    FAKE_CARD = """
    function fakePane(port, kind, input, id) { var a = {'data-port-pane': port, 'data-port-kind': kind,
      'data-port-input': input || null}; return {id: id || '', getAttribute: function (k) { return k in a ? a[k] : null; }}; }
    function fakeCard(depot, panes) { var card = {
      getAttribute: function (k) { return k === 'data-wama-depot' ? depot : null; },
      querySelectorAll: function (sel) { return sel === '[data-port-pane][data-port-kind="file"]'
        ? panes.filter(function (p) { return p.getAttribute('data-port-kind') === 'file'; }) : []; } };
      card.closest = function () { return card; }; return card; }
    """

    def _load_slots(self, ctx):
        """La brique de la card (`wama-input-slots.js`), SERVIE, sur le faux document."""
        ctx.eval("document.querySelectorAll = function () { return []; };" + self.FAKE_CARD)
        ctx.eval((SERVED / 'common/js/wama-input-slots.js').read_text(encoding='utf-8'))

    def test_the_card_brick_lists_its_file_ports_in_order(self):
        """`WamaInputSlots.filePorts` (2026-10-20) : un port par onglet FICHIER qui porte un input,
        dans l'ordre de la card — depuis un élément de la card, la card, ou `document` ; rien hors
        d'une card."""
        ctx = _mini_racer(self)
        ctx.eval(FAKE_ENV)
        self._load_slots(ctx)
        got = json.loads(ctx.eval(
            "var card = fakeCard('attache', [fakePane('live', 'live'), fakePane('prompt_file', 'file', 'pf', 'pfPane'),"
            " fakePane('work_audio', 'file', 'wa'), fakePane('lot', 'lot'), fakePane('orphan', 'file')]);"
            "var inside = {closest: function () { return card; }};"
            "var outside = {closest: function () { return null; }};"
            "var page = {querySelectorAll: card.querySelectorAll};"
            "JSON.stringify([WamaInputSlots.filePorts(inside), WamaInputSlots.filePorts(card),"
            " WamaInputSlots.filePorts(page), WamaInputSlots.filePorts(outside), WamaInputSlots.filePorts(null)]);"))
        expected = [{'id': 'prompt_file', 'inputId': 'pf', 'zoneId': 'pfPane'},
                    {'id': 'work_audio', 'inputId': 'wa'}]
        self.assertEqual([expected, expected, expected, [], []], got)

    def test_the_card_ports_are_read_by_the_card_brick_only(self):
        """Une seule lecture des onglets de la card hors de sa brique : `filePorts`. L'envoi
        (`addToQueue`), le dépôt qui se joint (`WamaImport`), le réglage lié à un port
        (`wama-params`), l'avatarizer et le composer relevaient chacun les panes (2026-10-20).
        Jumelles du bac à sable exclues : elles se régénèrent."""
        from wama.common.app_registry import APP_CATALOG
        twins = {app for app, spec in APP_CATALOG.items()
                 if spec.get('generated_from') or spec.get('sandbox')}
        offenders = []
        for base in ('wama', 'wama_lab', 'wama_data'):
            for path in (ROOT / base).rglob('*'):
                if (path.suffix not in ('.js', '.html') or 'node_modules' in path.parts
                        or twins & set(path.parts)):
                    continue
                if path.name == 'wama-input-slots.js':
                    continue
                text = path.read_text(encoding='utf-8', errors='replace')
                if re.search(r"querySelector(All)?\(\s*['\"][^'\"]*\[data-port-pane", text):
                    offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual([], offenders)

    def test_on_an_attach_card_the_file_joins_the_port_the_card_offers(self):
        attached, posted = self._on_a_card('attache')
        self.assertEqual([['port', 'users/3/temp/melody.wav']], attached)
        self.assertEqual(0, posted, 'rien ne part avant « Ajouter »')

    def test_on_a_card_whose_drop_creates_the_same_import_sends_it(self):
        """Contre-épreuve : la même instance, sur une card « cree », envoie à la vue d'upload."""
        attached, posted = self._on_a_card('cree')
        self.assertEqual([], attached)
        self.assertEqual(1, posted)

    # ── LE GESTE EXPLICITE (2026-11-25, décision de Fabien) ─────────────────────────────────────
    # Les huit apps dont le dépôt créait déclarent leur voie d'import SANS `attach` (vue d'upload,
    # champs, suite) : sur leur card v4 — qui joint désormais partout —, le dépôt remplit le port et
    # « Ajouter à la file » envoie ce que le dépôt envoyait.

    def _entry_card(self, extra_cfg='', owner='import'):
        """Une instance déclarée comme celles des apps dont le dépôt créait, construite SUR sa card
        v4 : `[ports joints, requêtes envoyées, options passées à addToQueue ou null]`."""
        ctx = _mini_racer(self)
        ctx.eval(FAKE_ENV)
        self._load_slots(ctx)
        ctx.eval("var addBtn = {id: 'card-add'}; var wired = null;"
                 "WamaApp.addToQueue = function (o) { wired = o; return function () {}; };"
                 "el('dz'); el('fi', 'audio/*'); el('port', 'audio/*');"
                 "var card = fakeCard('attache', [fakePane('work_audio', 'file', 'fi')]);"
                 "card.querySelector = function (sel) {"
                 "  return (sel === '[data-entry-add=\"import\"]' && '" + owner + "' === 'import') ? addBtn : null; };"
                 "elements.dz.closest = function () { return card; };"
                 "elements.fi.closest = function () { return card; };")
        base = (SERVED / 'common/js/wama-app-base.js').read_text(encoding='utf-8')
        ctx.eval(''.join(re.search(r'\n  function ' + n + r'\(.*?\n  }\n', base, re.S).group(0)
                         for n in ('responseIds', 'postWithProgress'))
                 + "WamaApp.responseIds = responseIds; WamaApp.postWithProgress = postWithProgress;")
        ctx.eval((SERVED / 'common/js/wama-import.js').read_text(encoding='utf-8'))
        ctx.eval("var after = []; var api = WamaImport({uploadUrl: '/up/', consolidateUrl: '/lot/',"
                 " csrfToken: 't', dropZoneId: 'dz', fileInputId: 'fi',"
                 " extraFields: function (fd) { fd.append('output_format', 'mp3'); },"
                 " afterImport: function (ids, r) { after.push(ids); }" + extra_cfg + "});")
        return ctx

    def test_on_an_entry_card_a_drop_joins_the_port_and_sends_nothing(self):
        ctx = self._entry_card()
        ctx.eval("api.handleDesignations([{path: 'users/3/temp/talk.wav', type: 'audio/wav'}]);")
        self.assertEqual([['fi', 'users/3/temp/talk.wav']], json.loads(ctx.eval('JSON.stringify(attached)')))
        self.assertEqual(0, ctx.eval('posted.length'), 'un dépôt ne crée plus rien : « Ajouter » crée')

    def test_a_file_no_port_admits_is_refused_never_sent(self):
        ctx = self._entry_card()
        ctx.eval("var said = []; WamaApp.toast = function (m, l) { said.push(l); };"
                 "api.handleFiles([{name: 'notes.pdf', type: 'application/pdf'}]);")
        self.assertEqual(0, ctx.eval('posted.length'))
        self.assertEqual(['warning'], json.loads(ctx.eval('JSON.stringify(said)')))

    def test_the_card_add_button_sends_what_the_drop_sent(self):
        ctx = self._entry_card()
        got = json.loads(ctx.eval(
            "var fd = new FormData(); wired.extraFields(fd); wired.afterAdded([4, 5], [{}]);"
            "JSON.stringify({url: wired.url, button: wired.button === addBtn, ports: wired.ports,"
            " field: wired.portOptions.fi.field, together: wired.together, lot: wired.consolidateUrl,"
            " fields: fd.entries, after: after});"))
        self.assertEqual({'url': '/up/', 'button': True, 'ports': 'card', 'field': 'work_audio',
                          'together': False, 'lot': '/lot/', 'fields': [['output_format', 'mp3']],
                          'after': [[4, 5]]}, got)

    def test_a_multiple_import_sends_all_its_files_in_one_request(self):
        """Le reader : son serveur range le lot lui-même (`multiple`), sous l'id du PORT."""
        ctx = self._entry_card(", multiple: true")
        self.assertEqual(['work_audio', True], json.loads(ctx.eval(
            "JSON.stringify([wired.portOptions.fi.field, wired.together])")))

    def test_the_file_goes_under_its_port_id_and_off_a_card_under_its_old_name(self):
        """The file field is the card's PORT id (`fileField`, read by `WamaInputSlots.filePorts`,
        2026-11-27) — the contract of the add tool of the assistant and the Studio ; the page posted
        `file` / `files`. Off a v4 card (no port tab holds the input), the historical name stays."""
        ctx = self._entry_card()
        self.assertEqual('work_audio', ctx.eval('wired.portOptions.fi.field'))
        ctx.eval("elements.fi.closest = function () { return null; };"
                 "WamaImport({uploadUrl: '/up/', csrfToken: 't', dropZoneId: 'dz', fileInputId: 'fi'});")
        self.assertEqual('file', ctx.eval('wired.portOptions.fi.field'))
        ctx.eval("elements.fi.closest = function () { return card; };"
                 "WamaImport({uploadUrl: '/up/', csrfToken: 't', dropZoneId: 'dz', fileInputId: 'fi',"
                 " fieldName: 'media'});")
        self.assertEqual('media', ctx.eval('wired.portOptions.fi.field'), 'a given fieldName wins')

    def _ready_card(self):
        """Une card dont l'obligation est `[["work_audio"]]`, ses boutons, et `WamaInputSlots.checkReady`."""
        ctx = _mini_racer(self)
        ctx.eval(FAKE_ENV)
        self._load_slots(ctx)
        ctx.eval("el('fi', 'audio/*');"
                 "var add = {disabled: false, title: '', attrs: {}, hasAttribute: function (k) { return k in this.attrs; },"
                 "  setAttribute: function (k, v) { this.attrs[k] = v; }, removeAttribute: function (k) { delete this.attrs[k]; }};"
                 "var launch = {disabled: false, title: '', attrs: {'data-entry-launch': ''},"
                 "  hasAttribute: add.hasAttribute, setAttribute: add.setAttribute, removeAttribute: add.removeAttribute};"
                 "var pane = {dataset: {portInput: 'fi', portPane: 'work_audio'}, querySelector: function () { return null; }};"
                 "var card = {getAttribute: function (k) { return k === 'data-wama-needs' ? '[[\"work_audio\"]]' : null; },"
                 "  querySelector: function (sel) {"
                 "    if (sel === '[data-entry-add]') return add;"
                 "    if (sel === '[data-port-pane=\"work_audio\"][data-port-kind=\"file\"]') return pane;"
                 "    return null; },"
                 "  querySelectorAll: function () { return [add, launch]; }};")
        return ctx

    def test_add_and_launch_wait_for_the_obligation_then_activate(self):
        ctx = self._ready_card()
        self.assertEqual([False, True, True], json.loads(ctx.eval(
            "JSON.stringify([WamaInputSlots.checkReady(card), add.disabled, launch.disabled])")))
        self.assertIn('work_audio', ctx.eval('add.title'), 'le bouton dit ce qui manque')
        self.assertEqual([True, False, False], json.loads(ctx.eval(
            "elements.fi.files = [{name: 'a.wav'}];"
            "JSON.stringify([WamaInputSlots.checkReady(card), add.disabled, launch.disabled])")))

    def test_a_text_content_is_given_by_its_typing_or_by_its_file(self):
        """Un CONTENU texte (`work_text`, 2026-11-26) a la saisie ET son onglet de fichiers sous le
        même port : l'un OU l'autre remplit l'obligation (`portFilled`)."""
        ctx = self._ready_card()
        ctx.eval("var typed = {value: ''};"
                 "var content = {getAttribute: function (k) { return k === 'data-wama-needs' ? '[[\"work_text\"]]' : null; },"
                 "  querySelector: function (sel) {"
                 "    if (sel === '[data-entry-add]') return add;"
                 "    if (sel === '[data-port-prompt=\"work_text\"]') return typed;"
                 "    if (sel === '[data-port-pane=\"work_text\"][data-port-kind=\"file\"]') return pane;"
                 "    return null; },"
                 "  querySelectorAll: function () { return [add, launch]; }};")
        self.assertFalse(ctx.eval('WamaInputSlots.checkReady(content)'), 'rien saisi, rien versé')
        self.assertTrue(ctx.eval("typed.value = 'Bonjour à tous.'; WamaInputSlots.checkReady(content)"),
                        'saisi')
        self.assertTrue(ctx.eval("typed.value = ''; elements.fi.files = [{name: 'texte.docx'}];"
                                 "WamaInputSlots.checkReady(content)"), 'versé')

    # ── UN DOCUMENT DÉPOSÉ SUR LA CELLULE DE SAISIE (2026-12-15, décision de Fabien) ─────────────
    # Le geste commun de toute card (`wama-input-slots.js`, `wireDocumentDrop`) : une consigne, ou
    # un contenu que l'app ne prend qu'en saisie, reçoit le TEXTE du document (`common:document_text`) ;
    # un contenu qui se verse (son onglet de fichiers existe) reçoit le document TEL QUEL.

    def _typing_cell(self, port, with_pane):
        ctx = _mini_racer(self)
        ctx.eval(FAKE_ENV)
        self._load_slots(ctx)
        ctx.eval(
            "var fetched = []; var said = []; var injected = []; var inputs = 0; var reply = {ok: true,"
            " data: {text: '  Le texte du document.\\n'}};"
            "WamaApp.toast = function (m) { said.push(m); };"
            "WamaApp.csrfToken = function () { return 'tok'; };"
            "WamaApp.injectFiles = function (input, files) {"
            "  injected.push([input.id, files.map(function (f) { return f.name; })]); return true; };"
            "window.Event = function (t) { this.type = t; };"
            "window.fetch = function (url, o) { fetched.push([url, o.method, o.body.entries, o.headers['X-CSRFToken']]);"
            "  return Promise.resolve({ok: reply.ok, json: function () { return Promise.resolve(reply.data); }}); };"
            "var listeners = {};"
            "var field = {value: '', getAttribute: function (k) { return k === 'data-port-prompt' ? '" + port + "' : null; },"
            "  addEventListener: function (t, f) { (listeners[t] = listeners[t] || []).push(f); },"
            "  dispatchEvent: function (e) { if (e.type === 'input') inputs++; }};"
            "el('wt', '.txt,.md,.pdf,.docx');"
            "var pane = {dataset: {portInput: 'wt', portPane: '" + port + "'}, querySelector: function () { return null; }};"
            "var cell = {dataset: {}, getAttribute: function () { return null; },"
            "  querySelector: function (sel) {"
            "    return (" + ('true' if with_pane else 'false') + " && sel === '[data-port-pane=\"" + port
            + "\"][data-port-kind=\"file\"]') ? pane : null; },"
            "  querySelectorAll: function (sel) {"
            "    return (sel === 'textarea[data-port-prompt]' || sel === '[data-port-prompt], [data-port-url]') ? [field] : []; }};"
            "WamaInputSlots.wire(cell);"
            "function drop(files) { var ev = {dataTransfer: {files: files, types: ['Files']},"
            "  prevented: false, stopped: false,"
            "  preventDefault: function () { this.prevented = true; }, stopPropagation: function () { this.stopped = true; }};"
            "  listeners.drop.forEach(function (f) { f(ev); }); return ev; }")
        return ctx

    def test_a_document_on_the_instruction_cell_pours_its_text_never_a_lot(self):
        ctx = self._typing_cell('prompt', with_pane=False)
        ev = json.loads(ctx.eval("var ev = drop([{name: 'consigne.docx', type: ''}]);"
                                 "JSON.stringify([ev.prevented, ev.stopped, fetched, injected]);"))
        self.assertEqual([True, True], ev[:2], 'le dépôt ne va ni au navigateur ni aux zones de la card')
        self.assertEqual([['/common/api/document-text/', 'POST', [['file', 'FILE:consigne.docx']], 'tok']], ev[2])
        self.assertEqual([], ev[3])
        # la réponse se règle entre deux `eval` (V8)
        self.assertEqual(['Le texte du document.', 1, []],
                         json.loads(ctx.eval('JSON.stringify([field.value, inputs, said])')))

    def test_a_document_on_a_content_cell_that_is_poured_joins_its_port_as_is(self):
        ctx = self._typing_cell('work_text', with_pane=True)
        got = json.loads(ctx.eval("drop([{name: 'texte.docx', type: ''}]);"
                                  "JSON.stringify([injected, fetched, field.value]);"))
        self.assertEqual([[['wt', ['texte.docx']]], [], ''], got)

    def test_a_content_cell_typed_only_receives_the_text_like_an_instruction(self):
        """L'avatarizer : son `work_text` ne se verse pas (`typed_only`) — aucun onglet de
        fichiers ; le document y verse son texte, comme sur une consigne."""
        ctx = self._typing_cell('work_text', with_pane=False)
        ctx.eval("drop([{name: 'discours.pdf', type: 'application/pdf'}]);")
        self.assertEqual([1, [], 'Le texte du document.'], json.loads(
            ctx.eval('JSON.stringify([fetched.length, injected, field.value])')))

    def test_a_drop_without_files_is_left_to_the_other_bricks(self):
        """Un dépôt interne (gestionnaire de fichiers) ne porte aucun fichier : il passe."""
        ctx = self._typing_cell('prompt', with_pane=False)
        self.assertEqual([False, False, 0], json.loads(ctx.eval(
            "var ev = drop([]); JSON.stringify([ev.prevented, ev.stopped, fetched.length]);")))

    def test_several_documents_take_the_first_and_say_so(self):
        ctx = self._typing_cell('prompt', with_pane=False)
        ctx.eval("drop([{name: 'a.txt'}, {name: 'b.txt'}]);")
        got = json.loads(ctx.eval('JSON.stringify([fetched.map(function (f) { return f[2]; }), said])'))
        self.assertEqual([[[['file', 'FILE:a.txt']]]], got[:1])
        self.assertEqual(1, len(got[1]))
        self.assertIn('a.txt', got[1][0])

    def test_a_document_the_port_turns_down_is_neither_joined_nor_read(self):
        ctx = self._typing_cell('work_text', with_pane=True)
        ctx.eval("window.WamaImport = {accepts: function (input, f) { return /\\.(txt|docx)$/.test(f.name); }};"
                 "drop([{name: 'image.png', type: 'image/png'}]);")
        got = json.loads(ctx.eval('JSON.stringify([injected, fetched, said.length])'))
        self.assertEqual([[], [], 1], got)

    def test_a_document_the_reader_cannot_read_keeps_the_cell_and_says_why(self):
        ctx = self._typing_cell('prompt', with_pane=False)
        ctx.eval("field.value = 'déjà saisi'; reply = {ok: false, data: {error: 'Format non lu comme texte : .zip'}};"
                 "drop([{name: 'archive.zip'}]);")
        got = json.loads(ctx.eval('JSON.stringify([field.value, said])'))
        self.assertEqual('déjà saisi', got[0])
        self.assertEqual(1, len(got[1]))
        self.assertIn('.zip', got[1][0])

    def test_a_held_capture_fills_the_live_port_and_its_release_empties_it(self):
        """Le port « En direct » (2026-11-29) : une SOURCE à la place du fichier de travail — sa
        capture tenue (`holdLive`) remplit l'obligation `[work_audio, live]`, comme un fichier ;
        la vider la retire. Rien n'est envoyé : la brique n'envoie jamais."""
        ctx = self._ready_card()
        ctx.eval("var live = {dataset: {portPane: 'live', portKind: 'live'}, classList: {on: false,"
                 "  toggle: function (c, v) { this.on = v; }}, closest: function () { return speak; }};"
                 "var speak = {getAttribute: function (k) { return k === 'data-wama-needs' ? '[[\"work_audio\", \"live\"]]' : null; },"
                 "  querySelector: function (sel) {"
                 "    if (sel === '[data-entry-add]') return add;"
                 "    if (sel === '[data-port-pane=\"work_audio\"][data-port-kind=\"file\"]') return pane;"
                 "    if (sel === '[data-port-pane=\"live\"][data-port-kind=\"live\"]') return live;"
                 "    if (sel === '[data-port-pane][data-port-kind=\"live\"]') return live;"
                 "    return null; },"
                 "  querySelectorAll: function () { return [add, launch]; }};"
                 "var button = {closest: function () { return speak; }};")
        self.assertFalse(ctx.eval('WamaInputSlots.checkReady(speak)'), 'ni fichier ni capture')
        ctx.eval("WamaInputSlots.holdLive(button, {url: '/live/', fields: [['text', 'bonjour']]});")
        self.assertEqual([False, True, '/live/'], json.loads(ctx.eval(
            "JSON.stringify([add.disabled, live.classList.on, WamaInputSlots.heldLive(button).url])")))
        ctx.eval("WamaInputSlots.holdLive(button, null);")
        self.assertEqual([True, None], json.loads(ctx.eval(
            "JSON.stringify([add.disabled, WamaInputSlots.heldLive(button)])")))

    def test_a_starting_capture_wakes_the_result_zone_of_its_card(self):
        """La zone du résultat en direct (2026-12-01) : repliée dans la file tant que rien n'est
        capté, la capture qui démarre la montre (`wakeResult`) — la zone de SA card, trouvée par le
        bouton cliqué ; une card sans zone ne lève rien."""
        ctx = self._ready_card()
        ctx.eval("var zone = {classList: {idle: true, remove: function (c) { if (c === 'is-idle') this.idle = false; }}};"
                 "var host = {querySelector: function (sel) { return sel === '[data-wama-live-result]' ? zone : null; }};"
                 "var speak = {closest: function () { return host; }};"
                 "var bare = {closest: function () { return {querySelector: function () { return null; }}; }};")
        self.assertTrue(ctx.eval('WamaInputSlots.resultZone(speak) === zone'))
        self.assertTrue(ctx.eval('WamaInputSlots.wakeResult(speak) === zone && zone.classList.idle === false'))
        self.assertTrue(ctx.eval('WamaInputSlots.wakeResult(bare) === null'))

    def test_a_page_holds_its_card_for_a_reason_of_its_own_on_top_of_the_obligation(self):
        """`hold` (2026-12-25) : la raison propre à la page (l'appariement de l'imager) s'AJOUTE à
        l'obligation des ports, et se lève avec `''`. Jusque-là une page qui câblait son envoi
        n'était pas jugée du tout : composer, imager et synthesizer offraient « Ajouter » et
        « Lancer » sans rien de fourni."""
        ctx = self._ready_card()
        ctx.eval("var node = {closest: function () { return card; }};")
        state = ("JSON.stringify([add.disabled, launch.disabled, add.title.indexOf('modèle') !== -1,"
                 " add.title.indexOf('fournir') !== -1])")
        ctx.eval("WamaInputSlots.hold(node, 'Ce modèle attend une image');")
        self.assertEqual([True, True, False, True], json.loads(ctx.eval(state)), 'le manque passe devant')
        ctx.eval("elements.fi.files = [{name: 'a.wav'}]; WamaInputSlots.checkReady(card);")
        self.assertEqual([True, True, True, False], json.loads(ctx.eval(state)), 'fourni, encore retenu')
        ctx.eval("WamaInputSlots.hold(node, '');")
        self.assertEqual([False, False, False, False], json.loads(ctx.eval(state)))

    def test_a_page_that_wires_its_own_add_keeps_it(self):
        """Contre-épreuve : `data-entry-add="page"` (imager, composer…) — la voie d'import ne câble rien."""
        ctx = self._entry_card(owner='page')
        self.assertTrue(ctx.eval('wired === null'))

    def test_a_card_finds_its_import_route_by_either_id(self):
        ctx = self._import()
        self.assertTrue(ctx.eval("WamaImport.forElement('dz') === api && WamaImport.forElement('fi') === api"))
        self.assertTrue(ctx.eval("WamaImport.forElement('nowhere') === null"))

    def test_the_media_picker_is_reachable_from_window(self):
        """Mesuré au navigateur le 2026-09-28 : `const MediaPicker` n'était PAS `window.MediaPicker`
        — la tuile Médiathèque de la v4 et le bouton de `wama-modes.js` sortaient en silence."""
        ctx = _mini_racer(self)
        src = (SERVED / 'common/js/media-picker.js').read_text(encoding='utf-8')
        ctx.eval('var window = this;' + src)
        self.assertTrue(ctx.eval("typeof window.MediaPicker === 'object' && "
                                 "typeof window.MediaPicker.open === 'function'"))

    def test_the_suffix_is_the_same_in_javascript_and_python(self):
        for rel in ('common/js/wama-import.js', 'common/js/wama-app-base.js'):
            src = (SERVED / rel).read_text(encoding='utf-8')
            found = re.findall(r"DESIGNATION_SUFFIX = '([^']+)'", src)
            self.assertEqual([DESIGNATION_SUFFIX], found, rel)
        # Même miroir pour « garder aussi dans mon RAG » d'un port de contexte (2026-12-02).
        from wama.common.utils.media_paths import KEEP_RAG_SUFFIX
        src = (SERVED / 'common/js/wama-app-base.js').read_text(encoding='utf-8')
        self.assertEqual([KEEP_RAG_SUFFIX], re.findall(r"KEEP_RAG_SUFFIX = '([^']+)'", src))

    def test_append_file_and_input_post_a_file_or_a_designation(self):
        ctx = _mini_racer(self)
        src = (SERVED / 'common/js/wama-app-base.js').read_text(encoding='utf-8')
        pieces = [re.search(r"\n  const DESIGNATION_SUFFIX = '[^']+';", src).group(0)]
        for name in ('designationOf', 'appendFile', 'appendInput'):
            body = re.search(r'\n  function ' + name + r'\(.*?\n  }\n', src, re.S)
            self.assertIsNotNone(body, f'`{name}` a disparu ou changé de forme')
            pieces.append(body.group(0))
        ctx.eval('function FormData() { this.e = []; }'
                 'FormData.prototype.append = function (k, v) { this.e.push([k, v.name || v]); };'
                 + ''.join(pieces))
        got = json.loads(ctx.eval(
            "var a = new FormData(); appendFile(a, 'audio_input', {name: 'x.wav'});"
            "var b = new FormData(); appendFile(b, 'audio_input', {name: 'y.wav', designation: 'users/1/temp/y.wav'});"
            "var c = new FormData(); appendInput(c, {dataset: {designatedPath: 'users/1/temp/z.png'}, files: []}, 'reference_image');"
            "var d = new FormData(); var none = appendInput(d, {dataset: {}, files: []}, 'reference_image');"
            "JSON.stringify([a.e, b.e, c.e, d.e, none]);"))
        self.assertEqual([['audio_input', 'x.wav']], got[0])
        self.assertEqual([['audio_input' + DESIGNATION_SUFFIX, 'users/1/temp/y.wav']], got[1])
        self.assertEqual([['reference_image' + DESIGNATION_SUFFIX, 'users/1/temp/z.png']], got[2])
        self.assertEqual([], got[3])
        self.assertFalse(got[4], 'un port vide ne poste rien et le dit')
