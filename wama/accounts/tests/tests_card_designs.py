"""Densités de card : la DÉCLARATION (`UserProfile.CARD_DESIGNS`) et ses consommateurs disent la
même chose (CARD_DESIGN §11.6bis, refonte du 2026-09-28).

Une densité vit à cinq endroits — le choix du modèle, le menu de la barre de file, les
sélecteurs `[data-card-design="…"]` des feuilles de style, les valeurs de REPLI des gabarits et
du JS, et la vue qui l'enregistre. Rien ne les liait : retirer l'ancien « Détaillé » (v1) a
demandé de trouver ses sélecteurs CSS à la main. Ces tests les confrontent en PARCOURANT le
dépôt, sans nommer aucune densité — une densité ajoutée, retirée ou renommée demain est vue
sans qu'on les touche.
"""
import json
import re
from html.parser import HTMLParser
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from wama.accounts.models import UserProfile

ROOT = Path(settings.BASE_DIR)
MENU = ROOT / 'wama' / 'common' / 'templates' / 'common' / 'toolbar' / '_densite.html'
CSS_SELECTOR = re.compile(r'\[data-card-design="([^"]+)"\]')
# Repli quand le profil ne dit rien : `card_design|default:'v3'` (gabarits), `|| 'v3'` (JS).
TEMPLATE_FALLBACK = re.compile(r"card_design\|default:'([^']+)'")
JS_FALLBACK = re.compile(r"dataset\.design\s*\|\|\s*'([^']+)'")


def _declared():
    return [value for value, _label in UserProfile.CARD_DESIGNS]


def _default():
    return UserProfile._meta.get_field('card_design').default


def _blocks(css):
    """`[(header, body)]` of the rules of `css` at its first level, nested rules left in the body."""
    out, depth, head, start = [], 0, 0, 0
    for at, char in enumerate(css):
        if char == '{':
            depth += 1
            start = at + 1 if depth == 1 else start
        elif char == '}':
            depth -= 1
            if not depth:
                out.append((css[head:start - 1].strip(), css[start:at]))
                head = at + 1
        elif char == ';' and not depth:
            head = at + 1
    return out


def _fold_blocks(css):
    """`[(whom the density applies to, [(header, body)] of what it does)]` : ONE block per density that folds, its
    unfold button and its folds under the same selector."""
    found = [(header, _blocks(body)) for header, body in _blocks(css)
             if '[data-card-design=' in header and ':not(.inspector-selected' in body]
    assert len(found) == 2, 'one block per density that folds'
    return found


def _folded(rules):
    """`(header, body)` of the rule that folds a card nobody touches."""
    (found,) = [rule for rule in rules if ':not(.inspector-selected' in rule[0]]
    return found


def _sources(pattern):
    # Sources SERVIES par les apps (pas `staticfiles/`, copie de déploiement, ni les jumelles
    # gitignorées : elles recopient ces fichiers et suivent leur source ; ni le code tiers de
    # `vendors/`, où un DOSSIER peut porter l'extension — `animate.css`).
    for base in ('wama', 'wama_lab', 'wama_data'):
        for path in (ROOT / base).rglob(pattern):
            rel = str(path.relative_to(ROOT))
            if (not path.is_file() or re.search(r'[\\/]vendors[\\/]', rel)
                    or re.search(r'[\\/]\w+_\d\d[\\/]', rel)):
                continue
            yield path


class CardDesignDeclarationTest(TestCase):

    def test_the_menu_offers_exactly_the_declared_designs_in_their_order(self):
        offered = re.findall(r'wama-design-opt" data-value="([^"]+)"', MENU.read_text(encoding='utf-8'))
        self.assertEqual(offered, _declared())

    def test_the_default_is_a_declared_design_and_is_listed_first(self):
        self.assertIn(_default(), _declared())
        self.assertEqual(_declared()[0], _default(), "le menu s'ouvre sur le défaut")

    def test_every_css_selector_names_a_declared_design(self):
        # Un sélecteur qui vise une densité non déclarée est du CSS MORT (cas de l'ex-v1).
        seen = {}
        for path in _sources('*.css'):
            for value in CSS_SELECTOR.findall(path.read_text(encoding='utf-8')):
                seen.setdefault(value, str(path.relative_to(ROOT)))
        self.assertTrue(seen, 'garde à vide : aucun sélecteur de densité trouvé')
        unknown = {v: p for v, p in seen.items() if v not in _declared()}
        self.assertEqual(unknown, {})

    def test_no_design_hides_the_feeding_zone_of_the_input_card(self):
        # Décision de Fabien (2026-09-28) : en Affiné comme en Compact, la card d'ENTRÉE se
        # REPLIE et toute interaction l'ouvre. Une règle de densité qui masque sa zone
        # d'alimentation la laisse sans tuile d'import même ouverte (cas de l'ex-règle v2).
        offending = []
        for path in _sources('*.css'):
            css = re.sub(r'/\*.*?\*/', '', path.read_text(encoding='utf-8'), flags=re.S)
            for selector in re.findall(r'([^{}]+)\{', css):
                if CSS_SELECTOR.search(selector) and 'wama-input-preview' in selector:
                    offending.append((str(path.relative_to(ROOT)), selector.strip()))
        self.assertEqual(offending, [])

    def test_every_design_other_than_the_default_has_its_own_rules(self):
        # Le défaut est le rendu de BASE (règles sans sélecteur) ; une autre densité sans aucune
        # règle serait une option de menu qui ne change rien.
        styled = set()
        for path in _sources('*.css'):
            styled.update(CSS_SELECTOR.findall(path.read_text(encoding='utf-8')))
        missing = [v for v in _declared() if v != _default() and v not in styled]
        self.assertEqual(missing, [])

    def test_every_fallback_equals_the_declared_default(self):
        fallbacks = []
        for path in _sources('*.html'):
            fallbacks += [(str(path.relative_to(ROOT)), v)
                          for v in TEMPLATE_FALLBACK.findall(path.read_text(encoding='utf-8'))]
        for path in _sources('*.js'):
            fallbacks += [(str(path.relative_to(ROOT)), v)
                          for v in JS_FALLBACK.findall(path.read_text(encoding='utf-8'))]
        self.assertGreaterEqual(len(fallbacks), 3, 'garde à vide : menu, journal et JS en portent un')
        self.assertEqual([f for f in fallbacks if f[1] != _default()], [])


class CardDesignSavingTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user('densite', password='x')
        self.client.force_login(self.user)
        self.url = reverse('accounts:profile-layout')

    def _post(self, value):
        return self.client.post(self.url, data=json.dumps({'card_design': value}),
                                content_type='application/json')

    def test_each_declared_design_is_saved_to_the_profile(self):
        for value in _declared():
            self.assertEqual(self._post(value).status_code, 200, value)
            self.assertEqual(UserProfile.objects.get(user=self.user).card_design, value)

    def test_an_undeclared_design_is_refused_and_leaves_the_profile_alone(self):
        self._post(_default())
        response = self._post('v1')   # l'ex-« Détaillé », retiré le 2026-09-28
        self.assertEqual(response.status_code, 400)
        self.assertEqual(UserProfile.objects.get(user=self.user).card_design, _default())


class _CardParent(HTMLParser):
    """The classes of the element that holds `.wcv3` in a card template (its Django tags taken out)."""
    VOID = {'input', 'img', 'br', 'hr', 'source', 'meta', 'link', 'wbr'}

    def __init__(self):
        super().__init__()
        self.stack, self.found = [], None

    def handle_starttag(self, tag, attrs):
        classes = (dict(attrs).get('class') or '').split()
        if 'wcv3' in classes and self.found is None:
            self.found = self.stack[-1] if self.stack else []
        if tag not in self.VOID:
            self.stack.append(classes)

    def handle_endtag(self, tag):
        if tag not in self.VOID and self.stack:
            self.stack.pop()


class CardArrangementTest(TestCase):
    """The card, a COMPOSED brick (2026-12-24, `common/utils/card_layout`, WAMA_VOLETS §3-ter step 6) : its
    parts are arranged like the bricks of a page, one arrangement for every card, rendered as one stylesheet."""

    def setUp(self):
        self.user = User.objects.create_user('agencement', password='x')
        self.client.force_login(self.user)

    def _state(self):
        from wama.common.utils.card_layout import card_state
        return card_state(User.objects.get(pk=self.user.pk))

    def _nested(self, tree, **more):
        from wama.common.surfaces import nest_ids
        return self.client.post(reverse('common:panel_layout', args=['card']), content_type='application/json',
                                data=json.dumps({'frozen': True, 'nests': {nest_ids(tree)[0]: tree}, **more}))

    def test_the_parts_are_the_registry_ones_and_every_density_states_what_it_hides(self):
        from wama.common.surfaces import BRICKS, CARD_BRICK
        from wama.common.utils.card_layout import CARD_PARTS, DENSITY_HIDES, OWN_DESIGN
        self.assertEqual(set(BRICKS[CARD_BRICK].contains), set(CARD_PARTS))
        self.assertEqual(set(DENSITY_HIDES), set(_declared()))
        css = re.sub(r'/\*.*?\*/', '', (ROOT / 'wama/common/static/common/css/wama-card-v3.css').read_text(encoding='utf-8'),
                     flags=re.S)
        folds = _fold_blocks(css)
        for density, hidden in DENSITY_HIDES.items():        # what is declared is what the stylesheet does
            taken = ' '.join(_folded(rules)[1] for scope, rules in folds
                             if f'[data-card-design="{density}"]' in re.split(r',\s*\[data-card-design="auto"', scope)[0])
            if density == 'auto':                             # it draws nothing of its own : it is IN both blocks
                self.assertTrue(all('[data-card-design="auto"]' in scope for scope, _rules in folds))
                continue
            self.assertEqual(set(hidden), {
                part for part, selector in CARD_PARTS.items()
                for rule in re.findall(r'([^{};]*)\{\s*display:\s*none', re.sub(r'@container[^{]*\{(?:[^{}]*\{[^{}]*\})*', '', taken))
                if selector in [one.strip() for one in re.sub(r'^:is\((.*)\)$', r'\1', rule.strip()).split(',')]}, density)
        self.assertNotIn(OWN_DESIGN, _declared(), 'an arrangement is not a density of the profile')

    def test_the_card_touched_is_whole_in_every_density_and_a_kept_one_opens_by_one_step(self):
        """The rule of 2026-12-26 (CARD_DESIGN §11.6ter) : no density folds a card outside the block whose header
        leaves out the card chosen, the lot chosen and the card in front of the pile ; a card KEPT open from the
        one-line density still leaves its preview out, one from the density above shows everything."""
        css = re.sub(r'/\*.*?\*/', '', (ROOT / 'wama/common/static/common/css/wama-card-v3.css').read_text(encoding='utf-8'), flags=re.S)
        folds = _fold_blocks(css)
        for scope, body in _blocks(css):
            if '[data-card-design=' in scope and 'own' not in scope and scope not in [one for one, _rules in folds]:
                self.assertNotIn('display: none', body, scope)
        (_refined, refined), (_compact, compact) = folds
        for rules in (refined, compact):
            header = _folded(rules)[0]
            for touched in ('.inspector-selected,', '.inspector-selected > .wama-card', '.is-stack-focus'):
                self.assertIn(touched, header)
            self.assertIn('.wama-queue-stacked .wama-card:not(.is-stack-focus)', header, 'in a pile, the one in front only')
            # The unfold button is shown under the SAME selector as the folds, whatever the card touched.
            shown = [head for head, body in rules if re.search(r'\.wcv3-unfold\s*\{\s*display: block', f'{head} {{{body}}}')]
            self.assertEqual(['&:not(.is-batch)' if rules is refined else '.wcv3-unfold'], shown)
        self.assertIn('&:not(.is-kept)', _folded(refined)[0])
        self.assertNotIn('.is-kept', _folded(compact)[0])
        kept = [head for head, _body in _blocks(_folded(compact)[1]) if 'is-kept' not in head]
        self.assertEqual([':is(.wcv3-view, .wcv3-inputs, .wcv3-preview, .wama-card-preview)'], kept,
                         'kept open, a one-line card only lacks its files and its preview')
        self.assertEqual(1, css.count('.wcv3-unfold { display: none'), 'hidden by default, shown by the blocks alone')

    def test_the_adaptive_density_counts_the_levels_of_the_lot_entered(self):
        """Each level written for the queue is written for the lot one has ENTERED (`.wama-depth-root`)."""
        css = re.sub(r'/\*.*?\*/', '', (ROOT / 'wama/common/static/common/css/wama-card-v3.css').read_text(encoding='utf-8'), flags=re.S)
        for scope, _rules in _fold_blocks(css):
            levels = [part.strip() for part in re.split(r',\s*(?=\[data-card-design)', scope) if '.wama-derived' in part]
            self.assertTrue(levels)
            outside = [part.replace(':not([data-queue-entered])', '') for part in levels if 'wama-depth-root' not in part]
            self.assertEqual(sum(':not([data-queue-entered])' in part for part in levels), len(outside), scope)
            clean = lambda part: re.sub(r'\)*\s*\.wama-card$', '', part).rstrip(') ')
            self.assertEqual({clean(part) for part in outside},
                             {clean(part.replace(' .wama-depth-root', '')) for part in levels if 'wama-depth-root' in part})

    def test_every_card_can_be_kept_open(self):
        """The unfold button is rendered on every card : by the steps band every app card includes, the mother card
        of a lot and the card of the journal."""
        common = ROOT / 'wama/common/templates/common'
        for name in ('_card_processes.html', '_batch_card.html', '_journal_card.html'):
            text = re.sub(r'\{% comment.*?endcomment %\}', '', (common / name).read_text(encoding='utf-8'), flags=re.S)
            self.assertIn("{% include 'common/_card_unfold.html' %}", text, name)
            before = text[:text.index('_card_unfold.html')]
            self.assertEqual(before.count('{% if') , before.count('{% endif'), f'{name} : under no condition')

    def test_the_adaptive_widths_are_those_of_the_card(self):
        from wama.common.utils.card_layout import NARROW_BELOW, WIDE_ABOVE
        css = (ROOT / 'wama/common/static/common/css/wama-card-v3.css').read_text(encoding='utf-8')
        self.assertIn(f'--wama-card-room-wide: {WIDE_ABOVE}; --wama-card-room-narrow: {NARROW_BELOW};', css)
        js = (ROOT / 'wama/common/static/common/js/wama-card-v3.js').read_text(encoding='utf-8')
        for width in (WIDE_ABOVE, NARROW_BELOW):
            self.assertNotIn(str(width), js, 'declared once, by the sheet')

    def test_the_assistant_sets_the_density_as_the_menu_does(self):
        from wama.tool_api import set_card_density
        self._nested({'rows': [{'brick': 'card_state', 'size': 1}, {'brick': 'card_input', 'size': 1}]})
        for value in (*reversed(_declared()), 'own'):
            self.assertEqual(value, set_card_density(self.user, value)['density'])
            self.assertEqual(value, self._state()['design'])
        self.assertEqual(_default(), UserProfile.objects.get(user=self.user).card_design, 'the density chosen last is kept')
        self.assertIn('error', set_card_density(self.user, 'v1'))

    def test_every_card_template_carries_the_parts_under_a_body_of_its_own(self):
        """The stylesheet names a part by its class and makes a grid of the element AROUND `.wcv3` : the card
        itself is the measured container, it cannot be that grid."""
        from wama.common.utils.card_layout import CARD_PARTS
        sections = [selector.lstrip('.') for selector in CARD_PARTS.values() if '-sec--' in selector]
        cards = [path for path in _sources('*.html') if 'wcv3-sec--input' in path.read_text(encoding='utf-8')]
        self.assertGreaterEqual(len(cards), 11, 'garde à vide')
        for path in cards:
            with self.subTest(card=str(path.relative_to(ROOT))):
                html = path.read_text(encoding='utf-8')
                self.assertEqual([c for c in sections if c not in html], [])
                if path.parent.name != 'common':             # the journal has neither steps nor preview
                    self.assertIn('common/_card_processes.html', html)
                    self.assertIn('wama-card-preview', html + 'wama-card-preview' * ('_card_preview.html' in html))
                parent = _CardParent()
                parent.feed(re.sub(r'\{%.*?%\}|\{\{.*?\}\}|\{#.*?#\}', '',
                                   re.sub(r'\{% comment.*?endcomment %\}', '', html, flags=re.S), flags=re.S))
                self.assertTrue(parent.found)
                self.assertNotIn('wama-card', parent.found)

    def test_an_arrangement_is_kept_once_for_every_card_and_rendered_as_one_sheet(self):
        self.assertEqual(('v3', '', ''), tuple(self._state()[k] for k in ('design', 'arranged', 'css')))
        tree = {'rows': [{'columns': [{'brick': 'card_actions', 'size': 1}, {'brick': 'card_input', 'size': 3}], 'size': 1},
                         {'brick': 'card_state', 'size': 1}]}
        answer = self._nested(tree, removed=['card_output', 'card_input'], collapsed={'card_settings': True}).json()['card']
        self.assertEqual(('own', 'stored'), (answer['design'], answer['arranged']))
        state = self._state()
        self.assertEqual(state['css'], answer['css'])
        self.assertEqual(['card_output'], answer['removed'], 'the input of a card is not removable')
        css = state['css']
        self.assertIn('.wcv3-sec--output { display: none !important; }', css)
        self.assertIn('.wcv3-sec--settings > :not(.wcv3-lbl) { display: none !important; }', css)
        self.assertIn('minmax(0, 0.25fr) minmax(0, 0.75fr)', css, 'the widths chosen')
        self.assertLess(css.index('.wcv3-sec--actions { grid-area'), css.index('.wcv3-sec--input { grid-area'))
        for selector in ('.wcv3-sec--settings', '.wcv3-processes', '.wama-card-preview'):
            self.assertIn(f'{selector} {{ grid-area', css, 'a part the page did not name is not lost')
        self.assertEqual(2, css.count('.wama-batch-tail { display: contents; }'), 'the steps of a mother card are placed too')
        self.assertIn('.wama-batch-tail > .wama-foot-toggle { grid-area: ', css, 'and what opens the lot stays below them')
        page = self.client.get(reverse('common:journal')).content.decode()
        self.assertIn(css, page)
        self.assertIn('data-card-design="own"', page)

    def test_a_density_goes_first_without_losing_the_arrangement(self):
        self._nested({'rows': [{'brick': 'card_state', 'size': 1}, {'brick': 'card_input', 'size': 1}]})
        url = reverse('accounts:profile-layout')
        for value, design in ((_declared()[-1], _declared()[-1]), ('own', 'own')):
            self.assertEqual(200, self.client.post(url, data=json.dumps({'card_design': value}),
                                                   content_type='application/json').status_code)
            self.assertEqual((design, 'stored'), (self._state()['design'], self._state()['arranged']))
        self.assertIn(UserProfile.objects.get(user=self.user).card_design, _declared())
        self.client.post(reverse('common:brick_layouts_reset'), {'page': 'card'}, HTTP_ACCEPT='application/json')
        self.assertEqual((_declared()[-1], ''), (self._state()['design'], self._state()['arranged']))

    def test_the_assistant_arranges_the_cards_by_the_gestures_of_a_page(self):
        from wama.tool_api import arrange_page_brick, get_page_bricks, remove_page_brick
        said = get_page_bricks(self.user, 'card')
        self.assertNotIn('error', said)
        done = arrange_page_brick(self.user, 'card', 'nest', 'card_state', target='card_input', side='left')
        self.assertNotIn('error', done)
        self.assertIn('columns(card_state,card_input', str(get_page_bricks(self.user, 'card')['arrangement']))
        for gesture in ('pin', 'superpose'):                 # said by the card, not by what the gesture lacks
            self.assertIn('restent dans la card',
                          arrange_page_brick(self.user, 'card', gesture, 'card_state', target='card_input', side='left')['error'])
        self.assertNotIn('error', remove_page_brick(self.user, 'card', 'card_preview'))
        self.assertIn('.wama-card-preview { display: none', self._state()['css'])
        self.assertIn('error', remove_page_brick(self.user, 'card', 'card_actions'))

    def test_the_files_and_the_preview_share_one_box_until_an_arrangement_parts_them(self):
        """2026-12-31 : two tabs of one box. Parted, each shows by itself ; arranged BEFORE the files had a part, a card
        keeps them with its preview and loses them with it."""
        from django.template.loader import get_template
        from wama.common.utils.card_layout import CARD_TABS, TABS_BOX, with_inputs
        from wama.tool_api import arrange_page_brick
        self.assertIn(f'<div class="{TABS_BOX[1:]}', get_template('common/_card_preview.html').template.source)
        self.assertNotIn('error', arrange_page_brick(self.user, 'card', 'nest', 'card_state', target='card_input', side='left'))
        together = self._state()['css']
        self.assertIn(f'{TABS_BOX} {{ grid-area', together)
        self.assertNotIn(f'{TABS_BOX} {{ display: contents', together)
        self.assertNotIn('error', arrange_page_brick(self.user, 'card', 'nest', 'card_inputs', target='card_input', side='bottom'))
        self.assertIn(f'{TABS_BOX} {{ display: contents', self._state()['css'])
        before = {'nests': {'card_state': {'rows': [{'brick': 'card_state'}, {'brick': 'card_preview'}]}}, 'removed': []}
        rows = with_inputs(before)['nests']['card_state']['rows']
        self.assertEqual(list(CARD_TABS), [tab['brick'] for tab in rows[1]['tabs']])
        self.assertEqual(set(CARD_TABS), set(with_inputs({**before, 'removed': ['card_preview']})['removed']))

    def test_an_arrangement_kept_before_a_part_was_born_can_still_be_changed(self):
        """The page sends back the mark of what it read : a part added on reading changes both sides, or none."""
        from wama.common.utils.card_layout import CARD_PAGE
        from wama.common.utils.user_settings import save_user_app_settings
        from wama.common.utils.volet import LAYOUT_SETTING, keep_sent, layout_home
        old = {'nests': {'card_state': {'rows': [{'brick': 'card_state'}, {'brick': 'card_input'}, {'brick': 'card_preview'}]}}}
        save_user_app_settings(self.user, CARD_PAGE, {LAYOUT_SETTING: old})
        config = self._state()['config']
        self.assertTrue(config['mark'])
        home = layout_home(CARD_PAGE, self.user)
        self.assertNotIn('error', keep_sent(self.user, home, {**home['layout'](), 'mark': config['mark']}))

    def test_a_gesture_starts_from_the_card_of_the_density_and_what_it_gives_is_kept(self):
        """The first gesture of an account whose density hides parts leaves them hidden, on the page and by the
        assistant ; a card brought back to the declared one is kept, or the density would come back instead."""
        from wama.common.utils.card_layout import DENSITY_HIDES
        from wama.tool_api import add_page_brick, arrange_page_brick
        density, hidden = next((key, parts) for key, parts in DENSITY_HIDES.items() if parts)
        UserProfile.objects.filter(user=self.user).update(card_design=density)
        self.user.refresh_from_db()
        state = self._state()
        self.assertEqual((density, ''), (state['design'], state['arranged']))
        self.assertEqual(list(hidden), state['config']['hides'][density])
        self.assertNotIn('error', arrange_page_brick(self.user, 'card', 'nest', 'card_state', target='card_input', side='left'))
        self.assertEqual(list(hidden), self._state()['config']['removed'])
        self.client.post(reverse('common:brick_layouts_reset'), {'page': 'card'}, HTTP_ACCEPT='application/json')
        for part in hidden:
            self.assertNotIn('error', add_page_brick(self.user, 'card', part))
        self.assertEqual(('own', []), (self._state()['design'], self._state()['config']['removed']))
        answer = self.client.post(reverse('common:brick_layouts_reset'), {'page': 'card'}, HTTP_ACCEPT='application/json')
        self.assertEqual((density, ''), tuple(answer.json()['card'][k] for k in ('design', 'css')))

    def test_a_page_says_what_it_lets_be_done_with_its_cards(self):
        from unittest import mock

        from wama.common import app_registry
        from wama.common.surfaces import ARRANGE_LEVELS
        from wama.common.utils.card_layout import card_state
        page, levels = next(iter(app_registry.APP_CATALOG)), list(ARRANGE_LEVELS)
        for rank, level in enumerate(levels):
            with mock.patch.dict(app_registry.APP_CATALOG[page], {'arranging': level}):
                self.assertEqual({one: rank >= levels.index(one) for one in levels[1:]},
                                 card_state(self.user, page)['config']['may'], level)

    def test_the_two_width_steps_are_those_of_the_stylesheet_and_the_narrow_one_orders_every_part(self):
        from wama.common.utils.card_layout import CARD_PARTS, NARROW_BELOW, WIDE_ABOVE
        css = (ROOT / 'wama/common/static/common/css/wama-card-v3.css').read_text(encoding='utf-8')
        for step in (WIDE_ABOVE, NARROW_BELOW):
            self.assertIn(f'@container (max-width: {step}px)', css)
        order = ['card_preview', *(key for key in CARD_PARTS if key != 'card_preview')]
        sheet = self._nested({'rows': [{'brick': key, 'size': 1} for key in order]}).json()['card']['css']
        narrow = next(line for line in sheet.splitlines() if line.startswith(f'@container (max-width: {NARROW_BELOW}px)'))
        # The preview stands BESIDE `.wcv3` : both are laid out by the element around, or its order says nothing.
        self.assertIn('> .wcv3 { display: contents; }', narrow)
        self.assertIn(f'{CARD_PARTS["card_preview"]} {{ order: 1; }}', narrow)
        self.assertNotIn('.wcv3 > .wama-card-preview', narrow)

    def test_the_cards_cost_two_reads_and_nothing_to_a_visitor(self):
        """Read by every page (`base.html`) : the settings at once, then the validated arrangements."""
        from django.contrib.auth.models import AnonymousUser
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from wama.common.utils.card_layout import card_state
        account = User.objects.select_related('profile').get(pk=self.user.pk)
        for user, reads in ((account, 2), (AnonymousUser(), 0)):
            with CaptureQueriesContext(connection) as seen:
                card_state(user, 'common')
            self.assertEqual(reads, len([q for q in seen if q['sql'].startswith('SELECT')]), user)
