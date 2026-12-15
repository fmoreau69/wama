"""Un téléchargement de la médiathèque ne fait parler le serveur qu'à une adresse PUBLIQUE
(2026-11-06, audit de sécurité) : l'adresse vient du navigateur, et un connecteur à
`download_domains = ()` (Openverse) acceptait `http://127.0.0.1:…`, dont il rendait le corps.
"""
import urllib.request
from unittest import mock

from django.test import SimpleTestCase, TestCase

from wama.common.utils.url_guard import UrlRefusee
from wama.media_library.providers.base import _CheckedRedirects, build_opener


class DownloadGuardTest(SimpleTestCase):

    def _provider(self):
        from wama.media_library.providers.openverse import OpenverseProvider
        return OpenverseProvider()

    def test_an_internal_address_is_refused_before_any_request(self):
        provider = self._provider()
        with mock.patch.object(provider, 'open_url') as opened:
            for url in ('http://127.0.0.1:8001/health', 'http://10.0.0.5/x', 'file:///etc/passwd'):
                with self.assertRaises(UrlRefusee, msg=url):
                    provider.download_bytes(url)
        opened.assert_not_called()

    def test_every_redirect_hop_is_judged_before_being_followed(self):
        handler = _CheckedRedirects()
        request = urllib.request.Request('https://example.org/a')
        with self.assertRaises(UrlRefusee):
            handler.redirect_request(request, None, 302, 'Found', {}, 'http://192.168.1.10/x')

    def test_the_allowed_domains_are_judged_on_the_host_not_the_string(self):
        # La règle commune (`url_ingest.host_in`, 2026-11-27) : un domaine nu déclaré ne laisse
        # plus passer un hôte qui se TERMINE seulement par lui (`netloc.endswith`, avant).
        from wama.common.utils.url_ingest import host_in
        self.assertTrue(host_in('https://upload.wikimedia.org/a.jpg', ('wikimedia.org',)))
        self.assertTrue(host_in('https://wikimedia.org/a.jpg', ('wikimedia.org',)))
        for url in ('https://evilwikimedia.org/a.jpg', 'https://wikimedia.org.evil.net/a.jpg',
                    'https://evil.net/?h=wikimedia.org'):
            with self.subTest(url=url):
                self.assertFalse(host_in(url, ('wikimedia.org',)))

    def test_the_connector_opener_carries_the_checked_redirects(self):
        with mock.patch('wama.common.external_sources.proxies_for', return_value=None):
            opener = build_opener('openverse')
        self.assertTrue(any(isinstance(h, _CheckedRedirects) for h in opener.handlers))


class DownloadRouteDomainsTest(TestCase):
    """La route de téléchargement juge les domaines DÉCLARÉS par la règle commune — avant tout
    téléchargement (`views.api_provider_download`)."""

    def test_a_host_merely_ending_with_an_allowed_domain_is_rejected_before_download(self):
        import json
        from django.contrib.auth import get_user_model
        from wama.media_library.providers.wikimedia import WikimediaProvider
        self.client.force_login(get_user_model().objects.create_user('wama_dl_user', password='x'))
        body = {'provider': 'wikimedia', 'provider_id': '1', 'title': 'Essai', 'asset_type': 'image'}
        with mock.patch.object(WikimediaProvider, 'download_domains', ('wikimedia.org',)), \
                mock.patch.object(WikimediaProvider, 'download_bytes',
                                  side_effect=RuntimeError('stop')) as downloaded:
            for url, rejected in (('https://evilwikimedia.org/a.jpg', True),
                                  ('https://upload.wikimedia.org/a.jpg', False)):
                with self.subTest(url=url):
                    r = self.client.post('/media-library/api/search/download/',
                                         json.dumps({**body, '_download_url': url}),
                                         content_type='application/json')
                    if rejected:
                        self.assertEqual(r.status_code, 403, r.content)
                        self.assertIn('Domaine non autorisé', r.json()['error'])
                    else:   # passé la garde des domaines : le téléchargement est tenté
                        self.assertEqual(r.status_code, 502, r.content)
        self.assertEqual(downloaded.call_count, 1)


class ImportProvenanceTest(TestCase):
    """L'import d'un résultat de banque (2026-12-15) passe par LE geste d'ajout commun
    (`services.add_file_to_library`, décision de Fabien) : il garde la page de l'œuvre et la
    valide (l'audit des licences l'affiche en lien), admet les formats de la nature — SVG, TIFF,
    OGV compris —, nomme la banque sans parler de « CC » (Pexels, Pixabay n'en sont pas) et
    prévient la banque (`notify_import`) sans que l'échec de cet avis défasse l'import. La
    recherche ne propose pas ce que l'import refuserait."""

    def setUp(self):
        from django.contrib.auth import get_user_model
        self.user = get_user_model().objects.create_user('wama_import_provenance', password='x')
        self.client.force_login(self.user)

    def tearDown(self):
        from wama.media_library.models import UserAsset
        for asset in UserAsset.objects.filter(user=self.user):
            asset.file.storage.delete(asset.file.name)

    def _image(self, fmt='PNG'):
        import io as _io
        from PIL import Image
        buffer = _io.BytesIO()
        Image.new('RGB', (4, 4), 'white').save(buffer, format=fmt)
        return buffer.getvalue()

    def _import(self, source_url='', notify=None, file_name='essai.png', payload=None,
                title='Essai provenance', asset_type='image'):
        import json
        from wama.media_library.providers.wikimedia import WikimediaProvider
        body = {'provider': 'wikimedia', 'provider_id': '42', 'title': title,
                'asset_type': asset_type, 'license': 'CC BY-SA 4.0', 'author': 'Auteur',
                'source_url': source_url,
                '_download_url': f'https://upload.wikimedia.org/{file_name}'}
        with mock.patch.object(WikimediaProvider, 'download_domains', ('wikimedia.org',)), \
                mock.patch.object(WikimediaProvider, 'download_bytes',
                                  return_value=payload if payload is not None else self._image()
                                  ) as self.downloaded, \
                mock.patch.object(WikimediaProvider, 'notify_import', side_effect=notify) as notified:
            response = self.client.post('/media-library/api/search/download/', json.dumps(body),
                                        content_type='application/json')
        return response, notified

    def test_the_import_keeps_the_page_of_origin_and_tells_the_bank(self):
        from wama.media_library.models import UserAsset
        page = 'https://commons.wikimedia.org/wiki/File:Essai.png'
        response, notified = self._import(page)
        self.assertEqual(200, response.status_code, response.content[:300])
        asset = UserAsset.objects.get(user=self.user, name='Essai provenance')
        self.assertEqual((page, 'CC BY-SA 4.0', 'Auteur'), (asset.source_url, asset.license, asset.author))
        self.assertTrue(asset.description.startswith('Source : '), asset.description)
        self.assertNotIn('CC :', asset.description)
        notified.assert_called_once_with('42')

    def test_a_script_address_is_rejected_and_a_failed_notice_keeps_the_import(self):
        from wama.media_library.models import UserAsset
        response, notified = self._import('javascript:alert(1)')
        self.assertEqual(400, response.status_code, response.content[:300])
        self.assertFalse(UserAsset.objects.filter(user=self.user).exists())
        self.downloaded.assert_not_called()      # refused BEFORE anything is fetched
        notified.assert_not_called()
        response, notified = self._import('', notify=RuntimeError('banque injoignable'))
        self.assertEqual(200, response.status_code, response.content[:300])
        self.assertTrue(notified.called)
        self.assertTrue(UserAsset.objects.filter(user=self.user, name='Essai provenance').exists())

    def test_svg_tiff_and_ogv_files_are_imported_and_an_unknown_format_is_not(self):
        from wama.media_library.models import UserAsset
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"/>'
        for file_name, payload, asset_type in (('carte.svg', svg, 'image'),
                                               ('scan.tif', self._image('TIFF'), 'image'),
                                               ('film.ogv', b'OggS' + bytes(60), 'video')):
            with self.subTest(file_name=file_name):
                response, _ = self._import(file_name=file_name, payload=payload,
                                           title=file_name, asset_type=asset_type)
                self.assertEqual(200, response.status_code, response.content[:300])
                asset = UserAsset.objects.get(user=self.user, name=file_name)
                self.assertTrue(asset.file.name.endswith('.' + file_name.rsplit('.', 1)[1]),
                                asset.file.name)
        response, _ = self._import(file_name='calques.xcf', payload=b'gimp xcf v011',
                                   title='calques')
        self.assertEqual(400, response.status_code, response.content[:300])
        self.assertIn('non admise', response.json()['error'])
        self.assertFalse(UserAsset.objects.filter(user=self.user, name='calques').exists())

    def test_the_bank_search_offers_only_what_the_import_admits(self):
        from wama.media_library.providers.base import SearchResult
        from wama.media_library.providers.wikimedia import WikimediaProvider

        def result(file_name):
            return SearchResult(provider_id=file_name, title=file_name, preview_url='',
                                download_url=f'https://upload.wikimedia.org/{file_name}'
                                if file_name else 'https://upload.wikimedia.org/stream?id=7',
                                asset_type='image', source_url='')
        found = {'results': [result('a.svg'), result('b.xcf'), result('c.tiff'), result('')],
                 'total': 4, 'has_more': False}
        with mock.patch.object(WikimediaProvider, 'search', return_value=found):
            response = self.client.get('/media-library/api/search/',
                                       {'provider': 'wikimedia', 'type': 'image', 'q': 'carte'})
        self.assertEqual(200, response.status_code, response.content[:300])
        self.assertEqual(['a.svg', 'c.tiff', ''], [r['provider_id'] for r in response.json()['results']])
