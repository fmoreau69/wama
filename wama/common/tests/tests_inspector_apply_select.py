"""`WamaInspector.initFromSchema(...).apply` on a <select>, exercised in V8 (no browser).

Bug #1532: after a generation reached SUCCESS, the creation modal lost the drawn TTS model.
`panel.apply` wrote `el.value = ''` (an empty data-*) on the <select>; with no matching option
that leaves `selectedIndex = -1`. An empty value must keep the current selection, and a select
left without any selection falls back to its first option.
V8 comes from `py_mini_racer` (cf. AGENTS.md §JS); the file is read from the SOURCE static folder.
"""
import importlib.util
import json
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase

HAS_V8 = importlib.util.find_spec('py_mini_racer') is not None
JS = Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / 'common' / 'js'

FAKE_DOM = """
var window = {};
var document = {readyState: 'complete', querySelectorAll: function () { return []; },
                querySelector: function () { return null; }, addEventListener: function () {},
                getElementById: function () { return null; }};
function Event(type) { this.type = type; }
function fakeSelect(values, selected) {
  // Like a real <select>: assigning a value without a matching option clears the selection.
  var el = {tagName: 'SELECT', type: 'select-one', dispatched: [], selectedIndex: selected,
            options: values.map(function (v) { return {value: v}; }),
            dispatchEvent: function (e) { el.dispatched.push(e.type); }};
  Object.defineProperty(el, 'value', {
    get: function () { return el.selectedIndex < 0 ? '' : el.options[el.selectedIndex].value; },
    set: function (v) { el.selectedIndex = el.options.findIndex(function (o) { return o.value === String(v); }); }});
  return el;
}
function fakeContainer(field) {
  var noop = function () {};
  var c = {querySelectorAll: function () { return []; }, addEventListener: function (t, f) {
             var before = c.on[t]; c.on[t] = function (e) { if (before) before(e); f(e); }; }, on: {}, querySelector: function () { return field; }, contains: function (el) { return el === field; },
           classList: {toggle: noop}};
  return c;
}
"""


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class InspectorApplySelectTest(SimpleTestCase):

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval((JS / 'wama-inspector.js').read_text(encoding='utf-8'))

    def _apply(self, options, selected, vals):
        return self.v8.eval(f"""(function () {{
            var sel = fakeSelect({json.dumps(options)}, {selected});
            var api = window.WamaInspector.initFromSchema({{
              queueContainer: fakeContainer(null), panelContainer: fakeContainer(sel),
              schema: [{{name: 'tts_model'}}]}});
            api.apply({json.dumps(vals)});
            return {{index: sel.selectedIndex, value: sel.value, dispatched: sel.dispatched}};
        }})()""")

    def test_an_empty_value_keeps_the_current_selection(self):
        for empty in ('', None):
            out = self._apply(['a', 'b', 'c'], 1, {'tts_model': empty})
            self.assertEqual((out['index'], out['value']), (1, 'b'), repr(empty))

    def test_an_empty_value_on_a_select_without_selection_falls_back_to_the_first_option(self):
        out = self._apply(['a', 'b'], -1, {'tts_model': ''})
        self.assertEqual((out['index'], out['value']), (0, 'a'))

    def test_an_empty_value_selects_the_select_s_own_empty_option(self):
        # When the select DECLARES an empty option (converter: rotation « Aucune », bitrate
        # « Auto », format « Automatique »…), '' is the card's value: keeping the selection of
        # the card inspected before would display it — and save it — on this one.
        for empty in ('', None):
            out = self._apply(['', '90', '180'], 1, {'tts_model': empty})
            self.assertEqual((out['index'], out['value']), (0, ''), repr(empty))

    def test_a_value_matching_no_option_never_leaves_the_select_unselected(self):
        out = self._apply(['a', 'b'], 1, {'tts_model': 'zzz'})
        self.assertGreaterEqual(out['index'], 0)

    def _panel_that_waits(self, page=''):
        """A fresh page: two cards, a panel whose lists have not come (`lists()` brings them), another one."""
        self.setUp()
        self.v8.eval(page)
        self.v8.eval("""
            var waiting = [], ready = false, log = [], held = false, saved = [], edited = false, divergent = false;
            function card(id) {
              var c = {dataset: {id: id}, marked: false, isConnected: true, closest: function () { return null; },
                       querySelector: function () { return null; }, querySelectorAll: function () { return []; }};
              c.classList = {add: function () { c.marked = true; }, remove: function () { c.marked = false; },
                             contains: function () { return c.marked; }};
              return c;
            }
            var cards = {1: card('1'), 2: card('2')};
            var queue = fakeContainer(null);
            queue.contains = function () { return true; };
            queue.querySelectorAll = function () { return [cards[1], cards[2]].filter(function (c) { return c.marked; }); };
            queue.querySelector = function (s) { var m = /data-id="(.)"/.exec(s); return m ? cards[m[1]] : s.indexOf('data-batch-id') > 0 ? cards[1] : null; };
            var api = window.WamaInspector.init({queueContainer: queue, keyboardNav: false,
              cardSettings: function (c) { return {model: (c.fresh || '') + 'of ' + c.dataset.id}; },
              saveItem: function (id) { saved.push('item ' + id); }, saveBatch: function (id) { saved.push('batch ' + id); },
              saveGlobal: function () { saved.push('account'); },
              flush: function () { if (edited) { edited = false; api.save(); } },
              panel: {hold: function (on) { held = on; }, contains: function (el) { return el === 'field'; }, read: function () { log.push('defaults'); return {model: 'account'}; },
                      apply: function (v) { log.push(v.model); },
                      holdDivergences: function () { divergent = true; }, releaseHolds: function () { divergent = false; },
                      after: function (f) { if (ready) return false; waiting.push(f); return true; }}});
            var other = window.WamaInspector.init({queueContainer: queue, keyboardNav: false,
              cardSettings: function (c) { return {model: 'other ' + c.dataset.id}; },
              panel: {apply: function (v) { log.push(v.model); }, contains: function (el) { return el === 'field'; },
                      after: function (f) { if (ready) return false; waiting.push(f); return true; }}});
            function lists() { ready = true; waiting.splice(0).forEach(function (f) { f(); }); }
        """)

    def _state(self):
        return json.loads(self.v8.eval(
            "JSON.stringify([window.WamaInspector.shown('field'), log, cards[1].marked, cards[2].marked])"))

    def test_the_settings_of_a_card_wait_for_the_lists_of_the_panel_and_they_alone(self):
        """2026-12-26 : before them its model does not take, and the account's settings are kept empty. The card
        itself is chosen at once: its preview, its actions, the keyboard do not depend on a list."""
        self._panel_that_waits()
        self.v8.eval("api.selectItem('1');")
        self.assertEqual(['0:item:1', [], True, False], self._state(), 'chosen at once, nothing read nor set')
        self.assertTrue(self.v8.eval('held'), 'nothing can be changed on a panel that shows another subject')
        self.v8.eval('api.save();')
        self.assertEqual('[]', self.v8.eval('JSON.stringify(saved)'))
        self.v8.eval('lists();')
        self.assertEqual(['0:item:1', ['defaults', 'of 1'], True, False], self._state())
        self.assertFalse(self.v8.eval('held'))
        self.v8.eval('api.save();')
        self.assertEqual('["item 1"]', self.v8.eval('JSON.stringify(saved)'))

    def test_a_card_rendered_again_meanwhile_gives_its_new_settings(self):
        self._panel_that_waits()
        self.v8.eval("""api.selectItem('1'); cards[1].isConnected = false; cards[1] = card('1');
                        cards[1].fresh = 'new '; lists();""")
        self.assertEqual(['defaults', 'new of 1'], self._state()[1])

    def test_a_setting_just_changed_is_saved_where_it_was_made(self):
        """The save leaves a moment after the gesture: a card clicked in between received it."""
        for gesture, expected in (("api.selectItem('2')", 'item 1'), ("api.selectBatch('9')", 'item 1'),
                                  ('api.deselect()', 'item 1'), ("other.selectItem('2')", 'item 1')):
            with self.subTest(gesture=gesture):
                self._panel_that_waits()
                self.v8.eval(f"ready = true; api.selectItem('1'); edited = true; {gesture};")
                self.assertEqual(json.dumps([expected]), self.v8.eval('JSON.stringify(saved)'))
        self._panel_that_waits()
        self.v8.eval("ready = true; edited = true; api.selectItem('1');")
        self.assertEqual('["account"]', self.v8.eval('JSON.stringify(saved)'))

    def test_inspecting_anything_else_releases_what_a_batch_held_back(self):
        """What its cards do not share is not posted for a batch; the next subject posts everything."""
        for gesture in ("api.selectItem('2')", 'api.deselect()'):
            with self.subTest(gesture=gesture):
                self._panel_that_waits()
                self.v8.eval("ready = true; api.selectBatch('9');")
                self.assertTrue(self.v8.eval('divergent'))
                self.v8.eval(gesture)
                self.assertFalse(self.v8.eval('divergent'))

    def test_the_latest_gesture_wins_while_the_lists_arrive(self):
        self._panel_that_waits()
        self.v8.eval("api.selectItem('1'); api.selectItem('2'); lists();")
        self.assertEqual(['0:item:2', ['defaults', 'of 2'], False, True], self._state())
        self.v8.eval("api.selectItem('1');")
        self.assertEqual(['defaults', 'of 2', 'of 1'], self._state()[1], 'a card is not the account')
        self._panel_that_waits()
        self.v8.eval("api.selectItem('1'); api.deselect(); lists();")
        self.assertEqual(['', [], False, False], self._state(), 'closed before it opened')
        self.assertFalse(self.v8.eval('held'))

    def test_the_account_comes_back_once_and_keeps_what_was_changed_since(self):
        self._panel_that_waits()
        self.v8.eval("ready = true; api.selectItem('1'); api.deselect(); log = []; api.deselect();")
        self.assertEqual([], self._state()[1], 'its settings are not written over a second time')

    def test_a_batch_waits_too_and_another_panel_takes_over(self):
        self._panel_that_waits()
        self.v8.eval("api.selectBatch('9');")
        self.assertEqual(('0:batch:9', []), tuple(self._state()[:2]))
        self.v8.eval('lists();')
        self.assertEqual(['0:batch:9', ['defaults']], self._state()[:2])
        for first, second, shown, last in (('api', 'other', '1:item:2', 'other 2'), ('other', 'api', '0:item:2', 'of 2')):
            with self.subTest(second=second):
                self._panel_that_waits()
                self.v8.eval(f"{first}.selectItem('1'); {second}.selectItem('2'); lists();")
                self.assertEqual(shown, self._state()[0], 'the first panel no longer opens behind the second')
                self.assertEqual(last, self._state()[1][-1])

    def test_several_cards_chosen_meanwhile_keep_the_panel_on_the_account(self):
        host = "{style: {}, innerHTML: '', querySelector: function () { return null; }}"
        self._panel_that_waits(f"document.getElementById = function (id) {{ return id === 'inspectorInfo' ? {host} : null; }};")
        self.v8.eval("""api.selectItem('1');
                        queue.on['wama:selection-change']({detail: {cards: [cards[1], cards[2]]}}); lists();""")
        self.assertEqual(['', []], self._state()[:2], 'the first card does not open behind them')

    def test_a_value_that_waits_for_its_list_yields_to_a_newer_one(self):
        """A mode that changes asks for another list: the card's model is set when it comes — unless another
        card was shown meanwhile, or the user answered on THAT menu."""
        for newer, expected in (('0', 'late'), ("api.apply({tts_model: 'b'})", 'b'),
                                ("sel.value = 'b'; panel.on.change({isTrusted: true, target: sel})", 'b'),
                                ("panel.on.change({isTrusted: true, target: {}})", 'late')):
            with self.subTest(newer=newer):
                self.setUp()
                self.v8.eval("""
                    var held = [], timers = [];
                    function setTimeout(f) { timers.push(f); }
                    window.WamaParams = {afterOptions: function (root, f) { held.push(f); return true; }};
                    var sel = fakeSelect(['a', 'b'], 0), panel = fakeContainer(sel);
                    var api = window.WamaInspector.initFromSchema({
                      queueContainer: fakeContainer(null), panelContainer: panel,
                      schema: [{name: 'tts_model'}]});
                    api.apply({tts_model: 'late'});
                    timers.splice(0).forEach(function (f) { f(); });""")
                self.assertEqual('a', self.v8.eval('sel.value'))
                self.v8.eval("sel.options.push({value: 'late'});" + newer
                             + '; held.splice(0).forEach(function (f) { f(); });')
                self.assertEqual(expected, self.v8.eval('sel.value'))

    def test_a_value_its_list_never_offers_leaves_the_menu_as_it_is(self):
        """Fresh review, 2026-12-26 : set again without looking, it emptied the menu — and '' was then saved."""
        self.v8.eval("""
            var timers = [];
            function setTimeout(f) { timers.push(f); }
            var sel = fakeSelect(['a', 'b'], 1);
            var api = window.WamaInspector.initFromSchema({
              queueContainer: fakeContainer(null), panelContainer: fakeContainer(sel), schema: [{name: 'tts_model'}]});
            api.apply({tts_model: 'gone'});
            timers.splice(0).forEach(function (f) { f(); });""")
        self.assertEqual('a', self.v8.eval('sel.value'))

    def test_a_card_of_several_models_is_shown_with_all_of_them(self):
        """The menu of several models holds a LIST by a hidden option, made when it is set (`choiceText`)."""
        self.v8.eval("""
            var sel = fakeSelect(['auto', 'a'], 0);
            window.WamaParams = {fieldText: function (v) { return v; }, choiceText: function (el, v) {
              el.options.push({value: '["a","b"]'}); return '["a","b"]'; }};
            window.WamaInspector.initFromSchema({
              queueContainer: fakeContainer(null), panelContainer: fakeContainer(sel),
              schema: [{name: 'tts_model'}]}).apply({tts_model: '["a", "b"]'});""")
        self.assertEqual('["a","b"]', self.v8.eval('sel.value'))

    def test_what_the_panel_shows_can_be_shown_again(self):
        self._panel_that_waits()
        self.assertIsNone(self.v8.eval("window.WamaInspector.shown('elsewhere')"), 'a field of no inspector')
        self.v8.eval("lists(); window.WamaInspector.show('0:item:2');")
        self.assertEqual('0:item:2', self._state()[0])
        self.v8.eval("api.deselect(); window.WamaInspector.show(''); window.WamaInspector.show('5:item:1');")
        self.assertEqual('', self._state()[0])

    def test_a_known_value_is_still_applied(self):
        # Counter-proof: the guard must not swallow the normal case.
        out = self._apply(['a', 'b', 'c'], 0, {'tts_model': 'c'})
        self.assertEqual((out['index'], out['value']), (2, 'c'))
        self.assertIn('change', out['dispatched'])
