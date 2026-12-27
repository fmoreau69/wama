"""Les démonstrations rejouées (`services/demo_replay.py`, 2026-12-27) — le contrat, sur ce que les apps DÉCLARENT.

Ce qui se garde ici : une déclaration se joue ; une card du compte « Démo » se lit par son adresse et n'entre
dans aucune file ; la page de démonstration ne montre que son scénario et n'écrit rien. Ce que la page FAIT
(pointeur, clics, retour en arrière) se joue la nuit, dans un navigateur (`services/ui_smoke_demo.py`).
"""
from dataclasses import replace
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser, Group
from django.core.cache import cache
from django.http import Http404
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse

from wama.common.services import demo_replay
from wama.common.services.demo_replay import Demo, DemoCard, DemoStep, all_demos, cards_of, demo_account, prepare
from wama.common.utils import scoping
from wama.common.utils.media_paths import readable_by

User = get_user_model()


def an_account(name, *roles):
    account = User.objects.create_user(name)
    for role in roles or ('communication', 'recherche'):
        account.groups.add(Group.objects.get_or_create(name=f'role:{role}')[0])
    return account


def prepared(demo):
    """`prepare`, sans worker : l'ajout est le vrai outil de l'app, le lancement rend la card terminée."""
    from wama.tool_api import execute_tool

    def without_worker(name, args, user):
        if not name.startswith('start_'):
            return execute_tool(name, args, user)
        model = demo_replay._model_of(demo)
        model.objects.filter(pk=next(iter(args.values()))).update(status='SUCCESS')
        return {'status': 'queued'}
    with mock.patch('wama.tool_api.execute_tool', side_effect=without_worker):
        return prepare(demo, timeout_s=5)


class PlayableDemoTest(SimpleTestCase):
    STEP = DemoStep('Une légende.', '{a} .settings-btn')
    CARDS = (DemoCard('a', 'a.png', 'x:y'), DemoCard('b', 'b.png', 'x:y', demo_replay.DONE))

    def test_every_registrar_registers_and_every_demo_can_be_played(self):
        demos = all_demos()
        self.assertEqual([], demo_replay.FAILED_REGISTRARS)
        self.assertTrue(demos)
        for demo in demos:
            with self.subTest(demo=f'{demo.app}.{demo.id}'):
                self.assertEqual([], demo_replay.problems_of(demo))
                path = reverse(demo.page)
                self.assertEqual(demo, demo_replay.demo_at(path, demo.id), 'its page does not open it')
                for card in demo.cards:
                    module, _, name = card.media.partition(':')
                    witness = getattr(__import__(module, fromlist=[name]), name)
                    self.assertTrue(witness(), card.key)

    def test_a_declaration_that_cannot_be_played_is_turned_down(self):
        wrong = {
            'no step': (),
            'unknown gesture': (replace(self.STEP, gesture='wave'),),
            'unknown card': (replace(self.STEP, target='{zz} .x'),),
            'no value': (replace(self.STEP, gesture='choose'),),
            'a process that becomes nothing': (replace(self.STEP, gesture='process'),),
            'no caption': (replace(self.STEP, caption=' '),),
        }
        for name, steps in wrong.items():
            with self.subTest(case=name), self.assertRaises(ValueError):
                demo_replay.register_demo(Demo('t', 'nowhere', 'T', 'home', self.CARDS, steps))
        self.assertEqual([], demo_replay.problems_of(Demo('t', 'nowhere', 'T', 'home', self.CARDS, (self.STEP,))))

    def test_a_failed_registrar_is_remembered_after_the_first_reading(self):
        with mock.patch.object(demo_replay, '_REGISTRARS', ['wama.nowhere:x']), \
                mock.patch.object(demo_replay, 'FAILED_REGISTRARS', []) as failed, \
                self.assertLogs(demo_replay.logger, 'WARNING'):
            all_demos()
            all_demos()
            self.assertEqual(['wama.nowhere:x'], failed)

    def test_a_second_reader_waits_for_the_first_to_finish(self):
        import threading
        import types
        reading, go, seen = threading.Event(), threading.Event(), []

        def slow():
            reading.set()
            go.wait(5)
            demo_replay.register_demo(Demo('t', 'nowhere', 'T', 'home', self.CARDS, (self.STEP,)))
        with mock.patch.object(demo_replay, '_REGISTRARS', ['x:slow']), \
                mock.patch.object(demo_replay, '_DEMOS', {}), \
                mock.patch.object(demo_replay.importlib, 'import_module', return_value=types.SimpleNamespace(slow=slow)):
            first = threading.Thread(target=all_demos)
            first.start()
            self.assertTrue(reading.wait(5))
            second = threading.Thread(target=lambda: seen.extend(all_demos()))
            second.start()
            second.join(0.2)
            go.set()
            first.join(5)
            second.join(5)
        self.assertEqual(['t'], [d.id for d in seen])

    def test_the_night_plays_every_declared_demo(self):
        from wama.common.services import nightly_tests
        ids = {s.id for s in nightly_tests.select_scenarios()}
        self.assertEqual(set(), {f'{d.app}.demo.{d.id}' for d in all_demos()} - ids)


class DemoPageTest(TestCase):
    """Chaque démonstration déclarée, préparée une fois, puis lue par un autre compte."""

    @classmethod
    def setUpTestData(cls):
        cls.viewer = an_account('wama_watches_a_demo')
        cls.prepared = [(demo, prepared(demo)) for demo in all_demos()]

    def setUp(self):
        self.assertIn('media_tests', str(settings.MEDIA_ROOT).replace('\\', '/'))
        cache.clear()       # la base revient entre deux tests, le cache des réglages non
        self.client.force_login(self.viewer)

    def test_preparing_twice_makes_nothing_new(self):
        for demo, rows in self.prepared:
            with mock.patch('wama.tool_api.execute_tool', side_effect=AssertionError('nothing to make')):
                again = prepare(demo)
            self.assertEqual({k: r.pk for k, r in rows.items()}, {k: r.pk for k, r in again.items()})

    def test_a_changed_declaration_remakes_its_card_only(self):
        demo, rows = self.prepared[0]
        first = demo.cards[0]
        changed = replace(demo, cards=(replace(first, file_name='autre.png'),) + demo.cards[1:])
        self.assertNotIn(first.key, cards_of(changed))
        again = prepared(changed)
        self.assertNotEqual(rows[first.key].pk, again[first.key].pk)
        self.assertEqual({c.key: rows[c.key].pk for c in demo.cards[1:]},
                         {c.key: again[c.key].pk for c in demo.cards[1:]})
        self.assertFalse(type(rows[first.key]).objects.filter(pk=rows[first.key].pk).exists())

    def test_a_redrawn_witness_remakes_its_cards_and_keeps_the_original_of_the_others(self):
        demo, rows = self.prepared[0]
        first, other = demo.cards[0], rows[demo.cards[1].key]
        before = other.input_file.read()
        real = demo_replay._witness
        with mock.patch.object(demo_replay, '_witness', side_effect=lambda c: real(c) + b'redrawn' * (c == first)):
            again = prepared(demo)
        self.assertNotEqual(rows[first.key].pk, again[first.key].pk)
        self.assertEqual(other.pk, again[demo.cards[1].key].pk)
        self.assertEqual(before, type(other).objects.get(pk=other.pk).input_file.read())

    def test_a_card_whose_processing_failed_is_not_left_behind(self):
        demo, rows = self.prepared[0]
        done = next(c for c in demo.cards if c.state == demo_replay.DONE)
        changed = replace(demo, cards=tuple(replace(c, file_name='autre.png') if c == done else c for c in demo.cards))
        owned = demo_replay.demo_rows_of(demo_replay._model_of(demo), demo_account())
        count = owned.count()
        from wama.tool_api import execute_tool

        def refused(name, args, user):
            return {'error': 'no worker'} if name.startswith('start_') else execute_tool(name, args, user)
        for _night in range(2):
            with mock.patch('wama.tool_api.execute_tool', side_effect=refused), \
                    self.assertRaises(demo_replay.DemoNotReady):
                prepare(changed)
            self.assertEqual(count, owned.count())

    def test_one_preparation_at_a_time(self):
        demo, _rows = self.prepared[0]
        cache.add('wama:demo_replay:preparing', 1, 60)
        with mock.patch.object(demo_replay.time, 'sleep') as waits, \
                mock.patch.object(demo_replay.time, 'monotonic', side_effect=[0, 1, 10 ** 6]), \
                self.assertRaises(demo_replay.DemoNotReady):
            prepare(demo)
        waits.assert_called_once()
        cache.clear()
        prepare(demo)
        self.assertIsNone(cache.get('wama:demo_replay:preparing'))

    def test_a_queue_of_another_model_shows_no_lot_of_the_demo(self):
        from wama.common.utils.batch_common import batch_of
        demo, _rows = self.prepared[0]
        self.client.get(demo.url)           # the queue gives its lot to a card at its first showing
        lot = batch_of(next(iter(cards_of(demo).values())))
        User.objects.get_or_create(pk=lot.pk, defaults={'username': 'wama_same_number_as_a_lot'})
        token = demo_replay._shown.set(demo)
        try:
            self.assertIn(lot, demo_replay.queue_scope(self.viewer, type(lot))[1])
            self.assertFalse(demo_replay.queue_scope(self.viewer, User)[1].exists())
        finally:
            demo_replay._shown.reset(token)

    def test_a_demo_card_is_read_by_its_address_and_changed_by_nobody(self):
        for demo, rows in self.prepared:
            for row in rows.values():
                model = type(row)
                self.assertEqual(row, scoping.visible_or_404(model, self.viewer, pk=row.pk))
                self.assertTrue(scoping.can_view(row, self.viewer))
                self.assertFalse(scoping.listable_by(model.objects.all(), self.viewer).filter(pk=row.pk).exists())
                for writes in (scoping.owned_or_404, scoping.editable_or_404):
                    with self.assertRaises(Http404):
                        writes(model, self.viewer, pk=row.pk)

    def test_a_private_card_of_another_account_is_still_closed(self):
        demo, rows = self.prepared[0]
        row = next(iter(rows.values()))
        with mock.patch.object(demo_replay, 'DEMO_USERNAME', 'wama_not_the_demo_account'):
            with self.assertRaises(Http404):
                scoping.visible_or_404(type(row), self.viewer, pk=row.pk)
            self.assertFalse(scoping.can_view(row, self.viewer))

    def test_its_files_are_read_and_a_disguised_path_is_not(self):
        for _demo, rows in self.prepared:
            for row in rows.values():
                rel = row.input_file.name
                for reader in (self.viewer, AnonymousUser()):
                    self.assertTrue(readable_by(rel, reader))
                    self.assertFalse(readable_by(f'users/{demo_account().pk}/temp/beside.png', reader))
                    self.assertFalse(readable_by(f'users/{demo_account().pk}/../{self.viewer.pk + 1000}/x', reader))

    def test_a_visitor_watches_it_and_reads_nothing_beside_it(self):
        """Fabien, 2026-12-27: « uniquement un accès lecture seule permettant d'accéder aux démos »."""
        from wama.accounts.views import get_or_create_anonymous_user
        from wama.accounts.tests.tests_visitors import _routes
        from wama.common.models import owner_field_of
        from wama.tool_api import execute_tool, primary_arg_name
        self.client.logout()
        for demo, rows in self.prepared:
            surface, row = demo.surface or demo.app, next(iter(rows.values()))
            adding = f'add_to_{surface}'
            beside = []
            for owner in (demo_account(), get_or_create_anonymous_user(), self.viewer):
                witness = demo_replay._placed(demo.cards[0], self.viewer)
                execute_tool(adding, {primary_arg_name(adding): witness}, self.viewer)
                other = demo_replay.demo_rows_of(type(row), self.viewer).order_by('-pk').first()
                type(row).objects.filter(pk=other.pk).update(**{owner_field_of(type(row)): owner})
                beside.append(other)
            self.assertNotIn(beside[0].pk, [r.pk for r in rows.values()])
            page = self.client.get(demo.url)
            self.assertTrue(page.context['wama_demo']['ready'])
            html = page.content.decode()
            for shown in rows.values():
                self.assertIn(f'data-id="{shown.pk}"', html)
            # What the page reads of one card: its preview, its infos, its state. A card that is not of the
            # demonstration answers as a card that does not exist: nobody counts the cards of others.
            states = [route.view_name for route, _path in _routes() if 'pk' in route.kwargs
                      and route.namespaces == [demo.app] and getattr(route.func, 'work_model', None) is type(row)]
            self.assertTrue(states, demo.app)
            for reading, args in [('common:unified_preview', [surface]), ('common:unified_detail', [surface]),
                                  *((state, []) for state in states)]:
                def answer(pk):
                    reply = self.client.get(reverse(reading, args=[*args, pk]), HTTP_SEC_FETCH_MODE='cors')
                    return reply.status_code, reply.content
                self.assertEqual(200, answer(row.pk)[0], reading)
                absent = answer(10 ** 9)
                self.assertEqual(403, absent[0], reading)
                for other in beside:
                    self.assertEqual(403, self.client.get(reverse(reading, args=[surface, other.pk])).status_code)
            # What its settings window reads, and what the page asks in the background.
            state = f'{demo.app}:status'
            self.assertEqual(200, self.client.get(reverse(state, args=[row.pk])).status_code)
            for closed in [reverse(state, args=[other.pk]) for other in beside] + [
                    reverse(f'{demo.app}:global_progress')]:
                self.assertEqual(403, self.client.get(closed, HTTP_SEC_FETCH_MODE='cors').status_code, closed)
            self.assertEqual(200, self.client.get(f'/media/{row.input_file.name}').status_code)
            for other in beside:
                self.assertEqual(302, self.client.get(f'/media/{other.input_file.name}').status_code)
                self.assertNotIn(f'data-id="{other.pk}"', html)
            self.assertEqual(302, self.client.get(reverse(demo.page)).status_code)
            self.assertEqual(403, self.client.post(reverse(f'{demo.app}:delete', args=[row.pk])).status_code)

    def test_the_page_shows_the_scenario_and_the_plain_page_does_not(self):
        for demo, rows in self.prepared:
            page = self.client.get(demo.url)
            self.assertEqual(200, page.status_code)
            payload = page.context['wama_demo']
            self.assertTrue(payload['ready'])
            self.assertEqual(len(demo.steps), len(payload['steps']))
            self.assertNotIn('{', ''.join(s['target'] + s['shows'] for s in payload['steps']))
            html, plain = page.content.decode(), self.client.get(reverse(demo.page)).content.decode()
            self.assertIn('js/wama-demo.js', html)
            self.assertNotIn('js/wama-demo.js', plain)
            for row in rows.values():
                self.assertIn(f'data-id="{row.pk}"', html)
                self.assertNotIn(f'data-id="{row.pk}"', plain)

    def test_the_page_ignores_what_the_account_chose_for_its_own_queue(self):
        for demo, rows in self.prepared:
            self.client.get(reverse(demo.page), {'filter': 'failure'})
            html = self.client.get(demo.url).content.decode()
            for row in rows.values():
                self.assertIn(f'data-id="{row.pk}"', html)

    def test_the_viewers_own_cards_do_not_enter_the_demo_nor_its_count(self):
        from wama.tool_api import execute_tool, primary_arg_name
        for demo, rows in self.prepared:
            adding = f'add_to_{demo.surface or demo.app}'
            witness = demo_replay._placed(demo.cards[0], self.viewer)
            execute_tool(adding, {primary_arg_name(adding): witness}, self.viewer)
            mine = demo_replay.demo_rows_of(demo_replay._model_of(demo), self.viewer).get()
            self.assertIn(f'data-id="{mine.pk}"', self.client.get(reverse(demo.page)).content.decode())
            self.assertNotIn(f'data-id="{mine.pk}"', self.client.get(demo.url).content.decode())
            counted = reverse(f'{demo.app}:global_progress')
            self.assertEqual(1, self.client.get(counted).json()['total'])
            told = self.client.get(counted, HTTP_REFERER=f'http://testserver{demo.url}').json()
            self.assertEqual(0, told['total'])

    def test_nothing_is_written_from_a_demo_page(self):
        for demo, rows in self.prepared:
            row = next(iter(rows.values()))
            url = reverse(f'{demo.app}:delete', args=[row.pk])
            reply = self.client.post(url, HTTP_REFERER=f'http://testserver{demo.url}')
            self.assertEqual(403, reply.status_code)
            self.assertTrue(reply.json()['demo'])
            # La même requête, partie de la page ordinaire, atteint la vue (qui la refuse : pas sa card).
            reply = self.client.post(url, HTTP_REFERER=f'http://testserver{reverse(demo.page)}')
            self.assertEqual(404, reply.status_code)
            self.assertTrue(type(row).objects.filter(pk=row.pk).exists())

    def test_an_unprepared_demo_says_so_instead_of_playing(self):
        demo, _rows = self.prepared[0]
        with mock.patch.object(demo_replay, 'cards_of', return_value={}):
            payload = self.client.get(demo.url).context['wama_demo']
        self.assertFalse(payload['ready'])
        self.assertEqual([], payload['steps'])

    def test_the_help_tab_and_the_assistant_lead_to_it(self):
        from wama.common.app_about import help_facts
        from wama.tool_api import execute_tool
        for demo, _rows in self.prepared:
            self.assertIn(demo, help_facts(demo.app)['demos'])
            self.assertIn(demo.url, self.client.get(reverse('common:app_help', args=[demo.app])).content.decode())
            got = execute_tool('open_page', {'page': demo.app, 'demo': demo.title}, self.viewer)
            self.assertEqual(demo.url, got.get('url'), got)
        without = execute_tool('open_page', {'page': 'media_library', 'demo': 'x'}, self.viewer)
        self.assertEqual([], without.get('demos'), without)


class ReplayedRequestTest(SimpleTestCase):

    def test_an_address_is_a_demo_only_where_the_demo_plays(self):
        demo = all_demos()[0]
        page = f'http://testserver{demo.url}'
        cases = {page: True, page.split('?')[0]: False, f'http://testserver/?demo={demo.id}': False,
                 f'{page.split("?")[0]}?demo=unknown': False, '': False}
        for referer, expected in cases.items():
            with self.subTest(referer=referer):
                request = RequestFactory().post('/anything/', HTTP_REFERER=referer)
                self.assertIs(expected, demo_replay.comes_from_a_demo(request))
