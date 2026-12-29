"""The capability-bound settings and the sort brick, exercised in V8 (no browser).

Session of 2026-09-23/24 (Fabien: « les paramètres modale/inspecteur tirent leurs infos des
capacités des modèles », then « trier les modèles par nom, VRAM, performance, confiance »). The
rules live in common JavaScript bricks; a browser smoke saw them once, these tests keep them:
  • `WamaParams.applyCapFrom` — native zone, continued (orange) or extrapolated (red) beyond,
    bounded slider when the model cannot go beyond, value imposed by the model (`fixed`);
  • `WamaFilterBar.sort` — numbers or text, unknown values always last;
  • `WamaModelHelp.capabilityFacts` — the limits said under the model select, derived.
V8 comes from `py_mini_racer` (the venv's embedded engine, cf. AGENTS.md §JS): the files are
read from the SOURCE static folder and run with a minimal fake `window`/`document`.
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
function classList() {
  var s = {};
  return {add: function (c) { s[c] = 1; }, remove: function (c) { delete s[c]; },
          toggle: function (c, on) { if (on === undefined) on = !s[c]; if (on) s[c] = 1; else delete s[c]; },
          contains: function (c) { return !!s[c]; }};
}
function fakeRange(value, max) {
  var props = {}, upper = max;
  var el = {value: String(value), min: '1', dataset: {}, disabled: false, dispatched: [],
            classList: classList(), style: {setProperty: function (k, v) { props[k] = v; },
            removeProperty: function (k) { delete props[k]; }, props: props},
            dispatchEvent: function (e) { el.dispatched.push(e.type); }};
  // Like a real <input type="range">: lowering `max` brings the value back inside the bounds,
  // silently (no event). A fake that did not clamp hid a real defect (2026-10-03).
  Object.defineProperty(el, 'max', {
    get: function () { return upper; },
    set: function (v) { upper = v; if (Number(el.value) > Number(v)) el.value = String(v); }});
  return el;
}
function fakeNote() { return {textContent: '', innerHTML: '', classList: classList()}; }
function Event(type) { this.type = type; }
"""


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class CapFromTest(SimpleTestCase):

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval((JS / 'wama-params.js').read_text(encoding='utf-8'))

    def _apply(self, value, caps, cf=None, p=None):
        cf = cf or {'field': 'model', 'capability': 'max_duration_s',
                    'extension': 'duration_extension', 'unit': ' s'}
        p = p or {'min': 1, 'max': 15}
        import json
        return self.v8.eval(f"""(function () {{
            var el = fakeRange({json.dumps(value)}, '15'), note = fakeNote(), row = {{classList: classList()}};
            window.WamaParams.applyCapFrom(el, note, row, {json.dumps(p)}, {json.dumps(cf)}, {json.dumps(caps)});
            return {{value: String(el.value), max: String(el.max), disabled: el.disabled,
                     dispatched: el.dispatched,
                     capped: el.classList.contains('wama-range-capped'),
                     continuation: el.classList.contains('wama-range-capped--continuation'),
                     extrapolated: row.classList.contains('is-extrapolated'),
                     continued: row.classList.contains('is-continued'),
                     note: note.innerHTML || note.textContent}};
        }})()""")

    def test_beyond_a_single_image_restart_is_red_and_said_extrapolated(self):
        out = self._apply(12, {'max_duration_s': 5.04, 'duration_extension': 'segments'})
        self.assertTrue(out['capped'] and out['extrapolated'])
        self.assertFalse(out['continued'])
        self.assertIn('extrapolé', out['note'])

    def test_beyond_a_continuation_is_orange_and_said_continued(self):
        out = self._apply(12, {'max_duration_s': 10.71, 'duration_extension': 'continuation'})
        self.assertTrue(out['continuation'] and out['continued'])
        self.assertFalse(out['extrapolated'])
        self.assertIn('continué', out['note'])

    def test_within_the_native_zone_nothing_is_flagged(self):
        out = self._apply(4, {'max_duration_s': 5.04, 'duration_extension': 'segments'})
        self.assertTrue(out['capped'])
        self.assertFalse(out['extrapolated'] or out['continued'])

    def test_a_model_that_cannot_go_beyond_bounds_the_slider(self):
        out = self._apply(12, {'max_duration_s': 2.8})
        self.assertEqual(('2', '2'), (out['max'], out['value']))
        self.assertIn('Limite du modèle', out['note'])

    def test_a_value_brought_back_under_the_bound_is_announced(self):
        """The browser clamps the value by itself when `max` drops, without any event: the
        displayed number and the app's listeners (estimate) stayed on the old value."""
        out = self._apply(12, {'max_duration_s': 2.8})
        self.assertEqual(['input'], list(out['dispatched']))
        # Counter-test: a value already under the bound announces nothing.
        self.assertEqual([], list(self._apply(2, {'max_duration_s': 2.8})['dispatched']))

    def test_auto_leaves_the_schema_slider_untouched(self):
        out = self._apply(12, None)
        self.assertEqual(('12', '15'), (out['value'], out['max']))
        self.assertFalse(out['capped'])

    def test_a_fixed_capability_imposes_the_value_and_gives_it_back(self):
        cf = {'field': 'model', 'capability': 'fps', 'mode': 'fixed', 'unit': ' i/s'}
        out = self._apply(16, {'fps': 24}, cf, {'min': 8, 'max': 30})
        self.assertEqual(('24', True), (out['value'], out['disabled']))
        # Counter-test: the same field under a model WITHOUT the capability is free again.
        restored = self.v8.eval("""(function () {
            var el = fakeRange('16', '30'), note = fakeNote();
            var cf = {field: 'model', capability: 'fps', mode: 'fixed'};
            window.WamaParams.applyCapFrom(el, note, null, {min: 8, max: 30}, cf, {fps: 24});
            window.WamaParams.applyCapFrom(el, note, null, {min: 8, max: 30}, cf, null);
            return [String(el.value), el.disabled];
        })()""")
        self.assertEqual(['16', False], list(restored))

    def _reads(self, caps_sequence, capability='params', name='mode'):
        """Applies « reads » for each caps of the sequence on the SAME field; returns the states."""
        import json
        cf = {'field': 'backend', 'capability': capability, 'mode': 'reads', 'reason': 'ignoré'}
        return self.v8.eval(f"""(function () {{
            var el = fakeRange('fast', '1'), note = fakeNote(), row = {{classList: classList()}};
            el.title = '';
            return {json.dumps(caps_sequence)}.map(function (caps) {{
                window.WamaParams.applyCapFrom(el, note, row, {json.dumps({'name': name})},
                                               {json.dumps(cf)}, caps);
                return {{disabled: el.disabled, value: String(el.value), note: note.textContent,
                         title: el.title, faded: row.classList.contains('opacity-50')}};
            }});
        }})()""")

    def test_a_setting_the_engine_does_not_list_is_greyed_with_its_reason(self):
        """`params` = the settings the engine reads (reader: docTR none, olmOCR mode+language)."""
        unread, read = self._reads([{'params': []}, {'params': ['mode', 'language']}])
        self.assertTrue(unread['disabled'] and unread['faded'])
        self.assertEqual(('ignoré', 'ignoré'), (unread['note'], unread['title']))
        # Counter-test: an engine that reads it gives it back, value untouched, nothing said.
        self.assertEqual((False, False, '', 'fast'),
                         (read['disabled'], read['faded'], read['note'], read['value']))

    def test_a_boolean_capability_answers_by_its_value(self):
        """`supports_hotwords` (transcriber): False greys, True gives back."""
        off, on = self._reads([{'supports_hotwords': False}, {'supports_hotwords': True}],
                              capability='supports_hotwords', name='hotwords')
        self.assertTrue(off['disabled'])
        self.assertFalse(on['disabled'])

    def test_show_if_says_the_same_in_the_browser_and_on_the_server(self):
        """`show_if` has TWO readers — `_bindConditional` (screen) and `param_schema._show_if_met`
        (defaults applied, card clauses). `not_equals` entered both on 2026-10-13 (the enhancer
        hides Resemble's settings under « auto » only); every form is checked on both sides."""
        import json
        from wama.common.utils.param_schema import _show_if_met
        cases = [({'field': 'engine', 'not_equals': 'auto'}, 'auto'),
                 ({'field': 'engine', 'not_equals': 'auto'}, 'enhancer:resemble'),
                 ({'field': 'engine', 'equals': 'auto'}, 'auto'),
                 ({'field': 'engine', 'equals': 'auto'}, 'x'),
                 ({'field': 'engine', 'in': ['a', 'b']}, 'b'),
                 ({'field': 'engine', 'in': ['a', 'b']}, 'c')]
        for cond, value in cases:
            with self.subTest(cond=cond, value=value):
                shown = self.v8.eval(f"""(function () {{
                    var field = {{type: 'select', value: {json.dumps(value)},
                                  getAttribute: function (n) {{ return n === 'name' ? 'engine' : null; }}}};
                    var row = {{style: {{}}, getAttribute: function () {{ return {json.dumps(json.dumps(cond))}; }}}};
                    var box = {{addEventListener: function () {{}}, querySelectorAll: function (sel) {{
                        return sel === '[data-show-if]' ? [row] : [field]; }}}};
                    window.WamaParams.bindConditional(box);
                    return row.style.display !== 'none';
                }})()""")
                self.assertEqual(_show_if_met(cond, {'engine': value}), shown)

    def test_the_settings_a_card_excludes_leave_its_gear_and_come_back_for_the_next_card(self):
        """2026-11-17 (Fabien : a separated stem no longer offers separation and remix). The card
        names what has no object on it (`data-inapplicable` of its ⚙, `card_gear`) ; its gear and
        the side panel put it on their container (`setInapplicable`) and the rows leave — even one
        whose `show_if` holds. The next card, without them, brings them back ; a process gear's own
        attribute is not read. Counter-proof : the row no card excludes never moves."""
        out = self.v8.eval("""(function () {
            function el(attrs) {
                var a = Object.assign({}, attrs);
                return {style: {}, getAttribute: function (n) { return n in a ? a[n] : null; },
                        setAttribute: function (n, v) { a[n] = String(v); },
                        removeAttribute: function (n) { delete a[n]; },
                        hasAttribute: function (n) { return n in a; }};
            }
            var sep = el({'data-param-row': 'separate_stems'});
            var parts = el({'data-param-row': 'extract_parts'});
            var without = el({'data-param-row': 'remix_without', 'data-show-if': 'remix_stems'});
            var toggle = {type: 'checkbox', checked: true,
                          getAttribute: function (n) { return n === 'name' ? 'remix_stems' : null; }};
            var box = el({});
            box.addEventListener = function () {};
            box.querySelectorAll = function (sel) {
                if (sel === '[data-param-row]') return [sep, parts, without];
                if (sel === '[data-show-if]') return [without];
                if (sel === '[name],[data-param]') return [toggle];
                return [];
            };
            function card(names) {
                var step = {dataset: {process: 'parts', inapplicable: 'extract_parts'}};
                var gear = {dataset: {inapplicable: names}};
                return {dataset: {}, querySelectorAll: function () { return [step, gear]; }};
            }
            var shown = function () { return [sep, parts, without].map(function (r) {
                return r.style.display || 'shown'; }); };
            var out = [];
            window.WamaParams.setInapplicable(box, card('separate_stems remix_without'));
            out.push(shown());
            window.WamaParams.setInapplicable(box, card(''));
            out.push(shown());
            window.WamaParams.setInapplicable(box, null);
            out.push(box.hasAttribute('data-inapplicable'));
            return JSON.stringify(out);
        })()""")
        self.assertEqual([['none', 'shown', 'none'], ['shown', 'shown', 'shown'], False],
                         json.loads(out))

    def test_a_setting_the_element_does_not_serve_is_greyed_with_its_reason_then_given_back(self):
        """2026-12-04 (Fabien : « on ne le cache pas, on le désactive simplement »). The card says what it
        does not serve (`data-unserved`, `Param.applies_if`) ; its gear, the side panel and the ⚙ of a
        batch whose children ALL say so grey the row, the reason written. The next card gives it back,
        the user's value untouched. Counter-proof : a row nobody names never moves."""
        out = self.v8.eval("""(function () {
            function el(attrs) {
                var a = Object.assign({}, attrs);
                return {style: {}, classList: classList(), getAttribute: function (n) { return n in a ? a[n] : null; },
                        setAttribute: function (n, v) { a[n] = String(v); },
                        removeAttribute: function (n) { delete a[n]; },
                        hasAttribute: function (n) { return n in a; }};
            }
            function row(name) {
                var r = el({'data-param-row': name});
                r.input = {type: 'checkbox', checked: true, disabled: false, title: ''};
                r.querySelector = function () { return r.note || null; };
                r.querySelectorAll = function () { return [r.input]; };
                r.appendChild = function (n) { r.note = n; n.remove = function () { r.note = null; }; };
                return r;
            }
            var served = row('blend'), denoise = row('denoise');
            var box = el({});
            box.addEventListener = function () {};
            box.querySelectorAll = function (sel) {
                return sel === '[data-param-row]' ? [served, denoise] : []; };
            var create = document.createElement;
            document.createElement = function () { return {}; };
            function card(unserved) {
                var gear = {dataset: unserved ? {unserved: unserved} : {}};
                return {dataset: {}, querySelectorAll: function () { return [gear]; }};
            }
            var state = function () { return [served, denoise].map(function (r) {
                return [r.input.disabled, r.input.checked, r.classList.contains('opacity-50'),
                        r.note ? r.note.textContent : '', r.style.display || 'shown']; }); };
            var out = [], raw = JSON.stringify({denoise: 'images seulement'});
            window.WamaParams.setInapplicable(box, card(raw)); out.push(state());
            window.WamaParams.setInapplicable(box, card('')); out.push(state());
            [{unserved: raw}, {}].forEach(function (shared) {
                window.WamaInspector = {sharedGearValues: function () { return shared; }};
                window.WamaParams.greyBatchUnserved(box, {}); out.push(state());
            });
            delete window.WamaInspector;
            document.createElement = create;
            return JSON.stringify(out);
        })()""")
        free = [False, True, False, '', 'shown']
        greyed = [free, [True, True, True, 'images seulement', 'shown']]
        self.assertEqual([greyed, [free, free], greyed, [free, free]], json.loads(out))

    def test_a_carrier_holding_a_list_means_one_of_on_both_sides(self):
        """A carrier whose value is not known yet — the nature a Studio node will receive, image OR
        video — is a LIST (2026-10-18, `studio/services/graph_flow`): a condition holds if ONE of
        the values satisfies it, on screen (`data-any-of` hidden field) as on the server."""
        import json
        from wama.common.utils.param_schema import _show_if_met
        many = ['image', 'video']
        cases = [({'field': 'media_type', 'equals': 'image'}, True),
                 ({'field': 'media_type', 'equals': 'audio'}, False),
                 ({'field': 'media_type', 'in': ['audio', 'video']}, True),
                 ({'field': 'media_type', 'in': ['audio', 'document']}, False),
                 ({'field': 'media_type', 'not_equals': 'image'}, True),
                 ('media_type', True)]
        for cond, expected in cases:
            with self.subTest(cond=cond):
                shown = self.v8.eval(f"""(function () {{
                    var field = {{type: 'hidden', value: {json.dumps('|'.join(many))},
                                  getAttribute: function (n) {{
                                      return n === 'name' ? 'media_type' : (n === 'data-any-of' ? '1' : null); }}}};
                    var raw = {json.dumps(cond if isinstance(cond, str) else json.dumps(cond))};
                    var row = {{style: {{}}, getAttribute: function () {{ return raw; }}}};
                    var box = {{addEventListener: function () {{}}, querySelectorAll: function (sel) {{
                        return sel === '[data-show-if]' ? [row] : [field]; }}}};
                    window.WamaParams.bindConditional(box);
                    return row.style.display !== 'none';
                }})()""")
                self.assertEqual(expected, shown)
                self.assertEqual(expected, _show_if_met(cond, {'media_type': many}))

    def test_one_of_several_conditions_reads_the_same_on_both_sides(self):
        """`{any: [...]}` (2026-10-28): the output quality shows under a chosen format OR when the
        input size is kept (Fabien: « on peut vouloir garder la résolution d'origine et changer le
        format et la qualité »). Judged on screen and on the server, field by field; a branch whose
        field is not rendered keeps the row visible, the rule of a single condition."""
        import json
        from wama.common.utils.param_schema import _show_if_met
        cond = {'any': [{'field': 'output_format', 'in': ['webp', 'jpg']},
                        {'field': 'output_keep_size'}]}
        for fmt, keep in (('original', False), ('original', True), ('webp', False), ('jpg', True)):
            with self.subTest(fmt=fmt, keep=keep):
                shown = self.v8.eval(f"""(function () {{
                    var select = {{type: 'select', value: {json.dumps(fmt)},
                                   getAttribute: function (n) {{ return n === 'name' ? 'output_format' : null; }}}};
                    var toggle = {{type: 'checkbox', checked: {json.dumps(keep)},
                                   getAttribute: function (n) {{ return n === 'name' ? 'output_keep_size' : null; }}}};
                    var row = {{style: {{}}, getAttribute: function () {{ return {json.dumps(json.dumps(cond))}; }}}};
                    var box = {{addEventListener: function () {{}}, querySelectorAll: function (sel) {{
                        return sel === '[data-show-if]' ? [row] : [select, toggle]; }}}};
                    window.WamaParams.bindConditional(box);
                    return row.style.display !== 'none';
                }})()""")
                self.assertEqual(_show_if_met(cond, {'output_format': fmt, 'output_keep_size': keep}),
                                 shown)
                self.assertEqual(fmt != 'original' or keep, shown)

    def test_a_scope_keeps_every_field_one_of_several_conditions_reads(self):
        import json
        from wama.common.utils.param_schema import scoped_names
        schema = [{'name': 'output_keep_size', 'type': 'toggle'},
                  {'name': 'output_format', 'type': 'select'},
                  {'name': 'output_quality', 'type': 'select',
                   'show_if': {'any': [{'field': 'output_format', 'in': ['webp']},
                                       {'field': 'output_keep_size'}]}}]
        browser = list(self.v8.eval(
            f"window.WamaParams.scopedSchema({json.dumps(schema)}, ['output_quality'])"
            ".map(function (p) {{ return p.name; }})"))
        self.assertEqual(['output_keep_size', 'output_format', 'output_quality'], browser)
        self.assertEqual(browser, scoped_names(schema, ['output_quality']))

    def test_the_formats_of_an_unknown_nature_are_those_of_each_possible_one(self):
        """The output formats of a converter node whose input may be an image OR a video: both
        families, behind « Automatique » — « — inchangé — » only in a BATCH modal, where empty
        means « do not touch » (`read_settings_payload`)."""
        out = self.v8.eval("""(function () {
            window.WAMA_OUTPUT_FORMATS = {image: ['jpg', 'png'], video: ['mp4', 'png']};
            var p = {name: 'output_format', options_source: 'formats'};
            var item = window.WamaParams.resolvePageOptions(p, {media_type: ['image', 'video']}, 'item');
            var batch = window.WamaParams.resolvePageOptions(p, {media_type: 'image'}, 'batch');
            return {values: item.map(function (o) { return o.value; }), auto: item[0].label,
                    batchEmpty: batch[0].label, batchValue: batch[0].value};
        })()""")
        # « Automatique » has its value, `auto` (2026-11-25 : a choice is never empty) ; in a batch
        # modal the empty value stays « — inchangé — » : nothing chosen, nothing changed.
        self.assertEqual(['auto', 'jpg', 'png', 'mp4'], list(out['values']))
        self.assertIn('Automatique', out['auto'])
        self.assertEqual(('— inchangé —', ''), (out['batchEmpty'], out['batchValue']))

    def test_nothing_known_greys_nothing(self):
        """« auto » (no caps) or an undeclared capability: never grey on an absence of fact —
        FrWhisper's catalogue row does not carry its engine's flag yet."""
        greyed, auto, undeclared = self._reads([{'params': []}, None, {'task': 'ocr'}])
        self.assertTrue(greyed['disabled'])
        self.assertFalse(auto['disabled'] or undeclared['disabled'], 'restored once unknown')


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class SeveralValuesMenuTest(SimpleTestCase):
    """The ⚙ menu of a choice that keeps SEVERAL values (`Param.several`, livrable 5 of the trial
    plan, 2026-12-23 — Fabien's decision: one menu, « Auto (un modèle) », « Auto (plusieurs
    modèles) » and the models one TICKS). The <select> stays the only holder of the value; these
    tests keep its rule — what a value chooses, what a tick makes of it, what is posted, what a
    condition and a capability bound read — and its parity with the server (`posted_several`,
    `condition_met`). The ticking itself is a browser gesture (`ui_smoke`)."""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval((JS / 'wama-params.js').read_text(encoding='utf-8'))

    def _js(self, expr):
        return json.loads(self.v8.eval(f'JSON.stringify({expr})'))

    def test_a_value_and_what_it_chooses_are_one_another(self):
        cases = [('auto', {'one': True, 'many': False, 'models': []}),
                 ('a', {'one': False, 'many': False, 'models': ['a']}),
                 ('["a","b"]', {'one': False, 'many': False, 'models': ['a', 'b']}),
                 ('["auto"]', {'one': False, 'many': True, 'models': []}),
                 ('["a","auto"]', {'one': False, 'many': True, 'models': ['a']})]
        for value, state in cases:
            with self.subTest(value=value):
                self.assertEqual(state, self._js(f'window.WamaParams.severalState({json.dumps(value)})'))
                self.assertEqual(value, self._js(f'window.WamaParams.severalValue({json.dumps(state)})'))
        # A list given as a list (a card's stored value) reads the same as its JSON.
        self.assertEqual(cases[2][1], self._js("window.WamaParams.severalState(['a', 'b'])"))

    def test_what_is_posted_reads_back_the_same_on_the_server(self):
        """One model alone is that model (no plan); « auto » alone is the single auto; several, or
        the auto with several models, is a list — `posted_several` reads each as the menu means it."""
        from wama.common.utils.param_schema import posted_several
        for state, server in (({'one': True, 'many': False, 'models': []}, None),
                              ({'one': False, 'many': False, 'models': ['a']}, None),
                              ({'one': False, 'many': False, 'models': ['a', 'b']}, ['a', 'b']),
                              ({'one': False, 'many': True, 'models': []}, ['auto']),
                              ({'one': False, 'many': True, 'models': ['a']}, ['a', 'auto'])):
            with self.subTest(state=state):
                posted = self._js(f'window.WamaParams.severalValue({json.dumps(state)})')
                self.assertEqual(server, posted_several({'model': posted}, 'model'))

    def test_a_tick_follows_the_decided_outcomes(self):
        """Auto (un modèle) is exclusive; a model or Auto (plusieurs) takes its place; unticking
        the last choice leaves nothing (the caller falls back to the single auto)."""
        one = {'one': True, 'many': False, 'models': []}
        pick = lambda state, kind, on: self._js(  # noqa: E731
            f'window.WamaParams.severalPick({json.dumps(state)}, {json.dumps(kind)}, {json.dumps(on)})')
        a = pick(one, 'a', True)
        self.assertEqual({'one': False, 'many': False, 'models': ['a']}, a)
        ab = pick(a, 'b', True)
        self.assertEqual(['a', 'b'], ab['models'])
        many = pick(ab, 'many', True)
        self.assertEqual({'one': False, 'many': True, 'models': ['a', 'b']}, many)
        self.assertEqual(one, pick(many, 'one', True))
        self.assertIsNone(pick(a, 'a', False))
        self.assertIsNone(pick(one, 'one', False))

    def test_the_menu_says_a_plan_only_when_there_is_one(self):
        note = lambda state: self._js(f'window.WamaParams.severalNote({json.dumps(state)})')  # noqa: E731
        self.assertEqual('', note({'one': True, 'many': False, 'models': []}))
        self.assertEqual('', note({'one': False, 'many': False, 'models': ['a']}))
        self.assertIn('Meilleure version', note({'one': False, 'many': False, 'models': ['a', 'b']}))
        self.assertIn('curseur', note({'one': False, 'many': True, 'models': []}))

    def test_a_setting_that_combines_its_auto_says_so(self):
        """`Param.auto_combines` (2026-12-23, the Anonymizer): « Auto (plusieurs modèles) » alone is
        combined IN the card — no variation, no « Meilleure version » ; with checked models, it is
        one variation more. A setting that does not combine keeps its note (counter-check)."""
        note = lambda state, combines: self._js(  # noqa: E731
            f'window.WamaParams.severalNote({json.dumps(state)}, {json.dumps(combines)})')
        alone = note({'one': False, 'many': True, 'models': []}, True)
        self.assertIn('la card combine', alone)
        self.assertNotIn('variation', alone)
        self.assertNotIn('Meilleure version', alone)
        mixed = note({'one': False, 'many': True, 'models': ['a']}, True)
        self.assertIn('une qui combine', mixed)
        self.assertIn('Meilleure version', mixed)
        self.assertIn('une variation par modèle, puis',
                      note({'one': False, 'many': True, 'models': []}, False))
        self.assertEqual('', note({'one': True, 'many': False, 'models': []}, True))

    def test_a_condition_on_the_choice_reads_the_list_on_both_sides(self):
        """`show_if: {field: backend, equals: auto}` (the transcriber's slider): the auto with
        several models keeps it — its count follows the slider; two explicit models hide it."""
        from wama.common.utils.param_schema import condition_met
        cond = {'field': 'model', 'equals': 'auto'}
        for value in ('auto', '["auto"]', '["a","auto"]', 'a', '["a","b"]'):
            with self.subTest(value=value):
                shown = self.v8.eval(f"""(function () {{
                    var select = {{type: 'select-one', value: {json.dumps(value)},
                                   getAttribute: function (n) {{ return n === 'name' ? 'model' : null; }},
                                   hasAttribute: function (n) {{ return n === 'data-several'; }}}};
                    var row = {{style: {{}}, getAttribute: function () {{ return {json.dumps(json.dumps(cond))}; }}}};
                    var box = {{addEventListener: function () {{}}, querySelectorAll: function (sel) {{
                        return sel === '[data-show-if]' ? [row] : [select]; }}}};
                    window.WamaParams.bindConditional(box);
                    return row.style.display !== 'none';
                }})()""")
                server = json.loads(value) if value.startswith('[') else value
                self.assertEqual(condition_met(cond, {'model': server}), shown)
                self.assertEqual('auto' in value, shown)

    def test_a_capability_bound_holds_only_what_every_model_says(self):
        """« Reads this setting? » greys only if NO chosen model reads it, each known; any other
        bound, « auto » or an unknown model: nothing restricted — each variation has its own."""
        caps = {'a': {'params': []}, 'b': {'params': []}, 'c': {'params': ['hotwords']}}
        reads = {'field': 'model', 'capability': 'params', 'mode': 'reads'}
        p = {'name': 'hotwords'}
        bound = lambda keys, cf=reads: self._js(  # noqa: E731
            f'window.WamaParams.severalCaps({json.dumps(caps)}, {json.dumps(keys)}, '
            f'{json.dumps(cf)}, {json.dumps(p)})')
        self.assertEqual({'params': []}, bound(['a', 'b']))
        self.assertIsNone(bound(['a', 'c']))
        self.assertIsNone(bound(['a', 'auto']))
        self.assertIsNone(bound(['a', 'unknown']))
        self.assertIsNone(bound(['a', 'b'], {'field': 'model', 'capability': 'max_duration_s'}))

    # ── several values of ANY single-value setting (2026-12-26, Fabien: « la voie 1 ») ──────────
    def test_a_fixed_choice_holds_its_auto_as_a_value_like_another(self):
        """A choice outside the catalogue (`data-several="plain"`): no « Auto (plusieurs modèles) »,
        its « auto » is a value one ticks — and the server reads the posted value the same way
        (`posted_several`, `options_source`). Counter-check: the catalogue choice keeps its autos."""
        from wama.common.utils.param_schema import posted_several
        fixed = {'name': 'gate', 'type': 'select', 'several': True}
        state = lambda value, plain: self._js(  # noqa: E731
            f'window.WamaParams.severalState({json.dumps(value)}, {json.dumps(plain)})')
        self.assertEqual({'one': False, 'many': False, 'models': ['auto']}, state('auto', True))
        self.assertEqual({'one': False, 'many': False, 'models': ['auto', 'off']},
                         state('["auto","off"]', True))
        self.assertEqual({'one': True, 'many': False, 'models': []}, state('auto', False))
        for chosen, server in ((['auto'], 'auto'), (['auto', 'off'], ['auto', 'off'])):
            posted = self._js('window.WamaParams.severalValue(%s)' % json.dumps(
                {'one': False, 'many': False, 'models': chosen}))
            self.assertEqual(server, posted_several({'gate': posted}, 'gate', fixed) or posted)
        note = lambda models, plain: self._js(  # noqa: E731
            'window.WamaParams.severalNote(%s, false, %s)' % (
                json.dumps({'one': False, 'many': False, 'models': models}), json.dumps(plain)))
        self.assertEqual('', note(['auto'], True))
        self.assertIn('par valeur', note(['auto', 'off'], True))
        self.assertNotIn('modèle', note(['auto', 'off'], True))
        self.assertIn('par modèle', note(['a', 'b'], False))
        source = (JS / 'wama-params.js').read_text(encoding='utf-8')
        self.assertIn("p.options_source !== 'catalog'", source)

    def test_a_switch_holds_both_its_states_and_posts_what_the_server_reads(self):
        """« Essayer avec et sans »: the switch keeps its name and shows ON while it holds both; what
        `read` posts is the list the server reads back as two booleans."""
        from wama.common.utils.param_schema import posted_several
        switch = {'name': 'level', 'type': 'toggle', 'several': True}
        both = lambda value: self._js(f'window.WamaParams.holdsBoth({json.dumps(value)})')  # noqa: E731
        shown = lambda value: self._js(f'window.WamaParams.switchShown({json.dumps(value)})')  # noqa: E731
        self.assertEqual([True, True, True, False, False, False, False],
                         [both(v) for v in ([True, False], '[true,false]', ['false', 'true'],
                                            True, 'true', [True], 'not json [')])
        self.assertEqual([True, True, False, False], [shown(v) for v in ([True, False], True, False, None)])
        posted = self.v8.eval("""(function () {
            var box = {type: 'checkbox', checked: true, _wpBoth: true, dataset: {},
                       getAttribute: function (n) { return n === 'name' ? 'level' : null; }};
            var plain = {type: 'checkbox', checked: true, dataset: {},
                         getAttribute: function (n) { return n === 'name' ? 'other' : null; }};
            return JSON.stringify(window.WamaParams.read(
                {querySelectorAll: function (sel) { return sel === '[name],[data-param]' ? [box, plain] : []; }}));
        })()""")
        posted = json.loads(posted)
        self.assertIs(True, posted['other'], 'counter-check: a switch alone posts its state')
        self.assertEqual([True, False], posted_several(posted, 'level', switch))


#: A container holding a duration slider and (optionally) its model select, a catalogue stub that
#: answers at once, and what the brick needs around them. The binding is the REAL one.
FAKE_BINDING = """
var warned = [];
var console = {warn: function (m) { warned.push(String(m)); }};
window.console = console;
var CSS = {escape: function (s) { return s; }};
window.MutationObserver = null;
document.createElement = function () { return fakeNote(); };
var asked = [];
function fetch(url) {
  asked.push(String(url));
  var payload = {models: [{model_key: 'app:short', capabilities: {max_duration_s: 30}},
                          {model_key: 'app:long',  capabilities: {max_duration_s: 300}}]};
  return {then: function (f) { return Promise.resolve(f({json: function () { return payload; }})); }};
}
function fakeField(value, max) {
  var el = fakeRange(value, max), listeners = {};
  el.addEventListener = function (type, f) { (listeners[type] = listeners[type] || []).push(f); };
  el.closest = function () { return null; };
  el.parentNode = {appendChild: function () {}};
  return el;
}
function fakeContainer(fields) {
  return {querySelector: function (sel) { return fields[sel.slice(1)] || null; },
          querySelectorAll: function () { return []; }, addEventListener: function () {}};
}
var SCHEMA = [{name: 'model', type: 'select', help_source: 'app', dom_id: {panel: 'm'}},
              {name: 'duration', type: 'range', min: 10, max: 600, dom_id: {panel: 'd'},
               cap_from: {field: 'model', capability: 'max_duration_s'}}];
"""


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class CapFromBindingTest(SimpleTestCase):
    """The WIRING of a bound setting — two silent failures closed on 2026-10-02 (composer)."""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval(FAKE_BINDING)
        self.v8.eval((JS / 'wama-params.js').read_text(encoding='utf-8'))

    def test_a_setting_rendered_without_its_model_field_says_so(self):
        """A panel split into several hosts, each rendered from a FILTERED schema: the bound was
        inactive and nothing said it."""
        self.v8.eval("""var lone = fakeContainer({d: fakeField(600, '600')});
            window.WamaParams.bindCapFrom(lone, SCHEMA.slice(1), 'panel');""")
        warned = list(self.v8.eval('warned'))
        self.assertEqual(1, len(warned), warned)
        self.assertIn('duration', warned[0])
        self.assertIn('borne inactive', warned[0])

    def test_rendered_together_the_slider_stops_at_the_model_capability(self):
        self.v8.eval("""var d = fakeField(600, '600'), m = fakeField('app:short', '');
            var both = fakeContainer({d: d, m: m});
            window.WamaParams.bindCapFrom(both, SCHEMA, 'panel');""")
        self.assertEqual(['30', '30', 0], list(self.v8.eval('[String(d.max), String(d.value), warned.length]')))

    def test_a_select_fed_by_task_needs_no_source_of_its_own(self):
        """2026-12-30, seen on the Modeler page: its model select is drawn by TASK over two sources, so it names none —
        every setting bound to it was left inactive, with one console warning. Its own domain is where the cards are read."""
        self.v8.eval("""var d = fakeField(600, '600'), m = fakeField('app:short', '');
            var byTask = {name: 'model', type: 'select', options_source: 'catalog', options_query: {task: 'one,two'}, dom_id: {panel: 'm'}};
            window.WamaParams.bindCapFrom(fakeContainer({d: d, m: m}), [byTask, SCHEMA[1]], 'panel');""")
        self.assertEqual(['30', 0], list(self.v8.eval('[String(d.max), warned.length]')))
        self.assertRegex(self.v8.eval('asked[0]'), r'\?task=one(,|%2C)two')
        # Counter-test: a select that is neither fed by the catalogue nor names a source has no cards to read, and says so.
        self.v8.eval("""var e = fakeField(600, '600');
            window.WamaParams.bindCapFrom(fakeContainer({d: e, m: m}), [{name: 'model', type: 'select', dom_id: {panel: 'm'}}, SCHEMA[1]], 'panel');""")
        self.assertEqual(['600', 1], list(self.v8.eval('[String(e.max), warned.length]')))

    def test_values_set_by_program_replay_the_bound(self):
        """A batch modal sets the model of its first daughter through `apply` — no `change`."""
        self.v8.eval("""var d = fakeField(20, '600'), m = fakeField('app:long', '');
            var modal = fakeContainer({d: d, m: m});
            window.WamaParams.bindCapFrom(modal, SCHEMA, 'panel');""")
        self.assertEqual('300', self.v8.eval('String(d.max)'))
        self.v8.eval("m.value = 'app:short'; window.WamaParams.apply(modal, {});")
        self.assertEqual('30', self.v8.eval('String(d.max)'), 'the bound kept the previous model')

    def test_a_setting_absent_from_the_container_is_left_alone(self):
        """Counter-test: a schema passed whole to a container that holds none of it warns nobody."""
        self.v8.eval("window.WamaParams.bindCapFrom(fakeContainer({}), SCHEMA, 'panel');")
        self.assertEqual(0, self.v8.eval('warned.length'))


#: A width × height pair bound by « sizes » (2026-11-29), a model select, and a stand-in for the
#: common route `common:api_model_sizes` : `app:fixed` imposes 256×256, any other model offers its
#: native 1024×1024 first, then 1344×768, within 512-1536.
FAKE_SIZES = """
var warned = [], asked = [];
var console = {warn: function (m) { warned.push(String(m)); }};
window.console = console;
var CSS = {escape: function (s) { return s; }};
window.MutationObserver = null;
function fetch(u) {
  asked.push(u);
  var fixed = u.indexOf('model=app%3Afixed') >= 0;
  var payload = fixed
    ? {config: {min_size: 256, max_size: 256, fixed: true}, sizes: [{key: '256x256', label: '256x256 (natif)'}]}
    : {config: {min_size: 512, max_size: 1536, fixed: false},
       sizes: [{key: '1024x1024', label: '1024x1024 (natif)'}, {key: '1344x768', label: '1344x768 (16:9)'}]};
  return Promise.resolve({ok: true, json: function () { return payload; }});
}
function listening(el) {
  var listeners = {};
  el.dispatched = [];
  el.addEventListener = function (type, f) { (listeners[type] = listeners[type] || []).push(f); };
  el.dispatchEvent = function (e) {
    el.dispatched.push(e.type + (e.wamaGesture ? '!' : ''));
    (listeners[e.type] || []).forEach(function (f) { f(e); });
  };
  return el;
}
var inserted = [];
var body = {insertBefore: function (node) { inserted.push(node); }};
var row = {parentNode: body};
function numberField(id, value) {
  return listening({id: id, value: String(value), disabled: false, dataset: {},
                    closest: function () { return row; }});
}
var picker, pickerNote;
document.createElement = function () {
  picker = listening({innerHTML: '', value: ''});
  pickerNote = {textContent: ''};
  return {className: '', hidden: false, innerHTML: '',
          querySelector: function (sel) { return sel === 'select' ? picker : pickerNote; }};
};
var SIZES_SCHEMA = [
  {name: 'model', type: 'select', help_source: 'app', dom_id: {panel: 'm'}},
  {name: 'width', type: 'number', dom_id: {panel: 'w'},
   cap_from: {field: 'model', capability: 'native_resolution', mode: 'sizes', pair: 'height'}},
  {name: 'height', type: 'number', dom_id: {panel: 'h'}}];
var w, h, m, box;
function bindSizes(model, width, height, values, schema) {
  w = numberField('w', width); h = numberField('h', height);
  m = listening({value: model});
  var fields = {w: w, h: h, m: m};
  box = {querySelector: function (sel) { return fields[sel.slice(1)] || null; },
         querySelectorAll: function () { return []; }, addEventListener: function () {}};
  window.WamaParams.bindCapFrom(box, schema || SIZES_SCHEMA, 'panel', values || {});
}
"""


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class SizesBindingTest(SimpleTestCase):
    """The SIZE CHOICE of a width × height pair (`cap_from` mode `sizes`, 2026-11-29) — the
    imager's hand-written widget, three copies off the schema, ported to the common binding."""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval(FAKE_SIZES)
        self.v8.eval((JS / 'wama-params.js').read_text(encoding='utf-8'))

    def _state(self):
        return self.v8.eval("""({w: String(w.value), h: String(h.value), pick: String(picker.value),
            locked: [w.disabled, h.disabled], options: picker.innerHTML, note: pickerNote.textContent,
            written: w.dispatched.concat(h.dispatched), asked: asked.slice()})""")

    def test_an_offered_size_is_shown_and_nothing_is_written(self):
        self.v8.eval("bindSizes('app:free', 1344, 768);")
        st = self._state()
        self.assertEqual(('1344', '768', '1344x768'), (st['w'], st['h'], st['pick']))
        self.assertEqual([], list(st['written']))
        self.assertIn('1024x1024 (natif)', st['options'])

    def test_choosing_a_size_writes_both_settings_as_a_gesture(self):
        self.v8.eval("bindSizes('app:free', 1344, 768);")
        self.v8.eval("picker.value = '1024x1024'; picker.dispatchEvent(new Event('change'));")
        st = self._state()
        self.assertEqual(('1024', '1024'), (st['w'], st['h']))
        self.assertEqual(['input!', 'change!', 'input!', 'change!'], list(st['written']))

    def test_the_elements_own_size_within_the_bounds_stays_its_own(self):
        """A size the assistant or the Studio posted (1000×600) is no preset: kept, offered as
        « personnalisée » — the modal used to replace it by the first preset at save."""
        self.v8.eval("bindSizes('app:free', 1000, 600);")
        st = self._state()
        self.assertEqual(('1000', '600', '1000x600'), (st['w'], st['h'], st['pick']))
        self.assertIn('1000x600 (personnalisée)', st['options'])
        self.assertEqual([], list(st['written']))

    def test_a_size_beyond_the_bounds_gives_way_to_the_first_offered(self):
        self.v8.eval("bindSizes('app:free', 2048, 2048);")
        st = self._state()
        self.assertEqual(('1024', '1024', '1024x1024'), (st['w'], st['h'], st['pick']))
        self.assertEqual(['input', 'change', 'input', 'change'], list(st['written']),
                         'written by program, not as a gesture')

    def test_a_fixed_size_is_imposed_locked_and_said_then_released(self):
        self.v8.eval("bindSizes('app:fixed', 1024, 1024);")
        st = self._state()
        self.assertEqual(('256', '256', [True, True]), (st['w'], st['h'], list(st['locked'])))
        self.assertIn('256x256', st['note'])
        self.v8.eval("m.value = 'app:free'; m.dispatchEvent(new Event('change'));")
        st = self._state()
        self.assertEqual([False, False], list(st['locked']), 'another model frees the pair')
        self.assertEqual('', st['note'])

    def test_a_model_chosen_by_gesture_writes_the_size_it_imposes_as_a_gesture(self):
        """The size the model change rewrites is the user's decision (2026-12-01) : the Studio
        records only gestures — written by program, a node kept the old size and ran with it."""
        self.v8.eval("bindSizes('app:free', 1344, 768);")
        self.v8.eval("m.value = 'app:fixed'; var e = new Event('change'); e.wamaGesture = true;"
                     " m.dispatchEvent(e);")
        st = self._state()
        self.assertEqual(('256', '256'), (st['w'], st['h']))
        self.assertEqual(['input!', 'change!', 'input!', 'change!'], list(st['written']))

    def test_values_set_by_program_replay_the_choice(self):
        """The inspector shows a card in the panel through `apply` — no `change` on the model."""
        self.v8.eval("bindSizes('app:free', 1344, 768);")
        self.v8.eval("m.value = 'app:fixed'; window.WamaParams.apply(box, {});")
        self.assertEqual(('256', '256'), (self._state()['w'], self._state()['h']))

    def test_the_input_image_of_the_element_goes_to_the_route(self):
        self.v8.eval("bindSizes('app:free', 1344, 768, {reference_size: [1600, 1200]});")
        st = self._state()
        self.assertTrue(any('ref=1600x1200' in u for u in st['asked']), st['asked'])
        self.assertIn("ratio de l'image d'entrée", st['note'])

    def test_a_pair_missing_from_the_render_says_so(self):
        """Counter-test: the carrier rendered without its pair — no choice, and the console says it."""
        self.v8.eval("bindSizes('app:free', 1344, 768, {}, SIZES_SCHEMA.slice(0, 2).concat("
                     "[{name: 'height', type: 'number', dom_id: {panel: 'absent'}}]));")
        warned = list(self.v8.eval('warned'))
        self.assertEqual(1, len(warned), warned)
        self.assertIn('choix de taille absent', warned[0])
        self.assertEqual(0, self.v8.eval('inserted.length'))


#: A steps slider bound by « recommended » (2026-12-01), its model select, and a catalogue stub :
#: `app:distilled` recommends 8 steps, `app:full` 50, `app:silent` nothing.
FAKE_RECOMMENDED = """
var warned = [], notes = [];
var console = {warn: function (m) { warned.push(String(m)); }};
window.console = console;
var CSS = {escape: function (s) { return s; }};
window.MutationObserver = null;
document.createElement = function () { var n = fakeNote(); notes.push(n); return n; };
function fetch() {
  var payload = {models: [{model_key: 'app:distilled', capabilities: {recommended_steps: 8}},
                          {model_key: 'app:full', capabilities: {recommended_steps: 50}},
                          {model_key: 'app:silent', capabilities: {}}]};
  return {then: function (f) { return Promise.resolve(f({json: function () { return payload; }})); }};
}
function listened(el) {
  var listeners = {};
  el.dispatched = [];
  el.addEventListener = function (type, f) { (listeners[type] = listeners[type] || []).push(f); };
  el.dispatchEvent = function (e) {
    el.dispatched.push(e.type + (e.wamaGesture ? '!' : ''));
    (listeners[e.type] || []).forEach(function (f) { f(e); });
  };
  el.closest = function () { return null; };
  el.parentNode = {appendChild: function () {}};
  return el;
}
var REC_SCHEMA = [
  {name: 'model', type: 'select', help_source: 'app', dom_id: {panel: 'm'}},
  {name: 'steps', type: 'model_range', min: 1, max: 100, dom_id: {panel: 's'},
   cap_from: {field: 'model', capability: 'recommended_steps', mode: 'recommended', unit: ' pas'}}];
var s, m, box;
function bindRecommended(model, steps) {
  s = listened({value: String(steps), min: '1', max: '100', dataset: {recommended: 'recommended_steps'},
                disabled: false});
  m = listened({value: model});
  var fields = {s: s, m: m};
  box = {querySelector: function (sel) { return fields[sel.slice(1)] || null; },
         querySelectorAll: function () { return []; }, addEventListener: function () {}};
  window.WamaParams.bindCapFrom(box, REC_SCHEMA, 'panel');
}
function choose(model, gesture) {
  m.value = model;
  var e = new Event('change');
  if (gesture) e.wamaGesture = true;
  m.dispatchEvent(e);
}
"""


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class RecommendedBindingTest(SimpleTestCase):
    """The value the chosen model RECOMMENDS (`cap_from` mode `recommended`) is what an EMPTY
    `model_range` stands for (Fabien, 2026-12-03) : shown beside the slider, never written into the
    setting — it was written at the model change (2026-12-01), which left « auto » at 30 steps."""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval(FAKE_RECOMMENDED)
        self.v8.eval((JS / 'wama-params.js').read_text(encoding='utf-8'))

    # The binding is registered once the catalogue has answered (a promise) : V8 runs it at the
    # end of an `eval` — the gesture is therefore played in a LATER one, never in the same.

    def _state(self):
        return self.v8.eval("""({value: String(s.value), caps: JSON.stringify(s.wamaModelCaps),
            note: notes.map(function (n) { return n.textContent; }).join('|'),
            written: s.dispatched.filter(function (t) {
            return t === 'input' || t === 'change' || t === 'input!' || t === 'change!'; })})""")

    def test_a_chosen_model_says_its_value_and_writes_nothing(self):
        self.v8.eval("bindRecommended('app:distilled', 30);")
        self.assertIn('Recommandé pour ce modèle : 8 pas', self._state()['note'])
        for gesture in ('true', 'false'):
            with self.subTest(gesture=gesture):
                self.v8.eval(f"choose('app:full', {gesture});")
                st = self._state()
                self.assertEqual(('30', []), (st['value'], list(st['written'])), "the user's value stays")
                self.assertIn('50 pas', st['note'])
                self.assertIn('"recommended_steps":50', st['caps'], 'the slider reads the sheet of the model')
                self.v8.eval("choose('app:distilled', false);")

    def test_a_model_recommending_nothing_says_nothing(self):
        self.v8.eval("bindRecommended('app:silent', 30);")
        self.assertEqual('', self._state()['note'].strip('|'))

    def test_empty_shows_the_models_value_and_stays_empty(self):
        """The field of the temperature, for any range left to the model : its own capability."""
        out = self.v8.eval("""(function () {
            function cls() { var on = {}; return {on: on, contains: function (c) { return !!on[c]; },
              toggle: function (c, v) { on[c] = !!v; }}; }
            var parts = {'.wama-temperature-value': {value: ''},
              '.wama-temperature-slider': {value: '50', disabled: false, classList: cls(),
                dataset: {recommended: 'recommended_steps'}, wamaModelCaps: {recommended_steps: 8}},
              '.wama-temperature-own': {checked: false, disabled: false},
              '.wama-temperature-val': {textContent: ''}};
            var wrap = {classList: {contains: function () { return true; }},
                        querySelector: function (sel) { return parts[sel] || null; }};
            function state() { return [parts['.wama-temperature-value'].value,
              String(parts['.wama-temperature-slider'].value), parts['.wama-temperature-val'].textContent,
              parts['.wama-temperature-own'].checked]; }
            window.WamaParams.syncTemperature(wrap); var empty = state();
            parts['.wama-temperature-value'].value = '20';
            window.WamaParams.syncTemperature(wrap);
            return JSON.stringify([empty, state()]); })()""")
        self.assertEqual([['', '8', '8', True], ['20', '20', '20', False]], json.loads(out))


#: The composer's processes as the page receives them (`WAMA_APP_PROCESSES`), with what each one
#: requires from the model of the card (`ProcessSpec.needs`, 2026-11-05). The full score of the
#: INPUT requires a MUSIC model since 2026-11-07 (no longer a model taking a cover : the render is
#: optional) — held against the real pipeline by `test_the_fixture_is_what_the_real_pipeline_says`.
NEEDS_PROCESSES = [
    {'key': 'parts', 'label': 'Partition complète', 'optional': True, 'model_field': 'model',
     'needs': {'field': 'task', 'in': ['text-to-music']}},
    {'key': 'render', 'label': 'Rendu', 'optional': False},
    {'key': 'rendered_parts', 'label': 'Partition de sortie', 'optional': True, 'model_field': 'model',
     'needs': {'field': 'task', 'in': ['text-to-music']}},
    {'key': 'rendered_lyrics', 'label': 'Paroles de sortie', 'optional': True, 'model_field': 'model',
     'needs': 'supports_vocals'},
]
SFX = {'task': 'text-to-audio', 'supports_vocals': False}
SONG = {'task': 'text-to-music', 'supports_vocals': True}
COVER = {'task': 'text-to-music', 'supports_vocals': False, 'inputs_optional': ['work_audio']}


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class SettingsFollowWhatTheModelServesTest(SimpleTestCase):
    """2026-11-05, Fabien : « quelle capacité du modèle rend ce réglage utile ? » — a sound effect
    model showed the score and lyrics settings. A process DECLARES what it requires from the model
    (`ProcessSpec.needs`, a `show_if` condition judged on the model's capabilities) ; a setting that
    only serves such processes is hidden under a model that does not satisfy them, and a section
    whose settings are all hidden goes with them. The same data is judged on the server."""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval(FAKE_BINDING)
        self.v8.eval((JS / 'wama-params.js').read_text(encoding='utf-8'))

    def _needs(self, stales):
        return json.loads(self.v8.eval(
            f"JSON.stringify(window.WamaParams.settingNeeds({json.dumps({'stales': stales})}, "
            f"{json.dumps(NEEDS_PROCESSES)}))"))

    def test_a_setting_requires_what_every_process_it_serves_requires(self):
        self.assertEqual({'needs': 'supports_vocals', 'field': 'model'}, self._needs(['rendered_lyrics']))
        self.assertEqual({'needs': {'any': [NEEDS_PROCESSES[0]['needs'], NEEDS_PROCESSES[2]['needs']]},
                          'field': 'model'}, self._needs(['parts', 'rendered_parts']),
                         'serving two processes, one of them suffices')
        self.assertIsNone(self._needs(['render']), 'a process without requirement')
        self.assertIsNone(self._needs(['parts', 'render']), 'one served process requires nothing')
        self.assertIsNone(self._needs([]))

    def test_the_fixture_is_what_the_real_pipeline_says(self):
        """The fixture above is a copy : it drifted once (2026-11-07). Held against the REAL
        composer pipeline."""
        from wama.composer.function_specs import PIPELINE
        for process in NEEDS_PROCESSES:
            with self.subTest(process=process['key']):
                self.assertEqual(PIPELINE.spec(process['key']).needs, process.get('needs'))

    def test_the_condition_reads_the_same_on_capabilities_in_the_browser_and_on_the_server(self):
        from wama.common.utils.param_schema import condition_met
        for process in NEEDS_PROCESSES:
            if 'needs' not in process:
                continue
            for caps in (SFX, SONG, COVER, {}):
                with self.subTest(needs=process['needs'], caps=caps):
                    shown = self.v8.eval(
                        f"window.WamaParams.conditionMet({json.dumps(process['needs'])}, "
                        f"function (name) {{ return {json.dumps(caps)}[name]; }})")
                    self.assertEqual(condition_met(process['needs'], caps), shown)
        self.assertFalse(condition_met('supports_vocals', {}), 'an absent capability is not satisfied')

    def test_every_requirement_of_the_composer_reads_the_same_on_both_sides(self):
        """2026-11-06 : `all` and `not` entered the grammar for « follows a score WITHOUT taking the
        audio » (`extract_score`). Every `needs` the REAL pipeline declares is judged by the two
        readers on the capabilities of each kind of model — a list copied here would not see a
        requirement added tomorrow."""
        from wama.common.utils.param_schema import condition_met
        from wama.composer.function_specs import PIPELINE
        score = {'task': 'text-to-music', 'inputs_optional': ['work_score'], 'supports_score_planning': True}
        both = {'task': 'text-to-music', 'inputs_optional': ['work_score', 'work_audio']}
        # `required_by` (2026-11-07) is the same grammar, judged on the same line : read here too.
        declared = ([spec.needs for spec in PIPELINE.ordered() if spec.needs]
                    + [spec.required_by for spec in PIPELINE.ordered() if spec.required_by])
        self.assertGreaterEqual(len(declared), 7)
        for needs in declared:
            for caps in (SFX, SONG, COVER, score, both, {}):
                with self.subTest(needs=needs, caps=caps):
                    shown = self.v8.eval(
                        f"window.WamaParams.conditionMet({json.dumps(needs)}, "
                        f"function (name) {{ return {json.dumps(caps)}[name]; }})")
                    self.assertEqual(condition_met(needs, caps), shown)
        covers_by_score = PIPELINE.spec('extract_score').required_by
        self.assertEqual((True, False, False), (condition_met(covers_by_score, score),
                                                condition_met(covers_by_score, both),
                                                condition_met(covers_by_score, COVER)))

    def test_a_value_set_without_a_gesture_redraws_the_help_of_its_model(self):
        """2026-11-06, seen in the browser : the batch ⚙ set « MusicGen Small » and its help still
        described « auto » — `apply` sets values without a `change` event. The help is replayed with
        the other value-bound bindings (`_wpCapApply`)."""
        self.v8.eval("""
            var said = [];
            var sel = {value: 'auto', type: 'select-one', getAttribute: function (a) {
                         return a === 'name' ? 'model' : null; }};
            document.getElementById = function (id) { return id === 'm' ? sel : (id === 'm-help' ? {} : null); };
            window.WamaModelHelp = {init: function (cfg) {
              said.push(document.getElementById(cfg.selectId).value);
              return {render: function () { said.push(document.getElementById(cfg.selectId).value); }}; }};
            var box = {querySelectorAll: function (s) { return s === '[name],[data-param]' ? [sel] : []; },
                       querySelector: function () { return null; }, addEventListener: function () {}};
            window.WamaParams.bindModelHelp(box, [{name: 'model', type: 'select', dom_id: {panel: 'm'},
                                                   help_fallback: {auto: 'Choix automatique'}}], 'panel');
            window.WamaParams.apply(box, {model: 'composer:musicgen-small'});""")
        self.assertEqual(['auto', 'composer:musicgen-small'], json.loads(self.v8.eval('JSON.stringify(said)')))

    def test_all_and_not_are_read_by_the_conditions_of_the_settings_too(self):
        """The same grammar drives `show_if` : the fields a condition reads are those of each branch
        (what `scopedSchema` / `scoped_names` follow), on both sides."""
        from wama.common.utils.param_schema import condition_fields, condition_text
        cond = {'all': [{'field': 'a', 'equals': 'x'}, {'not': {'field': 'b', 'in': ['y']}}]}
        self.assertEqual(['a', 'b'], condition_fields(cond))
        # … and the grammar is SAID as it is read, whatever the form (`condition_text`, 2026-12-02).
        for form, said in ((cond, 'a = "x" et pas (b = "y")'),
                           ({'any': [cond, {'field': 'c', 'not_equals': 'z'}]},
                            '(a = "x" et pas (b = "y")) ou c ≠ "z"'),
                           ({'field': 'd', 'equals': True}, 'd = true'),
                           ({'field': 'e', 'in': ['u', 'v', 'u']}, 'e = "u" | "v"'),
                           ('f', 'f est posé'), (None, '')):
            with self.subTest(form=form):
                self.assertEqual(said, condition_text(form))
        self.assertEqual(['a', 'b'], json.loads(self.v8.eval(
            f"JSON.stringify(window.WamaParams.conditionFields({json.dumps(cond)}))")))
        for values, expected in (({'a': 'x', 'b': 'z'}, True), ({'a': 'x', 'b': 'y'}, False),
                                 ({'a': 'w', 'b': 'z'}, False)):
            with self.subTest(values=values):
                self.assertIs(expected, self.v8.eval(
                    f"window.WamaParams.conditionMet({json.dumps(cond)}, "
                    f"function (n) {{ return {json.dumps(values)}[n]; }})"))

    def _bind(self, model_key):
        """Rows of the composer's settings under the model `model_key`, after the binding."""
        self.v8.eval(f"""
            function fetch() {{
              var payload = {{models: [{{model_key: 'composer:audiogen', capabilities: {json.dumps(SFX)}}},
                                       {{model_key: 'composer:singer', capabilities: {json.dumps(SONG)}}},
                                       {{model_key: 'composer:cover', capabilities: {json.dumps(COVER)}}}]}};
              return {{then: function (f) {{ return Promise.resolve(f({{json: function () {{ return payload; }}}})); }}}};
            }}
            function classes() {{
              var on = {{}};
              return {{toggle: function (n, v) {{ on[n] = !!v; }},
                       contains: function (n) {{ return !!on[n]; }}}};
            }}
            function row(name, needs) {{
              return {{name: name, hidden: false, classList: classes(), getAttribute: function (a) {{
                return a === 'data-needs' ? JSON.stringify(needs.needs)
                     : (a === 'data-needs-field' ? needs.field : null); }}}};
            }}
            var NEEDS = {json.dumps({'parts_model': self._needs(['parts', 'rendered_parts']),
                                     'extract_parts': self._needs(['parts']),
                                     'lyrics_model': self._needs(['rendered_lyrics'])})};
            var rows = {{parts_model: row('parts_model', NEEDS.parts_model),
                         extract_parts: row('extract_parts', NEEDS.extract_parts),
                         lyrics_model: row('lyrics_model', NEEDS.lyrics_model)}};
            function section(members) {{
              return {{hidden: false, classList: classes(), querySelector: function () {{ return null; }},
                       querySelectorAll: function () {{ return members(); }}}};
            }}
            var partsSection = section(function () {{ return [rows.extract_parts, rows.parts_model]; }});
            var lyricsSection = section(function () {{ return [rows.lyrics_model]; }});
            var m = fakeField({json.dumps(model_key)}, '');
            var box = {{_wpCapApply: [], querySelector: function (sel) {{ return sel === '#m' ? m : null; }},
                        querySelectorAll: function (sel) {{
                          if (sel === '[data-group]') return [partsSection, lyricsSection];
                          return [rows.parts_model, rows.extract_parts, rows.lyrics_model]; }},
                        addEventListener: function () {{}}}};
            window.WamaParams.bindProcessNeeds(box, [{{name: 'model', type: 'select', help_source: 'composer',
                                                      dom_id: {{panel: 'm'}}}}], 'panel');""")
        # GREYED, never hidden (2026-11-07, Fabien : « grisée ») : the unserved mark and its class.
        return json.loads(self.v8.eval(
            "JSON.stringify({extract_parts: !!rows.extract_parts._wpUnserved,"
            " parts_model: !!rows.parts_model._wpUnserved, lyrics_model: !!rows.lyrics_model._wpUnserved,"
            " parts_section: partsSection.classList.contains('wama-proc-section--unserved'),"
            " lyrics_section: lyricsSection.classList.contains('wama-proc-section--unserved'),"
            " hidden: [rows.extract_parts, rows.parts_model, rows.lyrics_model, partsSection,"
            "          lyricsSection].some(function (e) { return e.hidden; }),"
            " greyed_row: rows.lyrics_model.classList.contains('wama-param--unserved')})"))

    def test_under_a_sound_effect_model_the_score_and_lyrics_settings_and_sections_are_greyed(self):
        self.assertEqual({'extract_parts': True, 'parts_model': True, 'lyrics_model': True,
                          'parts_section': True, 'lyrics_section': True, 'hidden': False,
                          'greyed_row': True}, self._bind('composer:audiogen'))

    def test_each_model_keeps_what_it_serves(self):
        # The full score of the INPUT needs a MUSIC model since 2026-11-07 (it no longer depends on
        # the model taking a cover : the render is optional) — a singer serves it.
        self.assertEqual({'extract_parts': False, 'parts_model': False, 'lyrics_model': False,
                          'parts_section': False, 'lyrics_section': False, 'hidden': False,
                          'greyed_row': False}, self._bind('composer:singer'),
                         'a singer : the scores and the lyrics stay')
        self.assertEqual({'extract_parts': False, 'parts_model': False, 'lyrics_model': True,
                          'parts_section': False, 'lyrics_section': True, 'hidden': False,
                          'greyed_row': True}, self._bind('composer:cover'))

    def test_the_settings_and_the_card_say_the_same_reason(self):
        """One decision, one wording : the greyed settings say what the card strip says."""
        from wama.common.services.process_pipeline import AppPipeline
        js = (JS / 'wama-params.js').read_text(encoding='utf-8')
        self.assertIn(f"var UNSERVED_NOTE = '{AppPipeline.REASONS['model']}.';", js)
        # And an imposed step says what the strip says (2026-11-18 : by the model, or by a step).
        self.assertIn(f"var IMPOSED_NOTE = '{AppPipeline.IMPOSED_BY_MODEL}.';", js)
        self.assertIn(f'var IMPOSED_BY_STEP_NOTE = "{AppPipeline.IMPOSED_BY_STEP}.";', js)

    def test_under_auto_nothing_is_greyed(self):
        """The draw is not known : nothing is guessed (the rule of `cap_from`)."""
        self.assertEqual({'extract_parts': False, 'parts_model': False, 'lyrics_model': False,
                          'parts_section': False, 'lyrics_section': False, 'hidden': False,
                          'greyed_row': False}, self._bind('auto:text-to-music'))

    def test_a_step_the_model_imposes_is_checked_and_locked_and_the_user_value_still_posts(self):
        """`required_by` (2026-11-07, « partition réduite autonome ») : under a model that covers by
        its score, the switch of the reduced score is checked and locked, the section says why ;
        `read()` still posts the USER's value (the server imposes on its own), and another model
        gives it back."""
        imposed = {'all': [{'field': 'inputs_optional', 'in': ['work_score']},
                           {'not': {'field': 'inputs_optional', 'in': ['work_audio']}}]}
        by_score = {'task': 'text-to-music', 'inputs_optional': ['work_score']}
        self.v8.eval(f"""
            function fetch() {{
              var payload = {{models: [{{model_key: 'composer:yue', capabilities: {json.dumps(by_score)}}},
                                       {{model_key: 'composer:melody', capabilities: {json.dumps(COVER)}}}]}};
              return {{then: function (f) {{ return Promise.resolve(f({{json: function () {{ return payload; }}}})); }}}};
            }}
            var box = {{type: 'checkbox', checked: false, disabled: false, dataset: {{}},
                        getAttribute: function (a) {{ return a === 'name' ? 'extract_reduced_score' : null; }},
                        dispatchEvent: function () {{}}}};
            var sw = {{hidden: false, classList: {{toggle: function () {{}}}},
                       querySelector: function (s) {{ return s === 'input[type="checkbox"]' ? box : null; }},
                       getAttribute: function (a) {{
                         return a === 'data-imposed-by' ? {json.dumps(json.dumps(imposed))}
                              : (a === 'data-needs-field' ? 'model' : null); }}}};
            var m = fakeField('composer:yue', '');
            var host = {{_wpCapApply: [], querySelector: function (sel) {{ return sel === '#m' ? m : null; }},
                         querySelectorAll: function (sel) {{
                           if (sel === '[data-group]') return [];
                           if (sel === '[name],[data-param]') return [box];
                           if (sel === '[data-replace-own="1"]') return [];
                           return [sw]; }},
                         addEventListener: function () {{}}}};
            window.WamaParams.bindProcessNeeds(host, [{{name: 'model', type: 'select', help_source: 'composer',
                                                       dom_id: {{panel: 'm'}}}}], 'panel');""")
        under_yue = json.loads(self.v8.eval(
            "JSON.stringify([box.checked, box.disabled, window.WamaParams.read(host).extract_reduced_score,"
            " sw.title])"))
        self.assertEqual([True, True, False, 'Imposée par le modèle choisi.'], under_yue,
                         'checked and locked for the eye ; the user value (unchecked) is posted')
        back = json.loads(self.v8.eval(
            "m.value = 'composer:melody'; host._wpCapApply.forEach(function (f) { f(); });"
            " JSON.stringify([box.checked, box.disabled, sw.title])"))
        self.assertEqual([False, False, ''], back, 'another model gives the user value back')

    def test_a_step_another_step_imposes_is_checked_and_locked_while_that_step_is_on(self):
        """`required_by_steps` (2026-11-18, the transcriber's denoising imposes its leveling) : the
        imposing step's switch, checked, checks and locks this one and says which step ; `read()`
        still posts the USER's value (the server imposes on its own) ; unchecked, it gives it back.
        No model is involved : the lock holds without a model select (`schema` empty)."""
        self.v8.eval("""
            var heard = [];
            var box = {type: 'checkbox', checked: false, disabled: false, dataset: {},
                       getAttribute: function (a) { return a === 'name' ? 'wants_prepare' : null; },
                       dispatchEvent: function () {}};
            var imposer = {type: 'checkbox', checked: true,
                           addEventListener: function (t, f) { heard.push(f); }};
            var sw = {hidden: false, classList: {toggle: function () {}},
                      querySelector: function (s) { return s === 'input[type="checkbox"]' ? box : null; },
                      getAttribute: function (a) {
                        return a === 'data-imposed-by-steps'
                          ? JSON.stringify([{toggle: 'wants_clean', label: 'Nettoyage'}]) : null; }};
            var host = {_wpCapApply: [],
                        querySelector: function (sel) { return sel.indexOf('wants_clean') !== -1 ? imposer : null; },
                        querySelectorAll: function (sel) {
                          if (sel === '[data-group]') return [];
                          if (sel === '[name],[data-param]') return [box];
                          if (sel === '[data-replace-own="1"]') return [];
                          return [sw]; },
                        addEventListener: function () {}};
            window.WamaParams.bindProcessNeeds(host, [], 'panel');""")
        locked = json.loads(self.v8.eval(
            "JSON.stringify([box.checked, box.disabled, window.WamaParams.read(host).wants_prepare, sw.title])"))
        self.assertEqual([True, True, False, "Imposée par l'étape « Nettoyage »."], locked,
                         'checked and locked for the eye ; the user value (unchecked) is posted')
        freed = json.loads(self.v8.eval(
            "imposer.checked = false; heard.forEach(function (f) { f(); });"
            " JSON.stringify([box.checked, box.disabled, sw.title])"))
        self.assertEqual([False, False, ''], freed, 'the imposing step off : the user value is back')

    def test_a_step_locks_only_what_it_reads(self):
        """`reads` (2026-12-04) : the composer's render is always on, and locked « Refusion » on every
        card, cover or not ; it imposes it only while its read switch is checked — the server's rule."""
        out = json.loads(self.v8.eval("""(function () {
            var heard = [], listen = function (t, f) { heard.push(f); };
            var box = {checked: false, disabled: false, dispatchEvent: function () {}};
            var inputs = {wants_render: {checked: true, addEventListener: listen},
                          from_mix: {checked: false, addEventListener: listen}};
            var sw = {querySelector: function () { return box; },
                      getAttribute: function (a) {
                        return a === 'data-imposed-by-steps' ? JSON.stringify(
                          [{toggle: 'wants_render', label: 'Rendu', reads: ['from_mix']}]) : null; }};
            var host = {querySelector: function (sel) {
                          var name = Object.keys(inputs).filter(function (n) { return sel.indexOf(n) !== -1; })[0];
                          return name ? inputs[name] : null; },
                        querySelectorAll: function (sel) { return sel === '[data-group]' ? [] : [sw]; }};
            window.WamaParams.bindProcessNeeds(host, [], 'panel');
            var seen = [[box.checked, box.disabled]];
            [true, false].forEach(function (on) {
              inputs.from_mix.checked = on; heard.forEach(function (f) { f(); });
              seen.push([box.checked, box.disabled]);
            });
            return JSON.stringify(seen); })()"""))
        self.assertEqual([[False, False], [True, True], [False, False]], out)

    def test_the_rendered_switch_carries_the_steps_that_impose_it(self):
        schema = [{'name': 'wants_prepare', 'type': 'toggle'}, {'name': 'wants_clean', 'type': 'toggle'}]
        processes = [{'key': 'prepare', 'label': 'Préparation', 'toggle': 'wants_prepare', 'optional': True,
                      'watched': [], 'required_by_steps': [{'toggle': 'wants_clean', 'label': 'Nettoyage'}]},
                     {'key': 'clean', 'label': 'Nettoyage', 'toggle': 'wants_clean', 'optional': True,
                      'watched': []}]
        out = self.v8.eval(
            "(function () { var host = {innerHTML: '', querySelectorAll: function () { return []; },"
            " querySelector: function () { return null; }, addEventListener: function () {}};"
            f" window.WamaParams.render(host, {json.dumps(schema)},"
            f" {{context: 'panel', processes: {json.dumps(processes)}}});"
            " return host.innerHTML; })()")
        head = out[out.index('data-process="prepare"'):out.index('data-process="clean"')]
        self.assertIn('class="wama-proc-switch" data-param-row="wants_prepare" data-imposed-by-steps=', head,
                      'the switch is in the HEADER of its step, and carries what imposes it')
        self.assertNotIn('data-imposed-by-steps', out[out.index('data-process="clean"'):])

    def test_the_rendered_row_carries_what_its_processes_require(self):
        schema = [{'name': 'duration', 'type': 'number', 'stales': ['render']},
                  {'name': 'lyrics_model', 'type': 'select', 'stales': ['rendered_lyrics']}]
        out = self.v8.eval(
            "(function () { var host = {innerHTML: '', querySelectorAll: function () { return []; },"
            " querySelector: function () { return null; }, addEventListener: function () {}};"
            f" window.WamaParams.render(host, {json.dumps(schema)},"
            f" {{context: 'panel', processes: {json.dumps(NEEDS_PROCESSES)}}});"
            " return host.innerHTML; })()")
        self.assertIn('data-param-row="lyrics_model" data-needs="&quot;supports_vocals&quot;" '
                      'data-needs-field="model"', out)
        self.assertNotIn('data-param-row="duration" data-needs', out)


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class TheBatchSaysWhatEachChildKeepsTest(SimpleTestCase):
    """2026-11-05, Fabien : the choice is made LINE BY LINE, and « réaligner » / « faire de ses
    réglages la référence » live beside the settings (« ne pas disperser »). What the page shows
    and posts ; the server judges the same rule (`tests_batch_views.OwnValuesOfTheChildrenTest`)."""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval(FAKE_BINDING)
        self.v8.eval((JS / 'wama-params.js').read_text(encoding='utf-8'))

    def _line(self, computed, personal, total, replaced=False):
        return self.v8.eval(f"window.WamaParams.ownLineText({{computed: {computed}, personal: {personal}}}, "
                            f"{total}, {json.dumps(replaced)})")

    def test_the_line_counts_what_is_kept_and_why(self):
        self.assertEqual("S'appliquera à 2 cards · 3 gardent leur valeur (2 liées à leur entrée, "
                         "1 réglée à la main).", self._line(2, 1, 5))
        self.assertEqual("S'appliquera à 4 cards · 1 garde sa valeur (1 liée à leur entrée).",
                         self._line(1, 0, 5))
        self.assertEqual("S'appliquera aux 5 cards, valeurs propres comprises (2 liées à leur entrée).",
                         self._line(2, 0, 5, True))

    def test_a_line_marked_replace_too_travels_with_the_settings(self):
        out = json.loads(self.v8.eval("""JSON.stringify(window.WamaParams.read({
            querySelectorAll: function (sel) {
              if (sel === '[data-replace-own="1"]') return [
                {getAttribute: function () { return 'duration'; }},
                {getAttribute: function () { return 'prompt'; }}];
              return [{type: 'number', value: '60', dataset: {},
                       getAttribute: function (a) { return a === 'name' ? 'duration' : null; }}];
            }}))"""))
        self.assertEqual({'duration': '60', 'replace_own': 'duration,prompt'}, out)

    def _block(self, header_attrs, card=False):
        return self.v8.eval(f"""(function () {{
            var made = [];
            document.createElement = function () {{
              var el = {{className: '', innerHTML: '',
                         querySelector: function () {{ return {{addEventListener: function () {{}}}}; }}}};
              made.push(el); return el; }};
            var attrs = {json.dumps(header_attrs)};
            var header = {{getAttribute: function (a) {{ return attrs[a] === undefined ? null : attrs[a]; }}}};
            var group = {{querySelector: function () {{ return header; }}}};
            var host = {{querySelector: function () {{ return null; }}, appendChild: function () {{}}}};
            var block = window.WamaParams.batchAlignment(host, group, {'{dataset: {id: 7}}' if card else 'null'});
            return block ? block.innerHTML : null; }})()""")

    def test_the_mother_realigns_with_its_scope_and_says_when_there_is_no_reference(self):
        html = self._block({'data-batch-realign-url': '/r/', 'data-batch-reference': '1'})
        self.assertIn('Réaligner toutes les cards sur la référence', html)
        self.assertIn('<option value="keep_computed" selected>', html, 'default : the input values stay')
        self.assertNotIn('disabled', html)
        none = self._block({'data-batch-realign-url': '/r/', 'data-batch-reference': '0'})
        self.assertIn('disabled', none)
        self.assertIn('Aucune référence', none)

    def test_a_child_offers_its_settings_as_the_reference(self):
        html = self._block({'data-batch-promote-url': '/p/'}, card=True)
        self.assertIn('Faire de ses réglages la référence du lot', html)

    def _step_gesture(self, header_attrs, card, names):
        """The block opened from the ⚙ of a STEP : its label, and what its click posts."""
        return json.loads(self.v8.eval(f"""(function () {{
            var made = [], clicked = null, posted = [];
            window.FormData = function () {{ this.entries = []; }};
            window.FormData.prototype.append = function (k, v) {{ this.entries.push([k, String(v)]); }};
            FormData = window.FormData;
            window.fetch = function (url, init) {{ posted = init.body.entries; return new Promise(function () {{}}); }};
            window.WamaApp = null;
            document.createElement = function () {{
              var el = {{className: '', innerHTML: '', querySelector: function (sel) {{
                if (sel === '[data-batch-scope]') return {{value: 'keep_computed'}};
                return {{addEventListener: function (_e, fn) {{ clicked = fn; }}}}; }}}};
              made.push(el); return el; }};
            var attrs = {json.dumps(header_attrs)};
            var header = {{getAttribute: function (a) {{ return attrs[a] === undefined ? null : attrs[a]; }}}};
            var block = window.WamaParams.batchAlignment(
              {{querySelector: function () {{ return null; }}, appendChild: function () {{}}}},
              {{querySelector: function () {{ return header; }}}},
              {'{dataset: {id: 7}}' if card else 'null'}, {json.dumps(names)});
            clicked();
            return JSON.stringify({{html: block.innerHTML, posted: posted}}); }})()"""))

    def test_from_the_gear_of_a_step_the_gesture_is_bounded_to_its_settings(self):
        """2026-12-09 (Fabien : « c'est uniquement les réglages du sous-process qui doivent être
        réalignés sur tout le lot ») — the block posts the step's settings (`only`) ; the server
        writes them alone (`tests_batch_views`)."""
        child = self._step_gesture({'data-batch-promote-url': '/p/'}, True, ['vad_mode', 'level_speech'])
        self.assertIn('Faire des réglages de cette étape la référence du lot', child['html'])
        self.assertIn(['only', 'vad_mode,level_speech'], child['posted'])
        self.assertIn(['source', '7'], child['posted'])
        mother = self._step_gesture({'data-batch-realign-url': '/r/', 'data-batch-reference': '1'},
                                    False, ['vad_mode'])
        self.assertIn('Réaligner cette étape de toutes les cards sur la référence', mother['html'])
        self.assertIn(['only', 'vad_mode'], mother['posted'])
        # Counter-proof : the gear of the whole card bounds nothing.
        whole = self._step_gesture({'data-batch-promote-url': '/p/'}, True, None)
        self.assertNotIn('only', [k for k, _v in whole['posted']])

    def test_without_the_route_nothing_is_offered(self):
        """Counter-proof : an app that does not route the gesture shows no block."""
        self.assertIsNone(self.v8.eval("""window.WamaParams.batchAlignment(
            {querySelector: function () { return null; }, appendChild: function () {}},
            {querySelector: function () { return null; }}, null)"""))


SAVE_DOM = """
var sent = [];
document.cookie = 'csrftoken=tok';
function FormData() { this.entries = []; }
FormData.prototype.append = function (k, v) { this.entries.push([k, String(v)]); };
function fetch(url, init) {
  sent.push({url: url, body: init.body.entries});
  return new Promise(function () {});           // never answers: only the request is measured
}
function savePage() {
  var fields = {model: {type: 'select-one', value: 'yue2', dataset: {}},
                duration: {type: 'range', value: '95', dataset: {unset: '1'}},     // held
                quality_intent: {type: 'range', value: '40', dataset: {}}};
  var row = {getAttribute: function (n) { return n === 'data-param-row' ? 'quality_intent' : null; }};
  var panel = {listeners: {},
               addEventListener: function (type, fn) { (panel.listeners[type] = panel.listeners[type] || []).push(fn); },
               querySelector: function (sel) { var m = sel.match(/name="([^"]+)"/); return m ? fields[m[1]] || null : null; },
               querySelectorAll: function (sel) { return sel.indexOf('data-replace-own') >= 0 ? [row] : []; }};
  var entry = {dataset: {settingsUrl: '/composer/settings/0/'}};
  var card = {closest: function (sel) { return sel === '[data-settings-url]' ? entry : null; }};
  var header = {getAttribute: function () { return '/composer/batch/12/update/'; }};
  var group = {querySelector: function () { return header; }};
  var queue = {addEventListener: function () {}, querySelectorAll: function () { return []; },
               querySelector: function (sel) { return sel.indexOf('data-batch-id') >= 0 ? group
                                              : sel.indexOf('data-id="7"') >= 0 ? card : null; }};
  return {queue: queue, panel: panel};
}
"""


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class InspectorSavesThroughTheCommonPathTest(SimpleTestCase):
    """2026-11-17, Fabien: « on avait fait un chantier pour […] aligner les cards filles par ligne
    de réglage mais je ne le vois pas dans le composer ». Measured: ten apps wrote the panel's
    save, the composer's and the avatarizer's posted the whole schema — « Remplacer aussi » chosen
    on the mother's panel was ignored, a held line left with its displayed value. The common save
    reads the panel by ITS reader and posts to the route the queue declares."""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval(SAVE_DOM)
        # The writing and the refusal said are THE common gesture (`WamaApp.postSettings`) : the real
        # brick is loaded, its `fetch` is the fake one above.
        self.v8.eval("var navigator = {}; var localStorage = "
                     "{getItem: function () { return null; }, setItem: function () {}};")
        self.v8.eval((JS / 'wama-app-base.js').read_text(encoding='utf-8'))
        self.v8.eval((JS / 'wama-inspector.js').read_text(encoding='utf-8'))

    def _save(self, which, own=''):
        return self.v8.eval(f"""(function () {{
            sent.length = 0;
            var page = savePage();
            var api = window.WamaInspector.initFromSchema({{
              queueContainer: page.queue, panelContainer: page.panel, {own}
              schema: [{{name: 'model'}}, {{name: 'duration'}}, {{name: 'quality_intent'}}]}});
            api.{which};
            return sent;
        }})()""")

    def test_an_element_is_saved_by_the_panel_reader_on_the_route_of_its_entry(self):
        sent = self._save('saveItem(7)')
        self.assertEqual(1, len(sent), sent)
        self.assertEqual('/composer/settings/7/', sent[0]['url'])
        body = dict(sent[0]['body'])
        self.assertEqual(('yue2', '40'), (body.get('model'), body.get('quality_intent')))
        self.assertNotIn('duration', body, 'a held line is not posted')
        self.assertEqual('quality_intent', body.get('replace_own'), 'the line-by-line choice travels')

    def test_only_what_the_person_touched_leaves_a_card_once_shown(self):
        """2026-12-28 : a page opened a while ago shows values that changed since — a version follows its original
        (`fork_follow`), a card is worked on by two. Posting them all put the former ones back, in her name."""
        def touched(now, shown, held=None):
            sides = ', '.join(json.dumps(side) for side in (now, shown, held or shown))
            return self.v8.eval(f'JSON.parse(JSON.stringify(window.WamaParams.touched({sides})))')
        self.v8.eval((JS / 'wama-params.js').read_text(encoding='utf-8'))
        now = {'model': 'a', 'steps': 9, 'kinds': ['x', 'y'], 'on': False}
        self.assertEqual({'steps': 9}, dict(touched(now, {**now, 'steps': 1})))
        self.assertEqual({'kinds'}, set(dict(touched(now, {**now, 'kinds': ['x']}))))
        self.assertEqual({}, dict(touched(now, now)))
        self.assertEqual(set(now), set(dict(touched(now, None))), 'nothing known of what was shown : all of it')
        self.assertEqual({'on'}, set(dict(touched(now, {k: v for k, v in now.items() if k != 'on'}))))
        # What the card holds is read as text ; a menu that fell back on another value than the card's is sent.
        self.assertEqual({}, dict(touched(now, now, {'model': 'a', 'steps': '9', 'kinds': '["x", "y"]', 'on': 'False'})))
        self.assertEqual({'model': 'a'}, dict(touched(now, now, {**now, 'model': 'gone'})))
        inspector, params = ((JS / name).read_text(encoding='utf-8') for name in ('wama-inspector.js', 'wama-params.js'))
        self.assertIn('if (cfg.filled) cfg.filled(id, held);', inspector)
        self.assertIn('if (card) shown = read(host);', params)
        # The state of a two-state prompt is nothing without its text : back to one's own, unchanged, it leaves too.
        self.assertIn('if (t.name in all) fd.set(t.name, all[t.name]);', params)

    def test_a_two_state_prompt_leaves_only_when_touched(self):
        """2026-12-28 : its text or its state (back to one's own, unchanged, is a change) — else the original's new prompt,
        come down since the page was opened, was put back by any other setting saved."""
        source = (JS / 'wama-prompt-enrich.js').read_text(encoding='utf-8')
        told = self.v8.eval("""(function () {
            var made = function () { return {style: {}, dataset: {}, classList: {add: function () {}, toggle: function () {}},
                addEventListener: function () {}, insertAdjacentElement: function () {}, focus: function () {}, setAttribute: function () {},
                querySelector: function () { return null; }, querySelectorAll: function () { return []; }}; };
            var was = document.createElement; document.createElement = made;
            var win = {setTimeout: function () {}, requestAnimationFrame: function () {}, addEventListener: function () {}};
            (new Function('window', 'global', %s))(win, win);
            var field = made(); field.value = 'mine'; field.name = 'prompt';
            var c = win.WamaPromptEnrich.attach(field, {original: 'mine', processed: 'better'});
            var out = [c.changed()];
            field.value = 'better still'; out.push(c.changed());
            c = win.WamaPromptEnrich.attach(field, {original: 'mine', processed: 'better'}); out.push(c.changed());
            c.revert(); out.push(c.changed(), field.value);
            c = win.WamaPromptEnrich.attach(made(), {original: 'same', processed: 'same'}); c.revert(); out.push(c.changed());
            document.createElement = was;
            return JSON.stringify(out);
        })()""" % json.dumps(source))
        self.assertEqual([False, True, False, True, 'mine', True], json.loads(told))
        self.assertIn('if (shown && ctrl && ctrl.changed && !ctrl.changed()) { fd.delete(t.name); return; }',
                      (JS / 'wama-params.js').read_text(encoding='utf-8'))

    def test_the_panel_sends_what_changed_since_it_showed_the_card(self):
        self.v8.eval((JS / 'wama-params.js').read_text(encoding='utf-8'))
        read = lambda shown: ('panel: {read: function () { return Object.assign({}, now); }, '  # noqa: E731
                              'apply: function () {}}, cardSettings: function () { return ' + shown + '; },')
        self.v8.eval("var now = {model: 'a', quality_intent: 40};")
        self.assertEqual({'model', 'quality_intent'}, set(dict(self._save('saveItem(7)', own=read('{}'))[0]['body'])))
        out = self.v8.eval(f"""(function () {{
            sent.length = 0;
            var page = savePage(), card = page.queue.querySelector('[data-id="7"]');
            window.WamaApp.sendLine = function () {{           // each leaves at once : what it carries is measured
              return Object.assign(function (send) {{ return send(''); }}, {{leave: function () {{}}}}); }};
            card.dataset = {{id: '7'}};
            card.classList = {{add: function () {{}}, remove: function () {{}}, contains: function () {{ return false; }}}};
            card.querySelectorAll = function () {{ return []; }}; card.querySelector = function () {{ return null; }};
            page.queue.contains = function () {{ return true; }};
            var api = window.WamaInspector.initFromSchema({{
              queueContainer: page.queue, panelContainer: page.panel, {read("{model: 'a', quality_intent: '40'}")}
              schema: [{{name: 'model'}}, {{name: 'quality_intent'}}]}});
            api.selectItem(7);
            api.saveItem(7);
            var nothing = sent.length;
            now.quality_intent = 70;
            api.saveItem(7);
            now.model = 'b';
            api.saveItem(7);                         // the former is not confirmed : everything leaves
            return JSON.stringify([nothing, sent.map(function (s) {{ return s.body; }})]);
        }})()""")
        self.assertEqual([0, [[['quality_intent', '70']], [['model', 'b'], ['quality_intent', '70']]]], json.loads(out))

    def test_a_batch_is_saved_on_the_route_of_its_mother(self):
        sent = self._save('saveBatch(12)')
        self.assertEqual(['/composer/batch/12/update/'], [s['url'] for s in sent])
        self.assertNotIn('duration', dict(sent[0]['body']))

    def _saves_after(self, trusted, own=''):
        """How many saves a change on the panel triggers (`setTimeout` runs at once ; `save` is a spy,
        looked up by the listener at the gesture — its routing is measured by the tests above)."""
        return self.v8.eval(f"""(function () {{
            var page = savePage(), saves = 0, later = setTimeout;
            var api = window.WamaInspector.initFromSchema({{
              queueContainer: page.queue, panelContainer: page.panel, {own}
              schema: [{{name: 'model'}}, {{name: 'quality_intent'}}]}});
            api.save = function () {{ saves += 1; }};
            setTimeout = function (fn) {{ fn(); return 1; }};
            try {{
              (page.panel.listeners.change || []).forEach(function (fn) {{
                fn({{type: 'change', isTrusted: {'true' if trusted else 'false'}}}); }});
            }} finally {{ setTimeout = later; }}
            return saves;
        }})()""")

    def test_a_real_gesture_on_the_panel_saves_without_the_app_asking(self):
        """2026-12-12, Fabien : « quand je règle la qualité […] dans le volet droit d'une card
        sélectionnée ou du lot, quand je recharge la page, le réglage est perdu ». The save was
        common since 2026-11-18, its trigger an option only two apps passed : measured in the
        browser on the reader, the slider moved and nothing was posted."""
        self.assertEqual(1, self._saves_after(trusted=True), 'the panel saves at a gesture by default')
        # Counter-proofs : a change the inspector emits itself (showing a card) is never taken for a
        # choice, and an app that says `autoSave: false` is not listened to.
        self.assertEqual(0, self._saves_after(trusted=False))
        self.assertEqual(0, self._saves_after(trusted=True, own='autoSave: false,'))

    def test_an_app_that_passes_its_own_save_keeps_it(self):
        # Counter-proof: the default only fills what the app leaves empty.
        sent = self._save('saveItem(7)', own="saveItem: function () { sent.push({url: 'own'}); },")
        self.assertEqual(['own'], [s['url'] for s in sent])

    def test_writing_settings_and_saying_no_is_one_gesture(self):
        """Reverification of 2026-11-18 : the checkbox of a step, « Relancer avec … » and the panel
        each wrote « POST, read the answer, say the refusal ». One gesture now."""
        base = (JS / 'wama-app-base.js').read_text(encoding='utf-8')
        self.assertEqual(1, base.count("'Réglage refusé par le serveur'"))
        # Its definition, its two callers, and its OWN retry once the 409 question is answered
        # (2026-12-09, a gesture of another account : `confirm`), and a step of the history (2026-12-27) — no other
        # caller posts by hand.
        self.assertEqual(5, base.count('postSettings('), 'its definition, its retry, the history and its two callers')
        # …the retry keeps what reads the answer of a gesture done (`onDone`, 2026-12-10 : the card
        # BORN of a segment's extraction).
        self.assertIn('return postSettings(url, JSON.stringify(Object.assign(asked, { confirm: true })), onDone);', base)
        inspector = (JS / 'wama-inspector.js').read_text(encoding='utf-8')
        self.assertIn('app.postSettings(url, body', inspector)
        self.assertNotIn("'Réglage refusé", inspector)


#: The apps that still pass their OWN panel save to `initFromSchema` (2026-11-17) — a list that can
#: only go DOWN: each one is brought back to the common save, then leaves the list (AGENTS.md, a
#: generic test lists its gaps). The composer and the avatarizer, which posted the whole schema,
#: were brought back the day the common save was written.
OWN_PANEL_SAVE = {
    # 2026-11-18 : anonymizer, describer, enhancer (whose save posted an EMPTY body), imager,
    # reader, synthesizer and transcriber brought back. 2026-11-19 : the converter, once its two
    # rules were in the common — what is outside the element's nature is not written
    # (`param_schema.settings_outside_nature`), and an empty value is a choice where its TYPE says
    # so (`param_schema.emptied_values`, 2026-11-25 ; an app list until then). Its `options_json`
    # dropped every empty value : none could be removed.
}


class EveryPanelSavesThroughTheCommonPathTest(SimpleTestCase):
    """Ten apps wrote the save of their panel ; two of them lost the line-by-line choice of the
    batch. A file of an app that configures the inspector passes no `saveItem` / `saveBatch` of
    its own — except the apps still listed in `OWN_PANEL_SAVE`, which must really still do it."""

    def _apps_with_own_save(self):
        import re
        from wama.common.sandbox import sandbox_labels
        # A sandbox twin (`<app>_NN`) is a FROZEN copy, outside the repository, regenerated on its
        # own (`app_sandbox substitute`) — like the guard of the real pipelines, it is not judged here.
        twins = set(sandbox_labels())
        found = set()
        for world in ('wama', 'wama_lab', 'wama_data'):
            root = Path(settings.BASE_DIR) / world
            for path in list(root.glob('*/templates/**/*.html')) + list(root.glob('*/static/**/*.js')):
                app = path.relative_to(root).parts[0]
                if app == 'common' or app in twins or re.search(r'_\d+$', app):
                    continue
                text = path.read_text(encoding='utf-8', errors='replace')
                if 'initFromSchema' in text and re.search(r'\bsave(Item|Batch)\s*:', text):
                    found.add(app)
        return found

    def test_only_the_listed_apps_still_write_their_panel_save(self):
        found = self._apps_with_own_save()
        self.assertEqual(set(), found - set(OWN_PANEL_SAVE), 'an app writes its panel save again')
        self.assertEqual(set(), set(OWN_PANEL_SAVE) - found,
                         'an app was brought back to the common save : remove it from the list')


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class SortAndFactsTest(SimpleTestCase):

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)

    def test_sort_puts_unknown_values_last_in_both_directions(self):
        self.v8.eval((JS / 'wama-filter-bar.js').read_text(encoding='utf-8'))
        out = self.v8.eval("""(function () {
            var order = [], parent = {appendChild: function (e) { order.push(e.n); }};
            function el(n, v) { return {n: n, parentNode: parent,
                getAttribute: function () { return v === undefined ? null : String(v); }}; }
            var els = [el('a', 5), el('b'), el('c', 1.5), el('d', 20)];
            window.WamaFilterBar.sort(els, 'vram:asc'); var asc = order.join(''); order = [];
            window.WamaFilterBar.sort(els, 'vram:desc'); var desc = order.join(''); order = [];
            window.WamaFilterBar.sort([el('x', 'Zeta'), el('y', 'alpha'), el('z', 'Éclair')], 'name:asc');
            return [asc, desc, order.join('')];
        })()""")
        self.assertEqual(['cadb', 'dacb', 'yzx'], list(out))

    def test_the_model_limits_are_derived_from_its_capabilities(self):
        self.v8.eval((JS / 'wama-model-help.js').read_text(encoding='utf-8'))
        facts = self.v8.eval("""window.WamaModelHelp.capabilityFacts(
            {max_duration_s: 10.71, fps: 24, native_resolution: '1216x704',
             duration_extension: 'continuation'})""")
        self.assertEqual('natif ≤ 10,7 s (continuable), 24 i/s, 1216×704', facts)
        self.assertEqual('', self.v8.eval("window.WamaModelHelp.capabilityFacts({task: 'text-to-image'})"))

    def test_the_model_notes_are_derived_from_the_catalogue(self):
        """Q10, 2026-11-14 (`WAMA_QUALITE §0`) : la note la plus forte d'un modèle, sous son select,
        avec son échelle — mesure WAMA, sinon banc tiers, sinon a priori ; rien sinon."""
        self.v8.eval((JS / 'wama-model-help.js').read_text(encoding='utf-8'))
        note = lambda js: self.v8.eval('window.WamaModelHelp.qualityNote(' + js + ')')  # noqa: E731
        self.assertEqual('mesure WAMA : WER 28.9 % (plus bas = mieux)', note(
            "{internal_quality: [{metric: 'wer', value: 0.2888, direction: 'lower'}],"
            " benchmark_index: 1438, benchmark_meta: {scale: 'arena_elo_text'}}"))
        self.assertEqual('banc tiers : 13.0 wer_fr (plus bas = mieux) · 80e centile sur 20 · '
                         "déclaré par l'auteur · note retirée du classement", note(
            "{benchmark_index: 12.96, benchmark_meta: {scale: 'wer_fr', direction: 'lower',"
            " percentile_rank: 80, population: 20, provenance: 'self_declared',"
            " stale_since: '2026-11-02'}}"))
        # Une note retirée PONTÉE (2026-12-05) dit son estimation sur l'échelle actuelle.
        self.assertTrue(note(
            "{benchmark_index: 13.1, benchmark_meta: {scale: 'aa_intelligence_index',"
            " stale_since: '2026-11-02', bridged: {scale: 'aa_intelligence_index_v5', value: 7.5}}}"
        ).endswith('note retirée du classement (≈ 7.5 aa_intelligence_index_v5, estimée)'))
        self.assertEqual('a priori : 67.3', note('{quality_index: 67.32}'))
        self.assertEqual('', note('{}'))

    def test_without_note_is_said_only_when_the_list_rates_others(self):
        """La règle de l'origine : une mention ne se dit que si elle APPREND quelque chose."""
        self.v8.eval((JS / 'wama-model-help.js').read_text(encoding='utf-8'))

        def meta_of(models):
            self.v8.eval("globalThis.fetch = function () { return Promise.resolve({json: function () {"
                         " return Promise.resolve({models: " + json.dumps(models) + "}); }}); };"
                         "window._meta = null; window.WamaModelHelp.fetchCatalogMeta('s', {keyBy:"
                         " 'model_key'}).then(function (m) { window._meta = m; });")
            return json.loads(self.v8.eval('JSON.stringify(window._meta)'))
        mixed = meta_of([{'model_key': 'a', 'quality_index': 50}, {'model_key': 'b'}])
        self.assertEqual(('a priori : 50.0', 'sans note'),
                         (mixed['a']['quality_note'], mixed['b']['quality_note']))
        bare = meta_of([{'model_key': 'a'}, {'model_key': 'b'}])
        self.assertEqual(('', ''), (bare['a']['quality_note'], bare['b']['quality_note']))
        # Et la ligne sous le select la porte, après les limites du modèle.
        shown = self.v8.eval("""(function () {
            var sel = {value: 'a', addEventListener: function () {}}, help = {textContent: ''};
            globalThis.document = {getElementById: function (id) { return id === 's' ? sel : help; }};
            window.WamaModelHelp.init({selectId: 's', helpId: 'h',
                meta: {a: {description: 'D', vram_gb: 2, quality_note: 'a priori : 50.0'}}});
            return help.textContent;
        })()""")
        self.assertEqual('D · 2 Go VRAM · a priori : 50.0', shown)


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class ProcessSectionsTest(SimpleTestCase):
    """2026-10-26, Fabien : « des sections automatiques en accordéon par sous-process » in the
    modal and the panel — each setting in the section of the ONE process it stales, the shared
    ones first ; settings staling only OPTIONAL processes go with the first of them."""

    PROCESSES = json.dumps([{'key': 'extract_score', 'label': 'Partition réduite', 'optional': False},
                            {'key': 'parts', 'label': 'Partition complète', 'optional': True},
                            {'key': 'plan', 'label': 'Partition', 'optional': False},
                            {'key': 'render', 'label': 'Rendu', 'optional': False},
                            {'key': 'output', 'label': 'Sortie', 'optional': False},
                            {'key': 'rendered_parts', 'label': 'Partition de sortie', 'optional': True}])

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval((JS / 'wama-params.js').read_text(encoding='utf-8'))

    def _sections(self, schema, processes=None):
        return json.loads(self.v8.eval(
            f"JSON.stringify(window.WamaParams.processSections({json.dumps(schema)}, "
            f"{processes or self.PROCESSES}))"))

    def test_each_setting_goes_to_the_section_of_its_process(self):
        schema = [{'name': 'prompt', 'stales': ['plan', 'render']},
                  {'name': 'model', 'stales': ['plan', 'render']},
                  {'name': 'duration', 'stales': ['render']},
                  {'name': 'extract_parts', 'stales': ['parts']},
                  {'name': 'extract_rendered_parts', 'stales': ['rendered_parts']},
                  {'name': 'parts_model', 'stales': ['parts', 'rendered_parts']},
                  {'name': 'output_format', 'stales': ['output']},
                  {'name': 'show_boxes', 'stales': []}]
        out = self._sections(schema)
        self.assertEqual(['prompt', 'model', 'show_boxes'], out['general'], 'shared ones first')
        self.assertEqual([('parts', ['extract_parts', 'parts_model']), ('render', ['duration']),
                          ('output', ['output_format']), ('rendered_parts', ['extract_rendered_parts'])],
                         [(s['key'], s['names']) for s in out['sections']],
                         'pipeline order ; the model of the two optional ones with the first')

    def test_a_section_names_the_optional_processes_its_shared_settings_also_serve(self):
        """The reader (2026-10-28, Fabien) : its language model serves the formatting AND the
        analysis — the analysis has no section of its own, so the section says both. The composer's
        « Partition de sortie » HAS its own section : it is not named twice."""
        reader = json.dumps([{'key': 'read', 'label': 'Lecture', 'optional': False},
                             {'key': 'format', 'label': 'Mise en forme', 'optional': True},
                             {'key': 'analyze', 'label': 'Analyse', 'optional': True}])
        out = self._sections([{'name': 'mode', 'stales': ['read']},
                              {'name': 'llm_model', 'stales': ['format', 'analyze']}], reader)
        self.assertEqual([('read', 'Lecture'), ('format', 'Mise en forme · Analyse')],
                         [(s['key'], s['label']) for s in out['sections']])
        composer = self._sections([{'name': 'extract_parts', 'stales': ['parts']},
                                   {'name': 'extract_rendered_parts', 'stales': ['rendered_parts']},
                                   {'name': 'parts_model', 'stales': ['parts', 'rendered_parts']}])
        self.assertEqual(['Partition complète', 'Partition de sortie'],
                         [s['label'] for s in composer['sections']])

    def test_a_setting_of_head_steps_only_goes_with_the_first_of_them(self):
        """2026-12-15, Fabien : the reader's page-orientation model stales the text reading AND the
        score reading — two HEAD steps (no `depends_on`), alternatives — and sat alone on top of
        the panel. It goes with the first, « Lecture ». Counter-proofs : a setting that also stales a
        step that FOLLOWS (the quality cursor, the formatting) stays on top ; a process that does
        not say its upstreams is not taken for a head step ; two REQUIRED head steps that both run
        (the describer's transcription and key frames) keep a shared setting on top."""
        reader = json.dumps([
            {'key': 'read', 'label': 'Lecture', 'optional': False, 'depends_on': []},
            {'key': 'format', 'label': 'Mise en forme', 'optional': True, 'depends_on': ['read'],
             'toggle': 'format_markdown'},
            {'key': 'read_score', 'label': 'Partition', 'optional': True, 'depends_on': [],
             'toggle': 'read_as_score'}])
        schema = [{'name': 'read_as_score', 'type': 'toggle'},
                  {'name': 'orientation_model', 'stales': ['read', 'read_score']},
                  {'name': 'quality_intent', 'stales': ['read', 'format', 'read_score']},
                  {'name': 'backend', 'stales': ['read']}]
        out = self._sections(schema, reader)
        self.assertEqual(['quality_intent'], out['general'])
        self.assertEqual(('read', 'Lecture', ['orientation_model', 'backend']),
                         tuple(out['sections'][0][k] for k in ('key', 'label', 'names')))
        unsaid = json.loads(reader)
        for p in unsaid:
            p.pop('depends_on')
        self.assertIn('orientation_model', self._sections(schema, json.dumps(unsaid))['general'])
        describer = json.dumps([
            {'key': 'transcribe', 'label': 'Transcription', 'optional': False, 'depends_on': []},
            {'key': 'frames', 'label': 'Images-clés', 'optional': False, 'depends_on': []}])
        both = self._sections([{'name': 'shared', 'stales': ['transcribe', 'frames']},
                               {'name': 'asr', 'stales': ['transcribe']},
                               {'name': 'vision', 'stales': ['frames']}], describer)
        self.assertEqual(['shared'], both['general'])

    def test_the_gear_of_a_step_files_a_shared_setting_under_that_step(self):
        """2026-11-08, Fabien : in the gear of « Paroles chantées » the listening model sat under a
        section « Paroles de l'entrée » — the first optional step sharing it. With the step in
        focus, the shared setting goes to IT and its section names only it ; without a focus (the
        general modal) the rule is unchanged (counter-proof)."""
        processes = json.dumps([
            {'key': 'extract_lyrics', 'label': "Paroles de l'entrée", 'optional': True,
             'toggle': 'extract_input_lyrics', 'watched': ['extract_input_lyrics', 'lyrics_model']},
            {'key': 'render', 'label': 'Rendu', 'optional': False, 'watched': ['duration']},
            {'key': 'rendered_lyrics', 'label': 'Paroles chantées', 'optional': True,
             'toggle': 'extract_rendered_lyrics',
             'watched': ['extract_rendered_lyrics', 'lyrics_model']}])
        schema = [{'name': 'extract_rendered_lyrics', 'type': 'toggle'},
                  {'name': 'lyrics_model', 'type': 'select'},
                  {'name': 'duration', 'stales': ['render']}]
        focused = json.loads(self.v8.eval(
            f"JSON.stringify(window.WamaParams.processSections({json.dumps(schema)}, {processes},"
            " 'rendered_lyrics'))"))
        self.assertEqual([('render', 'Rendu', ['duration']),
                          ('rendered_lyrics', 'Paroles chantées', ['lyrics_model'])],
                         [(s['key'], s['label'], s['names']) for s in focused['sections']])
        general = self._sections(schema, processes)
        self.assertEqual("Paroles de l'entrée", general['sections'][0]['label'],
                         'no focus : the shared setting still goes with the first optional step')

    def test_the_switch_of_a_step_wears_the_label_of_the_step(self):
        """2026-11-08 : the strip and the section head said « Partition jouée », the switch rendered
        flat (a step's gear, the panel) « Partition de sortie (instruments) ». Read on the step ; a
        switch that commands no step keeps its own label (counter-proof)."""
        out = self._rendered([{'name': 'extract_rendered_parts', 'type': 'toggle',
                               'label': 'Partition de sortie (instruments)'},
                              {'name': 'loop', 'type': 'toggle', 'label': 'En boucle'}],
                             processes=json.dumps([{'key': 'rendered_parts', 'label': 'Partition jouée',
                                                    'toggle': 'extract_rendered_parts'}]))
        self.assertIn('Partition jouée', out)
        self.assertNotIn('Partition de sortie (instruments)', out)
        self.assertIn('En boucle', out)

    def test_nothing_to_structure_stays_flat(self):
        self.assertIsNone(self._sections([{'name': 'a', 'stales': ['render']},
                                          {'name': 'b', 'stales': ['render']}]),
                          'one section alone : flat')
        self.assertIsNone(self._sections([{'name': 'a', 'stales': ['render']}], '[]'),
                          'no pipeline : flat')

    SWITCHED = json.dumps([
        {'key': 'extract_score', 'label': 'Partition réduite', 'optional': True,
         'toggle': 'extract_reduced_score', 'watched': ['extract_reduced_score']},
        {'key': 'parts', 'label': 'Partition complète', 'optional': True, 'toggle': 'extract_parts',
         'watched': ['extract_parts', 'parts_model']},
        {'key': 'plan', 'label': 'Partition', 'optional': False, 'watched': ['prompt']},
        {'key': 'render', 'label': 'Rendu', 'optional': False, 'toggle': 'generate_audio',
         'watched': ['prompt', 'duration', 'seed', 'generate_audio']},
        {'key': 'output', 'label': 'Sortie', 'optional': False,
         'watched': ['output_format', 'output_quality']},
        {'key': 'rendered_parts', 'label': 'Partition de sortie', 'optional': True,
         'toggle': 'extract_rendered_parts', 'watched': ['extract_rendered_parts', 'parts_model']}])

    def _rendered(self, schema, processes=None, values=None, groups=None):
        return self.v8.eval(
            "(function () { var host = {innerHTML: '', querySelectorAll: function () { return []; },"
            " querySelector: function () { return null; }, addEventListener: function () {}};"
            f" window.WamaParams.render(host, {json.dumps(schema)},"
            f" {{context: 'panel', processes: {processes or self.SWITCHED},"
            f" values: {json.dumps(values or {})}, groups: {json.dumps(groups)}}});"
            " return host.innerHTML; })()")

    def test_one_folded_section_per_step_in_pipeline_order_its_switch_in_its_head(self):
        """2026-11-07, Fabien, on the map of the ten apps : one list in the CHRONOLOGICAL order of
        the pipeline, one foldable section per step, its SWITCH in the head — folded, the heads
        make the row of switches. A setting joins the step that WATCHES it (the output settings,
        which declare no `stales`, used to jump to the top) ; an advanced setting goes in a folded
        « Avancé » of ITS step ; the shared ones (prompt) stay on top."""
        schema = [{'name': 'output_format', 'type': 'select', 'choices': [['original', 'Original']]},
                  {'name': 'prompt', 'type': 'text', 'stales': ['plan', 'render']},
                  # `pills: []` : how the schema serialises a plain switch (seen in the browser).
                  {'name': 'generate_audio', 'type': 'toggle', 'stales': ['render'], 'default': True,
                   'pills': []},
                  {'name': 'duration', 'type': 'number', 'stales': ['render']},
                  {'name': 'extract_parts', 'type': 'toggle', 'stales': ['parts'], 'help': 'Une partie par instrument.'},
                  {'name': 'extract_reduced_score', 'type': 'toggle', 'stales': ['extract_score']},
                  {'name': 'seed', 'type': 'number', 'advanced': True, 'stales': ['render']}]
        out = self._rendered(schema, values={'extract_parts': True})
        heads = [out.index(f'data-group="_process_{k}"') for k in ('extract_score', 'parts', 'render', 'output')]
        self.assertEqual(sorted(heads), heads, 'pipeline order, whatever the schema order')
        self.assertLess(out.index('data-param-row="prompt"'), heads[0], 'shared settings first')
        self.assertNotIn(' open>', out.split('data-group="_process_')[1], 'sections start folded')
        # The switch IS the head of its step : in its <summary>, not in a body.
        render_head = out[heads[2]:out.index('</summary>', heads[2])]
        self.assertIn('class="wama-proc-switch" data-param-row="generate_audio"', render_head)
        self.assertIn('data-param="generate_audio" checked', render_head)
        parts_head = out[heads[1]:out.index('</summary>', heads[1])]
        self.assertIn('data-param="extract_parts" checked', parts_head)
        self.assertIn('Une partie par instrument.', out[heads[1]:heads[2]], 'its help heads the body')
        self.assertIn('wama-proc-section--off', out[heads[0] - 120:heads[0]],
                      'a switched-off step is greyed')
        self.assertTrue(heads[2] < out.index('data-param-row="duration"') < heads[3])
        self.assertTrue(heads[3] < out.index('data-param-row="output_format"'),
                        'the output settings, watched by the output, come last')
        self.assertTrue(heads[2] < out.index('data-group="_advanced_render"') < heads[3],
                        'an advanced setting of a step folds in ITS step')
        self.assertNotIn('data-group="_advanced"', out, 'no advanced left for the common box')

    def test_a_field_with_a_writer_gets_its_button_and_no_other_does(self):
        """`Param.write_from` (2026-11-08, « Écrire les paroles ») : the button under the field,
        carrying what it reads from THIS form ; a plain text area has none (counter-proof)."""
        cfg = {'app': 'composer', 'target': 'prompt', 'source': 'prompt', 'duration': 'duration',
               'model': 'model', 'label': 'Écrire les paroles'}
        out = self._rendered([{'name': 'lyrics', 'type': 'textarea', 'write_from': cfg},
                              {'name': 'notes', 'type': 'textarea'}], processes='[]')
        self.assertEqual(1, out.count('class="btn btn-sm btn-outline-secondary mt-1 wama-write-from"'))
        self.assertIn('data-write-for="wp-panel-lyrics"', out)
        self.assertIn('Écrire les paroles</button>', out)
        self.assertLess(out.index('wp-panel-lyrics'), out.index('wama-write-from'))
        self.assertLess(out.index('wama-write-from'), out.index('wp-panel-notes'),
                        'the button belongs to its own field only')

    def test_a_field_with_a_palette_gets_its_host_and_no_other_does(self):
        """`Param.keywords` (2026-11-24, targets offered checked) : the palette host under ITS
        field, carrying its declaration ; a plain text area has none (counter-proof)."""
        cfg = {'domain': 'anonymization', 'only': True, 'script': '/s/chips.js'}
        out = self._rendered([{'name': 'targets', 'type': 'textarea', 'keywords': cfg},
                              {'name': 'notes', 'type': 'textarea'}], processes='[]')
        self.assertEqual(1, out.count('class="wama-prompt-keywords mt-1"'))
        self.assertIn('data-keywords-for="wp-panel-targets"', out)
        self.assertIn('anonymization', out)
        self.assertLess(out.index('wp-panel-targets'), out.index('wama-prompt-keywords'))
        self.assertLess(out.index('wama-prompt-keywords'), out.index('wp-panel-notes'))

    def test_declared_groups_live_inside_the_section_of_each_step(self):
        """The imager, the anonymizer, the converter declare groups (ParamGroup) : they KEEP them,
        inside the section of each step ; a sub-group named like its section loses its title, not
        its condition."""
        processes = json.dumps([{'key': 'generate', 'label': 'Génération', 'watched': ['model', 'steps']},
                                {'key': 'output', 'label': 'Sortie', 'watched': ['output_format']}])
        groups = [{'key': 'qualite', 'title': 'Qualité'},
                  {'key': 'sortie', 'title': 'Sortie', 'show_if': {'field': 'model'}}]
        schema = [{'name': 'model', 'type': 'text'}, {'name': 'steps', 'type': 'number', 'group': 'qualite'},
                  {'name': 'output_format', 'type': 'text', 'group': 'sortie'}]
        out = self._rendered(schema, processes, groups=groups)
        generate, output = out.index('data-group="_process_generate"'), out.index('data-group="_process_output"')
        self.assertTrue(generate < out.index('data-group="qualite"') < output)
        self.assertIn('Qualité', out[generate:output])
        output_group = out.index('data-group="sortie"')
        self.assertGreater(output_group, output)
        self.assertNotIn('wama-param-group-title">Sortie', out[output_group:], 'same name : no second title')
        self.assertIn('data-show-if', out[output_group:output_group + 120], 'its condition stays')


class ProcessesOfThePageTest(SimpleTestCase):
    """What the base page hands to `processSections` (`window.WAMA_APP_PROCESSES`): the processes
    of the app of the address, in pipeline order — read through `app_pipeline`, which loads the
    declarations a fresh web process has not imported yet (the 500 of 2026-10-03)."""

    def _processes(self, path):
        from django.contrib.auth.models import AnonymousUser
        from django.test import RequestFactory
        from wama.accounts.context_processors import user_role
        request = RequestFactory().get(path)
        request.user = AnonymousUser()
        return json.loads(user_role(request)['current_app_processes_json'])

    def test_a_fresh_process_loads_the_declarations_before_answering(self):
        from unittest import mock
        from wama.common.services import process_pipeline as pp
        declared = pp.AppPipeline('composer', (
            pp.ProcessSpec('plan', label='Partition'),
            pp.ProcessSpec('render', label='Rendu', depends_on=('plan',)),
            pp.ProcessSpec('rendered_parts', label='Partition de sortie', depends_on=('render',),
                           degree='optional', toggle='extract_rendered_parts'),
        ), label='Demo')
        with mock.patch.dict(pp.APP_PIPELINES, clear=True), \
                mock.patch.object(pp, '_load_declarations',
                                  side_effect=lambda: pp.APP_PIPELINES.update(composer=declared)) as load:
            processes = self._processes('/composer/')
        load.assert_called_once_with()
        # `watched` (2026-11-07) : what each step watches, by which the page files each setting.
        watched = {p['key']: p.pop('watched') for p in processes}
        self.assertEqual({key: list(declared.watched_of(declared.spec(key))) for key in watched},
                         watched)
        self.assertEqual([{'key': 'plan', 'label': 'Partition', 'toggle': '', 'optional': False,
                           'depends_on': []},
                          {'key': 'render', 'label': 'Rendu', 'toggle': '', 'optional': False,
                           'depends_on': ['plan']},
                          {'key': 'rendered_parts', 'label': 'Partition de sortie',
                           'toggle': 'extract_rendered_parts', 'optional': True,
                           'depends_on': ['render']}], processes)

    def test_a_page_outside_the_apps_hands_nothing(self):
        self.assertEqual([], self._processes('/accounts/profile/'))

    def test_a_step_imposed_by_another_hands_the_switch_and_the_name_of_that_step(self):
        """`required_by_steps` (2026-11-18) : the page locks the switch when the imposing step is
        switched on — it needs THAT step's switch, and its name to say why."""
        from unittest import mock
        from wama.common.services import process_pipeline as pp
        declared = pp.AppPipeline('composer', (
            pp.ProcessSpec('prepare', label='Préparation', degree='optional', toggle='wants_prepare',
                           required_by_steps=('clean',)),
            pp.ProcessSpec('clean', label='Nettoyage', depends_on=('prepare',), degree='optional',
                           toggle='wants_clean'),
        ), label='Demo')
        with mock.patch.dict(pp.APP_PIPELINES, {'composer': declared}, clear=True), \
                mock.patch.object(pp, '_load_declarations'):
            processes = {p['key']: p for p in self._processes('/composer/')}
            with mock.patch.object(pp.AppPipeline, 'reading_switches', return_value=('from_mix',)):
                switched = {p['key']: p for p in self._processes('/composer/')}
        self.assertEqual([{'toggle': 'wants_clean', 'label': 'Nettoyage'}],
                         processes['prepare']['required_by_steps'])
        self.assertEqual(['from_mix'], switched['prepare']['required_by_steps'][0]['reads'],
                         'a step imposes only what it reads : the page is told by which switch')
        self.assertNotIn('required_by_steps', processes['clean'], 'nothing imposes it : nothing said')


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class ScopedSettingsModalTest(SimpleTestCase):
    """⚙ par process (P5, `ROUTE §10.6` 5.1) : the common modal rendered from the schema REDUCED to
    what one process watches — the rule is pure (`scopedSchema`), the scope is posed for the NEXT
    modal only and dies by itself."""

    SCHEMA = ("[{name: 'media_type', type: 'hidden'}, {name: 'prompt', type: 'text', group: 'g1'},"
              " {name: 'duration', type: 'range', group: 'g2'}, {name: 'model', type: 'select', group: 'g1'}]")

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval((JS / 'wama-params.js').read_text(encoding='utf-8'))

    def test_the_scoped_schema_keeps_the_named_settings_and_the_hidden_carriers(self):
        kept = self.v8.eval(f"window.WamaParams.scopedSchema({self.SCHEMA}, ['duration'])"
                            ".map(function (p) { return p.name; })")
        self.assertEqual(['media_type', 'duration'], list(kept))
        self.assertEqual([], list(self.v8.eval("window.WamaParams.scopedSchema([], ['x'])")))

    def test_the_scoped_schema_keeps_the_field_that_commands_a_kept_setting(self):
        """The summary type was HIDDEN in the gear of the « Résumé » process (describer,
        transcriber, 2026-10-13): its `show_if` reads the summary switch, which the scope had
        left out — a condition that cannot be judged hides its row."""
        schema = ("[{name: 'generate_summary', type: 'toggle'},"
                  " {name: 'summary_type', type: 'radio', show_if: 'generate_summary'},"
                  " {name: 'engine', type: 'select', show_if: {field: 'mode', equals: 'x'}},"
                  " {name: 'mode', type: 'select', show_if: 'advanced'},"
                  " {name: 'advanced', type: 'toggle'}, {name: 'language', type: 'select'}]")
        names = lambda wanted: list(self.v8.eval(
            f"window.WamaParams.scopedSchema({schema}, {wanted})"
            ".map(function (p) {{ return p.name; }})"))
        self.assertEqual(['generate_summary', 'summary_type'], names("['summary_type']"))
        self.assertEqual(['engine', 'mode', 'advanced'], names("['engine']"),
                         'a command that has its own command is kept with it')
        self.assertEqual(['language'], names("['language']"), 'nothing more when nothing commands')

    def test_the_server_twin_reduces_exactly_like_the_card(self):
        """`param_schema.scoped_names` — the Studio step node and its executor — is the twin of
        `scopedSchema` (2026-10-18): every case above, and a hidden carrier, on both sides."""
        import json
        from wama.common.utils.param_schema import scoped_names
        schema = [{'name': 'media_type', 'type': 'hidden'},
                  {'name': 'generate_summary', 'type': 'toggle'},
                  {'name': 'summary_type', 'type': 'radio', 'show_if': 'generate_summary'},
                  {'name': 'engine', 'type': 'select', 'show_if': {'field': 'mode', 'equals': 'x'}},
                  {'name': 'mode', 'type': 'select', 'show_if': 'advanced'},
                  {'name': 'advanced', 'type': 'toggle'}, {'name': 'language', 'type': 'select'}]
        for wanted in (['summary_type'], ['engine'], ['language'], [], ['nope']):
            with self.subTest(wanted=wanted):
                browser = list(self.v8.eval(
                    f"window.WamaParams.scopedSchema({json.dumps(schema)}, {json.dumps(wanted)})"
                    ".map(function (p) {{ return p.name; }})"))
                self.assertEqual(browser, scoped_names(schema, wanted))

    def test_a_field_that_only_commands_a_condition_is_carried_not_shown(self):
        """2026-12-20 (Fabien : « Celle du rendu comporte tous les réglages ») : the condition of the
        quality slider names the switch and the model of EVERY step, and the scope SHOWED them all.
        A command outside the scope is carried — hidden, its value read by the condition — and the
        step's own switch, in the scope, stays shown."""
        schema = ("[{name: 'render_switch', type: 'toggle'},"
                  " {name: 'other_switch', type: 'toggle'}, {name: 'other_model', type: 'select'},"
                  " {name: 'intent', type: 'intent', show_if: {any: [{field: 'model', equals: 'auto'},"
                  "   {all: ['other_switch', {field: 'other_model', equals: 'auto'}]}]}},"
                  " {name: 'model', type: 'select'}, {name: 'unrelated', type: 'select'}]")
        out = self.v8.eval(f"window.WamaParams.scopedSchema({schema}, ['render_switch', 'intent', 'model'])"
                           ".map(function (p) {{ return p.name + ':' + p.type + (p.carried ? ':carried' : ''); }})")
        self.assertEqual(['render_switch:toggle', 'other_switch:hidden:carried',
                          'other_model:hidden:carried', 'intent:intent', 'model:select'], list(out))

    def test_the_carried_commands_are_the_same_in_the_browser_and_on_the_server(self):
        """Generic, every step of every app pipeline, on the REAL schemas : what the card's gear
        carries is what the Studio step node carries (`param_schema.carried_names`), and a gear
        never SHOWS anything outside its scope (`AppPipeline.gear_settings`)."""
        import json
        from wama.common.services.process_pipeline import APP_PIPELINES, _load_declarations
        from wama.common.utils.param_schema import carried_names, schema_for_app
        _load_declarations()
        carried_somewhere = 0
        for app, pipeline in sorted(APP_PIPELINES.items()):
            schema = json.loads(json.dumps(schema_for_app(app), default=str))
            for spec in pipeline.specs:
                names = list(pipeline.gear_settings(spec))
                kept = self.v8.eval(
                    f"window.WamaParams.scopedSchema({json.dumps(schema)}, {json.dumps(names)})"
                    ".map(function (p) { return [p.name, p.type === 'hidden', !!p.carried]; })")
                with self.subTest(step=f'{app}.{spec.key}'):
                    shown = [name for name, hidden, _ in kept if not hidden]
                    self.assertFalse(set(shown) - set(names), 'a gear shows only its scope')
                    browser = [name for name, _, carried in kept if carried]
                    self.assertEqual(browser, carried_names(schema, names))
                    carried_somewhere += bool(browser)
        self.assertGreater(carried_somewhere, 0, 'non-vacuity : some step carries a command')

    def test_a_carried_field_is_never_posted(self):
        """The gear of one step never writes the switch of another : `read` skips a carried field."""
        out = self.v8.eval("""(function () {
            function input(name, value, data) {
                return {type: 'hidden', value: value, dataset: data || {},
                        getAttribute: function (a) { return a === 'name' ? name : null; }};
            }
            var host = {querySelectorAll: function (sel) {
                return sel === '[data-replace-own="1"]' ? [] : [
                    input('intent', '2'), input('other_switch', 'true', {carried: '1'}),
                    input('media_type', 'audio')];
            }};
            return JSON.stringify(window.WamaParams.read(host));
        })()""")
        self.assertEqual({'intent': '2', 'media_type': 'audio'}, __import__('json').loads(out))

    def test_a_scope_is_taken_once_by_the_next_modal_and_expires_by_itself(self):
        # `settingsModal` itself builds a DOM modal (too DOM-bound for V8) : what it does first —
        # take the pending scope — is exercised through the same function, exposed.
        out = self.v8.eval("""(function () {
            var P = window.WamaParams;
            P.scopeNextModal(['duration', ''], 'Rendu');
            var first = P.takeModalScope(), second = P.takeModalScope();
            P.scopeNextModal([], 'rien');                 // no name = no scope
            var empty = P.takeModalScope();
            P.scopeNextModal(['prompt'], 'Partition');
            var realNow = Date.now; Date.now = function () { return realNow() + 5000; };
            var late = P.takeModalScope();
            Date.now = realNow;
            return [first ? first.names.join(',') + '|' + first.label : null, second, empty, late];
        })()""")
        self.assertEqual(['duration|Rendu', None, None, None], list(out))

    def test_the_scope_carries_its_step_into_the_modal(self):
        """2026-11-08 : the gear of a step names ITS step (`data-process`), which the modal gets as
        its focus (`processSections`) — a scope without a step gives none."""
        out = self.v8.eval("""(function () {
            var P = window.WamaParams;
            P.scopeNextModal(['lyrics_model'], 'Paroles chantées', 'rendered_lyrics');
            var cfg = P.scopedConfig({schema: [{name: 'lyrics_model'}]}, P.takeModalScope());
            P.scopeNextModal(['lyrics_model'], 'Paroles chantées');
            var bare = P.scopedConfig({schema: []}, P.takeModalScope());
            return [cfg.processFocus, bare.processFocus];
        })()""")
        self.assertEqual(['rendered_lyrics', ''], list(out))

    def test_a_scoped_modal_renders_the_schema_only_and_still_collects(self):
        """The gear of « Sortie » showed the prompt of the imager and the classes of the
        anonymizer (2026-10-04) : the zones an app adds OUTSIDE the schema (`decorate`) are not
        settings of that process. `collect` stays — it carries the relaunch flag of some apps."""
        out = self.v8.eval(f"""(function () {{
            var P = window.WamaParams;
            var cfg = {{schema: {self.SCHEMA}, groups: [{{key: 'g1'}}, {{key: 'g2'}}],
                       title: 'Paramètres', decorate: function () {{}}, collect: function () {{}}}};
            var scoped = P.scopedConfig(cfg, {{names: ['duration'], label: 'Rendu'}});
            var plain = P.scopedConfig(cfg, null);
            return [scoped.schema.map(function (p) {{ return p.name; }}).join(','),
                    scoped.groups.map(function (g) {{ return g.key; }}).join(','),
                    scoped.title, scoped.decorate === null, typeof scoped.collect,
                    plain === cfg, typeof plain.decorate];
        }})()""")
        self.assertEqual(['media_type,duration', 'g2', 'Paramètres — Rendu', True, 'function',
                          True, 'function'], list(out))


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class RunButtonOfAProcessTest(SimpleTestCase):
    """The ▶ of ONE process (`ROUTE §10.6` 5.1) : reading the process on the button and composing
    `start/<id>/<process>/` lived in eight app files — they live in the cycle-button brick."""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval((JS / 'wama-cycle-button.js').read_text(encoding='utf-8'))

    def test_the_process_is_read_from_the_button_and_appended_to_the_address(self):
        out = self.v8.eval("""(function () {
            var C = window.WamaCycleButton;
            return [C.processOf({dataset: {process: 'output'}}), C.processOf({dataset: {}}),
                    C.processOf(null), C.processUrl('/app/start/7/', 'output'),
                    C.processUrl('/app/start/7/', ''), C.processUrl('/app/start/7/', undefined)];
        })()""")
        self.assertEqual(['output', '', '', '/app/start/7/output/', '/app/start/7/',
                          '/app/start/7/'], list(out))

    def test_the_wiring_hands_the_process_to_the_start_handler(self):
        out = self.v8.eval("""(function () {
            var listener = null, seen = [];
            function button(action, process) {
                var b = {dataset: process ? {process: process} : {},
                         getAttribute: function (n) { return n === 'data-id' ? '7' : action; }};
                b.closest = function () { return b; };
                return b;
            }
            var root = {addEventListener: function (type, fn) { listener = fn; },
                        contains: function () { return true; }};
            window.WamaCycleButton.wire(root, {
                start: function (id, btn, process) { seen.push('start:' + id + ':' + process); },
                stop: function (id) { seen.push('stop:' + id); }});
            listener({target: button('start', 'output')});
            listener({target: button('restart', '')});
            listener({target: button('stop', 'output')});
            return seen;
        })()""")
        self.assertEqual(['start:7:output', 'start:7:', 'stop:7'], list(out))


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class DuringVariantsOfThePreviewTest(SimpleTestCase):
    """The « during » preview offers a switch between the views a worker publishes (2026-10-04 :
    the anonymizer's detection and blur of the same frame). The address carries the chosen view ;
    the toggle has one button per view, the active one filled, and says the key it picks. Held in
    the preview brick (`WamaMediaPreview`) since 2026-10-13 ; `WamaInspector` keeps the old names."""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM + """
        document.createElement = function (tag) {
          var el = {tagName: tag, children: [], attrs: {}, listeners: {}, className: '', textContent: '',
                    appendChild: function (c) { el.children.push(c); return c; },
                    setAttribute: function (k, v) { el.attrs[k] = v; },
                    addEventListener: function (t, fn) { el.listeners[t] = fn; }};
          return el;
        };""")
        self.v8.eval((JS / 'media-preview.js').read_text(encoding='utf-8'))
        self.v8.eval((JS / 'wama-inspector.js').read_text(encoding='utf-8'))

    def test_the_address_carries_the_chosen_view(self):
        out = self.v8.eval("""(function () {
            var I = window.WamaMediaPreview;
            return [I.duringUrl('/preview/anonymizer/4/', null),
                    I.duringUrl('/preview/anonymizer/4/?x=1', 'blur'),
                    I.duringUrl('/p/', 'a b')];
        })()""")
        self.assertEqual(['/preview/anonymizer/4/?side=during',
                          '/preview/anonymizer/4/?x=1&side=during&variant=blur',
                          '/p/?side=during&variant=a%20b'], list(out))

    def test_the_toggle_has_one_button_per_view_and_says_the_one_picked(self):
        out = self.v8.eval("""(function () {
            var picked = [];
            var bar = window.WamaMediaPreview.variantToggle(
                [{key: 'detection', label: 'Détection'}, {key: 'blur', label: 'Floutage'}],
                'blur', function (k) { picked.push(k); });
            bar.children[0].listeners.click();
            return [bar.children.length, bar.children[0].textContent,
                    bar.children[1].className.indexOf('btn-info ') >= 0
                      || / btn-info$/.test(bar.children[1].className) || bar.children[1].className.indexOf(' btn-info') >= 0,
                    bar.children[0].className.indexOf('btn-outline-info') >= 0, picked[0]];
        })()""")
        self.assertEqual([2, 'Détection', True, True, 'detection'], list(out))

    def test_the_inspector_keeps_its_old_names_as_aliases(self):
        out = self.v8.eval("[window.WamaInspector.duringUrl('/p/', 'blur'), "
                           "window.WamaInspector.variantToggle([{key: 'a'}], 'a', function () {}).children.length]")
        self.assertEqual(['/p/?side=during&variant=blur', 1], list(out))


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class TheTextFaceListensThroughTheCommonVoiceTest(SimpleTestCase):
    """2026-11-18 (Fabien : « une lecture via le service de vocalisation avec un bouton de lecture à
    côté du bouton copier ») : every TEXT face of the common preview reads its text through THE
    common voice (`WamaAssistantVoice.speak`, forced : an explicit gesture, even when muted) — the
    same text Copier copies ; pressed while reading, it stops. Without the voice brick, no button."""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM + """
        document.createElement = function (tag) {
          var el = {tagName: tag, children: [], attrs: {}, listeners: {}, className: '', textContent: '',
                    innerHTML: '', hidden: false, style: {},
                    appendChild: function (c) { el.children.push(c); return c; },
                    setAttribute: function (k, v) { el.attrs[k] = v; },
                    addEventListener: function (t, fn) { el.listeners[t] = fn; }};
          return el;
        };
        var bound = [], copied = [];
        window.WamaApp = {copyText: function (t) { copied.push(t); }};
        window.WamaAssistantVoice = {
          bindListenButton: function (b, textOf, o) { bound.push([b, textOf, o]); }};""")
        self.v8.eval((JS / 'media-preview.js').read_text(encoding='utf-8'))

    def _buttons(self, data):
        self.v8.eval(f"var pane = window.WamaMediaPreview.textPane({json.dumps(data)}, 'text/plain');"
                     " var bar = pane.children[0];")
        return json.loads(self.v8.eval(
            "JSON.stringify(bar.children.slice(1).map(function (b) {"
            " return [b.innerHTML.replace(/<[^>]+>/g, ''), b.hidden]; }))"))

    def test_the_listen_button_sits_beside_copy_and_reads_the_same_text(self):
        """The button is bound by THE common listen gesture of the voice (`bindListenButton` : read
        even when muted, stopped by a second press, started again by a third — kept in
        `tests_assistant_voice_js.ListenButtonTest`), on the text Copier copies."""
        self.assertEqual([['Copier', False], ['Écouter', False]],
                         self._buttons({'content': 'Bonjour à tous. Merci.'}))
        out = json.loads(self.v8.eval(
            "bar.children[1].listeners.click();"
            " JSON.stringify([copied, bound.length, bound[0][0] === bar.children[2], bound[0][1]()])"))
        self.assertEqual([['Bonjour à tous. Merci.'], 1, True, 'Bonjour à tous. Merci.'], out)

    def test_a_face_without_text_offers_neither_copy_nor_listen(self):
        self.assertEqual([['Copier', True], ['Écouter', True]], self._buttons({'error': 'absent'}))

    def test_without_the_common_voice_there_is_no_listen_button(self):
        self.v8.eval('delete window.WamaAssistantVoice;')
        self.assertEqual([['Copier', False]], self._buttons({'content': 'Bonjour.'}))


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class FeatureFlagsPanelTest(SimpleTestCase):
    """The common panel of feature toggles (`wama-feature-flags.js`, 2026-12-19 — Fabien: « group the
    toggles by kind of lever, a master toggle and sub-toggles »): one group per FAMILY, in the order
    the catalog comes; the master is DERIVED from its subs (all, none, mixed « 2/3 »), never kept, and
    toggling it sets all of them — on when one was off, off when all were on. One gesture, one save
    of what changed, one redraw."""

    DOM = """
    var made = [];
    function el(tag) {
      var e = {tag: tag, children: [], attrs: {}, listeners: {}, style: {}, textContent: '', className: '',
               checked: false, indeterminate: false, open: false,
               appendChild: function (c) { e.children.push(c); return c; },
               setAttribute: function (k, v) { e.attrs[k] = String(v); },
               addEventListener: function (t, f) { e.listeners[t] = f; }};
      Object.defineProperty(e, 'innerHTML', {set: function () { e.children = []; }, get: function () { return ''; }});
      made.push(e);
      return e;
    }
    window.document = {createElement: el, createTextNode: function (t) { return {text: t}; }};
    window.localStorage = {getItem: function () { return null; }, setItem: function () {}};
    """

    def test_the_master_of_a_family_is_derived_from_its_subs_and_sets_them_all(self):
        from py_mini_racer import MiniRacer
        v8 = MiniRacer()
        v8.eval('var window = {};' + self.DOM)
        v8.eval((JS / 'wama-feature-flags.js').read_text(encoding='utf-8'))
        out = v8.eval("""(function () {
            var row = function (k, fam, on, scope) { return {key: k, label: k, description: k, scope: scope || 'live',
                family: fam, family_label: fam.toUpperCase(), family_description: '', enabled: on}; };
            var rows = [row('a1', 'a', true), row('a2', 'a', false, 'compute'), row('a3', 'a', true),
                        row('b1', 'b', true)];
            var saved = [], redrawn = [];
            var host = el('div');
            window.WamaFeatureFlags.panel(host, rows, {save: function (c) { saved.push(c); },
                                                         onChange: function (c) { redrawn.push(Object.keys(c)); }});
            var masters = made.filter(function (e) { return e.attrs['data-family']; });
            var heads = masters.map(function (m) { return [m.checked, m.indeterminate]; });
            var click = function (m) { m.listeners.click({stopPropagation: function () {}}); };
            click(masters[0]);
            var afterOn = rows.map(function (r) { return r.enabled; });
            var headsOn = [masters[0].checked, masters[0].indeterminate];
            click(masters[0]);
            var afterOff = rows.map(function (r) { return r.enabled; });
            var sub = made.filter(function (e) { return e.attrs['data-feature'] === 'b1'; })[0];
            sub.checked = false; sub.listeners.change();
            var labels = made.filter(function (e) { return e.tag === 'span' && /\\u27f3/.test(e.textContent); })
                             .map(function (e) { return e.textContent; });
            return {groups: host.children.filter(function (c) { return c.tag === 'details'; }).length,
                    heads: heads, afterOn: afterOn, headsOn: headsOn, afterOff: afterOff,
                    saved: saved, redrawn: redrawn, b: window.WamaFeatureFlags.state(rows, 'b'), labels: labels};
        })()""")
        self.assertEqual(2, out['groups'], 'one group per family')
        self.assertEqual([[False, True], [True, False]], [list(h) for h in out['heads']], 'a: 2/3 mixed; b: all')
        self.assertEqual([True, True, True, True], list(out['afterOn']), 'a mixed family: all on')
        self.assertEqual([True, False], list(out['headsOn']))
        self.assertEqual([False, False, False, True], list(out['afterOff']), 'an all-on family: all off')
        self.assertEqual([{'a2': True}, {'a1': False, 'a2': False, 'a3': False}, {'b1': False}],
                         [dict(s) for s in out['saved']], 'only what changed is saved, once per gesture')
        self.assertEqual(3, len(out['redrawn']))
        self.assertEqual({'on': 0, 'total': 1, 'mixed': False}, dict(out['b']))
        self.assertEqual(['a2 ⟳'], list(out['labels']), 'the scope stays a mark on the row')


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class PreviewOverlayTest(SimpleTestCase):
    """The detections drawn over a preview (2026-10-05) : the frame shown at a playing time, and
    where the picture really sits in its element (`object-fit: contain`, bars included)."""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval((JS / 'wama-overlay-layers.js').read_text(encoding='utf-8'))
        self.v8.eval((JS / 'wama-preview-overlay.js').read_text(encoding='utf-8'))

    def test_the_frame_of_a_playing_time(self):
        out = self.v8.eval("""(function () {
            var O = window.WamaPreviewOverlay, v = {media: 'video', fps: 15};
            return [O.frameAt(v, 0), O.frameAt(v, 1.0), O.frameAt(v, 2.07), O.frameAt(v, -1),
                    O.frameAt({media: 'image'}, 3), O.frameAt(null, 3)];
        })()""")
        self.assertEqual([0, 15, 31, 0, 0, 0], list(out))

    def test_where_the_picture_sits_in_its_element(self):
        out = self.v8.eval("""(function () {
            var O = window.WamaPreviewOverlay;
            var wide = O.contentRect(400, 300, 800, 300);   // bars above and below
            var tall = O.contentRect(400, 300, 300, 600);   // bars left and right
            return [wide.x, wide.y, wide.scale, tall.x, tall.y, tall.scale, O.contentRect(0, 0, 1, 1).scale];
        })()""")
        self.assertEqual([0, 75, 0.5, 125, 0, 0.5, 1], list(out))

    def test_the_presented_frame_is_rounded_from_its_own_time(self):
        """2026-11-05 : the overlay draws the frame the video PRESENTS (its `mediaTime`). A frame's
        time rounded by the player falls just under `i / fps`, where `frameAt` — made for a playing
        time, BETWEEN two frames — gives the frame before."""
        out = self.v8.eval("""(function () {
            var O = window.WamaPreviewOverlay, v = {media: 'video', fps: 30}, t = 2 / 30 - 1e-6;
            return [O.presentedFrameAt(v, t), O.frameAt(v, t), O.presentedFrameAt(v, 0),
                    O.presentedFrameAt(v, -0.01), O.presentedFrameAt({media: 'image'}, 3),
                    O.presentedFrameAt(null, 3)];
        })()""")
        self.assertEqual([2, 1, 0, 0, 0, 0], list(out))

    def test_the_overlay_draws_the_frame_the_video_presents(self):
        """Measured on the preview bench (videos whose every frame carries its number, 2026-11-05) :
        drawn from `currentTime`, the box sat on the frame shown one time in two at 25 fps (52 to
        80 %), nearly always one frame late. Each frame presented is now NOTED with ITS time — a
        `currentTime` already ahead is not read — and drawn by the rendering loop (the callback runs
        before it in the same rendering). Drawing INSIDE the callback put the two compared videos
        out of step in HD (same frame 68 % of the time against 92 %, clocks equal — bench of
        2026-11-07) ; at rest, nothing loops : the callback draws the frame a seek put."""
        self.v8.eval("""
            var drawn = [], frameCb = null, rafCb = null, listeners = {};
            window.requestAnimationFrame = function (fn) { rafCb = fn; return 1; };
            document.createElement = function (tag) {
                return {tagName: tag.toUpperCase(), style: {}, appendChild: function () {},
                        setAttribute: function () {}, addEventListener: function () {},
                        getContext: function () { return {clearRect: function () {}, strokeRect: function () {},
                            beginPath: function () {}, fillText: function (t) { drawn.push(t); }}; }};
            };
            var video = {tagName: 'VIDEO', clientWidth: 400, clientHeight: 300, videoWidth: 400,
                         videoHeight: 300, currentTime: 0, paused: false,
                         parentNode: {insertBefore: function () {}},
                         addEventListener: function (k, fn) { (listeners[k] = listeners[k] || []).push(fn); },
                         requestVideoFrameCallback: function (fn) { frameCb = fn; return 1; }};
            var doc = {media: 'video', fps: 25, width: 400, frames: [0, 1, 2, 3].map(function (i) {
                return {i: i, d: [{box: [1, 1, 9, 9], label: 'f' + i}]}; })};
            window.fetch = function () { return Promise.resolve({ok: true, json: function () { return doc; }}); };
            fetch = window.fetch;
            window.WamaPreviewOverlay.attach(video, {url: '/doc.json', confidence: false});
        """)
        out = self.v8.eval("""(function () {
            listeners.play.forEach(function (fn) { fn(); });   // playing : the rendering loop runs
            drawn = [];
            video.currentTime = 2 / 25 + 0.03;              // the playing time is already near frame 3
            frameCb(0, {mediaTime: 2 / 25 - 1e-6});         // ... the frame presented is frame 2
            var inCallback = drawn.slice();
            rafCb(0);
            var rendered = drawn.slice();
            frameCb(0, {mediaTime: 3 / 25}); rafCb(0);
            var next = drawn.slice();
            video.paused = true; drawn = [];
            frameCb(0, {mediaTime: 1 / 25});                // at rest : a seek put frame 1
            return {inCallback: inCallback, rendered: rendered, next: next, rest: drawn,
                    asked: typeof frameCb};
        })()""")
        self.assertEqual([], list(out['inCallback']), 'playing, the callback only NOTES the frame')
        self.assertEqual(['f2'], list(out['rendered']), 'the rendering draws the frame presented, not the playing time')
        self.assertEqual(['f2', 'f3'], list(out['next']))
        self.assertEqual(['f1'], list(out['rest']), 'at rest the callback draws the frame shown')
        self.assertEqual('function', out['asked'], 'the next presented frame is asked for')

    def test_at_rest_a_stale_presented_frame_gives_way_to_the_time_of_the_medium(self):
        """Measured under load on the preview bench (2026-11-12) : paused then put by the axis, the
        video SHOWED frame 206 while its last frame callback still said 208 (the playback before
        the pause) — the browser does not always call back the frame a seek at rest puts. The boxes
        stayed two frames ahead. A noted frame that cannot be the one holding the time of a medium
        put at rest is stale ; a consistent one keeps the word, and so does a plain pause that no
        seek followed (a paused video may still show the next frame)."""
        self.v8.eval("""
            var drawn = [], frameCb = null, listeners = {};
            window.requestAnimationFrame = function () { return 1; };
            document.createElement = function (tag) {
                return {tagName: tag.toUpperCase(), style: {}, appendChild: function () {},
                        setAttribute: function () {}, addEventListener: function () {},
                        getContext: function () { return {clearRect: function () {}, strokeRect: function () {},
                            beginPath: function () {}, fillText: function (t) { drawn.push(t); }}; }};
            };
            var video = {tagName: 'VIDEO', clientWidth: 400, clientHeight: 300, videoWidth: 400,
                         videoHeight: 300, currentTime: 0, paused: true, seeking: false,
                         parentNode: {insertBefore: function () {}},
                         addEventListener: function (k, fn) { (listeners[k] = listeners[k] || []).push(fn); },
                         requestVideoFrameCallback: function (fn) { frameCb = fn; return 1; }};
            var doc = {media: 'video', fps: 25, width: 400, frames: [0, 1, 2, 3, 4].map(function (i) {
                return {i: i, d: [{box: [1, 1, 9, 9], label: 'f' + i}]}; })};
            window.fetch = function () { return Promise.resolve({ok: true, json: function () { return doc; }}); };
            fetch = window.fetch;
            window.WamaPreviewOverlay.attach(video, {url: '/doc.json', confidence: false});
        """)
        out = self.v8.eval("""(function () {
            function seeked() { listeners.seeked.forEach(function (fn) { fn(); }); }
            frameCb(0, {mediaTime: 4 / 25});                  // the playback before the pause : frame 4
            video.currentTime = 2 / 25 + 0.01; drawn = [];
            var plainPause = (function () { frameCb(0, {mediaTime: 3 / 25}); return drawn.slice(); })();
            drawn = []; frameCb(0, {mediaTime: 4 / 25}); drawn = [];
            seeked();                                          // put at rest, no callback for it
            var stale = drawn.slice(); drawn = [];
            frameCb(0, {mediaTime: 2 / 25 - 1e-6});            // the callback of the frame put, when it comes
            var consistent = drawn.slice(); drawn = [];
            video.seeking = true; frameCb(0, {mediaTime: 4 / 25});
            var whileSeeking = drawn.slice();
            return {plainPause: plainPause, stale: stale, consistent: consistent, whileSeeking: whileSeeking};
        })()""")
        self.assertEqual(['f3'], list(out['plainPause']), 'a pause no seek followed : the frame presented')
        self.assertEqual(['f2'], list(out['stale']), 'put at rest : the time of the medium, not frame 4')
        self.assertEqual(['f2'], list(out['consistent']))
        self.assertEqual(['f4'], list(out['whileSeeking']), 'a seek in progress is not judged')

    def test_compare_has_no_clock_of_its_own(self):
        """`syncVideos` recalled the compared video on the reference beyond 120 ms only : measured on
        the bench, a one-frame gap could last a whole playback, and at rest. Retired on 2026-11-05 —
        the two videos follow ONE axis (`WamaMediaPreview.compareView`), the only clock."""
        self.assertEqual(['attach', 'belowThreshold', 'contentRect', 'displayOptions', 'draw', 'drawZone',
                          'follow', 'frameAt', 'presentedFrameAt', 'setDisplay',
                          'spanRanges', 'zoneOf', 'zoneRects'],
                         sorted(self.v8.eval('Object.keys(window.WamaPreviewOverlay)')))

    def test_what_is_shown_is_a_layer_the_account_chooses_and_every_drawing_follows_it(self):
        """2026-11-28 (Fabien : « Quoi afficher » leaves the card's settings) : what an overlay draws
        is a DISPLAY option, never a result. Since 2026-12-19 the options are the LAYERS declared on
        the server (`utils/overlay_layers.py`), the ACCOUNT's choice (posted, served with the page),
        and every drawing that subscribed is redrawn. A choice the browser kept before is taken
        once to the account, then forgotten. A deduced detection never shows a confidence."""
        out = self.v8.eval("""(function () {
            var L = window.WamaOverlayLayers, O = window.WamaPreviewOverlay;
            var stored = {'wama.overlay.display': '{"confidence": false}'}, posts = [], redrawn = 0;
            window.localStorage = {getItem: function (k) { return stored[k] || null; },
                                   setItem: function (k, v) { stored[k] = v; },
                                   removeItem: function (k) { delete stored[k]; }};
            window.fetch = function (url, opts) { posts.push([url, JSON.parse(opts.body)]);
                                                  return {catch: function () {}}; };
            var layer = function (k, needs, dflt) { return {key: k, label: k, icon: 'fa-x', needs: needs,
                                                             default: dflt !== false, group: 'detection'}; };
            L.configure({layers: [layer('boxes', ['box']), layer('contours', ['polygons']),
                                  layer('labels', ['label']), layer('confidence', ['conf']),
                                  layer('track', ['track'], false), layer('zone', [])],
                         bricks: {media_viewer: ['boxes', 'contours', 'labels', 'confidence', 'track', 'zone']},
                         on: {boxes: true, contours: true, labels: true, confidence: true, track: false, zone: true},
                         set: {}, save_url: '/common/bricks/overlay/'});
            var texts = [], boxes = 0, shapes = 0;
            var ctx = {strokeRect: function () { boxes += 1; }, fillText: function (t) { texts.push(t); },
                       beginPath: function () { shapes += 1; }, moveTo: function () {}, lineTo: function () {},
                       closePath: function () {}, fill: function () {}, stroke: function () {},
                       clearRect: function () {}};
            var found = [{box: [1, 1, 9, 9], label: 'face', conf: 0.9, track: '3', polygons: [[[1, 1], [9, 1], [9, 9]]]},
                         {box: [20, 1, 29, 9], label: 'face', conf: 0.4, interpolated: true}];
            var rect = {x: 0, y: 0, scale: 1};
            function shown() { texts = []; boxes = 0; shapes = 0;
                               O.draw(ctx, found, rect, O.displayOptions());
                               return [texts.slice(), boxes, shapes]; }
            L.subscribe(function () { redrawn += 1; });
            var first = shown();
            var legacy = [stored['wama.overlay.display'] || null, posts.length ? posts[0][1] : null];
            L.set({track: true, contours: false});
            var tracked = shown();
            L.setAll(['boxes', 'labels', 'confidence', 'track'], false);
            var bare = shown();
            return {first: first, legacy: legacy, tracked: tracked, bare: bare, redrawn: redrawn,
                    posts: posts.length, offered: L.available(L.forBrick('media_viewer'), [found]),
                    bareDoc: L.available(['boxes', 'contours', 'track', 'zone'], [[{box: [0, 0, 1, 1]}]])};
        })()""")
        self.assertEqual([['face', 'face'], 2, 1], [list(out['first'][0]), *list(out['first'])[1:]],
                         'the confidence the browser hid stays hidden — taken to the account')
        self.assertEqual([None, {'layers': {'confidence': False}}], list(out['legacy']))
        self.assertEqual([['face #3', 'face'], 2, 0], [list(out['tracked'][0]), *list(out['tracked'])[1:]],
                         'the track number shown, the contours hidden')
        self.assertEqual([[], 0, 0], [list(out['bare'][0]), *list(out['bare'])[1:]])
        self.assertEqual(2, out['redrawn'], 'one redraw per change')
        self.assertEqual(3, out['posts'], 'the legacy choice, then each change, posted to the account')
        self.assertEqual(['boxes', 'contours', 'labels', 'confidence', 'track', 'zone'], list(out['offered']))
        self.assertEqual(['boxes', 'zone'], list(out['bareDoc']), 'a layer whose data the document lacks is not offered')

    def test_a_family_of_objects_shows_a_layer_its_own_way_and_the_display_panel_sets_it(self):
        """2026-12-26 (Fabien : « les familles d'objets ont du sens pour tout ce qui touche à la
        computer vision ») — a FAMILY of objects (`model_coverage.OBJECT_FAMILIES`) may show a layer
        otherwise than every object : only what departs from the layer's choice is kept, a label
        finds its family whatever its writing, and every drawing follows (the preview here). The
        « Affichage » panel : one column per family the document carries, in the declared order ;
        the masters (« Tous » of a row, a column, a section) are DERIVED and set all theirs — « Tous »
        puts the layer's choice back and wipes the families' departures. Posts leave one at a time :
        two sent in the same instant overwrote each other on the account (2026-12-24)."""
        out = self.v8.eval("""(function () {
            var made = [];
            function el(tag) {
              var e = {tag: tag, children: [], attrs: {}, listeners: {}, style: {}, textContent: '',
                       className: '', checked: false, indeterminate: false, open: false, value: '',
                       appendChild: function (c) { e.children.push(c); return c; },
                       setAttribute: function (k, v) { e.attrs[k] = String(v); },
                       addEventListener: function (t, f) { e.listeners[t] = f; }};
              Object.defineProperty(e, 'innerHTML', {set: function () { e.children = []; },
                                                     get: function () { return ''; }});
              made.push(e);
              return e;
            }
            window.document = {createElement: el, createTextNode: function (t) { return {text: t}; }};
            window.localStorage = {getItem: function () { return null; }, setItem: function () {},
                                   removeItem: function () {}};
            var posts = [], waiting = [];
            window.fetch = function (url, opts) { posts.push(JSON.parse(opts.body));
                return {then: function (ok) { waiting.push(ok); }}; };
            var L = window.WamaOverlayLayers, O = window.WamaPreviewOverlay;
            var layer = function (k, group) { return {key: k, label: k, icon: 'fa-x', needs: [], default: true,
                                                       group: group || 'detection'}; };
            L.configure({layers: [layer('labels'), layer('confidence'), layer('distance', 'measure')],
                         groups: {detection: 'Détection', measure: 'Mesures'},
                         bricks: {media_viewer: ['labels', 'confidence']},
                         on: {labels: true, confidence: true, distance: true}, set: {},
                         save_url: '/common/bricks/overlay/',
                         families: [{key: 'four_wheel', label: 'Véhicules', icon: 'fa-car', classes: ['car', 'truck']},
                                    {key: 'person', label: 'Personnes', icon: 'fa-person-walking', classes: ['person']}],
                         class_family: {car: 'four_wheel', truck: 'four_wheel', person: 'person'},
                         family_set: {person: {labels: false}}});
            var lookups = [L.familyOf('Car'), L.familyOf('PERSON'), L.familyOf('tv'), L.familyOf('')];
            var present = L.familiesIn([[{class_name: 'person'}], [{stable_class: 'truck', class_name: 'car'}]]);
            var asked = [L.on('labels', 'person'), L.on('labels', 'four_wheel'), L.on('labels'),
                         L.on('confidence', 'person')];
            var texts = [];
            var ctx = {strokeRect: function () {}, fillText: function (t) { texts.push(t); }, beginPath: function () {},
                       moveTo: function () {}, lineTo: function () {}, closePath: function () {}, fill: function () {},
                       stroke: function () {}};
            O.draw(ctx, [{box: [1, 1, 9, 9], label: 'person', conf: 0.9}, {box: [1, 1, 9, 9], label: 'car', conf: 0.8}],
                   {x: 0, y: 0, scale: 1}, O.displayOptions());
            var drawn = texts.slice();

            var host = el('div'), seenConf = [];
            var p = L.panel(host, ['labels', 'confidence', 'distance'],
                            {families: present, confidence: {value: 0.25, onInput: function (v) { seenConf.push(v); }}});
            function box(layerKey, family) { return made.filter(function (e) {
                return e.attrs['data-layer'] === layerKey && e.attrs['data-family'] === family; }).pop(); }
            function click(e) { e.listeners.click({stopPropagation: function () {}}); }
            var sections = host.children[0].children.filter(function (c) { return c.tag === 'details'; }).length;
            var rowBefore = [box('labels', '').checked, box('labels', '').indeterminate];
            click(box('labels', 'four_wheel'));                 // a cell : the family departs
            var afterCell = [L.on('labels', 'four_wheel'), L.on('labels'), box('labels', '').checked,
                             box('labels', '').indeterminate, posts.length];
            waiting.shift()();                                  // the first post answered : the next leaves
            click(box('labels', ''));                           // « Tous » : the layer's choice, departures wiped
            var midRow = posts.length;                          // two posts : the second still waits
            while (waiting.length) waiting.shift()();
            var afterRow = [L.on('labels', 'four_wheel'), L.on('labels', 'person'), box('labels', '').checked];
            var column = made.filter(function (e) { return e.attrs['data-column'] === 'person'
                                                       && e.attrs['data-group'] === 'detection'; }).pop();
            click(column);                                      // a column : the family hides its section
            while (waiting.length) waiting.shift()();
            var afterColumn = [L.on('labels', 'person'), L.on('confidence', 'person'), L.on('labels', 'four_wheel')];
            var section = made.filter(function (e) { return e.attrs['data-group'] === 'measure'
                                                        && !e.attrs['data-column']; }).pop();
            click(section);
            while (waiting.length) waiting.shift()();
            var range = made.filter(function (e) { return e.attrs['data-filter'] === 'confidence'; }).pop();
            var startConf = range.value;
            range.value = '0.4'; range.listeners.input();
            p.setConfidence(0.3);
            return {lookups: lookups, present: present, asked: asked, drawn: drawn, sections: sections,
                    rowBefore: rowBefore, afterCell: afterCell, midRow: midRow, afterRow: afterRow,
                    afterColumn: afterColumn,
                    distance: L.on('distance'), posts: posts, startConf: startConf, seenConf: seenConf,
                    shownConf: range.value};
        })()""")
        self.assertEqual(['four_wheel', 'person', None, None], list(out['lookups']), 'a label finds its family')
        self.assertEqual(['four_wheel', 'person'], list(out['present']), 'in the declared order')
        self.assertEqual([False, True, True, True], list(out['asked']),
                         'a family departs only where the account said so')
        self.assertEqual(['0.90', 'car 0.80'], list(out['drawn']),
                         'the preview follows the family : no class name for people, their confidence stays')
        self.assertEqual(3, out['sections'], 'one section per group of layers, then the filter')
        self.assertEqual([False, True], list(out['rowBefore']), '« Tous » is derived : 1 family of 2 shows')
        self.assertEqual([False, True, False, False, 1], list(out['afterCell']),
                         'the cell hides labels for vehicles only ; the second post waits for the first')
        self.assertEqual(2, out['midRow'], 'a gesture of two posts : the second leaves once the first answered')
        self.assertEqual([True, True, True], list(out['afterRow']), '« Tous » wipes the departures')
        self.assertEqual([False, False, True], list(out['afterColumn']))
        self.assertFalse(out['distance'], 'the section master sets its layers')
        self.assertEqual([{'layers': {'labels': False}, 'family': 'four_wheel'},
                          {'layers': {'labels': None}, 'family': 'person'},
                          {'layers': {'labels': None}, 'family': 'four_wheel'},
                          {'layers': {'labels': False}, 'family': 'person'},
                          {'layers': {'confidence': False}, 'family': 'person'},
                          {'layers': {'distance': False}}],
                         [dict(p) for p in out['posts']], 'only what changed is posted, one at a time')
        self.assertEqual(('0.25', [0.4], '0.3'), (out['startConf'], list(out['seenConf']), out['shownConf']),
                         'the filter starts where the page says and tells the page each move')

    def test_the_bar_opens_the_display_panel_when_the_document_carries_a_family(self):
        """2026-12-26 — over a preview, the bar keeps its buttons and gains one that opens the
        « Affichage » panel : only when the document carries a family of objects, its columns those
        found in the WHOLE document (a plate entering late has its own). ONE panel per page, held by the
        window and not by the preview : a preview rebuilt at each partial of a running process hands the
        open panel over to its new bar. A click inside it is not a click on the preview."""
        out = self.v8.eval("""(function () {
            var made = [];
            function el(tag) {
              var e = {tag: tag, children: [], attrs: {}, listeners: {}, style: {}, className: '',
                       tagName: tag.toUpperCase(), opened: false,
                       appendChild: function (c) { e.children = e.children.filter(function (x) { return x !== c; });
                                                   e.children.push(c); return c; },
                       setAttribute: function (k, v) { e.attrs[k] = String(v); },
                       addEventListener: function (t, f) { e.listeners[t] = f; },
                       insertBefore: function () {}, matches: function () { return e.opened; },
                       showPopover: function () { e.opened = true; }, hidePopover: function () { e.opened = false; },
                       getBoundingClientRect: function () { return {left: 380, top: 10, bottom: 30, width: 200, height: 100}; },
                       getContext: function () { return {clearRect: function () {}, strokeRect: function () {},
                           beginPath: function () {}, fillText: function () {}}; }};
              Object.defineProperty(e, 'innerHTML', {set: function () {}, get: function () { return ''; }});
              Object.defineProperty(e, 'textContent', {set: function () { e.children = []; }, get: function () { return ''; }});
              made.push(e);
              return e;
            }
            window.document = document = {createElement: el, createTextNode: function (t) { return {text: t}; },
                                          documentElement: {clientWidth: 400, clientHeight: 300}};
            document.body = el('body');
            window.localStorage = {getItem: function () { return null; }, setItem: function () {}, removeItem: function () {}};
            window.ResizeObserver = null;
            var L = window.WamaOverlayLayers;
            var layer = function (k) { return {key: k, label: k, icon: 'fa-x', needs: [], default: true, group: 'detection'}; };
            L.configure({layers: [layer('boxes'), layer('labels')], groups: {detection: 'Détection'},
                         bricks: {media_viewer: ['boxes', 'labels']}, on: {boxes: true, labels: true}, set: {}, save_url: '',
                         families: [{key: 'face', label: 'Visages', icon: 'fa-x', classes: ['face']},
                                    {key: 'license_plate', label: 'Plaques', icon: 'fa-x', classes: ['plate']}],
                         class_family: {face: 'face', plate: 'license_plate'}});
            function openers() { return made.filter(function (e) { return 'data-overlay-panel' in e.attrs; }); }
            function sheets() { return made.filter(function (e) { return e.className === 'wama-overlay-sheet'; }); }
            function bars() { return made.filter(function (e) { return e.className.indexOf('wama-overlay-display') === 0; }); }
            function preview(frames) {
              var image = el('img');
              image.clientWidth = image.clientHeight = image.naturalWidth = image.naturalHeight = 100;
              image.parentNode = {insertBefore: function () {}};
              window.WamaPreviewOverlay.attach(image, {doc: {media: 'video', fps: 1, width: 100, frames: frames}});
            }
            preview([{i: 0, d: [{box: [1, 1, 9, 9], label: 'tv'}]}]);
            var without = openers().length;
            var frames = [{i: 0, d: [{box: [1, 1, 9, 9], label: 'face'}]}];
            for (var i = 1; i < 80; i++) frames.push({i: i, d: []});
            frames.push({i: 80, d: [{box: [1, 1, 9, 9], label: 'plate'}]});
            preview(frames);
            var handed = [], held = null, withFamilies = openers().length;
            var opener = openers().pop(), quiet = {preventDefault: function () {}, stopPropagation: function () {}};
            var before = sheets().length;
            opener.listeners.click(quiet);
            var sheet = sheets()[0];
            var opened = sheet.opened;
            held = document.body.children.indexOf(sheet) >= 0;
            var columns = made.filter(function (e) { return e.attrs['data-column']; })
              .map(function (e) { return e.attrs['data-column']; });
            var cell = made.filter(function (e) { return e.attrs['data-layer'] === 'labels'
                                                      && e.attrs['data-family'] === 'license_plate'; }).pop();
            cell.listeners.click(quiet);
            var stopped = 0;
            sheet.listeners.click({stopPropagation: function () { stopped += 1; }});
            opener.listeners.click(quiet);
            var closed = !sheet.opened;
            // A real click on the button : the browser closes the sheet at the press, BEFORE the click.
            opener.listeners.click(quiet);
            opener.listeners.pointerdown({});
            sheet.opened = false;
            opener.listeners.click(quiet);
            var stays = !sheet.opened;
            opener.listeners.pointerdown({});
            opener.listeners.click(quiet);
            // The next partial : a new preview, its own bar ; the old one leaves the page.
            bars().forEach(function (b) { b.isConnected = false; });
            preview([{i: 0, d: [{box: [1, 1, 9, 9], label: 'plate'}]}]);
            sheet.children[0].children.forEach(function walk(e) {
              if (e.attrs && e.attrs['data-column']) handed.push(e.attrs['data-column']);
              (e.children || []).forEach(walk); });
            return {without: without, withFamilies: withFamilies, before: before, opened: opened, columns: columns,
                    stays: stays, again: sheet.opened, held: held, handed: handed,
                    left: sheet.style.left, top: sheet.style.top, stopped: stopped, closed: closed,
                    made: sheets().length, plate: L.on('labels', 'license_plate'), face: L.on('labels', 'face')};
        })()""")
        self.assertEqual((0, 1), (out['without'], out['withFamilies']), 'no family, no panel to open')
        self.assertEqual((0, True, 1, True), (out['before'], out['opened'], out['made'], out['closed']),
                         'made at the first opening, once ; the same button closes it')
        self.assertEqual((True, True), (out['stays'], out['again']), 'closed by the press, not reopened by its click')
        self.assertEqual((True, ['license_plate'], 1), (out['held'], list(out['handed']), out['made']),
                         'held by the window, still open over the next partial, its columns those of the new document')
        self.assertEqual(['face', 'license_plate'], list(out['columns']), 'the plate of the 81st frame has its column')
        self.assertEqual(('192px', '34px'), (out['left'], out['top']), 'under its button, held inside the page')
        self.assertEqual((False, True, 1), (out['plate'], out['face'], out['stopped']))

    def test_a_document_given_inline_is_drawn_without_being_fetched(self):
        """The « during » face carries the detections of ITS frame inline (`overlay.doc`) : drawn
        at once, nothing fetched — a new frame every two seconds would fill the document cache."""
        out = self.v8.eval("""(function () {
            var drawn = [], fetched = 0;
            window.fetch = function () { fetched += 1; return Promise.resolve({ok: false}); };
            fetch = window.fetch;
            document.createElement = function (tag) {
                return {tagName: tag.toUpperCase(), style: {}, appendChild: function () {},
                        setAttribute: function () {}, addEventListener: function () {},
                        getContext: function () { return {clearRect: function () {}, strokeRect: function () {},
                            beginPath: function () {}, fillText: function (t) { drawn.push(t); }}; }};
            };
            var image = {tagName: 'IMG', clientWidth: 100, clientHeight: 100, naturalWidth: 100,
                         naturalHeight: 100, parentNode: {insertBefore: function () {}},
                         addEventListener: function () {}};
            window.WamaPreviewOverlay.attach(image, {doc: {media: 'image', width: 100, frames: [
                {i: 0, d: [{box: [1, 1, 9, 9], label: 'plate'}]}]}});
            return {drawn: drawn, fetched: fetched};
        })()""")
        self.assertEqual((['plate'], 0), (list(out['drawn']), out['fetched']))

    def test_under_the_threshold_reads_the_same_in_the_browser_and_on_the_server(self):
        """2026-11-25 (a blur threshold per class) : the preview and the edit page show every
        detection, the ones under the threshold of their class dotted — the browser's rule is the
        twin of `detections.threshold_of`, under any name of the class."""
        import json
        from wama.common.utils import detections as dets
        common, own = 0.25, {'plate': 0.5, 'human face': 0.15}
        payload = json.dumps(dets.threshold_payload(common, own))
        cases = [{'label': 'License_Plate', 'conf': 0.4}, {'label': 'license-plate', 'conf': 0.55},
                 {'label': 'face', 'conf': 0.2}, {'label': 'Face', 'conf': 0.1},
                 {'label': 'person', 'conf': 0.24}, {'label': 'person', 'conf': 0.25},
                 # 2026-11-26 : a TRACKED object is judged at its best confidence (`object_conf`)
                 {'label': 'face', 'conf': 0.05, 'object_conf': 0.9},
                 {'label': 'plate', 'conf': 0.9, 'object_conf': 0.3}]
        for case in cases:
            with self.subTest(case):
                browser = self.v8.eval('window.WamaPreviewOverlay.belowThreshold(%s, %s)'
                                       % (json.dumps(case), payload))
                server = dets.count(dets.confident({'frames': [{'i': 0, 'd': [case]}]}, common, own)) == 0
                self.assertEqual(server, browser)
        self.assertFalse(self.v8.eval("window.WamaPreviewOverlay.belowThreshold({label: 'face'}, %s)" % payload),
                         'a detection with no confidence is never under it')
        self.assertFalse(self.v8.eval("window.WamaPreviewOverlay.belowThreshold({label: 'face', conf: 0.01}, null)"),
                         'without thresholds, nothing is dotted')

    def test_the_zone_reads_the_same_in_the_browser_and_on_the_server(self):
        """2026-12-06 (the zone of an image, drawn on the player) : a centre the blur keeps
        (`detections._zone_reading`, both axes in AND) is inside a rectangle the overlay draws, and
        only then — an inverted span gives two on its axis, an axis not bounded the whole extent. The
        zone the browser reads from a schema and its values is the one the server serves
        (`process_pipeline.item_zone`)."""
        import json
        from types import SimpleNamespace
        from unittest import mock
        from wama.common.services.process_pipeline import item_zone
        from wama.common.utils import detections as dets
        schema = [{'name': 'across', 'type': 'interval', 'min': 0, 'max': 100, 'image_axis': 'x'},
                  {'name': 'down', 'type': 'interval', 'min': 0, 'max': 100, 'image_axis': 'y'}]
        zones = [({'low': 20, 'high': 60}, {}), ({'low': 20, 'high': 60, 'outside': True}, {'low': 10, 'high': 30}),
                 ({}, {'low': 50, 'high': 90, 'outside': True}), ({'low': 0, 'high': 40, 'outside': True}, {})]
        points = [(x, y) for x in (5, 15, 25, 55, 75, 95) for y in (5, 15, 45, 75, 95)]
        for across, down in zones:
            with self.subTest(across=across, down=down):
                values = json.dumps({'across': across, 'down': json.dumps(down)})
                rects = self.v8.eval('window.WamaPreviewOverlay.zoneRects(window.WamaPreviewOverlay.zoneOf(%s, %s))'
                                     % (json.dumps(schema), values))
                rects = [list(r) for r in rects]
                reads = [r for r in (dets._zone_reading(across), dets._zone_reading(down)) if r]
                for x, y in points:
                    server = all(inside(v) for inside, v in zip(
                        [dets._zone_reading(across) or (lambda v: True), dets._zone_reading(down) or (lambda v: True)],
                        (x, y)))
                    browser = any(r[0] * 100 <= x <= r[2] * 100 and r[1] * 100 <= y <= r[3] * 100 for r in rects)
                    self.assertEqual(server, browser, (x, y))
                self.assertTrue(reads)
                with mock.patch('wama.common.utils.param_schema.declared_param_schemas',
                                return_value={'schemas': {'item': schema}}):
                    served = item_zone('any', SimpleNamespace(across=across, down=down))
                read = self.v8.eval('JSON.stringify(window.WamaPreviewOverlay.zoneOf(%s, %s))'
                                    % (json.dumps(schema), values))
                self.assertEqual(served, json.loads(read))
        # The bounds of the SETTING travel with the zone : a span over 0–200 is not read over 0–100.
        wide = [dict(schema[0], max=200)]
        with mock.patch('wama.common.utils.param_schema.declared_param_schemas',
                        return_value={'schemas': {'item': wide}}):
            served = item_zone('any', SimpleNamespace(across={'low': 50, 'high': 150}))
        read = self.v8.eval('JSON.stringify(window.WamaPreviewOverlay.zoneOf(%s, {across: {low: 50, high: 150}}))'
                            % json.dumps(wide))
        self.assertEqual(served, json.loads(read))
        self.assertEqual([[0.25, 0, 0.75, 1]], [list(r) for r in self.v8.eval(
            'window.WamaPreviewOverlay.zoneRects(%s)' % read)])

    def test_the_zone_is_drawn_under_the_detections_and_only_when_there_is_one(self):
        """The player shades what is OUTSIDE the zone and dashes its edge, before the boxes ; a card
        without a zone draws nothing more."""
        out = self.v8.eval("""(function () {
            var calls = [];
            var ctx = {save: function () {}, restore: function () {}, beginPath: function () {},
                       rect: function (x, y, w, h) { calls.push(['rect', x, y, w, h]); },
                       fill: function (rule) { calls.push(['fill', rule]); },
                       setLineDash: function () {}, strokeRect: function (x, y, w, h) { calls.push(['edge', x, y, w, h]); }};
            var O = window.WamaPreviewOverlay, rect = {x: 10, y: 0, scale: 2};
            O.drawZone(ctx, {x: {low: 25, high: 75, outside: false, min: 0, max: 100}}, rect, [100, 50]);
            var one = calls.slice(); calls = [];
            O.drawZone(ctx, {}, rect, [100, 50]); O.drawZone(ctx, null, rect, [100, 50]);
            return {one: one, none: calls};
        })()""")
        self.assertEqual([['rect', 10, 0, 200, 100], ['rect', 60, 0, 100, 100], ['fill', 'evenodd'],
                          ['edge', 60, 0, 100, 100]], [list(c) for c in out['one']])
        self.assertEqual([], list(out['none']))


class PreviewModalTest(SimpleTestCase):
    """The preview modal and its full screen (2026-10-05, Fabien : « mettre la during_preview en
    plein écran », then « la modale et le plein écran avec entrée, détection, comparaison,
    sortie »). Four defects that no error revealed : a modal opened from a card THUMBNAIL never
    had its faces (no item address), the PENDING face of the side panel had no full screen, the
    full screen was an image-only overlay, and the keyboard navigation of the modal raised a
    ReferenceError since 2026-07-21."""

    def test_the_item_address_drops_the_face_and_the_view_only(self):
        from py_mini_racer import MiniRacer
        v8 = MiniRacer()
        v8.eval(FAKE_DOM)
        v8.eval((JS / 'media-preview.js').read_text(encoding='utf-8'))
        out = v8.eval("""(function () {
            var a = window.WamaMediaPreview.itemAddress;
            return [a('/common/preview/anonymizer/7/?side=output'),
                    a('/common/preview/anonymizer/7/?side=during&variant=blur'),
                    a('/p/7/?app=x&side=input&keep=1'), a('/p/7/'), a('')];
        })()""")
        self.assertEqual(['/common/preview/anonymizer/7/', '/common/preview/anonymizer/7/',
                          '/p/7/?app=x&keep=1', '/p/7/', ''], list(out))

    def _body(self, name, function):
        text = (JS / name).read_text(encoding='utf-8')
        body = text[text.index(function):]
        return body[:body.index('\n    }\n')]

    def test_every_way_into_the_modal_carries_the_item_and_its_live_face(self):
        self.assertIn('_fetchItem(endpoint)', self._body('media-preview.js', 'function openPreview'))
        self.assertIn('data._baseUrl = base', self._body('media-preview.js', 'function _fetchItem'),
                      'a card thumbnail opens the modal WITH its faces')
        # The face the card SHOWED at the double-click (`?side=` in its `data-preview-url`) is the
        # one the modal opens on ; only an opening without a face follows the PENDING one
        # (2026-12-01 — it jumped to « Pendant » on a running card).
        fetch = self._body('media-preview.js', 'function _fetchItem')
        self.assertIn("const named = /[?&]side=/.test(String(endpoint));", fetch)
        self.assertIn('if (!named && data.sides && data.sides.has_during', fetch)
        # The side panel's faces are the common face viewer since 2026-10-28 (the assistant's job
        # lines mount it too) : its PENDING face opens the modal like any other face.
        self.assertIn('P.faceViewer(previewHost', self._body('wama-inspector.js', 'function fillPreview'))
        self.assertIn('attach(d)', self._body('media-preview.js', 'function follow('),
                      'the PENDING face of the side panel opens the modal too')
        self.assertIn('_startModalDuring(modal, data)', self._body('media-preview.js',
                                                                  'function _display('),
                      'the PENDING face is followed live in the modal')
        # The keyboard navigation goes through the SAME display as an opening (it raised a
        # ReferenceError from 2026-07-21 to 2026-10-05, then rebuilt the content by its own copy).
        navigation = self._body('media-preview.js', 'function _navigate')
        self.assertIn('_display(d)', navigation)
        self.assertNotIn('buildPreviewContent', navigation)

    def test_the_time_zone_is_mounted_by_one_function_under_the_card_and_in_the_modal(self):
        """2026-12-01 (Fabien : the time zone appeared only under a card's preview, not in the
        modal nor full screen) : ONE `mountTimeZone` (the face's cut, then the zone), called by the
        card's face viewer and by the modal's display, which drops the zone of the face before."""
        viewer = self._body('media-preview.js', 'function faceViewer')
        self.assertIn('mountTimeZone(host, host, d)', viewer)
        display = self._body('media-preview.js', 'function _display(')
        self.assertIn('_modalTimeZone(modal, container, data)', display)
        self.assertIn('mountTimeZone(container, slot, data)',
                      self._body('media-preview.js', 'function _modalTimeZone('))
        self.assertIn('_dropModalZone()', display)
        # 2026-12-08 : COMPARE has the zone too — the reference's tracks, on the axis both media
        # follow — inline and in the modal, which drops the zone of the face shown before.
        self.assertIn('mountTimeZone(host, host, pair.din)', viewer)
        compare = self._body('media-preview.js', 'function _showCompare(')
        self.assertIn('_modalTimeZone(modal, container, pair.din)', compare)
        self.assertLess(compare.index('_dropModalZone()'), compare.index('_modalTimeZone('))
        # …and the zone does not repeat the loop and the metronome of a medium that has its strip.
        self.assertIn("mediaHost.querySelector('.wama-viewer-strip')",
                      self._body('media-preview.js', 'function mountTimeZone'))
        # 2026-12-07 (revérification, relecteur neuf) : the SPEED TRACK of the card is posed at the
        # mount, like the cut — a medium plays at the same speed, panel opened or not — under the
        # zone's name, so the zone takes it back after a gesture and only it removes it.
        mount = self._body('media-preview.js', 'function mountTimeZone')
        self.assertIn('speedDriver.update(lane, Zone.speedKeysOf(d.marks.tracks))', mount)
        # …by the PILOT of the speed track (2026-12-10, `speedDriver` : its mode, the transport's
        # consigne), which the zone takes over — the same object, so the same name on the axis : the
        # axis ignores a removal from another owner, so Off left the curve playing (2026-12-09).
        self.assertIn('Zone.speedDriver({ axis: held', mount)
        self.assertIn('speedDriver: speedDriver', mount)
        zone = (JS / 'wama-time-zone.js').read_text(encoding='utf-8')
        self.assertIn('cfg.speedDriver || speedDriver(', zone)
        self.assertIn('owner = cfg.owner || SPEED_OWNER', zone)
        self.assertIn('axis.setSpeedTrack(out, owner, m)', zone)
        self.assertIn('axis.setSpeedTrack([], owner)', zone)
        self.assertLess(mount.index('speedDriver.update'), mount.index('Zone.mount('))
        # Revérification of the same evening : not on ANOTHER file of a face showing several (its
        # marks and cut are the face's file's), and gone when the modal closes (its reads stop).
        self.assertIn('(shown === data || shown.url === data.url)', display)
        closing = self._body('media-preview.js', 'function createPreviewModal')
        self.assertIn('_dropModalZone()', closing[closing.index("'hidden.bs.modal'"):])
        # 2026-12-08 (Fabien : « à l'ouverture de la modale de la preview, sa hauteur doit être
        # adaptée à son contenu. Le scroll ne doit intervenir que si l'utilisateur a agrandi le
        # contenu par geste volontaire ») : the zone's height is RESERVED out of the medium's — it
        # follows the zone while it mounts, freezes at the first gesture in it, and is given back
        # with the zone. Measured in a browser : a 480 px window scrolled at opening (268 > 246).
        self.assertIn('_reserveZone(modal, slot)', self._body('media-preview.js', 'function _modalTimeZone('))
        reserve = self._body('media-preview.js', 'function _reserveZone(')
        self.assertIn("setProperty('--wv-zone'", reserve)
        self.assertIn("removeProperty('--wv-zone')", reserve)
        self.assertIn("addEventListener('pointerdown', freeze, true)", reserve)
        self.assertIn('if (!frozen)', reserve)
        drop = self._body('media-preview.js', 'function _dropModalZone(')
        self.assertIn('_modalZone.destroy()', drop)
        self.assertIn('_reserveZone(', drop)
        self.assertNotIn('_modalZone.destroy()', (JS / 'media-preview.js').read_text(encoding='utf-8').replace(drop, ''))
        css = (JS.parent / 'css' / 'media-preview.css').read_text(encoding='utf-8')
        self.assertIn('max-height: calc(var(--wv-stage) - var(--wv-strip) - var(--wv-zone, 0px));', css)
        self.assertIn('max-height: calc(var(--wv-stage) - var(--wv-below) - var(--wv-zone, 0px));', css)
        self.assertIn('min-height: min(220px, calc(var(--wv-stage) - var(--wv-zone, 0px)));', css)

    def test_a_card_turned_off_stays_so_when_the_queue_refreshes_it(self):
        """Revérification of 2026-12-01 (`card_activity`) : the queue REPLACES a card it refreshes
        (`replaceWith`), and the server does not write the state in the card's template — the card
        menu keeps the states it read or set, and gives them back to every card that comes in."""
        # 2026-12-13 (`c93cc338b`) : the watching of a queue is shared with the card versions
        # (`followQueue`) — this guard read the old inline observer and was left red since.
        marking = self._body('wama-card-menu.js', 'function markInactiveCards')
        self.assertIn('followQueue(queue, readInactive, function () { applyInactive(queue); });', marking)
        follow = self._body('wama-card-menu.js', 'function followQueue')
        self.assertLess(follow.index('if (each) each();'), follow.index('cardCameIn('),
                        'the kept states go back on EVERY change, before any re-read')
        # 2026-12-02 : the state is a SETTING of the source card, that its ⚙, the selection or the
        # assistant change too — the states are READ AGAIN when a whole card comes in (the queue
        # replaced the source), never on a progress text ; what the server says REPLACES what was
        # kept (a card turned back on elsewhere is active again).
        self.assertIn('if (!cardCameIn(records || [])) return;', follow)
        self.assertIn('read(queue); }, REREAD_AFTER_MS)', follow)
        # 2026-12-20 (the activation carried by the lot) : every card of the queue, not only the
        # derived ones, and the same gesture on a selection — one request.
        apply = self._body('wama-card-menu.js', 'function applyInactive')
        self.assertIn("querySelectorAll('.wama-card[data-id]:not(.is-batch)')", apply)
        self.assertNotIn('.wama-derived', apply.split('syncLot')[0], 'the state goes to every card; a lot is told after')
        selection = self._body('wama-card-menu.js', 'function selectionActiveEntries')
        self.assertIn("fd.append('ids', c.dataset.id)", selection)
        self.assertIn("{ only: 'true' }", selection)
        reading = self._body('wama-card-menu.js', 'function readInactive')
        self.assertLess(reading.index('inactiveKeys.delete('), reading.index('inactiveKeys.add('))
        # The gesture wrote a setting of the SOURCE card : it is asked again (what its processes
        # show depends on it), by the queue's own way of replacing a card.
        self.assertIn('if (res.changed) refreshSourceCard(card);',
                      self._body('wama-card-menu.js', 'function cardActiveEntry'))
        self.assertIn('WamaApp.fetchCard(entry.dataset.cardUrl, id)',
                      self._body('wama-card-menu.js', 'function refreshSourceCard'))
        entry = self._body('wama-card-menu.js', 'function cardActiveEntry')
        self.assertIn('inactiveKeys.delete(key)', entry)
        self.assertIn('inactiveKeys.add(key)', entry)

    def test_one_follower_of_the_pending_face_for_the_panel_and_the_modal(self):
        """The modal had its own copy of the panel's follower (2026-10-05, removed the next day
        at Fabien's « rien réinventé ? ») : both go through `WamaMediaPreview.followDuring`."""
        self.assertIn('followDuring(', self._body('media-preview.js', 'function follow('),
                      'the face viewer of the side panel and of the job lines')
        modal = self._body('media-preview.js', 'function _startModalDuring')
        self.assertIn('followDuring(', modal)
        self.assertNotIn('setInterval', modal)
        self.assertIn('variantToggle(', self._body('media-preview.js',
                                                  'function _renderModalVariants'))

    def _follower_v8(self):
        """V8 with the common loop and the preview brick, a synchronous fake fetch and clock : each
        call answers the next payload. The follower runs on `WamaApp.Poller` (2026-10-13), which
        chains `setTimeout` after each answer — `tick()` fires the one pending turn."""
        from py_mini_racer import MiniRacer
        v8 = MiniRacer()
        v8.eval(FAKE_DOM)
        v8.eval("""
            var calls = [], payloads = [], pending = null;
            function setTimeout(fn) { pending = fn; return 1; }
            function clearTimeout() { pending = null; }
            function tick() { var fn = pending; pending = null; if (fn) fn(); }
            function thenable(value) {
              return {then: function (f) { return thenable(f(value)); },
                      catch: function () { return thenable(value); }};
            }
            function fetch(url) {
              calls.push(url);
              var body = payloads.shift();
              return thenable({ok: true, json: function () { return body; }});
            }
        """)
        v8.eval("document.cookie = ''; var navigator = {}; var localStorage = "
                "{getItem: function () { return null; }, setItem: function () {}};")
        v8.eval((JS / 'wama-app-base.js').read_text(encoding='utf-8'))
        v8.eval('var WamaApp = window.WamaApp;')
        v8.eval((JS / 'media-preview.js').read_text(encoding='utf-8'))
        return v8

    def test_a_card_already_finished_ends_before_its_follower_is_returned(self):
        """The common loop reads its first turn at CONSTRUCTION (`immediate`) : for a card already
        finished, `onEnd` runs BEFORE `followDuring` returns. The face viewer's `follow()` read its
        follower in `onEnd` from a `const` assigned by that call — « Cannot access 'follower' before
        initialization » on `reader_01`'s page (2026-11-19). So it is declared before the call."""
        v8 = self._follower_v8()
        out = v8.eval("""(function () {
            var returned = false, endedBeforeReturn = null;
            var f = window.WamaMediaPreview.followDuring('/p/9/', {
              isRunning: function () { return false; },
              onEnd: function () { endedBeforeReturn = !returned; }});
            returned = true;
            return endedBeforeReturn;
        })()""")
        self.assertTrue(out, 'the first turn ends a finished card at once : the order matters')
        follow = self._body('media-preview.js', 'function follow(')
        self.assertRegex(follow, r'let follower = null;\s+follower = followDuring\(',
                         'the follower read by onEnd must exist before followDuring calls it')

    def test_a_card_awaiting_resources_is_still_running_for_the_viewer(self):
        """2026-12-01 (card #176) : after a process, a card waiting for VRAM before the next one
        is not finished — the face viewer switched to its Output, « comme s'il y avait un
        décalage ». In flight = the server's set (`WamaApp.isOpenStatus`)."""
        v8 = self._follower_v8()
        out = v8.eval("""(function () {
            var P = window.WamaMediaPreview;
            var card = function (s) { return {dataset: {status: s}}; };
            return [P.isRunningCard(card('AWAITING_RESOURCES')), P.isRunningCard(card('RUNNING')),
                    P.isRunningCard(card('SUCCESS')), P.isRunningCard(card('PENDING'))];
        })()""")
        self.assertEqual([True, True, False, False], list(out))

    def test_the_follower_renders_changes_only_keeps_the_view_and_ends_on_the_card(self):
        v8 = self._follower_v8()
        out = v8.eval("""(function () {
            var frame = function (url) { return {url: url, variant: 'blur',
              sides: {during_capable: true, has_during: true}}; };
            var gap = {sides: {during_capable: true, has_during: false}};
            var shown = [], ended = [], running = true;
            payloads = [frame('a.jpg'), frame('a.jpg'), gap, frame('b.jpg')];
            var f = window.WamaMediaPreview.followDuring('/p/7/', {
              isRunning: function () { return running; },
              onFrame: function (d) { shown.push(d.url); },
              onEnd: function () { ended.push('end'); }});
            tick(); tick(); tick();                     // same frame, gap between processes, new
            payloads = [frame('c.jpg')];
            f.choose('detection');                      // the chosen view is asked at once
            running = false; tick();                    // the card is done → end, once
            tick();
            return [shown, ended, calls[calls.length - 1]];
        })()""")
        self.assertEqual(['a.jpg', 'b.jpg', 'c.jpg'], list(out[0]),
                         'same frame not re-rendered ; a gap between processes is not the end')
        self.assertEqual(['end'], list(out[1]))
        self.assertEqual('/p/7/?side=during&variant=detection', out[2])

    def test_a_sound_that_grows_resumes_where_it_was_playing(self):
        """2026-10-20 (Composer : the music shown WHILE it is computed) : each new partial rebuilt
        the player, which restarted from 0 every few seconds. The follower itself takes the clock
        of what its `host()` shows before `onFrame`, and gives it to what `onFrame` rendered — for
        the panel and the viewer alike."""
        v8 = self._follower_v8()
        out = v8.eval("""(function () {
            var medium = function () { var m = {currentTime: 0, paused: true, ended: false, readyState: 4,
                duration: 60, played: 0, pause: function () { m.paused = true; },
                play: function () { m.played++; m.paused = false; return {catch: function () {}}; }};
                return m; };
            var shown = null;
            var host = {querySelector: function (sel) { return sel.indexOf('video') >= 0 ? shown : null; }};
            var frame = function (url) { return {url: url, mime_type: 'video/mp4',
              sides: {during_capable: true, has_during: true}}; };
            payloads = [frame('p1.mp4'), frame('p2.mp4')];
            var players = [];
            window.WamaMediaPreview.followDuring('/p/8/', {
              host: function () { return host; },
              onFrame: function (d) { shown = medium(); players.push(shown); }});
            // (the first partial is asked at once, `immediate` : nothing to resume yet)
            players[0].currentTime = 4.2; players[0].paused = false;   // the user listens
            tick();                                         // the next, longer partial
            return [players.length, players[0].paused, players[1].currentTime, players[1].played];
        })()""")
        self.assertEqual(2, out[0])
        self.assertTrue(out[1], 'the partial left is stopped')
        self.assertEqual([4.2, 1], [out[2], out[3]], 'the next partial resumes, playing, at 4.2 s')

    CARD_HOST = """
        function cardHost(attrs, card) {
          var a = {}; for (var k in attrs) a[k] = attrs[k];
          var h = {dataset: {previewMode: 'excerpt'}, classList: classList(), textContent: '',
            innerHTML: '', isConnected: true,
            getAttribute: function (k) { return k in a ? a[k] : null; },
            hasAttribute: function (k) { return k in a; },
            setAttribute: function (k, v) { a[k] = String(v); },
            removeAttribute: function (k) { delete a[k]; },
            closest: function () { return card; }, matches: function () { return true; },
            querySelector: function () { return null; }, querySelectorAll: function () { return []; },
            kids: [], appendChild: function (k) { h.kids.push(k); return k; },
            insertBefore: function () {}, firstChild: null};
          return h;
        }
        // Un élément créé par le rendu (l'extrait d'une card a le sien, 2026-11-18).
        if (!document.createElement) document.createElement = function (tag) {
          return {tagName: tag, textContent: '', className: '', classList: classList(),
                  setAttribute: function () {}, appendChild: function () {}}; };
        /** Le texte que l'hôte MONTRE : celui de son extrait, sinon le sien. */
        function shownText(h) {
          var kid = (h.kids || []).filter(function (k) { return k.className === 'wama-preview-excerpt'; }).pop();
          return kid ? kid.textContent : h.textContent;
        }
        var text = function (t) { return {mime_type: 'text/plain', content: t,
          sides: {during_capable: true, has_during: true}}; };
        var mount = function (host) { return window.WamaMediaPreview.mountCardFaces(host); };
    """

    def test_a_waiting_card_shows_its_input(self):
        """2026-11-18 (Fabien : « à partir du moment où on a une entrée, on devrait avoir accès à la
        preview ») : a card not yet launched shows its INPUT, by THE face viewer of the panel and
        of the assistant's exchange, at the card's density ; the page's double-click opens the
        face shown. Mounting twice asks nothing more."""
        v8 = self._follower_v8()
        v8.eval(self.CARD_HOST)
        out = v8.eval("""(function () {
            var host = cardHost({'data-card-preview': '/common/preview/composer/5/'},
                                {dataset: {status: 'PENDING'}});
            payloads = [{mime_type: 'text/plain', content: 'Une valse lente',
                         sides: {has_input: true}}];
            var first = mount(host);
            var again = mount(host);
            tick();
            return [calls.slice(), shownText(host), host.getAttribute('data-preview-url'),
                    first === again, host.ondblclick || null];
        })()""")
        self.assertEqual(['/common/preview/composer/5/?side=input'], list(out[0]),
                         'one request, and nothing followed while the card waits')
        self.assertEqual('Une valse lente', out[1])
        self.assertEqual('/common/preview/composer/5/?side=input', out[2])
        self.assertTrue(out[3], 'a second mount reuses the viewer')
        self.assertIsNone(out[4], "the card keeps the page's common double-click")

    def test_a_running_card_follows_its_pending_face_then_shows_its_output(self):
        """2026-10-20 (Fabien : « la card doit suivre la face Pendant ») : the input first, then
        THE follower's frames, rendered by THE inline renderer — what the describer alone wrote in
        its card by hand ; when the card is done, its output.
        2026-12-24 : a card IN FLIGHT asks the furthest face it holds (`?side=latest`, the server
        answers its input while no step is done) — the address changed, not what is shown here."""
        v8 = self._follower_v8()
        v8.eval(self.CARD_HOST)
        out = v8.eval("""(function () {
            var card = {dataset: {status: 'RUNNING'}};
            var host = cardHost({'data-card-preview': '/common/preview/describer/5/'}, card);
            payloads = [{mime_type: 'image/png', url: '/m/chat.png', sides: {has_input: true}},
                        text('Un chat noir'), text('Un chat noir dort sur un canapé'),
                        {mime_type: 'text/plain', content: 'Un chat noir dort.', side: 'output'}];
            var viewer = mount(host);
            var first = shownText(host);
            tick();
            var second = shownText(host);
            var during = host.getAttribute('data-preview-url');
            card.dataset.status = 'SUCCESS'; tick(); tick();  // the card is done → its output
            return [first, second, during, shownText(host), calls.slice(), viewer.following()];
        })()""")
        self.assertEqual('Un chat noir', out[0])
        self.assertEqual('Un chat noir dort sur un canapé', out[1])
        self.assertEqual('/common/preview/describer/5/?side=during', out[2])
        self.assertEqual('Un chat noir dort.', out[3])
        self.assertEqual(['/common/preview/describer/5/?side=latest']
                         + ['/common/preview/describer/5/?side=during'] * 2
                         + ['/common/preview/describer/5/?side=output'], list(out[4]))
        self.assertFalse(out[5], 'nothing followed once the card is done')

    def test_a_surface_that_publishes_nothing_keeps_the_input(self):
        """The template does not copy the declaration : the server says whether the face exists
        (`sides.during_capable`, read from `during_preview`) — the enhancer's audio does not. One
        request for it, and the input stays shown until the card is done."""
        v8 = self._follower_v8()
        v8.eval(self.CARD_HOST)
        out = v8.eval("""(function () {
            var host = cardHost({'data-card-preview': '/common/preview/enhancer.audio/4/'},
                                {dataset: {status: 'RUNNING'}});
            payloads = [{mime_type: 'text/plain', content: 'entrée', sides: {has_input: true}},
                        {sides: {during_capable: false, has_during: false}}];
            mount(host);
            tick(); tick();
            return [calls.length, shownText(host)];
        })()""")
        self.assertEqual([2, 'entrée'], list(out))

    def test_a_finished_card_shows_its_output_and_a_relaunch_follows_again(self):
        """A done card shows its OUTPUT ; launched again (`data-status` changes, what every app
        writes), it follows the Pending face, then gets its output back when the run ends."""
        v8 = self._follower_v8()
        v8.eval(self.CARD_HOST)
        out = v8.eval("""(function () {
            var card = {dataset: {status: 'SUCCESS'}};
            var host = cardHost({'data-card-preview': '/common/preview/transcriber/9/'}, card);
            payloads = [{mime_type: 'text/plain', content: 'Bonjour.'}];
            var viewer = mount(host);
            var done = shownText(host);
            card.dataset.status = 'RUNNING';
            payloads = [{mime_type: 'image/png', url: '/m/spectre.png', sides: {has_input: true}},
                        text('Bonjour'), {mime_type: 'text/plain', content: 'Bonjour à tous.'}];
            viewer.refresh();                                 // what the status watcher calls
            var during = shownText(host);
            card.dataset.status = 'SUCCESS'; tick();
            return [done, during, shownText(host), calls.slice()];
        })()""")
        self.assertEqual('Bonjour.', out[0])
        self.assertEqual('Bonjour', out[1])
        self.assertEqual('Bonjour à tous.', out[2])
        self.assertEqual(['/common/preview/transcriber/9/?side=output',
                          '/common/preview/transcriber/9/?side=latest',
                          '/common/preview/transcriber/9/?side=during',
                          '/common/preview/transcriber/9/?side=output'], list(out[3]))

    def test_a_card_face_keeps_its_tabs_and_engraves_a_score(self):
        """2026-11-18 (Fabien : « quand je clique sur l'onglet partition dans la preview de card, je
        perds les onglets, et c'est l'ABC qui s'affiche ») : the excerpt of a card is written into
        ITS element — loaded afterwards, it wrote the whole host and took away the face tabs laid
        out meanwhile ; and a SCORE face is the viewer's « Partition » face, wherever a face shows."""
        inline = self._body('media-preview.js', 'function renderInline')
        self.assertIn("holder.className = 'wama-preview-excerpt';", inline)
        self.assertIn("holder.textContent = c ?", inline)
        self.assertNotIn("host.textContent = c ?", inline, 'the late excerpt wrote the whole host')
        self.assertIn("if (data.score && typeof data.score.abc === 'string') {", inline)
        self.assertIn('host.appendChild(_scoreFace(data));', inline)
        # 2026-12-24 (Fabien : « l'onglet séparation des pistes ne montre rien. Ouvrir, ouvre un
        # json ») : the BRICKS a page puts in the tab of a step (`data.bricks`) are mounted wherever
        # a face shows too — the viewer alone mounted them, the card and the panel showed the FILE
        # of the step (the JSON index of the stems, hence a link). Before any reading of its file.
        self.assertIn('host.appendChild(_bricksFace(data));', inline)
        self.assertLess(inline.index('if (data.bricks) {'), inline.index('const mime ='),
                        'the bricks of the tab come before the file of the step is read')
        self.assertIn('if (data.bricks) return _bricksFace(data);',
                      self._body('media-preview.js', 'function buildPreviewContent'), 'as in the viewer')

    def test_a_card_rendered_again_keeps_its_mounted_preview(self):
        """2026-12-07 (Fabien, lot #1990 du Reader : « la card clignote, l'aperçu de l'entrée se
        rafraîchit en boucle », déjà vu dans une autre app) : the follower of a task asks the card
        again at each turn and REPLACES it ; its new render carries a blank host at the same
        address, which was mounted anew — the preview asked and drawn again at each turn. The
        mounted host of the old card takes the blank one's place, nothing is asked again ; the new
        card's state is played to it only when it changed."""
        v8 = self._follower_v8()
        v8.eval(self.CARD_HOST)
        out = v8.eval("""(function () {
            var addr = {'data-card-preview': '/common/preview/reader/3280/'};
            var oldCard = {dataset: {status: 'PENDING'}};
            var host = cardHost(addr, oldCard);
            host.nodeType = 1;   // an element, as the page's mutations hand it
            payloads = [{mime_type: 'text/plain', content: 'Notes', sides: {has_input: true}}];
            mount(host);
            var asked = calls.length;
            // The card rendered again, same state : a blank host at the same address.
            function render(status) {
                // (the card's preview hosts ; its band of steps holds none here)
                var card = {dataset: {status: status},
                            querySelectorAll: function (sel) {
                                return sel.indexOf('wama-status-dot') >= 0 ? [] : [host]; }};
                var blank = cardHost(addr, card);
                blank.replaceWith = function (kept) {
                    kept.closest = function () { return card; };
                    kept.isConnected = true;
                    swapped.push(kept);
                };
                host.isConnected = false;
                document.querySelectorAll = function () { return [blank]; };
                window.WamaMediaPreview.keepMountedHosts([{removedNodes: [host]}]);
                return blank;
            }
            var swapped = [];
            render('PENDING');
            var same = [calls.length, swapped[0] === host, shownText(host)];
            payloads = [{mime_type: 'text/plain', content: 'Notes', sides: {has_input: true}}];
            render('SUCCESS');   // the new render says the card is done : its preview is played again
            return same.concat([asked, calls.length, swapped.length]);
        })()""")
        out = list(out)
        self.assertEqual(1, out[3])
        self.assertEqual([1, True, 'Notes'], out[:3],
                         'the same card rendered again asks nothing, and keeps the mounted host')
        self.assertEqual([2, 2], out[4:], 'a changed state plays the default face once')

    def test_the_status_watcher_refreshes_the_cards_own_preview_only(self):
        """The page watches `data-status` (old value kept) and refreshes the viewer of the card
        whose state changed — not while it follows the Pending face, and never the preview of a
        batch child for its mother's state."""
        watcher = self._body('media-preview.js', 'function _cardStatusChanged')
        self.assertIn('_cardOf(host) !== card', watcher)
        self.assertIn('if (!viewer.following()) viewer.refresh();', watcher)
        observe = self._body('media-preview.js', 'function _watchCardPreviews')
        # 2026-12-24 : the state dot of a STEP (`data-s`, changed in place by
        # `WamaApp.updateProcessRows`) is watched too — a step that ends advances the preview.
        self.assertIn("attributeOldValue: true, attributeFilter: ['data-status', 'data-s']", observe)
        self.assertIn('m.oldValue !== _cardStatus(m.target)', observe)
        self.assertIn("if (m.oldValue !== m.target.getAttribute('data-s')) _cardStatusChanged(_cardOf(m.target));",
                      observe)
        # 2026-12-09 (revérification) : the download of the card's entry REPLAYS the preview
        # (`_cardShown`), but the viewer's `status()` stays the card's state — a card launched while
        # its URL still downloads is RUNNING, and its Pending face is followed.
        self.assertIn("function _cardStatus(card) { return (card && card.dataset && card.dataset.status) || ''; }",
                      (JS / 'media-preview.js').read_text(encoding='utf-8'))
        self.assertIn('data-ingest-pending', self._body('media-preview.js', 'function _cardShown'))
        self.assertIn('status: function () { return _cardStatus(_cardOf(host)); }',
                      self._body('media-preview.js', 'function mountCardFaces'))
        self.assertIn('host._wamaFacesStatus = _cardShown(', self._body('media-preview.js', 'function mountCardFaces'))
        self.assertIn('const status = _cardShown(card);', watcher)

    def test_a_step_that_ends_advances_the_preview_of_a_card_in_flight(self):
        """2026-12-24 (`ROUTE §10.6` 4.5 : « l'aperçu d'une card se rafraîchit à chaque fin
        d'étape ») : the steps DONE of a card are read from ITS common band ; one more, the card
        still in flight → its preview asks the furthest face it holds, once. The same band again
        asks nothing ; a card that is not in flight is not advanced (its state plays its preview) ;
        and when the state changes at the same time, the state alone plays — one request."""
        v8 = self._follower_v8()
        v8.eval(self.CARD_HOST)
        out = v8.eval("""(function () {
            var P = window.WamaMediaPreview, addr = {'data-card-preview': '/common/preview/transcriber/9/'};
            function cardOf(status) {
                var card = {dataset: {status: status}, done: [], host: null,
                    querySelectorAll: function (sel) {
                        if (sel.indexOf('wama-status-dot') < 0) return [card.host];
                        return card.done.map(function (key) { return {
                            closest: function () { return card; },
                            parentNode: {getAttribute: function () { return key; }}}; }); }};
                card.host = cardHost(addr, card);
                return card;
            }
            var quiet = {sides: {during_capable: false}};
            var card = cardOf('RUNNING');
            payloads = [{mime_type: 'text/plain', content: 'entrée', sides: {has_input: true}}, quiet];
            mount(card.host);
            var before = calls.length;
            card.done = ['transcribe'];
            payloads = [{mime_type: 'text/plain', content: 'Bonjour.', side: 'output'}];
            P.cardStatusChanged(card);
            var advanced = [calls.length - before, calls[calls.length - 1], shownText(card.host)];
            P.cardStatusChanged(card);                       // the same band : nothing asked
            var same = calls.length - before;
            card.done = ['transcribe', 'diarize']; card.dataset.status = 'SUCCESS';
            payloads = [{mime_type: 'text/plain', content: 'Fini.', side: 'output'}];
            P.cardStatusChanged(card);                       // state AND step : the state plays, once
            var ended = [calls.length - before, calls[calls.length - 1]];
            var idle = cardOf('FAILURE');
            payloads = [{mime_type: 'text/plain', content: 'entrée', sides: {has_input: true}}];
            mount(idle.host);
            var mark = calls.length;
            idle.done = ['transcribe'];
            P.cardStatusChanged(idle);
            return [advanced, same, ended, calls.length - mark];
        })()""")
        self.assertEqual([1, '/common/preview/transcriber/9/?side=latest', 'Bonjour.'], list(out[0]))
        self.assertEqual(1, out[1], 'the same steps done ask nothing again')
        self.assertEqual([2, '/common/preview/transcriber/9/?side=output'], list(out[2]))
        self.assertEqual(0, out[3], 'a card that is not in flight is not advanced')
        done = self._body('media-preview.js', 'function _cardStepsDone')
        self.assertIn('if (_cardOf(dot) === card)', done, "a batch child's steps are not its mother's")
        self.assertIn('[data-processes] .wcv3-proc[data-process] > .wama-status-dot[data-s="SUCCESS"]',
                      (JS / 'media-preview.js').read_text(encoding='utf-8'))

    def test_both_consumers_hand_their_host_to_the_follower(self):
        self.assertIn('host: function () { return host; }',
                      self._body('media-preview.js', 'function follow('))
        modal = self._body('media-preview.js', 'function _startModalDuring')
        self.assertIn('host: _modalContainer', modal)
        self.assertNotIn('takeClock', modal, 'the clock is kept by the follower, not copied per consumer')

    def test_the_full_screen_of_an_item_is_the_modal_itself(self):
        expand = self._body('media-preview.js', 'function _expand')
        self.assertIn('_setModalFull(', expand, 'an item keeps its faces in full screen')
        css = (Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / 'common' / 'css'
               / 'media-preview.css').read_text(encoding='utf-8')
        self.assertIn('.modal-dialog.modal-fullscreen .preview-container img', css)


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class FaceViewerTest(SimpleTestCase):
    """THE face viewer of an item in any host (2026-10-28, Fabien : « intégrer la preview dans
    l'échange avec l'assistant pour avoir le rendu preview — entrée/during/comparaison/sortie ») :
    what the side panel did alone for its single host, now mounted by every job line of the
    assistant's exchange too — the default face, the PENDING face followed then the OUTPUT, the face
    tabs, the double-click to the viewer."""

    _follower_v8 = PreviewModalTest._follower_v8
    _body = PreviewModalTest._body

    ELEMENT = """
        function el(tag) {
          var e = {tagName: (tag || 'div').toUpperCase(), children: [], dataset: {}, style: {},
                   attrs: {}, classList: classList(), title: '', isConnected: true,
                   setAttribute: function (k, v) { this.attrs[k] = String(v); },
                   getAttribute: function (k) { return k in this.attrs ? this.attrs[k] : null; },
                   hasAttribute: function (k) { return k in this.attrs; },
                   removeAttribute: function (k) { delete this.attrs[k]; },
                   appendChild: function (c) { this.children.push(c); c.parentNode = this; return c; },
                   insertBefore: function (c) { this.children.unshift(c); c.parentNode = this; return c; },
                   removeChild: function (c) { this.children = this.children.filter(function (k) { return k !== c; });
                                               c.parentNode = null; return c; },
                   addEventListener: function (t, f) { (this.on = this.on || {})[t] = f; },
                   querySelector: function () { return null; },
                   querySelectorAll: function () { return []; },
                   closest: function () { return null; }};
          Object.defineProperty(e, 'firstChild', {get: function () { return e.children[0] || null; }});
          Object.defineProperty(e, 'innerHTML', {get: function () { return e._html || ''; },
                                                 set: function (v) { e._html = v; e.children = []; }});
          return e;
        }
        document.createElement = el;
        function tabs(host) {
          var bar = host.children.filter(function (c) { return c.className && c.className.indexOf('wama-face-tabs') >= 0; })[0];
          return bar ? bar.children.map(function (b) { return b.attrs['data-side']; }) : [];
        }
        function face(side, url, sides) {
          return {side: side, url: url, mime_type: 'image/jpeg', sides: sides};
        }
        var SIDES = {has_input: true, has_output: true, comparable: true, during_capable: true};
    """

    def _v8(self):
        v8 = self._follower_v8()
        v8.eval(self.ELEMENT)
        return v8

    def test_a_running_item_shows_its_input_then_the_pending_face_then_its_output(self):
        v8 = self._v8()
        out = json.loads(v8.eval("""JSON.stringify((function () {
            var status = 'RUNNING', host = el('div');
            var during = Object.assign({}, SIDES, {has_output: false, has_during: true});
            payloads = [face('input', 'in.jpg', during), face('during', 'part.jpg', during)];
            var viewer = window.WamaMediaPreview.faceViewer(host, '/common/preview/imager/4/', {
              compact: true, status: function () { return status; }});
            viewer.refresh();
            var shown = [host.innerHTML.indexOf('part.jpg') >= 0, tabs(host)];
            payloads = [face('output', 'out.jpg', SIDES)];
            status = 'SUCCESS'; tick();                       // the item is done → its output
            return [shown, host.innerHTML.indexOf('out.jpg') >= 0, tabs(host), calls.slice(),
                    typeof host.ondblclick, host.title];
        })())"""))
        self.assertEqual([True, ['input', 'during']], out[0], 'the face being built, with its tabs')
        self.assertTrue(out[1], 'the output once done')
        self.assertEqual(['input', 'compare', 'output'], out[2])
        self.assertEqual(['/common/preview/imager/4/?side=latest', '/common/preview/imager/4/?side=during',
                          '/common/preview/imager/4/?side=output'], list(out[3]))
        self.assertEqual(['function', 'Double-clic : plein écran'], [out[4], out[5]],
                         'a double-click opens the viewer, as in the side panel')

    def test_a_finished_item_opens_on_its_output_and_a_tab_on_its_face(self):
        v8 = self._v8()
        out = json.loads(v8.eval("""JSON.stringify((function () {
            var host = el('div');
            payloads = [face('output', 'out.jpg', SIDES)];
            var viewer = window.WamaMediaPreview.faceViewer(host, '/common/preview/imager/4/', {
              status: function () { return 'SUCCESS'; }});
            viewer.refresh();
            var bar = host.children[0];
            payloads = [face('input', 'in.jpg', SIDES)];
            bar.children[0].on.click();                       // « Entrée »
            return [host.innerHTML.indexOf('in.jpg') >= 0, calls.slice()];
        })())"""))
        self.assertTrue(out[0])
        self.assertEqual(['/common/preview/imager/4/?side=output', '/common/preview/imager/4/?side=input'],
                         list(out[1]))

    def test_a_tab_chosen_while_it_runs_stops_the_live_follow(self):
        """The Pending face is followed live ; choosing another face stops it — the next partial
        would otherwise cover the face the user asked for."""
        v8 = self._v8()
        out = json.loads(v8.eval("""JSON.stringify((function () {
            var host = el('div');
            var during = Object.assign({}, SIDES, {has_output: false, has_during: true});
            payloads = [face('input', 'in.jpg', during), face('during', 'part.jpg', during)];
            window.WamaMediaPreview.faceViewer(host, '/common/preview/imager/4/', {
              status: function () { return 'RUNNING'; }}).refresh();
            var followed = pending !== null;
            payloads = [face('input', 'in.jpg', during)];
            host.children[0].children[0].on.click();          // « Entrée »
            tick();
            return [followed, host.innerHTML.indexOf('in.jpg') >= 0, calls.length];
        })())"""))
        self.assertTrue(out[0], 'the Pending face was followed')
        self.assertEqual([True, 3], out[1:], 'the input stays : no partial asked after the choice')

    def test_a_tab_answers_at_once_and_says_when_its_face_does_not_come(self):
        """2026-12-03 (Fabien : « soit on débloque, soit on affiche l'onglet avec l'information du
        chargement ») : the tab clicked is the active one while it loads ; nothing came → it is said, the
        face before stays — the Pending face that publishes nothing included."""
        v8 = self._v8()
        out = json.loads(v8.eval("""JSON.stringify((function () {
            function state(host) {
              var note = host.children.filter(function (c) { return c.className && c.className.indexOf('wama-face-note') >= 0; })[0];
              return [host.classList.contains('is-face-loading'), note ? note.children[0].textContent : null];
            }
            function open(sides) {
              var host = el('div'); payloads = [face('input', 'in.jpg', sides)];
              window.WamaMediaPreview.faceViewer(host, '/common/preview/imager/4/', {
                status: function () { return 'PENDING'; }}).refresh();
              var bar = host.children[0];
              bar.querySelectorAll = function () { return bar.children; };
              bar.querySelector = function () {
                return bar.children.filter(function (b) { return b.classList.contains('is-busy'); })[0] || null; };
              return host;
            }
            function click(host, side) {
              host.children.forEach(function (bar) { (bar.children || []).forEach(function (b) {
                if (b.attrs && b.attrs['data-side'] === side) b.on.click(); }); });
            }
            var out = [], host = open(SIDES), real = fetch;
            fetch = function (url) { calls.push(url); return {then: function () { return this; }, catch: function () { return this; }}; };
            click(host, 'output'); out.push(state(host));              // asked, not answered yet
            fetch = real;
            host = open(SIDES); payloads = [null]; click(host, 'output'); out.push(state(host));
            return out;
        })())"""))
        self.assertEqual([True, 'Chargement de « Sortie »…'], out[0])
        self.assertEqual([False, '« Sortie » : aperçu indisponible pour le moment.'], out[1])
        v8 = self._v8()
        self.assertEqual([1, 0], list(v8.eval("""(function () {
            var none = 0, ended = 0; payloads = [{sides: {}}];
            window.WamaMediaPreview.followDuring('/p/3/', {isRunning: function () { return true; },
              onNone: function () { none++; }, onEnd: function () { ended++; }});
            return [none, ended];
        })()""")), 'a surface that publishes nothing : told apart from an end')
        self.assertIn('onNone: failed', self._body('media-preview.js', 'function follow('))

    def test_a_step_that_ends_shows_the_furthest_face_unless_one_was_chosen(self):
        """2026-12-24 (`ROUTE §10.6` 4.5) : a step of the item ends, the item is not done →
        `advance()` shows the furthest face it holds (`?side=latest`, the server names it). A face
        CHOSEN by hand stays : its tabs alone are brought up to date (the step done has its own) ;
        the item's state changing (`refresh`) gives the default back."""
        v8 = self._v8()
        out = json.loads(v8.eval("""JSON.stringify((function () {
            var host = el('div');
            function sides(keys) { return {has_input: true, during_capable: false,
                faces: keys.map(function (k) { return {key: k, label: k, icon: 'fa-eye'}; })}; }
            var quiet = {sides: {during_capable: false}};
            payloads = [face('input', 'in.jpg', sides([])), quiet];
            var viewer = window.WamaMediaPreview.faceViewer(host, '/common/preview/anonymizer/4/', {
              compact: true, status: function () { return 'RUNNING'; }});
            viewer.refresh();
            var out = [[host.innerHTML.indexOf('in.jpg') >= 0, viewer.following()]];
            payloads = [face('detect', 'det.jpg', sides(['detect']))];
            viewer.advance();
            out.push([host.innerHTML.indexOf('det.jpg') >= 0, tabs(host), calls[calls.length - 1]]);
            payloads = [face('input', 'in.jpg', sides(['detect']))];
            host.children[0].children[0].on.click();          // « Entrée », chosen by hand
            payloads = [face('track', 'track.jpg', sides(['detect', 'track']))];
            viewer.advance();
            out.push([host.innerHTML.indexOf('in.jpg') >= 0, tabs(host), calls[calls.length - 1],
                      host.children.filter(function (c) { return c.className && c.className.indexOf('wama-face-tabs') >= 0; }).length]);
            payloads = [face('track', 'track.jpg', sides(['detect', 'track'])), quiet];
            viewer.refresh();                                  // the state changed : the default back
            payloads = [face('blur', 'blur.jpg', sides(['detect', 'track']))];
            viewer.advance();
            out.push(host.innerHTML.indexOf('blur.jpg') >= 0);
            return out;
        })())"""))
        self.assertEqual([True, False], out[0], 'nothing published : the face asked stays, not followed')
        self.assertEqual([True, ['input', 'detect'], '/common/preview/anonymizer/4/?side=latest'], out[1])
        self.assertEqual([True, ['input', 'detect', 'track'],
                          '/common/preview/anonymizer/4/?side=latest', 1], out[2],
                         'the chosen face stays ; one tab bar, with the step that ended')
        self.assertTrue(out[3], 'after a change of state the next step shows again')

    def test_a_step_that_ends_leaves_the_pending_face_followed(self):
        """2026-12-25 (Fabien : « as-tu relu le fonctionnement de la card et de la during preview ? ») —
        the item FOLLOWS its Pending face and one of its steps ends : the face of that step shows,
        the follow goes on, the NEXT partial takes the host back (the live preview of the step that
        now runs), the same partial asked again changes nothing, and the end gives the Output."""
        v8 = self._v8()
        out = json.loads(v8.eval("""JSON.stringify((function () {
            var status = 'RUNNING', host = el('div');
            function sides(keys, during) { return {has_input: true, during_capable: true, has_during: during,
                faces: keys.map(function (k) { return {key: k, label: k, icon: 'fa-eye'}; })}; }
            payloads = [face('input', 'in.jpg', sides([], true)), face('during', 'part1.jpg', sides([], true))];
            var viewer = window.WamaMediaPreview.faceViewer(host, '/common/preview/anonymizer/4/', {
              compact: true, status: function () { return status; }});
            viewer.refresh();
            var out = [[host.innerHTML.indexOf('part1.jpg') >= 0, viewer.following()]];
            payloads = [face('detect', 'det.jpg', sides(['detect'], false))];
            viewer.advance();                                  // « detect » ends, « blur » not started
            out.push([host.innerHTML.indexOf('det.jpg') >= 0, viewer.following(), tabs(host)]);
            payloads = [{sides: sides(['detect'], false)}];
            tick();                                            // nothing published between two steps
            out.push([host.innerHTML.indexOf('det.jpg') >= 0, viewer.following()]);
            payloads = [face('during', 'part2.jpg', sides(['detect'], true))];
            tick();                                            // « blur » publishes : the live face is back
            out.push([host.innerHTML.indexOf('part2.jpg') >= 0, viewer.following(), tabs(host)]);
            var before = host.innerHTML;
            payloads = [face('during', 'part2.jpg', sides(['detect'], true))];
            tick();                                            // the same partial : nothing is rebuilt
            out.push(host.innerHTML === before);
            payloads = [face('output', 'out.jpg', sides(['detect'], false))];
            status = 'SUCCESS'; tick();
            out.push([host.innerHTML.indexOf('out.jpg') >= 0, viewer.following()]);
            return out;
        })())"""))
        self.assertEqual([True, True], out[0], 'the partial of the running step, followed')
        self.assertEqual([True, True, ['input', 'detect']], out[1],
                         'the step that ended shows, and the Pending face is still followed')
        self.assertEqual([True, True], out[2], 'between two steps the step done stays, the follow too')
        self.assertEqual([True, True, ['input', 'detect', 'during']], out[3],
                         'the next partial takes the host back')
        self.assertTrue(out[4], 'an unchanged partial rebuilds nothing')
        self.assertEqual([True, False], out[5], 'done : the Output, nothing followed any more')

    def test_a_host_gone_from_the_page_follows_nothing(self):
        """The assistant's thread cleared : its job lines leave the page — their follow ends."""
        v8 = self._v8()
        out = json.loads(v8.eval("""JSON.stringify((function () {
            var host = el('div');
            var during = Object.assign({}, SIDES, {has_output: false, has_during: true});
            payloads = [face('input', 'in.jpg', during), face('during', 'part.jpg', during)];
            window.WamaMediaPreview.faceViewer(host, '/common/preview/imager/4/', {
              status: function () { return 'RUNNING'; }}).refresh();
            host.isConnected = false;
            payloads = [face('output', 'out.jpg', SIDES)];
            tick(); tick();
            return calls.slice();
        })())"""))
        self.assertEqual(['/common/preview/imager/4/?side=latest', '/common/preview/imager/4/?side=during'],
                         list(out), 'no request once its host has left the page')


class GearValuesReadsTheCardsGearTest(SimpleTestCase):
    """`WamaInspector.gearValues` — the ONE reader of a card's settings (right panel and modal).
    2026-10-21, transcriber #2522: while RUNNING the card's ⚙ was missing, and the first
    `.settings-btn` of the card was the ⚙ of a PROCESS row (`_card_processes.html`, `data-process`)
    — it carries no setting: the panel received {} and kept showing other settings."""

    CARD = """
      function gear(data) { return {dataset: data}; }
      var processGear = gear({id: '7', process: 'transcribe', only: 'backend'});
      var cardGear = gear({id: '7', backend: 'albert:whisper-large-v3', levelSpeech: 'true'});
      function card(gears) {
        return {dataset: {}, querySelectorAll: function () { return gears; },
                querySelector: function () { return gears[0] || null; }};
      }"""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval((JS / 'wama-inspector.js').read_text(encoding='utf-8'))
        self.v8.eval(self.CARD)

    def _read(self, gears):
        return json.loads(self.v8.eval(
            f"JSON.stringify(window.WamaInspector.gearValues(card({gears}), ['backend', 'level_speech']))"))

    def test_the_process_gear_before_the_cards_gear_is_skipped(self):
        self.assertEqual({'backend': 'albert:whisper-large-v3', 'level_speech': 'true'},
                         self._read('[processGear, cardGear]'))

    def test_a_process_gear_alone_gives_nothing_rather_than_its_scope(self):
        self.assertEqual({}, self._read('[processGear]'))


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class TheSliderSaysWhatItSetsTest(SimpleTestCase):
    """2026-11-25, Fabien : « l'utilisateur est toujours informé des réglages posés
    automatiquement ». Under a slider that WRITES settings (`Param.effect_source`), the note says
    each one by the schema's label and choice label ; a field that differs is said « retouché » —
    the note never contradicts the form. The server side : `converter.tests.TheSliderAppliesAtBirthTest`."""

    SCHEMA = [
        {'name': 'quality', 'label': "Qualité d'encodage", 'type': 'range'},
        {'name': 'encoder_preset', 'label': "Vitesse d'encodage", 'type': 'select',
         'choices': [['medium', 'Moyenne'], ['slow', 'Lente']]},
    ]

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval(FAKE_BINDING)
        self.v8.eval((JS / 'wama-params.js').read_text(encoding='utf-8'))

    def _text(self, effect, current=None):
        return self.v8.eval(f"window.WamaParams.effectText({json.dumps(effect)}, "
                            f"{json.dumps(self.SCHEMA)}, {json.dumps(current)})")

    def test_each_setting_is_said_by_its_label_and_its_choice(self):
        self.assertEqual("Ce réglage pose Qualité d'encodage : 90 · Vitesse d'encodage : Lente "
                         "— à retoucher dans « Avancé ».",
                         self._text({'quality': 90, 'encoder_preset': 'slow'},
                                    {'quality': '90', 'encoder_preset': 'slow'}))

    def test_a_field_set_by_hand_is_said_retouched(self):
        self.assertIn("Vitesse d'encodage : Lente (retouché : Moyenne)",
                      self._text({'encoder_preset': 'slow'}, {'encoder_preset': 'medium'}))

    def test_without_its_fields_on_the_surface_nothing_is_offered_to_retouch(self):
        # La modale rapide du gestionnaire : le curseur seul, pas l'« Avancé ».
        self.assertEqual("Ce réglage pose Qualité d'encodage : 98.", self._text({'quality': 98}, {}))
        self.assertEqual('', self._text({}, {}), 'a nature without a quality knob says nothing')
