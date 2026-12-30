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

    def test_a_card_shown_in_a_menu_without_its_list_keeps_its_model(self):
        """The list failed: each card's model is held in turn, never the first option nor the previous card's; what
        the menu does not know is left out of what is saved."""
        self.v8.eval("""
            var sel = fakeSelect(['auto'], 0), unknown = false;
            sel.dataset = {};
            window.WamaParams = {holdValue: function (el, text) {
              el.options = [{value: 'auto'}].concat(text === 'auto' ? [] : [{value: text}]); },
              unstated: function (el) { return el.value === ''; }};
            var api = window.WamaInspector.initFromSchema({
              queueContainer: fakeContainer(null), panelContainer: fakeContainer(sel), schema: [{name: 'tts_model'}]});
            function show(value) { api.apply({tts_model: value}); return api.read(); }""")
        for value, saved in (('x:one', {'tts_model': 'x:one'}), ('', {}), ('auto', {'tts_model': 'auto'})):
            with self.subTest(value=value):
                self.assertEqual(saved, json.loads(self.v8.eval(f'JSON.stringify(show({json.dumps(value)}))')))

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

    #: The REAL panel of a schema, its save and its hold: one menu, two cards whose settings are `stored`.
    REAL_PANEL = """
        var timers = [], saves = [], land = null, menu = fakeSelect(['a', 'b', 'c'], 0), panel = fakeContainer(menu);
        menu.dataset = {};
        panel.querySelector = function (s) { return s === '.wama-batch-align' ? null : menu; };
        function setTimeout(f, ms) { timers.push([f, ms]); return timers.length; }
        function clearTimeout(n) { if (n) timers[n - 1] = null; }
        function wait(ms) { timers.splice(0).forEach(function (t) { if (t && t[1] <= ms) t[0](); else timers.push(t); }); }
        function card(id, stored) {
          var marks = [];
          return {dataset: {id: id}, stored: stored, isConnected: true, closest: function () { return null; },
            querySelector: function () { return null; }, querySelectorAll: function () { return []; },
            classList: {add: function (m) { marks.push(m); }, remove: function () { marks = []; },
                        contains: function (m) { return marks.indexOf(m) >= 0; }},
            replaceWith: function (fresh) { this.isConnected = false; cards[id] = fresh; }};
        }
        var cards = {1: card('1', 'a'), 2: card('2', 'c')}, queue = fakeContainer(null);
        queue.contains = function () { return false; };
        queue.querySelector = function (s) { var m = /data-id="(.)"/.exec(s); return m ? cards[m[1]] : null; };
        queue.querySelectorAll = function () { return []; };
        function change(value) { menu.value = value; panel.on.change({type: 'change', isTrusted: true, target: menu}); }
        var cfg = {queueContainer: queue, panelContainer: panel, keyboardNav: false, schema: [{name: 'tts_model'}],
          cardSettings: function (c) { return {tts_model: c.stored}; }};"""

    def _real_panel(self, page=''):
        self.setUp()
        self.v8.eval(self.REAL_PANEL + page + """
            if (!('saveItem' in cfg)) cfg.saveItem = function (id) { saves.push(id + '=' + menu.value);
              return new Promise(function (done) { land = function () {
                cards[id].replaceWith(card(id, saves[saves.length - 1].split('=')[1])); done(true); }; }); };
            cfg.saveGlobal = function () { saves.push('account=' + menu.value); };
            var api = window.WamaInspector.initFromSchema(cfg);
            api.selectItem('1');""")

    def test_a_card_chosen_right_after_a_change_shows_what_was_saved(self):
        """Fresh review, 2026-12-26 : saved in the right place, then shown as it was BEFORE — and the next setting
        touched wrote the old value back."""
        for sent_before in (False, True):
            with self.subTest(sent_before=sent_before):
                self._real_panel()
                self.v8.eval("change('b');" + ('wait(250);' if sent_before else '') + "api.selectItem('1');")
                self.assertEqual(['1=b'], json.loads(self.v8.eval('JSON.stringify(saves)')))
                self.assertTrue(self.v8.eval('panel.inert'), 'nothing is changed on settings being saved')
                self.v8.eval('land();')
                self.v8.eval('0')
                self.assertEqual(('b', False), (self.v8.eval('menu.value'), self.v8.eval('panel.inert')))
                self.v8.eval("api.selectItem('2'); var at_once = menu.value;")
                self.assertEqual('c', self.v8.eval('at_once'), 'nothing is being saved: no wait')

    def test_closing_a_card_never_leaves_its_model_to_the_account(self):
        """Its list failed, so the account's own value is unknown: the menu goes back to that, not to the card's
        model — the next file dropped would have been processed with it (fresh review, 2026-12-27)."""
        self._real_panel()
        self.v8.eval("""
            menu.options = [{value: ''}]; menu.selectedIndex = 0; cards[1].stored = 'x:one';
            window.WamaParams = {holdValue: function (el, text) { el.options = [{value: text}]; },
                                 unstated: function (el) { return el.value === ''; }};
            api = window.WamaInspector.initFromSchema(cfg);
            api.selectItem('1'); var shown = menu.value; api.deselect();""")
        self.assertEqual(('x:one', '', '{}'), (self.v8.eval('shown'), self.v8.eval('menu.value'),
                                               self.v8.eval('JSON.stringify(api.read())')))

    def test_a_batch_shows_the_settings_of_its_cards_not_the_ones_before(self):
        """2026-12-27 : the header card of a batch has the class of a card and no setting. The panel kept what it
        showed, and the next setting touched wrote it on the whole batch."""
        self._real_panel("""
            var group = card('9', 'a'), header = card('', undefined), find = queue.querySelector;
            group.querySelectorAll = function (s) { return /data-id/.test(s) ? [cards[2]] : [header, cards[2]]; };
            group.querySelector = function (s) { return group.querySelectorAll(s)[0]; };
            queue.querySelector = function (s) { return s.indexOf('data-batch-id') > 0 ? group : find(s); };""")
        for own_cards in ('undefined', '{ownCards: function (g, s) { return g.querySelectorAll(s); }}'):
            with self.subTest(own_cards=own_cards):
                self.v8.eval(f"window.WamaQueueActions = {own_cards}; api.selectItem('1'); var before = menu.value; api.selectBatch('9');")
                self.assertEqual(('a', 'c'), (self.v8.eval('before'), self.v8.eval('menu.value')))

    def test_the_buttons_of_the_panel_follow_a_card_rendered_again(self):
        self._real_panel("""
            var changed = [], shown = [], box = {style: {}, classList: cards[1].classList, addEventListener: function () {},
              querySelector: function () { return null; }, querySelectorAll: function () { return []; }};
            window.MutationObserver = function (f) { this.observe = function () { changed.push(f); }; };
            var byId = document.getElementById;
            document.getElementById = function (id) { return id === 'acts' ? box : byId.call(document, id); };
            cfg.ids = {actions: 'acts'}; cfg.renderItemActions = function (host, c) { shown.push(c); };
            function moved(steps) { changed.forEach(function (f) { f(steps.map(function (s) {
              return {removedNodes: s[0], addedNodes: s[1]}; })); }); }
            var b = card('1', 'b'), c = card('1', 'c');""")
        for steps, count, why in (
                ('[[[cards[2]], [card("2", "a")]]]', 1, 'another card was replaced'),
                ('[[[], [card("1", "z")]]]', 1, 'a namesake arrived'),
                ('[[[cards[1]], []], [[], [card("1", "z")]]]', 1, 'removed: a namesake is not its successor'),
                ('[[[cards[1]], [b]], [[b], [{}, card("2", "z"), c]]]', 2, 'replaced twice')):
            with self.subTest(why):
                self.v8.eval(f'moved({steps});')
                self.assertEqual(count, self.v8.eval('shown.length'))
        self.assertTrue(self.v8.eval('shown[1] === c'))
        self.v8.eval("api.deselect(); moved([[[c], [b]]]);")
        self.assertEqual(2, self.v8.eval('shown.length'), 'no card is chosen any more')

    def test_a_registry_page_read_again_keeps_its_element_or_lets_it_go(self):
        """2026-12-30 (« Mon RAG ») : every tile rewritten at once — the element chosen is found by its id, unique
        there, and marked again ; gone, the panel does not keep its record. A queue (no `uniqueIds`) does neither."""
        page = """
            var changed = [], shown = [], now = [cards[1]], was = cards[1];
            window.MutationObserver = function (f) { this.observe = function () { changed.push(f); }; };
            cfg.renderItemActions = function (host, c) { shown.push(c); };
            var byId = document.getElementById, box = {style: {}, classList: card('').classList, addEventListener: function () {},
              querySelector: function () { return null; }, querySelectorAll: function () { return []; }};
            document.getElementById = function (id) { return id === 'acts' ? box : byId.call(document, id); };
            cfg.ids = {actions: 'acts'}; cfg.uniqueIds = %s;
            queue.contains = function (n) { return now.indexOf(n) >= 0; };
            queue.querySelectorAll = function () { return now; };
            function rewritten(tiles) { var old = now; now = tiles; changed.forEach(function (f) {
              f([{removedNodes: old, addedNodes: []}, {removedNodes: [], addedNodes: tiles}]); }); }"""
        for unique, follows in (('true', True), ('false', False)):
            with self.subTest(unique=unique):
                self._real_panel(page % unique)
                self.v8.eval("var next = card('1', 'a'); rewritten([card('2', 'a'), next]);")
                self.assertEqual(follows, self.v8.eval("shown[shown.length - 1] === next && next.classList.contains('inspector-selected')"))
                self.v8.eval("rewritten([card('2', 'a')]);")
                self.assertEqual(None if follows else '1', json.loads(self.v8.eval("JSON.stringify(api.state().itemId)")))

    def test_a_menu_open_in_the_panel_stays_open_when_its_card_is_rendered_again(self):
        """2026-12-27 : a setting changed, the ⬇ menu opened meanwhile, the card given back — the menu closed."""
        self._real_panel("""
            var changed = [], drawn = 0, twin = 'btn dl', count = 3;
            function button(cls, menu) {
              var list = {scrollTop: 0};
              var b = {cls: cls, menu: menu, shown: false, list: list, parentElement: {querySelector: function () { return list; }},
                focus: function () { if (cls !== 'item' || buttons.some(function (o) { return o.shown; })) document.activeElement = b; }};
              b.classList = {contains: function (c) { return c === 'show' && b.shown; }};
              Object.defineProperty(b, 'className', {get: function () { return b.cls + (b.shown ? ' show' : ''); }});
              return b;
            }
            var buttons = [], box = {style: {}, classList: cards[1].classList, addEventListener: function () {},
              querySelector: function () { return null; },
              querySelectorAll: function (s) { return buttons.filter(function (b) { return s.indexOf('dropdown') < 0 || b.menu; }); }};
            var instances = new Map();
            function Menu(b) { this.show = function () { b.shown = true; b.focus(); };
              this.hide = function () { b.shown = false; }; this.dispose = function () { instances.delete(b); }; }
            window.bootstrap = {Dropdown: {getInstance: function (b) { return instances.get(b) || null; },
              getOrCreateInstance: function (b) { if (!instances.has(b)) instances.set(b, new Menu(b)); return instances.get(b); }}};
            window.MutationObserver = function (f) { this.observe = function () { changed.push(f); }; };
            var byId = document.getElementById;
            document.getElementById = function (id) { return id === 'acts' ? box : byId.call(document, id); };
            cfg.ids = {actions: 'acts'};
            cfg.renderItemActions = function () { drawn += 1;
              buttons = [button('btn gear'), button(twin, true), button('item')].slice(0, count); };
            function again() { var was = cards[1], next = card('1', 'b'); cards[1] = next;
              changed.forEach(function (f) { f([{removedNodes: [was], addedNodes: [next]}]); }); }
            function press(n) { document.activeElement = null; var b = buttons[n];
              if (b.menu) window.bootstrap.Dropdown.getOrCreateInstance(b).show(); b.focus(); }
            function state() { return JSON.stringify([drawn, buttons.filter(function (b) { return b.shown; }).length,
              buttons.indexOf(document.activeElement), instances.size]); }""")
        for gesture, expected, why in (
                ('again();', [2, 0, -1, 0], 'nothing was open: nothing opens'),
                ('press(1); again();', [3, 1, 1, 1], 'the menu, on the new buttons'),
                ('buttons[2].focus(); again();', [4, 1, 2, 1], 'the keyboard was inside it'),
                ("twin = 'btn other'; again();", [5, 0, -1, 0], 'another button now: its menu was not asked for'),
                ('press(1); count = 2; again();', [6, 1, 1, 1], 'a button less, the menu is still there')):
            with self.subTest(why):
                self.v8.eval(gesture)
                self.assertEqual(expected, json.loads(self.v8.eval('state()')))
        self.v8.eval('buttons[1].list.scrollTop = 40; again();')
        self.assertEqual(40, self.v8.eval('buttons[1].list.scrollTop'), 'a long menu stays where it was read')

    #: The account's settings and a card's, each answered when the test says so ; `page` holds what a page listens to.
    SLOW_SERVER = """
        var posts = [], page = {}, ranks = [];
        function FormData() { this.append = function (k, v) { if (k === 'tts_model') this.value = v; }; }
        window.addEventListener = function (type, f) { page[type] = f; };
        function sent(what, survives) { return new Promise(function (done) {
          posts.push({what: what, survives: !!survives, answer: function () { var read = 0; done({ok: true, json: function () { read += 1;
              return read > 1 ? Promise.reject(new Error('read twice')) : Promise.resolve({saved: true}); }}); }}); }); }
        function fetch(url, opts) { ranks.push(opts.headers['X-Wama-Order']); return sent('account=' + JSON.parse(opts.body).tts_model.slice(0, 9), opts.keepalive); }
        var WamaApp = window.WamaApp = {sendLine: sendLine, outlives: outlives, fetchCard: function (u, id) { return Promise.resolve(card(id, 'b')); },
          postSettings: function (url, body, onDone, outlives, order) { ranks.push(order); return sent('card=' + body.value, outlives).then(function () { return true; }); }};
        cards[2].closest = function () { return {dataset: {settingsUrl: '/s/0/', cardUrl: '/c/0/'}}; };
        cfg.saveGlobalUrl = '/account/';
        var api = window.WamaInspector.initFromSchema(cfg);
        function touch(value) { change(value); wait(250); }
        function list() { return JSON.stringify(posts.map(function (p) { return p.what + (p.survives ? '' : ' LOST IF LEFT'); })); }"""

    @staticmethod
    def _send_line():
        """The REAL line of `wama-app-base.js` (`WamaApp.sendLine`), never a copy."""
        source = (JS / 'wama-app-base.js').read_text(encoding='utf-8')
        return source[source.index('  const PAGE = '):source.index("  // Lit une réponse JSON en DISANT")]

    def _slow_server(self):
        self.setUp()
        self.v8.eval(self._send_line() + self.REAL_PANEL + self.SLOW_SERVER)

    def _posts(self):
        return json.loads(self.v8.eval('list()'))

    def test_a_step_of_the_history_takes_its_place_behind_the_settings_on_their_way(self):
        """Fresh review, 2026-12-27 : ↶ sent before a setting still travelling was written over by it — each carries
        the whole panel — and a setting touched before the panel had read the card again did the same."""
        self.setUp()
        self.v8.eval(self._send_line() + self.REAL_PANEL + """
            var told = [], reads = [], kept = true; function toast(m) { told.push(m); }
            var heard = {}, steps = [], undone = {}, info = {style: {}, querySelector: function () { return null; }};
            function CustomEvent(type, opts) { this.type = type; this.detail = opts.detail; }
            document.addEventListener = function (type, f) { (heard[type] = heard[type] || []).push(f); };
            document.dispatchEvent = function (e) { (heard[e.type] || []).forEach(function (f) { f(e); }); };
            var byId = document.getElementById;
            document.getElementById = function (id) { return id === 'inspectorInfo' ? info : byId.call(document, id); };
            document.querySelectorAll = function () { return []; };
            function known(c) { c.querySelector = function (s) { return /preview-url/.test(s) ? {getAttribute: function () { return '/preview/1/'; }} : null; }; return c; }
            known(cards[1]);
            queue.querySelectorAll = function (s) { return /data-id="1"/.test(s) ? [cards[1]] : []; };
            function fetch() { return Promise.resolve({ok: true, json: function () { return Promise.resolve({history: {url: '/h/'}}); }}); }
            function postSettings(url, body, onDone) { steps.push(menu.value); onDone(undone);
              if (undone.settings_changed) document.dispatchEvent(new CustomEvent('wama:card-settings', {detail: {url: url}}));
              return Promise.resolve(true); }
            var WamaApp = window.WamaApp = {};
            cfg.saveItem = function (id) { saves.push(id + '=' + menu.value); return new Promise(function (done) { land = function () { done(kept); }; }); };
            var api = window.WamaInspector.initFromSchema(cfg);
            api.selectItem('1');""")
        turns = lambda: [self.v8.eval('0') for _ in range(8)]
        state = lambda: tuple(json.loads(self.v8.eval('JSON.stringify([saves, steps.length, !!panel.inert, menu.value])')))
        turns()
        self.v8.eval("change('b'); stepHistory('/h/', {action: 'undo'}); 0")
        turns()
        self.assertEqual((['1=b'], 0, True, 'b'), state(), 'barely touched : it leaves first, and the step waits for it')
        self.v8.eval("undone = {settings_changed: {tts_model: 'c'}}; cards[1].stored = 'c'; land();")
        turns()
        self.assertEqual((['1=b'], 1, False, 'c'), state(), 'the panel shows the undone value before it can be touched')
        self.v8.eval("undone = {}; stepHistory('/h/', {action: 'undo'}); var held = !!panel.inert; 0")
        self.assertTrue(self.v8.eval('held'))
        turns()
        self.assertEqual((['1=b'], 2, False, 'c'), state(), 'a step that changed no setting gives the panel back')
        self.v8.eval("stepHistory('/another/', {action: 'undo'}); held = !!panel.inert; 0")
        self.assertFalse(self.v8.eval('held'), 'the history of another card')
        # The card is read again by the server : the panel waits for IT, and a second step for the first.
        self.v8.eval("""undone = {settings_changed: {tts_model: 'b'}}; known(cards[2]);
            function kin(c) { known(c).closest = function (s) { return /card-url/.test(s) ? {dataset: {cardUrl: '/c/0/'}} : null; }; return c; }
            function give(stored) { reads.shift()(kin(card('1', stored))); }
            kin(cards[1]);
            WamaApp.fetchCard = function () { return new Promise(function (done) { reads.push(done); }); };
            stepHistory('/h/', {action: 'undo'}); stepHistory('/h/', {action: 'undo'}); 0""")
        turns()
        self.v8.eval("api.selectItem('1'); 0")
        turns()
        self.assertEqual((['1=b'], 4, True, 'c'), state(), 'chosen again meanwhile : still the values of before')
        self.v8.eval("give('b'); 0")
        turns()
        self.assertEqual((['1=b'], 5, True), state()[:3], 'the second one leaves, the panel is still held')
        self.v8.eval("give('a'); 0")
        turns()
        self.assertEqual((['1=b'], 5, False, 'a'), state())
        # Another card chosen while the history shown is still the one of the first : its panel is not held.
        self.v8.eval("""fetch = function () { return new Promise(function () {}); };
            api.selectItem('2'); stepHistory('/h/', {action: 'undo'}); 0""")
        turns()
        self.assertEqual((['1=b'], 6, False, 'c'), state())
        self.v8.eval("give('b'); 0")
        turns()
        self.assertEqual(('b', 'c'), (self.v8.eval('cards[1].stored'), self.v8.eval('menu.value')), 'read again in the queue')
        # A setting the server refuses : the step would undo the gesture BEFORE it.
        self.v8.eval("""fetch = function () { return Promise.resolve({ok: true, json: function () { return Promise.resolve({history: {url: '/h/'}}); }}); };
            api.selectItem('1'); kept = false; 0""")
        turns()
        self.v8.eval("change('a'); stepHistory('/h/', {action: 'undo'}); 0")
        turns()
        self.v8.eval('land(); 0')
        turns()
        self.assertEqual((6, 1, False), (self.v8.eval('steps.length'), self.v8.eval('told.length'), self.v8.eval('!!panel.inert')))
        # The panel still waits for the values of the card chosen : a step that changes none does not give it back with
        # those of the card before.
        self.v8.eval("""kept = true; undone = {}; cards[1].stored = 'b'; change('a'); api.selectItem('2'); api.selectItem('1');
            stepHistory('/h/', {action: 'undo'}); 0""")
        turns()
        self.assertEqual((6, True), (self.v8.eval('steps.length'), self.v8.eval('!!panel.inert')))
        self.v8.eval('land(); 0')
        turns()
        self.assertEqual((7, False, 'b'), (self.v8.eval('steps.length'), self.v8.eval('!!panel.inert'), self.v8.eval('menu.value')))
        # The viewer moved to the next card and undid ITS gesture : that card is read again, though not the one chosen.
        self.v8.eval("""undone = {settings_changed: {tts_model: 'a'}}; kin(cards[2]);
            var WamaShare = window.WamaShare = {coordonnees: function (c) { return {surface: 'x', pk: c.dataset.id}; }};
            stepHistory('/api/card/y/2/history/', {action: 'undo'}); 0""")
        turns()
        self.assertEqual(0, self.v8.eval('reads.length'), 'the card of another queue')
        self.v8.eval("stepHistory('/api/card/x/2/history/', {action: 'undo'}); 0")
        turns()
        self.assertEqual((1, False), (self.v8.eval('reads.length'), self.v8.eval('!!panel.inert')))

    def test_two_settings_of_the_account_leave_one_after_the_other(self):
        """2026-12-27 : each carries the whole panel; arriving the wrong way round, the first one won."""
        self._slow_server()
        self.v8.eval("touch('b'); touch('c');")
        self.assertEqual(['account=b'], self._posts())
        self.v8.eval("api.selectItem('2'); touch('a');")
        self.assertEqual(['account=b', 'card=a'], self._posts(), 'a card does not wait for the account')
        self.v8.eval('posts[0].answer();')
        self.v8.eval('0')
        self.assertEqual(['account=b', 'card=a', 'account=c'], self._posts())

    def test_leaving_the_page_loses_no_setting(self):
        for gesture, expected, then, why in (
                ("change('b'); page.beforeunload({type: 'beforeunload'});", ['account=b'], [], 'barely touched'),
                ("touch('b'); touch('c'); page.beforeunload({type: 'beforeunload'});", ['account=b'], ['account=c'],
                 'a download announces a departure too: the order holds'),
                ("touch('b'); touch('c'); page.pagehide({type: 'pagehide'});", ['account=b', 'account=c'], [], 'really left'),
                ("touch('b'); touch('a'); touch('c'); page.pagehide({type: 'pagehide'});", ['account=b', 'account=c'], [],
                 'of those that wait, the last one: together they could cross'),
                ("api.selectItem('2'); touch('b'); change('a'); page.pagehide({type: 'pagehide'});",
                 ['card=b', 'card=a'], [], 'a card likewise'),
                ("touch('b'); touch('c'); api.selectItem('2'); touch('b'); touch('a'); page.pagehide({type: 'pagehide'});",
                 ['account=b', 'card=b', 'card=a', 'account=c'], [], 'each address its own')):
            with self.subTest(why):
                self._slow_server()
                self.v8.eval(gesture)
                self.assertEqual(expected, self._posts())
                self.v8.eval('posts[0].answer();')
                self.v8.eval('0')
                self.v8.eval('0')
                self.assertEqual(expected + then, self._posts(), 'and nothing leaves twice')
                # What the server reads when two of them cross (`settings_order.in_order`).
                ranks = [stamp.split('.') for stamp in json.loads(self.v8.eval('JSON.stringify(ranks)'))]
                addresses = {post.split('=')[0] for post in expected + then}
                self.assertEqual(len(addresses), len({page for page, _rank in ranks}), 'one rank per address')
                self.assertEqual(len(ranks), len({int(rank) for _page, rank in ranks}))
                self.assertRegex('.'.join(ranks[0]), r'^[a-z0-9]{8,40}\.\d+$')

    def test_each_save_of_the_account_hears_the_answer_even_when_one_carries_the_other(self):
        """A page left then shown again by the browser: the answer of the one that left is read once, told to both."""
        self._slow_server()
        self.v8.eval("""var heard = []; ['a', 'b', 'c'].forEach(function (v) {
            api.saveUserValues({tts_model: v}).then(function (d) { heard.push(d.saved); }, function (e) { heard.push(e.message); }); });
            page.pagehide({type: 'pagehide'}); posts[0].answer(); posts[1].answer();""")
        self.v8.eval('0')
        self.assertEqual([True, True, True], json.loads(self.v8.eval('JSON.stringify(heard)')))

    def test_a_very_long_setting_is_saved_all_the_same(self):
        """The browser REFUSES a request meant to outlive its page beyond 64 KB."""
        for text, survives in (("'x'.repeat(19900)", True), ("'x'.repeat(20000)", False), ("'é'.repeat(10000)", False)):
            with self.subTest(text=text):
                self._slow_server()
                self.v8.eval(f"menu.options.push({{value: {text}}}); touch({text});")
                (post,) = self._posts()
                self.assertEqual(survives, not post.endswith('LOST IF LEFT'), 'bytes, not letters')

    def test_a_setting_of_the_account_the_network_loses_is_said_and_the_next_one_leaves(self):
        self._slow_server()
        self.v8.eval("""var told = [], cut = true, through = fetch;
            WamaApp.toast = function (m) { told.push(m); };
            fetch = function (u, o) { return cut ? Promise.reject(new Error('cut')) : through(u, o); };
            touch('b'); cut = false; touch('c');""")
        self.v8.eval('0')
        self.assertEqual((['Erreur réseau'], ['account=c']), (json.loads(self.v8.eval('JSON.stringify(told)')), self._posts()))

    def test_a_card_the_server_does_not_give_back_is_said(self):
        for answer, said in (('null', 1), ("card('1', 'b')", 0)):
            with self.subTest(answer=answer):
                self._real_panel("""
                    function FormData() { this.append = function () {}; }
                    var told = [], entry = {dataset: {settingsUrl: '/s/0/', cardUrl: '/c/0/'}};
                    cards[1].closest = function () { return entry; };
                    cfg.saveItem = null;
                    var WamaApp = window.WamaApp = {toast: function (m) { told.push(m); },
                      postSettings: function () { return Promise.resolve(true); },
                      fetchCard: function () { return Promise.resolve(%s); }};""" % answer)
                self.v8.eval("change('b'); wait(250);")
                for _ in range(8):
                    self.v8.eval('0')
                self.assertEqual(said, self.v8.eval('told.length'))

    def test_a_slow_save_holds_the_panel_of_its_own_card_alone(self):
        """2026-12-27 : every card waited, five seconds at most; past them, the card itself was shown as it was
        BEFORE, and the next setting touched wrote it back."""
        self._real_panel()
        self.v8.eval("change('b'); api.selectItem('2');")
        self.assertEqual(('c', False), (self.v8.eval('menu.value'), self.v8.eval('!!panel.inert')))
        self.v8.eval("api.selectItem('1'); wait(600000);")
        self.assertTrue(self.v8.eval('panel.inert'), 'its answer has not come')
        self.v8.eval("api.selectItem('2');")
        self.assertEqual(('c', False), (self.v8.eval('menu.value'), self.v8.eval('panel.inert')))
        self.v8.eval("api.selectItem('1'); land();")
        self.v8.eval('0')
        self.assertEqual(('b', False), (self.v8.eval('menu.value'), self.v8.eval('panel.inert')))

    def test_a_card_waits_for_the_save_of_its_batch_and_the_batch_for_its_card(self):
        for first, then, inside in (("selectItem('1')", "selectBatch('9')", True), ("selectBatch('9')", "selectItem('1')", True),
                                    ("selectBatch('9')", "selectBatch('9')", True), ("selectBatch('9')", "selectItem('2')", False)):
            with self.subTest(first=first, then=then):
                self._real_panel("""
                    var group = card('9', 'a'), find = queue.querySelector;
                    group.querySelector = function () { return cards[1]; };
                    group.querySelectorAll = function () { return [cards[1], cards[2]]; };
                    window.WamaQueueActions = {ownCards: function () { return [cards[1]]; }};
                    queue.querySelector = function (s) { return s.indexOf('data-batch-id') > 0 ? group : find(s); };
                    cfg.saveBatch = function () { return new Promise(function () {}); };""")
                self.v8.eval(f"api.{first}; change('b'); api.{then};")
                self.assertEqual(inside, bool(self.v8.eval('!!panel.inert')))

    def test_what_a_late_list_changes_goes_to_the_account_or_the_batch_it_was_chosen_for(self):
        for chosen, saved in (('api.deselect();', 'account=b'), ("api.selectBatch('9');", 'batch 9=b')):
            with self.subTest(chosen=chosen):
                self._real_panel("""
                    var late = [], filling = false, group = card('9', 'a'), find = queue.querySelector;
                    group.querySelector = function () { return cards[1]; };
                    queue.querySelector = function (s) { return s.indexOf('data-batch-id') > 0 ? group : find(s); };
                    cfg.saveBatch = function (bid) { saves.push('batch ' + bid + '=' + menu.value); };
                    window.WamaParams = {afterOptions: function (root, gesture) {
                      if (filling) late.push(gesture); return filling; }};""")
                self.v8.eval(chosen + """ filling = true; api.selectItem('2');
                    menu.value = 'b'; panel.on['wama:user-edit']({target: menu});""")
                self.assertEqual([saved], json.loads(self.v8.eval('JSON.stringify(saves)')))

    def test_what_a_late_list_changes_is_saved_on_the_card_it_was_chosen_for(self):
        """A mode chosen on card 1, card 2 clicked before the list of that mode came: the list removes the model
        of card 1, whose settings the panel still shows (`WamaParams`, `tellChoice`)."""
        for then, shown in (("api.selectItem('2')", 'c'), ('api.deselect()', 'a'), ("api.selectItem('1')", 'b')):
            with self.subTest(then=then):
                self._real_panel("""
                    var late = [], filling = false;
                    window.WamaParams = {afterOptions: function (root, gesture) {
                      if (filling) late.push(gesture); return filling; }};
                    function list() { filling = false; menu.value = 'b'; panel.on['wama:user-edit']({target: menu});
                      late.splice(0).forEach(function (f) { f(); }); }""")
                self.v8.eval(f"change('a'); filling = true; {then};")
                self.v8.eval('land();')
                self.v8.eval('0')
                self.v8.eval('list(); land();')
                self.v8.eval('0')
                self.assertEqual(['1=a', '1=b'], json.loads(self.v8.eval('JSON.stringify(saves)')))
                self.assertEqual((shown, False), (self.v8.eval('menu.value'), self.v8.eval('!!panel.inert')))
                self.v8.eval('wait(1000);')
                self.assertEqual(2, self.v8.eval('saves.length'), 'and nowhere else')

    def test_a_setting_of_the_account_is_saved_before_a_card_is_shown(self):
        self._real_panel()
        self.v8.eval("api.deselect(); change('b'); api.selectItem('2');")
        self.assertEqual(['account=b'], json.loads(self.v8.eval('JSON.stringify(saves)')))
        self.assertEqual(('c', False), (self.v8.eval('menu.value'), self.v8.eval('!!panel.inert')))

    def test_two_changes_in_a_row_leave_the_card_on_the_last_one(self):
        """Fresh review, 2026-12-26 : the second save held the card the first one had just replaced — the server
        was right, the card and then the panel stayed on the value before. Through the REAL `saveItem`."""
        for late in ('first', 'second'):
            with self.subTest(answers_last=late):
                self.setUp()
                self.v8.eval(self._send_line() + self.REAL_PANEL + """
                    function FormData() { this.append = function (k, v) { if (k === 'tts_model') this.value = v; }; }
                    var server = 'a', posts = [], fetches = [], entry = {dataset: {settingsUrl: '/s/0/', cardUrl: '/c/0/'}};
                    var WamaApp = window.WamaApp = {sendLine: sendLine,
                      postSettings: function (url, body) { return new Promise(function (done) {
                        posts.push(function () { server = body.value; done(true); }); }); },
                      fetchCard: function (url, id) { return new Promise(function (done) {
                        var seen = server; fetches.push(function () { done(card(id, seen)); }); }); }};
                    var plain = card;
                    card = function (id, stored) { var c = plain(id, stored);
                      c.closest = function (s) { return c.isConnected && /data-(settings|card)-url/.test(s) ? entry : null; };
                      return c; };
                    cards[1] = card('1', 'a');
                    var api = window.WamaInspector.initFromSchema(cfg);
                    api.selectItem('1');
                    change('b'); wait(250); change('c'); wait(250);""")
                self.assertEqual(1, self.v8.eval('posts.length'), 'one at a time, in the order of the gestures')
                steps = ['posts[0]()', 'posts[1]()'] + (['fetches[1]()', 'fetches[0]()'] if late == 'first'
                                                        else ['fetches[0]()', 'fetches[1]()'])
                for step in steps:
                    self.v8.eval(step + ';')
                    self.v8.eval('0')
                self.assertEqual(['c', 'c', True], json.loads(self.v8.eval(
                    "JSON.stringify([server, cards[1].stored, cards[1].classList.contains('inspector-selected')])")))

    def test_a_card_of_a_batch_stays_chosen_when_its_batch_is_saved(self):
        self.setUp()
        self.v8.eval(self.REAL_PANEL + """
            function FormData() { this.append = function () {}; }
            var WamaApp = window.WamaApp = {postSettings: function () { return Promise.resolve(true); },
              fetchCard: function (url, id) { return Promise.resolve(card(id, 'b')); }};
            window.WamaQueueActions = {ownCards: function () { return [cards[1], cards[2]]; }};
            var header = {getAttribute: function () { return '/x/'; }, hasAttribute: function () { return false; }};
            var find = queue.querySelector;
            queue.querySelector = function (s) { return find(s) || {querySelector: function () { return header; },
              getAttribute: function () { return '/card/0/'; }}; };
            window.WamaInspector.initFromSchema(cfg).saveBatch('9');
            cards[1].classList.add('inspector-selected');""")
        for _ in range(8):
            self.v8.eval('0')
        self.assertEqual([True, False, 'b'], json.loads(self.v8.eval(
            "JSON.stringify([cards[1].classList.contains('inspector-selected'),"
            " cards[2].classList.contains('inspector-selected'), cards[2].stored])")))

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
