"""Les connecteurs de la médiathèque (wikimedia, pixabay, pexels, openverse, jamendo, freesound).

Deux défauts soldés le 2026-09-21, et chacun a sa garde ici :
  • toute requête sortante passe par la porte commune (`open_url`), donc par le proxy de WAMA ;
  • freesound étiquette ses résultats avec le rôle DEMANDÉ, plus `'voice'` en dur.

Aucun test ne touche le réseau : la réponse est simulée à la frontière (`open_url`, ou
`requests`).

⚠ Identifiants en anglais, noms de tests compris ; commentaires et docstrings en français.
"""
import ast
import io
import json
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings

from wama.media_library.providers import base
from wama.media_library.providers.freesound import FreesoundProvider

PROVIDERS_DIR = Path(base.__file__).parent


class CommonTransportTest(SimpleTestCase):

    @override_settings(WAMA_OUTBOUND_PROXY='http://proxy.test:3128')
    def test_every_request_follows_the_proxy_of_its_source(self):
        """The WAMA setting for a remote source ; a LOCAL one neutralises the proxy of the environment."""
        for slug, proxy in (('pixabay', 'http://proxy.test:3128'), ('ollama', None)):
            provider = FreesoundProvider(api_key='k')
            provider.slug = slug
            with self.subTest(slug=slug), patch('wama.common.utils.url_guard.check_host'), \
                    patch('requests.get', return_value=_answer(b'{}')) as sent:
                self.assertEqual(b'{}', provider.open_url('https://bank.test/a', timeout=1).read())
            self.assertEqual({'http': proxy, 'https': proxy}, sent.call_args.kwargs['proxies'])

    def test_a_failure_never_quotes_the_address_which_carries_the_key(self):
        """Pixabay, Jamendo and Freesound take the user's key IN the address, and `requests` quotes it in
        its errors ; the search shows its error on screen."""
        import requests
        from wama.media_library.providers.registry import _REGISTRY
        cut = requests.exceptions.ChunkedEncodingError('cut at https://bank.test/?key=SECRET-KEY')
        for slug, cls in _REGISTRY.items():
            for kind, answer in (('cut', {'side_effect': cut}), ('refused', {'return_value': _answer(b'', 403)})):
                with self.subTest(slug=slug, kind=kind), patch('wama.common.utils.url_guard.check_host'), \
                        patch('requests.get', **answer):
                    error = cls(api_key='SECRET-KEY').search('rain', cls.supported_types[0])['error']
                    self.assertNotIn('SECRET-KEY', error)
                    self.assertIn('HTTP 403' if kind == 'refused' else "n'a pas répondu", error)

    def test_no_connector_speaks_urllib_request_any_more(self):
        """2026-12-25 : urllib always sends `Connection: close`, and the proxy of the university then cuts
        an answer whose size is not announced — « IncompleteRead » at every Openverse search."""
        for path in sorted(PROVIDERS_DIR.glob('*.py')):
            names = [a.name for node in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
                     if isinstance(node, ast.Import) for a in node.names]
            self.assertNotIn('urllib.request', names, path.name)

    def test_every_provider_call_goes_through_the_common_opener(self):
        """La garde de non-retour : un connecteur qui rappellerait `urlopen` lui-même
        contournerait de nouveau le proxy — sans la moindre erreur, donc sans que rien ne le
        signale. Relevé par AST, pas par motif texte : un commentaire qui cite `urlopen` ne
        doit pas faire échouer la garde, un appel réel doit la faire échouer."""
        forbidden = {'urlopen', 'urlretrieve'}
        offenders = []
        for path in sorted(PROVIDERS_DIR.glob('*.py')):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr in forbidden):
                    offenders.append(f'{path.name}:{node.lineno}')
        self.assertEqual([], offenders)


class RegistryBindingTest(SimpleTestCase):
    """Les connecteurs sont des SOURCES du registre (`external_sources`, famille `media`) depuis
    la décision de Fabien du 2026-09-22 : adresse, portée et proxy viennent de là ; la clé reste
    celle de chaque utilisateur."""

    def test_every_provider_is_a_declared_media_source_and_back(self):
        from wama.common import external_sources as es
        from wama.media_library.providers.registry import all_slugs
        declared = {s.key for s in es.SOURCES if s.kind == 'media'}
        self.assertEqual(set(all_slugs()), declared,
                         "un connecteur sans source déclarée échappe à la page et à la sonde")

    def test_media_sources_carry_no_instance_key(self):
        """La clé d'un connecteur est celle de CHACUN : aucune variable d'instance, et
        `user_key` posé partout où le connecteur en attend une."""
        from wama.common import external_sources as es
        from wama.media_library.providers.registry import _REGISTRY
        for slug, cls in _REGISTRY.items():
            source = es.get(slug)
            self.assertEqual('', source.api_key_env, slug)
            if cls.requires_api_key:
                self.assertTrue(source.user_key, slug)

    def test_every_provider_builds_its_url_from_the_registry(self):
        """Les SIX, pas un échantillon : la garde de `tests_external_sources` compare des
        adresses EXACTES, et pexels/pixabay recopiaient base + chemin (`…/v1/search`) — une
        recopie qu'elle ne voyait pas. Ici, l'adresse déclarée est remplacée par un témoin : un
        connecteur qui l'aurait recopiée en dur ne le suivrait pas."""
        from wama.media_library.providers.registry import _REGISTRY
        for slug, cls in _REGISTRY.items():
            provider = cls(api_key='k')
            with patch('wama.common.external_sources.base_url', return_value='https://mirror.test'), \
                    patch.object(cls, 'open_url', return_value=_FakeResponse(b'{}')) as opened:
                provider.search('rain', cls.supported_types[0])
            self.assertTrue(opened.called, slug)
            self.assertTrue(opened.call_args[0][0].startswith('https://mirror.test'),
                            f'{slug} -> {opened.call_args[0][0]}')


def _answer(body, status=200):
    """A `requests` answer, as `guarded_request` reads it."""
    import requests
    response = requests.Response()
    response.status_code, response._content = status, body
    return response


class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FreesoundRoleTest(SimpleTestCase):

    def _search(self, asset_type):
        payload = {'count': 1, 'next': None, 'results': [{
            'id': 7, 'name': 'pluie', 'previews': {'preview-hq-mp3': 'https://cdn.freesound.org/p.mp3'},
            'duration': 4.2, 'filesize': 1000, 'license': 'CC0', 'username': 'x', 'tags': ['rain'],
        }]}
        provider = FreesoundProvider(api_key='k')
        with patch.object(FreesoundProvider, 'open_url',
                          return_value=_FakeResponse(json.dumps(payload).encode())) as opened:
            out = provider.search('rain', asset_type)
        return out, opened

    def test_a_sound_effect_search_returns_sound_effects(self):
        out, _ = self._search('audio_sfx')
        self.assertEqual('audio_sfx', out['results'][0].asset_type,
                         "un bruitage cherché ici entrait en médiathèque comme VOIX")

    def test_a_voice_search_still_returns_voices(self):
        out, _ = self._search('voice')
        self.assertEqual('voice', out['results'][0].asset_type)

    def test_the_search_itself_goes_through_the_common_opener(self):
        _, opened = self._search('audio_sfx')
        opened.assert_called_once()


class Avatars3dSourceTest(SimpleTestCase):
    """La source d'avatars 3D (2026-09-30) : des dépôts DÉCLARÉS, des licences RELEVÉES, et un
    fichier sans licence connue jamais proposé."""

    LISTING = [
        {'type': 'file', 'name': 'mpfb.glb', 'path': 'avatars/mpfb.glb', 'size': 10,
         'download_url': 'https://raw.githubusercontent.com/o/r/main/avatars/mpfb.glb'},
        {'type': 'file', 'name': 'brunette.glb', 'path': 'avatars/brunette.glb', 'size': 20,
         'download_url': 'https://raw.githubusercontent.com/o/r/main/avatars/brunette.glb'},
        {'type': 'file', 'name': 'inconnu.glb', 'path': 'avatars/inconnu.glb', 'size': 30,
         'download_url': 'https://raw.githubusercontent.com/o/r/main/avatars/inconnu.glb'},
        {'type': 'file', 'name': 'readme.md', 'path': 'avatars/readme.md', 'size': 1},
        {'type': 'dir', 'name': 'sub.glb', 'path': 'avatars/sub.glb'},
    ]

    def setUp(self):
        from wama.media_library.providers import avatars3d
        avatars3d._LISTINGS.clear()
        self.addCleanup(avatars3d._LISTINGS.clear)

    def _search(self, query):
        from wama.media_library.providers.avatars3d import Avatars3dProvider
        with patch.object(Avatars3dProvider, 'open_url',
                          return_value=_FakeResponse(json.dumps(self.LISTING).encode())):
            return Avatars3dProvider().search(query, 'object3d')

    def test_only_glb_files_with_a_declared_licence_are_offered(self):
        titles = {r.title: r.license for r in self._search('*')['results']}
        self.assertEqual({'mpfb': 'CC0', 'brunette': 'CC BY-NC 4.0'}, titles,
                         'un fichier sans licence relevée ne doit jamais être proposé')

    def test_a_query_filters_on_name_and_licence(self):
        self.assertEqual(['mpfb'], [r.title for r in self._search('cc0')['results']])

    def test_results_are_3d_objects_downloadable_from_the_declared_domain(self):
        from wama.media_library.providers.avatars3d import Avatars3dProvider
        from urllib.parse import urlparse
        for r in self._search('*')['results']:
            self.assertEqual('object3d', r.asset_type)
            self.assertIn(urlparse(r.download_url).netloc, Avatars3dProvider.download_domains)

    def test_an_api_error_is_reported_not_swallowed(self):
        from wama.media_library.providers.avatars3d import Avatars3dProvider
        with patch.object(Avatars3dProvider, 'open_url',
                          return_value=_FakeResponse(b'{"message": "API rate limit exceeded"}')):
            out = Avatars3dProvider().search('*', 'object3d')
        self.assertEqual([], out['results'])
        self.assertIn('rate limit', out['error'])


class LibraryOfTheInstitutionTest(TestCase):
    """Virtualib (2026-12-29) : WAMA y CHERCHE, sans en recopier la base ; réservée tant que ses licences ne sont pas
    lues, et absente tant que son adresse n'est pas posée."""

    CARD = '''<div class="col-md-55"><img src="/media/{n}.png"><a href="/ddd_objects/item/{n}">i</a>
      <div class="caption"><h4>{n}</h4></div><table><tbody>{rows}</tbody></table></div>'''
    ROW = '''<tr><th><a href="/media/{path}">d</a></th><td><a href="#" title="x">{fmt}</a> - {size}</td>
      <td> - source: Atelier Nord - license: Multi users</td></tr>'''

    def setUp(self):
        from wama.accounts.models import InstanceApiKey
        self.address = lambda: InstanceApiKey.objects.create(source='virtualib', base_url='http://library.test')

    def _search(self, cards, pages=3, **asked):
        from wama.media_library.providers.virtualib import VirtualibProvider
        links = ''.join(f"<a href=\"Javascript:go_to_page('{n}')\">{n}</a>" for n in range(1, pages + 1))
        with patch.object(VirtualibProvider, 'open_url', return_value=_FakeResponse((cards + links).encode())):
            return VirtualibProvider().search('bench', 'object3d', **asked)

    def _card(self, name, *files):
        return self.CARD.format(n=name, rows=''.join(
            self.ROW.format(path=p, fmt=f, size=s) for f, s, p in files))

    def test_an_object_is_offered_once_by_its_whole_file(self):
        self.address()
        out = self._search(self._card('bench', ('fbx', '9,0 Mio', 'f.zip'), ('obj', '502,9 Kio', 'low.zip'),
                                      ('obj', '6,5 Mio', 'whole.zip'), ('blend', '8 Mio', 'b.blend')))
        self.assertEqual([('bench', 'http://library.test/media/whole.zip', 'Multi users', 'Atelier Nord',
                           'http://library.test/ddd_objects/item/bench', int(6.5 * 2 ** 20))],
                         [(r.title, r.download_url, r.license, r.author, r.source_url, r.file_size)
                          for r in out['results']])
        self.assertFalse(out['has_more'], 'une page non pleine est la dernière, quoi que disent ses liens')

    def test_objects_without_a_file_are_said_not_hidden(self):
        self.address()
        out = self._search(self._card('car') + self._card('van', ('blend', '8 Mio', 'b.blend')))
        self.assertEqual([], out['results'])
        self.assertIn('2 objet(s)', out['error'])

    def test_it_shows_to_whom_it_is_open_once_its_address_is_set(self):
        from django.contrib.auth import get_user_model
        users = get_user_model().objects
        member, admin = users.create_user('member', password='x'), users.create_superuser('boss', 'b@x.fr', 'x')

        def seen(user):
            self.client.force_login(user)
            listed = [p['slug'] for p in self.client.get('/media-library/api/providers/').json()['providers']]
            with patch('wama.media_library.providers.virtualib.VirtualibProvider.search',
                       return_value={'results': [], 'total': 0, 'has_more': False}):
                asked = self.client.get('/media-library/api/search/',
                                        {'provider': 'virtualib', 'type': 'object3d', 'q': 'x'}).status_code
            fetched = self.client.post('/media-library/api/search/download/', json.dumps({
                'provider': 'virtualib', 'provider_id': '1', 'title': 'x', 'asset_type': 'object3d',
                '_download_url': 'http://elsewhere.test/a.zip'}), content_type='application/json')
            return 'virtualib' in listed, asked, 'Domaine' in fetched.json()['error']
        self.assertIn('wikimedia', [p['slug'] for p in (self.client.force_login(member) or self.client.get(
            '/media-library/api/providers/')).json()['providers']])
        self.assertEqual((False, 403, False), seen(admin), 'aucune adresse posée')
        self.address()
        self.assertEqual((False, 403, False), seen(member))
        self.assertEqual((True, 200, True), seen(admin), "et rien ne se télécharge d'un autre hôte")


class DownloadDomainsAreDeclaredTest(SimpleTestCase):
    """La liste blanche vit sur le connecteur (2026-09-30) — plus dans la vue."""

    def test_every_registered_provider_names_its_download_domains(self):
        from wama.media_library.providers.registry import _REGISTRY
        for slug, cls in _REGISTRY.items():
            with self.subTest(provider=slug):
                self.assertIn('download_domains', vars(cls),
                              f'{slug} hérite du défaut (aucun téléchargement) sans l’avoir décidé')

    def test_the_view_holds_no_second_list(self):
        source = (Path(__file__).resolve().parents[1] / 'views.py').read_text(encoding='utf-8')
        self.assertNotIn('_DOMAIN_WHITELIST', source)
        self.assertNotIn("'cdn.freesound.org'", source)


class SourcePageTest(SimpleTestCase):
    """Chaque résultat d'une banque porte la PAGE de l'œuvre (`SearchResult.source_url`, 2026-12-15) :
    l'import la range dans `UserAsset.source_url`, que l'audit des licences affiche — la citation
    d'une œuvre sous licence à attribution l'exige. L'import lisait ce champ, aucun connecteur ne
    l'envoyait. Relevé par AST sur TOUS les connecteurs : un connecteur neuf y entre sans une ligne."""

    def test_every_search_result_built_by_a_connector_names_its_page(self):
        missing = []
        for path in sorted(PROVIDERS_DIR.glob('*.py')):
            if path.name == 'base.py':
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                        and node.func.id == 'SearchResult'
                        and 'source_url' not in {k.arg for k in node.keywords}):
                    missing.append(f'{path.name}:{node.lineno}')
        self.assertEqual([], missing)
