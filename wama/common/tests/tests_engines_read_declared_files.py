"""Models the ROUTE installs and their engines read WITHOUT downloading (2026-11-02) — Coqui
XTTS v2, docTR and docTR's page orientation classifier by their DECLARED files ; Whisper large-v3
(the transcriber's model) and Whisper tiny (spoken language) as repos of the Hub (2026-11-05).
Each library used to fetch its weights at first use, outside the catalogue: faster-whisper by
model NAME, Coqui through its own manager (which also re-read the remote `config.json` at every
load), docTR through `ocr_predictor(pretrained=True)`.

What is held here, per model:
  * a declaration of files passes the lock of the `files` driver (origin frozen: Hub commit or
    GitHub release) ; a Hub row names the repo the engine READS, and its original model ;
  * the catalogue row is MEASURED — absent, it is installable by the route ; present, downloaded ;
  * the engine never reaches the library's downloader: absent, it says the route ; present, the
    library receives a FOLDER (or finds its file where it looks first), or reads the installed
    snapshot with `local_files_only`.

And Kokoro's VOICES (2026-11-03): the model was read by path since 2026-09-04, but each voice went
to `KPipeline` by NAME, which `hf_hub_download`s it into the shared cache at first use.
"""
import ast
import sys
import tempfile
import types
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase

from wama.common.backends import (coqui_backend, demucs_backend, doctr_backend, ocr_base,
                                  sam_audio_backend, whisper_backend)
from wama.common.utils import spoken_language


def _fill(root, files):
    """Les fichiers déclarés, à leur taille, sous `root` — sans octets réels."""
    for f in files:
        path = Path(root) / f['path']
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'wb') as out:
            out.truncate(f['size'])


class DeclarationsTest(SimpleTestCase):

    DECLARED = {
        'synthesizer:coqui-xtts':(coqui_backend.COQUI_FILES['coqui-xtts'],
                                   {('huggingface', 'coqui/XTTS-v2')}),
        doctr_backend.DOCTR_KEY: (doctr_backend.DOCTR_FILES, {('github', None)}),
        ocr_base.PAGE_ORIENTATION_KEY: (ocr_base.PAGE_ORIENTATION_FILES, {('github', None)}),
        # Demucs v4 (2026-11-12) : the authors' weights server, declared at the registry of sources.
        **{entry['model_key']: (demucs_backend.DEMUCS_FILES[name], {('demucs', None)})
           for name, entry in demucs_backend.SUPPORTED_MODELS.items()},
    }

    def test_every_declaration_passes_the_lock_with_a_frozen_origin(self):
        from wama.model_manager.services.model_installer import declared_files_error
        for key, (files, origins) in self.DECLARED.items():
            with self.subTest(model=key):
                self.assertIsNone(declared_files_error(
                    {'kind': 'files', 'ref': key, 'files': files, 'target_dir': '/x'}))
                self.assertEqual(origins, {(f['origin']['source'], f['origin'].get('repo'))
                                           for f in files})

    def test_docTR_files_sit_where_the_library_looks_and_carry_its_hash_prefix(self):
        """`download_from_url` reads `<DOCTR_CACHE_DIR>/models/<name>` without downloading when the
        file's sha256 starts with the prefix in its name."""
        for f in doctr_backend.DOCTR_FILES + ocr_base.PAGE_ORIENTATION_FILES:
            with self.subTest(file=f['path']):
                name = f['origin']['file']
                self.assertEqual(f'models/{name}', f['path'])
                self.assertTrue(f['sha256'].startswith(name.rsplit('-', 1)[1].split('.')[0]))
                self.assertTrue(f['origin']['release'].startswith('mindee/doctr:'))

    def test_demucs_files_sit_flat_and_carry_their_hash_prefix(self):
        """`LocalRepo` reads `<sig>-<sha8>.th` at the folder's ROOT (no sub-folder) and checks the
        prefix against the file's sha256 — the convention of the authors' server."""
        for name, files in demucs_backend.DEMUCS_FILES.items():
            for f in files:
                with self.subTest(model=name, file=f['path']):
                    self.assertEqual(Path(f['path']).name, f['path'], 'flat in the folder')
                    self.assertEqual(f"{demucs_backend.REMOTE_FOLDER}/{f['path']}", f['origin']['file'])
                    self.assertTrue(f['sha256'].startswith(Path(f['path']).stem.split('-')[1]))

    def test_coqui_files_keep_the_folder_the_library_used(self):
        folder = {Path(f['path']).parent for f in coqui_backend.COQUI_FILES['coqui-xtts']}
        self.assertEqual({Path('tts/tts_models--multilingual--multi-dataset--xtts_v2')}, folder)


#: Whisper's rows (2026-11-05) — the catalogue key and the size the engine reads.
WHISPER_ROWS = {'transcriber:whisper': 'large-v3', spoken_language.MODEL_KEY: 'tiny'}


def _discover(test, root):
    """The rows of the five models, discovered under a throwaway `AI-models`, and their specs."""
    from wama.model_manager.models import AIModel
    from wama.model_manager.services.model_installer import spec_for_catalog_row
    from wama.model_manager.services.model_registry import ModelRegistry
    root = Path(root)
    speech = {**settings.MODEL_PATHS.get('speech', {}),
              'whisper': root / 'models' / 'speech' / 'whisper',
              'coqui': root / 'models' / 'speech' / 'coqui'}
    ocr = {**settings.MODEL_PATHS.get('ocr', {}), 'doctr': root / 'models' / 'ocr' / 'doctr'}
    music = {**settings.MODEL_PATHS.get('music', {}), 'demucs': root / 'models' / 'music' / 'demucs'}
    from wama.transcriber.utils import model_config
    with test.settings(AI_MODELS_DIR=root,
                       MODEL_PATHS={**settings.MODEL_PATHS, 'speech': speech, 'ocr': ocr,
                                    'music': music}):
        # Le transcriber DÉCLARE le dossier de Whisper à l'import de son `model_config`
        # (`'dir': whisper_folder()`, depuis `278cfd8f8` — la forme de la route) : le premier test
        # qui l'importait le figeait sous SON dossier jetable, et les suivants lisaient un dossier
        # effacé (ou le vrai disque, quand une autre suite l'avait importé avant). La déclaration se
        # relit ici sous ces réglages, par les fonctions mêmes qui la posent.
        whisper = {'dir': whisper_backend.whisper_folder(),
                   'weights_path': whisper_backend.whisper_snapshot_root('large-v3')}
        with mock.patch.dict(model_config.TRANSCRIBER_MODELS['whisper'], whisper):
            registry = ModelRegistry()
            registry._models = {}
            registry._discover_transcriber_models()
            registry._discover_synthesizer_models()
            registry._discover_reader_models()
            registry._discover_language_identification_models()
            registry._discover_page_orientation_models()
            registry._discover_source_separation_models()
        test.assertEqual([], registry.discovery_errors)
        specs = {key: spec_for_catalog_row(AIModel(model_key=key,
                                                   platform_ref=registry._models[key].platform_ref or '',
                                                   extra_info=registry._models[key].extra_info))
                 for key in [*DeclarationsTest.DECLARED, *WHISPER_ROWS]}
    return registry._models, specs, speech, ocr


def _hub_snapshot(family, repo, files=('config.json', 'model.bin')):
    """A repo of the Hub as the route leaves it: `models--org--nom/snapshots/<commit>/…`."""
    from wama.common.utils.model_locations import hf_folder_name
    revision = Path(family) / hf_folder_name(repo) / 'snapshots' / ('0' * 40)
    revision.mkdir(parents=True, exist_ok=True)
    for name in files:
        (revision / name).write_bytes(b'0' * 16)
    return revision


class CatalogueRowsAreMeasuredTest(SimpleTestCase):
    """Absent → not downloaded and installable by its declared files ; present → downloaded."""

    def test_absent_rows_are_installable_by_their_declared_files(self):
        with tempfile.TemporaryDirectory() as root:
            models, specs, speech, ocr = _discover(self, root)
        expected_dir = {'synthesizer:coqui-xtts': speech['coqui'],
                        doctr_backend.DOCTR_KEY: ocr['doctr'],
                        ocr_base.PAGE_ORIENTATION_KEY: ocr['doctr'],
                        **{e['model_key']: Path(root) / 'models' / 'music' / 'demucs'
                           for e in demucs_backend.SUPPORTED_MODELS.values()}}
        for key, (files, _origins) in DeclarationsTest.DECLARED.items():
            with self.subTest(model=key):
                self.assertFalse(models[key].is_downloaded, 'measured, never assumed')
                self.assertEqual(('files', str(expected_dir[key]), files),
                                 (specs[key]['kind'], specs[key]['target_dir'], specs[key]['files']))

    def test_the_new_rows_name_their_task(self):
        with tempfile.TemporaryDirectory() as root:
            models, _specs, _speech, _ocr = _discover(self, root)
        self.assertEqual('language-identification',
                         models[spoken_language.MODEL_KEY].capabilities['task'])
        self.assertEqual('page-orientation',
                         models[ocr_base.PAGE_ORIENTATION_KEY].capabilities['task'])

    def test_counter_proof_declared_files_in_place_make_the_rows_downloaded(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            _fill(root / 'models' / 'speech' / 'coqui', coqui_backend.COQUI_FILES['coqui-xtts'])
            _fill(root / 'models' / 'ocr' / 'doctr', doctr_backend.DOCTR_FILES + ocr_base.PAGE_ORIENTATION_FILES)
            _fill(root / 'models' / 'music' / 'demucs',
                  [f for files in demucs_backend.DEMUCS_FILES.values() for f in files])
            models, _specs, _speech, _ocr = _discover(self, root)
        for key in DeclarationsTest.DECLARED:
            with self.subTest(model=key):
                self.assertTrue(models[key].is_downloaded)

    def test_an_importable_docTR_package_no_longer_makes_its_row_downloaded(self):
        """It used to: `import doctr` succeeding was the fallback « downloaded »."""
        with tempfile.TemporaryDirectory() as root, \
                mock.patch.dict(sys.modules, {'doctr': types.ModuleType('doctr')}):
            models, _specs, _speech, _ocr = _discover(self, root)
        self.assertFalse(models[doctr_backend.DOCTR_KEY].is_downloaded)


class WhisperRowsAreHubRowsTest(SimpleTestCase):
    """Whisper large-v3 and tiny (2026-11-05): a row names the repo the engine READS — Systran's
    CTranslate2 conversion, the only format faster-whisper reads — and carries the model it
    converts (`base_model`, relation `quantized`, the Hub's word for a format export). The route
    installs it like any repo of the Hub, in Whisper's family folder. From 02 to 05/11 the row
    named OpenAI's repo while its declared files came from Systran's."""

    def test_absent_rows_are_installed_by_the_hub_driver_in_the_family_folder(self):
        from wama.model_manager.services.model_installer import pull_hf_model
        with tempfile.TemporaryDirectory() as root:
            models, specs, speech, _ocr = _discover(self, root)
            for key, size in WHISPER_ROWS.items():
                with self.subTest(model=key):
                    spec = specs[key]
                    self.assertFalse(models[key].is_downloaded, 'measured, never assumed')
                    self.assertNotIn('declared_files', models[key].extra_info)
                    self.assertEqual(('hf', whisper_backend.WHISPER_REPOS[size]['repo']),
                                     (spec['kind'], spec['ref']))
                    with self.settings(AI_MODELS_DIR=Path(root)):
                        target = pull_hf_model(spec['ref'], spec['category'], spec.get('family'),
                                               dry_run=True)['target']
                    self.assertEqual(Path(speech['whisper']), Path(target),
                                     'installed where the engine reads it')

    def test_a_row_names_the_repo_read_and_carries_the_original_model(self):
        with tempfile.TemporaryDirectory() as root:
            models, _specs, _speech, _ocr = _discover(self, root)
        expected = {'transcriber:whisper': ('Systran/faster-whisper-large-v3', 'openai/whisper-large-v3'),
                    spoken_language.MODEL_KEY: ('Systran/faster-whisper-tiny', 'openai/whisper-tiny')}
        for key, (read, original) in expected.items():
            with self.subTest(model=key):
                info = models[key]
                self.assertEqual(f'huggingface:{read}', info.platform_ref)
                self.assertEqual((original, 'quantized'),
                                 (info.extra_info['base_model'], info.extra_info['base_model_relation']))

    def test_the_original_model_reaches_the_catalogue_as_a_format_export(self):
        """`quantized` keeps the bench matching by repo (`hub_repos`) and never makes the
        original model a backbone to install with it."""
        from wama.model_manager.models import AIModel
        info = whisper_backend.whisper_base_model('large-v3')
        row = AIModel(model_key='transcriber:whisper',
                      platform_ref='huggingface:Systran/faster-whisper-large-v3', extra_info=info)
        self.assertEqual({'systran/faster-whisper-large-v3', 'openai/whisper-large-v3'},
                         row.hub_repos())

    def test_counter_proof_an_installed_snapshot_makes_the_rows_downloaded(self):
        with tempfile.TemporaryDirectory() as root:
            family = Path(root) / 'models' / 'speech' / 'whisper'
            for size in WHISPER_ROWS.values():
                _hub_snapshot(family, whisper_backend.WHISPER_REPOS[size]['repo'])
            models, _specs, _speech, _ocr = _discover(self, root)
        for key in WHISPER_ROWS:
            with self.subTest(model=key):
                self.assertTrue(models[key].is_downloaded)

    def test_a_snapshot_without_weights_is_not_downloaded(self):
        """A config left by an aborted load (the Qwen3-ASR case) — the common judgment."""
        with tempfile.TemporaryDirectory() as root:
            family = Path(root) / 'models' / 'speech' / 'whisper'
            _hub_snapshot(family, 'Systran/faster-whisper-large-v3', files=('config.json',))
            models, _specs, _speech, _ocr = _discover(self, root)
        self.assertFalse(models['transcriber:whisper'].is_downloaded)


class SpeechFolderTest(SimpleTestCase):
    """ONE reading of a speech model's folder (`tts_base.speech_folder`) for Phonon, Whisper, Coqui
    and the enhancer's audio engines — they each carried a copy until 2026-11-02."""

    def test_the_declared_setting_is_read_without_creating_anything(self):
        from wama.common.backends.tts_base import speech_folder
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root) / 'nowhere' / 'whisper'
            speech = {**settings.MODEL_PATHS.get('speech', {}), 'whisper': folder}
            with self.settings(MODEL_PATHS={**settings.MODEL_PATHS, 'speech': speech}):
                self.assertEqual(folder, speech_folder('whisper'))
                self.assertEqual(folder, whisper_backend.whisper_folder())
            self.assertFalse(folder.exists(), 'no side effect, unlike `speech_dir`')

    def test_without_settings_the_same_folder_under_AI_models_never_the_home(self):
        """The voice service runs without Django."""
        from wama.common.backends import tts_base
        broken = mock.PropertyMock(side_effect=RuntimeError('settings not configured'))
        with mock.patch.object(type(settings), 'MODEL_PATHS', broken, create=True), \
                mock.patch.object(tts_base, 'ai_models_dir', return_value=Path('/ai')):
            self.assertEqual(Path('/ai/models/speech/resemble-enhance'),
                             tts_base.speech_folder('resemble_enhance', 'resemble-enhance'))
            self.assertEqual(Path('/ai/models/speech/coqui'), coqui_backend.coqui_folder())


class _FakeWhisperModel:
    seen = []

    def __init__(self, source, **kwargs):
        self.seen.append((source, kwargs))


def _fake_faster_whisper():
    _FakeWhisperModel.seen = []
    return mock.patch.dict(sys.modules, {
        'faster_whisper': types.SimpleNamespace(WhisperModel=_FakeWhisperModel)})


class WhisperReadsTheInstalledSnapshotTest(SimpleTestCase):
    """A declared size is read by its repo in the family folder WITHOUT network
    (`local_files_only`) — faster-whisper resolves it like `snapshot_download` (lever A), and the
    flag forbids the download the route alone may do."""

    def test_the_declared_size_is_read_from_the_family_folder_without_network(self):
        backend = whisper_backend.WhisperBackend()
        with _fake_faster_whisper(), \
                mock.patch.object(whisper_backend, 'whisper_installed', return_value=True):
            self.assertTrue(backend.load('large-v3'))
        source, kwargs = _FakeWhisperModel.seen[0]
        self.assertEqual(('Systran/faster-whisper-large-v3', str(whisper_backend.whisper_folder()), True),
                         (source, kwargs['download_root'], kwargs['local_files_only']))
        self.assertEqual('large-v3', backend._current_model, 'the catalogue reads the size')

    def test_an_absent_declared_size_never_reaches_the_library_and_says_the_route(self):
        backend = whisper_backend.WhisperBackend()
        with _fake_faster_whisper(), \
                mock.patch.object(whisper_backend, 'whisper_installed', return_value=False), \
                self.assertLogs('wama.common.backends.whisper_backend', 'ERROR') as logs:
            self.assertFalse(backend.load('large-v3'))
        self.assertEqual([], _FakeWhisperModel.seen)
        self.assertIn('model manager', '\n'.join(logs.output))
        self.assertIn('Systran/faster-whisper-large-v3', '\n'.join(logs.output))

    def test_installed_is_the_common_judgment_on_the_snapshot_the_route_leaves(self):
        with tempfile.TemporaryDirectory() as root:
            family = Path(root) / 'whisper'
            speech = {**settings.MODEL_PATHS.get('speech', {}), 'whisper': family}
            with self.settings(MODEL_PATHS={**settings.MODEL_PATHS, 'speech': speech}):
                self.assertFalse(whisper_backend.whisper_installed('large-v3'))
                _hub_snapshot(family, 'Systran/faster-whisper-large-v3', files=('config.json',))
                self.assertFalse(whisper_backend.whisper_installed('large-v3'), 'a config only')
                _hub_snapshot(family, 'Systran/faster-whisper-large-v3')
                self.assertTrue(whisper_backend.whisper_installed('large-v3'))

    def test_counter_proof_an_undeclared_size_keeps_its_name_and_the_family_folder(self):
        """A `WAMA_ASSISTANT_STT_MODEL` set to another size: nothing declared to install — the
        family folder (lever A), as before, and the library may fetch it."""
        backend = whisper_backend.WhisperBackend()
        with _fake_faster_whisper():
            self.assertTrue(backend.load('small'))
        source, kwargs = _FakeWhisperModel.seen[0]
        self.assertEqual(('small', str(whisper_backend.whisper_folder()), False),
                         (source, kwargs['download_root'], kwargs['local_files_only']))


class SpokenLanguageReadsTheInstalledSnapshotTest(SimpleTestCase):
    """The language probe's model, loaded by its backend (`WhisperLanguageBackend`, 2026-11-06) —
    the same reading of a declared size as `WhisperBackend` (`whisper_model_source`)."""

    def _backend(self):
        from wama.common.backends.whisper_language_backend import WhisperLanguageBackend
        return WhisperLanguageBackend()

    def test_an_absent_model_is_never_downloaded_and_says_the_route(self):
        with _fake_faster_whisper(), \
                mock.patch.object(whisper_backend, 'whisper_installed', return_value=False):
            with self.assertRaisesRegex(RuntimeError, 'model manager.*faster-whisper-tiny'):
                self._backend().load(spoken_language.MODEL_KEY)
        self.assertEqual([], _FakeWhisperModel.seen)

    def test_an_installed_model_is_read_from_the_family_folder_without_network(self):
        with _fake_faster_whisper(), \
                mock.patch.object(whisper_backend, 'whisper_installed', return_value=True):
            self.assertTrue(self._backend().load(spoken_language.MODEL_KEY))
        source, kwargs = _FakeWhisperModel.seen[0]
        self.assertEqual(('Systran/faster-whisper-tiny', str(whisper_backend.whisper_folder()), True,
                          'cpu', 'int8'),
                         (source, kwargs['download_root'], kwargs['local_files_only'],
                          kwargs['device'], kwargs['compute_type']))
        self.assertEqual(whisper_backend.WHISPER_REPOS['tiny']['repo'], spoken_language.HF_REPO,
                         'one declaration of the size, beside its engine')


class CoquiReadsItsFolderTest(SimpleTestCase):
    """The SAME load as `TTS(<name>)` for XTTS — `Synthesizer(model_dir=…)` — without the
    library's manager. ⚠ Not `TTS(model_path=…)`: another loader, the wrong output sample rate."""

    def _fake_tts(self, built):
        class FakeTTS:
            def __init__(self, model_name='', **kwargs):
                built.append(('TTS', model_name, kwargs))
                self.encoder_path = self.encoder_config_path = None

            def to(self, device):
                return self

        class FakeSynthesizer:
            def __init__(self, **kwargs):
                built.append(('Synthesizer', kwargs))
        api = types.ModuleType('TTS.api')
        api.TTS = FakeTTS
        synthesizer = types.ModuleType('TTS.utils.synthesizer')
        synthesizer.Synthesizer = FakeSynthesizer
        return mock.patch.dict(sys.modules, {'TTS': types.ModuleType('TTS'), 'TTS.api': api,
                                             'TTS.utils': types.ModuleType('TTS.utils'),
                                             'TTS.utils.synthesizer': synthesizer})

    def _patches(self, installed):
        return (mock.patch.object(coqui_backend, 'coqui_installed', return_value=installed),
                mock.patch('wama.common.utils.torchaudio_compat.patch_torchaudio_soundfile'),
                mock.patch.object(coqui_backend, '_device', return_value='cpu'))

    def test_an_installed_model_is_read_by_its_folder_like_the_library_does(self):
        built = []
        installed, torchaudio, device = self._patches(True)
        with self._fake_tts(built), installed, torchaudio, device:
            self.assertTrue(coqui_backend.CoquiBackend().load('coqui-xtts'))
        self.assertEqual(('TTS', '', {'progress_bar': False}), built[0],
                         'no model NAME: the manager never downloads nor re-reads the remote config')
        kind, kwargs = built[1]
        self.assertEqual('Synthesizer', kind)
        self.assertEqual(str(coqui_backend.coqui_model_dir('coqui-xtts')), kwargs['model_dir'])
        self.assertEqual((None, None, False),
                         (kwargs['tts_checkpoint'], kwargs['tts_config_path'], kwargs['use_cuda']))

    def test_an_absent_model_never_reaches_the_library_and_says_the_route(self):
        built = []
        installed, torchaudio, device = self._patches(False)
        with self._fake_tts(built), installed, torchaudio, device:
            with self.assertRaisesRegex(RuntimeError, 'model manager.*coqui-xtts'):
                coqui_backend.CoquiBackend().load('coqui-xtts')
        self.assertEqual([], built)


class DocTRReadsItsFilesTest(SimpleTestCase):

    def _fake_doctr(self, calls):
        models = types.ModuleType('doctr.models')
        models.ocr_predictor = lambda **k: calls.append(('ocr', k))
        models.page_orientation_predictor = lambda **k: calls.append(('orientation', k))
        io = types.ModuleType('doctr.io')
        io.DocumentFile = mock.Mock()
        return mock.patch.dict(sys.modules, {'doctr': types.ModuleType('doctr'),
                                             'doctr.models': models, 'doctr.io': io})

    def test_an_absent_pipeline_never_reaches_the_library_and_says_the_route(self):
        calls = []
        with self._fake_doctr(calls), \
                mock.patch.object(doctr_backend, 'doctr_installed', return_value=False):
            with self.assertRaisesRegex(RuntimeError, 'model manager.*reader:doctr'):
                doctr_backend.DocTRBackend()._predict('page.png')
        self.assertEqual([], calls)

    def test_an_absent_orientation_classifier_is_not_downloaded_and_not_remembered(self):
        """A comfort: the image goes as is — and once installed, the next call loads it. Since
        2026-11-07 the classifier is loaded by its backend (`DocTROrientationBackend`)."""
        from wama.common.backends import doctr_orientation_backend
        calls = []
        backend = doctr_orientation_backend.DocTROrientationBackend()
        with self._fake_doctr(calls), \
                mock.patch.object(doctr_orientation_backend, 'page_orientation_installed',
                                  return_value=False):
            with self.assertRaisesRegex(RuntimeError, 'model manager.*mindee/doctr'):
                backend.load()
        self.assertEqual([], calls)
        with self._fake_doctr(calls), \
                mock.patch.object(doctr_orientation_backend, 'page_orientation_installed',
                                  return_value=True):
            self.assertTrue(backend.load())
        self.assertEqual([('orientation', {'pretrained': True})], calls)


class DemucsReadsItsFolderTest(SimpleTestCase):
    """Demucs v4 (2026-11-12) : the library would fetch its checkpoints from the authors' server into
    `torch.hub` (the `$HOME`) ; the engine hands it the declared FOLDER (`LocalRepo`) and the bags
    the library ships (`demucs/remote/*.yaml`) — no network — and loads them in `weights_only`
    with the sole objects the files name (`checkpoint_globals`)."""

    def test_an_absent_model_never_reaches_the_library_and_says_the_route(self):
        with mock.patch.object(demucs_backend, 'installed', return_value=False), \
                mock.patch('demucs.repo.LocalRepo') as local:
            with self.assertRaisesRegex(RuntimeError, 'demucs:htdemucs_6s.*model manager'):
                demucs_backend.DemucsBackend().load('htdemucs_6s')
        local.assert_not_called()

    def test_an_installed_model_is_read_from_its_folder_and_the_shipped_bags(self):
        import torch
        from demucs.pretrained import REMOTE_ROOT
        seen = {}

        class FakeAny:
            def __init__(self, models, bags):
                seen['models'], seen['bags'] = models, bags

            def get_model(self, name):
                seen['name'] = name
                seen['safe'] = set(map(str, torch.serialization.get_safe_globals()))
                return mock.Mock()

        with mock.patch.object(demucs_backend, 'installed', return_value=True), \
                mock.patch('demucs.repo.LocalRepo', side_effect=lambda root: ('local', root)), \
                mock.patch('demucs.repo.BagOnlyRepo', side_effect=lambda root, repo: ('bags', root)), \
                mock.patch('demucs.repo.AnyModelRepo', FakeAny):
            self.assertTrue(demucs_backend.DemucsBackend().load('htdemucs_ft'))
        self.assertEqual(('local', demucs_backend.model_folder()), seen['models'])
        self.assertEqual(('bags', REMOTE_ROOT), seen['bags'], 'the bags the library ships')
        self.assertEqual('htdemucs_ft', seen['name'])
        self.assertTrue(any('HTDemucs' in g for g in seen['safe']), 'loaded with its allowed objects')

    def test_the_allowed_objects_are_only_those_the_checkpoints_name(self):
        """Relevé le 2026-11-12 (`get_unsafe_globals_in_checkpoint` sur les cinq fichiers) :
        HTDemucs, Fraction, numpy's scalar and dtypes — nothing that executes arbitrary code."""
        names = {g[1] if isinstance(g, tuple) else g.__name__
                 for g in demucs_backend.checkpoint_globals()}
        self.assertTrue({'HTDemucs', 'Fraction', 'numpy.core.multiarray.scalar', 'dtype'} <= names)
        self.assertFalse({'eval', 'exec', 'system', 'getattr'} & names)


class SamAudioReadsItsFolderTest(SimpleTestCase):
    """SAM Audio (2026-11-13) : read from the declared folder of its size, its published config
    stripped of the three pieces a text query does not use (the visual ranker, the text rankers
    that fetch `facebook/sam-audio-judge`, the span predictor that fetches `pe-a-frame-large`) ; a
    song is separated by overlapping CHUNKS (60 s did not fit), stitched by a crossfade."""

    def test_an_absent_model_never_reaches_the_library_and_says_the_route(self):
        with mock.patch.object(sam_audio_backend, 'installed', return_value=False), \
                mock.patch.object(sam_audio_backend.SamAudioBackend, 'import_vendored') as imp:
            with self.assertRaisesRegex(RuntimeError, 'facebook/sam-audio-small.*model manager'):
                sam_audio_backend.SamAudioBackend().load('facebook/sam-audio-small')
        imp.assert_not_called()

    def test_an_installed_model_is_read_from_its_folder_without_the_unused_pieces(self):
        seen = {}
        fake = types.SimpleNamespace(
            SAMAudio=types.SimpleNamespace(from_pretrained=lambda folder, **kw: seen.update(
                folder=folder, kwargs=kw) or mock.MagicMock()),
            SAMAudioProcessor=types.SimpleNamespace(from_pretrained=lambda folder: mock.Mock()))
        with mock.patch.object(sam_audio_backend, 'installed', return_value=True), \
                mock.patch.object(sam_audio_backend.SamAudioBackend, 'import_vendored',
                                  return_value=fake):
            self.assertTrue(sam_audio_backend.SamAudioBackend().load('facebook/sam-audio-small'))
        self.assertEqual(str(sam_audio_backend.model_folder() / 'sam-audio-small'), seen['folder'])
        self.assertEqual({'visual_ranker': None, 'text_ranker': None, 'span_predictor': None},
                         seen['kwargs'])

    def test_a_song_is_cut_into_overlapping_chunks_and_stitched_back_seamlessly(self):
        import numpy as np
        rate = 10
        bounds = sam_audio_backend.chunk_bounds(450, rate)          # 45 s at 10 Hz
        self.assertEqual([(0, 200), (190, 390), (380, 450)], bounds, 'chunks of 20 s, 1 s overlap')
        self.assertEqual([(0, 120)], sam_audio_backend.chunk_bounds(120, rate), 'a short clip : one')
        signal = np.sin(np.arange(450) / 7.0).astype(np.float32)
        pieces = [signal[s:e] for s, e in bounds]
        np.testing.assert_allclose(signal, sam_audio_backend.stitch(pieces, bounds, 450, rate),
                                   atol=1e-6, err_msg='the same signal in each chunk : no seam')

    def test_each_stem_keeps_the_channels_of_its_source(self):
        """2026-12-14 (Fabien : « on ne transforme pas un fichier stéréo en fichier mono ») : the
        model works in mono and the source was mixed down, so every stem came out mono. Each
        channel is now separated on its own (`audio_decode.per_channel`) and each stem rebuilt
        with the source's channels, in their order, under the source's name."""
        import os
        import tempfile

        import numpy as np
        import soundfile as sf

        handed = []

        def one(self, audio_path, output_dir, name, requested, progress_callback=None, kept=None):
            # `kept` (2026-12-21) : la coupe de la card en pointages, passée à chaque canal.
            data, rate = sf.read(audio_path, dtype='float32', always_2d=True)
            handed.append(data.shape[1])
            written = {}
            for factor, source in zip((0.5, 0.25), requested):
                path = os.path.join(output_dir, f'{name}_{source}.wav')
                sf.write(path, data * factor, rate, subtype='PCM_16')
                written[source] = path
            return written

        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(sam_audio_backend.SamAudioBackend, 'load', return_value=True), \
                mock.patch.object(sam_audio_backend.SamAudioBackend, '_separate_one', one):
            rate, t = 48000, np.arange(48000) / 48000
            left, right = 0.4 * np.sin(2 * np.pi * 440 * t), 0.4 * np.sin(2 * np.pi * 1320 * t)
            song = os.path.join(folder, 'song.wav')
            sf.write(song, np.stack([left, right], axis=1).astype('float32'), rate)
            out = os.path.join(folder, 'stems')
            os.makedirs(out)
            written = sam_audio_backend.SamAudioBackend().separate_sources(
                'facebook/sam-audio-small', song, out, stems=['vocals', 'drums'])
            self.assertEqual([1, 1], handed, 'one channel at a time')
            self.assertEqual({'vocals': os.path.join(out, 'song_vocals.wav'),
                              'drums': os.path.join(out, 'song_drums.wav')}, written)
            self.assertEqual(sorted(['song_vocals.wav', 'song_drums.wav']), sorted(os.listdir(out)),
                             'the working folder is removed')
            for source, factor in (('vocals', 0.5), ('drums', 0.25)):
                got, got_rate = sf.read(written[source], dtype='float32', always_2d=True)
                self.assertEqual((2, rate), (got.shape[1], got_rate))
                for index, wave in enumerate((left, right)):
                    self.assertGreater(np.corrcoef(got[:, index], factor * wave)[0, 1], 0.999,
                                       f'{source}, channel {index} is ITS channel')
            handed.clear()
            mono = os.path.join(folder, 'mono.wav')
            sf.write(mono, left.astype('float32'), rate)
            sam_audio_backend.SamAudioBackend().separate_sources(
                'facebook/sam-audio-small', mono, out, stems=['vocals'])
            self.assertEqual([1], handed, 'a mono source is read as it is')


class KokoroReadsItsVoicesTest(SimpleTestCase):
    """A voice reaches `KPipeline` as the `.pt` FILE of the installed snapshot, never as a name:
    `load_single_voice` downloads a name (`hf_hub_download`, no `cache_dir`) into the shared cache."""

    def setUp(self):
        from wama.common.backends import kokoro_backend
        self.kokoro = kokoro_backend
        kokoro_backend.local_voice.cache_clear()
        self.addCleanup(kokoro_backend.local_voice.cache_clear)

    def _snapshot(self, root):
        return mock.patch('wama.common.utils.hf_weights.poids_locaux', return_value=str(root))

    def test_a_voice_is_the_file_of_the_family_snapshot(self):
        with tempfile.TemporaryDirectory() as root, self._snapshot(root) as weights:
            path = self.kokoro.local_voice('ff_siwis')
        self.assertEqual(str(Path(root) / 'voices' / 'ff_siwis.pt'), path)
        (repo, folder), kwargs = weights.call_args
        self.assertEqual((self.kokoro.REPO_ID, self.kokoro.speech_dir('kokoro')), (repo, folder),
                         'the family folder, lever B — never the shared cache')
        self.assertEqual(['voices/ff_siwis.pt'], kwargs['patterns'])

    def test_the_engine_hands_the_pipeline_a_file_not_a_name(self):
        voices = []

        class FakePipeline:
            g2p = None

            def __call__(self, text, voice=None, speed=1.0):
                voices.append(voice)
                return iter([(None, None, [0.0, 0.1])])

        backend = self.kokoro.KokoroBackend()
        with tempfile.TemporaryDirectory() as root, self._snapshot(root), \
                mock.patch.object(backend, '_get_pipeline', return_value=FakePipeline()), \
                mock.patch.object(self.kokoro, 'say_lexicon_through'), \
                mock.patch.object(self.kokoro, 'write_wav_int16', return_value='out.wav'):
            backend.process('Bonjour', language='fr')
        self.assertEqual(1, len(voices))
        self.assertTrue(voices[0].endswith('.pt'), f'a NAME is downloaded by the library: {voices[0]}')
        self.assertTrue(voices[0].startswith(root))

    def test_every_kokoro_pipeline_is_built_and_fed_by_the_engine_bricks(self):
        """By AST over `wama/`: `kokoro` is imported by the engine alone (`local_pipeline` is the
        ONE constructor), and every `voice=` given where a pipeline is obtained goes through
        `local_voice`. A new consumer that passes a name turns this red."""
        base = Path(settings.BASE_DIR) / 'wama'
        importers, unfed = set(), []
        for path in base.rglob('*.py'):
            if 'tests' in path.parts or 'migrations' in path.parts:
                continue
            source = path.read_text(encoding='utf-8')
            if 'kokoro' not in source:
                continue
            tree = ast.parse(source)
            rel = path.relative_to(base).as_posix()
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module == 'kokoro':
                    importers.add(rel)
            if 'local_pipeline(' not in source and '_get_pipeline(' not in source:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                for kw in node.keywords:
                    if kw.arg == 'voice' and not (isinstance(kw.value, ast.Call)
                                                  and getattr(kw.value.func, 'id', '') == 'local_voice'):
                        unfed.append(f'{rel}:{node.lineno}')
        self.assertEqual({'common/backends/kokoro_backend.py'}, importers)
        self.assertEqual([], unfed, 'a voice given by NAME is downloaded outside the route')
