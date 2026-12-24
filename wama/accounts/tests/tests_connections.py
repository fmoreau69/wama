"""« Mes connexions » (2026-12-24, demande de Fabien) : tout ce à quoi un compte relie WAMA, sur une page.

Ce que ces gardes tiennent, sur les familles DÉCLARÉES (une famille de plus y entre sans test) :
- chaque ligne a la même forme et un état connu, et ne porte jamais un secret ;
- la page et l'outil de l'assistant montrent les mêmes lignes, celles du compte seul ;
- une famille en panne ou fermée par les droits n'emporte pas les autres ;
- les gestes offerts mènent à des routes qui existent ;
- les clés de la médiathèque se posent et se lisent avec les autres.
"""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase, override_settings
from django.urls import resolve, reverse
from django.utils import timezone

from wama import tool_api
from wama.accounts import api_keys, connections
from wama.accounts.models import InstanceApiKey, UserApiKey
from wama.filemanager.models import MountedFolder
from wama.gateway.models import ChannelLink

KEY, SHARE_PASSWORD, PAIRING_CODE = 'sk-probe-0123456789', 'share-password-probe', 'ZZPROBE9'


@override_settings(SECRET_KEY='a' * 50, SECRET_KEY_FALLBACKS=[])
class ConnectionsTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_superuser('connections_user', password='x')
        self.other = get_user_model().objects.create_superuser('connections_other', password='x')
        self.client.force_login(self.user)
        UserApiKey.objects.create(user=self.user, source='pexels', api_key=KEY)
        self.mount = MountedFolder.objects.create(
            user=self.user, name='Corpus', local_path='/mnt/wama/probe',
            remote_config={'type': 'webdav', 'url': 'https://cloud.example.org/dav', 'user': 'jane'},
            remote_secret=SHARE_PASSWORD)
        ChannelLink.objects.create(user=self.user, channel='discord', external_id='42',
                                   external_label='jane#1', confirmed_at=timezone.now())
        ChannelLink.objects.create(user=self.user, channel='matrix', external_id='43', code=PAIRING_CODE)

    def _rows(self, user=None):
        return {r['id']: r for r in connections.connections(user or self.user)[0]}

    def test_every_family_gives_rows_of_one_shape_and_never_a_secret(self):
        rows = self._rows()
        self.assertEqual({f.key for f in connections.families()}, {r['family'] for r in rows.values()})
        page = self.client.get(reverse('accounts:connections')).content.decode()
        tool = json.dumps(tool_api.list_my_connections(self.user))
        for secret in (KEY, SHARE_PASSWORD, PAIRING_CODE):
            for place, text in (('rows', repr(rows)), ('page', page), ('tool', tool)):
                self.assertNotIn(secret, text, f'{secret} in {place}')
        for row in rows.values():
            with self.subTest(row=row['id']):
                self.assertIn(row['state'], connections.STATES)
                self.assertTrue(row['label'] and row['kind'] and row['icon'])
                self.assertEqual(row['state'] == 'connected', bool(row['since']))
                urls = [v for k, v in row['gesture'].items() if k.endswith('_url') and k != 'help_url']
                self.assertTrue(urls, 'a card without a gesture')
                for url in urls:
                    resolve(url)
                self.assertIn(f'data-id="{row["id"]}"', page)

    def test_what_is_connected_says_so_and_belongs_to_the_account_alone(self):
        mine = {k for k, r in self._rows().items() if r['state'] == 'connected'}
        self.assertEqual({'key:pexels', f'folder:{self.mount.pk}'}, {k for k in mine if k[:3] != 'cha'})
        self.assertEqual(1, len([k for k in mine if k.startswith('channel:')]))
        # A pairing that awaits its code is not a connection, and is not hidden either.
        self.assertEqual('available', self._rows()['channel:matrix']['state'])
        self.assertFalse([r for r in self._rows(self.other).values() if r['state'] == 'connected'])

    def test_the_key_the_institution_shares_reads_as_provided_until_ones_own(self):
        InstanceApiKey.objects.create(source='ilaas', api_key='k-ilaas', shared=True)
        self.assertEqual('provided', self._rows()['key:ilaas']['state'])
        UserApiKey.objects.create(user=self.user, source='ilaas', api_key='mine')
        self.assertEqual('connected', self._rows()['key:ilaas']['state'])

    def test_a_family_that_fails_or_is_closed_does_not_take_the_others_away(self):
        def broken(user):
            raise RuntimeError('down')
        with mock.patch.dict(connections._FAMILIES):
            connections.register_family('probe', label='Sonde', order=99, rows=broken)
            rows, unread = connections.connections(self.user)
            self.assertEqual(['Sonde'], unread)
            self.assertIn('key:pexels', {r['id'] for r in rows})
            self.assertContains(self.client.get(reverse('accounts:connections')), 'Sonde')
            self.assertEqual(['Sonde'], tool_api.list_my_connections(self.user)['unread'])
        with mock.patch('wama.accounts.permissions.accessible', return_value=False):
            self.assertNotIn('folder', {r['family'] for r in connections.connections(self.user)[0]})

    def test_reading_the_connections_touches_no_mount(self):
        """A dead share would hang the page : the rows come from the database alone."""
        with mock.patch('wama.filemanager.remote_mounts.ensure_mounted', side_effect=AssertionError), \
                mock.patch('subprocess.run', side_effect=AssertionError), \
                mock.patch('os.path.ismount', side_effect=AssertionError):
            rows, unread = connections.connections(self.user)
        self.assertEqual([], unread)
        self.assertTrue(rows)

    def test_a_media_bank_key_is_saved_with_the_others_and_read_by_the_library(self):
        """Media banks had a table and two routes of their own until 2026-12-24."""
        from wama.media_library.models import MediaProvider
        from wama.media_library.views import _provider_for
        r = self.client.post(reverse('accounts:profile-api-key-save', args=['pixabay']),
                             data=json.dumps({'api_key': 'pix-1'}), content_type='application/json')
        self.assertEqual(200, r.status_code, r.content)
        self.assertEqual('pix-1', api_keys.key_for(self.user, 'pixabay'))
        provider = MediaProvider.objects.filter(slug='pixabay').first() or MediaProvider.objects.create(
            slug='pixabay', name='Pixabay', requires_api_key=True)
        with mock.patch('wama.media_library.views.get_provider') as get_provider:
            _provider_for(self.user, provider)
            _provider_for(self.other, provider)
        self.assertEqual(['pix-1', ''], [c.kwargs['api_key'] for c in get_provider.call_args_list])

    def test_the_assistant_filters_and_a_visitor_reads_nothing(self):
        found = tool_api.list_my_connections(self.user, query='corpus', state='connected')
        self.assertEqual(['Corpus'], [c['label'] for c in found['connections']])
        self.assertEqual(reverse('accounts:connections'), found['page'])
        self.assertIn('error', tool_api.list_my_connections(self.user, state='nowhere'))
        self.assertIn('error', tool_api.list_my_connections(AnonymousUser()))
        self.client.logout()
        self.assertEqual(302, self.client.get(reverse('accounts:connections')).status_code)

    def test_the_profile_leads_here_and_an_older_pairing_link_follows(self):
        page = self.client.get(reverse('accounts:profile')).content.decode()
        self.assertIn(f'href="{reverse("accounts:connections")}"', page)
        self.assertIn('id="tokenInput"', page, 'the WAMA API token stays on the profile')
        self.assertIn('id="searchEngineSelect"', page)
        moved = self.client.get(reverse('accounts:profile'), {'link_code': 'AB&C'})
        self.assertRedirects(moved, reverse('accounts:connections') + '?link_code=AB%26C')
        # The page PREFILLS the code, it never links by itself.
        self.assertFalse(ChannelLink.objects.filter(channel='matrix', confirmed_at__isnull=False).exists())
