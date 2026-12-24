"""La connexion OAuth COMMUNE (`common/utils/oauth_client.py`, sortie du gestionnaire de fichiers le
2026-12-24) — éprouvée sur un usage FACTICE : ce qu'elle garantit ne dépend d'aucune app.

Le parcours réel d'un stockage (Google Drive, OneDrive) reste dans `filemanager.tests.OAuthStorageTests`.
"""
import base64
import hashlib
import json
import time
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from wama.accounts.models import InstanceApiKey
from wama.common.utils import oauth_client

ACCESS = oauth_client.OAuthAccess('google_drive', 'https://login.example.org/auth',
                                  'https://login.example.org/token', 'read',
                                  revoke_url='https://login.example.org/revoke')


class OAuthClientTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user('oauth_user', password='x')
        self.client.force_login(self.user)
        InstanceApiKey.objects.create(source='google_drive', api_key='gid:gsecret')
        self.sent, self.granted, self.answer = [], [], ({'name': '<b>Agenda</b>'}, 200)

        def http(method, url, source, **kwargs):
            self.sent.append((url, kwargs.get('data')))
            return SimpleNamespace(ok=True, status_code=200, json=lambda: {
                'access_token': 'at', 'refresh_token': 'refresh-1', 'expires_in': 60})

        def granted(request, target, token, name):
            self.granted.append((target, json.loads(token)['refresh_token'], name))
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer

        for patcher in (mock.patch.object(oauth_client, '_request', side_effect=http),
                        mock.patch.dict(oauth_client._PURPOSES)):
            patcher.start()
            self.addCleanup(patcher.stop)
        oauth_client.register_purpose('probe', access_of={'calendar': ACCESS}.get, granted=granted)

    def _request(self, **query):
        """A request that shares the test client's session."""
        request = RequestFactory().get('/', query)
        request.user, request.session = self.user, self.client.session
        return request

    def _start(self, target='calendar'):
        request = self._request()
        flow, error = oauth_client.start(request, 'probe', target, name='Mine')
        request.session.save()
        return flow, error

    def _return(self, **query):
        return self.client.get(reverse('common:oauth_callback'), query)

    def _read_outcome(self, flow_id):
        request = self._request()
        answer = oauth_client.outcome(request, flow_id)
        request.session.save()
        return answer

    def _revoked(self):
        return [data for url, data in self.sent if url.endswith('/revoke')]

    def test_a_granted_access_reaches_the_app_and_its_outcome_is_read_once(self):
        flow, _ = self._start()
        query = parse_qs(urlsplit(flow['login_url']).query)
        self.assertTrue(query['redirect_uri'][0].endswith(reverse('common:oauth_callback')))
        self.assertEqual(({'status': 'pending'}, 200), self._read_outcome(flow['flow_id']))
        page = self._return(state=flow['flow_id'], code='c')
        self.assertContains(page, '&lt;b&gt;Agenda')      # what the app names is escaped
        self.assertEqual([('calendar', 'refresh-1', 'Mine')], self.granted)
        # The verifier sent matches the challenge of the request : nobody else can redeem the code.
        digest = hashlib.sha256(self.sent[0][1]['code_verifier'].encode()).digest()
        self.assertEqual(query['code_challenge'][0], base64.urlsafe_b64encode(digest).decode().rstrip('='))
        self.assertNotIn(self.sent[0][1]['code_verifier'], flow['login_url'])
        # A second return with the same state grants nothing more ; the outcome is read once.
        self.assertEqual(400, self._return(state=flow['flow_id'], code='c').status_code)
        self.assertEqual(1, len(self.granted))
        self.assertEqual(200, self._read_outcome(flow['flow_id'])[1])
        self.assertIsNone(self._read_outcome(flow['flow_id']))
        self.assertEqual([], self._revoked())

    def test_a_state_this_session_did_not_open_attaches_nothing(self):
        flow, _ = self._start()
        self.assertEqual(400, self._return(state='forged', code='c').status_code)
        self.client.force_login(get_user_model().objects.create_user('oauth_other', password='x'))
        self.assertEqual(400, self._return(state=flow['flow_id'], code='c').status_code)
        self.assertEqual(([], []), (self.sent, self.granted))

    def test_an_expired_request_is_worth_nothing(self):
        flow, _ = self._start()
        later = time.time() + oauth_client.REQUEST_LIFETIME_S + 1
        with mock.patch.object(oauth_client.time, 'time', return_value=later):
            self.assertEqual(400, self._return(state=flow['flow_id'], code='c').status_code)
            self.assertEqual(410, self._read_outcome(flow['flow_id'])[1])
        self.assertEqual([], self.granted)

    def test_an_access_the_app_does_not_use_is_revoked(self):
        for answer in (({'error': 'no'}, 400), RuntimeError('down')):
            with self.subTest(answer=answer):
                self.sent.clear()
                self.answer = answer
                flow, _ = self._start()
                if isinstance(answer, Exception):
                    with self.assertRaises(RuntimeError):
                        self._return(state=flow['flow_id'], code='c')
                else:
                    self.assertEqual(400, self._return(state=flow['flow_id'], code='c').status_code)
                self.assertEqual([{'token': 'refresh-1'}], self._revoked())

    def test_a_consent_turned_down_is_told_and_asks_for_no_token(self):
        flow, _ = self._start()
        self.assertEqual(400, self._return(state=flow['flow_id'], error='access_denied').status_code)
        self.assertIn('accordé', self._read_outcome(flow['flow_id'])[0]['error'])
        self.assertEqual([], self.sent)

    def test_nothing_is_offered_without_the_client_of_the_instance(self):
        self.assertTrue(oauth_client.is_offered(ACCESS))
        flow, error = self._start(target='unknown')
        self.assertIsNone(flow)
        self.assertTrue(error)
        InstanceApiKey.objects.all().delete()
        flow, error = self._start()
        self.assertIsNone(flow)
        self.assertIn('administrateur', error)

    @override_settings(WAMA_PUBLIC_URL='https://wama.example.org/')
    def test_the_return_address_is_the_public_one_and_wants_an_account(self):
        self.assertEqual('https://wama.example.org' + reverse('common:oauth_callback'),
                         oauth_client.redirect_uri(self._request()))
        self.client.logout()
        self.assertEqual(302, self._return(state='x', code='c').status_code)
