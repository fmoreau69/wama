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
  return {querySelectorAll: function () { return []; }, addEventListener: noop,
          querySelector: function () { return field; }};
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

    def test_a_known_value_is_still_applied(self):
        # Counter-proof: the guard must not swallow the normal case.
        out = self._apply(['a', 'b', 'c'], 0, {'tts_model': 'c'})
        self.assertEqual((out['index'], out['value']), (2, 'c'))
        self.assertIn('change', out['dispatched'])
