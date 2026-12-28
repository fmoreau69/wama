"""L'entrée d'une card créée avec une URL — téléchargée DÈS LA CRÉATION, hors requête.

Décision de Fabien du 2026-10-13, après le constat Describer #1923 (une page GitHub ajoutée par
URL : « le fichier d'entrée n'a pas été généré » — il ne l'était qu'au lancement) :
  - UN fonctionnement pour toutes les apps, sans seuil de taille : le récepteur commun met en
    file `common.ingest_source` à la création ; le lancement rattrape ou attend ;
  - une page web est gardée en `.html` ;
  - la nature d'une URL AVANT téléchargement vient de la table de décision existante
    (`url_ingest` : plateformes, extension) — réutilisée, pas réécrite.
Cartographie et mesures : `MEDIA_STORAGE_TIERING §8.2` note 7, `§8.3`.
"""
import os
import shutil
import tempfile
from unittest import mock

from django.apps import apps as django_apps
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from wama.common.utils import source_ingest, url_ingest
from wama.common.utils.url_guard import UrlRefusee


class _Hop:
    def __init__(self, url):
        self.url = url


class _Response:
    def __init__(self, url, content=b'', headers=None, history=()):
        self.url = url
        self.content = content
        self.text = content.decode('utf-8', 'replace')
        self.headers = headers or {}
        self.history = [_Hop(u) for u in history]

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size=8192):
        yield self.content

    def close(self):
        pass


def _refuse_private(url, *, allow_private=False):
    """Garde de test : refuse le réseau interne sans résoudre de DNS (aucune sortie réseau)."""
    if ('://10.' in url and not allow_private) or '://127.' in url:
        raise UrlRefusee(f"Cible interdite (adresse privée (réseau interne)) : {url}")
    return url


class UrlNatureTest(SimpleTestCase):
    """La nature d'une URL connaissable AVANT de la télécharger."""

    def test_a_video_platform_is_a_video_and_a_sound_platform_is_audio(self):
        self.assertEqual(url_ingest.url_nature('https://www.youtube.com/watch?v=abc'), 'video')
        self.assertEqual(url_ingest.url_nature('https://youtu.be/abc'), 'video')
        self.assertEqual(url_ingest.url_nature('https://soundcloud.com/a/b'), 'audio')

    def test_an_extension_gives_the_common_category(self):
        self.assertEqual(url_ingest.url_nature('https://x.org/a/film.MP4?t=3'), 'video')
        self.assertEqual(url_ingest.url_nature('https://x.org/page.html'), 'document')

    def test_a_path_without_extension_is_unknown_until_downloaded(self):
        self.assertEqual(url_ingest.url_nature('https://github.com/turgu1/uPDF'), '')

    def test_the_platform_is_read_on_the_host_not_anywhere_in_the_url(self):
        self.assertFalse(url_ingest.is_media_platform('https://example.org/?ref=youtube.com'))
        self.assertTrue(url_ingest.is_media_platform('https://m.youtube.com/watch?v=abc'))


class _FakeYoutubeDL:
    """Stand-in of `yt_dlp.YoutubeDL`: records its options and the URL it is asked, answers the
    information of `answer` (a video, or a playlist), and on download WRITES the file it says it
    wrote (`requested_downloads[].filepath`) — what the real one does after its post-processors."""
    seen = []

    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=False):
        type(self).seen.append((url, download, dict(self.opts)))
        if download:
            raise AssertionError('one extraction, then the download on its information')
        return dict(self.answer)

    def process_ie_result(self, info, download=True):
        folder = os.path.dirname(self.opts['outtmpl'])
        ext = '.wav' if self.opts.get('postprocessors', [{}])[0].get('key') == 'FFmpegExtractAudio' \
            else '.mp4'
        path = os.path.join(folder, info['title'] + ext)
        with open(path, 'wb') as fh:
            fh.write(b'media')
        return dict(info, requested_downloads=[{'filepath': path}])

    def prepare_filename(self, info):
        return os.path.join(os.path.dirname(self.opts['outtmpl']), info['title'] + '.webm')


class OneVideoOfAPlaylistTest(SimpleTestCase):
    """2026-11-07, Fabien: the 2nd video of a playlist pasted in the Composer imported the 5th, and
    the card was named « watch_1355 ». The audio download had no `noplaylist`: it pulled the whole
    list and kept the first recent `.wav` of the folder. A video is now designated by its id alone,
    downloaded alone, and the file kept is the one yt_dlp says it wrote — with its title."""

    URL = ('https://www.youtube.com/watch?v=FPH_gHOAr-U&list=PLaAeSiXP0jiNxwLxB7DyxtltZiZbewSwB'
           '&index=2')

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        _FakeYoutubeDL.seen = []
        _FakeYoutubeDL.answer = {'_type': 'video', 'id': 'FPH_gHOAr-U',
                                 'title': 'Welcome to the Show -(OFFICIAL AUDIO)'}
        for patcher in (mock.patch('wama.common.utils.video_utils.yt_dlp.YoutubeDL', _FakeYoutubeDL),
                        mock.patch('wama.common.utils.url_guard.verifier_url',
                                   side_effect=_refuse_private)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_video_is_its_id_alone_whatever_the_playlist_state(self):
        canonical = url_ingest.canonical_media_url
        self.assertEqual('https://www.youtube.com/watch?v=FPH_gHOAr-U', canonical(self.URL))
        self.assertEqual('https://www.youtube.com/watch?v=FPH_gHOAr-U',
                         canonical('https://youtu.be/FPH_gHOAr-U?list=PLx&index=7&t=42'))
        self.assertEqual('https://www.youtube.com/watch?v=FPH_gHOAr-U',
                         canonical('https://music.youtube.com/watch?v=FPH_gHOAr-U&list=RDAMVM'))
        self.assertEqual('https://www.youtube.com/watch?v=abc',
                         canonical('https://www.youtube.com/shorts/abc?feature=share'))
        playlist = 'https://www.youtube.com/playlist?list=PLaAeSiXP0jiNxwLxB7DyxtltZiZbewSwB'
        self.assertEqual(playlist, canonical(playlist), 'no video designated: left as given')
        other = 'https://vimeo.com/12345?list=x'
        self.assertEqual(other, canonical(other), 'only YouTube is reduced')

    def test_the_audio_of_the_designated_video_is_downloaded_alone_with_its_title(self):
        from wama.common.utils.video_utils import download_youtube_audio
        decoy = os.path.join(self.dir, 'Lola Young - Messy.wav')
        with open(decoy, 'wb') as fh:
            fh.write(b'another song of the list')
        path, title = download_youtube_audio(self.URL, self.dir)
        self.assertEqual('Welcome to the Show -(OFFICIAL AUDIO).wav', os.path.basename(path),
                         'the file yt_dlp wrote, never a .wav found in the folder')
        self.assertEqual('Welcome to the Show -(OFFICIAL AUDIO)', title)
        url, download, opts = _FakeYoutubeDL.seen[0]
        self.assertEqual(('https://www.youtube.com/watch?v=FPH_gHOAr-U', False), (url, download))
        self.assertTrue(opts.get('noplaylist'))
        self.assertEqual(1, len(_FakeYoutubeDL.seen), 'one extraction only')

    def test_the_video_download_designates_the_video_too(self):
        from wama.common.utils.video_utils import upload_media_from_url
        path, title = upload_media_from_url(self.URL, self.dir, with_title=True)
        self.assertEqual('Welcome to the Show -(OFFICIAL AUDIO).mp4', os.path.basename(path),
                         'the file as yt_dlp named it — no random suffix any more')
        self.assertEqual('Welcome to the Show -(OFFICIAL AUDIO)', title)
        url, _download, opts = _FakeYoutubeDL.seen[0]
        self.assertEqual('https://www.youtube.com/watch?v=FPH_gHOAr-U', url)
        self.assertTrue(opts.get('noplaylist'))

    def test_a_playlist_alone_is_refused_and_says_why_without_another_downloader(self):
        from wama.common.utils.video_utils import download_youtube_audio, upload_media_from_url
        _FakeYoutubeDL.answer = {'_type': 'playlist', 'title': 'Ma playlist', 'entries': []}
        playlist = 'https://www.youtube.com/playlist?list=PLaAeSiXP0jiNxwLxB7DyxtltZiZbewSwB'
        # The refusal keeps its type: the pytube fallback would have turned it into a `ValueError`.
        for download in (download_youtube_audio, upload_media_from_url):
            with self.subTest(download=download.__name__), \
                    self.assertRaises(url_ingest.PlaylistNotAMedia) as refused:
                download(playlist, self.dir)
            self.assertIn('playlist', str(refused.exception))
        self.assertFalse(os.listdir(self.dir), 'nothing downloaded')


class IsRemoteHasASingleHomeTest(SimpleTestCase):
    """« Est-ce une adresse web ? » se lit à `source_ingest.is_remote`, dans les trois mondes, le
    code GÉNÉRÉ des jumelles compris (2026-12-01, demande de Fabien : « il faut tout aligner »).
    Huit recopies vivaient à côté, une sans passage en minuscules. Relevé par AST : un appel
    `.startswith(...)` dont le tuple porte `http://` et `https://`, ou qui teste le seul préfixe
    `http` (`'http'`, `'http:'`, `'http://'` — la revérification du jour en a trouvé deux dans le
    harnais nocturne). Côté navigateur, la règle a SON domicile, `WamaApp.isRemote`
    (`wama-app-base.js`) : relevé par motif sur les `.js`. Tester `https://` seul est une autre
    question (« est-ce sûr ? », `wama-capture.js`), que la garde ne confond pas."""

    #: Les préfixes qui posent la question « est-ce une adresse ? » quand on les teste seuls.
    GENERIC_PREFIXES = {'http', 'http:', 'http://'}

    #: Les seules exceptions, chacune avec sa raison.
    DECLARED_GAPS = {
        'wama/settings.py': "les réglages se lisent avant les applications : rien de WAMA ne "
                            "s'y importe",
    }

    @staticmethod
    def _recopies(path):
        import ast
        try:
            tree = ast.parse(path.read_text(encoding='utf-8'))
        except (SyntaxError, UnicodeDecodeError):
            return False
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == 'startswith' and node.args):
                continue
            arg = node.args[0]
            if isinstance(arg, ast.Tuple):
                values = {e.value for e in arg.elts if isinstance(e, ast.Constant)}
                if {'http://', 'https://'} <= values:
                    return True
            elif isinstance(arg, ast.Constant) and arg.value in IsRemoteHasASingleHomeTest.GENERIC_PREFIXES:
                return True
        return False

    def test_no_module_recopies_the_rule(self):
        from pathlib import Path

        from django.conf import settings
        base = Path(settings.BASE_DIR)
        found = sorted(
            str(p.relative_to(base)).replace('\\', '/')
            for world in ('wama', 'wama_lab', 'wama_data') for p in (base / world).rglob('*.py')
            if 'tests' not in p.name and 'migrations' not in p.parts and 'vendor' not in p.parts
            and self._recopies(p))
        self.assertEqual(sorted(['wama/common/utils/source_ingest.py', *self.DECLARED_GAPS]),
                         found)

    def test_no_script_recopies_the_rule(self):
        import re
        from pathlib import Path

        from django.conf import settings
        base = Path(settings.BASE_DIR)
        rule = re.compile(r"""startsWith\(\s*['"]http:?(//)?['"]"""
                          r"""|indexOf\(\s*['"]http:?(//)?['"]\s*\)\s*===?\s*0"""
                          r"""|/\^https\?:""")
        found = sorted(
            str(p.relative_to(base)).replace('\\', '/')
            for world in ('wama', 'wama_lab', 'wama_data') for p in (base / world).rglob('*.js')
            if 'vendors' not in p.parts and 'vendor' not in p.parts and not p.name.endswith('.min.js')
            and rule.search(p.read_text(encoding='utf-8', errors='replace')))
        self.assertEqual(['wama/common/static/common/js/wama-app-base.js'], found)


class WebPageIsKeptAsHtmlTest(SimpleTestCase):
    """Une page web est gardée TELLE QUELLE — plus convertie en texte à l'import."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_a_github_page_lands_as_its_original_html(self):
        page = b'<!DOCTYPE html><html><head><title>uPDF</title></head><body>README</body></html>'
        head = _Response('https://github.com/turgu1/uPDF', headers={'Content-Type': 'text/html'})
        get = _Response('https://github.com/turgu1/uPDF', content=page)
        with mock.patch('wama.common.utils.url_guard.verifier_url', side_effect=_refuse_private), \
                mock.patch('requests.head', return_value=head), \
                mock.patch('requests.get', return_value=get):
            path = url_ingest.fetch_url_content('https://github.com/turgu1/uPDF', self.dir)
        self.assertEqual(os.path.basename(path), 'turgu1_uPDF.html')
        with open(path, 'rb') as fh:
            self.assertEqual(fh.read(), page)

    def test_a_page_longer_than_the_page_bound_keeps_its_beginning_only(self):
        """La borne est celle de la lecture d'une page pour le RAG (`web_search.DEFAULT_MAX_BYTES`,
        un seul chiffre) ; une page qui la tient arrive entière (cas ci-dessus)."""
        page = b'<!DOCTYPE html><html><body>' + b'x' * 64 + b'</body></html>'
        head = _Response('https://example.org/long', headers={'Content-Type': 'text/html'})
        get = _Response('https://example.org/long', content=page)
        with mock.patch('wama.common.utils.url_guard.verifier_url', side_effect=_refuse_private), \
                mock.patch('requests.head', return_value=head), \
                mock.patch('requests.get', return_value=get), \
                mock.patch('wama.common.utils.web_search.DEFAULT_MAX_BYTES', 32), \
                self.assertLogs('wama.common.utils.url_ingest', level='WARNING'):
            path = url_ingest.fetch_url_content('https://example.org/long', self.dir)
        with open(path, 'rb') as fh:
            self.assertEqual(fh.read(), page[:32])

    def test_a_download_without_extension_that_is_a_page_is_named_html(self):
        raw = os.path.join(self.dir, 'download')
        with open(raw, 'wb') as fh:
            fh.write(b'<!doctype html><html><body>x</body></html>')
        with mock.patch('wama.common.utils.url_guard.verifier_url', side_effect=_refuse_private), \
                mock.patch('requests.head', side_effect=OSError('pas de HEAD')), \
                mock.patch('wama.common.utils.video_utils.upload_media_from_url', return_value=raw):
            path = url_ingest.fetch_url_content('https://example.org/a/page', self.dir)
        self.assertEqual(os.path.basename(path), 'a_page.html')


class GenericDownloadRevalidatesRedirectsTest(SimpleTestCase):
    """Le téléchargement générique re-valide chaque redirection — comme la lecture de page.
    Avant le 2026-10-13, une adresse publique pouvait y rediriger le serveur vers l'interne."""

    def test_a_redirect_to_the_internal_network_is_refused_as_such(self):
        # Depuis le 2026-11-06 (`guarded_request`) : le saut interne est refusé AVANT d'être
        # envoyé — la requête vers 10.0.0.5 ne part jamais.
        from wama.common.utils.video_utils import upload_media_from_url
        redirect = _Response('https://example.org/file.bin')
        redirect.is_redirect, redirect.status_code = True, 302
        redirect.headers = {'Location': 'http://10.0.0.5/secret'}
        redirect.close = lambda: None
        sent = []

        def get(url, **kwargs):
            sent.append(url)
            return redirect
        with mock.patch('wama.common.utils.url_guard.verifier_url', side_effect=_refuse_private),                 mock.patch('requests.get', side_effect=get):
            with self.assertRaises(UrlRefusee):
                upload_media_from_url('https://example.org/file.bin', tempfile.gettempdir())
        self.assertEqual(sent, ['https://example.org/file.bin'])

    def test_public_redirects_still_download(self):
        from wama.common.utils.video_utils import upload_media_from_url
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        redirect = _Response('https://example.org/file.bin')
        redirect.is_redirect, redirect.status_code = True, 302
        redirect.headers = {'Location': 'https://cdn.example.org/file.bin'}
        redirect.close = lambda: None
        ok = _Response('https://cdn.example.org/file.bin', content=b'abc')
        answers = iter([redirect, ok])
        with mock.patch('wama.common.utils.url_guard.verifier_url', side_effect=_refuse_private),                 mock.patch('requests.get', side_effect=lambda url, **kw: next(answers)):
            path = upload_media_from_url('https://example.org/file.bin', d)
        with open(path, 'rb') as fh:
            self.assertEqual(fh.read(), b'abc')


class EveryIngestingModelIsWiredTest(SimpleTestCase):
    """Le récepteur est branché sur TOUT modèle qui déclare `WAMA_INGEST` — aucune app n'écrit
    rien. Et un `derive` déclaré se résout (sinon la nature ne serait jamais posée)."""

    def _models(self):
        return [m for m in django_apps.get_models() if getattr(m, 'WAMA_INGEST', None)]

    def test_each_model_declaring_an_ingest_receives_the_receiver(self):
        from django.db.models.signals import post_save
        for model in self._models():
            spec = model.WAMA_INGEST
            if not any(f.name == spec.get('source', 'source_url') for f in model._meta.get_fields()):
                continue
            with self.subTest(model=model._meta.label):
                self.assertTrue(post_save.has_listeners(model))
                self.assertIn(model, source_ingest._connected)

    def test_each_declared_derive_resolves_to_a_function(self):
        for model in self._models():
            path = model.WAMA_INGEST.get('derive')
            if path:
                with self.subTest(model=model._meta.label):
                    self.assertTrue(callable(source_ingest._declared_derive(model.WAMA_INGEST)))

    def test_the_four_apps_with_their_own_fields_declare_their_derive(self):
        from wama.anonymizer.models import Media
        from wama.converter.models import ConversionJob
        from wama.describer.models import Description
        from wama.enhancer.models import Enhancement
        for model in (Media, ConversionJob, Description, Enhancement):
            with self.subTest(model=model._meta.label):
                self.assertIn('derive', model.WAMA_INGEST)


class IngestFilledFieldsTest(SimpleTestCase):
    """Les champs que l'ingest remplit d'après sa DÉCLARATION (`name_field`, `size_field`,
    `title_field`, `duration_field`) : chaque déclaration nomme un champ de son modèle, et la durée
    se lit du fichier reçu (2026-12-16 — une card de l'Enhancer née d'une URL restait à 0,0 s)."""

    FIELD_KEYS = ('name_field', 'size_field', 'title_field', 'duration_field')

    def test_each_named_field_is_a_field_of_its_model(self):
        declared = 0
        for model in django_apps.get_models():
            spec = getattr(model, 'WAMA_INGEST', None) or {}
            names = {f.name for f in model._meta.get_fields()}
            for key in self.FIELD_KEYS:
                if spec.get(key):
                    declared += 1
                    with self.subTest(model=model._meta.label, key=key):
                        self.assertIn(spec[key], names)
        self.assertTrue(declared, 'no named field: this check would pass on nothing')

    def _ingest(self, spec):
        """Rejoue `ensure_local_input` sur un élément factice dont le téléchargement rend un son de
        2 s ; rend (l'élément, les champs enregistrés)."""
        import wave
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        sound = os.path.join(folder, 'two_seconds.wav')
        with wave.open(sound, 'wb') as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(8000)
            out.writeframes(b'\x00\x00' * 16000)

        class _Target:
            name = ''

            def save(self, name, content, save=False):
                self.name = name

        class _Item:
            WAMA_INGEST = spec
            pk = 990001
            source_url = 'https://example.org/two_seconds.wav'
            duration = 0.0
            saved = None

            class _meta:
                label_lower = 'tests.item'

            def __init__(self):
                self.input_file = _Target()

            def refresh_from_db(self, fields=None):
                pass

            def save(self, update_fields=None):
                self.saved = list(update_fields or [])

        item = _Item()
        with mock.patch.object(source_ingest, '_download', return_value=(sound, 'two seconds')), \
                mock.patch('wama.common.utils.provenance.record_provenance'):
            source_ingest.ensure_local_input(item)
        return item

    def test_the_named_duration_is_read_from_the_received_file(self):
        item = self._ingest({'source': 'source_url', 'target': 'input_file', 'mode': 'audio',
                             'duration_field': 'duration'})
        self.assertAlmostEqual(2.0, item.duration, delta=0.05)
        self.assertIn('duration', item.saved)

    def test_an_entry_already_there_has_its_missing_duration_read_at_launch(self):
        """2026-12-28 : an evaluation card born of a copy carried 0 s ; its 26 minutes went to the engine
        in one piece."""
        from types import SimpleNamespace
        target = SimpleNamespace(name='a.wav', path='/x/a.wav')
        for held, expected in ((0.0, 2.0), (7.0, 7.0)):
            item = SimpleNamespace(pk=1, source_url='', input_file=target, duration=held,
                                   save=mock.Mock())
            spec = {'target': 'input_file', 'duration_field': 'duration'}
            with mock.patch.object(source_ingest, '_spec', return_value=spec), \
                    mock.patch('wama.common.utils.media_probe.probe_media',
                               return_value={'duration': 2.0}):
                self.assertIsNone(source_ingest.ensure_local_input(item))
            self.assertEqual(expected, item.duration)
            self.assertEqual(not held, item.save.called)

    def test_a_copy_keeps_the_duration_its_model_declares(self):
        """A copy has the same media : its duration is a fact of the input, never of the result."""
        from wama.common.utils.batch_views import element_declaration
        checked = 0
        for model in django_apps.get_models():
            field = (getattr(model, 'WAMA_INGEST', None) or {}).get('duration_field')
            declared = element_declaration(model) if field else None
            if declared and not model._meta.app_label[-3:-2] == '_':
                checked += 1
                with self.subTest(model=model._meta.label):
                    self.assertNotIn(field, declared.get('reset_on_duplicate') or {})
        self.assertGreaterEqual(checked, 2, 'no declared duration : this check would pass on nothing')

    def test_without_the_key_the_duration_is_left_alone(self):
        item = self._ingest({'source': 'source_url', 'target': 'input_file', 'mode': 'audio'})
        self.assertEqual(0.0, item.duration)
        self.assertNotIn('duration', item.saved)


class TheEntryCardFollowsTheIngestOfItsModelTest(TestCase):
    """`WAMA_APP_CONVENTIONS §URL` : la card d'import URL suit la DÉCLARATION — `WAMA_INGEST` du
    modèle du domaine de la card, à la nature de son port (`source_ingest.port_url_source`) —,
    jamais un littéral de page (2026-11-23 : le reader et l'audio de l'enhancer ne l'offraient pas,
    `synthesizer_01` l'offrait sur son port de TEXTE alors que son modèle télécharge une voix). Une
    card qui CRÉE câble elle-même son bouton ; une card qui JOINT déclare où l'URL se garde."""

    def _cards(self):
        from django.conf import settings
        from pathlib import Path
        from wama.common.utils import app_modes
        for app in sorted(p.name for p in (Path(settings.BASE_DIR) / 'wama').iterdir()
                          if (p / 'templates' / p.name / 'index.html').exists()):
            for dom in [d.get('id') for d in app_modes.get_domains(app)]:
                yield app, dom

    def test_a_mode_that_names_its_nature_offers_the_url_only_on_a_port_of_that_nature(self):
        with mock.patch.object(source_ingest, 'domain_ingest',
                               return_value={'source': 'source_url', 'mode': 'audio'}):
            self.assertEqual('', source_ingest.port_url_source('x', None, ['document']))
            self.assertEqual('source_url', source_ingest.port_url_source('x', None, ['audio']))
        with mock.patch.object(source_ingest, 'domain_ingest',
                               return_value={'source': 'remote', 'mode': 'smart'}):
            self.assertEqual('remote', source_ingest.port_url_source('x', None, ['document']))
        with mock.patch.object(source_ingest, 'domain_ingest', return_value=None):
            self.assertEqual('', source_ingest.port_url_source('x', None, ['image']))

    def test_the_card_of_a_domain_reads_the_model_of_that_domain(self):
        from wama.enhancer.models import AudioEnhancement
        self.assertIs(AudioEnhancement.WAMA_INGEST, source_ingest.domain_ingest('enhancer', 'audio'))

    def test_every_rendered_card_offers_the_url_its_model_gives(self):
        from django.template.loader import render_to_string
        from wama.common.templatetags.wama_actions import input_slots
        seen = 0
        for app, dom in self._cards():
            ports = input_slots(app, dom)
            primary = next((p for p in ports if p.get('primary')), None)
            if primary is None:
                continue
            seen += 1
            html = render_to_string('common/_new_item_card_v4.html', {
                'app_id': app, 'card_domain': dom, 'card_id': 'c', 'file_input_id': 'f',
                'drop_zone_id': 'z', 'batch_bid': 'b'})
            with self.subTest(app=app, domain=dom):
                source = primary.get('url')
                self.assertEqual(bool(source), 'id="c-url"' in html)
                if source and ports.entry.get('work_suffices'):
                    self.assertIn('data-url-lot="b" data-url-input="c-url"', html)
                elif source:
                    self.assertIn(f'data-port-url-field="{source}"', html)
                    self.assertNotIn('data-url-lot', html)
        self.assertGreater(seen, 10, 'aucune card mesurée : garde à blanc')

    def test_no_page_wires_the_url_field_itself(self):
        """La card câble son URL (`wama-input-slots.js`) : un câblage d'app en plus enverrait
        l'URL DEUX fois. Six apps et le générateur l'écrivaient chacun."""
        import re
        from django.conf import settings
        from pathlib import Path
        call = re.compile(r'initUrlImport\s*\(')
        root = Path(settings.BASE_DIR) / 'wama'
        found = [str(p.relative_to(root)) for p in list(root.glob('*/static/**/*.js'))
                 + list(root.glob('*/templates/**/*.html'))
                 if not p.relative_to(root).parts[0] == 'common'
                 and call.search(p.read_text(encoding='utf-8', errors='ignore'))]
        self.assertEqual([], found)

    def test_the_card_hands_the_url_to_the_batch_bar_it_names(self):
        """V8 : le bouton porte la base de SA barre (`data-url-lot`) ; l'URL part en lot d'une ligne
        à cette instance-là, une autre barre de la page n'est pas touchée."""
        from django.conf import settings
        from pathlib import Path
        from py_mini_racer import MiniRacer
        src = (Path(settings.BASE_DIR) / 'staticfiles/common/js/wama-input-slots.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval("""
            var sent = [], cfgs = [];
            var btn = {id: 'c-url-submit', dataset: {urlLot: 'audioBatch', urlInput: 'c-url'}};
            var card = {dataset: {}, querySelectorAll: function (sel) {
                return sel === '[data-url-lot]' ? [btn] : []; },
                // La card juge aussi ses boutons au câblage (`checkReady`, geste explicite du
                // 2026-11-25) : sans bouton d'ajout ici, rien à juger.
                querySelector: function () { return null; }, getAttribute: function () { return null; }};
            var window = {
              WamaApp: {initUrlImport: function (cfg) { cfgs.push(cfg); return {}; }, toast: function () {}},
              WamaBatchImport: {instances: {
                batch: {ingestText: function (t) { sent.push(['batch', t]); }},
                audioBatch: {ingestText: function (t, n) { sent.push(['audioBatch', t, n]); }}}},
            };
            var document = {readyState: 'complete', querySelectorAll: function () { return [card]; },
                            addEventListener: function () {}};
        """)
        ctx.eval(src)
        import json
        self.assertEqual(1, ctx.eval('cfgs.length'))
        self.assertEqual(['c-url', 'c-url-submit'],
                         json.loads(ctx.eval('JSON.stringify([cfgs[0].inputId, cfgs[0].buttonId])')))
        ctx.eval("cfgs[0].onSubmit('https://example.org/a.wav')")
        self.assertEqual([['audioBatch', 'https://example.org/a.wav\n', 'url.txt']],
                         json.loads(ctx.eval('JSON.stringify(sent)')))


class _UserCase(TestCase):

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model
        cls.user = get_user_model().objects.create_superuser(
            username='source_ingest_test', email='si@test.local', password='x')

    def setUp(self):
        cache.clear()
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, True)
        over = override_settings(MEDIA_ROOT=self.media)
        over.enable()
        self.addCleanup(over.disable)
        # La console de l'utilisateur écrit aussi `logs/wama-console.log` : hors des tests.
        quiet = mock.patch('wama.common.utils.console_utils.push_console_line')
        quiet.start()
        self.addCleanup(quiet.stop)

    def _description(self, url):
        from wama.describer.models import Description
        return Description.objects.create(user=self.user, source_url=url, filename='x')


class CreationSchedulesTheDownloadTest(_UserCase):
    """Une card qui NAÎT avec une URL voit son téléchargement mis en file, une seule fois."""

    def test_a_card_born_with_an_url_is_queued_once_after_commit(self):
        with mock.patch('wama.common.tasks.ingest_source_task.delay') as delay, \
                self.captureOnCommitCallbacks(execute=True):
            d = self._description('https://github.com/turgu1/uPDF')
            d.status = 'PENDING'
            d.save(update_fields=['status'])
            d.save()
        delay.assert_called_once_with('describer', 'description', d.pk)

    def test_a_server_path_is_not_a_download(self):
        with mock.patch('wama.common.tasks.ingest_source_task.delay') as delay, \
                self.captureOnCommitCallbacks(execute=True):
            self._description('users/1/temp/a.mp4')
        delay.assert_not_called()


class CreationDownloadTest(_UserCase):
    """Le téléchargement de création : fichier posé, champs de l'app par le `derive` DÉCLARÉ."""

    def _fake_download(self, name, content=b'<!DOCTYPE html><html></html>'):
        def download(url, mode, dest_dir):
            path = os.path.join(dest_dir, name)
            with open(path, 'wb') as fh:
                fh.write(content)
            return path, ''
        return download

    def test_a_web_page_becomes_an_html_input_typed_document(self):
        d = self._description('https://github.com/turgu1/uPDF')
        with mock.patch.object(source_ingest, '_download', self._fake_download('turgu1_uPDF.html')):
            name = source_ingest.ingest_now(d)
        d.refresh_from_db()
        self.assertEqual(name, 'turgu1_uPDF.html')
        self.assertTrue(d.input_file.name.endswith('.html'))
        self.assertEqual(d.detected_type, 'document')
        self.assertGreater(d.file_size, 0)
        self.assertIsNone(source_ingest.ingest_state(d))

    def test_a_video_url_gets_its_video_nature_from_the_declared_derive(self):
        d = self._description('https://www.youtube.com/watch?v=abc')
        with mock.patch.object(source_ingest, '_download', self._fake_download('clip.mp4', b'0')):
            source_ingest.ingest_now(d)
        d.refresh_from_db()
        self.assertEqual(d.detected_type, 'video')

    def test_every_mode_gives_the_platform_title_and_it_names_the_entry(self):
        """2026-11-07: only the `audio` mode returned the title — a video pasted in the anonymizer
        or the describer was named after its damaged file name. The three modes now return it, and
        the provenance keeps it as the ORIGINAL name, which the common entry label reads."""
        from wama.common.services.batch_identity import _origins_for, element_entry
        from wama.common.utils import video_utils
        title = '"Welcome to the Show" -(OFFICIAL AUDIO)'

        def platform(url, dest_dir, with_title=False):
            path = os.path.join(dest_dir, '＂Welcome to the Show＂ -(OFFICIAL AUDIO).mp4')
            with open(path, 'wb') as fh:
                fh.write(b'0')
            return (path, title) if with_title else path

        def audio(url, dest_dir):
            path = os.path.join(dest_dir, '＂Welcome to the Show＂ -(OFFICIAL AUDIO).wav')
            with open(path, 'wb') as fh:
                fh.write(b'0')
            return path, title
        url = 'https://www.youtube.com/watch?v=FPH_gHOAr-U&list=PLx&index=2'
        for mode in ('media', 'smart', 'audio'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as dest, \
                    mock.patch.object(video_utils, 'upload_media_from_url', side_effect=platform), \
                    mock.patch.object(video_utils, 'download_youtube_audio', side_effect=audio):
                path, got = source_ingest._download(url, mode, dest)
                self.assertEqual(title, got)
                self.assertEqual(f'{title}{os.path.splitext(path)[1]}',
                                 source_ingest._original_name(path, got))
        d = self._description(url)
        with mock.patch.object(video_utils, 'upload_media_from_url', side_effect=platform):
            source_ingest.ingest_now(d)
        d.refresh_from_db()
        self.assertEqual(f'{title}.mp4', element_entry(d, _origins_for([d]))['name'])

    def test_a_refused_url_is_remembered_and_said_on_the_card_entry(self):
        from wama.common.utils import preview_utils
        d = self._description('http://127.0.0.1/temoin.html')
        pending = preview_utils._input_preview('describer', d, RequestFactory().get('/'))
        self.assertIn('Téléchargement en cours', pending['content'])
        refused = UrlRefusee('Cible interdite (adresse de bouclage) : 127.0.0.1')
        with mock.patch.object(source_ingest, '_download', side_effect=refused):
            self.assertIsNone(source_ingest.ingest_now(d))
        self.assertEqual(source_ingest.ingest_state(d)['state'], 'failed')
        face = preview_utils._input_preview('describer', d, RequestFactory().get('/'))
        self.assertIn('Échec du téléchargement', face['content'])
        self.assertIn('http://127.0.0.1/temoin.html', face['content'])

    def test_the_launch_waits_for_a_running_download_instead_of_doing_it_twice(self):
        from wama.describer.models import Description
        d = self._description('https://github.com/turgu1/uPDF')
        cache.add(source_ingest._key(d), 1, 60)

        def other_process_finishes(_seconds):
            Description.objects.filter(pk=d.pk).update(input_file='users/x/describer/input/p.html')
            cache.delete(source_ingest._key(d))

        with mock.patch.object(source_ingest, '_download') as download, \
                mock.patch.object(source_ingest.time, 'sleep', side_effect=other_process_finishes):
            name = source_ingest.ensure_local_input(d)
        download.assert_not_called()
        self.assertEqual(name, 'users/x/describer/input/p.html')


class CardFollowsTheDownloadTest(_UserCase):
    """La card SAIT que son entrée se télécharge : le marqueur que `wama-app-base.js` suit pour
    la redemander à l'arrivée du fichier (avant le 2026-10-14, il fallait recharger la page)."""

    MARKER = 'data-ingest-pending="downloading"'

    def test_the_card_carries_the_marker_until_the_file_arrives(self):
        self.client.force_login(self.user)
        d = self._description('https://github.com/turgu1/uPDF')
        url = reverse('describer:card_html', args=[d.pk])
        self.assertContains(self.client.get(url), self.MARKER)
        with mock.patch.object(source_ingest, '_download',
                               CreationDownloadTest._fake_download(None, 'turgu1_uPDF.html')):
            source_ingest.ingest_now(d)
        self.assertNotContains(self.client.get(url), 'data-ingest-pending')

    def test_a_card_that_takes_the_audio_of_a_video_address_shows_its_pending_entry(self):
        """2026-12-09 : a composer card added by a YouTube address showed NO preview until the page
        was reloaded — the nature of the ADDRESS (video) is not one of its entries ; the model
        states it takes the AUDIO (`WAMA_INGEST` mode `audio`). And the card SAYS the download, in
        a line of its own, not only a hidden marker."""
        from wama.common.utils import preview_utils
        from wama.composer.models import ComposerGeneration
        gen = ComposerGeneration.objects.create(user=self.user, prompt='', duration=10,
                                                source_url='https://www.youtube.com/watch?v=abc')
        # The natures of its work ports come from the models of the catalogue (none in a test
        # base) : those of the real composer, whose audio port takes the melody.
        with mock.patch.object(preview_utils, '_work_natures', return_value={'audio', 'prompt'}):
            face = preview_utils._input_preview('composer', gen, RequestFactory().get('/'))
        self.assertIsNotNone(face, 'the entry is said while it downloads')
        self.assertIn('Téléchargement en cours', face['content'])
        self.client.force_login(self.user)
        page = self.client.get(reverse('composer:card_html', args=[gen.pk])).content.decode()
        self.assertIn(self.MARKER, page)
        self.assertIn("Téléchargement du fichier distant en cours", page)

    def test_every_card_includes_the_common_band_that_carries_the_marker(self):
        """Le marqueur vit dans `_card_processes.html` : une card qui ne l'inclut pas (ou pas avec
        `elem`) ne serait jamais suivie — sans erreur."""
        from pathlib import Path

        from django.conf import settings
        cards = [p for p in Path(settings.BASE_DIR, 'wama').glob('*/templates/*/_*card.html')
                 if p.parts[-4] != 'common' and not p.parts[-4].endswith('_01')]
        self.assertGreaterEqual(len(cards), 11)
        for card in cards:
            with self.subTest(card=str(card)):
                self.assertIn("include 'common/_card_processes.html' with processes=elem.processes",
                              card.read_text(encoding='utf-8'))


class UserGesturesTest(_UserCase):
    """Les gestes : coller une URL (lot d'une ligne) dans le Describer et le converter, et la
    route `upload_youtube` du transcriber. Aucune requête ne télécharge — la source part en file."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        no_network = mock.patch('wama.common.utils.video_utils.upload_media_from_url',
                                side_effect=AssertionError('téléchargement DANS la requête'))
        no_network.start()
        self.addCleanup(no_network.stop)

    def _post_batch(self, route, url):
        batch = SimpleUploadedFile('url.txt', (url + '\n').encode('utf-8'), content_type='text/plain')
        with mock.patch('wama.common.tasks.ingest_source_task.delay') as delay, \
                self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse(route), {'batch_file': batch})
        return response, delay

    def test_describer_a_youtube_url_is_a_video_card_queued_for_download(self):
        from wama.describer.models import Description
        response, delay = self._post_batch('describer:batch_create',
                                         'https://www.youtube.com/watch?v=abc')
        self.assertEqual(response.status_code, 200, response.content[:300])
        d = Description.objects.get(pk=response.json()['description_ids'][0])
        self.assertEqual(d.detected_type, 'video')
        self.assertFalse(d.input_file)
        delay.assert_called_once_with('describer', 'description', d.pk)

    def test_describer_accepts_a_deposited_html_page(self):
        from wama.common.app_registry import accepts_file
        self.assertTrue(accepts_file('describer', 'page.html'))

    def test_converter_no_longer_downloads_in_the_request(self):
        from wama.converter.models import ConversionJob
        response, delay = self._post_batch('converter:batch_create',
                                         'https://www.youtube.com/watch?v=abc')
        self.assertEqual(response.status_code, 200, response.content[:300])
        self.assertEqual(response.json().get('count'), 1, response.json())
        job = ConversionJob.objects.filter(user=self.user).latest('pk')
        self.assertEqual(job.source_url, 'https://www.youtube.com/watch?v=abc')
        self.assertEqual(job.media_type, 'video')
        self.assertFalse(job.input_file)
        delay.assert_called_once_with('converter', 'conversionjob', job.pk)

    def test_transcriber_upload_youtube_records_the_source(self):
        from wama.transcriber.models import Transcript
        with mock.patch('wama.common.tasks.ingest_source_task.delay') as delay, \
                mock.patch('wama.common.utils.video_utils.download_youtube_audio',
                           side_effect=AssertionError('téléchargement DANS la requête')), \
                self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('transcriber:upload_youtube'),
                                        {'youtube_url': 'https://www.youtube.com/watch?v=abc'})
        self.assertEqual(response.status_code, 200, response.content[:300])
        t = Transcript.objects.get(pk=response.json()['id'])
        self.assertEqual(t.status, 'DRAFT')
        delay.assert_called_once_with('transcriber', 'transcript', t.pk)


class AnAddressGoesToTheSasWithoutACardTest(_UserCase):
    """2026-12-15 (Fabien : « il faut combler le trou pour les adresses ») — an address put into the
    sas WITHOUT creating any card, by the File Manager's page and by the assistant, through ONE brick
    (`source_ingest.queue_sas_download`) : nothing is downloaded in the request, the download is
    queued, and the user is told when the file has arrived — or why it has not."""

    URL = 'https://example.org/a/page'

    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        # Le garde réseau résout l'hôte : pas de DNS dans un test.
        resolved = mock.patch('wama.common.utils.url_guard.check_host')
        resolved.start()
        self.addCleanup(resolved.stop)

    def test_the_page_and_the_assistant_queue_the_same_download(self):
        from wama import tool_api
        with mock.patch('wama.common.tasks.download_to_sas_task.delay') as delay, \
                mock.patch('wama.common.utils.source_ingest._download',
                           side_effect=AssertionError('téléchargement DANS la requête')):
            response = self.client.post(reverse('filemanager:api_fetch_url'), {'url': f' {self.URL} '})
            out = tool_api.execute_tool('fetch_url_to_my_files', {'url': self.URL}, self.user)
        self.assertEqual(202, response.status_code, response.content[:300])
        self.assertTrue(response.json()['queued'])
        self.assertTrue(out.get('queued'), out)
        self.assertEqual([mock.call(self.user.pk, self.URL)] * 2, delay.call_args_list)
        self.assertEqual('fetch_url_to_my_files', tool_api.ROUTE_TOOLS['filemanager:api_fetch_url'])

    def test_an_address_that_is_not_http_is_turned_down_before_anything_is_queued(self):
        from wama import tool_api
        with mock.patch('wama.common.tasks.download_to_sas_task.delay') as delay:
            response = self.client.post(reverse('filemanager:api_fetch_url'),
                                        {'url': 'javascript:alert(1)'})
            out = tool_api.execute_tool('fetch_url_to_my_files', {'url': 'file:///etc/passwd'},
                                        self.user)
        self.assertEqual(400, response.status_code)
        self.assertIn('error', out)
        delay.assert_not_called()

    def test_an_unreachable_task_queue_is_said_never_a_server_error(self):
        """2026-12-16 — a broker that does not answer : the page and the assistant SAY it."""
        from wama import tool_api
        with mock.patch('wama.common.tasks.download_to_sas_task.delay',
                        side_effect=ConnectionError('broker down')):
            response = self.client.post(reverse('filemanager:api_fetch_url'), {'url': self.URL})
            out = tool_api.execute_tool('fetch_url_to_my_files', {'url': self.URL}, self.user)
        self.assertEqual(400, response.status_code)
        self.assertIn('service des tâches', response.json()['error'])
        self.assertIn('service des tâches', out.get('error', ''), out)

    def test_the_arrival_and_the_failure_are_told_to_the_user(self):
        from wama.common.models import Notification
        from wama.common.utils.provenance import provenance_of
        from wama.filemanager.models import UserFile

        def fake(url, mode, dest_dir):
            self.assertEqual(source_ingest.SAS_MODE, mode)
            path = os.path.join(dest_dir, 'page.html')
            with open(path, 'wb') as fh:
                fh.write(b'<html></html>')
            return path, ''
        with mock.patch('wama.common.utils.source_ingest._download', side_effect=fake):
            rel = source_ingest.download_to_sas_now(self.user.pk, self.URL)
        self.assertTrue(rel and '/temp/' in rel, rel)
        self.assertEqual('url', provenance_of(UserFile.objects.get(file=rel), 'file').kind)
        with mock.patch('wama.common.utils.source_ingest._download',
                        side_effect=RuntimeError('HTTP 404')):
            self.assertIsNone(source_ingest.download_to_sas_now(self.user.pk, self.URL))
        told = list(Notification.objects.filter(recipient=self.user).order_by('pk')
                    .values_list('kind', 'body'))
        self.assertEqual(['sas_download_done', 'sas_download_failed'], [k for k, _ in told])
        self.assertIn('HTTP 404', told[1][1])
