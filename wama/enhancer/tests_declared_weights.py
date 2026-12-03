"""
The enhancer's ONNX weights are DECLARED and installed by the route (2026-10-11).

Before, `apps.py` downloaded them at `runserver` start through `utils/model_downloader.py`
(QualityScaler GitHub « latest », then the `svjack/AI-onnx` mirror on its `main` branch) — a
second install path with no disk guard, no digest and no journal, whose primary source publishes
no file any more. The app now declares each file (path, measured size and digest, origin) and the
discovery lists every declared model, present or not: an absent one is INSTALLABLE.
"""
import importlib.util
import re
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase

from wama.enhancer.utils import model_config


class DeclaredOnnxWeightsTest(SimpleTestCase):

    def test_each_model_names_its_own_file_with_size_digest_and_origin(self):
        from wama.model_manager.services.model_installer import declared_files_error
        for model_id, cfg in model_config.ENHANCER_MODELS.items():
            with self.subTest(model=model_id):
                files = cfg['files']
                self.assertEqual([cfg['file']], [f['path'] for f in files],
                                 'the declared file is the one the engine opens')
                self.assertIsNone(declared_files_error(
                    {'kind': 'files', 'ref': f'enhancer:{model_id}', 'files': files,
                     'target_dir': str(model_config.ONNX_MODELS_DIR)}))

    def test_every_file_comes_from_the_pinned_mirror(self):
        for cfg in model_config.ENHANCER_MODELS.values():
            origin = cfg['files'][0]['origin']
            self.assertEqual(model_config.ONNX_MIRROR,
                             {k: origin[k] for k in ('source', 'repo', 'revision')})

    def test_the_anime_file_has_another_name_on_the_mirror(self):
        anime = model_config.ENHANCER_MODELS['RealESR_Animex4']['files'][0]
        self.assertEqual(('RealESR_Animex4_fp16.onnx', 'RealSRx4_Anime_fp16.onnx'),
                         (anime['path'], anime['origin']['file']))


class DiscoveryListsDeclaredModelsTest(SimpleTestCase):
    """A declared model has a catalogue row even when its file is absent — and the route can
    install it into the folder the engine reads."""

    def _discover(self, root):
        from wama.model_manager.services.model_registry import ModelRegistry
        onnx_dir = Path(root) / 'models' / 'upscaling' / 'onnx'
        paths = {**settings.MODEL_PATHS,
                 'upscaling': {**settings.MODEL_PATHS.get('upscaling', {}), 'onnx': onnx_dir}}
        with self.settings(AI_MODELS_DIR=Path(root), MODEL_PATHS=paths):
            registry = ModelRegistry()
            registry._models = {}
            registry._discover_enhancer_models()
        return registry._models, onnx_dir

    def test_an_absent_model_is_listed_installable(self):
        from wama.model_manager.models import AIModel
        from wama.model_manager.services.model_installer import spec_for_catalog_row
        with tempfile.TemporaryDirectory() as root:
            models, onnx_dir = self._discover(root)
            info = models['enhancer:BSRGANx4']
            self.assertFalse(info.is_downloaded)
            with self.settings(AI_MODELS_DIR=Path(root)):
                spec = spec_for_catalog_row(AIModel(model_key='enhancer:BSRGANx4',
                                                    extra_info=info.extra_info))
        self.assertEqual('files', spec['kind'])
        self.assertEqual(str(onnx_dir), spec['target_dir'])
        self.assertEqual(model_config.ENHANCER_MODELS['BSRGANx4']['files'], spec['files'])
        self.assertAlmostEqual(33822821 / 1024 ** 2, info.extra_info['size_mb'], places=3)

    def test_a_present_file_is_installed_and_an_undeclared_one_still_listed(self):
        with tempfile.TemporaryDirectory() as root:
            onnx_dir = Path(root) / 'models' / 'upscaling' / 'onnx'
            onnx_dir.mkdir(parents=True)
            (onnx_dir / 'BSRGANx2_fp16.onnx').write_bytes(b'x')
            (onnx_dir / 'Handmade_x4.onnx').write_bytes(b'x' * 2048)
            models, _ = self._discover(root)
        self.assertTrue(models['enhancer:BSRGANx2'].is_downloaded)
        self.assertFalse(models['enhancer:BSRGANx4'].is_downloaded)
        handmade = models['enhancer:Handmade_x4']
        self.assertTrue(handmade.is_downloaded)
        self.assertNotIn('declared_files', handmade.extra_info,
                         'a file the app does not declare has no origin to install from')
        self.assertEqual(set(f'enhancer:{m}' for m in model_config.ENHANCER_MODELS)
                         | {'enhancer:Handmade_x4'},
                         {k for k in models if k not in ('enhancer:resemble',
                                                         'enhancer:deepfilternet')})


class AudioEnginesAreInstalledByTheRouteTest(SimpleTestCase):
    """Both audio engines (2026-11-02): their files are DECLARED next to them
    (`audio_enhancer_files`), each catalogue row is measured — present or installable by the
    `files` driver — and no engine downloads anything. Both used to fetch their weights at first
    use, outside the catalogue, and both rows were written « downloaded »."""

    def _discover(self, root):
        from wama.model_manager.services.model_registry import ModelRegistry
        speech = {**settings.MODEL_PATHS.get('speech', {}),
                  'deepfilternet': Path(root) / 'models' / 'speech' / 'deepfilternet',
                  'resemble_enhance': Path(root) / 'models' / 'speech' / 'resemble-enhance'}
        with self.settings(AI_MODELS_DIR=Path(root),
                           MODEL_PATHS={**settings.MODEL_PATHS, 'speech': speech}):
            registry = ModelRegistry()
            registry._models = {}
            registry._discover_enhancer_models()
        return registry._models, speech

    def test_every_declaration_passes_the_lock(self):
        from wama.common.backends import audio_enhancer_files as aef
        from wama.model_manager.services.model_installer import declared_files_error
        for key in aef.AUDIO_ENGINE_FILES:
            with self.subTest(engine=key):
                self.assertIsNone(declared_files_error(
                    {'kind': 'files', 'ref': key, 'files': aef.engine_files(key),
                     'target_dir': str(aef.engine_folder(key))}))

    def test_an_absent_engine_is_listed_installable_by_its_declared_files(self):
        from wama.common.backends import audio_enhancer_files as aef
        from wama.model_manager.models import AIModel
        from wama.model_manager.services.model_installer import spec_for_catalog_row
        with tempfile.TemporaryDirectory() as root:
            models, speech = self._discover(root)
            with self.settings(AI_MODELS_DIR=Path(root)):
                specs = {key: spec_for_catalog_row(AIModel(model_key=key,
                                                           extra_info=models[key].extra_info))
                         for key in aef.AUDIO_ENGINE_FILES}
        for key, setting in ((aef.DEEPFILTERNET_KEY, 'deepfilternet'),
                             (aef.RESEMBLE_KEY, 'resemble_enhance')):
            with self.subTest(engine=key):
                self.assertFalse(models[key].is_downloaded, 'measured, no longer written « True »')
                self.assertEqual(('files', str(speech[setting]), aef.engine_files(key)),
                                 (specs[key]['kind'], specs[key]['target_dir'],
                                  specs[key]['files']))

    def test_counter_proof_installed_files_make_the_row_downloaded(self):
        from wama.common.backends import audio_enhancer_files as aef
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root) / 'models' / 'speech' / 'resemble-enhance'
            for f in aef.RESEMBLE_FILES:
                (folder / f['path']).parent.mkdir(parents=True, exist_ok=True)
                with open(folder / f['path'], 'wb') as out:
                    out.truncate(f['size'])
            models, _ = self._discover(root)
        self.assertTrue(models[aef.RESEMBLE_KEY].is_downloaded)
        self.assertFalse(models[aef.DEEPFILTERNET_KEY].is_downloaded)


class DeepFilterNetIsInstalledByTheRouteTest(SimpleTestCase):
    """DeepFilterNet 3 (2026-11-02): the official archive frozen at a commit, each file one of its
    members; the engine only reads its folder — `init_df("DeepFilterNet3")` used to fetch the
    archive of the `main` BRANCH at first use."""

    def test_the_declaration_names_the_official_archive(self):
        from wama.common.backends import audio_enhancer_files as aef
        self.assertEqual({('github', 'Rikorose/DeepFilterNet', aef.DEEPFILTERNET_REVISION,
                           'models/DeepFilterNet3.zip')},
                         {(f['origin']['source'], f['origin']['repo'], f['origin']['revision'],
                           f['origin']['file']) for f in aef.DEEPFILTERNET_FILES})
        self.assertEqual([f['path'] for f in aef.DEEPFILTERNET_FILES],
                         [f['origin']['member'] for f in aef.DEEPFILTERNET_FILES],
                         'each file sits where the archive puts it')

    def test_the_engine_never_downloads_and_says_the_route(self):
        import sys
        import types
        from unittest.mock import Mock
        from wama.common.backends import audio_enhancer
        init = Mock()
        with patch.object(audio_enhancer, 'engine_installed', return_value=False), \
                patch.dict(sys.modules, {'df': types.SimpleNamespace(init_df=init)}):
            with self.assertRaisesRegex(RuntimeError, 'model manager'):
                audio_enhancer.DeepFilterNetBackend().load()
        init.assert_not_called()

    def test_an_installed_engine_loads_its_folder_by_path_without_a_log_file_in_it(self):
        import sys
        import types
        from wama.common.backends import audio_enhancer
        seen = {}

        def init_df(model_base_dir, **kwargs):
            seen.update(kwargs, path=model_base_dir)
            return object(), object(), ''
        with patch.object(audio_enhancer, 'engine_installed', return_value=True), \
                patch.dict(sys.modules, {'df': types.SimpleNamespace(init_df=init_df)}):
            self.assertTrue(audio_enhancer.DeepFilterNetBackend().load())
        self.assertEqual(str(audio_enhancer.engine_model_dir(audio_enhancer.DEEPFILTERNET_KEY)),
                         seen['path'], 'a PATH: the library downloads only for a published NAME')
        self.assertIsNone(seen['log_file'])


class ResembleEnhanceIsInstalledByTheRouteTest(SimpleTestCase):
    """Resemble Enhance (2026-11-02, R208): its two files are DECLARED at a commit of its Hub
    repository, and the engine hands their folder to the library (`run_dir=`). Without it,
    `load_enhancer(None)` called `download()` — a `git clone` of the whole repository INTO the
    installed package, then `git pull` + `git lfs pull` on the BRANCH at every new process."""

    def test_the_declaration_names_the_two_files_the_library_reads_at_a_commit(self):
        from wama.common.backends import audio_enhancer_files as aef
        self.assertEqual({('huggingface', 'ResembleAI/resemble-enhance', aef.RESEMBLE_REVISION)},
                         {(f['origin']['source'], f['origin']['repo'], f['origin']['revision'])
                          for f in aef.RESEMBLE_FILES})
        self.assertEqual(['enhancer_stage2/hparams.yaml',
                          'enhancer_stage2/ds/G/default/mp_rank_00_model_states.pt'],
                         [f['path'] for f in aef.RESEMBLE_FILES])
        self.assertEqual([f['path'] for f in aef.RESEMBLE_FILES],
                         [f['origin']['file'] for f in aef.RESEMBLE_FILES],
                         'each file sits where the repository puts it')
        self.assertEqual(aef.engine_folder(aef.RESEMBLE_KEY) / 'enhancer_stage2',
                         aef.engine_model_dir(aef.RESEMBLE_KEY),
                         "the library's run_dir: hparams.yaml and ds/ live there")

    def _fake_library(self, calls):
        """`resemble_enhance.enhancer.inference` stand-in: records each call's `run_dir`, and
        records a DOWNLOAD whenever none is given — what the real `load_enhancer` does."""
        import sys
        import types
        import torch

        def run(name):
            def fn(dwav, sr, device, *args, run_dir=None, **kwargs):
                calls.append((name, 'download' if run_dir is None else run_dir))
                return torch.zeros(4), 44100
            return fn
        inference = types.ModuleType('resemble_enhance.enhancer.inference')
        inference.denoise, inference.enhance = run('denoise'), run('enhance')
        return patch.dict(sys.modules, {
            'resemble_enhance': types.ModuleType('resemble_enhance'),
            'resemble_enhance.enhancer': types.ModuleType('resemble_enhance.enhancer'),
            'resemble_enhance.enhancer.inference': inference})

    def _wav(self, root):
        import numpy as np
        import soundfile as sf
        path = Path(root) / 'in.wav'
        sf.write(str(path), np.zeros(1600, dtype='float32'), 16000)
        return path

    def test_every_mode_hands_the_installed_folder_to_the_library(self):
        from wama.common.backends import audio_enhancer
        calls = []
        with tempfile.TemporaryDirectory() as root, self._fake_library(calls), \
                patch.object(audio_enhancer, 'engine_installed', return_value=True):
            src = self._wav(root)
            for mode in ('denoise', 'enhance', 'both'):
                audio_enhancer.ResembleEnhanceBackend().enhance(
                    str(src), str(Path(root) / f'{mode}.wav'), mode=mode)
        run_dir = audio_enhancer.engine_model_dir(audio_enhancer.RESEMBLE_KEY)
        self.assertEqual([('denoise', run_dir), ('enhance', run_dir), ('enhance', run_dir)], calls)

    def test_an_absent_engine_never_reaches_the_library_and_says_the_route(self):
        from wama.common.backends import audio_enhancer
        calls = []
        with tempfile.TemporaryDirectory() as root, self._fake_library(calls), \
                patch.object(audio_enhancer, 'engine_installed', return_value=False):
            src = self._wav(root)
            with self.assertRaisesRegex(RuntimeError, 'model manager.*enhancer:resemble'):
                audio_enhancer.ResembleEnhanceBackend().enhance(str(src), str(Path(root) / 'o.wav'))
            with self.assertRaisesRegex(RuntimeError, 'model manager'):
                audio_enhancer.ResembleEnhanceBackend().load()
        self.assertEqual([], calls)


class NoParallelDownloaderTest(SimpleTestCase):
    """The startup download and its command are gone (REMOVAL_LEDGER R111)."""

    def test_the_downloader_and_its_command_are_gone(self):
        for module in ('wama.enhancer.utils.model_downloader',
                       'wama.enhancer.management.commands.download_enhancer_models'):
            with self.subTest(module=module):
                self.assertIsNone(importlib.util.find_spec(module))

    def test_nothing_calls_them_any_more(self):
        """Word-bounded: Cam Analyzer's `road_model_downloader` is another module. The `_01`
        sandboxes are regenerated copies, never the source. A VENDORED engine is third-party
        code with its own modules (ACE-Step ships a `model_downloader` of its own, 26 hits that
        kept this guard red since its clone arrived) : what a vendored engine downloads is read
        when its backend is proposed (`download_calls.functions_reaching_download`, in
        `backend_proposals.check_source`), not by a name here."""
        base = Path(settings.BASE_DIR)
        gone = re.compile(r'\b(model_downloader|download_enhancer_models|'
                          r'check_and_download_essential_models)\b')
        found = []
        for root in ('wama', 'wama_lab', 'wama_data'):
            for path in (base / root).rglob('*.py'):
                rel = path.relative_to(base).as_posix()
                if (path.name.startswith('tests') or re.search(r'/[a-z_]+_01/', rel)
                        or '/backends/vendor/' in rel):
                    continue
                text = path.read_text(encoding='utf-8', errors='replace')
                found += [f'{rel}: {m}' for m in gone.findall(text)]
        self.assertEqual([], found)
