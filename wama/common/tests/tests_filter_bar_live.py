"""La barre de filtrage COMMUNE sur une liste RE-RENDUE — option « cible vivante ».

Demande de Fabien (2026-09-28) : la barre de recherche/filtrage sur le calendrier, *« aligné sur
le fonctionnement de WAMA, sans rien réinventer »*. Le calendrier redessine ses événements à
chaque changement de vue ; la brique, elle, photographiait ses éléments AU MONTAGE. Une photo
périmée ne filtre pas les éléments dessinés ensuite : le filtre choisi semblait sans effet dès
qu'on changeait de semaine. D'où `data-cible-vivante` + `WamaFilterBar.refresh(barre)`.

Patron de `tests_toast.py` : V8 embarqué, la brique ENTIÈRE exécutée sur un DOM minimal.
`py_mini_racer` est dans les deux venvs ; absent, ces tests se sautent en le disant.
"""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

SOURCE = Path(settings.BASE_DIR) / 'wama/common/static/common/js/wama-filter-bar.js'
SERVED = Path(settings.BASE_DIR) / 'staticfiles/common/js/wama-filter-bar.js'
ENGINE = SOURCE.with_name('wama-search.js')          # la règle de réponse de la barre

#: DOM minimal : une barre à UNE facette (`app`), et une liste que le test REMPLACE comme le
#: ferait un composant qui se redessine. `live` pilote l'option étudiée.
FAKE_DOM = """
var window = this;
function setTimeout(fn) { fn(); return 1; }
function clearTimeout() {}
var location = { pathname: '/list/', search: '' };
var console = { warn: function () {} };
function classList() {
  var set = {};
  return { toggle: function (c, on) { if (on) { set[c] = true; } else { delete set[c]; } },
           contains: function (c) { return !!set[c]; } };
}
var parent = { order: [], appendChild: function (el) { this.order.push(el.app); } };
function event(app) {
  return { app: app, classList: classList(), parentNode: parent,
           getAttribute: function (k) {
             return (k === 'data-f-app' || k === 'data-s-name') ? this.app : null; },
           textContent: app };
}
var sorter = { value: 'name:asc', addEventListener: function () {} };
var listed = [];
var select = { value: 'all', options: [{ value: 'all' }, { value: 'imager' }, { value: 'describer' }],
               getAttribute: function (k) { return k === 'data-f-facette' ? 'app' : null; },
               addEventListener: function () {} };
var bar = {
  attrs: { 'data-mode': 'client', 'data-cible': '.ev' },
  getAttribute: function (k) { return this.attrs.hasOwnProperty(k) ? this.attrs[k] : null; },
  setAttribute: function (k, v) { this.attrs[k] = v; },
  querySelector: function () { return null; },
  querySelectorAll: function (sel) { return sel === '[data-f-facette]' ? [select] : []; },
  closest: function () { return null; },
  classList: classList()
};
var document = {
  readyState: 'complete',
  querySelector: function () { return null; },
  querySelectorAll: function (sel) {
    if (sel === '[data-wama-filter-bar]') { return [bar]; }
    if (sel === '.ev') { return listed; }
    return [];
  },
  addEventListener: function () {}
};
"""


class LiveTargetFilterTest(SimpleTestCase):

    def _mount(self, live, sorted_by_name=False):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')
        ctx = MiniRacer()
        ctx.eval(FAKE_DOM)
        if live:
            ctx.eval("bar.attrs['data-cible-vivante'] = '1';")
        if sorted_by_name:      # the bar carries a declared sort (`_sort_by.html`)
            ctx.eval("""bar.querySelector = function (sel) {
                          return sel === '[data-f-role="sort"]' ? sorter : null; };""")
        ctx.eval("select.value = 'imager'; listed = [event('imager'), event('describer')];")
        ctx.eval(ENGINE.read_text(encoding='utf-8'))
        ctx.eval(SOURCE.read_text(encoding='utf-8'))          # auto-montage sur la barre
        return ctx

    def _redraw_and_refresh(self, ctx):
        """Le composant redessine sa liste (nouveaux éléments), puis rappelle la brique."""
        ctx.eval("listed = [event('describer'), event('imager')];"
                 "WamaFilterBar.refresh(bar);")
        import json
        return json.loads(ctx.eval("JSON.stringify([listed[0].classList.contains('wama-f-hors-filtre'),"
                                   " listed[1].classList.contains('wama-f-hors-filtre')])"))

    def test_elements_drawn_after_mounting_are_filtered(self):
        ctx = self._mount(live=True)
        self.assertEqual(self._redraw_and_refresh(ctx), [True, False],
                         'le « describer » redessiné doit être masqué, « imager » gardé')

    def test_a_choice_list_is_searched_by_what_it_shows(self):
        """2026-12-31 — the text of an element holds every OPTION of its lists : looking for « admin » kept every
        account of the users page. Only the choice made counts — « Tous » is none ; a word of the element is still found."""
        import json
        ctx = self._mount(live=True)
        ctx.eval("""select.value = 'all';
          var field = { value: '', addEventListener: function () {}, setAttribute: function () {}, getAttribute: function () { return null; } };
          function account(name, chosen) {
            var kinds = ['admin', 'user', 'tous'];
            function options(gone) { return kinds.map(function (k) {
              return { selected: k === chosen, value: k === 'tous' ? '' : k, set textContent(t) { gone[k] = !t; } }; }); }
            var el = event(name);
            el.getAttribute = function () { return null; };
            el.textContent = name + ' ' + kinds.join(' ');
            el.querySelectorAll = function (sel) { return sel === 'option' ? options({}) : []; };
            el.cloneNode = function () {
              var gone = {}, all = options(gone);
              return { querySelectorAll: function () { return all; },
                       get textContent() { return name + ' ' + kinds.filter(function (k) { return !gone[k]; }).join(' '); } }; };
            return el;
          }
          listed = [account('ada', 'admin'), account('bob', 'user'), account('cyd', 'tous')];""")
        ctx.eval("""bar.querySelector = function (sel) { return sel === '[data-f-role="recherche"]' ? field : null; };
                    bar.attrs['data-f-translate'] = '0';
                    WamaFilterBar.init({ bar: bar });""")
        shown = {}
        for word in ('admin', 'user', 'bob', 'tous', 'cyd'):
            ctx.eval(f"field.value = {json.dumps(word)}; WamaFilterBar.refresh(bar);")
            shown[word] = json.loads(ctx.eval("JSON.stringify(listed.map(function (e) {"
                                              " return !e.classList.contains('wama-f-hors-filtre'); }))"))
        self.assertEqual({'admin': [True, False, False], 'user': [False, True, False], 'bob': [False, True, False],
                          'tous': [False, False, False], 'cyd': [False, False, True]}, shown)

    def test_a_list_rewritten_whole_still_says_it_found_nothing(self):
        """2026-12-31 — « Mon RAG » replaces its whole grid, the « Aucun résultat. » line with it : the bar held the
        line of the first list, and a search that found nothing left the page blank."""
        import json
        ctx = self._mount(live=True)
        ctx.eval("""function line() { return { style: {} }; }
          var empty = line();
          document.querySelector = function (sel) { return sel === '.wama-filter-empty' ? empty : null; };
          WamaFilterBar.init({ bar: bar });
          empty = line(); listed = [event('describer')]; WamaFilterBar.refresh(bar); var none = empty.style.display;
          listed = [event('imager')]; WamaFilterBar.refresh(bar);""")
        self.assertEqual(['block', 'none'], json.loads(ctx.eval('JSON.stringify([none, empty.style.display])')))

    def test_counter_proof_without_the_option_the_snapshot_is_stale(self):
        ctx = self._mount(live=False)
        self.assertEqual(self._redraw_and_refresh(ctx), [False, False],
                         "sans cible vivante, la brique ne voit pas les éléments redessinés : "
                         "c'est le défaut que l'option corrige")

    def test_a_redrawn_list_keeps_the_chosen_sort(self):
        """A component redraws in ITS order (2026-11-14, the launched operations): the refresh
        re-applies the sort with the filter."""
        import json
        for live, expected in ((True, ['describer', 'imager']), (False, [])):
            with self.subTest(live=live):
                ctx = self._mount(live=live, sorted_by_name=True)
                ctx.eval("select.value = 'all'; listed = [event('imager'), event('describer')];"
                         "parent.order = []; WamaFilterBar.refresh(bar);")
                self.assertEqual(expected, json.loads(ctx.eval('JSON.stringify(parent.order)')))

    def test_the_sort_of_a_list_served_by_pages_asks_the_server(self):
        """« Mon journal » (2026-12-30) : its order was a facet of its own ; the common sort submits the form."""
        for mode, sent in (('server', 1), ('client', 0)):
            with self.subTest(mode=mode):
                ctx = self._mount(live=False)
                ctx.eval("var sent = 0, chosen = [], form = {querySelector: function () { return null; }, submit: function () { sent += 1; }};"
                         "sorter.addEventListener = function (type, f) { chosen.push(f); };"
                         "bar.closest = function () { return form; };"
                         f"bar.attrs = {{'data-mode': '{mode}', 'data-cible': '.ev'}};"
                         "bar.querySelectorAll = function (s) { return s.indexOf('sort') > 0 ? [sorter] : s === '[data-f-facette]' ? [select] : []; };")
                ctx.eval(SOURCE.read_text(encoding='utf-8'))
                ctx.eval("chosen.forEach(function (f) { f({target: sorter}); });")
                self.assertEqual(sent, ctx.eval('sent'))

    def test_an_element_may_carry_several_values_of_a_facet(self):
        """« Entraînement · Évaluation » (datasets, 2026-12-04): each value finds it, a part of one
        does not, and an element with a single value is filtered as before."""
        import json
        for wanted, hidden in (('imager', [False, False, True]), ('describer', [False, True, False]),
                               ('imag', [True, True, True]), ('all', [False, False, False])):
            with self.subTest(wanted=wanted):
                ctx = self._mount(live=True)
                ctx.eval(f"select.value = '{wanted}'; listed = [event('imager · describer'),"
                         "event('imager'), event('describer')]; WamaFilterBar.refresh(bar);")
                self.assertEqual(hidden, json.loads(ctx.eval(
                    "JSON.stringify(listed.map(function (e) {"
                    " return e.classList.contains('wama-f-hors-filtre'); }))")))

    def test_a_value_set_apart_shows_only_when_it_is_asked(self):
        """« Tous » is what one has; the candidates are seen on demand (models page, 2026-12-30). Counter-proof in the
        same pass: without the declaration, « Tous » shows everything."""
        import json
        for apart, wanted, hidden in (('describer', 'all', [False, True, True]), ('describer', 'describer', [True, False, False]),
                                      ('describer', 'imager', [False, True, False]), ('', 'all', [False, False, False])):
            with self.subTest(apart=apart, wanted=wanted):
                ctx = self._mount(live=True)
                ctx.eval(f"select.getAttribute = function (k) {{ return {{'data-f-facette': 'app', 'data-f-apart': '{apart}'}}[k] || null; }};"
                         f"select.value = '{wanted}'; listed = [event('imager'), event('describer'), event('imager · describer')];"
                         "WamaFilterBar.refresh(bar);")
                self.assertEqual(hidden, json.loads(ctx.eval(
                    "JSON.stringify(listed.map(function (e) { return e.classList.contains('wama-f-hors-filtre'); }))")))

    def test_the_chosen_sort_is_remembered_for_the_page_and_a_sort_gone_is_ignored(self):
        """Born on the models page, common to every list since 2026-12-30."""
        for kept, expected in (('name:desc', 'name:desc'), ('gone:asc', 'name:asc')):
            with self.subTest(kept=kept):
                ctx = self._mount(live=True)
                ctx.eval(f"""
                  var store = {{ 'wama.sort:/models/': '{kept}' }}, chosen;
                  window.location = {{ pathname: '/models/', search: '' }};
                  window.localStorage = {{ getItem: function (k) {{ return store[k] || null; }},
                                          setItem: function (k, v) {{ store[k] = v; }} }};
                  sorter = {{ value: 'name:asc', addEventListener: function (ev, fn) {{ chosen = fn; }},
                             querySelectorAll: function () {{ return [{{ value: 'name:asc' }}, {{ value: 'name:desc' }}]; }} }};
                  bar.querySelector = function (sel) {{ return sel === '[data-f-role="sort"]' ? sorter : null; }};
                  WamaFilterBar.init({{ bar: bar }});""")
                self.assertEqual(expected, ctx.eval('sorter.value'))
                ctx.eval("sorter.value = 'name:asc'; chosen();")
                self.assertEqual('name:asc', ctx.eval("store['wama.sort:/models/']"))

    def test_a_late_translation_never_joins_the_word_typed_since(self):
        """A list served by the server is submitted once its word is translated : a word typed while waiting has its
        own submission (2026-12-29, fresh review — « tree » left with « maison », and was then remembered for it)."""
        import json
        for typed_since, expected in (('arbre', [['arbre', 'tree']]), ('maison', [])):
            with self.subTest(typed_since=typed_since):
                ctx = self._mount(live=False)
                ctx.eval("""
                  bar.attrs['data-mode'] = 'server'; var sent = [], fields = [], typed = [], answer;
                  setTimeout = function (fn, ms) { if (ms < 1000) { fn(); } return 1; };
                  window.location = { search: '' };
                  var URLSearchParams = function () { this.getAll = function () { return []; }; };
                  document.createElement = function () { return {}; };
                  var input = { value: '', focus: function () {}, setAttribute: function () {}, getAttribute: function () { return null; },
                                addEventListener: function (ev, fn) { if (ev === 'input') { typed.push(fn); } } };
                  var form = { querySelector: function () { return null; }, querySelectorAll: function () { return []; },
                               addEventListener: function () {}, appendChild: function (f) { fields.push(f.value); },
                               submit: function () { sent.push([input.value].concat(fields)); } };
                  bar.closest = function (sel) { return sel === 'form' ? form : null; };
                  bar.querySelector = function (sel) { return sel === '[data-f-role="recherche"]' ? input : null; };
                  bar.addEventListener = function () {};
                  WamaSearch.terms = function () { return new Promise(function (done) { answer = done; }); };""")
                ctx.eval('WamaFilterBar.init({ bar: bar });')
                ctx.eval("input.value = 'arbre'; typed.forEach(function (fn) { fn({ target: input }); });")
                ctx.eval(f"input.value = '{typed_since}'; answer(['tree']);")
                self.assertEqual(expected, json.loads(ctx.eval('JSON.stringify(sent)')))

    def test_the_served_copy_is_the_source(self):
        self.assertEqual(SERVED.read_text(encoding='utf-8'), SOURCE.read_text(encoding='utf-8'),
                         'staticfiles/ sert une autre version de la brique')


#: DOM minimal d'une barre à BASCULES (`fichier`) et à une facette NON DÉCLARÉE (`classe`, dérivée de
#: la liste), sur une cible vivante — la liste des résultats du cam_analyzer (2026-12-16).
TOGGLE_DOM = """
var window = this;
function setTimeout(fn) { fn(); return 1; }
function clearTimeout() {}
var console = { warn: function () {} };
function classList() {
  var set = {};
  return { toggle: function (c, on) { if (on === undefined) { on = !set[c]; }
                                      if (on) { set[c] = true; } else { delete set[c]; } },
           contains: function (c) { return !!set[c]; } };
}
function row(attrs) {
  return { attrs: attrs, classList: classList(), parentNode: null, textContent: '',
           getAttribute: function (k) { return this.attrs.hasOwnProperty(k) ? this.attrs[k] : null; } };
}
function button(value, on) {
  var count = { textContent: '' };
  var b = { attrs: { 'data-f-value': value, 'aria-pressed': on ? 'true' : 'false' }, classList: classList(),
            count: count, handlers: [],
            getAttribute: function (k) { return this.attrs.hasOwnProperty(k) ? this.attrs[k] : null; },
            setAttribute: function (k, v) { this.attrs[k] = v; },
            querySelector: function (sel) { return sel === '.wama-f-toggle-count' ? count : null; },
            addEventListener: function (ev, fn) { if (ev === 'click') { this.handlers.push(fn); } },
            click: function () { this.handlers.forEach(function (fn) { fn(); }); } };
  return b;
}
var buttons = [button('insertions', true), button('overtakes', true), button('segments', false)];
var group = { getAttribute: function (k) { return k === 'data-f-toggles' ? 'fichier' : null; },
              querySelectorAll: function (sel) { return sel === '[data-f-value]' ? buttons : []; } };
var select = { options: [{ value: 'all' }], _value: 'all',
               getAttribute: function (k) { return k === 'data-f-facette' ? 'classe' : null; },
               appendChild: function (o) { this.options.push(o); },
               remove: function (i) { this.options.splice(i, 1); },
               addEventListener: function () {} };
Object.defineProperty(select, 'value', {
  get: function () { return this._value; },
  set: function (v) { this._value = this.options.some(function (o) { return o.value === v; }) ? v : ''; } });
var listed = [];
var bar = {
  attrs: { 'data-mode': 'client', 'data-cible': '.r', 'data-cible-vivante': '1' },
  getAttribute: function (k) { return this.attrs.hasOwnProperty(k) ? this.attrs[k] : null; },
  setAttribute: function (k, v) { this.attrs[k] = v; },
  querySelector: function () { return null; },
  querySelectorAll: function (sel) {
    if (sel === '[data-f-facette]') { return [select]; }
    if (sel === '[data-f-toggles]') { return [group]; }
    return [];
  },
  closest: function () { return null; },
  classList: classList()
};
var document = {
  readyState: 'complete',
  createElement: function () { return { value: '', textContent: '' }; },
  querySelector: function () { return null; },
  querySelectorAll: function (sel) {
    if (sel === '[data-wama-filter-bar]') { return [bar]; }
    if (sel === '.r') { return listed; }
    return [];
  },
  addEventListener: function () {}
};
"""


class ToggleFacetTest(SimpleTestCase):
    """Facet in BUTTONS that one activates and COMBINES (2026-12-16, cam_analyzer results — Fabien:
    « on active un type de rapport, puis un deuxième en plus, les résultats agrègent les deux »), and a
    facet nobody declared, re-derived from the redrawn list on each refresh."""

    def _mount(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')
        ctx = MiniRacer()
        ctx.eval(TOGGLE_DOM)
        ctx.eval(ENGINE.read_text(encoding='utf-8'))
        ctx.eval(SOURCE.read_text(encoding='utf-8'))
        # the component draws its list AFTER mounting, then calls the brick back
        ctx.eval("listed = [row({'data-f-fichier': 'insertions', 'data-f-classe': 'car'}),"
                 " row({'data-f-fichier': 'insertions', 'data-f-classe': 'bus'}),"
                 " row({'data-f-fichier': 'overtakes', 'data-f-classe': 'car'}),"
                 " row({'data-f-fichier': 'segments', 'data-f-classe': 'truck'}),"
                 " row({'data-f-classe': 'car'})];"
                 "WamaFilterBar.refresh(bar);")
        return ctx

    def _hidden(self, ctx):
        import json
        return json.loads(ctx.eval("JSON.stringify(listed.map(function (e) {"
                                   " return e.classList.contains('wama-f-hors-filtre'); }))"))

    def test_only_the_active_values_pass_and_an_element_without_the_facet_is_not_concerned(self):
        ctx = self._mount()
        self.assertEqual([False, False, False, True, False], self._hidden(ctx))

    def test_activating_a_second_value_aggregates_and_each_button_counts_its_family(self):
        import json
        ctx = self._mount()
        ctx.eval("buttons[2].click();")                   # « segments » joins the two others
        self.assertEqual([False] * 5, self._hidden(ctx))
        ctx.eval("buttons[0].click(); buttons[1].click();")   # only « segments » left
        self.assertEqual([True, True, True, False, False], self._hidden(ctx))
        self.assertEqual(['2', '1', '1'], json.loads(ctx.eval(
            "JSON.stringify(buttons.map(function (b) { return b.count.textContent; }))")),
            'a count is the size of the family, whatever else is filtered')
        self.assertEqual(['false', 'false', 'true'], json.loads(ctx.eval(
            "JSON.stringify(buttons.map(function (b) { return b.attrs['aria-pressed']; }))")))

    def test_counter_proof_no_active_value_hides_every_element_carrying_the_facet(self):
        ctx = self._mount()
        ctx.eval("buttons[0].click(); buttons[1].click();")
        self.assertEqual([True, True, True, True, False], self._hidden(ctx))

    def test_an_undeclared_facet_is_rederived_from_each_drawn_list_and_keeps_its_choice(self):
        import json
        ctx = self._mount()
        options = "JSON.stringify(select.options.map(function (o) { return o.value; }))"
        self.assertEqual(['all', 'bus', 'car', 'truck'], json.loads(ctx.eval(options)))
        ctx.eval("select.value = 'car'; listed = [row({'data-f-classe': 'car'}), row({'data-f-classe': 'van'})];"
                 "WamaFilterBar.refresh(bar);")
        self.assertEqual(['all', 'car', 'van'], json.loads(ctx.eval(options)))
        self.assertEqual('car', ctx.eval('select.value'))
        self.assertEqual([False, True], self._hidden(ctx))
        ctx.eval("listed = [row({'data-f-classe': 'van'})]; WamaFilterBar.refresh(bar);")
        self.assertEqual('all', ctx.eval('select.value'), 'a value gone from the list falls back to all')


class CalendarScriptParsesTest(SimpleTestCase):
    """`wama-calendar.js` touche au DOM au chargement : on se limite au PARSE (V8 fait foi)."""

    def test_the_calendar_script_parses_in_v8(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        for base in ('wama/common/static', 'staticfiles'):
            src = (Path(settings.BASE_DIR) / base / 'common/js/wama-calendar.js').read_text(
                encoding='utf-8')
            MiniRacer().eval('(function(){' + src + '\n})')
