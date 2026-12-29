"""Repli des volets latéraux par leur FRONTIÈRE — brique `WamaPanels` (2026-10-10).

Ce qui est gardé, dans l'ordre où cela peut casser :

1. **La brique est montée partout** : `base.html` charge sa feuille et son script, et applique
   l'état retenu AVANT le premier rendu (sinon la page s'ouvre volets dépliés puis se replie).
2. **Une seule source pour la place des volets** : les marges `--wama-*-gutter`. Toute règle qui
   POSITIONNE quelque chose d'après la largeur brute d'un volet (`--fm-sidebar-width`,
   `--fm-right-panel-width`) ne verrait pas un volet replié et laisserait une bande vide. Le
   contrôle est générique — il balaie le dépôt — parce que ces règles naissent dans les pages
   (éditeur du transcriber, cam_analyzer), pas dans la brique.
3. **Le mode simplifié est RETIRÉ** (2026-10-27, décision de Fabien) : le bouton de l'en-tête
   replie les deux volets d'un geste, chacun se rouvre seul, le bouton suit ; un navigateur qui
   l'avait choisi retrouve une fois ses volets repliés ; plus aucune trace du mode dans le code.
4. **Deux contextes de largeur** (2026-10-12, ROADMAP §27 étape 2) : sous le point de rupture
   `lg` de Bootstrap, volets repliés d'office, un seul ouvert, mémoire à part — le choix fait en
   grand n'est jamais écrasé. Joué dans V8 avec un faux DOM : le script d'amorce de base.html
   PUIS la brique, sur la même mémoire.
5. **La barre du haut et le pied ne se chevauchent plus** : grilles `1fr auto 1fr`, libellés
   qui s'effacent derrière leur icône quand la barre manque de place. Le rendu se mesure au
   navigateur (scénario nocturne `common.layout.tablet`) ; ici, la forme qui le permet.
"""
import importlib.util
import re
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, TestCase

BASE = Path(settings.BASE_DIR)
COMMON = BASE / 'wama' / 'common' / 'static' / 'common'
HAS_V8 = importlib.util.find_spec('py_mini_racer') is not None

#: Une règle qui place un élément d'après la largeur BRUTE d'un volet : `left|right|margin-*`
#: suivi directement de la variable de largeur. Les définitions de la variable et la largeur des
#: volets eux-mêmes (`width: var(--fm-…)`) ne sont pas des positionnements.
RAW_PLACEMENT = re.compile(
    r'(?:\bleft|\bright|margin-left|margin-right)\s*:\s*var\(\s*--fm-(?:sidebar-width|right-panel-width)')


def _read(path):
    return Path(path).read_text(encoding='utf-8')


def _sources():
    """Gabarits et feuilles de style du dépôt — hors copies servies, vendors et jumelles du bac
    à sable (`<app>_NN`), qui sont des copies générées qu'on ne modifie jamais à la main."""
    for root in ('wama', 'wama_lab', 'wama_data'):
        for path in (BASE / root).rglob('*'):
            if path.suffix not in ('.css', '.html') or not path.is_file():
                continue
            parts = path.relative_to(BASE).parts
            if 'vendors' in parts or any(re.search(r'_\d+$', p) for p in parts):
                continue
            yield path


class PanelToggleMountedTest(TestCase):

    def _render(self):
        request = RequestFactory().get('/')
        request.user = AnonymousUser()
        return render_to_string('base.html', {}, request=request)

    def test_base_loads_the_sheet_and_the_script(self):
        page = self._render()
        self.assertIn('common/css/wama-panel-toggle.css', page)
        self.assertIn('common/js/wama-panel-toggle.js', page)

    def test_the_remembered_state_is_applied_before_the_first_paint(self):
        page = self._render()
        head_script = _boot_script(page)
        self.assertLess(page.index('window.WamaPanelsContext'), page.index('class="top_nav"'),
                        'the state must be applied before the first paint, at the top of <body>')
        # La clé et la classe se composent du côté : 'wama_panel_' + side, 'wama-' + side + '-collapsed'.
        self.assertIn("'wama_panel_' + side", head_script, 'the remembered state must be read at the top of <body>')
        self.assertIn("'wama-' + side + '-collapsed'", head_script)
        self.assertIn('panels.apply();', head_script)
        # Le seuil est celui de Bootstrap, lu dans sa feuille — pas un nombre à nous.
        self.assertIn("--bs-breakpoint-lg", head_script)


def _boot_script(page):
    """Le script d'amorce de base.html, tel que rendu : le bloc `<script>` qui pose
    `WamaPanelsContext`. Repéré par ce nom et non par `<body` — la feuille en ligne de l'en-tête
    écrit « <body> » dans un commentaire, avant la vraie balise."""
    at = page.index('window.WamaPanelsContext')
    return page[page.rindex('<script>', 0, at) + len('<script>'):page.index('</script>', at)]


#: Un faux DOM juste suffisant : classes du <body>, stockage, requête de largeur pilotable.
V8_HARNESS = r"""
var window = globalThis;
var store = {}, classes = {}, mqHandlers = [], narrowNow = false;
var localStorage = { getItem: function (k) { return k in store ? store[k] : null; },
                     setItem: function (k, v) { store[k] = String(v); },
                     removeItem: function (k) { delete store[k]; } };
// Le bouton des volets de l'en-tête (`[data-wama-panels-switch]`).
var switchBtn = { hidden: false, title: '', attrs: {}, icon: { className: '' }, onclick: null,
                  setAttribute: function (k, v) { this.attrs[k] = v; },
                  querySelector: function () { return this.icon; },
                  addEventListener: function (t, h) { this.onclick = h; } };
var classList = {
  contains: function (c) { return !!classes[c]; },
  add: function (c) { classes[c] = true; },
  remove: function (c) { delete classes[c]; },
  toggle: function (c, force) { if (force === undefined) force = !classes[c];
                                if (force) classes[c] = true; else delete classes[c]; return force; } };
function el() { return { dataset: {}, style: { setProperty: function () {} }, setAttribute: function () {},
                         addEventListener: function () {}, querySelector: function () { return {}; } }; }
var borders = {}, sizes = {};       // les frontières montées, par volet ; les tailles posées
var document = { readyState: 'complete', addEventListener: function () {},
                 documentElement: { style: { setProperty: function (k, v) { sizes[k] = v; } } },
                 body: { classList: classList, attrs: {}, appendChild: function (e) { borders[e.dataset.side] = e; },
                         getAttribute: function (k) { return k in this.attrs ? this.attrs[k] : null; },
                         setAttribute: function (k, v) { this.attrs[k] = v; },
                         removeAttribute: function (k) { delete this.attrs[k]; } },
                 querySelectorAll: function (sel) { return sel === '[data-wama-panels-switch]' ? [switchBtn] : []; },
                 getElementById: function (id) { return (id === 'filemanager-sidebar' || id === 'wama-right-panel') ? {} : null; },
                 createElement: el };
window.matchMedia = function () { return { get matches() { return narrowNow; },
                                           addEventListener: function (t, h) { mqHandlers.push(h); } }; };
function getComputedStyle() { return { getPropertyValue: function () { return '992px'; } }; }
function setTimeout() {}
function Event() {}
function CustomEvent() {}
window.dispatchEvent = function () {};
function state() { return JSON.stringify({ narrow: !!classes['wama-narrow'],
  left: !classes['wama-left-collapsed'], right: !classes['wama-right-collapsed'], store: store }); }
function setWidth(narrow) { narrowNow = narrow; mqHandlers.forEach(function (h) { h(); }); }
"""


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class TwoWidthContextsTest(TestCase):
    """L'amorce de base.html puis la brique, joués dans V8 sur la même mémoire."""

    def _context(self, narrow, before='', after=''):
        import json
        from py_mini_racer import MiniRacer
        request = RequestFactory().get('/')
        request.user = AnonymousUser()
        boot = _boot_script(render_to_string('base.html', {}, request=request))
        ctx = MiniRacer()
        ctx.eval(V8_HARNESS)
        ctx.eval(f'narrowNow = {"true" if narrow else "false"};' + before)
        ctx.eval(boot + after)
        ctx.eval(_read(COMMON / 'js' / 'wama-panel-toggle.js'))
        return ctx, (lambda: json.loads(ctx.eval('state()')))

    def test_a_narrow_screen_starts_with_both_panels_collapsed(self):
        _, state = self._context(narrow=True)
        s = state()
        self.assertTrue(s['narrow'])
        self.assertEqual((s['left'], s['right']), (False, False))

    def test_a_wide_screen_keeps_both_panels_open_by_default(self):
        _, state = self._context(narrow=False)
        s = state()
        self.assertFalse(s['narrow'])
        self.assertEqual((s['left'], s['right']), (True, True))

    def test_only_one_panel_is_open_on_a_narrow_screen(self):
        ctx, state = self._context(narrow=True)
        ctx.eval("WamaPanels.setCollapsed('left', false)")
        self.assertEqual((state()['left'], state()['right']), (True, False))
        ctx.eval("WamaPanels.setCollapsed('right', false)")
        s = state()
        self.assertEqual((s['left'], s['right']), (False, True), 'opening one panel collapses the other')
        self.assertEqual(s['store'], {'wama_panel_left_narrow': 'collapsed', 'wama_panel_right_narrow': 'open'})

    def test_each_width_keeps_its_own_memory(self):
        ctx, state = self._context(narrow=True)
        ctx.eval("WamaPanels.setCollapsed('right', false)")      # portrait : le panneau
        ctx.eval('setWidth(false)')                              # rotation en paysage
        s = state()
        self.assertEqual((s['narrow'], s['left'], s['right']), (False, True, True),
                         'the wide default comes back untouched')
        self.assertNotIn('wama_panel_left', s['store'])
        ctx.eval("WamaPanels.setCollapsed('left', true)")        # en grand : on replie l'explorateur
        self.assertEqual((state()['left'], state()['right']), (False, True), 'no exclusivity when wide')
        ctx.eval('setWidth(true)')                               # retour en portrait
        s = state()
        self.assertEqual((s['narrow'], s['left'], s['right']), (True, False, True))
        ctx.eval('setWidth(false)')
        s = state()
        self.assertEqual((s['left'], s['right']), (False, True), 'the wide choice is found again')
        self.assertEqual(s['store']['wama_panel_left'], 'collapsed')

    def test_a_panel_stands_at_the_edge_its_layout_keeps_and_at_its_own_on_a_narrow_screen(self):
        """2026-12-24 (`WAMA_VOLETS §3-ter`, step 4.3) : the edge the server says is on <body> before
        the first paint ; a narrow screen, one panel at a time, keeps each at its own."""
        import json
        ctx, _ = self._context(narrow=False, before="window.WamaPanelEdges = {right: 'bottom'};")
        edges = lambda: json.loads(ctx.eval(                                         # noqa: E731
            "JSON.stringify([document.body.attrs['data-left-edge'], document.body.attrs['data-right-edge'],"
            " WamaPanels.edgeOf('right')])"))
        self.assertEqual(['left', 'bottom', 'bottom'], edges())
        ctx.eval('setWidth(true)')
        self.assertEqual(['left', 'right', 'right'], edges())
        ctx.eval('setWidth(false)')
        self.assertEqual(['left', 'bottom', 'bottom'], edges())

    def test_a_page_rendered_by_an_older_process_keeps_its_panels(self):
        """2026-12-26, seen on the live site : gunicorn keeps the template it read, the script is served at once.
        The page of before knows edges only — the script must not break its layout until the restart."""
        old = ''.join(f'delete WamaPanelsContext.{name};' for name in ('windows', 'tabOf', 'inner', 'carrier', 'other', 'has'))
        ctx, state = self._context(narrow=False, after=(
            old + "WamaPanelsContext.edgeOf = function (s) { return this.edges[s] || s; }; WamaPanelsContext.apply = function () {};"))
        ctx.eval("WamaPanels.place({right: {edge: 'bottom'}}); WamaPanels.setCollapsed('left', true)")
        self.assertEqual((False, True, 'bottom'), (state()['left'], state()['right'], ctx.eval("WamaPanels.edgeOf('right')")))

    def _frame(self, ctx):
        """What the sheet reads on <body> : the edge, the tab and the window of each one, the inner one ; then
        who is folded, and whose border shows."""
        import json
        return json.loads(ctx.eval(
            "(function () { var a = document.body.attrs; return JSON.stringify([['left', 'right'].map(function (s) {"
            " return [a['data-' + s + '-edge'], a['data-' + s + '-tab'] || '', a['data-' + s + '-window'] || '',"
            " WamaPanels.isCollapsed(s), !borders[s].hidden]; }), a['data-panels-inner'] || '']); })()"))

    def test_two_panels_stand_side_by_side_at_one_edge_each_with_its_border(self):
        """2026-12-25 (Fabien : a side panel has the behaviours of the UI bricks) : at one edge the page says
        which one is on the centre's side, before the first paint ; each keeps its border and folds alone.
        A narrow screen, or a page without one of the two, keeps each at its own edge."""
        both = "window.WamaPanelEdges = {right: 'left', inner: 'right'};"
        ctx, _ = self._context(narrow=False, before=both)
        side_by_side = [[['left', '', '', False, True], ['left', '', '', False, True]], 'right']
        self.assertEqual(side_by_side, self._frame(ctx))
        ctx.eval("WamaPanels.setCollapsed('left', true)")
        self.assertEqual([[['left', '', '', True, True], ['left', '', '', False, True]], 'right'], self._frame(ctx))
        ctx.eval("WamaPanels.setCollapsed('left', false); setWidth(true)")
        self.assertEqual([['left', 'right'], ''], [[side[0] for side in self._frame(ctx)[0]], self._frame(ctx)[1]])
        ctx.eval('setWidth(false)')
        self.assertEqual(side_by_side, self._frame(ctx))
        alone, _ = self._context(narrow=False, before=both + "classes['wama-sans-volet'] = true;")
        self.assertEqual('', self._frame(alone)[1], 'no other panel on this page')

    def test_a_panel_is_a_tab_of_the_other_and_goes_to_another_window(self):
        """Same decision : a TAB has the edge of the panel that carries it, no border of its own, and is folded
        with it — or when another tab hides it ; opened by name, the carrier opens and shows it. In another
        window it takes no room, and what it carried stands where it was."""
        tab = "window.WamaPanelEdges = {left: 'bottom', tab: 'right', front: true};"
        ctx, _ = self._context(narrow=False, before=tab)
        ctx.eval("var asked = []; WamaPanels.follow({adjustable: function () { return true; },"
                 " movable: function () { return true; }, keep: function () {}, show: function (s) { asked.push(s); }})")
        shown = [[['bottom', '', '', False, True], ['bottom', 'front', '', False, False]], '']
        self.assertEqual(shown, self._frame(ctx))
        ctx.eval("WamaPanels.setCollapsed('left', true)")
        self.assertEqual([[['bottom', '', '', True, True], ['bottom', 'front', '', True, False]], ''], self._frame(ctx))
        ctx.eval("WamaPanels.setCollapsed('right', false)")
        self.assertEqual((shown, 'right'), (self._frame(ctx), ctx.eval('asked.join()')), 'opened by name')
        ctx.eval("WamaPanels.place({left: {edge: 'bottom', height: 200}, tab: 'right'})")
        self.assertEqual([[['bottom', '', '', False, True], ['bottom', 'back', '', True, False]], ''], self._frame(ctx))
        self.assertEqual('200px', ctx.eval("sizes['--wama-left-height']"))
        self.assertEqual('fas fa-table-columns', self._switch(ctx)['icon'], 'a tab does not count as folded')
        ctx.eval("WamaPanels.sendAway('left', true)")
        self.assertEqual([[['bottom', '', 'open', False, False], ['bottom', '', '', False, True]], ''], self._frame(ctx))
        ctx.eval("WamaPanels.sendAway('left', false); setWidth(true)")
        self.assertEqual([['left', ''], ['right', '']], [side[:2] for side in self._frame(ctx)[0]])
        # Told only when a panel moved : showing the tab of a brick must not close the menu one just opened.
        place = "WamaPanels.place({left: {edge: 'top', height: 200, front: '%s'}, inner: 'left'})"
        ctx.eval('var told = 0; setTimeout = function () { told += 1; }; ' + place % '')
        self.assertEqual(1, ctx.eval('told'))
        ctx.eval(place % 'brick_palette')
        self.assertEqual(1, ctx.eval('told'))
        absent, _ = self._context(narrow=False, before=tab + "document.body.attrs['data-hides'] = 'header left';")
        self.assertEqual(['right', '', '', False, True], self._frame(absent)[0][1], 'no carrier on this page : home')

    def test_the_page_says_the_places_of_its_panels_before_the_first_paint(self):
        """`_side_panels.html` writes for the boot script what `clean_layout` keeps — every shape of it."""
        import json
        from py_mini_racer import MiniRacer
        for layout, said in (
                ({'side_panels': {'left_panel': {'edge': 'right', 'inner': True}}}, {'left': 'right', 'inner': 'left'}),
                ({'side_panels': {'right_panel': {'edge': 'left', 'inner': True, 'width': 300}}},
                 {'right': 'left', 'inner': 'right'}),
                ({'side_panels': {}, 'docked': {'left_panel': [['x', 'right_panel']]}}, {'tab': 'right', 'front': False}),
                ({'side_panels': {'right_panel': {'front': 'left_panel'}}, 'docked': {'right_panel': [['left_panel']]}},
                 {'tab': 'left', 'front': True}),
                ({'side_panels': {}, 'docked': {'top': [['x']]}}, None), ({}, None)):
            html = render_to_string('common/_side_panels.html', {'sides': layout.get('side_panels'),
                                                                 'docked': layout.get('docked')})
            script = html[html.index('<script>') + 8:html.index('</script>')] if '<script>' in html else ''
            ctx = MiniRacer()
            self.assertEqual(said, json.loads(ctx.eval(
                f'var window = globalThis; {script}; JSON.stringify(window.WamaPanelEdges || null)')), layout)

    # ── Le bouton de l'en-tête (2026-10-27, Fabien : il remplace « Simplifié ») ──────────────
    def _switch(self, ctx):
        import json
        return json.loads(ctx.eval("JSON.stringify({icon: switchBtn.icon.className, "
                                   "pressed: switchBtn.attrs['aria-pressed'], title: switchBtn.title})"))

    def test_the_header_switch_folds_both_then_follows_each_panel(self):
        ctx, state = self._context(narrow=False)
        self.assertEqual('fas fa-table-columns', self._switch(ctx)['icon'], 'both open: the open form')
        ctx.eval('switchBtn.onclick()')
        self.assertEqual((state()['left'], state()['right']), (False, False), 'one gesture folds both')
        self.assertEqual(('fas fa-expand', 'true'), tuple(self._switch(ctx).values())[:2])
        ctx.eval("WamaPanels.setCollapsed('left', false)")      # rouvert seul, par sa frontière
        self.assertEqual('fas fa-expand', self._switch(ctx)['icon'], 'one panel back is not both')
        ctx.eval("WamaPanels.setCollapsed('right', false)")
        self.assertEqual('fas fa-table-columns', self._switch(ctx)['icon'], 'both back: the open form again')
        ctx.eval('switchBtn.onclick()')
        ctx.eval('switchBtn.onclick()')
        self.assertEqual((state()['left'], state()['right']), (True, True), 'folded, then unfolded')

    def test_on_a_narrow_screen_the_switch_opens_the_assistant_panel_only(self):
        ctx, state = self._context(narrow=True)
        self.assertEqual('fas fa-expand', self._switch(ctx)['icon'])
        ctx.eval('switchBtn.onclick()')
        self.assertEqual((state()['left'], state()['right']), (False, True), 'one panel at a time')
        ctx.eval('switchBtn.onclick()')
        self.assertEqual((state()['left'], state()['right']), (False, False))

    def test_a_browser_left_in_simplified_mode_finds_its_panels_folded_once(self):
        ctx, state = self._context(narrow=False, before="store['wama_ui_mode'] = 'simple';")
        s = state()
        self.assertEqual((s['left'], s['right']), (False, False))
        self.assertNotIn('wama_ui_mode', s['store'], 'translated once, then forgotten')
        ctx.eval("WamaPanels.setCollapsed('left', false)")
        self.assertTrue(state()['left'], 'a plain fold: each panel reopens on its own')


class HeaderAndFooterDoNotOverlapTest(SimpleTestCase):

    def test_the_header_is_a_three_column_grid_with_a_container(self):
        css = _read(BASE / 'wama' / 'filemanager' / 'static' / 'filemanager' / 'css' / 'filemanager.css')
        self.assertIn('container: wama-header / inline-size;', css)
        self.assertIn('grid-template-columns: 1fr auto 1fr;', css)
        logo = css[css.index('.wama-header .wama-logo {'):]
        logo = logo[:logo.index('}')]
        self.assertNotIn('position: absolute', logo, 'an absolute logo covers its neighbours')
        self.assertIn('@container wama-header (max-width:', css)

    def test_the_header_labels_can_step_aside(self):
        header = _read(BASE / 'wama' / 'templates' / 'includes' / 'header.html')
        self.assertGreaterEqual(header.count('wama-header-label'), 4)   # Applications, mode, nom, Login
        self.assertIn('wama-header-name', header)

    def test_the_footer_stats_no_longer_float_over_the_title(self):
        base = _read(BASE / 'wama' / 'templates' / 'base.html')
        stats = base[base.index('id="systemStats"'):]
        self.assertNotIn('position-absolute', stats[:stats.index('>')])
        self.assertIn('wama-footer-row', base)
        # 2026-10-28 : `container-fluid` (défilement + 20 px de marge basse pour TOUTE `.container-fluid`,
        # `app_modern.css`) faisait défiler le pied pour quelques pixels.
        row = base[base.index('wama-footer-row') - 80:base.index('wama-footer-row')]
        self.assertNotIn('container-fluid', row[row.rindex('<div'):], 'the footer row scrolls')
        css = _read(BASE / 'wama' / 'filemanager' / 'static' / 'filemanager' / 'css' / 'filemanager.css')
        self.assertIn('grid-template-columns: 1fr minmax(0, auto) 1fr;', css)
        # Téléphone (2026-10-28) : à 390 px, « Disque » sortait de 66 px — le titre laisse sa place.
        phone = css[css.index('@media (max-width: 575.98px)', css.index('.wama-footer-text')):]
        self.assertIn('.wama-footer-row { grid-template-columns: 0 0 1fr;', phone[:phone.index('}\n}')])

    def test_the_layout_is_measured_every_night(self):
        from wama.common.services import nightly_tests
        self.assertIn('common.layout.tablet', {s.id for s in nightly_tests.REGISTRY})

    def test_every_screen_from_21_9_to_the_phone_is_measured_every_night(self):
        # 2026-10-28 (Fabien : « toute l'UI propre quel que soit l'écran ») : le relevé devient un
        # scénario, sur toutes les pages d'apps découvertes et huit écrans.
        from wama.common.services import nightly_tests, ui_smoke_layout
        self.assertIn('common.layout.screens', {s.id for s in nightly_tests.REGISTRY})
        widths = [s[1] for s in ui_smoke_layout.SCREENS]
        self.assertEqual((3440, 390), (max(widths), min(widths)))
        # Un élément coupé EXPRÈS n'est pas un débordement ; un élément caché non plus.
        self.assertIn("x === 'hidden' || x === 'clip'", ui_smoke_layout.JS_OUT_OF_SCREEN)
        self.assertIn('checkVisibility', ui_smoke_layout.JS_OUT_OF_SCREEN)
        # What scrolls aside ON PURPOSE says so where it is written, and its style does scroll (2026-12-29).
        for name in ('_card_processes.html', '_batch_processes.html'):
            self.assertIn('class="wcv3-proc-flow" data-scrolls-aside', _read(COMMON.parent.parent / 'templates' / 'common' / name))
        self.assertIn("a.hasAttribute('data-scrolls-aside') && x !== 'visible'", ui_smoke_layout.JS_OUT_OF_SCREEN)
        self.assertGreaterEqual(len(ui_smoke_layout.screen_pages()), 10)


class OneSourceForPanelRoomTest(SimpleTestCase):

    def test_a_collapsed_panel_leaves_its_band_and_nothing_on_a_narrow_screen(self):
        """2026-12-24 (`WAMA_VOLETS §3-ter`, B14) : folded, a panel is reduced to its BAND, like any brick
        too narrow ; a phone has no room for two of them, a page without a panel has none."""
        css = _read(COMMON / 'css' / 'wama-panel-toggle.css')
        for side in ('left', 'right'):
            self.assertIn(f'body.wama-{side}-collapsed {{ --wama-{side}-room: var(--wama-panel-band); }}', css)
        self.assertIn('body.wama-narrow.wama-left-collapsed { --wama-left-room: 0px; }', css)
        self.assertRegex(css, r'body\.wama-narrow\.wama-right-collapsed,\s*body\.wama-sans-volet,\s*'
                              r'body\.wama-sans-volet\.wama-right-collapsed \{ --wama-right-room: 0px; \}')
        # The room of a panel goes to the edge where it is, whichever (2026-12-24).
        for side, own in (('left', 'left'), ('right', 'right')):
            for edge in ('left', 'right', 'top', 'bottom'):
                if edge != own:
                    self.assertRegex(css, rf'body\[data-{side}-edge="{edge}"\]\s+'
                                          rf'\{{ --wama-{edge}-gutter: var\(--wama-{side}-room\); \}}')

    def test_the_margin_of_an_edge_is_the_sum_of_the_panels_that_stand_there(self):
        """2026-12-25 : as two pinned bricks do. A panel that is a tab, or in another window, takes none."""
        css = _read(COMMON / 'css' / 'wama-panel-toggle.css')
        for edge in ('left', 'right', 'top', 'bottom'):
            self.assertRegex(css, rf'body\[data-left-edge="{edge}"\]\[data-right-edge="{edge}"\]\s+\{{ --wama-{edge}-gutter: '
                                  r'calc\(var\(--wama-left-room\) \+ var\(--wama-right-room\)\); \}')
        for side, other in (('left', 'right'), ('right', 'left')):
            self.assertRegex(css, rf'body\[data-{side}-tab\], body\[data-{side}-window\] \{{ --wama-{side}-room: 0px; \}}')
            self.assertRegex(css, rf'body\[data-panels-inner="{side}"\]\s+\{{ --wama-{side}-off: var\(--wama-{other}-room\); \}}')

    def test_the_central_area_and_the_header_read_the_gutters(self):
        css = _read(BASE / 'wama' / 'filemanager' / 'static' / 'filemanager' / 'css' / 'filemanager.css')
        self.assertIn('margin-left: var(--wama-left-gutter, var(--fm-sidebar-width)) !important;', css)
        self.assertIn('margin-right: var(--wama-right-gutter, var(--fm-right-panel-width)) !important;', css)
        self.assertIn('left: var(--wama-left-gutter, var(--fm-sidebar-width)) !important;', css)

    def test_nothing_is_placed_after_the_raw_width_of_a_panel(self):
        offenders = []
        for path in _sources():
            for n, line in enumerate(_read(path).splitlines(), 1):
                if RAW_PLACEMENT.search(line):
                    offenders.append(f'{path.relative_to(BASE)}:{n}: {line.strip()[:90]}')
        self.assertEqual(offenders, [], 'a collapsed panel would leave an empty band — place '
                                        'with var(--wama-left-gutter) / var(--wama-right-gutter):\n'
                                        + '\n'.join(offenders))

    def test_the_guard_sees_a_raw_placement(self):
        # Contre-épreuve du motif : la forme d'avant le 2026-10-10 est bien reconnue.
        self.assertTrue(RAW_PLACEMENT.search('left: var(--fm-sidebar-width, 280px);'))
        self.assertTrue(RAW_PLACEMENT.search('margin-right: var(--fm-right-panel-width) !important;'))
        self.assertFalse(RAW_PLACEMENT.search('left: var(--wama-left-gutter, var(--fm-sidebar-width));'))
        self.assertFalse(RAW_PLACEMENT.search('width: var(--fm-sidebar-width);'))


class PanelEdgeBehaviourTest(SimpleTestCase):

    def test_touch_screens_see_the_handle_without_hovering(self):
        css = _read(COMMON / 'css' / 'wama-panel-toggle.css')
        coarse = css[css.index('@media (pointer: coarse)'):]
        self.assertIn('.wama-panel-edge-pill { opacity: .8;', coarse)

    def test_the_avatar_is_not_loaded_in_a_collapsed_right_panel(self):
        js = _read(COMMON / 'js' / 'wama-avatar-panel.js')
        self.assertIn("classList.contains('wama-right-collapsed')", js)
        self.assertIn('!panelHidden()', js)

    def test_the_settings_hint_reopens_a_collapsed_right_panel(self):
        # « Réglages : volet de droite » pointerait vers un volet replié : la phrase le rouvre.
        hint = _read(BASE / 'wama' / 'common' / 'templates' / 'common' / '_settings_hint.html')
        self.assertIn('data-wama-panel-open="right"', hint)
        # …and it names the edge the panel is at (2026-12-24) : it may be moved to another one.
        self.assertIn('data-wama-panel-where="right"', hint)
        css = _read(COMMON / 'css' / 'wama-inspector.css')
        self.assertIn('body.wama-right-collapsed .wama-settings-hint--collapsed { display: inline; }', css)
        js = _read(COMMON / 'js' / 'wama-panel-toggle.js')
        self.assertIn("closest('[data-wama-panel-open]')", js)

    def test_the_page_is_told_after_the_animation(self):
        js = _read(COMMON / 'js' / 'wama-panel-toggle.js')
        self.assertIn("global.dispatchEvent(new Event('resize'));", js)
        self.assertIn("new CustomEvent('wama:panels'", js)

    def test_the_served_copies_are_the_sources(self):
        for rel in ('css/wama-panel-toggle.css', 'js/wama-panel-toggle.js', 'js/wama-avatar-panel.js',
                    'css/wama-inspector.css'):
            self.assertEqual(_read(COMMON / rel), _read(BASE / 'staticfiles' / 'common' / rel),
                             f'staticfiles/common/{rel} differs from its source — resync')
        rel = Path('filemanager') / 'css' / 'filemanager.css'
        self.assertEqual(_read(BASE / 'wama' / 'filemanager' / 'static' / rel), _read(BASE / 'staticfiles' / rel),
                         f'staticfiles/{rel} differs from its source — resync')

    @skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
    def test_the_script_parses_under_v8(self):
        from py_mini_racer import MiniRacer
        MiniRacer().eval('(function(){' + _read(COMMON / 'js' / 'wama-panel-toggle.js') + '\n})')


class SimplifiedModeRetiredTest(SimpleTestCase):
    """Le mode simplifié est RETIRÉ (2026-10-27, décision de Fabien) : le bouton des volets, le
    « Joindre » du chat et le repli d'office des volets à largeur étroite portent ses usages. Un
    reste — une règle `wama-simple`, une vue, un champ lu — ferait revivre un second mode."""

    TRACES = re.compile(r'wama-simple|switch_ui_mode|wamaSetMode|wamaToggleMode|homeSimple|\bui_mode\b')

    def test_no_trace_of_the_mode_is_left_in_the_code(self):
        offenders = []
        for root in ('wama', 'wama_lab', 'wama_data'):
            for path in (BASE / root).rglob('*'):
                if path.suffix not in ('.py', '.js', '.css', '.html') or not path.is_file():
                    continue
                parts = path.relative_to(BASE).parts
                if ({'vendors', 'migrations', 'tests'} & set(parts)
                        or any(re.search(r'_\d+$', p) for p in parts) or path.name.startswith('tests')):
                    continue
                for n, line in enumerate(_read(path).splitlines(), 1):
                    if self.TRACES.search(line):
                        offenders.append(f'{path.relative_to(BASE)}:{n}: {line.strip()[:90]}')
        self.assertEqual([], offenders)

    def test_the_header_carries_the_panels_switch(self):
        header = _read(BASE / 'wama' / 'templates' / 'includes' / 'header.html')
        self.assertIn('data-wama-panels-switch', header)
        self.assertNotIn('uiModeSwitchBtn', header)
        js = _read(COMMON / 'js' / 'wama-panel-toggle.js')
        self.assertIn("btn.addEventListener('click', function () { setAll(allOpen()); });", js)
