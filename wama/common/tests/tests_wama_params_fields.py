"""Trois pièces de `WamaParams` ajoutées par R1 (ROUTE §10.6 point 3.3bis, 2026-10-12), exercées
dans V8 sur le fichier lui-même :
  • l'UNITÉ d'un champ nombre se lit à côté de la valeur, et un décimal n'a pas de grille ;
  • `media_picker` — désigner un média de la médiathèque — est un renderer COMMUN : il n'existait
    que dans l'inspecteur du Studio, écrit à la main ;
  • GESTE ou REMPLISSAGE : un choix fait dans la fenêtre de la médiathèque est une décision
    (`isGesture`), la recharge des options d'un select n'en est pas une.

Même patron que `tests_wama_params_options` : V8 embarqué (`py_mini_racer`), DOM simulé.
⚠ `py_mini_racer` n'est installé que dans venv_win : ces tests SKIPPENT sous venv_linux.
⚠ Identifiants en anglais, noms de tests compris ; commentaires et docstrings en français.
"""
import json
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

JS = Path(settings.BASE_DIR) / 'wama/common/static/common/js/wama-params.js'

DOM = """
var window = this; var global = this; var listeners = {};
function CustomEvent(t) { this.type = t; } function Event(t) { this.type = t; }
var field = { value: 'users/1/old.csv', events: [],
              dispatchEvent: function (e) { this.events.push(e); } };
var nameSpan = { textContent: 'old.csv' };
var button = { getAttribute: function () { return 'wp-item-asset_path'; },
               querySelector: function () { return nameSpan; } };
var document = { getElementById: function (id) { return id === 'wp-item-asset_path' ? field : null; },
                 querySelectorAll: function () { return []; },
                 addEventListener: function (t, f) { (listeners[t] = listeners[t] || []).push(f); } };
var MediaPicker = { open: function (o) { MediaPicker.opened = o; } };
function click(target) { (listeners.click || []).forEach(function (f) { f({ target: target }); }); }
function box() { return { innerHTML: '', querySelectorAll: function () { return []; },
                          querySelector: function () { return null; }, addEventListener: function () {} }; }
"""


class WamaParamsFieldsTest(SimpleTestCase):

    def setUp(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')
        self.ctx = MiniRacer()
        self.ctx.eval(DOM)
        self.ctx.eval(JS.read_text(encoding='utf-8'))

    def _render(self, param, values=None, context='item'):
        return self.ctx.eval(
            "(function(){ var b = box(); WamaParams.render(b, [%s], { context: '%s', values: %s });"
            " return b.innerHTML; })()" % (json.dumps(param), context, json.dumps(values or {})))

    def test_a_number_shows_its_unit_and_a_decimal_has_no_grid(self):
        html = self._render({'name': 'radius_m', 'type': 'number', 'min': 5, 'max': 100,
                             'step': 'any', 'unit': 'm'})
        self.assertIn('step="any"', html)
        self.assertIn('<span class="input-group-text">m</span>', html)

    def test_a_number_without_unit_is_unchanged(self):
        """Contre-épreuve : les 12 champs nombre des apps (aucun ne déclare d'unité) gardent leur
        rendu d'avant."""
        html = self._render({'name': 'resize_w', 'type': 'number', 'min': 0})
        self.assertNotIn('input-group', html)
        self.assertIn('<input type="number"', html)
        self.assertNotIn('step=', html)

    def test_a_numeric_mapping_has_one_slider_per_found_class_and_keeps_own_values_only(self):
        """2026-11-25 (a blur threshold per class, next to « Ce qu'on floute ») : one slider per
        CHOICE read on the card's output and per key of the value ; a class with its own value is
        marked so, the others follow the common setting ; the posted value holds the own ones."""
        param = {'name': 'blur_class_thresholds', 'type': 'mapping', 'numeric_values': True,
                 'min': 0.1, 'max': 1, 'step': 0.05, 'default_field': 'detection_threshold',
                 'choices': [['face', 'face'], ['license plate', 'license plate']]}
        html = self._render(param, {'blur_class_thresholds': {'face': 0.4, 'logo': 0.3}})
        self.assertEqual(3, html.count('type="range"'), 'two found classes and one kept key')
        self.assertIn('data-mapping-row="face" data-own="1"', html)
        self.assertIn('data-mapping-row="license plate" data-own="0"', html)
        self.assertIn('data-default-field="detection_threshold"', html)
        self.assertIn('min="0.1" max="1" step="0.05"', html)
        self.assertIn(json.dumps({'face': 0.4, 'logo': 0.3}, separators=(',', ':')).replace('"', '&quot;'),
                      html, 'the hidden field posts the own values')

    def test_a_measured_key_default_shows_before_the_common_setting(self):
        """2026-11-26 : the MEASURED threshold of a class (`key_defaults`) is what its slider shows
        while the card has no value of its own ; ↺ comes back to it ; it is never posted."""
        param = {'name': 'blur_class_thresholds', 'type': 'mapping', 'numeric_values': True,
                 'min': 0.05, 'max': 1, 'step': 0.05, 'default_field': 'detection_threshold',
                 'key_defaults': {'face': 0.15},
                 'choices': [['face', 'face'], ['license plate', 'license plate']]}
        html = self._render(param, {'blur_class_thresholds': {}})
        self.assertIn('data-mapping-row="face" data-own="0" data-key-default="0.15"', html)
        self.assertIn('value="0.15"', html)
        self.assertIn('title="Revenir au seuil mesuré"', html)
        self.assertIn('data-mapping-row="license plate" data-own="0">', html,
                      'a class without a measure follows the common setting')
        self.assertIn('value="{}"', html, 'nothing own, nothing posted')

    def test_a_text_mapping_keeps_its_text_rows(self):
        """Counter-proof : a mapping without `numeric_values` (the transcriber's speakers) is
        unchanged — text inputs, no slider."""
        html = self._render({'name': 'speaker_map', 'type': 'mapping'},
                            {'speaker_map': {'SPEAKER_00': 'Ana'}})
        self.assertIn('type="text"', html)
        self.assertNotIn('type="range"', html)

    # ── `interval` : une plage entre deux bornes, et l'inversion d'un geste (2026-11-28) ──────

    SPAN = {'name': 'blur_depth_span', 'type': 'interval', 'label': 'Profondeur floutée',
            'min': 0, 'max': 100, 'step': 1, 'unit': '%', 'invertible': True,
            'min_label': 'Le plus proche', 'max_label': 'Le plus lointain'}

    def test_an_interval_has_two_handles_its_marks_and_carries_its_bounds(self):
        """2026-11-28 (step 4, « a slider with two handles ») : a COMMON type — two range inputs on
        the declared bounds, the value as the JSON of a hidden field, the choices read on the
        card's output drawn as marks under the track."""
        html = self._render(dict(self.SPAN, choices=[[0, 0], [34, 34], [100, 100]]),
                            {'blur_depth_span': {'low': 20, 'high': 60}})
        self.assertEqual(2, html.count('type="range"'))
        self.assertIn('class="wama-interval-low" min="0" max="100" step="1" value="20"', html)
        self.assertIn('class="wama-interval-high" min="0" max="100" step="1" value="60"', html)
        self.assertEqual(3, html.count('<i style="left:'), 'one mark per object position')
        self.assertIn('left:34.00%', html)
        self.assertIn('20 – 60 %', html)
        self.assertIn('Le plus proche', html)
        self.assertIn('wama-interval-outside', html, 'invertible : « hors de la plage »')
        self.assertIn(json.dumps({'low': 20, 'high': 60}, separators=(',', ':')).replace('"', '&quot;'),
                      html, 'the hidden field posts the bounds')
        outside = self._render(self.SPAN, {'blur_depth_span': {'low': 20, 'high': 60, 'outside': True}})
        self.assertIn('class="wama-interval is-outside"', outside)
        self.assertIn('hors de 20 – 60 %', outside)

    def test_an_interval_without_a_value_spans_everything_and_one_not_invertible_has_no_box(self):
        plain = dict(self.SPAN, invertible=False)
        html = self._render(plain)
        self.assertIn('class="wama-interval-low" min="0" max="100" step="1" value="0"', html)
        self.assertIn('class="wama-interval-high" min="0" max="100" step="1" value="100"', html)
        self.assertNotIn('wama-interval-outside', html)
        self.assertNotIn('is-outside', self._render(plain, {'blur_depth_span': {'outside': True}}),
                         'a setting that is not invertible never shows an inverted span')

    def test_an_interval_fed_by_the_output_says_so_when_nothing_is_found(self):
        """Its marks come from the card's output (`options_from`) : without any, the slider would
        bound nothing — the field says why, and KEEPS its value."""
        param = dict(self.SPAN, options_from={'port': 'detections', 'property': 'depth_meters'},
                     empty_label='La qualification dira où sont les objets.')
        html = self._render(param, {'blur_depth_span': {'low': 20, 'high': 60}})
        self.assertNotIn('type="range"', html)
        self.assertIn('La qualification dira où sont les objets.', html)
        self.assertIn('&quot;low&quot;:20', html, 'the value is kept')

    FAKES = """
    function fakeInput(value, cls) {
      return { value: String(value), min: '0', max: '100', checked: false, disabled: false,
               style: {}, cls: cls, getAttribute: function (n) { return this[n]; } };
    }
    function fakeBox(parts, attrs) {
      return { handlers: {}, classes: {}, events: [],
               getAttribute: function (n) { return attrs[n] == null ? null : attrs[n]; },
               querySelector: function (s) { return parts[s] || null; },
               querySelectorAll: function (s) { return parts[s] || []; },
               addEventListener: function (t, f) { this.handlers[t] = f; },
               dispatchEvent: function (e) { this.events.push(e); if (this.handlers[e.type]) this.handlers[e.type](e); },
               classList: { toggle: function () {} } };
    }
    function containerOf(selector, element) {
      return { innerHTML: '', querySelector: function () { return null; }, addEventListener: function () {},
               querySelectorAll: function (s) { return s === selector ? [element] : []; } };
    }
    var hiddenField = { value: '' };
    document.getElementById = function (id) { return id === 'hidden-id' ? hiddenField : null; };
    """

    def test_the_two_handles_never_cross_and_the_whole_range_posts_nothing(self):
        self.ctx.eval(self.FAKES)
        self.ctx.eval("""
        var low = fakeInput(20), high = fakeInput(60), out = fakeInput(0);
        var ibox = fakeBox({ '.wama-interval-low': low, '.wama-interval-high': high,
                             '.wama-interval-fill': { style: {} }, '.wama-interval-val': { textContent: '' },
                             '.wama-interval-outside': out },
                           { 'data-interval-for': 'hidden-id', 'data-unit': '%' });
        WamaParams.render(containerOf('[data-interval-for]', ibox), [], { context: 'item' });
        """)
        moved = "(function(){ %s; ibox.handlers.input({ target: %s }); return hiddenField.value; })()"
        self.assertEqual({'low': 30, 'high': 60},
                         json.loads(self.ctx.eval(moved % ("low.value = '30'", 'low'))))
        self.assertEqual({'low': 60, 'high': 60},
                         json.loads(self.ctx.eval(moved % ("low.value = '80'", 'low'))),
                         'the moved handle stops at the other one')
        self.assertEqual('60', self.ctx.eval('String(low.value)'))
        self.assertEqual({'low': 60, 'high': 60, 'outside': True},
                         json.loads(self.ctx.eval(moved % ('out.checked = true', 'out'))))
        self.ctx.eval("out.checked = false; low.value = '0';")
        self.assertEqual({}, json.loads(self.ctx.eval(moved % ("high.value = '100'", 'high'))),
                         'the whole range, not inverted : no bound at all')

    def test_a_span_judged_on_an_image_takes_the_time_of_the_image_shown(self):
        """`Param.on_image` (2026-12-05, the zone of the anonymizer) : set where an image is SHOWN
        (`imageTime`, the page's axis), the value takes that time — the mark of an event of the axis ;
        set where none is (a card's ⚙), it keeps the time it had ; the whole range has no image."""
        html = self._render(dict(self.SPAN, on_image=True), {'blur_depth_span': {'low': 20, 'high': 60, 'time': 4}})
        self.assertIn('data-on-image="1"', html)
        self.assertIn('Jugée sur l’image à 4 s', html)
        self.assertIn('Jugée sur la première image de chaque objet', self._render(
            dict(self.SPAN, on_image=True), {'blur_depth_span': {'low': 20, 'high': 60}}))
        self.assertNotIn('wama-interval-image', self._render(self.SPAN), 'counter-proof : no image to judge on')
        self.ctx.eval(self.FAKES)
        self.ctx.eval("""
        var shown = 12.3456;
        function boxFor(onImage) {
          hiddenField.value = '{"low":20,"high":60,"time":4}';
          var parts = { low: fakeInput(20), high: fakeInput(60), image: { textContent: '' } };
          var attrs = { 'data-interval-for': 'hidden-id', 'data-unit': '%' };
          if (onImage) attrs['data-on-image'] = '1';
          var b = fakeBox({ '.wama-interval-low': parts.low, '.wama-interval-high': parts.high,
                            '.wama-interval-fill': { style: {} }, '.wama-interval-val': { textContent: '' },
                            '.wama-interval-image': parts.image }, attrs);
          b.parts = parts;
          return b;
        }
        function moveOn(b, clock) {
          WamaParams.render(containerOf('[data-interval-for]', b), [], { context: 'surface', imageTime: clock });
          b.parts.low.value = '30'; b.handlers.input({ target: b.parts.low });
          return hiddenField.value;
        }
        """)
        self.assertEqual({'low': 30, 'high': 60, 'time': 12.346},
                         json.loads(self.ctx.eval('moveOn(boxFor(true), function () { return shown; })')))
        self.assertEqual({'low': 30, 'high': 60, 'time': 4},
                         json.loads(self.ctx.eval('moveOn(boxFor(true), function () { return null; })')),
                         'no image shown : the time it had stays')
        self.assertEqual({'low': 30, 'high': 60, 'time': 4},
                         json.loads(self.ctx.eval('moveOn(boxFor(true), null)')), "a card's ⚙ : no clock at all")
        self.assertEqual({'low': 30, 'high': 60},
                         json.loads(self.ctx.eval('moveOn(boxFor(false), function () { return shown; })')),
                         'counter-proof : a span that is not judged on an image takes no time')
        # The width AND the height of one zone : the image where the zone was set last is theirs both.
        both = json.loads(self.ctx.eval("""(function () {
          var fields = { 'w-id': { value: '{"low":20,"high":60,"time":4}' }, 'h-id': { value: '{"low":10,"high":50,"time":4}' } };
          document.getElementById = function (id) { return fields[id] || null; };
          function box(id) {
            var parts = { low: fakeInput(20), high: fakeInput(60), image: { textContent: '' } };
            var b = fakeBox({ '.wama-interval-low': parts.low, '.wama-interval-high': parts.high,
                              '.wama-interval-fill': { style: {} }, '.wama-interval-val': { textContent: '' },
                              '.wama-interval-image': parts.image },
                            { 'data-interval-for': id, 'data-unit': '%', 'data-on-image': '1' });
            b.parts = parts; return b;
          }
          var w = box('w-id'), h = box('h-id');
          var container = { innerHTML: '', querySelector: function () { return null; }, addEventListener: function () {},
                            querySelectorAll: function (s) { return s === '[data-interval-for]' ? [w, h] : []; } };
          WamaParams.render(container, [], { context: 'surface', imageTime: function () { return 30; } });
          h.parts.low.value = '30'; h.handlers.input({ target: h.parts.low });
          return JSON.stringify([JSON.parse(fields['w-id'].value).time, JSON.parse(fields['h-id'].value).time, w.parts.image.textContent]);
        })()"""))
        self.assertEqual([30, 30, 'Jugée sur l’image à 30 s'], both)

    def test_a_zone_drawn_on_the_image_is_placed_like_a_handle_moved_by_hand(self):
        """`WamaParams.placeInterval` (2026-12-06 : the zone traced on the edit page) : the bounds put
        in order, the event a moved handle sends — so the value is written with the image shown and
        the form saves itself ; « Inverser » unchecked when asked (a traced rectangle IS the span
        kept) ; a form without that span says so."""
        self.ctx.eval(self.FAKES)
        out = json.loads(self.ctx.eval("""(function () {
          hiddenField.value = '{"low":20,"high":60,"outside":true,"time":4}';
          hiddenField.id = 'hidden-id';
          var parts = { low: fakeInput(20), high: fakeInput(60), out: fakeInput(0), image: { textContent: '' } };
          parts.out.checked = true;
          var b = fakeBox({ '.wama-interval-low': parts.low, '.wama-interval-high': parts.high,
                            '.wama-interval-fill': { style: {} }, '.wama-interval-val': { textContent: '' },
                            '.wama-interval-outside': parts.out, '.wama-interval-image': parts.image },
                          { 'data-interval-for': 'hidden-id', 'data-unit': '%', 'data-on-image': '1' });
          parts.high.dispatchEvent = function (e) { b.dispatchEvent(e); };   // the event bubbles to the box
          var form = { innerHTML: '', addEventListener: function () {},
                       querySelectorAll: function (s) { return s === '[data-interval-for]' ? [b] : []; },
                       querySelector: function (s) {
                         if (s === '[name="zone"],[data-param="zone"]') return hiddenField;
                         return s === '[data-interval-for="hidden-id"]' ? b : null; } };
          WamaParams.render(form, [], { context: 'surface', imageTime: function () { return 7.5; } });
          var placed = WamaParams.placeInterval(form, 'zone', 70, 30, false);
          var missing = WamaParams.placeInterval(form, 'other', 10, 20, false);
          return JSON.stringify({ placed: placed, missing: missing, value: JSON.parse(hiddenField.value),
                                  events: b.events.map(function (e) { return e.type; }) });
        })()"""))
        self.assertEqual({'low': 30, 'high': 70, 'time': 7.5}, out['value'],
                         'the bounds in order, inverted no more, judged on the image shown')
        self.assertEqual(['input', 'change', 'wama:user-edit'], out['events'], 'what a moved handle sends : the form saves itself')
        self.assertEqual([True, False], [out['placed'], out['missing']])

    # ── La BOÎTE des axes de l'image (2026-12-07, `ROADMAP §17bis`) ───────────────────────────────
    def test_the_box_of_the_image_axes_shows_the_kept_volume_and_its_objects(self):
        """`WamaParams.placeBoxSvg` : one volume per kept part (an inverted span gives two), the objects
        kept when each of their axes is — an object of unknown depth is never dropped, as at the blur ;
        without depth, a flat rectangle where the depth of a point counts for nothing."""
        deep = self.ctx.eval("""WamaParams.placeBoxSvg({x: [[0, 0.2], [0.6, 1]], y: [[0, 1]], z: [[0, 0.5]],
            points: [[0.1, 0.5, 0.2], [0.4, 0.5, 0.2], [0.9, 0.5, 0.9], [0.9, 0.5, null]]})""")
        self.assertIn('data-inside="2" data-total="4"', deep)
        self.assertEqual(2, deep.count('class="wama-place-box-volume"'), 'an inverted width : two volumes')
        self.assertIn('>Profondeur</text>', deep)
        flat = self.ctx.eval("""WamaParams.placeBoxSvg({x: [[0, 0.5]], y: [[0, 1]], z: null,
            points: [[0.1, 0.5, 0.9], [0.9, 0.5, 0.1]]})""")
        self.assertIn('data-inside="1" data-total="2"', flat)
        self.assertNotIn('Profondeur', flat, 'counter-proof : no depth, no receding edge')
        html = self._render({'name': 'across', 'type': 'interval', 'min': 0, 'max': 100, 'image_axis': 'x',
                             'places': [[25.0, 70.0, None]]})
        self.assertIn('data-image-axis="x"', html)
        self.assertIn('data-places="[[25,70,null]]"', html, 'the objects travel with the slider that carries them')

    def test_the_box_sits_above_the_first_axis_and_follows_the_handles(self):
        """The box is posed before the FIRST slider of an axis and redrawn at each move of a handle —
        the depth read on its own (logarithmic) track ; without objects to place, no box."""
        self.ctx.eval((JS.parent / 'wama-preview-overlay.js').read_text(encoding='utf-8'))
        out = json.loads(self.ctx.eval("""(function () {
          function slider(v, max) { return { value: String(v), min: '0', max: String(max), step: '1' }; }
          var inserted = [], parent = { insertBefore: function (el, before) { inserted.push([el, before]); } };
          function row(order) { return { order: order, parentNode: parent,
            compareDocumentPosition: function (o) { return o.order > order ? 4 : 2; } }; }
          function axis(attrs, low, high, outside, at) {
            var parts = { '.wama-interval-low': low, '.wama-interval-high': high, '.wama-interval-outside': outside };
            return { getAttribute: function (k) { return attrs[k] === undefined ? null : attrs[k]; },
                     hasAttribute: function (k) { return attrs[k] !== undefined; },
                     querySelector: function (s) { return parts[s] || null; }, closest: function () { return at; } };
          }
          document.createElement = function () { return { className: '', innerHTML: '' }; };
          var xh = slider(60, 100), xo = { checked: false };
          var x = axis({ 'data-image-axis': 'x',
                         'data-places': JSON.stringify([[30, 50, 2], [80, 50, 2], [30, 50, 40], [30, 50, null]]) },
                       slider(20, 100), xh, xo, row(2));
          var y = axis({ 'data-image-axis': 'y' }, slider(0, 100), slider(100, 100), null, row(3));
          var zRow = row(1);
          var z = axis({ 'data-image-axis': 'z', 'data-scale': 'log', 'data-min': '0.5', 'data-max': '100' },
                       slider(0, 1000), slider(565, 1000), null, zRow);     // 0,5 → 10 m
          var axes = [z, x, y], heard = {};
          var form = { innerHTML: '', querySelector: function () { return null; },
                       addEventListener: function (t, f) { (heard[t] = heard[t] || []).push(f); },
                       querySelectorAll: function (s) { return s === '[data-image-axis]' ? axes : []; } };
          WamaParams.render(form, [], { context: 'surface' });
          var holder = inserted[0][0], seen = [inserted[0][1] === zRow];
          function count() { return /data-inside="([0-9]+)" data-total="([0-9]+)"/.exec(holder.innerHTML).slice(1).join('/'); }
          seen.push(count());
          xh.value = '90'; heard.input.forEach(function (f) { f({}); });
          seen.push(count());
          xo.checked = true; heard.change.forEach(function (f) { f({}); });
          seen.push(count());
          axes = [x, y];
          WamaParams.render(form, [], { context: 'surface' });
          seen.push(inserted[1][0].innerHTML.indexOf('Profondeur') < 0);
          x.getAttribute = function (k) { return k === 'data-image-axis' ? 'x' : null; };
          x.hasAttribute = function () { return false; };
          WamaParams.render(form, [], { context: 'surface' });
          seen.push(inserted.length);
          return JSON.stringify(seen);
        })()"""))
        self.assertEqual([True, '2/4', '3/4', '0/4', True, 2], out,
                         'above the depth slider (first in the form) ; 20–60 % then 20–90 % of the width, then '
                         'outside it ; without depth slider, flat ; without objects, no box')

    # ── …en MÈTRES : piste logarithmique et bouts ouverts (2026-12-01, la profondeur) ──────────

    METRES = {'name': 'blur_depth_span', 'type': 'interval', 'label': 'Profondeur floutée',
              'min': 0.5, 'max': 100, 'step': 'any', 'unit': 'm', 'scale': 'log', 'open_ends': True,
              'invertible': True, 'min_label': '0 m', 'max_label': '∞'}

    def test_a_logarithmic_interval_carries_positions_and_says_its_open_ends(self):
        """Fabien (« de 10 à 20 m, on prend de 0 à 10 et de 20 m à l'infini ») : the handles carry a
        POSITION on a logarithmic track (0,5 to 2 m takes the room of 25 to 100 m), the box its real
        bounds ; a handle at an end leaves that side open, and the label says it."""
        html = self._render(dict(self.METRES, choices=[[2, 2], [10, 10], [30, 30]]),
                            {'blur_depth_span': {'low': 10, 'high': 20}})
        self.assertIn('data-scale="log" data-min="0.5" data-max="100" data-open-ends="1"', html)
        self.assertIn('class="wama-interval-low" min="0" max="1000" step="1" value="565"', html)
        self.assertIn('class="wama-interval-high" min="0" max="1000" step="1" value="696"', html)
        self.assertIn('left:26.20%', html, 'the 2 m object, on the logarithmic track')
        self.assertIn('10 – 20 m', html)
        said = lambda value: self._render(self.METRES, {'blur_depth_span': value})  # noqa: E731
        self.assertIn('hors de 10 – 20 m', said({'low': 10, 'high': 20, 'outside': True}))
        self.assertIn('jusqu’à 20 m', said({'low': 0.5, 'high': 20}))
        self.assertIn('dès 10 m', said({'low': 10, 'high': 100}))
        self.assertIn('en deçà de 10 m', said({'low': 10, 'high': 100, 'outside': True}))
        self.assertNotIn('data-scale', self._render(self.SPAN), 'counter-proof : linear, as before')

    def test_a_logarithmic_handle_posts_a_rounded_distance_and_both_ends_post_nothing(self):
        self.ctx.eval(self.FAKES)
        self.ctx.eval("""
        var low = fakeInput(0), high = fakeInput(1000), out = fakeInput(0), said = { textContent: '' };
        low.max = '1000'; high.max = '1000';
        var ibox = fakeBox({ '.wama-interval-low': low, '.wama-interval-high': high,
                             '.wama-interval-fill': { style: {} }, '.wama-interval-val': said,
                             '.wama-interval-outside': out },
                           { 'data-interval-for': 'hidden-id', 'data-unit': 'm', 'data-scale': 'log',
                             'data-min': '0.5', 'data-max': '100', 'data-open-ends': '1' });
        WamaParams.render(containerOf('[data-interval-for]', ibox), [], { context: 'item' });
        """)
        moved = "(function(){ %s; ibox.handlers.input({ target: %s }); return hiddenField.value; })()"
        self.assertEqual({'low': 10, 'high': 100},
                         json.loads(self.ctx.eval(moved % ("low.value = '565'", 'low'))),
                         'two significant digits, as the server shows a distance')
        self.assertEqual('dès 10 m', self.ctx.eval('said.textContent'))
        self.assertEqual({'low': 10, 'high': 20, 'outside': True},
                         json.loads(self.ctx.eval(moved % ("high.value = '696'; out.checked = true", 'high'))))
        self.assertEqual('hors de 10 – 20 m', self.ctx.eval('said.textContent'))
        self.ctx.eval("out.checked = false; high.value = '1000';")
        self.assertEqual({}, json.loads(self.ctx.eval(moved % ("low.value = '0'", 'low'))),
                         'both ends open, not inverted : no bound at all')

    def test_a_setting_with_variants_writes_its_unit_and_never_reads_another(self):
        """2026-12-01 (decision (a) : the unit follows the model) — the variant served for the card
        says its unit ; the value carries it ; a value in ANOTHER unit is not drawn as if it were
        this one (metres taken for positions), it stays posted."""
        relative = dict(self.SPAN, variants={'%': {'unit': '%'}})
        html = self._render(relative, {'blur_depth_span': {'low': 20, 'high': 60, 'unit': '%'}})
        self.assertIn('data-value-unit="%"', html)
        self.assertIn('class="wama-interval-low" min="0" max="100" step="1" value="20"', html)
        other = self._render(relative, {'blur_depth_span': {'low': 2, 'high': 9, 'unit': 'm'}})
        self.assertIn('class="wama-interval-low" min="0" max="100" step="1" value="0"', other)
        self.assertIn('&quot;unit&quot;:&quot;m&quot;', other, 'the value in metres is kept')
        served = dict(relative, base_unit='m')
        unitless = self._render(served, {'blur_depth_span': {'low': 2, 'high': 9}})
        self.assertIn('class="wama-interval-low" min="0" max="100" step="1" value="0"', unitless,
                      'a value without a unit is in the DECLARATION\'s unit (metres), as the server '
                      'reads it — never drawn as positions')
        self.assertNotIn('data-value-unit', self._render(self.SPAN), 'counter-proof : no variants')
        self.ctx.eval(self.FAKES)
        self.ctx.eval("""
        var low = fakeInput(20), high = fakeInput(60), out = fakeInput(0);
        var ibox = fakeBox({ '.wama-interval-low': low, '.wama-interval-high': high,
                             '.wama-interval-fill': { style: {} }, '.wama-interval-val': { textContent: '' },
                             '.wama-interval-outside': out },
                           { 'data-interval-for': 'hidden-id', 'data-unit': '%', 'data-value-unit': '%' });
        WamaParams.render(containerOf('[data-interval-for]', ibox), [], { context: 'item' });
        ibox.handlers.input({ target: low });
        """)
        self.assertEqual({'low': 20, 'high': 60, 'unit': '%'}, json.loads(self.ctx.eval('hiddenField.value')))

    def test_an_invertible_multiselect_swaps_its_boxes_in_one_gesture(self):
        """2026-11-28 (« the inversion per category of setting ») : one gesture swaps what is
        ticked and what is not ; the value says the result, no state of its own."""
        param = {'name': 'blur_skip_colors', 'type': 'multiselect', 'stores_unchecked': True,
                 'invertible': True, 'choices': [['red', 'red'], ['blue', 'blue'], ['gray', 'gray']]}
        html = self._render(param, {'blur_skip_colors': ['red']})
        self.assertIn('data-multiselect-invert', html)
        self.assertNotIn('data-multiselect-invert', self._render(dict(param, invertible=False)),
                         'counter-proof : not declared, no gesture')
        self.assertNotIn('data-multiselect-invert',
                         self._render(dict(param, choices=[['red', 'red']])),
                         'a single choice has nothing to swap')
        self.ctx.eval(self.FAKES)
        self.ctx.eval("""
        var boxes = ['red', 'blue', 'gray'].map(function (name) {
          var b = fakeInput('', ''); b['data-multiselect-value'] = name; b.checked = name !== 'red';
          return b; });
        var mbox = fakeBox({ 'input[data-multiselect-value]': boxes },
                           { 'data-multiselect-for': 'hidden-id', 'data-stores-unchecked': '1' });
        WamaParams.render(containerOf('[data-multiselect-for]', mbox), [], { context: 'item' });
        mbox.handlers.click({ target: { closest: function (s) {
          return s === '[data-multiselect-invert]' ? {} : null; } } });
        """)
        self.assertEqual(['blue', 'gray'], json.loads(self.ctx.eval('hiddenField.value')),
                         'red was the only one left sharp : it is now the only one blurred')
        self.assertTrue(self.ctx.eval('WamaParams.isGesture(mbox.events[0])'),
                        'the swap is a decision, said like one')

    # ── Une LONGUE liste se montre compacte : étiquettes, recherche, liste dépliable (2026-12-03) ──

    def _many(self, n=40, **more):
        return dict({'name': 'classes', 'type': 'multiselect', 'label': 'Objets',
                     'option_groups': [['Personal', [['face', 'Visage'], ['plate', 'Plaque']]],
                                       ['Common', [[f'c{k}', f'Objet {k}'] for k in range(n)]]]}, **more)

    def test_a_long_choice_list_is_compact_and_a_short_one_keeps_its_boxes(self):
        html = self._render(self._many(), {'classes': ['face', 'c3']})
        self.assertIn('is-compact', html)
        self.assertIn('data-multiselect-search', html)
        self.assertIn('<div class="wama-multi-list" hidden>', html, 'folded until asked for')
        self.assertIn('wama-multi-group-title">Personal<', html)
        self.assertEqual(42, html.count('data-multiselect-value='), 'the boxes are the same ones')
        self.assertEqual(2, html.count(' checked'))
        self.assertIn('value="[&quot;face&quot;,&quot;c3&quot;]"', html)
        short = self._render(self._many(3), {'classes': ['face']})
        self.assertNotIn('is-compact', short)
        self.assertEqual(5, short.count('form-check-inline'), 'the groups of a short list are all shown')
        kept = self._render(self._many(stores_unchecked=True), {'classes': []})
        self.assertNotIn('is-compact', kept, 'everything is ticked there : no tag list')

    def test_the_search_designates_the_best_named_choice(self):
        """2026-12-03 (fresh reviewer) : « car » + Enter ticked « Carotte » before « Voiture », « table »
        the laptop before the table — the first of the alphabet that held the letters."""
        self.ctx.eval(JS.with_name('wama-search.js').read_text(encoding='utf-8'))      # its rank
        rank = lambda asked, label, value: self.ctx.eval(  # noqa: E731
            'WamaParams.choiceRank(%s, %s, %s)' % tuple(json.dumps(x) for x in (asked, label, value)))
        self.assertLess(rank('car', 'Voiture', 'Car'), rank('car', 'Carotte', 'Carrot'))
        self.assertLess(rank('table', 'Table', 'Dining table'),
                        rank('table', 'Ordinateur portable', 'Laptop'))
        self.assertLess(rank('dos', 'Sac à dos', 'Backpack'), rank('dos', 'Endossé', 'x'),
                        'the start of a word before the middle of one')
        self.assertEqual(0, rank('velo', 'Vélo', 'Bicycle'), 'without accents')
        self.assertIsNone(rank('zzz', 'Vélo', 'Bicycle'))

    def test_a_composed_value_is_written_in_its_field_as_json(self):
        """`String(['a', 'b'])` is « a,b », read back as ONE choice : a reset, a profile, an inspected
        card set the list through this one writer."""
        self.assertEqual('["face","plate"]', self.ctx.eval("WamaParams.fieldText(['face', 'plate'])"))
        self.assertEqual('{"a":1}', self.ctx.eval('WamaParams.fieldText({a: 1})'))
        self.assertEqual(['text', True], json.loads(self.ctx.eval(
            "JSON.stringify([WamaParams.fieldText('text'), WamaParams.fieldText(null) === null])")))

    def test_a_long_invertible_list_keeps_its_gesture(self):
        self.assertIn('data-multiselect-invert', self._render(self._many(invertible=True)))
        self.assertNotIn('data-multiselect-invert', self._render(self._many()))

    def test_a_value_the_options_do_not_carry_keeps_its_box(self):
        """A class written by a tool, a model since removed : losing it at the first gesture would
        change the setting without a word."""
        html = self._render(self._many(), {'classes': ['glasses', 'face']})
        self.assertIn('data-multiselect-value="glasses" checked', html)
        self.assertEqual(43, html.count('data-multiselect-value='))

    def test_options_served_by_an_endpoint_show_what_is_chosen_before_they_arrive(self):
        self.ctx.eval("var asked = []; var fetch = function (u) { asked.push(u); return { then: function () "
                      "{ return { then: function () { return { catch: function () {} }; } }; } }; };")
        html = self._render({'name': 'classes', 'type': 'multiselect', 'options_source': 'detection_classes',
                             'empty_label': 'Aucun objet'}, {'classes': ['face']})
        self.assertIn('is-compact', html)
        self.assertIn('data-multiselect-value="face" checked', html)
        self.assertIn('data-empty-label="Aucun objet"', html)

    def test_a_media_field_carries_its_path_like_any_field(self):
        html = self._render({'name': 'asset_path', 'type': 'media_picker', 'label': 'Média'},
                            {'asset_path': 'users/1/trace.csv'})
        self.assertIn('<input type="hidden" id="wp-item-asset_path" name="asset_path" '
                      'value="users/1/trace.csv">', html)
        self.assertIn('trace.csv</span>', html)
        self.assertIn('data-media-pick="wp-item-asset_path"', html)

    def test_picking_a_media_designates_it_and_says_it_is_a_decision(self):
        self.ctx.eval("click({ closest: function (s) { return s === '[data-media-pick]' ? button : null; } });")
        self.assertEqual('all', self.ctx.eval('MediaPicker.opened.type'))
        self.assertTrue(self.ctx.eval("typeof MediaPicker.opened.onPick === 'function'"),
                        "désignation (onPick) : l'asset est pointé, jamais téléchargé")
        self.ctx.eval("MediaPicker.opened.onPick({ path: 'users/1/trace.csv', name: 'Trace GPS' });")
        self.assertEqual('users/1/trace.csv', self.ctx.eval('field.value'))
        self.assertEqual('Trace GPS', self.ctx.eval('nameSpan.textContent'))
        self.assertEqual('change', self.ctx.eval('field.events[0].type'))
        self.assertTrue(self.ctx.eval('WamaParams.isGesture(field.events[0])'))

    def test_a_refill_is_not_a_decision(self):
        self.assertFalse(self.ctx.eval("WamaParams.isGesture(new Event('change'))"))
        self.assertTrue(self.ctx.eval("WamaParams.isGesture({ isTrusted: true })"))
        self.assertFalse(self.ctx.eval('WamaParams.isGesture(null)'))
