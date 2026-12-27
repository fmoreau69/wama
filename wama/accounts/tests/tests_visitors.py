"""What a VISITOR without an account opens (Fabien, 2026-12-27: no app, no file, the assistant in text only, the
demonstrations read only).

The rule is held over every route WAMA mounts, tomorrow's included: closed unless `accounts/middleware.py` names it.
What replaces the trial of the converter (2026-10-04) leaves no identity behind: only its purge remains here.
"""
import json
import re
import shutil
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import AnonymousUser, User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import get_resolver, resolve, reverse
from django.urls.converters import get_converters
from django.urls.resolvers import URLPattern
from django.utils import timezone

from wama.accounts import middleware, visitors
from wama.accounts.models import AppAccessPolicy
from wama.accounts.permissions import VISITOR_ACCOUNT_PREFIX, accessible, all_gated_apps
from wama.common.services import visitor_assistant

UUID = '12345678-1234-1234-1234-123456789012'


def _patterns(resolver, prefix=''):
    for entry in resolver.url_patterns:
        raw = prefix + str(entry.pattern)
        if isinstance(entry, URLPattern):
            yield raw
        else:
            yield from _patterns(entry, raw)


def _address(raw):
    """A concrete path of the route `raw`: each parameter takes the first value its converter accepts."""
    def value(converter):
        pattern = get_converters()[converter or 'str'].regex
        return next(v for v in ('1', 'x', UUID, 'batch-1') if re.fullmatch(pattern, v))
    raw = re.sub(r'\(\?P<\w+>(?:[^()]|\([^()]*\))*\)', lambda m: '1' if r'\d' in m.group(0) else 'x', raw)
    raw = raw.replace('^', '').replace('$', '').replace('\\', '')
    return '/' + re.sub(r'<(?:(\w+):)?\w+>', lambda m: value(m.group(1)), raw)


def _routes():
    return [(resolve(path), path) for path in map(_address, _patterns(get_resolver()))]


class EveryRouteTest(SimpleTestCase):
    """Closed unless named, over every mounted route."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.routes = _routes()
        # No card is a demonstration here: which ones are is a matter of data (`tests_demo_replay`).
        patch = mock.patch('wama.common.services.demo_replay.is_demo_card', return_value=False)
        patch.start()
        cls.addClassCleanup(patch.stop)

    def _open(self, method):
        return {route.view_name for route, path in self.routes
                if not (route.namespaces and route.namespaces[0] in middleware.VISITOR_NAMESPACES)
                and middleware.visitor_refusal(AnonymousUser(), path, method) is None}

    def test_reading_opens_the_named_routes_and_nothing_else(self):
        self.assertGreater(len(self.routes), 400)
        self.assertEqual(set(middleware.VISITOR_ROUTES), self._open('GET'))

    def test_the_state_of_a_card_is_recognised_whatever_the_app_calls_it(self):
        queues = {route.namespace for route, _p in self.routes if hasattr(route.func, 'work_model')}
        states = [route for route, _p in self.routes if route.view_name not in middleware.VISITOR_CARD_ROUTES
                  and middleware._card_read_by(route)[0] is not None]
        self.assertEqual(queues, {route.namespace for route in states})
        self.assertGreater(len({route.url_name for route in states}), 1)

    def test_no_page_of_the_sandbox_opens(self):
        from wama.common.app_registry import APP_CATALOG
        twins = {name for name, spec in APP_CATALOG.items() if spec.get('sandbox')}
        self.assertEqual(set(), {n for n in self._open('GET') if n.split(':')[0] in twins})

    def test_the_only_writes_are_to_log_in_and_to_talk(self):
        for method in ('POST', 'PUT', 'PATCH', 'DELETE'):
            self.assertEqual(set(middleware.VISITOR_WRITES), self._open(method), method)

    def test_a_demonstration_opens_its_own_page_and_no_other(self):
        from wama.common.services.demo_replay import all_demos
        for demo in all_demos():
            page = reverse(demo.page)
            self.assertIsNone(middleware.visitor_refusal(AnonymousUser(), page, 'GET', demo.id))
            for path, method, asked in ((page, 'GET', ''), (page, 'GET', 'unknown'), (page, 'POST', demo.id),
                                        ('/studio/', 'GET', demo.id)):
                self.assertTrue(middleware.visitor_refusal(AnonymousUser(), path, method, asked),
                                (path, method, asked))

    def test_an_account_is_never_held_by_this_rule(self):
        self.assertEqual([], [p for _r, p in self.routes
                              if middleware.visitor_refusal(User(username='someone', pk=1), p, 'POST')])


class VisitorRequestTest(TestCase):

    def test_no_policy_opens_an_app(self):
        for app_id in all_gated_apps():
            AppAccessPolicy.objects.update_or_create(app_id=app_id, defaults={'public': True})
        self.assertEqual([], [a for a in all_gated_apps() if accessible(AnonymousUser(), 'app', a)])
        self.assertEqual(403, self.client.post(reverse('converter:upload')).status_code)
        self.assertEqual(403, self.client.get(reverse('ai_chat_threads')).status_code)

    def test_a_page_leads_to_the_login_and_a_call_is_told_why(self):
        page = self.client.get(reverse('converter:index'))
        self.assertEqual(302, page.status_code)
        self.assertIn('next=/converter/', page.url)
        call = self.client.get(reverse('converter:index'), HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual((403, True), (call.status_code, call.json()['login_required']))

    def test_a_file_is_turned_away_wherever_it_is_sent(self):
        """Even by the routes that stay open: nothing reads what a visitor sends beyond a form."""
        big = b'x' * (middleware.VISITOR_BODY_LIMIT + 1)
        for path in (reverse('accounts:login'), reverse('visitor_chat'), reverse('converter:upload'),
                     '/filemanager/api/upload/', reverse('api_v1:api_v1_file_upload')):
            with self.subTest(path=path), mock.patch('django.http.multipartparser.MultiPartParser.parse',
                                                     side_effect=AssertionError('the file was read')):
                sent = self.client.post(path, {'file': SimpleUploadedFile('a.bin', big)})
                self.assertEqual(403, sent.status_code)

    def test_only_the_token_of_someone_lets_a_file_through(self):
        """The view that GIVES a token reads all it is sent: any header at all opened it (2026-12-27)."""
        from rest_framework.authtoken.models import Token
        token = Token.objects.create(user=User.objects.create_user('wama_bears_a_token'))
        path, big = '/api/v1/auth/token/', b'x' * (middleware.VISITOR_BODY_LIMIT + 1)
        for header, expected in (('x', 403), ('Token wrong', 403), ('Basic eDp4', 403), (f'Token {token.key}', 400)):
            with self.subTest(header=header):
                sent = self.client.post(path, {'file': SimpleUploadedFile('a.bin', big)}, HTTP_AUTHORIZATION=header)
                self.assertEqual(expected, sent.status_code)

    def test_the_home_page_offers_neither_file_nor_app(self):
        html = self.client.get('/').content.decode()
        self.assertIn('data-visitor-apps', html)
        self.assertIsNone(re.search(r'<button[^>]*data-assistant-mic', html))
        for closed in ('data-assistant-attach', 'type="file"', 'id="ai-settings-open"', 'systemStats',
                       reverse('ai_chat'), 'href="/converter/"', 'appsDropdown'):
            self.assertNotIn(closed, html)
        self.client.force_login(User.objects.create_user('home_member', password='x'))
        html = self.client.get('/').content.decode()
        self.assertNotIn('data-visitor-apps', html)
        self.assertIsNotNone(re.search(r'<button[^>]*data-assistant-mic', html))
        for offered in ('data-assistant-attach', 'type="file"', 'id="ai-settings-open"', 'systemStats',
                        reverse('ai_chat')):
            self.assertIn(offered, html)

    def test_a_missing_file_and_a_closed_one_answer_alike(self):
        path = Path(settings.MEDIA_ROOT) / 'users' / '999999' / 'closed.txt'
        path.parent.mkdir(parents=True, exist_ok=True)
        self.addCleanup(shutil.rmtree, path.parent)
        path.write_text('x')
        answers = [self.client.get(f'/media/users/999999/{name}') for name in ('closed.txt', 'absent.txt')]
        self.assertEqual([302, 302], [a.status_code for a in answers])


class VisitorChatTest(TestCase):
    """Text in, text out: no tool, no account, no provider, and a bounded cost."""

    def setUp(self):
        cache.clear()
        self.sent = []

        def replies(messages, **options):
            self.sent.append((messages, options))
            return 'Bonjour.', None
        for target, value in (('wama.common.utils.llm_utils.ollama_chat', replies),
                              ('wama.common.services.visitor_assistant._local_model', lambda: 'a-model')):
            patch = mock.patch(target, value)
            patch.start()
            self.addCleanup(patch.stop)

    def _ask(self, message='Que sait faire WAMA ?', client=None, **headers):
        return (client or self.client).post(reverse('visitor_chat'), json.dumps({'message': message}),
                                            content_type='application/json', **headers)

    def test_it_answers_and_remembers_only_in_the_session(self):
        from wama.common.models import Conversation
        self.assertEqual('Bonjour.', self._ask().json()['response'])
        self._ask('Et les vidéos ?')
        self.assertEqual(['system', 'user', 'assistant', 'user'], [m['role'] for m in self.sent[-1][0]])
        for _ in range(5):
            self._ask('Encore ?')
        self.assertEqual(visitor_assistant.KEPT + 2, len(self.sent[-1][0]))
        self.assertFalse(Conversation.objects.exists())
        self._ask(client=Client())
        self.assertEqual(2, len(self.sent[-1][0]), 'another visitor starts from nothing')

    def test_no_tool_is_offered_nor_obeyed(self):
        call = '{"tool": "list_my_items", "args": {}}'
        with mock.patch('wama.common.utils.llm_utils.ollama_chat', lambda *a, **k: (call, None)), \
                mock.patch('wama.tool_api.execute_tool', side_effect=AssertionError('a tool was run')):
            self.assertEqual(call, self._ask(call).json()['response'])
        self._ask()
        self.assertNotIn('tools', self.sent[-1][1])
        self.assertNotIn('list_my_items', self.sent[-1][0][0]['content'])

    def test_the_model_is_drawn_among_the_local_ones(self):
        mock.patch.stopall()
        with mock.patch('wama.common.utils.auto_model.resolve_model_choice', return_value='ilaas:big') as draw:
            self.assertEqual('', visitor_assistant._local_model())
        self.assertEqual((), draw.call_args.kwargs['cloud_keys'])
        with mock.patch('wama.common.utils.auto_model.resolve_model_choice', return_value='ollama:small'):
            self.assertEqual('small', visitor_assistant._local_model())

    @override_settings(WAMA_VISITOR_CHAT_PER_ADDRESS=2, WAMA_VISITOR_CHAT_TOTAL=3)
    def test_the_messages_are_counted_by_address_and_for_everyone(self):
        first, second = {'REMOTE_ADDR': '10.0.0.1'}, {'REMOTE_ADDR': '10.0.0.2'}
        told = [self._ask(**who).json()['response'] for who in (first, first, first, second, second)]
        self.assertEqual(['Bonjour.', 'Bonjour.', visitor_assistant.TOO_MANY, 'Bonjour.', visitor_assistant.TOO_MANY],
                         told)
        self.assertEqual(3, len(self.sent))

    @override_settings(WAMA_VISITOR_CHAT_PER_ADDRESS=1, WAMA_VISITOR_CHAT_TOTAL=1)
    def test_a_message_turned_away_while_another_is_answered_costs_nothing(self):
        cache.add(visitor_assistant._TURN, 1)
        self.assertEqual(visitor_assistant.BUSY, self._ask().json()['response'])
        cache.delete(visitor_assistant._TURN)
        self.assertEqual('Bonjour.', self._ask().json()['response'])
        self.assertEqual(visitor_assistant.TOO_MANY, self._ask().json()['response'])
        self.assertIsNone(cache.get(visitor_assistant._TURN), 'the turn is given back')

    def test_one_turn_at_a_time_and_none_while_the_card_is_being_freed(self):
        cache.add(visitor_assistant._TURN, 1)
        self.assertEqual(visitor_assistant.BUSY, self._ask().json()['response'])
        cache.delete(visitor_assistant._TURN)
        with mock.patch('wama.common.services.resource_governor.release_in_progress', return_value=True):
            self.assertEqual(visitor_assistant.UNAVAILABLE, self._ask().json()['response'])
        self.assertEqual(visitor_assistant.TOO_LONG, self._ask('x' * 601).json()['response'])
        self.assertEqual([], self.sent)
        self.assertEqual('Bonjour.', self._ask().json()['response'], 'the turn was given back')

    def test_a_failure_never_names_the_server(self):
        with mock.patch('wama.common.utils.llm_utils.ollama_chat', lambda *a, **k: (None, 'http://10.1.2.3 down')), \
                self.assertLogs('wama.common.services.visitor_assistant', 'WARNING'):
            self.assertEqual(visitor_assistant.UNAVAILABLE, self._ask().json()['response'])

    def test_a_member_has_another_assistant_and_a_wrong_body_is_told(self):
        for body in ('[]', 'x', '{}'):
            self.assertEqual(400, self.client.post(reverse('visitor_chat'), body,
                                                   content_type='application/json').status_code)
        self.client.force_login(User.objects.create_user('chat_member', password='x'))
        self.assertEqual(400, self._ask().status_code)


class LastIdentitiesTest(TestCase):
    """The identities of the former trial go with their files, and nobody else's."""

    def _identity(self, name, hours):
        user = User.objects.create_user(name)
        User.objects.filter(pk=user.pk).update(last_login=timezone.now() - timedelta(hours=hours))
        home = Path(settings.MEDIA_ROOT) / 'users' / str(user.pk)
        home.mkdir(parents=True, exist_ok=True)
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        (home / 'a.txt').write_text('x')
        return user, home

    def test_an_idle_identity_goes_with_its_files(self):
        old, old_home = self._identity(VISITOR_ACCOUNT_PREFIX + 'old', 25)
        recent, recent_home = self._identity(VISITOR_ACCOUNT_PREFIX + 'recent', 1)
        member, member_home = self._identity('visitor_purge_member', 9000)
        self.assertEqual(1, visitors.purge_expired(dry_run=True)['purged'])
        self.assertTrue(old_home.is_dir())
        self.assertEqual(1, visitors.purge_expired()['purged'])
        self.assertEqual({recent.pk, member.pk},
                         set(User.objects.filter(pk__in=[old.pk, recent.pk, member.pk]).values_list('pk', flat=True)))
        self.assertEqual([False, True, True], [h.exists() for h in (old_home, recent_home, member_home)])
