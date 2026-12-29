"""La FILE commune (`common/_queue.html`, 2026-10-20) — barre, conteneur, entrées, état vide.

Décision de Fabien du 19/10 (`ROUTE §F3b`) : la file devient une pièce unique, portée aux dix
apps et au générateur sans exception, avant d'être déclarée comme brique de page. Ce fichier tient
ce que la pièce DÉRIVE (routes, ids, ZIP de lot, icône), ce qu'elle REND (la barre avant le
conteneur, l'état vide toujours là), la bascule commune de cet état vide, et le fait qu'aucune
page ni aucun script d'app ne recompose la file à côté d'elle.
"""
import json
import re
from pathlib import Path
from operator import itemgetter
from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.template import Template
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from wama.common import app_registry
from wama.common.services.mecanismes_scan import code_only
from wama.common.templatetags.wama_actions import queue_context

ROOT = Path(settings.BASE_DIR)
REAL_APPS = sorted(a for a, s in app_registry.APP_CATALOG.items() if not s.get('sandbox'))
PIECE = ROOT / 'wama' / 'common' / 'templates' / 'common' / '_queue.html'
CARD = Template('<div class="wama-card" data-id="{{ elem.id }}"></div>')


def _render(**ctx):
    base = {'card_template': CARD, 'batches': [], 'q_sort': 'recent', 'q_filter': 'all',
            'queue_id': 'q'}
    return render_to_string('common/_queue.html', {**base, **ctx})


def _lot(pk, *elements):
    return {'obj': SimpleNamespace(id=pk, is_unitary=False, total=len(elements), media_type='',
                                   created_at=None),
            'items': [{'elem': SimpleNamespace(id=e), 'output_filename': ''} for e in elements],
            'success_count': 1, 'running_count': 0, 'failure_count': 0, 'has_success': True}


class QueueContextTest(SimpleTestCase):
    """What the piece reads of the app's declaration (`queue_context`)."""

    def test_routes_are_read_under_their_admitted_spellings(self):
        ctx = queue_context('anonymizer')
        self.assertEqual(reverse('anonymizer:clear_all_media'), ctx['clear_url'])
        self.assertEqual(reverse('anonymizer:download_all_media'), ctx['download_url'])
        self.assertEqual(reverse('anonymizer:start_all'), ctx['start_url'])

    def test_a_domain_with_its_own_routes_uses_them(self):
        ctx = queue_context('enhancer', 'audio')
        self.assertEqual(reverse('enhancer:audio_start_all'), ctx['start_url'])
        self.assertEqual(reverse('enhancer:audio_download_all'), ctx['download_url'])

    def test_the_download_is_narrowed_only_when_domains_share_their_routes(self):
        self.assertEqual(reverse('imager:download_all') + '?domain=video',
                         queue_context('imager', 'video')['download_url'])
        self.assertEqual(reverse('enhancer:download_all'),
                         queue_context('enhancer', 'image_video')['download_url'],
                         'the media queue of the enhancer has the routes to itself')

    def test_the_empty_icon_is_the_domain_one_else_the_app_one(self):
        self.assertEqual('fas fa-film', queue_context('imager', 'video')['empty_icon'])
        self.assertEqual(app_registry.app_identity('transcriber')['icon'],
                         queue_context('transcriber')['empty_icon'])

    def test_a_missing_route_gives_an_empty_url_never_a_guess(self):
        self.assertEqual({'start_url': '', 'clear_url': '', 'download_url': '',
                          'progress_url': '', 'progress_key': '', 'settings_url': ''},
                         {k: v for k, v in queue_context('no_such_app').items() if k != 'empty_icon'})


class ServedRouteTest(SimpleTestCase):
    """ONE resolver of the route an app serves for a conventional gesture (`urls_gen.served_route`,
    revérification du 2026-10-20) : the assistant's gestures, the queue's bar and its direct
    manipulation each looped over `reverse` on their own."""

    def test_it_reads_the_admitted_spelling_behind_the_domain_prefix(self):
        from wama.common.manifests.codegen.urls_gen import served_route
        self.assertEqual('clear_all_media', served_route('anonymizer', 'clear_all'))
        self.assertEqual('audio_start_all', served_route('enhancer', 'start_all', prefix='audio_'))
        self.assertEqual('', served_route('no_such_app', 'start_all'))

    def test_the_three_callers_go_through_it(self):
        from wama import tool_api
        with mock.patch('wama.common.manifests.codegen.urls_gen.served_route',
                        return_value='') as served:
            self.assertEqual('', tool_api._route_dispo('anonymizer', 'clear_all', []))
            self.assertEqual('', queue_context('anonymizer')['clear_url'])
            from wama.common.templatetags.wama_actions import queue_dnd_attrs
            self.assertNotIn('data-dnd-reorder-url', str(queue_dnd_attrs('reader')))
        self.assertGreaterEqual(served.call_count, 3)


class BoundedDownloadIsAcceptedTest(TestCase):
    """The piece narrows a queue's ⬇ by `?domain=` when two domains share their routes (read in
    `app_modes`) ; the view that serves it accepts only the domains given to `make_progress_views`
    (400 otherwise). Two declarations of one fact : each bounded ⬇ is CALLED here."""

    def test_every_bounded_download_is_served_not_refused(self):
        from wama.common.tests.tests_endpoints import EveryEndpointAnswersTest
        from wama.common.utils.app_modes import get_domains
        bounded = []
        for app in REAL_APPS:
            for domain in get_domains(app):
                url = queue_context(app, domain['id'])['download_url']
                if '?domain=' in url:
                    bounded.append((app, url))
        self.assertTrue(bounded, 'no bounded download left : the imager narrows its two queues')
        for app, url in bounded:
            self.client.force_login(EveryEndpointAnswersTest._account_for(self, app))
            with self.subTest(url=url):
                self.assertNotEqual(400, self.client.get(url).status_code)


class QueuePieceRenderTest(SimpleTestCase):
    """What the piece renders."""

    def test_the_bar_comes_before_the_container_and_its_ids_come_from_the_queue_id(self):
        html = _render(app='transcriber', queue_id='transcriptQueue')
        bar = html.find('id="transcriptQueue-start-all"')
        container = html.find('<div id="transcriptQueue" class="wama-queue-')
        self.assertNotEqual(-1, bar)
        self.assertNotEqual(-1, container)
        self.assertLess(bar, container, 'in a grid layout the bar would become a cell')
        for suffix in ('-clear-all', '-download-all'):
            self.assertIn(f'id="transcriptQueue{suffix}"', html)
        self.assertIn(f'data-queue-start-url="{reverse("transcriber:start_all")}"', html)
        # The queue is also a brick of the centre (`data-wama-brick`, 2026-10-28, step ④).
        self.assertRegex(html, r'id="transcriptQueue" class="wama-queue-list" data-wama-queue\s+'
                               r'data-wama-brick="queue"\s+data-wama-dnd=')

    def test_the_empty_state_is_always_rendered_and_hidden_when_entries_exist(self):
        empty = re.compile(r'<div class="empty-queue[^"]*"( hidden)?>')
        self.assertIsNone(empty.search(_render(app='reader')).group(1))
        filled = _render(app='reader', batches=[_lot(7, 1, 2)])
        self.assertEqual(' hidden', empty.search(filled).group(1))
        self.assertIn('data-id="1"', filled)

    def test_each_lot_gets_the_zip_of_its_domain(self):
        """The enhancer passed `download_url=batch_dl_url` without ever setting it : its lots had
        no ZIP at all. The piece derives it, with the domain's own routes."""
        audio = _render(app='enhancer', domain='audio', batches=[_lot(7, 1, 2)])
        self.assertIn(reverse('enhancer:audio_batch_download', args=[7]), audio)
        media = _render(app='enhancer', domain='image_video', batches=[_lot(8, 3, 4)])
        self.assertIn(reverse('enhancer:batch_download', args=[8]), media)

    def test_a_lot_route_that_does_not_exist_emits_no_url(self):
        """The opt-in to the shared lot actions is always given ; an absent route stays silent."""
        html = _render(app='reader', batches=[_lot(9, 1, 2)])
        self.assertIn(f'data-batch-delete-url="{reverse("reader:batch_delete", args=[9])}"', html)
        ghost = _render(app='no_such_app', batches=[_lot(9, 1, 2)])
        self.assertIn('batch-delete-btn', ghost)
        self.assertNotIn('data-batch-delete-url', ghost)
        self.assertNotIn('data-batch-zip', ghost)


def _row(pk, *members):
    """A queue row as `build_batches_list` gives it — `members` : (element id, id of the card it
    derives from, or None)."""
    items = [SimpleNamespace(elem=SimpleNamespace(id=e, pk=e, derived_from_id=source,
                                                  derived_label=f'part {e}' if source else ''),
                             output_filename=f'line_{e}.wav') for e, source in members]
    return {'obj': SimpleNamespace(id=pk, pk=pk, is_unitary=len(items) == 1, total=len(items),
                                   media_type='', created_at=None),
            'items': items, 'success_count': 0, 'running_count': 0, 'failure_count': 0,
            'has_success': False}


class FamilyOfACardTest(SimpleTestCase):
    """The FAMILY (2026-11-23 ; Fabien, 19/11 : « un morceau seul n'est plus mis d'office dans un
    lot ; ses pistes s'affichent sous la card source »). The cards derived from a card standing
    alone live in a lot of their own (`derived_cards.family_lot`) ; the queue shows that lot UNDER
    its source card (`batch_common.nest_derived_lots`, `_queue_entry.html`) — a lot like any other,
    so its gestures bear on the derived cards and on them alone."""

    def test_the_lot_of_the_cards_derived_from_a_card_alone_goes_under_it(self):
        from wama.common.utils.batch_common import nest_derived_lots
        source, stems, other = _row(1, (5, None)), _row(2, (6, 5), (7, 5)), _row(3, (8, None), (9, None))
        top = nest_derived_lots([stems, source, other])
        self.assertEqual([source, other], top, 'the lot of the stems left the top level')
        self.assertEqual(([stems], 5), (source['items'][0].derived_lots, stems['derived_of']))
        # Away from its source a derived card is named by what it is of it (`card_label_of`,
        # Fabien : « identifier les pistes par instrument ») ; in the lot of its source — the
        # families born before — it keeps the name of its line. The file name never changes.
        self.assertEqual(['part 6', 'part 7'], [it.card_label for it in stems['items']])
        together = _row(4, (10, None), (11, 10))
        nest_derived_lots([together])
        self.assertEqual(['line_11.wav', 'line_11.wav'],
                         [together['items'][1].card_label, together['items'][1].output_filename])
        self.assertFalse(hasattr(together['items'][0], 'card_label'), 'a card that derives from nothing')

    def test_what_is_not_a_family_stays_an_entry_like_any_other(self):
        from wama.common.utils.batch_common import nest_derived_lots
        # Its source is not on the page ; its cards derive from two sources ; a family kept in
        # the lot of its source (born before) ; two lots that derive from each other (damaged
        # data never makes cards vanish).
        gone = [_row(2, (6, 5), (7, 5))]
        mixed = [_row(1, (5, None)), _row(4, (10, None)), _row(2, (6, 5), (7, 10))]
        together = [_row(1, (5, None), (6, 5))]
        loop = [_row(1, (5, 6)), _row(2, (6, 5))]
        for rows in (gone, mixed, together, loop, [_row(1, (5, None))], []):
            with self.subTest(rows=len(rows)):
                self.assertEqual(rows, nest_derived_lots(list(rows)))
        # A model without the link (no `derived_from_id`) is never read as a family.
        plain = [_lot(7, 1), _lot(8, 2, 3)]
        self.assertEqual(plain, nest_derived_lots(list(plain)))

    def test_the_relation_has_no_depth(self):
        """A card derived from a derived card (a shot of a sequence of a film) : each lot goes under
        ITS source, whatever the level — the display is bounded here, never the data."""
        from wama.common.utils.batch_common import nest_derived_lots
        film, sequence, shots = _row(1, (5, None)), _row(2, (6, 5)), _row(3, (7, 6), (8, 6))
        self.assertEqual([film], nest_derived_lots([film, sequence, shots]))
        self.assertEqual([sequence], film['items'][0].derived_lots)
        self.assertEqual([shots], sequence['items'][0].derived_lots)

    def test_the_page_decoration_reaches_the_cards_nested_under_their_source(self):
        """2026-12-09 (Fabien : « le lot des pistes séparées ne porte pas de pipeline ») — every view
        decorates the TOP rows `build_batches_list` gives ; the derived lots left them, so their cards
        had no band of steps, and their lot no « Étapes du lot ». The source names them
        (`derived_elements`) and `decorate_cards` follows it, at any depth, each card once — the
        derived ones first (2026-12-29): the band of a source reads those of its variations."""
        from unittest import mock
        from wama.common.services import process_pipeline
        from wama.common.utils.batch_common import nest_derived_lots
        film, sequences, shots = _row(1, (5, None)), _row(2, (6, 5), (7, 5)), _row(3, (8, 6))
        top = nest_derived_lots([film, sequences, shots])
        seen = []
        with mock.patch.object(process_pipeline, 'preload'):
            process_pipeline.decorate_cards(
                [it.elem for row in top for it in row['items']] + [None],
                each=lambda item, preloaded: seen.append(item.pk))
        self.assertEqual([8, 6, 7, 5], seen)
        plain = _row(4, (10, None))
        seen.clear()
        with mock.patch.object(process_pipeline, 'preload'):
            process_pipeline.decorate_cards([plain['items'][0].elem],
                                            each=lambda item, preloaded: seen.append(item.pk))
        self.assertEqual([10], seen, 'a card without derived cards is decorated alone')

    def test_a_daughter_of_a_lot_carries_the_lot_of_its_derived_cards(self):
        """2026-11-24 — the source may be the daughter of a lot (a piece among others ; a sequence
        among the sequences of a film) : the lot of its derived cards goes under IT, inside the
        lot, and the lot counts its own daughters only."""
        from wama.common.utils.batch_common import nest_derived_lots
        film = _row(1, (5, None))
        sequences = _row(2, (6, 5), (7, 5))
        shots_a, shots_b = _row(3, (8, 6), (9, 6)), _row(4, (10, 7))
        top = nest_derived_lots([shots_b, film, shots_a, sequences])
        self.assertEqual([film], top)
        self.assertEqual([sequences], film['items'][0].derived_lots)
        self.assertEqual(([shots_a], [shots_b]),
                         tuple(it.derived_lots for it in sequences['items']))
        html = _render(app='reader', batches=top)
        lot = html[html.index('data-batch-id="2"'):]
        first, second = lot.index('data-derived-of="6"'), lot.index('data-derived-of="7"')
        self.assertLess(lot.index('data-id="6"'), first, 'under the daughter it derives from')
        self.assertLess(first, lot.index('data-id="7"'), 'and before the next daughter')
        self.assertIn('data-batch-id="3"', lot[first:second], 'a lot like any other')
        self.assertIn('data-entry-batch-id="4"', lot[second:], 'a lot of one is a card alone')
        self.assertEqual(3, html.count('class="wama-derived"'))
        # A plain lot beside : one of its daughters has derived cards, the other does not.
        pieces, stems = _row(1, (5, None), (8, None)), _row(2, (6, 5))
        self.assertEqual([pieces], nest_derived_lots([pieces, stems]))
        self.assertEqual([stems], pieces['items'][0].derived_lots)
        self.assertFalse(hasattr(pieces['items'][1], 'derived_lots'))

    def test_the_piece_renders_the_family_under_its_source_inside_its_entry(self):
        from wama.common.utils.batch_common import nest_derived_lots
        rows = nest_derived_lots([_row(1, (5, None)), _row(2, (6, 5), (7, 5)), _row(3, (8, None), (9, None))])
        html = _render(app='reader', batches=rows)
        entry = html[html.index('data-entry-batch-id="1"'):html.index('data-batch-id="3"')]
        self.assertLess(entry.index('data-id="5"'), entry.index('class="wama-derived" data-derived-of="5"'),
                        'under its source card')
        family = entry[entry.index('class="wama-derived"'):]
        self.assertIn('class="batch-group mb-2" data-batch-id="2"', family, 'a lot like any other')
        self.assertIn(f'data-batch-delete-url="{reverse("reader:batch_delete", args=[2])}"', family)
        for stem in (6, 7):
            self.assertIn(f'data-id="{stem}"', family)
        # The entry wrapper closes AFTER the family : it moves as one block with its source.
        self.assertEqual(1, html.count('class="wama-derived"'))
        self.assertNotIn('wama-derived', html[html.index('data-batch-id="3"'):], 'nothing under a plain lot')
        self.assertNotIn('wama-derived', _render(app='reader', batches=[_row(1, (5, None))]))

    def test_the_lot_under_its_source_is_its_foot_and_keeps_every_gesture(self):
        """2026-12-29 (Fabien) — the mother card of a lot filed under a card melts into that card: one line instead of
        a second card, with the SAME gestures as any mother card (the stylesheet shows or hides them) ; a lot filed
        under no card is the mother card it was."""
        from wama.common.utils.batch_common import nest_derived_lots
        parts = _row(2, (6, 5), (7, 5))
        for it in parts['items']:
            it.elem.derived_role = 'stem'
        rows = nest_derived_lots([_row(1, (5, None)), parts, _row(3, (8, None), (9, None))])
        html = _render(app='reader', batches=rows)
        foot, plain = html[html.index('data-batch-id="2"'):html.index('data-batch-id="3"')], html[html.index('data-batch-id="3"'):]
        self.assertEqual((1, 0), (foot.count('is-lot-foot'), plain.count('is-lot-foot')))
        for mark in ('data-bs-toggle="collapse"', 'batch-settings-btn', 'batch-start-btn', 'batch-duplicate-btn', 'batch-delete-btn',
                     'data-batch-zip', 'data-batch-field="title"', 'data-batch-field="total_label"',
                     'data-batch-order', 'wcv3-unfold'):
            with self.subTest(mark=mark):
                self.assertIn(mark, plain, 'a gesture of any mother card')
                self.assertIn(mark, foot, 'the foot has it too')
        for mark in ('data-foot-running hidden', 'data-foot-failed hidden'):
            self.assertIn(mark, foot, 'counted on the active cards, there to be shown without a reload')
        self.assertIn('data-one="partie" data-many="parties">2 parties<', foot)
        self.assertRegex(foot, r'data-batch-field="details">part 6, part 7<')

    def test_the_mother_card_of_a_lot_without_source_has_the_sections_of_every_card(self):
        """2026-12-29 (S1, Fabien) — a lot of DIFFERENT files is a whole card whose header speaks of the lot: the five
        sections of `wama-card-v3.css`, hence the columns of the queue and its densities ; its opening zone holds the
        first four, never the buttons."""
        from wama.common.utils.card_layout import CARD_PARTS
        html = _render(app='reader', batches=[_row(3, (8, None), (9, None))])
        head = html[html.index('batch-group-header'):html.index('class="collapse')]
        for part in (one.lstrip('.') for one in CARD_PARTS.values() if '-sec--' in one):
            self.assertEqual(1, head.count(part), part)
        zone = head[head.index('wama-batch-open'):head.index('wcv3-sec--actions')]
        self.assertNotIn('<button', zone, 'a gesture is not an opening')
        for field in ('title', 'total_label', 'success_count', 'total', 'running_count', 'failure_count', 'progress'):
            self.assertIn(f'data-batch-field="{field}"', zone, 'what `updateBatchHeader` keeps up to date')
        self.assertRegex(head, r'Sur les <span data-batch-field="total">2</span> cards')
        self.assertIn('data-lot-state="PENDING"', head)
        self.assertEqual(2, head.count('data-bs-target="#batchItems3"'), 'the zone, and « Voir les 2 cards »')

    def test_the_state_of_a_lot_is_said_the_same_by_the_server_and_the_page(self):
        from wama.common.templatetags.wama_actions import lot_state
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        from django.conf import settings
        source = (settings.BASE_DIR / 'wama/common/static/common/js/queue-actions.js').read_text(encoding='utf-8')
        rule = re.search(r'const state = (counts\.running_count .*?);', source, re.S).group(1)
        v8 = MiniRacer()
        for total, done, running, failed in ((3, 0, 0, 0), (3, 3, 0, 0), (3, 1, 1, 1), (3, 2, 0, 1), (3, 2, 0, 0), (1, 0, 1, 0)):
            counts = {'success_count': done, 'running_count': running, 'failure_count': failed}
            with self.subTest(total=total, **counts):
                self.assertEqual(lot_state({**counts, 'obj': SimpleNamespace(total=total)}),
                                 v8.eval(f'(function (counts, total) {{ return {rule}; }})({json.dumps(counts)}, {total})'))

    def test_what_the_foot_says_of_its_cards(self):
        from wama.common.services.batch_identity import FOOT_NAMES, foot_of
        self.assertEqual({}, foot_of(_row(3, (8, None))), 'a lot filed under no card has no foot')

        def row(roles, statuses=None, **more):
            cards = [SimpleNamespace(pk=i, derived_role=r, derived_label=f'n{i}', status=(statuses or ['SUCCESS'] * 99)[i])
                     for i, r in enumerate(roles)]
            return {'derived_of': 5, 'items': [SimpleNamespace(elem=c) for c in cards],
                    'identity': {'details': ['Modèle : a, b']}, **more}
        said = foot_of(row(['variation:a', 'variation:b', 'variation:c'], ['SUCCESS', 'success', 'PENDING'], inactive={'2'}))
        self.assertEqual(('variations', ['Modèle : a, b'], 2, 2, ['SUCCESS', 'SUCCESS']),
                         (said['noun'], said['details'], said['done'], said['active'], said['dots']), 'a card put aside does not count')
        self.assertEqual(('extrait', ['n0']), itemgetter('noun', 'details')(foot_of(row(['segment:0-5']))))
        self.assertEqual('cards', foot_of(row(['segment:0-5', 'variation:a']))['noun'], 'nothing common is claimed')
        many = foot_of(row(['part'] * (FOOT_NAMES + 2)))['details'][0]
        self.assertTrue(many.startswith('n0, n1') and many.endswith(' et 3 de plus'), many)
        # Its conclusion: the best engine by the measure in front, only when all are measured on the same references.
        models = [{'model_label': m, 'primary_percent': p, 'coherence_percent': c} for m, p, c in
                  (('A', 9.0, 3.0), ('B', 8.0, 4.0), ('C', 7.0, 5.0), ('D', 6.0, 6.0), ('E', 5.0, None))]
        measured = {'models': models, 'front': 'coherence', 'comparable': True}
        said = foot_of(row(['variation:a'], evaluation=measured))
        self.assertEqual(({'label': 'A', 'percent': 3.0}, ['B', 'C'], 1),
                         (said['best'], [o['label'] for o in said['others']], said['more']))
        # A deactivated engine concludes nothing: the page measures the active cards alone (`_mark_inactive`).
        self.assertNotIn('best', foot_of(row(['variation:a'], evaluation=measured, conclusion=None)))
        # … and the queue judges the ACTIVE ones alone, as soon as one is set aside.
        from wama.common.utils import batch_common
        cards = [SimpleNamespace(pk=pk) for pk in (1, 2)]
        for off, judged in ((set(), None), ({'2'}, [cards[0]])):
            with self.subTest(off=off), mock.patch.object(batch_common, '_batch_evaluation') as judge, \
                    mock.patch('wama.common.services.card_activity.inactive_ids', return_value=off):
                lot = {'items': cards, 'evaluation': measured}
                batch_common._mark_inactive([lot])
                self.assertEqual(judged is not None, 'conclusion' in lot)
                self.assertEqual([mock.call(judged)] if judged else [], judge.call_args_list)
        none = foot_of(row(['variation:a'], ['FAILURE'], inactive={'0'}))
        self.assertEqual(('aucune active', '–', [], 0), itemgetter('count', 'ratio', 'dots', 'failed')(none))
        for less in ({**measured, 'comparable': False}, {**measured, 'models': models[:1]}, None):
            self.assertNotIn('best', foot_of(row(['variation:a'], evaluation=less)))

    def test_a_new_derived_card_goes_where_its_family_is(self):
        from wama.common.utils import derived_cards
        source = SimpleNamespace(pk=5)
        sister, stranger = SimpleNamespace(pk=6), SimpleNamespace(pk=8)
        own, home = SimpleNamespace(pk=2, total=1), SimpleNamespace(pk=1, total=2)

        def lot(of, members=()):
            return mock.patch.multiple('wama.common.utils.batch_common',
                                       batch_of=lambda card: of.get(card.pk),
                                       batch_elements=lambda lot, model: list(members))
        with lot({6: own, 5: home}):
            self.assertIs(own, derived_cards.family_lot(source, [sister]), 'where its sisters are')
        with lot({}):
            self.assertIsNone(derived_cards.family_lot(source, []), 'no lot yet : the first opens theirs')
        with lot({5: SimpleNamespace(pk=1, total=1)}):
            self.assertIsNone(derived_cards.family_lot(source, []), 'a card alone stays alone')
        with lot({5: home}, [source, stranger]):
            self.assertIsNone(derived_cards.family_lot(source, []),
                              'the daughter of a lot : its derived cards get a lot of their own too')
        with lot({6: home, 5: home}, [source, sister]):
            self.assertIs(home, derived_cards.family_lot(source, [sister]),
                          'a family born in the lot of its source keeps its place')


class LongQueueIsDeferredTest(SimpleTestCase):
    """Progressive loading (2026-12-25) : `queue_view.defer_cards` says which cards of a long queue
    leave as a shell. What the page SHOWS first comes first : the cards alone, before the cards of
    folded lots."""

    def _items(self, *entries):
        return [i for e in entries for i in e['items']]

    def _defer(self, entries, whole, surface='reader'):
        from wama.common.utils import queue_view
        registry = 'wama.common.utils.detail_registry.DetailRegistry'
        with mock.patch(f'{registry}.surface_of', return_value=surface), \
             mock.patch(f'{registry}.preview_url', side_effect=lambda s, pk: f'/preview/{s}/{pk}/'):
            queue_view.defer_cards(entries, whole)
        return [i.elem.pk for i in self._items(*entries) if getattr(i, 'card_shell', None)]

    def test_the_cards_alone_come_before_the_cards_of_a_folded_lot(self):
        entries = [_row(1, (11, None), (12, None)), _row(2, (21, None)), _row(3, (31, None))]
        self.assertEqual([11, 12], self._defer(entries, 2))

    def test_a_short_queue_is_whole(self):
        entries = [_row(1, (11, None), (12, None)), _row(2, (21, None))]
        self.assertEqual([], self._defer(entries, 3))

    def test_a_running_card_is_never_deferred(self):
        """The apps start following a card when the page loads, on the cards they find running."""
        from wama.common.services.process_runs import OPEN_STATES
        for state in OPEN_STATES:
            for field in ('status', 'shown_state'):
                with self.subTest(state=state, field=field):
                    entries = [_row(1, (11, None), (12, None))]
                    setattr(entries[0]['items'][1].elem, field, state)
                    self.assertEqual([11], self._defer(entries, 0))

    def test_a_card_whose_preview_has_no_address_is_whole(self):
        self.assertEqual([], self._defer([_row(1, (11, None))], 0, surface=None))

    def test_the_lots_filed_under_a_card_are_deferred_too(self):
        entry, nested = _row(1, (11, None)), _row(2, (21, 11), (22, 11))
        entry['items'][0].derived_lots = [nested]
        self._defer([entry], 1)
        self.assertFalse(getattr(entry['items'][0], 'card_shell', None))
        self.assertTrue(all(i.card_shell for i in nested['items']))

    def test_the_page_says_how_many_cards_it_wants_whole(self):
        from django.test import RequestFactory
        from wama.common.utils import queue_view
        for query, asked in (({}, queue_view.WHOLE_CARDS), ({'cards': '0'}, 0), ({'cards': 'all'}, None),
                             ({'cards': 'x'}, queue_view.WHOLE_CARDS)):
            with self.subTest(query=query), mock.patch.object(queue_view, 'defer_cards') as deferred:
                request = RequestFactory().get('/', query)
                request.session = {}
                queue_view.apply_queue_sort_filter(request, [], name_of=lambda e: '')
                self.assertEqual(asked, deferred.call_args[0][1] if deferred.called else None)

    def test_no_shell_where_nothing_could_fill_it(self):
        """The queue fills a shell through the app's `card_html` route : without one, the card is whole."""
        for row in (_row(1, (11, None)), _row(2, (21, None), (22, None))):      # alone, then in a lot
            for item in row['items']:
                item.card_shell = {'preview_url': f'/p/{item.elem.pk}/'}
                item.elem.status = 'SUCCESS'
            with self.subTest(cards=len(row['items'])):
                self.assertEqual(len(row['items']),
                                 _render(app='reader', batches=[row]).count('wama-card-shell-body'))
                self.assertNotIn('wama-card-shell', _render(app='no_such_app', batches=[row]))


class EveryQueueIsThePieceTest(SimpleTestCase):
    """No page and no script of an app composes the queue beside the piece."""

    def _pages(self):
        for app in REAL_APPS:
            page = ROOT / 'wama' / app / 'templates' / app / 'index.html'
            if page.exists():
                yield app, page, code_only(f'wama/{app}/index.html', page.read_text(encoding='utf-8'))

    def test_every_app_page_mounts_the_piece_and_writes_no_queue_by_hand(self):
        mounted, by_hand = {}, []
        for app, page, code in self._pages():
            mounted[app] = code.count("include 'common/_queue.html'")
            for written in ('class="wama-queue-', "'common/_queue_toolbar.html'",
                            "'common/_queue_entry.html'", 'queue_dnd_attrs'):
                if written in code:
                    by_hand.append(f'{page.relative_to(ROOT)} : {written}')
        self.assertEqual([], by_hand, '\n'.join(by_hand))
        self.assertEqual(10, len(mounted), mounted)
        self.assertTrue(all(mounted.values()), mounted)
        self.assertEqual(13, sum(mounted.values()),
                         'imager, enhancer and anonymizer (document, 2026-11-02) have one queue per domain')

    def test_the_grid_reads_the_pieces_of_the_queue_through_the_piece(self):
        """Seven criteria read a piece of the queue in the app's files ; once the piece holds it,
        each must accept the inclusion as its proof — `layout` turned red on the ten apps the
        day of the port, before it read the piece (2026-10-20)."""
        from wama.common.services import conformity_checker as checker
        criteria = (checker._queue_piece, checker._queue_entry, checker._queue_toolbar,
                    checker._queue_actions_common, checker._eta_batch,
                    dict((c.key, c.fn) for c in checker.CRITERIA)['batch_card_common'],
                    dict((c.key, c.fn) for c in checker.CRITERIA)['layout'])
        states = {(app, i): fn(checker._AppFiles(app))[0]
                  for app in REAL_APPS for i, fn in enumerate(criteria)}
        self.assertEqual({k: True for k in states}, states)

    def test_the_generator_writes_the_same_line(self):
        source = (ROOT / 'wama' / 'common' / 'manifests' / 'codegen'
                  / 'templates_gen.py').read_text(encoding='utf-8')
        self.assertIn("include 'common/_queue.html'", source)
        self.assertNotIn("include 'common/_queue_toolbar.html'", source)
        self.assertNotIn("include 'common/_queue_entry.html'", source)

    def test_no_app_script_writes_an_empty_state(self):
        found = []
        for app in REAL_APPS:
            for script in sorted((ROOT / 'wama' / app / 'static').rglob('*.js')):
                rel = script.relative_to(ROOT).as_posix()
                code = code_only(rel, script.read_text(encoding='utf-8', errors='ignore'))
                for written in ('empty-queue', 'empty-state', 'emptyState', 'no-jobs-msg', 'emptyHint'):
                    if written in code:
                        found.append(f'{rel} : {written}')
        self.assertEqual([], found, '\n'.join(found))


class EmptyStateToggleTest(SimpleTestCase):
    """`wama-queue.js` shows the empty state when the last card leaves and hides it when one
    arrives — run in V8 against a minimal fake page (the script touches nothing else here)."""

    FAKE_PAGE = r'''
    var observed = [], storage = {};
    var empty = { hidden: false };
    var queue = { hasCard: false,
        querySelector: function (sel) {
            if (sel === ':scope > .empty-queue') return empty;
            if (sel === '.wama-card') return this.hasCard ? {} : null;
            return null; },
        classList: { contains: function () { return false; } } };
    function MutationObserver(cb) { this.observe = function () { observed.push(cb); }; }
    var document = { readyState: 'complete', cookie: '', head: { appendChild: function () {} },
        getElementById: function () { return null; },
        createElement: function () { return {}; },
        addEventListener: function () {},
        querySelector: function () { return null; },
        querySelectorAll: function (sel) { return sel === '[data-wama-queue]' ? [queue] : []; } };
    function addEventListener() {}
    function clearTimeout() {}
    var setTimeout = setTimeout || function () {};
    var window = this, localStorage = { getItem: function () { return null; }, setItem: function () {} };
    var sessionStorage = { getItem: function () { return null; }, removeItem: function () {} };
    '''

    def _run(self, served):
        from py_mini_racer import MiniRacer
        ctx = MiniRacer()
        ctx.eval(self.FAKE_PAGE)
        ctx.eval(served)
        return ctx

    def test_the_empty_state_follows_the_cards(self):
        served = (ROOT / 'staticfiles' / 'common' / 'js' / 'wama-queue.js').read_text(encoding='utf-8')
        source = (ROOT / 'wama' / 'common' / 'static' / 'common' / 'js'
                  / 'wama-queue.js').read_text(encoding='utf-8')
        self.assertEqual(source, served, 'staticfiles/ serves another wama-queue.js')
        ctx = self._run(served)
        self.assertGreater(ctx.eval('observed.length'), 0, 'the queue is not observed')
        self.assertFalse(ctx.eval('empty.hidden'), 'an empty queue must show its message')
        ctx.eval('queue.hasCard = true; observed[0]();')
        self.assertTrue(ctx.eval('empty.hidden'), 'a card arrived : the message must go')
        ctx.eval('queue.hasCard = false; observed[0]();')
        self.assertFalse(ctx.eval('empty.hidden'), 'the last card left : the message must come back')


class FocusOpensTheLotOfTheCardTest(SimpleTestCase):
    """`WamaQueue.focusCard` on a card kept in a FOLDED lot opens the lot first, then centres the
    card (2026-11-17, relevé par Fabien : a card that became a lot through its separated stems came
    back after the reload as a CLOSED lot, its content out of sight — measured in the browser on a
    witness lot). Opened through Bootstrap, so the remembered state and the one-open-pile rule see
    it; the card is centred once the lot is open. Same served file, same fake page."""

    LOT = r'''
    var scrolled = [], shows = 0, listeners = {};
    var fold = { classList: { set: {}, contains: function (c) { return !!this.set[c]; },
                              add: function (c) { this.set[c] = true; } },
        addEventListener: function (n, f) { listeners[n] = f; },
        removeEventListener: function (n) { delete listeners[n]; } };
    var bootstrap = { Collapse: { getOrCreateInstance: function (el) { return { show: function () {
        shows++; el.classList.add('show'); if (listeners['shown.bs.collapse']) listeners['shown.bs.collapse'](); } }; } } };
    function card(inLot) { return { classList: { add: function () {}, remove: function () {} },
        get offsetWidth() { return 0; }, click: function () {},
        closest: function (sel) { return inLot && sel === '.collapse[data-wama-batch-key]' ? fold : null; },
        scrollIntoView: function () { scrolled.push(fold.classList.contains('show')); } }; }
    function setTimeout() {}
    '''

    SERVED = ROOT / 'staticfiles' / 'common' / 'js' / 'wama-queue.js'
    FAKE_PAGE = EmptyStateToggleTest.FAKE_PAGE
    _run = EmptyStateToggleTest._run

    def test_a_card_in_a_folded_lot_is_shown_with_its_lot(self):
        served = self.SERVED.read_text(encoding='utf-8')
        ctx = self._run(self.LOT + served)
        ctx.eval('WamaQueue.focusCard(card(true), {scroll: "center"})')
        self.assertEqual(1, ctx.eval('shows'), 'the folded lot must open')
        self.assertEqual('[true]', ctx.eval('JSON.stringify(scrolled)'),
                         'the card is centred once its lot is open')
        ctx.eval('WamaQueue.focusCard(card(true), {scroll: "center"})')
        self.assertEqual(1, ctx.eval('shows'), 'an open lot is not opened again')
        ctx.eval('WamaQueue.focusCard(card(false), {scroll: "center"})')
        self.assertEqual(3, ctx.eval('scrolled.length'), 'a card outside any lot is centred at once')
