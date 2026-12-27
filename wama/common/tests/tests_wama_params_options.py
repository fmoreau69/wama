"""Les options d'un select GÉNÉRÉ par WamaParams — un seul rendu, et un signal quand elles changent.

Deux défauts de la brique commune, mesurés dans V8 sur le fichier servi le 2026-09-22 :
  • le rendu SYNCHRONE et la recharge ASYNCHRONE avaient chacun leur rendu d'option ; le
    synchrone ne lisait pas les options en PAIRE `[valeur, libellé]` (la forme de
    `get_voice_groups`) : trois voix rendaient trois `<option value="">` vides, sans
    `data-language`, jusqu'à ce que la recharge les répare ;
  • la recharge remplaçait les options sans que les filtres de WamaModelCaps ne se rejouent —
    ils ne le font que sur un changement du select de MODÈLE : voix masquées et ⚠ de langue
    perdus quand la recharge arrivait après eux.

Même patron que `common/tests/tests_queue_dnd.py` : V8 embarqué (`py_mini_racer`), DOM simulé.
⚠ `py_mini_racer` n'est installé que dans venv_win : ces tests SKIPPENT sous venv_linux.

⚠ Identifiants en anglais, noms de tests compris ; commentaires et docstrings en français.
"""
import json
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

JS_DIR = Path(settings.BASE_DIR) / 'wama/common/static/common/js'
SERVED_DIR = Path(settings.BASE_DIR) / 'staticfiles/common/js'

GROUPS = [
    {"key": "default", "group": "Voix par défaut", "options": [["default", "Voix par défaut"]]},
    {"key": "reference", "group": "Français — Adulte", "options": [["sa_3", "Homme 1"]],
     "attributes": {"sa_3": {"language": "fr"}}},
    {"key": "mine", "group": "Mes voix (clonage)", "options": [["ua_7", "Ma voix"]],
     "attributes": {"ua_7": {"language": "en"}}},
]
PARAM = {"name": "voice_preset", "type": "select", "options_source": "voices", "dom_id": "voice_preset"}
FAKE_DOM = """
var window = this; var global = this; var events = [];
function CustomEvent(t) { this.type = t; } function Event(t) { this.type = t; }
var fakeSelect = { innerHTML: '', value: 'sa_3', parentNode: null,
  options: [{ value: 'sa_3', dataset: {}, textContent: 'Homme 1', selected: true }], _l: {},
  addEventListener: function (t, f) { (this._l[t] = this._l[t] || []).push(f); },
  dispatchEvent: function (e) { events.push(e.type); (this._l[e.type] || []).forEach(function (f) { f(e); }); } };
var fakeModel = { value: 'synthesizer:kokoro', addEventListener: function () {} };
var document = { getElementById: function (id) { return id === 'voice_preset' ? fakeSelect
                                            : id === 'tts_model' ? fakeModel : null; },
                 querySelectorAll: function () { return []; }, addEventListener: function () {} };
var fetched = null;
function fetch() { return Promise.resolve({ json: function () { return Promise.resolve(fetched); } }); }
function box() { return { innerHTML: '', querySelectorAll: function () { return []; },
                          querySelector: function () { return null; }, addEventListener: function () {} }; }
"""
OPTION = re.compile(r'<option value="([^"]*)"[^>]*?(?: data-language="([^"]*)")?>([^<]*)</option>')


class WamaParamsOptionsTest(SimpleTestCase):

    def setUp(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')
        self.ctx = MiniRacer()
        self.ctx.eval(FAKE_DOM)
        self.ctx.eval((JS_DIR / 'wama-params.js').read_text(encoding='utf-8'))
        self.ctx.eval((JS_DIR / 'wama-model-caps.js').read_text(encoding='utf-8'))
        self.ctx.eval('fetched = %s;' % json.dumps({'groups': GROUPS}))

    def _render(self):
        """Rend le champ par le schéma : markup SYNCHRONE du conteneur, puis la recharge
        asynchrone remplit `fakeSelect` (le `fetch` simulé se résout dans la même évaluation)."""
        return self.ctx.eval(
            "(function(){ var b = box(); WamaParams.render(b, [%s], { context: 'panel',"
            " optionsResolver: function(){ return %s; } }); return b.innerHTML; })()"
            % (json.dumps(PARAM), json.dumps(GROUPS)))

    def test_the_synchronous_render_reads_option_pairs_and_their_attributes(self):
        """Le cas mesuré : trois voix rendaient trois options VIDES."""
        html = self._render()
        self.assertEqual([('default', '', 'Voix par défaut'), ('sa_3', 'fr', 'Homme 1'),
                          ('ua_7', 'en', 'Ma voix')], OPTION.findall(html))
        self.assertEqual(['default', 'reference', 'mine'], re.findall(r'data-group-key="([^"]*)"', html))

    def test_both_render_paths_produce_the_same_options(self):
        sync_html = self._render()
        async_html = self.ctx.eval('fakeSelect.innerHTML')
        self.assertEqual(OPTION.findall(sync_html), OPTION.findall(async_html))
        self.assertIn('data-group-key="mine"', async_html)

    def test_a_refill_announces_itself_and_replays_the_filters(self):
        self.ctx.eval("var replays = 0; WamaModelCaps.init({ modelSelectId: 'tts_model',"
                      " source: 'synthesizer', meta: { 'synthesizer:kokoro': {} },"
                      " filters: [{ selectId: 'voice_preset',"
                      " hideOption: function () { replays++; return false; } }] });")
        before = self.ctx.eval('replays')
        self.ctx.eval('events = [];')
        self._render()
        self.assertEqual('wama:options-filled,change', self.ctx.eval("events.join(',')"))
        self.assertGreater(self.ctx.eval('replays'), before,
                           "une recharge des options doit rejouer les filtres qui les annotent")


class SingleOptionRendererTest(SimpleTestCase):

    def test_wama_params_has_a_single_option_renderer(self):
        """La garde de non-retour : un second `'<option value="'` recréerait deux rendus qui
        divergent — exactement le défaut du 22/09."""
        src = (JS_DIR / 'wama-params.js').read_text(encoding='utf-8')
        self.assertEqual(1, src.count("'<option value=\"'"))

    def test_the_served_copies_match_their_source(self):
        for name in ('wama-params.js', 'wama-model-caps.js'):
            served = SERVED_DIR / name
            if served.exists():
                self.assertEqual((JS_DIR / name).read_bytes(), served.read_bytes(), name)


class RadioNameTest(SimpleTestCase):
    """A radio setting has ONE `name` per button (2026-09-27). The renderer wrote `name="<id>"` and
    then the identity attribute — `name="<param>"` in a modal — and the browser keeps the FIRST:
    a radio setting of a modal was posted as `wp-item-<param>`, which the server never reads
    (measured on the anonymizer's mode; the transcriber worked around it with `radio_name`)."""

    def setUp(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')
        self.ctx = MiniRacer()
        self.ctx.eval(FAKE_DOM)
        self.ctx.eval((JS_DIR / 'wama-params.js').read_text(encoding='utf-8'))

    def _inputs(self, param, context):
        html = self.ctx.eval("(function(){ var b = box(); WamaParams.render(b, [%s], { context: '%s' });"
                             " return b.innerHTML; })()" % (json.dumps(param), context))
        return re.findall(r'<input[^>]*type="radio"[^>]*>', html)

    def test_a_modal_radio_posts_under_the_setting_name_once(self):
        param = {"name": "target_mode", "type": "radio",
                 "choices": [["classes", "Classes"], ["description", "Description"]]}
        inputs = self._inputs(param, 'item')
        self.assertEqual(2, len(inputs))
        for tag in inputs:
            self.assertEqual(['target_mode'], re.findall(r'\bname="([^"]*)"', tag), tag)

    def test_a_declared_legacy_name_still_wins(self):
        """Counter-check: the transcriber's `radio_name` keeps working, alone."""
        param = {"name": "summary_type", "type": "radio",
                 "radio_name": {"panel": "globalSummaryType", "item": "summary_type_legacy"},
                 "choices": [["structured", "Structuré"], ["meeting", "Réunion"]]}
        for tag in self._inputs(param, 'item'):
            self.assertEqual(['summary_type_legacy'], re.findall(r'\bname="([^"]*)"', tag), tag)
        for tag in self._inputs(param, 'panel'):
            self.assertEqual(['globalSummaryType'], re.findall(r'\bname="([^"]*)"', tag), tag)
            self.assertIn('data-param="summary_type"', tag)


MODE_DOM = """
var window = this; var global = this; var urls = [];
function CustomEvent(t) { this.type = t; } function Event(t) { this.type = t; }
var modelSelect = { innerHTML: '', value: '', selectedIndex: -1, parentNode: null, options: [],
  addEventListener: function () {}, dispatchEvent: function () {} };
var modeField = { type: 'hidden', value: 'description' };
var container = { _l: {},
  querySelectorAll: function (sel) { return sel.indexOf('target_mode') >= 0 ? [modeField] : []; },
  querySelector: function () { return null; },
  addEventListener: function (t, f) { (this._l[t] = this._l[t] || []).push(f); } };
var document = { getElementById: function (id) { return id === 'model_menu' ? modelSelect : null; },
                 querySelectorAll: function () { return []; }, addEventListener: function () {} };
var pending = [];
function fetch(u) { urls.push(u); return new Promise(function (res) { pending.push({ u: u, res: res }); }); }
function answer(i, groups) { pending[i].res({ json: function () { return Promise.resolve({ groups: groups }); } }); }
"""
MODE_PARAM = {"name": "model_to_use", "type": "select", "dom_id": "model_menu", "contexts": ["panel"],
              "options_source": "catalog", "options_query": {"source": "anonymizer", "task": "detect,segment"},
              "options_mode": {"app": "anonymizer", "domain": "image_video", "field": "target_mode"}}


class ModeBoundMenuTest(SimpleTestCase):
    """A catalogue menu bounded by the element's MODE (`Param.options_mode`, 2026-09-27)."""

    def setUp(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')
        self.ctx = MiniRacer()
        self.ctx.eval(MODE_DOM)
        self.ctx.eval((JS_DIR / 'wama-params.js').read_text(encoding='utf-8'))
        self.ctx.eval("WamaParams.bindOptionSources(container, [%s], 'panel');" % json.dumps(MODE_PARAM))

    def test_the_request_carries_the_mode_read_in_the_same_container(self):
        url = self.ctx.eval('urls[0]')
        self.assertIn('mode=description', url)
        self.assertIn('app=anonymizer', url)
        self.assertIn('domain=image_video', url)

    def test_a_mode_change_reloads_and_a_stale_answer_never_fills_the_menu(self):
        """Measured in the browser: the answer of the FIRST request (other mode) could arrive
        last and put back a list that did not match the mode."""
        self.ctx.eval("modeField.value = 'classes';"
                      "container._l.change.forEach(function (f) { f({ target: { matches: function () { return true; } } }); });")
        self.assertIn('mode=classes', self.ctx.eval('urls[urls.length - 1]'))
        self.ctx.eval("answer(1, [{ options: [['yolo:a.pt', 'A']] }]);")   # the current one
        self.ctx.eval("answer(0, [{ options: [['sam3', 'SAM3']] }]);")     # the stale one, late
        self.assertIn('yolo:a.pt', self.ctx.eval('modelSelect.innerHTML'))
        self.assertNotIn('sam3', self.ctx.eval('modelSelect.innerHTML'))


BIND_DOM = """
var window = this; var global = this; var urls = [];
function CustomEvent(t) { this.type = t; } function Event(t) { this.type = t; }
// Un <select> qui se comporte comme le vrai : ses options viennent de son `innerHTML`, une valeur
// absente des options le laisse sans sélection (`selectedIndex` -1, valeur '').
var modelSelect = (function () {
  var html = '', opts = [], index = -1;
  var s = { parentNode: null, addEventListener: function () {}, dispatchEvent: function () {} };
  Object.defineProperty(s, 'innerHTML', { get: function () { return html; }, set: function (v) {
    html = v; opts = (v.match(/<option value="[^"]*"/g) || []).map(function (o) {
      return { value: o.slice(15, -1), hasAttribute: function () { return false; }, getAttribute: function () { return null; } }; }); index = -1; } });
  Object.defineProperty(s, 'options', { get: function () { return opts; } });
  Object.defineProperty(s, 'selectedIndex', { get: function () { return index; },
    set: function (i) { index = i; } });
  Object.defineProperty(s, 'value', {
    get: function () { return index >= 0 ? opts[index].value : ''; },
    set: function (v) { index = opts.map(function (o) { return o.value; }).indexOf(String(v)); } });
  return s;
})();
var container = { querySelectorAll: function () { return []; }, querySelector: function () { return null; },
                  addEventListener: function () {} };
var document = { getElementById: function (id) { return id === 'model_menu' ? modelSelect : null; },
                 querySelectorAll: function () { return []; }, addEventListener: function () {} };
var pending = [];
function fetch(u, o) { urls.push(u); return new Promise(function (res) { pending.push({ u: u, res: res, opts: o }); }); }
function answer(i, groups) { pending[i].res({ json: function () { return Promise.resolve({ groups: groups }); } }); }
"""
BIND_PARAM = {"name": "model", "type": "select", "dom_id": "model_menu", "contexts": ["panel"],
              "options_source": "catalog", "options_query": {"task": "upscale"}, "options_auto": True}
BIND_OPTIONS = [{"options": [["auto", "Auto"], ["app:a", "A"], ["app:b", "B"]]}]


class OneBindingPerSelectTest(SimpleTestCase):
    """Un select de catalogue n'est lié qu'UNE fois (2026-10-11).

    Un volet GÉNÉRÉ lie ses selects à son `render`, avec la valeur à reprendre (préférence de
    l'utilisateur) ; puis l'inspecteur (`initFromSchema`) relie les selects `catalog` du volet —
    pensé pour les volets rendus serveur. La seconde liaison relançait la requête, et sa réponse,
    seule retenue, remplissait SANS cette valeur : le select retombait sur « auto ». Mesuré au
    navigateur sur le volet généré du synthesizer (« auto » 2 fois sur 2 sans la garde, la valeur
    mémorisée avec)."""

    def setUp(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')
        self.ctx = MiniRacer()
        self.ctx.eval(BIND_DOM)
        self.ctx.eval((JS_DIR / 'wama-params.js').read_text(encoding='utf-8'))

    def _bind(self, values=None, only=None):
        self.ctx.eval("WamaParams.bindOptionSources(container, [%s], 'panel', %s, %s);"
                      % (json.dumps(BIND_PARAM), only or 'null', json.dumps(values)))

    def test_the_inspector_binding_after_the_render_keeps_the_value_asked(self):
        self._bind(values={'model': 'app:b'})                       # le render du volet
        self._bind(only="function (p) { return p.options_source === 'catalog'; }")   # l'inspecteur
        self.ctx.eval('for (var i = 0; i < pending.length; i++) answer(i, %s);' % json.dumps(BIND_OPTIONS))
        self.assertEqual(1, self.ctx.eval('urls.length'), 'un select lié deux fois refait sa requête')
        self.assertEqual('app:b', self.ctx.eval('modelSelect.value'))

    def test_a_single_binding_still_fills_and_selects(self):
        """Contre-épreuve : une seule liaison, la valeur demandée est reprise."""
        self._bind(values={'model': 'app:a'})
        self.ctx.eval('answer(0, %s);' % json.dumps(BIND_OPTIONS))
        self.assertEqual('app:a', self.ctx.eval('modelSelect.value'))


#: The same select, where an option can be ADDED — how a menu holds a value whose list is not there.
HELD_DOM = BIND_DOM + """
var posted = [], console = {warn: function () {}}, said = [], WamaApp = {toast: function (m) { said.push(m); }};
document.createElement = function () { return {attrs: {}, value: '', textContent: '',
  setAttribute: function (n, v) { this.attrs[n] = v; }, hasAttribute: function (n) { return n in this.attrs; },
  getAttribute: function (n) { return this.attrs[n] || null; },
  remove: function () { var at = modelSelect.options.indexOf(this), i = modelSelect.selectedIndex;
    modelSelect.options.splice(at, 1); if (i === at) modelSelect.selectedIndex = -1; }}; };
modelSelect.appendChild = function (o) { this.options.push(o); };
modelSelect.tagName = 'SELECT'; modelSelect.type = 'select-one'; modelSelect.dataset = {};
modelSelect.getAttribute = function (n) { return n === 'name' ? 'model' : null; };
modelSelect.dispatchEvent = function (e) { posted.push(e.type + (e.wamaGesture ? '!' : '')); };
var form = {_l: {}, _wpCapApply: [], addEventListener: function (t, f) { (this._l[t] = this._l[t] || []).push(f); },
  querySelector: function () { return null; },
  querySelectorAll: function (s) { return (s === '[name],[data-param]' || s === 'select') ? [modelSelect]
    : s.indexOf('target_mode') >= 0 ? [{type: 'hidden', value: mode}] : []; }}, mode = 'description';
function fail(i) { pending[i].res({ok: false, status: 500}); }
function label() { return modelSelect.options[modelSelect.selectedIndex].textContent; }
function tell(type, more) { var e = {type: type, target: {matches: function () { return true; }}};
  for (var k in more || {}) e[k] = more[k];
  (form._l[type] || []).forEach(function (f) { f(e); }); }
"""


class MenuWithoutItsListTest(SimpleTestCase):
    """2026-12-27 : a menu whose list did not come fell back on its first option, and the next setting touched
    saved it with the others. It holds the stored value instead, and what it does not know is not posted."""

    def setUp(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')
        self.ctx = MiniRacer()
        self.ctx.eval(HELD_DOM)
        self.ctx.eval((JS_DIR / 'wama-params.js').read_text(encoding='utf-8'))

    def _bind(self, values=None, param=BIND_PARAM):
        self.ctx.eval("WamaParams.bindOptionSources(form, [%s], 'panel', null, %s);"
                      % (json.dumps(param), json.dumps(values)))

    def _fail(self, i=0):
        self.ctx.eval('fail(%d);' % i)
        for _ in range(4):
            self.ctx.eval('0')

    def _read(self):
        return json.loads(self.ctx.eval('JSON.stringify(WamaParams.read(form))'))

    def test_the_stored_value_is_held_while_the_list_comes_then_kept(self):
        self._bind({'model': 'app:b'})
        self.assertEqual({'model': 'app:b'}, self._read(), 'saved before its list came')
        self.ctx.eval('answer(0, %s);' % json.dumps(BIND_OPTIONS))
        self.ctx.eval('0')
        self.assertEqual({'model': 'app:b'}, self._read())
        self.assertEqual(3, self.ctx.eval('modelSelect.options.length'), 'the held option left with the wait')

    def test_what_is_chosen_while_the_list_comes_prevails(self):
        self._bind({'model': 'app:b'})
        self.ctx.eval("WamaParams.apply(form, {model: 'app:a'});")
        self.ctx.eval('answer(0, %s);' % json.dumps(BIND_OPTIONS))
        self.ctx.eval('0')
        self.assertEqual({'model': 'app:a'}, self._read())

    def test_a_list_that_failed_never_replaces_the_stored_value(self):
        self._bind({'model': 'app:b'})
        self._fail()
        self.assertEqual({'model': 'app:b'}, self._read())
        self.assertEqual('app:b — liste non chargée', self.ctx.eval('label()'))
        self.assertIn('garde sa valeur enregistrée', self.ctx.eval('said[0]'))
        self.ctx.eval("WamaParams.apply(form, {model: 'app:c'});")
        self.assertEqual({'model': 'app:c'}, self._read(), 'another set of settings shown in the same menu')

    def test_a_card_of_several_models_keeps_them_all(self):
        """Its settings button writes the list as Python does, with a space; the menu holds it its own way."""
        from wama.common.utils.card_gear import _flat
        stored = ['app:a', 'app:b']
        for arrives in (True, False):
            with self.subTest(list_arrives=arrives):
                self.setUp()
                self.ctx.eval("""
                    modelSelect.hasAttribute = function (n) { return n === 'data-several'; };
                    modelSelect.querySelectorAll = function () { return modelSelect.options.filter(function (o) {
                      return o.hasAttribute && o.hasAttribute('data-several-option'); }); };""")
                self._bind({'model': _flat(stored)})
                if arrives:
                    self.ctx.eval('answer(0, %s);' % json.dumps(BIND_OPTIONS))
                    self.ctx.eval('0')
                else:
                    self._fail()
                self.assertEqual(stored, json.loads(self.ctx.eval('modelSelect.value')))

    def test_a_menu_emptied_while_its_list_comes_does_not_find_its_old_value_again(self):
        self._bind({'model': 'app:b'})
        self.ctx.eval("WamaParams.apply(form, {model: ''});")
        self.ctx.eval('answer(0, %s);' % json.dumps(BIND_OPTIONS))
        self.ctx.eval('0')
        self.assertEqual({'model': 'auto'}, self._read())

    def test_what_another_brick_wrote_on_a_held_option_leaves_with_it(self):
        self._bind({'model': 'app:b'})
        self._fail()
        self.ctx.eval("modelSelect.options[0].disabled = true; WamaParams.apply(form, {model: 'app:c'});")
        self.assertIsNone(self.ctx.eval('modelSelect.options[0].disabled || null'))

    def test_a_value_nobody_knows_is_not_posted(self):
        self._bind()
        self.assertEqual({}, self._read())
        self._fail()
        self.assertEqual({}, self._read())
        self.ctx.eval("WamaParams.apply(form, {model: ''});")
        self.assertEqual({}, self._read())

    def test_a_mode_chosen_by_the_user_saves_the_model_it_leads_to(self):
        """The menu fell on its first option and showed it; the card kept a model of the other mode."""
        edit = "tell('wama:user-edit');"
        for gesture, offered, saved in ((edit, 'app:a', True), (edit, 'app:z', False), ('0', 'app:a', False),
                                        ('modelSelect.closest = function () { return {}; };' + edit, 'app:a', False),
                                        ("modelSelect.dataset.unset = 'batch';" + edit, 'app:a', False)):
            with self.subTest(gesture=gesture, offered=offered):
                self.setUp()
                self._bind({'model': 'app:z'}, MODE_PARAM | {'name': 'model'})
                self.ctx.eval("answer(0, [{options: [['app:z', 'Z']]}]);")
                self.ctx.eval("mode = 'classes'; tell('change'); " + gesture + '; posted = [];')
                self.ctx.eval("answer(1, [{options: [['auto', 'Auto'], ['%s', 'X']]}]);" % offered)
                self.ctx.eval('0')
                said = json.loads(self.ctx.eval('JSON.stringify(posted)'))
                self.assertEqual(saved, 'wama:user-edit' in said)
                self.assertEqual(saved, 'change!' in said, 'a page that listens to gestures (the Studio) follows too')


SOLE_DOM = BIND_DOM + """
var lines = [];
function makeLine() { return { className: '', title: '', textContent: '', hidden: false, attrs: {},
  setAttribute: function (n, v) { this.attrs[n] = String(v); } }; }
document.createElement = function () { var l = makeLine(); lines.push(l); return l; };
modelSelect.insertAdjacentElement = function (where, el) { modelSelect._after = el; };
modelSelect._attrs = {};
modelSelect.getAttribute = function (n) { return n in this._attrs ? this._attrs[n] : null; };
modelSelect.setAttribute = function (n, v) { this._attrs[n] = String(v); };
modelSelect.removeAttribute = function (n) { delete this._attrs[n]; };
// Le select émet ses événements à ses écouteurs (le re-jugement de la phrase, l'aide de modèle) ;
// son aide FIXE (`<id>-hint`) et le cadre de l'aide de modèle (`<id>-help`) sont trouvés par id.
modelSelect.id = 'model_menu';
modelSelect._l = {};
modelSelect.addEventListener = function (t, f) { (this._l[t] = this._l[t] || []).push(f); };
modelSelect.dispatchEvent = function (e) { (this._l[e.type] || []).forEach(function (f) { f(e); }); };
var hint = { hidden: false }, helpBox = { textContent: '', innerHTML: '' };
var intentBox = { value: '50', _l: {},
                  addEventListener: function (t, f) { (this._l[t] = this._l[t] || []).push(f); } };
var byIdBase = document.getElementById;
document.getElementById = function (id) {
  return id === 'model_menu-hint' ? hint : id === 'model_menu-help' ? helpBox
    : id === 'intent_el' ? intentBox : byIdBase(id); };
// Un conteneur qui porte le select sous son nom de réglage : ce que lit `WamaParams.apply`.
var box = { _wpCapApply: [], addEventListener: function () {}, querySelector: function () { return null; },
            querySelectorAll: function (sel) {
              return (sel === '[name],[data-param]' || sel === 'select') ? [modelSelect] : []; } };
function answerWith(i, d) { pending[i].res({ json: function () { return Promise.resolve(d); } }); }
// `_bindConditional` sur un conteneur qui porte UN select (valeur tenue, moyen unique ou non) et UNE
// ligne conditionnée : la ligne se voit-elle ?
function shownUnder(cond, held, sole) {
  var attrs = { name: 'engine' };
  if (sole !== null) attrs['data-sole-value'] = sole;
  var field = { type: 'select', value: held,
                getAttribute: function (n) { return n in attrs ? attrs[n] : null; } };
  var row = { style: {}, getAttribute: function () { return JSON.stringify(cond); } };
  var box = { addEventListener: function () {}, querySelectorAll: function (sel) {
    return sel === '[data-show-if]' ? [row] : sel === '[name],[data-param]' ? [field] : []; } };
  WamaParams.bindConditional(box);
  return row.style.display !== 'none';
}
"""

#: La règle sur les formes d'option qu'elle reçoit — partagée par `param_schema.sole_means` (serveur)
#: et son jumeau `WamaParams.soleMeans` (choix fixes d'un schéma) : les deux doivent dire la même chose.
#: Un moyen = une option qu'on peut retenir : seule l'option GRISÉE n'en est pas un. L'« auto » d'une
#: liste fixe est un choix (détecter la langue) ; le « — inchangé — » vide d'un lot aussi (revérification
#: à neuf du 2026-12-14 : les compter à part masquait un vrai choix).
SOLE_CASES = [
    ([['a', 'A']], ['a', 'A']),
    ([['a', 'A'], ['b', 'B']], None),
    ([{'value': 'a', 'label': 'A'}, {'value': 'b', 'label': 'B', 'disabled': True}], ['a', 'A']),
    ([['auto', 'Auto'], ['a', 'A']], None),
    ([['auto:text-to-music', 'Auto'], ['x', 'X']], None),
    ([['', '— inchangé —'], ['x', 'X']], None),
    ([['0', 'Zéro']], ['0', 'Zéro']),
    ([{'value': 'b', 'label': 'B', 'disabled': True}], None),
    ([], None),
]


class SoleMeansTest(SimpleTestCase):
    """Un seul moyen, aucun choix proposé (Fabien, 2026-12-14, `ROUTE §10.6` 5.5) : la ligne du
    réglage reste, le menu devient une phrase, et la valeur part comme avant."""

    def setUp(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')
        self.ctx = MiniRacer()
        self.ctx.eval(SOLE_DOM)
        self.ctx.eval((JS_DIR / 'wama-params.js').read_text(encoding='utf-8'))

    def test_the_browser_twin_says_what_the_server_rule_says(self):
        from wama.common.utils.param_schema import sole_means
        for options, expected in SOLE_CASES:
            server = sole_means(options)
            browser = self.ctx.eval('JSON.stringify(WamaParams.soleMeans(%s))' % json.dumps(options))
            self.assertEqual(expected, list(server) if server else None, options)
            self.assertEqual(expected, list(json.loads(browser).values()) if json.loads(browser) else None,
                             options)

    def test_a_catalogue_menu_with_one_means_for_this_account_becomes_a_sentence(self):
        """Le serveur tranche (`sole`) ; « auto » reste l'option tenue : la valeur ne change pas."""
        self.ctx.eval("WamaParams.bindOptionSources(container, [%s], 'panel', null, %s);"
                      % (json.dumps(BIND_PARAM), json.dumps({'model': 'auto'})))
        self.ctx.eval('answerWith(0, %s);' % json.dumps(
            {'groups': [{'options': [['auto', 'Auto'], ['app:a', 'A']]}],
             'sole': {'value': 'app:a', 'label': 'A', 'held': ['app:a', 'auto']}}))
        self.assertTrue(self.ctx.eval('modelSelect.hidden'))
        self.assertEqual('A', self.ctx.eval('modelSelect._after.textContent'))
        self.assertEqual('auto', self.ctx.eval('modelSelect.value'))
        self.assertEqual('app:a', self.ctx.eval("modelSelect.getAttribute('data-sole-value')"))

    def test_a_gesture_waits_for_the_lists_of_its_panel(self):
        """2026-12-26 : a card opened while the lists arrive showed « auto » instead of its model, and the
        next setting touched would have saved it. The gesture is replayed once THIS panel's lists are in."""
        self.ctx.eval("""
            var played = [], later = [];
            function setTimeout(f) { later.push(f); }
            modelSelect.isConnected = true;
            var panel = {contains: function () { return true; }}, elsewhere = {contains: function () { return false; }};
            function wait(root) { return WamaParams.afterOptions(root, function () { played.push(modelSelect.value); }); }
        """)
        self.assertFalse(self.ctx.eval('wait(panel)'), 'nothing is being filled')
        self.ctx.eval("WamaParams.bindOptionSources(container, [%s], 'panel', null, %s);"
                      % (json.dumps(BIND_PARAM), json.dumps({'model': 'app:a'})))
        self.assertEqual([True, False], [self.ctx.eval('wait(panel)'), self.ctx.eval('wait(elsewhere)')])
        self.ctx.eval('answerWith(0, %s);' % json.dumps({'groups': BIND_OPTIONS}))
        self.ctx.eval('later.splice(0).forEach(function (f) { f(); });')
        self.assertEqual(['app:a'], json.loads(self.ctx.eval('JSON.stringify(played)')))
        self.assertFalse(self.ctx.eval('wait(panel)'))

    def test_a_list_that_fails_does_not_hold_the_panel(self):
        self.ctx.eval("""
            var later = [], played = 0;
            function setTimeout(f) { later.push(f); }
            modelSelect.isConnected = true;
            var panel = {contains: function () { return true; }};
            var multi = {isConnected: true, querySelector: function () { return null; }}, hidden = {id: 'many', value: ''};
            var byId = document.getElementById;
            document.getElementById = function (id) { return id === 'many' ? hidden : byId(id); };
            document.querySelector = function (s) { return s === '[data-multiselect-for="many"]' ? multi : null; };
            var console = {warn: function () {}}, said = [];
            var AbortSignal = window.AbortSignal = {timeout: function (ms) { return 'limit ' + ms; }};
            window.WamaApp = window.WamaApp || {};
            WamaApp = window.WamaApp;
            WamaApp.toast = function (m) { said.push(m); };
        """)
        many = {'name': 'many', 'type': 'multiselect', 'options_source': 'catalog', 'dom_id': 'many',
                'options_query': {'task': 'other'}}
        for i, param in enumerate((BIND_PARAM, many)):
            with self.subTest(param=param['type']):
                self.ctx.eval("WamaParams.bindOptionSources(container, [%s], 'panel');" % json.dumps(param))
                self.assertTrue(self.ctx.eval('WamaParams.afterOptions(panel, function () { played++; })'))
                self.ctx.eval("pending[%d].res({ok: false, status: 500, json: function () {"
                              " return Promise.resolve({error: 'down'}); }});" % i)
                self.ctx.eval('0')
                self.ctx.eval('later.splice(0).forEach(function (f) { f(); });')
                self.assertEqual(i + 1, self.ctx.eval('played'))
                self.assertEqual(1, self.ctx.eval('said.length'), 'said, and once for the page')
                self.assertTrue(self.ctx.eval("String((pending[%d].opts || {}).signal).indexOf('limit') === 0" % i),
                                'a list that never answers fails too')

    def test_a_second_means_brings_the_menu_back(self):
        """Contre-épreuve, et la liste d'un autre mode : sans `sole`, le menu revient."""
        self.ctx.eval("WamaParams.bindOptionSources(container, [%s], 'panel');" % json.dumps(BIND_PARAM))
        self.ctx.eval('answerWith(0, %s);' % json.dumps(
            {'groups': [{'options': [['auto', 'Auto'], ['app:a', 'A']]}],
             'sole': {'value': 'app:a', 'label': 'A', 'held': ['app:a', 'auto']}}))
        self.assertTrue(self.ctx.eval('modelSelect.hidden'))
        # Une autre liste pour le même select (un autre domaine, d'où une autre adresse — la
        # première est en cache) : le second moyen est arrivé.
        self.ctx.eval("modelSelect._wpOptionsBound = false;"
                      "WamaParams.bindOptionSources(container, [%s], 'panel');"
                      % json.dumps(dict(BIND_PARAM, options_query={'task': 'denoise'})))
        self.ctx.eval('answerWith(1, %s);' % json.dumps({'groups': BIND_OPTIONS}))
        self.assertFalse(self.ctx.eval('modelSelect.hidden'))
        self.assertTrue(self.ctx.eval('modelSelect._after.hidden'))
        self.assertIsNone(self.ctx.eval("modelSelect.getAttribute('data-sole-value')"))

    def test_a_held_value_that_does_not_lead_to_the_sole_means_keeps_the_menu(self):
        """B1 de la revérification à neuf : la phrase ne dit que ce que le formulaire enverra. Un
        élément qui tient une option GRISÉE, ou un « auto » que le tirage ne mène pas à ce moyen (un
        distant du seul choix manuel : `held` sans « auto »), garde son menu."""
        answer = {'groups': [{'options': [['auto', 'Auto'], ['app:a', 'A'],
                                          {'value': 'app:b', 'label': 'B', 'disabled': True}]}],
                  'sole': {'value': 'app:a', 'label': 'A', 'held': ['app:a']}}
        for held in ('auto', 'app:b'):
            with self.subTest(held=held):
                self.ctx.eval("modelSelect._wpOptionsBound = false; modelSelect.hidden = false;"
                              "WamaParams.bindOptionSources(container, [%s], 'panel', null, %s);"
                              % (json.dumps(dict(BIND_PARAM, options_query={'task': held})),
                                 json.dumps({'model': held})))
                self.ctx.eval('answerWith(pending.length - 1, %s);' % json.dumps(answer))
                self.assertEqual(held, self.ctx.eval('modelSelect.value'))
                self.assertFalse(self.ctx.eval('modelSelect.hidden'))
                self.assertIsNone(self.ctx.eval("modelSelect.getAttribute('data-sole-value')"))
        # Contre-épreuve : la valeur qui y mène dit la phrase.
        self.ctx.eval("modelSelect._wpOptionsBound = false;"
                      "WamaParams.bindOptionSources(container, [%s], 'panel', null, %s);"
                      % (json.dumps(dict(BIND_PARAM, options_query={'task': 'held'})),
                         json.dumps({'model': 'app:a'})))
        self.ctx.eval('answerWith(pending.length - 1, %s);' % json.dumps(answer))
        self.assertTrue(self.ctx.eval('modelSelect.hidden'))

    def test_a_batch_setting_the_elements_do_not_share_keeps_its_menu(self):
        """C4 de la revérification à neuf : au lot, un réglage que les éléments ne partagent pas est
        TENU et ne se relâche que par un geste sur sa ligne — il garde donc son menu, même à moyen
        unique, avant comme après l'arrivée de la liste."""
        sole = {'groups': [{'options': [['auto', 'Auto'], ['app:a', 'A']]}],
                'sole': {'value': 'app:a', 'label': 'A', 'held': ['app:a', 'auto']}}
        self.ctx.eval("modelSelect.dataset = {};"
                      "WamaParams.bindOptionSources(container, [%s], 'batch', null, %s);"
                      % (json.dumps(dict(BIND_PARAM, contexts=['batch'])), json.dumps({'model': 'auto'})))
        self.ctx.eval('answerWith(0, %s);' % json.dumps(sole))
        self.assertTrue(self.ctx.eval('modelSelect.hidden'))
        self.ctx.eval("window.WamaInspector = { sharedGearValues: function () { return {}; } };"
                      "WamaParams.holdBatchDivergences({}, [%s], function () { return modelSelect; });"
                      % json.dumps(BIND_PARAM))
        self.assertEqual('batch', self.ctx.eval('modelSelect.dataset.unset'))
        self.assertFalse(self.ctx.eval('modelSelect.hidden'))
        self.assertIsNone(self.ctx.eval("modelSelect.getAttribute('data-sole-value')"))
        # La liste qui revient (un autre domaine) ne le masque pas tant qu'il est tenu.
        self.ctx.eval("modelSelect._wpOptionsBound = false;"
                      "WamaParams.bindOptionSources(container, [%s], 'batch');"
                      % json.dumps(dict(BIND_PARAM, contexts=['batch'], options_query={'task': 'x'})))
        self.ctx.eval('answerWith(1, %s);' % json.dumps(sole))
        self.assertFalse(self.ctx.eval('modelSelect.hidden'))

    SOLE_ANSWER = {'groups': [{'options': [['auto', 'Auto'], ['app:a', 'A'],
                                           {'value': 'app:b', 'label': 'B', 'disabled': True}]}],
                   'sole': {'value': 'app:a', 'label': 'A', 'held': ['app:a', 'auto']}}

    def _shown(self):
        """(menu masqué, marqueur, aide fixe tue, modèle lu par les lecteurs)."""
        return json.loads(self.ctx.eval(
            "JSON.stringify([modelSelect.hidden, modelSelect.getAttribute('data-sole-value'),"
            " hint.hidden, WamaParams.heldMeans(modelSelect)])"))

    def test_a_value_posed_after_the_fill_is_judged_again(self):
        """Écart 1 de la revérification à neuf (2026-12-14) : la décision ne vaut pas qu'au
        remplissage. Une card inspectée qui tient une option grisée (`apply`) rend le menu, l'aide
        fixe et la lecture de SA valeur ; une valeur qui y mène rend la phrase — dans les deux sens,
        par `apply` comme par un `change`."""
        self.ctx.eval("modelSelect._attrs.name = 'model';"
                      "WamaParams.bindOptionSources(container, [%s], 'panel', null, %s);"
                      % (json.dumps(BIND_PARAM), json.dumps({'model': 'auto'})))
        self.ctx.eval('answerWith(0, %s);' % json.dumps(self.SOLE_ANSWER))
        self.assertEqual([True, 'app:a', True, 'app:a'], self._shown())
        self.ctx.eval("WamaParams.apply(box, {model: 'app:b'});")
        self.assertEqual([False, None, False, 'app:b'], self._shown())
        self.ctx.eval("WamaParams.apply(box, {model: 'auto'});")
        self.assertEqual([True, 'app:a', True, 'app:a'], self._shown())
        self.ctx.eval("modelSelect.value = 'app:b';"
                      "modelSelect.dispatchEvent(new Event('change'));")
        self.assertEqual([False, None, False, 'app:b'], self._shown())

    def test_the_text_that_holds_a_value_makes_the_option_of_a_list(self):
        """`choiceText`, read by the ⚙ (`apply`) and by the panel: a menu of several models holds a LIST by a
        hidden option, made for the occasion ; another menu takes the value as it is."""
        text = self.ctx.eval("""
            var added = [], severalMenu = {hasAttribute: function (n) { return n === 'data-several'; },
              getAttribute: function () { return '1'; }, options: [], querySelectorAll: function () { return []; },
              appendChild: function (o) { added.push(o.value); }};
            JSON.stringify([WamaParams.choiceText(severalMenu, '["a", "b"]'), added,
                            WamaParams.choiceText(severalMenu, 'auto'), added.length,
                            WamaParams.choiceText(modelSelect, 'auto')])""")
        self.assertEqual(['["a","b"]', ['["a","b"]'], 'auto', 1, 'auto'], json.loads(text))

    def test_a_refreshed_forecast_that_leaves_the_means_brings_the_menu_back(self):
        """Écart 2 : « auto » ne mène au moyen que si la prévision le désigne (`held`). Le curseur
        bouge, la prévision revient ailleurs : la phrase part, l'« auto » se lit « auto »."""
        intent = {'name': 'quality_intent', 'type': 'intent', 'dom_id': 'intent_el',
                  'contexts': ['panel']}
        self.ctx.eval("WamaParams.bindOptionSources(container, [%s, %s], 'panel', null, %s);"
                      % (json.dumps(BIND_PARAM), json.dumps(intent), json.dumps({'model': 'auto'})))
        self.ctx.eval('answerWith(0, %s);' % json.dumps(self.SOLE_ANSWER))
        self.assertEqual([True, 'app:a', True, 'app:a'], self._shown())
        self.ctx.eval("intentBox.value = '90'; intentBox._l.change.forEach(function (f) { f({}); });")
        self.assertIn('quality_intent=90', self.ctx.eval('urls[urls.length - 1]'))
        elsewhere = dict(self.SOLE_ANSWER, sole=dict(self.SOLE_ANSWER['sole'], held=['app:a']))
        self.ctx.eval('answerWith(pending.length - 1, %s);' % json.dumps(elsewhere))
        self.assertEqual([False, None, False, 'auto'], self._shown())

    def test_the_model_help_describes_the_sole_means_not_the_auto_it_holds(self):
        """Fabien, 2026-12-14 : « quand il n'y a qu'un modèle, on indique le modèle » — l'aide de
        modèle (`wama-model-help.js`) lit la même lecture (`heldMeans`) : sous la phrase, la fiche
        de CE modèle, jamais « Choisi au lancement… » ; et l'« auto » revenu, son texte revient."""
        self.ctx.eval((JS_DIR / 'wama-model-help.js').read_text(encoding='utf-8'))
        self.ctx.eval("WamaModelHelp.init({selectId: 'model_menu', helpId: 'model_menu-help',"
                      " meta: {'app:a': {description: 'Modèle A'}},"
                      " fallback: {auto: 'Choisi au lancement'}});")
        self.assertEqual('', self.ctx.eval('helpBox.textContent'))   # select encore vide
        self.ctx.eval("WamaParams.bindOptionSources(container, [%s], 'panel', null, %s);"
                      % (json.dumps(BIND_PARAM), json.dumps({'model': 'auto'})))
        self.ctx.eval('answerWith(0, %s);' % json.dumps(self.SOLE_ANSWER))
        self.assertEqual('Modèle A', self.ctx.eval('helpBox.textContent'))
        # Contre-épreuve : la même liste sans moyen unique → l'aide de l'« auto ».
        self.ctx.eval("modelSelect._wpOptionsBound = false;"
                      "WamaParams.bindOptionSources(container, [%s], 'panel');"
                      % json.dumps(dict(BIND_PARAM, options_query={'task': 'other'})))
        self.ctx.eval('answerWith(1, %s);' % json.dumps({'groups': BIND_OPTIONS}))
        self.assertEqual('Choisi au lancement', self.ctx.eval('helpBox.textContent'))

    def test_every_reader_of_the_chosen_model_reads_the_held_means(self):
        """Écart 3 : UNE lecture de « quel modèle ? ». Les bornes (`cap_from`), les tailles, les
        besoins d'un process lisent `heldMeans`, jamais la valeur brute du select de modèle — sous la
        phrase « X (seul disponible) », ce sont les limites de X qui jouent."""
        src = (JS_DIR / 'wama-params.js').read_text(encoding='utf-8')
        for name in ('_bindSizes', '_bindOneCap', '_bindProcessNeeds'):
            start = src.index('  function %s(' % name)
            body = src[start:src.index('\n  function ', start + 1)]
            with self.subTest(reader=name):
                self.assertIn('heldMeans(sel)', body)
                self.assertNotRegex(body, r'\bsel\.value\b')

    def _render(self, choices):
        param = {'name': 'output_format', 'type': 'select', 'choices': choices, 'default': choices[0][0],
                 'label': 'Format de sortie', 'help': 'Choisir'}
        return self.ctx.eval(
            "(function(){ var b = { innerHTML: '', querySelectorAll: function () { return []; },"
            " querySelector: function () { return null; }, addEventListener: function () {} };"
            " WamaParams.render(b, [%s], { context: 'item' }); return b.innerHTML; })()" % json.dumps(param))

    def test_a_fixed_list_of_one_renders_the_sentence_and_keeps_its_value_in_the_form(self):
        """Le cas mesuré le 2026-12-14 : « Format de sortie » du writer, HTML seul. Son aide FIXE
        naît tue (« masque l'aide ») ; une liste de deux la garde (contre-épreuve plus bas)."""
        html = self._render([['html', 'HTML']])
        self.assertRegex(html, r'<output [^>]*class="wp-sole-means[^"]*"[^>]*>HTML</output>')
        self.assertIn('aria-label="Format de sortie : HTML"', html)
        self.assertRegex(html, r'<small [^>]*id="[^"]*-hint" hidden>Choisir</small>')
        self.assertRegex(html, r'<select[^>]*name="output_format"[^>]* hidden[ >]')
        self.assertIn('<option value="html" selected>', html)

        self.assertIn('data-sole-value="html"', html)

    def test_a_fixed_list_of_two_keeps_its_menu(self):
        html = self._render([['html', 'HTML'], ['pdf', 'PDF']])
        self.assertNotIn('wp-sole-means', html)
        self.assertRegex(html, r'<small [^>]*id="[^"]*-hint">Choisir</small>')
        self.assertNotRegex(html, r'<select[^>]* hidden[ >]')
        self.assertNotIn('data-sole-value', html)

    def test_a_condition_reads_the_held_value_under_a_sole_means(self):
        """Un seul moyen ne change QUE le contrôle (Fabien, 2026-12-14 : « la seule différence, c'est
        menu déroulant ou pas » ; l'étape 2 qui taisait le curseur est retirée). Une condition « sur
        auto » tient sous un moyen unique comme sous un menu ; une condition sur CE moyen ne tient pas
        plus que sous un menu tenu à « auto »."""
        on_auto = {'field': 'engine', 'equals': 'auto'}
        self.assertTrue(self.ctx.eval('shownUnder(%s, "auto", "app:a")' % json.dumps(on_auto)))
        self.assertTrue(self.ctx.eval('shownUnder(%s, "auto", null)' % json.dumps(on_auto)))
        on_means = {'field': 'engine', 'equals': 'app:a'}
        self.assertFalse(self.ctx.eval('shownUnder(%s, "auto", "app:a")' % json.dumps(on_means)))
        self.assertFalse(self.ctx.eval('shownUnder(%s, "auto", null)' % json.dumps(on_means)))

    def test_every_slider_stays_shown_on_a_sole_means(self):
        """Sur les DÉCLARATIONS, toutes apps : chaque branche de la condition d'affichage du curseur
        qui regarde un select tiré au sort (`options_auto`) se juge pareil avec un menu ou un moyen
        unique — le curseur reste affiché (décision de Fabien du 2026-12-14)."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.param_schema import _pget, declared_param_schemas

        def branches(cond, drawn):
            if isinstance(cond, dict):
                for key in ('any', 'all'):
                    for one in cond.get(key) or ():
                        yield from branches(one, drawn)
                if 'not' in cond:
                    yield from branches(cond['not'], drawn)
                if cond.get('field') in drawn:
                    yield cond

        seen = 0
        for app in sorted(APP_CATALOG):
            for schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).values():
                intent = next((p for p in schema if _pget(p, 'type') == 'intent'), None)
                drawn = {_pget(p, 'name') for p in schema if _pget(p, 'options_auto') is True}
                if intent is None or not drawn or not _pget(intent, 'show_if'):
                    continue
                for branch in branches(_pget(intent, 'show_if'), drawn):
                    held = branch.get('equals', (branch.get('in') or ['auto'])[0])
                    cond = dict(branch, field='engine')
                    with self.subTest(app=app, branch=branch):
                        seen += 1
                        self.assertTrue(self.ctx.eval('shownUnder(%s, %s, null)'
                                                      % (json.dumps(cond), json.dumps(held))))
                        self.assertTrue(self.ctx.eval('shownUnder(%s, %s, "x:only")'
                                                      % (json.dumps(cond), json.dumps(held))))
        self.assertGreaterEqual(seen, 5, 'parcours vacueux')
