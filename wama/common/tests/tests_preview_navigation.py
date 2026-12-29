"""ONE preview brick, ONE face switch, ONE navigation — held without a browser (V8 and sources).

Asked by Fabien (2026-10-13) : « extrais la bascule du volet en brique commune […] une seule brique
commune de preview devrait suffire, s'adaptant à l'appel (filemanager, modale de card, volet droit,
plein écran) », and « dans les applications la navigation dans la preview ne semble plus
fonctionner : les flèches ne mettent pas la preview à jour […] l'Imager a 4 images par card […] et
dans le filemanager ».

Measured before the fix (browser, test account) : the viewer opened from a card ignored ←/→ (no
sequence of cards) ; ↓ moved the panel selection BEHIND the viewer, which did not change ; an imager
card showed only the first of its images ; after one file-manager preview, an arrow in a CARD's viewer
showed a file of the file manager's folder (its own key listener). The gestures themselves are played
in a browser by the nightly scenario `common.preview_navigation`; held here : the pure rules and the
structure that keeps one brick.
"""
import importlib.util
import json
import re
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase

from .tests_cap_from_js import FAKE_DOM, JS

HAS_V8 = importlib.util.find_spec('py_mini_racer') is not None
FILEMANAGER_JS = Path(settings.BASE_DIR) / 'wama' / 'filemanager' / 'static' / 'filemanager' / 'js' / 'filemanager.js'

#: A DOM element good enough for `sidesBar` (classes, attributes, children, one listener per type).
FAKE_ELEMENTS = """
document.createElement = function (tag) {
  var el = {tagName: tag, children: [], attrs: {}, listeners: {}, className: '', innerHTML: '',
            style: {}, classList: classList(),
            appendChild: function (c) { el.children.push(c); return c; },
            setAttribute: function (k, v) { el.attrs[k] = v; },
            addEventListener: function (t, fn) { el.listeners[t] = fn; }};
  return el;
};
"""


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class NavigationStepTest(SimpleTestCase):
    """Where an arrow leads : file by file then the next item (←/→), item by item (↑/↓)."""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval((JS / 'media-preview.js').read_text(encoding='utf-8'))

    def _step(self, pos, direction, by_card=False):
        return self.v8.eval(f'JSON.stringify(window.WamaMediaPreview.stepTarget('
                            f'{json.dumps(pos)}, {direction}, {json.dumps(by_card)}))')

    def test_the_files_of_an_item_come_first_then_the_next_item(self):
        # card 1 of 3, image 2 of 4
        pos = {'count': 3, 'index': 0, 'sub': 1, 'files': 4}
        self.assertEqual({'index': 0, 'sub': 2}, json.loads(self._step(pos, 1)))
        self.assertEqual({'index': 0, 'sub': 0}, json.loads(self._step(pos, -1)))
        last = dict(pos, sub=3)
        self.assertEqual({'index': 1, 'sub': 0}, json.loads(self._step(last, 1)),
                         'after the last image : the first image of the NEXT card')

    def test_going_back_arrives_on_the_last_file_of_the_previous_item(self):
        pos = {'count': 3, 'index': 1, 'sub': 0, 'files': 2}
        self.assertEqual({'index': 0, 'sub': -1}, json.loads(self._step(pos, -1)),
                         '-1 = the last file of the item, known once it is loaded')

    def test_up_and_down_jump_from_item_to_item(self):
        pos = {'count': 3, 'index': 1, 'sub': 2, 'files': 4}
        self.assertEqual({'index': 2, 'sub': 0}, json.loads(self._step(pos, 1, True)))
        self.assertEqual({'index': 0, 'sub': 0}, json.loads(self._step(pos, -1, True)))

    def test_the_edges_stop_and_a_lone_item_walks_its_files(self):
        self.assertEqual('null', self._step({'count': 3, 'index': 2, 'sub': 0, 'files': 1}, 1))
        self.assertEqual('null', self._step({'count': 3, 'index': 0, 'sub': 0, 'files': 1}, -1))
        self.assertEqual('null', self._step({'count': 1, 'index': 0, 'sub': 0, 'files': 1}, 1))
        lone = {'count': 1, 'index': 0, 'sub': 0, 'files': 3}
        self.assertEqual({'index': 0, 'sub': 1}, json.loads(self._step(lone, 1, True)),
                         'no sequence : ↑/↓ walk the files')

    def test_a_flat_sequence_is_walked_by_every_arrow(self):
        pos = {'count': 4, 'index': 1, 'sub': 0, 'files': 1}
        for by_card in (False, True):
            self.assertEqual(2, json.loads(self._step(pos, 1, by_card))['index'])


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class SelectionAcrossAppsTest(SimpleTestCase):
    """The journal and the calendar mix the items of ten apps : two cards there carry the same
    `data-id` (item 5 of the transcriber, item 5 of the imager). A click selects the card that was
    CLICKED (2026-10-18) ; the search by number took the first one. Counter-proof : called with a
    number only (an app's own call), the selection is the one of before."""

    SETUP = """
    function fakeCard(app) {
      return {dataset: {id: '5', app: app}, classList: classList(),
              matches: function () { return false; }, querySelector: function () { return null; }};
    }
    var first = fakeCard('transcriber'), second = fakeCard('imager'), handlers = {};
    var qc = {addEventListener: function (t, fn) { handlers[t] = fn; },
              contains: function (el) { return el === first || el === second; },
              querySelector: function () { return first; },
              querySelectorAll: function (sel) {     // the highlighted cards, for `clearHighlight`
                return [first, second].filter(function (c) {
                  return sel === '.inspector-selected' && c.classList.contains('inspector-selected'); });
              }};
    var insp = window.WamaInspector.init({queueContainer: qc, cardSelector: '.c', keyboardNav: false});
    function selected() {
      return [first, second].filter(function (c) { return c.classList.contains('inspector-selected'); })
                            .map(function (c) { return c.dataset.app; }).join(',');
    }
    """

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval((JS / 'wama-inspector.js').read_text(encoding='utf-8'))
        self.v8.eval(self.SETUP)

    def test_a_click_selects_the_clicked_card_not_the_first_with_its_number(self):
        self.v8.eval("handlers.click({target: {closest: function (s) { return s === '.c' ? second : null; }}})")
        self.assertEqual('imager', self.v8.eval('selected()'))

    def test_the_card_given_by_the_caller_is_the_one_selected(self):
        self.v8.eval("insp.selectItem('5', second)")
        self.assertEqual('imager', self.v8.eval('selected()'))
        self.v8.eval("insp.selectItem('5')")
        self.assertEqual('transcriber', self.v8.eval('selected()'))

    def test_the_file_block_of_the_panel_gives_way_to_a_selected_element(self):
        """Fabien, 2026-12-09: « on affiche le contexte si on clique sur un élément, sinon ce qui
        appartient à la file » — the panel's head block (`#right-panel-top`: the processes of the
        operations page, the model catalogue) hides while an element is inspected, for every page
        mounting the inspector, next to what the page declares itself."""
        got = self.v8.eval("""(function () {
          var blocks = {'right-panel-top': {style: {}}, own: {style: {}}};
          document.getElementById = function (id) { return blocks[id] || null; };
          var i = window.WamaInspector.init({queueContainer: qc, cardSelector: '.c',
                                             keyboardNav: false, hideOnInspect: ['own']});
          var idle = [blocks['right-panel-top'].style.display, blocks.own.style.display];
          i.selectItem('5', second);
          var inspecting = [blocks['right-panel-top'].style.display, blocks.own.style.display];
          i.deselect();
          return JSON.stringify([idle, inspecting,
                                 [blocks['right-panel-top'].style.display, blocks.own.style.display]]);
        })()""")
        self.assertEqual([['', ''], ['none', 'none'], ['', '']], json.loads(got))


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class QueueKeyboardStopsTest(SimpleTestCase):
    """↑/↓ of the panel walk the WHOLE queue : single cards, each batch (its mother card), its
    children. Asked by Fabien (2026-10-14) : « avant je pouvais naviguer à travers toutes les cards
    batch, filles, unitaires ; maintenant ça bloque ». Measured in a browser (test account, describer
    queue = a single card above a batch of two) : ↓ from the single card did nothing — the list was
    the app's card class, which the MOTHER card carries too, with no `data-id` — and a selected batch
    ignored the arrows."""

    # The page order of the describer queue measured that day : a single card, the batch wrapper,
    # its mother card (app card class, NO id), its two children, then another single card.
    PAGE = [{'id': '1945'}, {'batch': '1565'}, {}, {'id': '1943'}, {'id': '1944'}, {'id': '1950'}]

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval((JS / 'wama-inspector.js').read_text(encoding='utf-8'))

    def _next(self, current, direction, page=None):
        return self.v8.eval('(function () { var I = window.WamaInspector; return I.nextStop('
                            f'I.queueStops({json.dumps(page or self.PAGE)}), {json.dumps(current)}, '
                            f'{direction}); }})()')

    def _walk(self, start, direction):
        seen, at = [], start
        while True:
            i = self._next(at, direction)
            if i < 0:
                return seen
            stop = self.PAGE[i]
            seen.append(stop.get('id') or 'batch ' + stop['batch'])
            at = {'id': stop.get('id'), 'batch': stop.get('batch')}

    def test_down_from_a_single_card_reaches_the_batch_then_its_children(self):
        self.assertEqual(['batch 1565', '1943', '1944', '1950'], self._walk({'id': '1945'}, 1))

    def test_up_from_the_last_card_comes_back_through_the_batch(self):
        self.assertEqual(['1944', '1943', 'batch 1565', '1945'], self._walk({'id': '1950'}, -1))

    def test_a_selected_batch_moves_on(self):
        self.assertEqual(3, self._next({'id': None, 'batch': '1565'}, 1), 'its first child')
        self.assertEqual(0, self._next({'id': None, 'batch': 1565}, -1), 'the card above it')

    def test_the_mother_card_without_id_is_never_a_stop(self):
        self.assertNotIn(2, [self._next({'id': '1943'}, -1), self._next({'batch': '1565'}, 1)])

    def test_the_edges_stay_and_an_unknown_selection_starts_at_the_first_stop(self):
        self.assertEqual(-1, self._next({'id': '1950'}, 1))
        self.assertEqual(-1, self._next({'id': '1945'}, -1))
        self.assertEqual(0, self._next({'id': '999'}, 1))
        self.assertEqual(-1, self._next({'id': '1'}, 1, page=[{}]))

    def _jump(self, current, direction, count, page):
        return self.v8.eval('(function () { var I = window.WamaInspector; return I.nextStop('
                            f'I.queueStops({json.dumps(page)}), {json.dumps(current)}, '
                            f'{direction}, {count}); }})()')

    def test_a_jump_counts_stops_and_lands_on_the_last_one_before_the_edge(self):
        """Ctrl+↑/↓ jump 5 stops, Ctrl+Début/Fin go to the edge (Fabien, 2026-12-12) : the mother
        card is still no stop, a jump that runs out of queue lands on the last stop, and the edge
        itself stays put."""
        page = [{'id': str(n)} for n in range(1, 8)] + [{}, {'id': '8'}]
        self.assertEqual(5, self._jump({'id': '1'}, 1, 5, page), '1 → 6')
        self.assertEqual(8, self._jump({'id': '6'}, 1, 5, page), 'only 2 left → the last, past the mother')
        self.assertEqual(0, self._jump({'id': '6'}, -1, 5, page), '6 → 1')
        self.assertEqual(8, self._jump({'id': '2'}, 1, 'Infinity', page), 'the last card')
        self.assertEqual(0, self._jump({'id': '8'}, -1, 'Infinity', page), 'the first card')
        self.assertEqual(-1, self._jump({'id': '8'}, 1, 5, page), 'at the edge : nothing moves')
        self.assertEqual(-1, self._jump({'id': '1'}, -1, 'Infinity', page))
        self.assertEqual(self._next({'id': '3'}, 1, page=page), self._jump({'id': '3'}, 1, 1, page))

    # A mosaic of three columns (Fabien, 2026-12-13 : « flèche droite, la card suivante à droite ;
    # flèche bas, la card juste en dessous ») : cards 1 2 3, then a FOLDED batch (its short mother
    # tile, the mother card without id, two hidden children), cards 4 5, then 6 7.
    GRID = [{'id': '1'}, {'id': '2'}, {'id': '3'},
            {'batch': '9'}, {}, {'id': '91'}, {'id': '92'}, {'id': '4'}, {'id': '5'},
            {'id': '6'}, {'id': '7'}]

    @staticmethod
    def _tile(col, row, height=100):
        return {'left': col * 110, 'top': row * 110, 'right': col * 110 + 100, 'bottom': row * 110 + height}

    def _grid_boxes(self):
        t = self._tile
        return [t(0, 0), t(1, 0), t(2, 0), t(0, 1, 40), None, None, None, t(1, 1), t(2, 1),
                t(0, 2), t(1, 2)]

    def _grid(self, current, direction, count, axis, page=None, boxes=None):
        i = self.v8.eval('(function () { var I = window.WamaInspector; return I.gridStop('
                         f'I.queueStops({json.dumps(page or self.GRID)}), '
                         f'{json.dumps(boxes or self._grid_boxes())}, {json.dumps(current)}, '
                         f'{direction}, {count}, {json.dumps(axis)}); }})()')
        stop = (page or self.GRID)[i] if i >= 0 else None
        return None if stop is None else (stop.get('id') or 'batch ' + stop['batch'])

    def test_at_the_edge_of_the_lot_entered_the_queue_goes_on(self):
        """2026-12-29 — inside a lot one has ENTERED (`wama-queue-depth.js` hides the rest), ↓ on the last row and ↑ on the
        first used to stay there for ever: the hidden stop next to what is shown is the way out."""
        page = [{'id': '1'}, {'batch': '9'}, {'id': '91'}, {'id': '92'}, {}, {'id': '2'}]
        t = self._tile
        def beyond(boxes, direction):
            return self.v8.eval('(function () { var I = window.WamaInspector; return I.beyondShown('
                                f'I.queueStops({json.dumps(page)}), {json.dumps(boxes)}, {direction}); }})()')
        inside = [None, t(0, 0), t(0, 1), t(1, 1), None, None]
        self.assertEqual((5, 0), (beyond(inside, 1), beyond(inside, -1)), 'what is no stop is skipped')
        whole = [t(0, i) for i in range(6)]
        self.assertEqual((-1, -1), (beyond(whole, 1), beyond(whole, -1)), 'nothing hidden: the edge of the queue')
        self.assertEqual(-1, beyond([None] * 6, 1))

    def test_in_a_mosaic_the_arrows_go_right_left_down_and_up(self):
        self.assertEqual('2', self._grid({'id': '1'}, 1, 1, 'x'))
        self.assertEqual('batch 9', self._grid({'id': '3'}, 1, 1, 'x'), 'the end of a row goes on to the next')
        self.assertEqual('91', self._grid({'batch': '9'}, 1, 1, 'x'),
                         'a folded batch is entered with no gesture : its first child, which opens it')
        self.assertEqual('92', self._grid({'id': '4'}, -1, 1, 'x'), 'back through the batch, by its last child')
        self.assertEqual('batch 9', self._grid({'id': '1'}, 1, 1, 'y'), 'the tile just below, a batch too')
        self.assertEqual('4', self._grid({'id': '2'}, 1, 1, 'y'))
        self.assertEqual('7', self._grid({'id': '5'}, 1, 1, 'y'), 'a shorter last row : the nearest column')
        self.assertEqual('4', self._grid({'id': '7'}, -1, 1, 'y'))
        self.assertIsNone(self._grid({'id': '6'}, 1, 1, 'y'), 'the last row stays')
        self.assertIsNone(self._grid({'id': '2'}, -1, 1, 'y'), 'the first row stays')

    def test_ctrl_goes_five_cells_and_stops_at_the_edge_of_the_row_or_the_column(self):
        self.assertEqual('3', self._grid({'id': '1'}, 1, 5, 'x'), 'a row of three : the last one')
        self.assertEqual('1', self._grid({'id': '3'}, -1, 5, 'x'))
        self.assertIsNone(self._grid({'id': '3'}, 1, 5, 'x'), 'already at the edge of the row')
        self.assertEqual('6', self._grid({'id': '1'}, 1, 5, 'y'), 'down the column, to its last row')
        self.assertEqual('7', self._grid({'id': '2'}, 1, 5, 'y'), 'the column kept from the start')
        self.assertEqual('1', self._grid({'id': '6'}, -1, 5, 'y'))

    def test_in_a_line_left_and_right_do_what_up_and_down_do(self):
        """No two cards side by side (line, pile) : the four arrows walk the queue, as ↑/↓ always did —
        ←/→ are also the arrows of the viewer (Fabien, 2026-12-13)."""
        boxes = [{'left': 0, 'top': n * 120, 'right': 600, 'bottom': n * 120 + 100} if b else None
                 for n, b in enumerate(self._grid_boxes())]
        for current, direction in (({'id': '1'}, 1), ({'id': '4'}, -1), ({'batch': '9'}, 1), ({'id': '7'}, -1)):
            for count in (1, 5):
                expected = self._grid(current, direction, count, 'y', boxes=boxes)
                self.assertEqual(expected, self._grid(current, direction, count, 'x', boxes=boxes))
                stops = self.v8.eval(f'window.WamaInspector.nextStop(window.WamaInspector.queueStops('
                                     f'{json.dumps(self.GRID)}), {json.dumps(current)}, {direction}, {count})')
                self.assertEqual(self.GRID[stops].get('id') or 'batch ' + self.GRID[stops]['batch'], expected)
        self.assertEqual('92', self._grid({'id': '4'}, -1, 1, 'x', boxes=boxes))

    def test_a_hidden_or_unknown_selection_and_the_edges_follow_the_queue(self):
        self.assertEqual('92', self._grid({'id': '91'}, 1, 1, 'y'), 'a hidden child : the order of the queue')
        self.assertEqual('1', self._grid({'id': '999'}, 1, 1, 'x'), 'nothing known : the first stop')
        self.assertEqual('7', self._grid({'id': '1'}, 1, 'Infinity', None), 'Ctrl+Fin : the last card')

    def test_ctrl_makes_another_key_for_the_selection(self):
        """The panel reads a keystroke WITH its modifiers : Ctrl+↓ is the jump, not ↓ ; Alt+↓ is
        nothing (it was ↓ by accident) ; Maj+↓ stays ↓. Read through the common keyboard with the
        panel's own table, the one the registry declares (`BrickShortcutsTest`)."""
        import re
        self.v8.eval((JS / 'wama-keys.js').read_text(encoding='utf-8'))
        panel = (JS / 'wama-inspector.js').read_text(encoding='utf-8')
        table = re.search(r'const INSPECTOR_KEYS = (\{.*?\});', panel, re.S).group(1)
        self.assertNotIn('const bare', panel, 'the modifiers are no longer dropped')
        got = self.v8.eval(f"""(function () {{
            var T = {table}, K = window.WamaKeys;
            function a(code, key, mods) {{
                return K.action(Object.assign({{ code: code, key: key }}, mods || {{}}), 'inspector_panel', T);
            }}
            return [a('ArrowDown', 'ArrowDown'), a('ArrowDown', 'ArrowDown', {{ ctrlKey: true }}),
                    a('ArrowUp', 'ArrowUp', {{ ctrlKey: true }}), a('Home', 'Home', {{ ctrlKey: true }}),
                    a('End', 'End', {{ ctrlKey: true }}), a('ArrowDown', 'ArrowDown', {{ altKey: true }}),
                    a('ArrowDown', 'ArrowDown', {{ shiftKey: true }}), a('Home', 'Home')];
        }})()""")
        self.assertEqual(['next_card', 'forward_five_cards', 'back_five_cards', 'first_card',
                          'last_card', None, 'next_card', None], list(got))
        sideways = self.v8.eval(f"""(function () {{
            var T = {table}, K = window.WamaKeys;
            return [K.action({{ code: 'ArrowLeft', key: 'ArrowLeft' }}, 'inspector_panel', T),
                    K.action({{ code: 'ArrowRight', key: 'ArrowRight' }}, 'inspector_panel', T),
                    K.action({{ code: 'ArrowRight', key: 'ArrowRight', ctrlKey: true }}, 'inspector_panel', T),
                    K.action({{ code: 'ArrowLeft', key: 'ArrowLeft', ctrlKey: true }}, 'inspector_panel', T)];
        }})()""")
        self.assertEqual(['card_left', 'card_right', 'five_cards_right', 'five_cards_left'], list(sideways))
        # Each action moves its way : sense, number of cells and axis, read from the panel's own table.
        moves = re.search(r'const CARD_MOVES = (\{.*?\});', panel, re.S).group(1)
        got = json.loads(self.v8.eval(
            f'JSON.stringify((function (m) {{ Object.keys(m).forEach(function (k) {{'
            f' if (m[k][1] === Infinity) m[k][1] = "edge"; }}); return m; }})({moves}))'))
        self.assertEqual({'previous_card': [-1, 1, 'y'], 'next_card': [1, 1, 'y'],
                          'card_left': [-1, 1, 'x'], 'card_right': [1, 1, 'x'],
                          'back_five_cards': [-1, 5, 'y'], 'forward_five_cards': [1, 5, 'y'],
                          'five_cards_left': [-1, 5, 'x'], 'five_cards_right': [1, 5, 'x'],
                          'first_card': [-1, 'edge'], 'last_card': [1, 'edge']}, got)
        self.assertEqual(set(got), set(json.loads(self.v8.eval(f'JSON.stringify({table})')).values())
                         - {'toggle_card', 'next_mark', 'previous_mark'},
                         'every move has its key, every key its move')

    #: A list of tiles WITHOUT an inspector panel (the cam_analyzer results, 2026-12-16) : two
    #: columns of three rows, tile 2 filtered out ; the real common keyboard dispatches the keys.
    TILES = '''
    (function () {
      var handlers = {};
      document.addEventListener = function (k, fn) { (handlers[k] = handlers[k] || []).push(fn); };
      document.removeEventListener = function () {};
      document.querySelector = function () { return null; };
      document.body = {}; document.documentElement = {}; document.activeElement = null;
      window.document = document; window.handlers = handlers;
    })();
    '''
    TILES_MOUNT = '''
    (function () {
      function classes() { var s = {}; return { add: function (c) { s[c] = 1; },
        remove: function (c) { delete s[c]; }, contains: function (c) { return !!s[c]; } }; }
      var tiles = [], list = { listeners: {}, attrs: {},
        setAttribute: function (k) { this.attrs[k] = 1; }, removeAttribute: function (k) { delete this.attrs[k]; },
        addEventListener: function (t, fn, capture) { this.listeners[t + (capture ? ':capture' : '')] = fn; },
        contains: function (x) { return !!x && (x === list || x.parent === list); },
        querySelectorAll: function () { return tiles; } };
      for (var i = 0; i < 6; i++) {
        var col = i % 2, row = Math.floor(i / 2);
        (function (i, col, row) {
          var t = { n: i, parent: list, classList: classes(), hidden: i === 2,
            matches: function () { return false; },
            closest: function (s) {
              if (s === '.wama-f-hors-filtre') return this.hidden ? this : null;
              return s === '.r' ? this : null; },
            getBoundingClientRect: function () { return { left: col * 100, right: col * 100 + 90,
              top: row * 50, bottom: row * 50 + 40, width: 90, height: 40 }; } };
          // tile 0 carries three marks (t0, t1, t2), the others none
          t.marks = i === 0 ? [0, 1, 2].map(function (k) { return { i: k, classList: classes(),
            closest: function (s) { return s === '.m' ? this : (s === '.r' ? t : null); } }; }) : [];
          t.querySelectorAll = function (s) { return s === '.m' ? this.marks : []; };
          t.contains = function (x) { return x === this || this.marks.indexOf(x) >= 0; };
          tiles.push(t);
        })(i, col, row);
      }
      window.tiles = tiles; window.seeked = []; window.marked = [];
      window.keys = window.WamaInspector.bindCardKeys({ container: list, cardSelector: '.r',
        onSelect: function (el) { window.seeked.push(el.n); },
        marks: window.withMarks ? '.m' : undefined,
        onMark: function (el, m) { window.marked.push(el.n + ':' + m.i); } });
      window.press = function (code, mods) {
        var e = Object.assign({ target: tiles[0], code: code, key: code, defaultPrevented: false,
          preventDefault: function () { this.defaultPrevented = true; } }, mods || {});
        (window.handlers.keydown || []).forEach(function (fn) { fn(e); });
        return e.defaultPrevented;
      };
      // A click in the list : the capture listener first, then — unless the page stops it, as a
      // mark chip does so as not to replay its tile's click — the bubbling one.
      window.clickOn = function (target, stopped) {
        var e = { target: target };
        if (list.listeners['click:capture']) list.listeners['click:capture'](e);
        if (!stopped && list.listeners.click) list.listeners.click(e);
      };
      // the hand : the last click is in the list (on tile 0), which also picks it
      (window.handlers.pointerdown || []).forEach(function (fn) { fn({ target: tiles[0] }); });
      window.clickOn(tiles[0], false);
    })();
    '''

    def _tiles(self):
        self.v8.eval(self.TILES)
        self.v8.eval((JS / 'wama-keys.js').read_text(encoding='utf-8'))
        self.v8.eval(self.TILES_MOUNT)

    def _now(self):
        return self.v8.eval('window.keys.current() ? window.keys.current().n : null')

    def test_a_list_without_inspector_walks_its_grid_with_the_same_keys(self):
        self._tiles()
        self.assertEqual(0, self._now(), 'a click picks the tile')
        self.assertTrue(self.v8.eval("window.press('ArrowRight')"))
        self.assertEqual(1, self._now(), '→ : the tile on the right')
        self.v8.eval("window.press('ArrowDown')")
        self.assertEqual(3, self._now(), '↓ : the tile below, same column')
        self.v8.eval("window.press('ArrowLeft')")
        self.assertEqual(1, self._now(), '← : back in the order, tile 2 filtered out is no stop')
        self.v8.eval("window.press('End', {ctrlKey: true})")
        self.assertEqual(5, self._now(), 'Ctrl+End : the last tile')
        self.v8.eval("window.press('Home', {ctrlKey: true})")
        self.assertEqual(0, self._now(), 'Ctrl+Home : the first tile')
        self.v8.eval("window.press('ArrowDown', {ctrlKey: true})")
        self.assertEqual(4, self._now(), 'Ctrl+↓ : down the rows, up to the last one')
        self.assertTrue(self.v8.eval("window.press('ArrowDown')"), 'at the edge the key stays taken')
        self.assertEqual(4, self._now())
        self.assertEqual([1, 3, 1, 5, 0, 4], list(self.v8.eval('window.seeked')), 'each pick tells the page')
        self.assertTrue(self.v8.eval('window.tiles[4].classList.contains("inspector-selected")'))
        self.assertFalse(self.v8.eval('window.tiles[0].classList.contains("inspector-selected")'))

    def test_tab_walks_the_marks_of_the_chosen_tile_and_leaves_tab_where_there_are_none(self):
        """2026-12-17 (Fabien) : the events of one card (t0, t1, t2…) by a combo — Tab / Shift+Tab,
        read through the panel's table (`next_mark`, `previous_mark`, declared with the `marks`
        option). A tile without marks, or a list mounted without them, leaves Tab to the browser."""
        self.v8.eval('window.withMarks = true;')
        self._tiles()
        self.assertTrue(self.v8.eval("window.press('Tab')"))
        self.v8.eval("window.press('Tab')")
        self.v8.eval("window.press('Tab')")
        self.assertTrue(self.v8.eval("window.press('Tab')"), 'past the last mark the key stays taken')
        self.v8.eval("window.press('Tab', {shiftKey: true})")
        self.assertEqual(['0:0', '0:1', '0:2', '0:1'], list(self.v8.eval('window.marked')))
        self.assertTrue(self.v8.eval('window.tiles[0].marks[1].classList.contains("inspector-mark-current")'))
        self.assertEqual(0, self._now(), 'the marks never leave the chosen tile')
        self.v8.eval("window.press('ArrowRight')")
        self.assertFalse(self.v8.eval('window.tiles[0].marks[1].classList.contains("inspector-mark-current")'),
                         'another tile : the mark of the previous one is let go')
        self.assertFalse(self.v8.eval("window.press('Tab')"), 'a tile without marks : Tab is the tabulation')

    def test_a_click_on_a_mark_picks_its_tile_even_when_the_page_stops_the_click(self):
        """Re-check of 2026-12-17 : the cam_analyzer's chip stops its click (its tile would replay a
        seek to its start) ; the list must still learn the tile and the mark, or the arrows and Tab
        go on from the previously chosen tile."""
        self.v8.eval('window.withMarks = true;')
        self._tiles()
        self.v8.eval("window.press('ArrowRight')")
        self.assertEqual(1, self._now())
        self.v8.eval('window.clickOn(window.tiles[0].marks[1], true)')
        self.assertEqual(0, self._now(), "the chip's tile is the chosen one")
        self.assertTrue(self.v8.eval('window.tiles[0].marks[1].classList.contains("inspector-mark-current")'))
        self.assertTrue(self.v8.eval("window.press('Tab')"))
        self.assertEqual(['0:2'], list(self.v8.eval('window.marked')), 'Tab goes on from the clicked mark')

    def test_counter_proof_without_the_marks_option_tab_is_never_taken(self):
        self.v8.eval('window.withMarks = false;')
        self._tiles()
        self.assertFalse(self.v8.eval("window.press('Tab')"))
        self.assertEqual([], list(self.v8.eval('window.marked')))

    def test_counter_proof_space_stays_to_the_page_and_escape_lets_the_arrows_go(self):
        self._tiles()
        self.assertFalse(self.v8.eval("window.press('Space')"), 'no onActivate : Space is not taken')
        self.assertTrue(self.v8.eval("window.press('Escape')"))
        self.assertIsNone(self._now())
        self.assertFalse(self.v8.eval("window.press('ArrowDown')"), 'nothing picked : the arrows go elsewhere')


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class OneFaceSwitchTest(SimpleTestCase):
    """The face switch is built ONCE (`WamaMediaPreview.sidesBar`) for the panel and the viewer —
    the panel had its own copy, without the « Pendant » face."""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM + FAKE_ELEMENTS)
        self.v8.eval((JS / 'media-preview.js').read_text(encoding='utf-8'))

    def _keys(self, face):
        return list(self.v8.eval(f'window.WamaMediaPreview.faceButtons({json.dumps(face)})'
                                 f'.map(function (b) {{ return b.key; }})'))

    def test_the_faces_in_chronological_order(self):
        sides = {'has_input': True, 'has_output': True, 'comparable': True, 'has_during': True,
                 'faces': [{'key': 'detect', 'label': 'Détection'}]}
        self.assertEqual(['input', 'detect', 'during', 'compare', 'output'],
                         self._keys({'side': 'output', 'sides': sides}))

    def test_a_face_exists_only_when_its_content_does(self):
        self.assertEqual(['input', 'output'],
                         self._keys({'sides': {'has_input': True, 'has_output': True}}))
        self.assertEqual(['input', 'during'], self._keys({'side': 'during', 'sides': {'has_input': True}}),
                         'the PENDING face being shown is offered, output or not')
        self.assertEqual(['input'], self._keys({'sides': {'has_input': True, 'comparable': True}}),
                         'Compare needs an output')
        self.assertEqual([], self._keys({}))

    def test_the_bar_routes_its_clicks_and_marks_the_shown_face(self):
        out = self.v8.eval("""(function () {
            var went = [], compared = 0;
            var face = {side: 'output', sides: {has_input: true, has_output: true, comparable: true}};
            var bar = window.WamaMediaPreview.sidesBar(face, {
                go: function (k) { went.push(k); }, compare: function () { compared++; }});
            bar.children.forEach(function (b) { b.listeners.click(); });
            return [bar.children.map(function (b) { return b.attrs['data-side']; }),
                    bar.children.map(function (b) { return / is-active$/.test(b.className)
                                                           && b.attrs['aria-selected'] === 'true'; }),
                    went, compared, bar.attrs.role, bar.children.map(function (b) { return b.attrs.role; })];
        })()""")
        self.assertEqual(['input', 'compare', 'output'], list(out[0]))
        self.assertEqual([False, False, True], list(out[1]), 'the face shown is the active tab')
        self.assertEqual('tablist', out[4])
        self.assertEqual(['tab'] * 3, list(out[5]))
        self.assertEqual(['input', 'output'], list(out[2]))
        self.assertEqual(1, out[3])

    def test_the_playback_follows_the_face(self):
        """Asked by Fabien (2026-10-15) : switching from the Entry to the Detection then the Output of
        a video restarted it from 0 ; and the audio of the side panel (a player OUTSIDE the DOM) went
        on playing, unseen, once its face was left. The clock is taken (the medium STOPS), and given
        to the medium of the face shown — the same item only ; a face without medium keeps it."""
        out = self.v8.eval("""(function () {
            var P = window.WamaMediaPreview;
            var medium = function (t, paused) { var m = {currentTime: t, paused: paused, ended: false, readyState: 4,
                duration: 60, played: 0, pause: function () { m.paused = true; },
                play: function () { m.played++; m.paused = false; return {catch: function () {}}; }}; return m; };
            var host = function (m) { return {querySelector: function (sel) {
                return (m && sel.indexOf('video') >= 0) ? m : null; }}; };
            var old = medium(12.5, false);
            var clock = P.takeClock(host(old), '/p/1/', null);
            var text = P.takeClock(host(null), '/p/1/', clock);            // left for a text face
            var next = medium(0, true), other = medium(0, true);
            P.giveClock(host(next), clock, '/p/1/');
            P.giveClock(host(other), clock, '/p/2/');                     // another item
            return [clock, old.paused, text, next.currentTime, next.played, other.currentTime, other.played,
                    P.takeClock(host(null), '/p/1/', null)];
        })()""")
        self.assertEqual({'base': '/p/1/', 'time': 12.5, 'playing': True}, dict(out[0]))
        self.assertTrue(out[1], 'the medium left is stopped')
        self.assertEqual({'base': '/p/1/', 'time': 12.5, 'playing': False}, dict(out[2]),
                         'a face without medium keeps the position, paused')
        self.assertEqual([12.5, 1], [out[3], out[4]], 'the next face resumes where the first one was')
        self.assertEqual([0, 0], [out[5], out[6]], 'never from one item to another')
        self.assertIsNone(out[7])
        # 2026-11-19 (Fabien : « l'aperçu ouvert en modale ne garde pas les sélections de l'aperçu de
        # la card ») : a host with the COMMON player AND an `<audio>` in the DOM — the player plays
        # its playback copy, the element is not what is heard. Measured : 1.5 s against 0.999 s, and
        # the element was the one taken.
        both = self.v8.eval("""(function () {
            var P = window.WamaMediaPreview;
            var heard = {currentTime: 1.5, paused: false, ended: false, pause: function () { heard.paused = true; }};
            var stale = {currentTime: 0.999, paused: true, ended: false, pause: function () {}};
            window.WamaAudioPlayer = {current: function (id) { return id === 'card7' ? heard : null; }};
            var host = {querySelector: function (sel) {
                if (sel.indexOf('wama-audio-player') >= 0) return {id: 'audioPlayer_card7'};
                if (sel.indexOf('video') >= 0) return stale;
                return null; }};
            return [P.takeClock(host, '/p/7/', null), heard.paused];
        })()""")
        self.assertEqual({'base': '/p/7/', 'time': 1.5, 'playing': True}, dict(both[0]),
                         'the common player is the one heard')
        self.assertTrue(both[1], 'and it is the one stopped')
        script = (JS / 'media-preview.js').read_text(encoding='utf-8')
        self.assertIn('const held = _heldBy(indicatorEl, _itemAddress(endpoint));', script,
                      'the card opens the viewer with what its preview holds')
        self.assertIn('_openHeld(m, _heldBy(host, baseUrl), function (m) {', script,
                      'and so does a face viewer (panel, assistant exchange)')
        self.assertIn('host = _previewHolder(host, base);', script,
                      'the name of the input file opens with what the preview of its card holds (2026-12-09)')
        # …and with the face that preview shows (Comparer), unless the link names its own side.
        self.assertIn("const holder = /[?&]side=/.test(String(endpoint)) ? indicatorEl : "
                      "((held && held.host) || indicatorEl);", script)
        self.assertIn("const face = holder && holder.getAttribute ? holder.getAttribute('data-preview-face') : null;",
                      script)

    def test_the_playback_follows_the_face_on_the_axis(self):
        """Since 2026-11-05 a video of the preview FOLLOWS a time axis (`playOnAxis`), the only clock,
        like a video of the Data world : the clock taken from a face is its AXIS's (time, state —
        the axis pauses), and the next face's axis receives it as a command."""
        self.v8.eval('window.requestAnimationFrame = function () { return 1; };'
                     'window.cancelAnimationFrame = function () {};'
                     + (JS / 'wama-axis.js').read_text(encoding='utf-8'))
        out = self.v8.eval("""(function () {
            var P = window.WamaMediaPreview;
            function video() {
                var v = {tagName: 'VIDEO', currentTime: 0, duration: 60, paused: true, ended: false,
                         readyState: 4, seeking: false, playbackRate: 1, attrs: {}, on: {},
                         addEventListener: function (k, fn) { (v.on[k] = v.on[k] || []).push(fn); },
                         removeEventListener: function () {},
                         setAttribute: function (k, x) { v.attrs[k] = String(x); },
                         getAttribute: function (k) { return k in v.attrs ? v.attrs[k] : null; },
                         hasAttribute: function (k) { return k in v.attrs; },
                         removeAttribute: function (k) { delete v.attrs[k]; },
                         play: function () { v.paused = false; return null; },
                         pause: function () { v.paused = true; }};
                return v;
            }
            function host(v) { return {querySelector: function (sel) {
                return sel === '[data-wama-axis]' ? v : null; }}; }
            var a = video(), b = video();
            P.playOnAxis(a, [{el: a}]);
            var axisA = P.axisOf(host(a)), picks = {track: 'work.parts', ranks: [1]};
            axisA.setSelection([[10, 20]], picks); axisA.setLoop(true);
            axisA.seek(12.5); axisA.play();
            var clock = P.takeClock(host(a), '/p/1/', null);
            P.playOnAxis(b, [{el: b}]);
            P.giveClock(host(b), clock, '/p/1/');
            var axisB = P.axisOf(host(b));
            // 2026-12-09 : the SELECTION follows (card ↔ viewer ↔ full screen), with what produced it,
            // and the loop — even at the start of the media, where nothing else would be given.
            var c = video(); P.playOnAxis(c, [{el: c}]);
            var start = {base: '/p/1/', time: 0, playing: false, selection: [[1, 2]], picks: null, looping: false};
            P.giveClock(host(c), start, '/p/1/');
            return [{base: clock.base, time: clock.time, playing: clock.playing}, axisA.playing(), a.paused,
                    axisB.time(), axisB.playing(), b.currentTime, b.paused, axisA === axisB,
                    JSON.stringify([axisB.selection(), axisB.selectionPicks() === picks, axisB.looping(),
                                    P.axisOf(host(c)).selection()])];
        })()""")
        out = list(out)
        self.assertEqual({'base': '/p/1/', 'time': 12.5, 'playing': True}, dict(out[0]))
        self.assertEqual([[[10, 20]], True, True, [[1, 2]]], json.loads(out[8]),
                         'the selection, what produced it and the loop follow from one axis to the next')
        self.assertEqual([False, True], out[1:3], 'the face left: its axis and its video stop')
        self.assertEqual([12.5, True, 12.5, False], out[3:7], 'the next face resumes on its own axis')
        self.assertFalse(out[7], 'one axis per face shown')

    def test_a_sound_of_the_viewer_follows_the_axis_too(self):
        """2026-11-16 (step 3 of the time-axis route) : the sound the viewer shows is played by the
        common player, and FOLLOWS an axis like a video — so the transport keys of the viewer hold
        for it. It keeps the time and the state it had (the face before may have given them back),
        and the axis plays it through the player (its exclusive playback)."""
        self.v8.eval('window.requestAnimationFrame = function () { return 1; };'
                     'window.cancelAnimationFrame = function () {};'
                     + (JS / 'wama-axis.js').read_text(encoding='utf-8'))
        out = self.v8.eval("""(function () {
            var P = window.WamaMediaPreview;
            var a = {tagName: 'AUDIO', currentTime: 12.5, duration: 60, paused: false, ended: false,
                     readyState: 4, seeking: false, playbackRate: 1, volume: 1, muted: false, on: {},
                     addEventListener: function (k, fn) { (a.on[k] = a.on[k] || []).push(fn); },
                     removeEventListener: function () {},
                     play: function () { a.paused = false; return null; },
                     pause: function () { a.paused = true; }};
            var calls = {play: 0, seek: []};
            var W = window.WamaAudioPlayer = {getAudio: function (id) { return id === 'modal-audio' ? a : null; },
                play: function () { calls.play++; a.paused = false; return a; },
                seek: function (id, t) { calls.seek.push(t); a.currentTime = t; },
                // the player's own attach (`follow`, kept by tests_audio_player_js)
                follow: function (id, axis) { return axis.attach(a, {
                    play: function () { return W.play(id); }, seek: function (t) { W.seek(id, t); }}); }};
            var holder = {isConnected: true, attrs: {},
                          setAttribute: function (k, v) { holder.attrs[k] = v; }};
            var axis = P.soundOnAxis(holder, 'modal-audio');
            var loose = P.soundOnAxis({isConnected: false, setAttribute: function () {}}, 'modal-audio');
            var none = P.soundOnAxis(holder, 'other');
            var r = [axis.medias().length, axis.time(), axis.playing(), 'data-wama-axis' in holder.attrs,
                     P.axisOf(holder) === axis, loose, none];
            axis.pause(); axis.seek(30);
            r.push(a.paused, calls.seek[calls.seek.length - 1]);
            axis.play(); r.push(calls.play > 0);
            return r;
        })()""")
        out = list(out)
        self.assertEqual([1, 12.5, True, True, True], out[:5],
                         'on an axis held by the face, at the time and in the state it had')
        self.assertEqual([None, None], out[5:7], 'not in the page, or no such player : no axis')
        self.assertEqual([True, 30], out[7:9], 'the axis pauses it and places it through the player')
        self.assertTrue(out[9], 'and plays it through the player (exclusive playback)')

    def test_a_video_of_the_viewer_has_the_thin_strip_instead_of_its_native_controls(self):
        """2026-11-16 (step 3) : the video shown in the viewer loses its native controls ; the thin
        strip of the common transport takes their place, on the axis held by its box, WITHOUT
        registering keys on the page (the viewer gives them, a layer). A click on the picture plays
        or pauses, as the native controls did — the attach carries it (`toggle`), one listener, not
        a second one written here. No transport module : the native controls stay, and do it."""
        self.v8.eval('window.requestAnimationFrame = function () { return 1; };'
                     'window.cancelAnimationFrame = function () {};'
                     + (JS / 'wama-axis.js').read_text(encoding='utf-8'))
        out = list(self.v8.eval("""(function () {
            var P = window.WamaMediaPreview, mounted = [];
            function video() { var v = {tagName: 'VIDEO', currentTime: 0, duration: 60, paused: true,
                ended: false, readyState: 4, seeking: false, playbackRate: 1, volume: 1, muted: false,
                controls: false, on: {},
                addEventListener: function (k, fn) { (v.on[k] = v.on[k] || []).push(fn); },
                removeEventListener: function () {},
                play: function () { v.paused = false; return null; },
                pause: function () { v.paused = true; }}; return v; }
            window.WamaTransport = {mount: function (host, cfg) { mounted.push(cfg); }};
            var v = video(), box = P.videoWithStrip(v), axis = P.axisOf(box);
            var r = [v.controls, !!axis, axis ? axis.medias().length : -1, mounted.length,
                     mounted[0].keys, mounted[0].axis === axis,
                     JSON.stringify(mounted[0].options), box.children.length];
            v.on.click[0](); r.push(axis.playing());
            v.on.click[0](); r.push(axis.playing());
            r.push(v.on.click.length);
            delete window.WamaTransport;
            var bare = video(), bareBox = P.videoWithStrip(bare), bareAxis = P.axisOf(bareBox);
            r.push(bare.controls);
            bare.on.click.forEach(function (fn) { fn(); }); r.push(bareAxis.playing());
            return r;
        })()"""))
        self.assertEqual([False, True, 1, 1, False, True], out[:6],
                         'no native controls ; the strip on the axis of its box, keys left to the viewer')
        self.assertEqual({'strip': True, 'step': True, 'reverse': True, 'stop': True,
                          'position': True, 'volume': True}, json.loads(out[6]),
                         'the commands of the native controls (play, position, time, speed, volume) and more')
        self.assertEqual(2, out[7], 'the video, then its strip')
        self.assertEqual([True, False], out[8:10], 'a click on the picture plays, then pauses')
        self.assertEqual(1, out[10], 'one listener : the gesture is not written twice')
        self.assertTrue(out[11], 'without the transport module the native controls stay')
        self.assertFalse(out[12], 'and the click is theirs : no second toggle from the axis')

    def test_full_screen_of_an_item_is_the_viewer_enlarged_on_the_face_shown(self):
        """2026-12-09 (Fabien : « que l'onglet suive en card, modale et plein écran ») : the ⛶ under
        the medium of an ITEM opens the viewer at full screen from the preview that holds it (its
        face viewer, which knows the face shown — Comparer included) ; inside the viewer it enlarges
        it or gives it back its size. Elsewhere (a gallery, a bare page) it says no : the browser's
        own full screen stays with the caller. The browser's full screen of the box showed the video
        and its strip, without the tabs nor the time zone."""
        out = list(self.v8.eval("""(function () {
            var P = window.WamaMediaPreview, opened = 0;
            var host = {_wamaFaceViewer: {open: function () { opened++; }}, parentNode: null};
            var box = {parentNode: {parentNode: host}, closest: function () { return null; }};
            var r = [P.fullViewer(box), opened];
            var dialog = {classList: classList()};
            var modal = {querySelector: function (s) { return s === '.modal-dialog' ? dialog : null; },
                         querySelectorAll: function () { return []; }};
            var inViewer = {closest: function (s) { return s === '#wamaMediaPreviewModal' ? modal : null; }};
            r.push(P.fullViewer(inViewer), dialog.classList.contains('modal-fullscreen'));
            r.push(P.fullViewer(inViewer), dialog.classList.contains('modal-fullscreen'));
            r.push(P.fullViewer({parentNode: {parentNode: null}, closest: function () { return null; }}));
            return r;
        })()"""))
        self.assertEqual([True, 1], out[:2], 'from a card or the panel : its viewer opens it')
        self.assertEqual([True, True, True, False], out[2:6], 'in the viewer : enlarged, then its size back')
        self.assertFalse(out[6], 'outside an item : the browser full screen stays with the caller')
        script = (JS / 'media-preview.js').read_text(encoding='utf-8')
        self.assertIn("if (data._face === 'compare' && data._baseUrl && data.sides && data.sides.comparable)",
                      script, 'a preview showing Comparer opens the viewer on Comparer')

    def test_a_sound_has_the_same_strip_and_is_attached_only_when_it_first_plays(self):
        """2026-12-08 (Fabien : under a temporal medium, always its transport, then the time zone —
        a sound had only its player's play button) : a sound gets the strip a video gets, on an axis
        held by its box. Its player is prepared (the file fetched) only when the axis first plays or
        a view asks for the axis (`faceAxis`, the time zone) : mounting a queue of sounds fetches
        nothing. No transport module : the player alone, as before."""
        self.v8.eval('window.requestAnimationFrame = function () { return 1; };'
                     'window.cancelAnimationFrame = function () {};'
                     + (JS / 'wama-axis.js').read_text(encoding='utf-8'))
        out = list(self.v8.eval("""(function () {
            var P = window.WamaMediaPreview, mounted = [], prepared = [];
            var a = {tagName: 'AUDIO', currentTime: 0, duration: 60, paused: true, ended: false,
                     readyState: 4, seeking: false, playbackRate: 1, volume: 1, muted: false, on: {},
                     addEventListener: function (k, fn) { (a.on[k] = a.on[k] || []).push(fn); },
                     removeEventListener: function () {},
                     play: function () { a.paused = false; return null; },
                     pause: function () { a.paused = true; }};
            var W = window.WamaAudioPlayer = {
                getAudio: function (id) { prepared.push(id); return a; },
                play: function () { a.paused = false; return a; }, seek: function (id, t) { a.currentTime = t; },
                follow: function (id, axis) { return axis.attach(a, {
                    play: function () { return W.play(id); }, seek: function (t) { W.seek(id, t); }}); }};
            window.WamaTransport = {mount: function (host, cfg) { mounted.push(cfg); }};
            var player = document.createElement('div');
            var box = P.soundWithStrip(player, 'card7', {duration: '42.5'}, true);
            box.isConnected = true;
            var axis = P.axisOf(box);
            var r = [box.children.length, box.children[0] === player, JSON.stringify(mounted[0].options),
                     mounted[0].keys, mounted[0].axis === axis, axis.duration(), prepared.length,
                     axis.medias().length];
            axis.play();
            r.push(prepared.join(','), axis.medias().length, a.paused);
            var other = P.soundWithStrip(document.createElement('div'), 'modal-audio', {}, false);
            other.isConnected = true;
            r.push(P.faceAxis(other) === P.axisOf(other), prepared.join(','), JSON.stringify(mounted[1].options));
            delete window.WamaTransport;
            r.push(P.soundWithStrip(document.createElement('div'), 'bare', {}, true));
            return r;
        })()"""))
        self.assertEqual([2, True], out[:2], 'the player, then its strip')
        self.assertEqual({'strip': True, 'position': True, 'volume': True}, json.loads(out[2]),
                         'in a card or the panel : the inline strip of a video')
        self.assertEqual([False, True, 42.5, 0, 0], out[3:8],
                         'keys left to the host, on the axis of its box, the duration the server said ; '
                         'nothing prepared, nothing attached before a start')
        self.assertEqual(['card7', 1, False], out[8:11], 'the strip plays : the sound joins the axis and plays')
        self.assertEqual([True, 'card7,modal-audio'], out[11:13], 'a view asking for the axis attaches it')
        self.assertEqual({'strip': True, 'step': True, 'reverse': True, 'stop': True,
                          'position': True, 'volume': True}, json.loads(out[13]), 'the viewer : its strip')
        self.assertIsNone(out[14], 'without the transport module : no strip, the player alone')

    def test_a_sound_of_a_card_or_of_the_panel_joins_an_axis_when_it_first_starts(self):
        """The common player announces the first start of a sound nobody put on an axis
        (`wama:audio-started`) ; the preview then holds an axis on its box. A sound inside a
        holder that already has an axis (the viewer) is left alone, and nothing is created
        before a start — mounting a queue costs no axis."""
        from py_mini_racer import MiniRacer
        v8 = MiniRacer()
        v8.eval(FAKE_DOM + FAKE_ELEMENTS + 'var docOn = {};'
                'document.addEventListener = function (k, fn) { docOn[k] = fn; };'
                'window.requestAnimationFrame = function () { return 1; };'
                'window.cancelAnimationFrame = function () {};'
                + (JS / 'wama-axis.js').read_text(encoding='utf-8'))
        v8.eval((JS / 'media-preview.js').read_text(encoding='utf-8'))
        out = list(v8.eval("""(function () {
            var P = window.WamaMediaPreview, followed = [];
            var a = {tagName: 'AUDIO', currentTime: 0, duration: 60, paused: false, ended: false,
                     readyState: 4, seeking: false, playbackRate: 1, volume: 1, muted: false,
                     addEventListener: function () {}, removeEventListener: function () {},
                     play: function () { a.paused = false; return null; },
                     pause: function () { a.paused = true; }};
            window.WamaAudioPlayer = {getAudio: function () { return a; },
                play: function () { return a; }, seek: function () {},
                follow: function (id, axis) { followed.push(id); return axis.attach(a, {}); }};
            var box = function (held) { var b = {isConnected: true, attrs: {},
                setAttribute: function (k, v) { b.attrs[k] = v; },
                closest: function () { return held ? {} : null; }}; return b; };
            var card = box(false), inViewer = box(true);
            var before = typeof docOn['wama:audio-started'];
            docOn['wama:audio-started']({target: inViewer, detail: {id: 'modal-audio'}});
            var skipped = followed.length;
            docOn['wama:audio-started']({target: card, detail: {id: '7'}});
            var axis = P.axisOf(card);
            return [before, skipped, followed.join(','), !!axis, axis ? axis.medias().length : -1,
                    axis ? axis.playing() : null, P.axisOf(inViewer) === null];
        })()"""))
        self.assertEqual('function', out[0], 'the preview listens to the first start of a sound')
        self.assertEqual(0, out[1], 'a sound inside a holder that has its axis is left alone')
        self.assertEqual(['7', True, 1, True, True], out[2:],
                         'the sound of the card follows an axis held by its box, still playing')

    def test_the_viewer_width_follows_what_it_shows(self):
        """A media takes the room, a text keeps a reading width, a sound stays narrow (2026-10-14 :
        the viewer was 800 px whatever it showed)."""
        kinds = self.v8.eval("""(function () {
            var k = window.WamaMediaPreview.viewerKind;
            return [k({mime_type: 'image/png'}), k({mime_type: 'video/mp4'}), k({mime_type: 'application/pdf'}),
                    k({mime_type: 'text/html'}), k({mime_type: 'model/gltf-binary'}), k({side: 'compare'}),
                    k({mime_type: 'text/plain'}), k({content: 'x'}), k({mime_type: 'text/csv'}),
                    k({mime_type: 'audio/wav'}), k({})];
        })()""")
        self.assertEqual(['media'] * 6 + ['text'] * 3 + ['audio', 'media'], list(kinds))

    def test_compare_is_titled_by_the_two_files_it_confronts(self):
        """The title kept the face shown before (the entry, or « 4 fichiers ») — 2026-10-13."""
        out = self.v8.eval("""(function () {
            var t = window.WamaMediaPreview.compareTitle;
            return [t({name: 'source.jpg'}, {name: 'floutee.jpg'}), t({}, null)];
        })()""")
        self.assertEqual(['source.jpg ↔ floutee.jpg', 'Entrée ↔ Sortie'], list(out))

    def test_the_panel_and_the_viewer_have_their_own_density(self):
        out = self.v8.eval("""(function () {
            var P = window.WamaMediaPreview, face = {sides: {has_input: true, has_output: true}};
            var panel = P.sidesBar(face, {compact: true}), viewer = P.sidesBar(face, {});
            return [panel.className, viewer.className, panel.children[0].attrs['data-label'],
                    P.sidesBar({sides: {has_input: true}}, {}) === null];
        })()""")
        self.assertIn('is-compact', out[0])
        self.assertNotIn('is-compact', out[1])
        self.assertEqual('Entrée', out[2], 'the name an icon shows on hover once the row is condensed')
        self.assertTrue(out[3], 'one face : nothing to switch between, no bar')

    def test_a_row_too_narrow_keeps_the_icons_and_the_active_name(self):
        """Asked by Fabien (2026-10-14) : in the side panel the row of faces did not fit (« Résumé »
        cut at 280 px). When the names do not fit, the row CONDENSES (icons, the active tab keeps its
        name) ; when even that overflows, it scrolls ; widened again, it shows every name."""
        out = self.v8.eval("""(function () {
            var observed = [];
            window.ResizeObserver = function (fn) { this.observe = function (el) { observed.push([fn, el]); }; };
            var face = {side: 'output', sides: {has_input: true, has_output: true,
                        faces: [{key: 'transcribe', label: 'Transcription'}]}};
            var bar = window.WamaMediaPreview.sidesBar(face, {compact: true});
            var set = {};
            bar.classList = {add: function () { for (var i = 0; i < arguments.length; i++) set[arguments[i]] = 1; },
                             remove: function () { for (var i = 0; i < arguments.length; i++) delete set[arguments[i]]; },
                             contains: function (c) { return !!set[c]; }};
            // Natural widths : 300 px with every name, 150 px condensed.
            Object.defineProperty(bar, 'scrollWidth', {get: function () { return set['is-condensed'] ? 150 : 300; }});
            bar.querySelector = function () { return {offsetLeft: 40, offsetWidth: 90}; };
            var measure = observed[0][0], states = [];
            [400, 260, 120, 500].forEach(function (w) {
                bar.clientWidth = w; measure();
                states.push([!!set['is-condensed'], !!set['is-scrolling']]);
            });
            delete window.ResizeObserver;
            return [observed.length, observed[0][1] === bar, states];
        })()""")
        self.assertEqual(1, out[0])
        self.assertTrue(out[1], 'the row watches its own width')
        self.assertEqual([[False, False], [True, False], [True, True], [False, False]],
                         [list(s) for s in out[2]])


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class ViewerTransportKeysTest(SimpleTestCase):
    """Fabien (2026-11-03) : « on a généralisé les raccourcis clavier, mais les touches jkl ne
    s'appliquent pas à la preview ». The viewer is a LAYER of the common keyboard : open, it alone
    hears the keys — and it took only ←/→/↑/↓/Échap. Since 2026-11-05 it passes the transport keys
    it does not take to the axis of what it shows (`WamaAxis.keys`), the same transport as a
    surface's. Played here through the REAL dispatcher (`wama-keys.js`) and the real axis."""

    def setUp(self):
        from py_mini_racer import MiniRacer

        from wama.common.utils.volet import page_controls_config
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM + """
            var keyListeners = [], open = true, shown = null;
            window.document = document;                     // the dispatcher listens on it
            document.addEventListener = function (k, fn) { if (k === 'keydown') keyListeners.push(fn); };
            document.removeEventListener = function () {};
            window.requestAnimationFrame = function () { return 1; };
            window.cancelAnimationFrame = function () {};
            var container = {querySelector: function (sel) { return sel === '[data-wama-axis]' ? shown : null; }};
            var modal = {classList: {contains: function (c) { return c === 'show' && open; }},
                         querySelector: function (sel) { return sel === '.preview-container' ? container : null; }};
            // The block every page serves (`volet.page_controls_config`, base.html) : the viewer reads
            // its transport preset there since 2026-12-12 (`part_keys`, no copy in its script).
            var pageControls = {textContent: PAGE_CONTROLS};
            document.getElementById = function (id) {
                return id === 'wamaMediaPreviewModal' ? modal : id === 'wama-page-controls' ? pageControls : null; };
            document.querySelector = function (sel) { return sel === '.modal.show' && open ? modal : null; };
        """.replace('PAGE_CONTROLS', json.dumps(json.dumps(page_controls_config()))))
        for name in ('wama-keys.js', 'wama-axis.js', 'wama-shuttle.js', 'media-preview.js'):
            self.v8.eval((JS / name).read_text(encoding='utf-8'))

    def test_the_open_viewer_passes_the_transport_keys_to_the_axis_it_shows(self):
        out = self.v8.eval("""(function () {
            function press(code, key) {
                var e = {code: code, key: key, target: {}, ctrlKey: false, metaKey: false, altKey: false,
                         shiftKey: false, defaultPrevented: false,
                         preventDefault: function () { e.defaultPrevented = true; }};
                keyListeners.forEach(function (fn) { fn(e); });
                return e.defaultPrevented;
            }
            var v = {tagName: 'VIDEO', currentTime: 0, duration: 60, paused: true, ended: false,
                     readyState: 4, seeking: false, playbackRate: 1, attrs: {},
                     addEventListener: function () {}, removeEventListener: function () {},
                     setAttribute: function (k, x) { v.attrs[k] = String(x); },
                     getAttribute: function (k) { return k in v.attrs ? v.attrs[k] : null; },
                     hasAttribute: function (k) { return k in v.attrs; },
                     removeAttribute: function (k) { delete v.attrs[k]; },
                     play: function () { v.paused = false; return null; },
                     pause: function () { v.paused = true; }};
            var none = press('KeyL', 'l');                     // nothing shown on an axis : not taken
            shown = v; window.WamaMediaPreview.playOnAxis(v, [{el: v}]);
            var axis = v._wamaAxis, r = {none: none};
            r.space = [press('Space', ' '), axis.playing(), !v.paused];
            r.space2 = [press('Space', ' '), axis.playing()];
            r.L = [press('KeyL', 'l'), axis.playing(), axis.rate()];
            r.LL = [press('KeyL', 'l'), axis.rate()];
            r.K = [press('KeyK', 'k'), axis.playing()];
            r.J = [press('KeyJ', 'j'), axis.rate(), v.paused];
            press('KeyK', 'k'); axis.seek(30);
            r.home = [press('Home', 'Home'), axis.time()];
            open = false;
            r.closed = press('KeyL', 'l');
            return r;
        })()""")
        self.assertFalse(out['none'], 'no axis shown : the key is left alone')
        self.assertEqual([True, True, True], list(out['space']), 'Space plays the video shown')
        self.assertEqual([True, False], list(out['space2']))
        self.assertEqual([True, True, 1], list(out['L']), 'L : the shuttle, forward')
        self.assertEqual([True, 1.25], list(out['LL']), 'L again : one notch faster')
        self.assertEqual([True, False], list(out['K']), 'K : stop')
        self.assertEqual([True, -1, True], list(out['J']), 'J : backward, the video silent')
        self.assertEqual([True, 0], list(out['home']))
        self.assertFalse(out['closed'], 'closed, the viewer takes nothing')

    def test_while_playing_left_and_right_go_to_the_transport_and_up_and_down_keep_browsing(self):
        """2026-11-14 (Fabien, 12/11 : « ne laisser que les touches haut/bas pour la navigation
        preview lorsque le transport est en cours d'utilisation, sinon laisser toutes les flèches
        en navigation ») — at rest the four arrows browse, as before ; while the medium PLAYS,
        ←/→ jump in it and ↑/↓ still browse. The arrows of the numeric pad browse too (the old
        code read the key produced, not its place)."""
        out = self.v8.eval("""(function () {
            function press(code, key) {
                var e = {code: code, key: key, target: {}, ctrlKey: false, metaKey: false, altKey: false,
                         shiftKey: false, defaultPrevented: false,
                         preventDefault: function () { e.defaultPrevented = true; }};
                keyListeners.forEach(function (fn) { fn(e); });
                return e.defaultPrevented;
            }
            var v = {tagName: 'VIDEO', currentTime: 0, duration: 60, paused: true, ended: false,
                     readyState: 4, seeking: false, playbackRate: 1, attrs: {},
                     addEventListener: function () {}, removeEventListener: function () {},
                     setAttribute: function (k, x) { v.attrs[k] = String(x); },
                     getAttribute: function (k) { return k in v.attrs ? v.attrs[k] : null; },
                     hasAttribute: function (k) { return k in v.attrs; },
                     removeAttribute: function (k) { delete v.attrs[k]; },
                     play: function () { v.paused = false; return null; },
                     pause: function () { v.paused = true; }};
            shown = v; window.WamaMediaPreview.playOnAxis(v, [{el: v}]);
            var axis = v._wamaAxis, r = {};
            axis.seek(10);
            r.rest = [press('ArrowRight', 'ArrowRight'), axis.time()];
            r.numpad = [press('Numpad6', 'ArrowRight'), axis.time()];
            press('Space', ' ');
            r.right = [press('ArrowRight', 'ArrowRight'), axis.time()];
            r.left = [press('ArrowLeft', 'ArrowLeft'), axis.time()];
            r.up = [press('ArrowUp', 'ArrowUp'), axis.time(), axis.playing()];
            press('Space', ' ');
            r.restAgain = [press('ArrowLeft', 'ArrowLeft'), axis.time(), axis.playing()];
            // 2026-12-08 (Fabien : « les raccourcis appartiennent aux briques fondamentales ») : the
            // viewer CONTAINS the transport, so an override of the transport's keys (an account's)
            // reaches it — and what the transport no longer takes falls back to browsing.
            window.WamaKeys.remap('media_transport', {jump_forward: []});
            press('Space', ' ');
            r.overridden = [press('ArrowRight', 'ArrowRight'), axis.time(), axis.playing()];
            window.WamaKeys.remap('media_transport', {jump_forward: ['KeyX']});
            r.moved = [press('KeyX', 'x'), axis.time()];
            window.WamaKeys.remap('media_transport', null);
            r.restored = [press('ArrowRight', 'ArrowRight'), axis.time()];
            return r;
        })()""")
        self.assertEqual([True, 10], list(out['rest']), 'at rest → browses, the time does not move')
        self.assertEqual([True, 10], list(out['numpad']))
        self.assertEqual([True, 15], list(out['right']), 'playing → jumps forward')
        self.assertEqual([True, 10], list(out['left']))
        self.assertEqual([True, 10, True], list(out['up']), 'playing, ↑ still browses')
        self.assertEqual([True, 10, False], list(out['restAgain']), 'paused again → browses again')
        self.assertEqual([True, 10, True], list(out['overridden']),
                         'the transport has no → any more : → browses, the time does not jump')
        self.assertEqual([True, 15], list(out['moved']), 'the action follows its new key into the viewer')
        self.assertEqual([True, 20], list(out['restored']), 'the defaults back : → jumps again')

    def test_a_preview_in_the_page_hears_the_transport_keys_when_it_has_the_hand(self):
        """2026-12-07 (Fabien : « les raccourcis de lecture ne fonctionnent pas dans la preview (jkl)
        […] tous les raccourcis du transport utilisables dans n'importe quelle preview
        temporelle ») : out of the viewer, a preview set IN the page — a card, the side panel, the
        assistant's exchange, all built by `faceViewer` — hears the transport keys when it has the
        hand (the focus or the last click inside it), and only it ; a host gone from the page lets
        its keys go."""
        out = self.v8.eval("""(function () {
            open = false;                                   // the viewer is closed
            function video() {
                var v = {tagName: 'VIDEO', currentTime: 0, duration: 60, paused: true, ended: false,
                         readyState: 4, seeking: false, playbackRate: 1, attrs: {},
                         addEventListener: function () {}, removeEventListener: function () {},
                         setAttribute: function (k, x) { v.attrs[k] = String(x); },
                         getAttribute: function (k) { return k in v.attrs ? v.attrs[k] : null; },
                         hasAttribute: function (k) { return k in v.attrs; },
                         removeAttribute: function (k) { delete v.attrs[k]; },
                         play: function () { v.paused = false; return null; },
                         pause: function () { v.paused = true; }};
                window.WamaMediaPreview.playOnAxis(v, [{el: v}]);
                return v;
            }
            function host(v) {
                var h = {isConnected: true, shown: v,
                         contains: function (x) { return !!x && x.inside === h; },
                         querySelector: function (sel) { return sel === '[data-wama-axis]' ? h.shown : null; }};
                window.WamaMediaPreview.faceViewer(h, '/p/' + Math.random() + '/', {});
                return h;
            }
            function hand(h) {
                document.activeElement = {inside: h, closest: function () { return null; },
                                          matches: function () { return false; }};
            }
            function press(code, key) {
                var e = {code: code, key: key, target: document.activeElement, ctrlKey: false,
                         metaKey: false, altKey: false, shiftKey: false, defaultPrevented: false,
                         preventDefault: function () { e.defaultPrevented = true; }};
                keyListeners.forEach(function (fn) { fn(e); });
                return e.defaultPrevented;
            }
            var v1 = video(), v2 = video(), h1 = host(v1), h2 = host(v2);
            var a1 = v1._wamaAxis, a2 = v2._wamaAxis, r = {};
            hand(null);
            r.nowhere = press('KeyL', 'l');
            hand(h1);
            r.L1 = [press('KeyL', 'l'), a1.playing(), a1.rate(), a2.playing()];
            r.K1 = [press('KeyK', 'k'), a1.playing()];
            r.J1 = [press('KeyJ', 'j'), a1.rate()];
            r.letter = press('KeyQ', 'q');                  // not a transport key : left alone
            hand(h2);
            r.L2 = [press('KeyL', 'l'), a2.playing(), a1.rate()];
            h2.isConnected = false; host(video());          // a new preview lets the gone one go
            r.gone = press('KeyK', 'k');
            return r;
        })()""")
        self.assertFalse(out['nowhere'], 'no preview has the hand : the key is left to the page')
        self.assertEqual([True, True, 1, False], list(out['L1']), 'L plays the preview touched, only it')
        self.assertEqual([True, False], list(out['K1']))
        self.assertEqual([True, -1], list(out['J1']))
        self.assertFalse(out['letter'])
        self.assertEqual([True, True, -1], list(out['L2']), 'the hand moved : the other preview answers')
        self.assertFalse(out['gone'], 'a host gone from the page hears nothing')


class PreviewSyncVerdictTest(SimpleTestCase):
    """The readings of `common.preview_sync` (the precision of the preview playback, measured in a
    browser on frame-numbered witness videos — 2026-11-05) : pure, held here on hand-made records ;
    each verdict of the scenario was also seen falling under its own mutation of the bricks."""

    @staticmethod
    def _result():
        # Two videos, 25 fps : frame k presented at k × 40 ms (video 1 one frame late at 80 ms).
        presented = [{'n': 0, 'at': t, 'mediaTime': t / 1000} for t in (0, 40, 80)] + \
                    [{'n': 1, 'at': t, 'mediaTime': m} for t, m in ((0, 0), (40, 0.04), (80, 0.04))]
        samples = [{'ts': 50, 'phase': 'play1', 'shown': [1, 1], 't': [0.05, 0.051], 'paused': [False, False]},
                   {'ts': 85, 'phase': 'play1', 'shown': [2, 1], 't': [0.085, 0.07], 'paused': [False, False]},
                   {'ts': 90, 'phase': 'pause1', 'shown': [2, 1], 't': [0.08, 0.08], 'paused': [True, True]}]
        drawn = [{'ts': 40, 'text': '1'}, {'ts': 80, 'text': '1'}]
        return {'presented': presented, 'samples': samples, 'drawn': drawn}

    def test_the_frame_presented_is_read_at_its_screen_instant(self):
        from wama.common.services.ui_smoke_preview_sync import presented_frames
        self.assertEqual([[1, 1], [2, 1], [2, 1]], presented_frames(self._result()))

    def test_the_overlay_is_judged_while_playing_against_the_frame_presented(self):
        from wama.common.services.ui_smoke_preview_sync import overlay_on_presented, presented_frames
        result = self._result()
        self.assertEqual((1, 2), overlay_on_presented(result, presented_frames(result)),
                         'right at 50 ms, one frame late at 85 ms ; the pause is not judged')

    def test_rest_gaps_and_speed(self):
        from wama.common.services.ui_smoke_preview_sync import (clock_gaps_ms, p95, presented_frames,
                                                                rest_frames, speed_of)
        result = self._result()
        frames = presented_frames(result)
        self.assertEqual({'pause1': [2, 1]}, rest_frames(result), 'read at the pixels')
        stale = dict(result, presented=result['presented'] + [{'n': 0, 'at': 88, 'mediaTime': 0.2}])
        self.assertEqual({'pause1': [2, 1]}, rest_frames(stale),
                         'a late frame callback does not change the frame shown')
        from wama.common.services.ui_smoke_preview_sync import overlay_at_rest
        self.assertEqual({'pause1': ('1', 2)}, overlay_at_rest(result),
                         'the overlay last drew frame 1, the reference shows frame 2')
        later = dict(result, drawn=result['drawn'] + [{'ts': 90, 'text': '9'}])
        self.assertEqual({'pause1': ('1', 2)}, overlay_at_rest(later),
                         'a drawing made after the last record of the phase carries its instant : not judged')
        self.assertEqual([1.0, 15.0], [round(g, 6) for g in clock_gaps_ms(result)])
        self.assertEqual(15.0, round(p95(clock_gaps_ms(result)), 6))
        self.assertIsNone(p95([]))
        rows = {'samples': [{'ts': i * 100, 'phase': 'rate2', 'shown': [0], 't': [0], 'paused': [False]}
                            for i in range(10)],
                'presented': [{'n': 0, 'at': i * 100, 'mediaTime': i * 0.2} for i in range(10)]}
        self.assertAlmostEqual(2.0, speed_of(rows, presented_frames(rows), 'rate2', 0))

    def test_the_scenario_is_registered_without_gpu(self):
        from wama.common.services.nightly_tests import REGISTRY
        from wama.common.services.ui_smoke_preview_sync import register_preview_sync_scenarios
        register_preview_sync_scenarios()
        (scenario,) = [s for s in list.__iter__(REGISTRY) if s.id == 'common.preview_sync']
        self.assertEqual(('ui', 0.0), (scenario.stage, scenario.vram_gb))


class TimeZoneScenarioTest(SimpleTestCase):
    """`common.preview_time_zone` (2026-11-28) — the time zone under the preview of a card, played
    in a browser on an item the page serves itself. Held here : its verdict, what it serves in the
    shapes the server gives, and its registration."""

    def test_the_verdict_names_what_differs(self):
        from wama.common.services.ui_smoke_preview import time_zone_fault
        state = {'open': True, 'selection': [[2, 4]], 'time': 2}
        self.assertEqual('', time_zone_fault('clic', state, open=True, selection=[[2, 4]], time=2))
        said = time_zone_fault('clic', state, selection=[[2, 6]], time=2)
        self.assertIn('selection = [[2, 4]]', said)
        self.assertNotIn('time', said)
        self.assertIn('aucune zone', time_zone_fault('clic', None, open=True))

    def test_the_item_served_has_the_shapes_of_the_server(self):
        """The face names its tracks as `card_face_marks` does, a track comes as `marks_answer`
        gives it : the scenario plays the brick against the contract, not against a shape of its
        own."""
        from wama.common.catalog import marks
        from django.urls import reverse

        from wama.common.services.ui_smoke_preview import (_ZONE_EDIT, _ZONE_HISTORY, _ZONE_ITEM,
                                                           _ZONE_MARKS, _ZONE_TRACKS, _zone_payload)
        face = _zone_payload(_ZONE_ITEM + '?side=output', '/media/zone.mp4')['marks']
        # `extract_children` : its track states `extract`, the server then says whether the app
        # ranges a child card (`media_marks.card_face_marks`).
        self.assertEqual({'file', 'main', 'held', 'tracks', 'url', 'edit_url', 'history_url',
                          'extract_children'}, set(face))
        self.assertEqual((_ZONE_MARKS, _ZONE_EDIT, _ZONE_HISTORY),
                         (face['url'], face['edit_url'], face['history_url']),
                         'the page reads the rows, posts a gesture, and steps the history where the face says')
        self.assertEqual(reverse('common:api_card_history', args=['zone_probe', 1]), _ZONE_HISTORY,
                         'the history of the fake item sits where the route of the server puts it')
        self.assertEqual({'undo': 0, 'redo': 0},
                         next(t for t in face['tracks'] if t['key'] == 'work.parts')['history'],
                         'a track the item keeps gestures on says what it can undo and redo')
        stated = set(marks.describe(marks.Track('k', 'K'))) - {'parent', 'constraint', 'rows', 'axis',
                                                               'gestures', 'edits'}
        for track in face['tracks']:
            self.assertLessEqual(stated | {'key', 'status', 'count'}, set(track), track['key'])
            self.assertNotIn('marks', track, 'the rows are read by the route, not by the preview')
        rows = _zone_payload(_ZONE_MARKS + '?track=work.parts', '')
        self.assertEqual((3, [0, 1, 2]), (rows['total'], [m['rank'] for m in rows['marks']]))
        self.assertEqual(_ZONE_TRACKS['work.parts']['marks'], [m['mark'] for m in rows['marks']])

    def test_the_speed_track_served_is_the_one_of_the_server(self):
        """2026-12-12 : the speed scenario serves a playback-speed track built by the server
        (`setting_tracks.face_entry`) — its mode, the modes it offers (Offset included), its keys
        while it is not Off, and the rows the zone reads."""
        from wama.common.services.ui_smoke_preview import (_ZONE_ITEM, _ZONE_MARKS, _ZONE_SPEED,
                                                           _ZONE_SPEED_KEYS, _zone_payload)
        read = {'keys': list(_ZONE_SPEED_KEYS), 'mode': 'read'}
        (lane,) = [t for t in _zone_payload(_ZONE_ITEM, '', speed=read)['marks']['tracks']
                   if t['key'] == _ZONE_SPEED]
        self.assertEqual(('playback', 'read', list(_ZONE_SPEED_KEYS)),
                         (lane['setting']['honoured'], lane['setting']['mode'], lane['setting']['keys']))
        self.assertIn('offset', [mode for mode, _label in lane['setting']['modes']])
        (off,) = [t for t in _zone_payload(_ZONE_ITEM, '', speed=dict(read, mode='off'))['marks']['tracks']
                  if t['key'] == _ZONE_SPEED]
        self.assertEqual([], off['setting']['keys'], 'Off : the axis is given no key')
        rows = _zone_payload(f'{_ZONE_MARKS}?track={_ZONE_SPEED}', '', speed=dict(read, mode='off'))
        self.assertEqual(list(_ZONE_SPEED_KEYS), [m['mark'] for m in rows['marks']],
                         'Off : the curve is kept, the lane still draws it')
        self.assertNotIn(_ZONE_SPEED, [t['key'] for t in _zone_payload(_ZONE_ITEM, '')['marks']['tracks']])

    def test_the_item_served_replays_the_gestures_by_the_body_of_the_server(self):
        """2026-11-29 : a gesture the page posts is answered by `media_marks.revised_edits`, the
        track read again by the reader of the server — the scenario has no rule of its own, and
        the track it states takes the gestures the screen knows."""
        from wama.common.services.ui_smoke_preview import (_ZONE_GESTURES, _ZONE_MARKS, _ZONE_PARTS,
                                                           _ZONE_TRACKS, _zone_edit, _zone_parts_track,
                                                           _zone_payload)
        self.assertEqual((sorted(_ZONE_GESTURES), 'derived', True),
                         tuple(_ZONE_TRACKS[_ZONE_PARTS][n] for n in ('gestures', 'edits', 'editable')))
        self.assertEqual(tuple(sorted(_ZONE_GESTURES)), _zone_parts_track().gestures)
        status, _answer, edits = _zone_edit({'track': _ZONE_PARTS, 'gesture': 'mask', 'mark': 1}, [])
        status_2, _answer, edits = _zone_edit({'track': _ZONE_PARTS, 'gesture': 'split', 'mark': 2,
                                               'at': 5}, edits)
        self.assertEqual((200, 200, 2), (status, status_2, len(edits)))
        rows = _zone_payload(f'{_ZONE_MARKS}?track={_ZONE_PARTS}', '', edits)
        self.assertEqual((4, 2, [None, True, None, None], [None, True, True, True]),
                         (rows['total'], rows['edited'], [m['mark'].get('masked') for m in rows['marks']],
                          [m['mark'].get('touched') for m in rows['marks']]))
        refused = _zone_edit({'track': _ZONE_PARTS, 'gesture': 'delete', 'mark': 0}, edits)
        self.assertEqual((400, edits), (refused[0], refused[2]), 'a gesture the track does not allow')
        self.assertIn('ne le permet pas', refused[1]['error'])
        _status, _answer, lifted = _zone_edit({'track': _ZONE_PARTS, 'gesture': 'mask', 'mark': 1,
                                               'set': {'masked': False}}, edits)
        rows = _zone_payload(f'{_ZONE_MARKS}?track={_ZONE_PARTS}', '', lifted)
        self.assertEqual((3, [None, None, None, None]),
                         (len(lifted), [m['mark'].get('masked') for m in rows['marks']]),
                         'the mask is lifted by a gesture of its own, the cut made since stays')
        status, _answer, undone = _zone_edit({'track': _ZONE_PARTS, 'gesture': 'undo'}, lifted)
        self.assertEqual((200, edits), (status, undone), 'undo takes back the LAST gesture of the track')
        self.assertEqual(400, _zone_edit({'track': _ZONE_PARTS, 'gesture': 'undo', 'mark': 1}, edits)[0],
                         'undoing the gesture of ONE mark no longer exists (2026-12-09)')

    def test_the_scenario_is_registered_without_gpu(self):
        from wama.common.services.nightly_tests import REGISTRY
        from wama.common.services.ui_smoke_preview import register_preview_scenarios
        register_preview_scenarios()
        (scenario,) = [s for s in list.__iter__(REGISTRY) if s.id == 'common.preview_time_zone']
        self.assertEqual(('ui', 0.0), (scenario.stage, scenario.vram_gb))


class OnePreviewBrickTest(SimpleTestCase):
    """The preview lives in ONE brick ; the panel, the file manager and the pages consume it."""

    MOVED = ('renderInline', 'compareView', 'followDuring', 'variantToggle', 'duringUrl',
             'hydrateCardPreviews', 'sidesBar', 'compareFaces', 'cardOfPreview', 'isRunningCard',
             'faceViewer', 'mountCardFaces')

    def test_each_preview_function_is_defined_once_in_the_common_js(self):
        sources = {path.name: path.read_text(encoding='utf-8') for path in JS.glob('*.js')}
        for name in self.MOVED + ('renderInlinePreview',):
            defined = [file for file, text in sources.items()
                       if re.search(r'\bfunction ' + name + r'\s*\(', text)]
            expected = [] if name == 'renderInlinePreview' else ['media-preview.js']
            self.assertEqual(expected, defined, name)

    def test_the_panel_builds_no_switch_of_its_own(self):
        panel = (JS / 'wama-inspector.js').read_text(encoding='utf-8')
        # Its faces are the common face viewer (2026-10-28), whose tabs are `sidesBar`.
        self.assertIn('P.faceViewer(', panel)
        brick = (JS / 'media-preview.js').read_text(encoding='utf-8')
        viewer = brick[brick.index('function faceViewer('):]
        self.assertIn('sidesBar(d,', viewer[:viewer.index('\n    }\n')])
        # The icon of the Entry face is drawn by the brick only.
        self.assertNotIn('fa-right-to-bracket', panel)
        self.assertNotIn('_renderSideToggle', panel)

    def test_the_viewer_keyboard_has_one_listener(self):
        """The file manager's own arrows ran on ANY open viewer : after one file preview, an arrow
        in a card's viewer showed a file of its folder. The panel's arrows moved the selection
        behind the viewer, and its Escape deselected while closing it."""
        fm = FILEMANAGER_JS.read_text(encoding='utf-8')
        self.assertNotRegex(fm, r"'Arrow(Left|Right|Up|Down)'")
        self.assertIn('WamaMediaPreview', fm)
        self.assertIn('P.openSequence(', fm)
        # Since 2026-10-29 the panel and the stack register to the common keyboard, which keeps the
        # keys of an open layer (a modal, a panel in dialog) for it — one guard for all ; and the
        # viewer is such a LAYER of the common keyboard (`scope: 'layer'`) : open, it alone hears.
        self.assertIn("doc.querySelector('.modal.show')", (JS / 'wama-keys.js').read_text(encoding='utf-8'))
        self.assertIn("scope: 'layer', open: viewerOpen", (JS / 'media-preview.js').read_text(encoding='utf-8'))
        for name in ('wama-inspector.js', 'wama-queue.js', 'media-preview.js'):
            source = (JS / name).read_text(encoding='utf-8')
            self.assertIn('WamaKeys.register(', source, name)
            self.assertNotIn("document.addEventListener('keydown'", source, name)

    def test_no_reader_of_the_retired_navigation_hook(self):
        uses = {path: path.read_text(encoding='utf-8', errors='replace')
                for root in ('wama', 'wama_lab', 'wama_data')
                for path in Path(settings.BASE_DIR, root).rglob('*.js')
                if 'static' in path.parts}
        self.assertEqual([], [str(p) for p, text in uses.items() if 'setPreviewNavCallback' in text])

    def test_the_panel_hands_the_viewer_its_card(self):
        """Double-click on the panel's preview : the viewer of the ITEM, with the cards around it."""
        panel = (JS / 'wama-inspector.js').read_text(encoding='utf-8')
        fill = panel[panel.index('function fillPreview'):]
        self.assertIn('card: card,', fill[:fill.index('\n    }\n')], 'the panel gives its card to the viewer')
        brick = (JS / 'media-preview.js').read_text(encoding='utf-8')
        self.assertIn('openForCard(m, opts.card || null, 0)', brick)
        self.assertIn("addEventListener('wama:preview-card'", panel,
                      'closed on another card, the viewer has the panel select it')

    @skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
    def test_the_inspector_names_are_aliases_of_the_brick(self):
        from py_mini_racer import MiniRacer
        v8 = MiniRacer()
        v8.eval(FAKE_DOM)
        v8.eval((JS / 'media-preview.js').read_text(encoding='utf-8'))
        v8.eval((JS / 'wama-inspector.js').read_text(encoding='utf-8'))
        out = v8.eval("[typeof window.WamaInspector.renderInlinePreview, "
                      "window.WamaInspector.duringUrl('/p/1/', null)]")
        self.assertEqual(['function', '/p/1/?side=during'], list(out))

    def test_the_panel_arrows_walk_the_stops_of_the_queue(self):
        """The arrows of the panel go through `queueStops` and the grid (`gridStop`, which falls back
        on `nextStop`) with the boxes of the screen, and a selected BATCH answers them too (it
        ignored them : `itemId !== null` only)."""
        panel = (JS / 'wama-inspector.js').read_text(encoding='utf-8')
        body = panel[panel.index('function moveSelection('):panel.index('if (cfg.keyboardNav !== false)')]
        self.assertIn('gridStop(queueStops(entries), entries.map(_box)', body)
        self.assertLess(body.index('entries = stopEntries(true);'), body.index('beyondShown(queueStops(entries)'),
                        'and they come out of the lot they entered : the whole queue counts then')
        self.assertIn('WamaQueueDepth.reveal(el)', panel[panel.index('function _reveal('):panel.index('function _box(')])
        self.assertIn('selectBatch(e.batch)', body)
        self.assertIn("CARD_MOVES[act] && (itemId !== null || batchId !== null)", panel)
        moves = panel[panel.index('const CARD_MOVES'):panel.index('if (cfg.keyboardNav !== false)')]
        for name in ('previous_card', 'next_card', 'card_left', 'card_right', 'back_five_cards',
                     'forward_five_cards', 'five_cards_left', 'five_cards_right',
                     'first_card', 'last_card'):
            self.assertIn(name + ':', moves)

    def test_the_nightly_gestures_are_registered(self):
        from wama.common.services import nightly_tests
        from wama.common.services.ui_smoke_preview import register_preview_scenarios
        register_preview_scenarios()
        self.assertLessEqual({'common.preview_navigation', 'common.preview_object3d'},
                             {s.id for s in nightly_tests.REGISTRY})

    def test_the_object_gesture_sees_each_way_a_card_can_fail(self):
        from wama.common.services.ui_smoke_preview import object_cards_fault
        still = {'painted': 40, 'live': 0}
        good = {'object1': still, 'object2': still, 'object3': still, 'object4': {'link': True}}
        self.assertEqual('', object_cards_fault(good))
        self.assertEqual('', object_cards_fault({**good, 'object1': {'painted': 40, 'live': 1}}, ('object1',)))
        for broken, live in (({'object1': {'painted': 0, 'live': 0}}, ()),       # an empty card
                             ({'object2': {'painted': 40, 'live': 1}}, ()),      # still alive once left
                             ({}, ('object1',)),                                 # never came alive
                             ({'object4': {'link': False}}, ())):
            self.assertTrue(object_cards_fault({**good, **broken}, live), broken)
