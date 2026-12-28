"""PLUSIEURS FICHIERS SUR UN PORT D'UNE CARD « ATTACHE » = UN LOT (2026-11-03, signalé par Fabien).

La règle est celle de `CARD_DESIGN §11.11 G` : plusieurs fichiers de travail déposés d'un coup font
un lot, une card mère et ses filles. Elle ne tenait que sur les cards dont le dépôt CRÉE. Sur une
card qui JOINT (composer, avatarizer, imager), deux défauts se suivaient :
  * `WamaImport` posait les fichiers un par un dans le port, chacun remplaçant le précédent ;
  * `WamaApp.addToQueue` ne postait que le premier de l'input — le sélecteur de fichiers, lui,
    y mettait bien les N, que la card affichait, pour n'en créer qu'un.

Ce qui se vérifie ici, sur les briques SERVIES, avec V8 (`AGENTS.md` §JS). ⚠ `py_mini_racer` n'est
installé que dans venv_win : ces tests-là SKIPPENT sous venv_linux. Le contrat de câblage, lui,
tourne partout.
"""
import json
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import reverse

ROOT = Path(settings.BASE_DIR)
SERVED = ROOT / 'staticfiles'

#: Un navigateur minimal : inputs de port, `DataTransfer`, évènements observés.
FAKE_ENV = """
var window = this; var changes = []; var toasts = [];
var elements = {};
function DataTransfer() { var list = []; this.items = { add: function (f) { list.push(f); } }; this.files = list; }
function CustomEvent(type, init) { this.type = type; this.detail = (init || {}).detail; }
function Event(type) { this.type = type; }
function FormData() { this.entries = []; }
FormData.prototype.append = function (k, v) { this.entries.push([k, (v && v.name) ? 'FILE:' + v.name : v]); };
FormData.prototype.set = FormData.prototype.append;
FormData.prototype.has = function (k) { return this.entries.some(function (e) { return e[0] === k; }); };
function el(id, accept, multiple) { return elements[id] = { id: id, dataset: {}, files: [], multiple: !!multiple,
  value: '', getAttribute: function (k) { return k === 'accept' ? (accept || '') : null; },
  addEventListener: function () {}, querySelector: function () { return null; },
  querySelectorAll: function () { return []; },
  dispatchEvent: function (e) { changes.push(id); } }; }
var document = { readyState: 'complete', getElementById: function (id) { return elements[id] || null; },
                 addEventListener: function () {}, querySelectorAll: function () { return []; },
                 querySelector: function () { return null; } };
window.location = { reloaded: 0, reload: function () { this.reloaded += 1; } };
window.setTimeout = function (f) { f(); };
"""


def _mini_racer(test):
    try:
        from py_mini_racer import MiniRacer
    except ImportError:
        test.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter les briques')
    return MiniRacer()


def _function(src, name):
    """Le corps d'une fonction de `wama-app-base.js`, au niveau de son module."""
    body = re.search(r'\n  function ' + name + r'\(.*?\n  }\n', src, re.S)
    if body is None:
        raise AssertionError(f'`{name}` a disparu ou changé de forme')
    return body.group(0)


class DepositOnAPortTest(SimpleTestCase):
    """`WamaImport`, mode attache : ce que le port TIENT après le dépôt."""

    def _route(self, zone_multiple=True):
        ctx = _mini_racer(self)
        ctx.eval(FAKE_ENV)
        # La brique de l'envoi fournit `designateInto` / `injectFiles` réels à celle du dépôt.
        base = (SERVED / 'common/js/wama-app-base.js').read_text(encoding='utf-8')
        ctx.eval("function toast(m, l) { toasts.push([l, m]); }"
                 + ''.join(_function(base, n) for n in ('keptByPort', 'designateInto', 'designationOf',
                                                        'designationsOf', 'clearDesignation', 'inputEntries',
                                                        'injectFiles'))
                 + "window.WamaApp = {designateInto: designateInto, injectFiles: injectFiles,"
                   " keptByPort: keptByPort, designationsOf: designationsOf, inputEntries: inputEntries,"
                   " toast: toast};")
        ctx.eval((SERVED / 'common/js/wama-import.js').read_text(encoding='utf-8'))
        ctx.eval(f"el('zone'); el('work', 'audio/*', {'true' if zone_multiple else 'false'}); el('score', '.abc');"
                 "var api = WamaImport({csrfToken: 't', dropZoneId: 'zone', fileInputId: 'work',"
                 " attach: ['work', 'score']});")
        return ctx

    @staticmethod
    def _held(ctx, port='work'):
        return json.loads(ctx.eval(f"JSON.stringify(WamaApp.inputEntries(elements.{port})"
                                   ".map(function (e) { return e.name; }))"))

    AUDIOS = "[{name: 'a.mp3', type: 'audio/mpeg'}, {name: 'b.mp3', type: 'audio/mpeg'}, {name: 'c.mp3', type: 'audio/mpeg'}]"

    def test_every_dropped_file_stays_on_the_port(self):
        """LE défaut signalé : de trois fichiers glissés, seul le dernier restait."""
        ctx = self._route()
        ctx.eval(f'api.handleFiles({self.AUDIOS});')
        self.assertEqual(['a.mp3', 'b.mp3', 'c.mp3'], self._held(ctx))

    def test_the_port_is_told_once_not_once_per_file(self):
        ctx = self._route()
        ctx.eval(f'api.handleFiles({self.AUDIOS});')
        self.assertEqual(['work'], json.loads(ctx.eval('JSON.stringify(changes)')))

    def test_every_file_dragged_from_the_tree_stays_on_the_port(self):
        """Le même geste depuis l'arbre de WAMA : des DÉSIGNATIONS, et le même défaut."""
        ctx = self._route()
        ctx.eval("api.handleDesignations([{path: 'users/1/a.mp3', type: 'audio/mpeg'},"
                 " {path: 'users/1/b.mp3', type: 'audio/mpeg'}]);")
        self.assertEqual(['a.mp3', 'b.mp3'], self._held(ctx))

    def test_a_single_file_port_keeps_the_first_and_names_the_others(self):
        """Contre-épreuve : un port sans `multiple` (une référence, un résultat existant — son jeton
        ne déclare pas `multi`) tient UN fichier, et ne perd rien en silence."""
        ctx = self._route()
        ctx.eval("api.handleFiles([{name: 'x.abc'}, {name: 'y.abc'}]);")
        self.assertEqual(['x.abc'], self._held(ctx, 'score'))
        toasts = json.loads(ctx.eval('JSON.stringify(toasts)'))
        self.assertEqual(1, len(toasts))
        self.assertIn('y.abc', toasts[0][1])

    def test_files_of_two_natures_each_reach_their_port(self):
        ctx = self._route()
        ctx.eval("api.handleFiles([{name: 'a.mp3', type: 'audio/mpeg'}, {name: 'x.abc'},"
                 " {name: 'b.mp3', type: 'audio/mpeg'}]);")
        self.assertEqual(['a.mp3', 'b.mp3'], self._held(ctx))
        self.assertEqual(['x.abc'], self._held(ctx, 'score'))


class LabelInTheZoneTest(SimpleTestCase):
    """A label placed in a deposit zone ticks its box ; it never opens the picker (seen in the browser
    with the Reader's former « un seul document » box, 2026-11-10)."""

    FAKE_DOM = """
    var window = this; var picked = 0; var handlers = {};
    function node(tag, id) { return { tagName: tag.toUpperCase(), id: id || '', dataset: {}, children: [],
      parent: null, files: [], getAttribute: function () { return null; },
      appendChild: function (c) { c.parent = this; this.children.push(c); return c; },
      addEventListener: function (t, f) { handlers[this.id + ':' + t] = f; },
      closest: function (sel) { var tags = sel.split(',').map(function (s) { return s.trim().toUpperCase(); });
        for (var n = this; n; n = n.parent) { if (tags.indexOf(n.tagName) >= 0) return n; } return null; },
      click: function () { if (this.id === 'work') picked += 1; } }; }
    var elements = { zone: node('div', 'zone'), work: node('input', 'work') };
    var document = { readyState: 'complete', createElement: function (t) { return node(t); },
      getElementById: function (id) { return elements[id] || null; },
      addEventListener: function () {}, querySelectorAll: function () { return []; },
      querySelector: function () { return null; } };
    """

    def _picked(self, tag):
        ctx = _mini_racer(self)
        ctx.eval(self.FAKE_DOM)
        ctx.eval((SERVED / 'common/js/wama-import.js').read_text(encoding='utf-8'))
        ctx.eval("WamaImport({csrfToken: 't', dropZoneId: 'zone', fileInputId: 'work'});"
                 f"handlers['zone:click']({{target: elements.zone.appendChild(node('{tag}'))}});")
        return ctx.eval('picked')

    def test_a_label_does_not_open_the_picker_and_the_zone_still_does(self):
        self.assertEqual(0, self._picked('label'))
        self.assertEqual(1, self._picked('span'), 'the guard lets the labels through, not the zone')


class OneCardSwitchTest(SimpleTestCase):
    """« Une seule card », the switch of the deposit zone (`_one_card_switch.html`, 2026-12-28)."""

    def _wants(self, sets, names, checked=True):
        """What the real brick answers for a port holding `names`, its switch drawn by its own render."""
        ctx = _mini_racer(self)
        ctx.eval(FAKE_ENV)
        ctx.eval((SERVED / 'common/js/wama-input-slots.js').read_text(encoding='utf-8'))
        ctx.eval("""
        var hidden = true;
        var input = {checked: %s};
        var box = {getAttribute: function () { return %s; }, querySelector: function () { return input; },
          classList: {toggle: function (c, on) { hidden = on; }, contains: function () { return hidden; }}};
        var pane = {querySelector: function (s) { return s === '[data-one-card-box]' ? box : null; }};
        box.classList.toggle('d-none', !WamaInputSlots.goTogether(box, %s));
        """ % (json.dumps(checked), json.dumps(sets), json.dumps([{'name': n} for n in names])))
        return ctx.eval('WamaInputSlots.wantsOneCard(pane)')

    def test_only_files_that_go_together_may_make_one_card(self):
        sets = '.jpg,.pdf,.png;.mp4'
        self.assertTrue(self._wants(sets, ['a.PNG', 'b.pdf']))
        self.assertFalse(self._wants(sets, ['a.png', 'b.mp4']), 'two families : the switch is not shown')
        self.assertFalse(self._wants(sets, ['a.png', 'b.pdf'], checked=False))
        self.assertTrue(self._wants('', ['a.glb', 'b.mp4']), 'a card that keeps its files takes them all')

    def test_each_card_shows_the_switch_exactly_where_its_port_gathers(self):
        """Every app and domain, on the RENDERED card : a port that gathers has its switch, no other."""
        from django.template.loader import render_to_string
        from wama.common.app_registry import APP_CATALOG
        from wama.common.templatetags.wama_actions import input_slots
        from wama.common.utils.app_modes import get_domains
        shown = hidden = 0
        for app in APP_CATALOG:
            for domain in [d['id'] for d in get_domains(app)] or ['']:
                with self.subTest(app=app, domain=domain):
                    slots = [s for s in input_slots(app, domain=domain) if s['group'] == 'travail']
                    page = render_to_string('common/_new_item_card_v4.html', {
                        'app_id': app, 'domain': domain, 'file_input_id': 'f', 'drop_zone_id': 'z',
                        'folder_input_id': 'd', 'formats_label': 'x', 'batch_template_url': '/tpl/'})
                    expected = sum(bool(s['gathering']) for s in slots)
                    self.assertEqual(expected, page.count('data-one-card-box'))
                    self.assertEqual(sum(bool(s['gathering'] and s['one_card']) for s in slots),
                                     page.count('data-one-card checked'))
                    shown += expected
                    hidden += len(slots) - expected
        self.assertTrue(shown and hidden, 'both cases must be read')


class AddToQueueTest(SimpleTestCase):
    """`WamaApp.addToQueue` : N fichiers sur un port, N créations puis UN regroupement."""

    #: Les réponses de la vue d'ajout, dans l'ordre ; le reste du module est bouchonné.
    STUBS = """
    var global = window; var calls = []; var nextId = 40; var refuse = {};
    function toast(m, l) { toasts.push([l, m]); }
    function csrfToken() { return 't'; }
    function jsonOrExplain(r) { return r.json(); }
    function csrfFetch(url, token, init) {
      var fields = init.body ? init.body.entries : []; calls.push([url, fields]);
      var file = fields.filter(function (e) { return e[0] === 'work_audio'; })[0];
      var name = file ? file[1] : '';
      if (refuse[name]) return Promise.resolve({ok: false, status: 400,
        json: function () { return Promise.resolve({error: refuse[name]}); }});
      return Promise.resolve({ok: true, status: 200, json: function () {
        return Promise.resolve(url === '/add/' ? {id: nextId++} : {consolidated: true}); }});
    }
    window.WamaParams = {read: function () { return {duration: '90', model: 'm'}; }};
    """

    def _submit(self, setup, opts='', call='submit();'):
        ctx = _mini_racer(self)
        ctx.eval(FAKE_ENV + self.STUBS)
        base = (SERVED / 'common/js/wama-app-base.js').read_text(encoding='utf-8')
        ctx.eval(re.search(r"\n  const DESIGNATION_SUFFIX = '[^']+';", base).group(0)
                 + ''.join(_function(base, n) for n in ('designationOf', 'designationsOf', 'clearDesignation',
                                                        'inputEntries', 'jsonOrReason', 'appendFile', 'appendInput', 'getUrl', 'responseIds',
                                                        'postWithProgress', 'uploadProgress', 'uploadProgressDone',
                                                        'startCreated', 'addToQueue')))
        ctx.eval("el('work', 'audio/*', true); el('score', '.abc'); el('prompt'); el('host');"
                 "elements.prompt.value = 'jazz';"
                 "elements.prompt.dataset = {};" + setup)
        ctx.eval("var submit = addToQueue({url: '/add/', csrfToken: 't', prompt: {inputId: 'prompt', field: 'prompt'},"
                 " paramsHostId: 'host', ports: [{inputId: 'work', field: 'work_audio'},"
                 " {inputId: 'score', field: 'work_score'}], onAdded: function () { window.added = true; }"
                 + opts + "}); " + call)
        return ctx

    LOT = ", consolidateUrl: '/lot/'"
    TWO_FILES = "elements.work.files = [{name: 'a.mp3'}, {name: 'b.mp3'}];"

    @staticmethod
    def _calls(ctx):
        return json.loads(ctx.eval('JSON.stringify(calls)'))

    def test_two_files_make_two_elements_grouped_into_a_lot(self):
        ctx = self._submit(self.TWO_FILES, self.LOT)
        calls = self._calls(ctx)
        self.assertEqual(['/add/', '/add/', '/lot/'], [c[0] for c in calls])
        files = [[e[1] for e in c[1] if e[0] == 'work_audio'] for c in calls[:2]]
        self.assertEqual([['FILE:a.mp3'], ['FILE:b.mp3']], files, 'un fichier par élément, dans l’ordre')
        self.assertEqual([['ids', 40], ['ids', 41]], calls[2][1])
        self.assertEqual(1, ctx.eval('window.location.reloaded'), 'la card mère est rendue par le serveur')

    def test_the_prompt_and_settings_are_shared_by_the_lot(self):
        calls = self._calls(self._submit(self.TWO_FILES, self.LOT))
        for call in calls[:2]:
            fields = dict(map(tuple, call[1]))
            self.assertEqual('jazz', fields['prompt'])
            self.assertEqual('m', fields['model'])

    def test_a_lot_of_designations_posts_each_path(self):
        ctx = self._submit("elements.work.dataset = {designatedPath: 'users/1/a.mp3', designatedName: 'a.mp3',"
                           " designatedRest: JSON.stringify([{path: 'users/1/b.mp3', name: 'b.mp3'}])};", self.LOT)
        calls = self._calls(ctx)
        self.assertEqual(['/add/', '/add/', '/lot/'], [c[0] for c in calls])
        self.assertEqual(['users/1/a.mp3', 'users/1/b.mp3'],
                         [dict(map(tuple, c[1]))['work_audio__designated'] for c in calls[:2]])

    def test_a_refused_file_does_not_stop_the_others_and_is_named(self):
        ctx = self._submit("refuse['FILE:a.mp3'] = 'trop long';"
                           "elements.work.files = [{name: 'a.mp3'}, {name: 'b.mp3'}, {name: 'c.mp3'}];", self.LOT)
        calls = self._calls(ctx)
        self.assertEqual(['/add/', '/add/', '/add/', '/lot/'], [c[0] for c in calls])
        self.assertEqual(2, len(calls[3][1]), 'le lot regroupe ce qui a été créé')
        errors = [m for level, m in json.loads(ctx.eval('JSON.stringify(toasts)')) if level == 'error']
        self.assertEqual(1, len(errors))
        self.assertIn('a.mp3', errors[0])
        self.assertIn('trop long', errors[0])

    def test_everything_refused_keeps_the_page_and_the_files(self):
        ctx = self._submit("refuse['FILE:a.mp3'] = refuse['FILE:b.mp3'] = 'non';" + self.TWO_FILES, self.LOT)
        self.assertEqual(0, ctx.eval('window.location.reloaded'))
        self.assertNotIn('/lot/', [c[0] for c in self._calls(ctx)])

    def test_a_view_that_returns_no_id_is_told_not_grouped_silently(self):
        """Vécu sur l'imager (`generation_id`) : `undefined` partait au regroupement, qui répondait
        « rien à regrouper » — N cards isolées, sans un mot. Sans identifiant, on le DIT."""
        ctx = self._submit("csrfFetch = function (url, token, init) { calls.push([url, init.body.entries]);"
                           " return Promise.resolve({ok: true, status: 200, json: function () {"
                           " return Promise.resolve({generation_id: 3}); }}); };" + self.TWO_FILES, self.LOT)
        self.assertEqual(['/add/', '/add/'], [c[0] for c in self._calls(ctx)], 'aucun regroupement à vide')
        warnings = [m for level, m in json.loads(ctx.eval('JSON.stringify(toasts)')) if level == 'warning']
        self.assertEqual(1, len(warnings))
        self.assertIn('lot', warnings[0])
        self.assertEqual(1, ctx.eval('window.location.reloaded'), 'les éléments existent : la page les montre')

    SCORES = "elements.score.multiple = true; elements.score.files = [{name: 'x.abc'}, {name: 'y.abc'}];"

    def test_several_files_on_a_second_work_port_make_the_lot_too(self):
        """Fabien, 2026-11-18 : « glisser plusieurs partitions » — le lot vient du port qui tient
        plusieurs fichiers, quel qu'il soit ; le fichier de l'autre port est commun à chaque élément."""
        calls = self._calls(self._submit(self.SCORES + "elements.work.files = [{name: 'a.mp3'}];", self.LOT))
        self.assertEqual(['/add/', '/add/', '/lot/'], [c[0] for c in calls])
        posted = [{k: v for k, v in c[1] if k in ('work_audio', 'work_score')} for c in calls[:2]]
        self.assertEqual([{'work_audio': 'FILE:a.mp3', 'work_score': 'FILE:x.abc'},
                          {'work_audio': 'FILE:a.mp3', 'work_score': 'FILE:y.abc'}], posted)

    def test_two_ports_each_holding_several_files_post_nothing_and_say_why(self):
        """Rien ne dit comment apparier deux listes : refusé avant tout envoi — la règle de l'outil
        d'ajout de l'assistant (`tool_api._arrival`)."""
        ctx = self._submit(self.SCORES + self.TWO_FILES, self.LOT)
        self.assertEqual([], self._calls(ctx))
        errors = [m for level, m in json.loads(ctx.eval('JSON.stringify(toasts)')) if level == 'error']
        self.assertEqual(1, len(errors))
        self.assertIn('work_audio', errors[0])
        self.assertIn('work_score', errors[0])

    URL_OPTS = ", ports: [{inputId: 'work', field: 'work_audio', urlInputId: 'url'}]"

    def test_the_url_goes_to_the_source_the_card_states_on_its_field(self):
        """2026-11-23 : une card qui JOINT pose sur son champ URL la source de `WAMA_INGEST`
        (`data-port-url-field`, gabarit v4) — l'app n'a plus à la redire en `urlField`."""
        ctx = self._submit("el('url'); elements.url.value = 'https://example.org/a.wav';"
                           "elements.url.dataset = {portUrlField: 'source_url'};", self.URL_OPTS)
        calls = self._calls(ctx)
        self.assertEqual(['/add/'], [c[0] for c in calls])
        self.assertEqual('https://example.org/a.wav', dict(map(tuple, calls[0][1])).get('source_url'))

    def test_a_url_with_nowhere_to_go_is_refused_and_said(self):
        """Contre-épreuve : ni `urlField` ni source déclarée — rien ne part, le motif est dit."""
        ctx = self._submit("el('url'); elements.url.value = 'https://example.org/a.wav';", self.URL_OPTS)
        self.assertEqual([], self._calls(ctx))
        errors = [m for level, m in json.loads(ctx.eval('JSON.stringify(toasts)')) if level == 'error']
        self.assertEqual(1, len(errors))

    # ── LE GESTE EXPLICITE (2026-11-25, décision de Fabien) : « Lancer » crée PUIS lance ──────────
    START = ", startUrl: '/start/0/'"

    def test_launch_creates_then_starts_the_element(self):
        ctx = self._submit("elements.work.files = [{name: 'a.mp3'}];", self.LOT + self.START, call='submit(true);')
        self.assertEqual(['/add/', '/start/40/'], [c[0] for c in self._calls(ctx)])
        self.assertTrue(ctx.eval('window.added !== true'), 'la page se recharge : la card est rendue « en cours »')
        self.assertEqual(1, ctx.eval('window.location.reloaded'))

    def test_launch_starts_every_element_of_the_lot_after_grouping_it(self):
        ctx = self._submit(self.TWO_FILES, self.LOT + self.START, call='submit(true);')
        self.assertEqual(['/add/', '/add/', '/lot/', '/start/40/', '/start/41/'], [c[0] for c in self._calls(ctx)])

    def test_add_alone_starts_nothing(self):
        """Contre-épreuve : « Ajouter à la file » n'appelle jamais la route ▶."""
        ctx = self._submit(self.TWO_FILES, self.LOT + self.START)
        self.assertEqual(['/add/', '/add/', '/lot/'], [c[0] for c in self._calls(ctx)])

    def test_together_sends_every_file_in_one_request(self):
        """Le reader : `together` — une requête, le serveur range le lot ; aucun regroupement."""
        calls = self._calls(self._submit(self.TWO_FILES, self.LOT + ", together: true"))
        self.assertEqual(['/add/'], [c[0] for c in calls])
        self.assertEqual(['FILE:a.mp3', 'FILE:b.mp3'], [v for k, v in calls[0][1] if k == 'work_audio'])

    def test_one_card_sends_every_file_together_and_says_so(self):
        """« Une seule card » (2026-12-28) : one request, the choice posted, no lot — even for an app
        whose files would otherwise be created one by one."""
        switch = "window.WamaInputSlots = {wantsOneCard: function () { return %s; }, heldLive: function () {}};"
        calls = self._calls(self._submit(switch % 'true' + self.TWO_FILES, self.LOT))
        self.assertEqual(['/add/'], [c[0] for c in calls])
        self.assertEqual(['FILE:a.mp3', 'FILE:b.mp3'], [v for k, v in calls[0][1] if k == 'work_audio'])
        self.assertEqual('1', dict(map(tuple, calls[0][1])).get('one_card'))
        calls = self._calls(self._submit(switch % 'false' + self.TWO_FILES, self.LOT))
        self.assertEqual(['/add/', '/add/', '/lot/'], [c[0] for c in calls], 'switch off : the lot, as before')
        self.assertNotIn('one_card', dict(map(tuple, calls[0][1])))

    # ── LE PORT « EN DIRECT » (2026-11-29) : la capture que la card tient part à SA route ─────────
    LIVE = ("var fakeCard = {dataset: {}, querySelector: function () { return null; }};"
            "el('btn'); elements.btn.closest = function () { return fakeCard; };"
            "window.WamaInputSlots = {held: {url: '/live/', fields: [['audio', {name: 'realtime.webm'},"
            " 'realtime.webm'], ['text', 'bonjour']]}, heldLive: function () { return this.held; },"
            " holdLive: function (node, held) { this.held = held; }, refresh: function () {}};")

    def test_a_held_capture_goes_to_its_route_with_the_fields_of_the_card(self):
        ctx = self._submit(self.LIVE, ", button: elements.btn")
        calls = self._calls(ctx)
        self.assertEqual(['/live/'], [c[0] for c in calls], "la capture part à sa route, pas à la vue d'ajout")
        fields = dict(map(tuple, calls[0][1]))
        self.assertEqual('FILE:realtime.webm', fields['audio'])
        self.assertEqual('bonjour', fields['text'])
        self.assertEqual('m', fields['model'], 'avec les réglages de la card')
        self.assertTrue(ctx.eval('window.WamaInputSlots.held === null'), 'le port est vidé après l’ajout')
        self.assertTrue(ctx.eval('window.added === true'))

    def test_a_capture_and_a_file_together_post_nothing_and_say_why(self):
        """Contre-épreuve : deux sources pour un élément — refusé avant tout envoi, la capture gardée."""
        ctx = self._submit(self.LIVE + "elements.work.files = [{name: 'a.mp3'}];", ", button: elements.btn")
        self.assertEqual([], self._calls(ctx))
        errors = [m for level, m in json.loads(ctx.eval('JSON.stringify(toasts)')) if level == 'error']
        self.assertEqual(1, len(errors))
        self.assertTrue(ctx.eval('window.WamaInputSlots.held !== null'))

    def test_after_added_receives_the_ids_whatever_the_view_answers(self):
        """La suite de la voie d'import (`afterImport`) reçoit les identifiants lus TOLÉRANTS
        (`responseIds`) : `job_id` du converter, `created` du reader."""
        ctx = self._submit("csrfFetch = function (url, token, init) { calls.push([url, init.body.entries]);"
                           " return Promise.resolve({ok: true, status: 200, json: function () {"
                           " return Promise.resolve({created: [{id: 8}, {id: 9}]}); }}); };"
                           "elements.work.files = [{name: 'a.mp3'}];",
                           ", afterAdded: function (ids) { window.afterIds = ids; }")
        self.assertEqual([8, 9], json.loads(ctx.eval('JSON.stringify(window.afterIds)')))
        self.assertTrue(ctx.eval('window.added !== true'), '`afterAdded` prime sur `onAdded`')

    def test_a_single_file_is_still_one_element_without_a_lot(self):
        """Contre-épreuve : le geste ordinaire ne change pas — sa card s'insère, sans rechargement."""
        ctx = self._submit("elements.work.files = [{name: 'a.mp3'}];", self.LOT)
        self.assertEqual(['/add/'], [c[0] for c in self._calls(ctx)])
        self.assertTrue(ctx.eval('window.added === true'))
        self.assertEqual(0, ctx.eval('window.location.reloaded'))


class WiringTest(SimpleTestCase):
    """Une app dont la card joint et porte un port `multiple` DÉCLARE sa route de regroupement :
    sans elle, le dépôt de N fichiers ferait N cards isolées, sans un mot."""

    ADOPTERS = {'composer': 'wama/composer/static/composer/js/index.js',
                'avatarizer': 'wama/avatarizer/static/avatarizer/js/index.js',
                'imager': 'wama/imager/static/imager/js/input_card.js',
                # Forme MIXTE : son dépôt créait, il JOINT depuis le geste explicite (2026-11-25) —
                # le bouton de la page envoie donc aussi le fichier (relevé à la revérification du
                # 2026-11-26 : il ne postait que le texte, un fichier déposé ne créait plus rien).
                'synthesizer': 'wama/synthesizer/static/synthesizer/js/index.js'}

    def test_each_app_passes_its_consolidate_route(self):
        for app, rel in self.ADOPTERS.items():
            with self.subTest(app=app):
                src = (ROOT / rel).read_text(encoding='utf-8')
                call = src[src.index('WamaApp.addToQueue({'):]
                self.assertRegex(call[:call.index('onAdded') if 'onAdded' in call else 1500], r'consolidateUrl:')
                self.assertTrue(reverse(f'{app}:consolidate'))

    def test_each_page_add_sends_the_ports_its_card_holds(self):
        """Un dépôt JOINT partout (geste explicite) : le bouton qu'une page câble envoie les ports de
        la card (`ports: 'card'` ou leur liste) — sinon le fichier déposé n'arrive jamais."""
        for app, rel in self.ADOPTERS.items():
            with self.subTest(app=app):
                src = (ROOT / rel).read_text(encoding='utf-8')
                call = src[src.index('WamaApp.addToQueue({'):]
                self.assertRegex(call[:call.index('onAdded') if 'onAdded' in call else 1500], r'\bports:')

    def test_every_success_of_the_imager_add_view_returns_the_common_id(self):
        """Ses cinq branches répondent chacune à la main : une seule sans `id` et son mode ne
        forme plus de lot."""
        src = (ROOT / 'wama/imager/views.py').read_text(encoding='utf-8')
        answers = re.findall(r"'success': True,\s*(?:'id': generation\.id,[^\n]*\s*)?'generation_id'", src)
        self.assertEqual(5, len(answers), 'le nombre de branches a changé : relire ce test')
        self.assertTrue(all("'id': generation.id" in a for a in answers), answers)

    def test_the_generator_emits_it_too(self):
        from wama.common.manifests.codegen import templates_gen
        src = Path(templates_gen.__file__).read_text(encoding='utf-8')
        call = src[src.index('WamaApp.addToQueue({{'):]
        self.assertIn('consolidateUrl:', call[:call.index('}});')])

    TOUCHED = ('common/js/wama-import.js', 'common/js/wama-app-base.js', 'common/js/wama-input-slots.js',
               'common/js/wama-params.js', 'composer/js/index.js', 'avatarizer/js/index.js',
               'imager/js/input_card.js', 'studio/js/wama-studio-entry.js', 'filemanager/js/filemanager.js',
               'synthesizer/js/index.js')

    def test_the_served_copies_match_their_sources(self):
        for rel in self.TOUCHED:
            source = ROOT / 'wama' / rel.split('/')[0] / 'static' / rel
            with self.subTest(module=rel):
                self.assertEqual(source.read_bytes(), (SERVED / rel).read_bytes())

    def test_the_touched_modules_parse(self):
        ctx = _mini_racer(self)
        for rel in self.TOUCHED:
            with self.subTest(module=rel):
                ctx.eval('(function(){' + (SERVED / rel).read_text(encoding='utf-8') + '\n})')

    def test_the_studio_keeps_every_designation_of_its_main_port(self):
        """La modale du Studio retient ce que le port tient, pas sa seule première désignation."""
        src = (ROOT / 'wama/studio/static/studio/js/wama-studio-entry.js').read_text(encoding='utf-8')
        self.assertIn('WamaApp.designationsOf(input)', src)
        self.assertNotIn('WamaApp.designationOf(input) : null', src)
