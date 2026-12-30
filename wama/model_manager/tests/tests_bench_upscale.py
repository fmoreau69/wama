"""The upscale bench BY CONSTRUCTION (2026-10-14) : each sharp image is reduced by the model's own
factor, enlarged by the model, and compared to the ORIGINAL (LPIPS, lower is better). The measure
is recorded as an internal scale per factor, the speed goes to the common ETA loop. The backend
and the metric are FAKES here : the test judges the protocol, not a GPU."""
import json
import os
import shutil
import tempfile
from unittest import mock

import numpy as np
from django.test import TestCase


class _ResizeUpscaler:
    """Stands for the catalogue-resolved backend : enlarges by `factor` with a bicubic resize."""
    factor = 4

    def __init__(self, model_name, tile_size=0):
        self.model_name = model_name

    def upscale_image(self, image, blend_factor=0.0):
        import cv2
        h, w = image.shape[:2]
        return cv2.resize(image, (w * self.factor, h * self.factor), interpolation=cv2.INTER_CUBIC)

    def close(self):
        pass


class _MeanAbsMetric:
    """Stands for the metric backend (`quality-metric` contract) : a distance, lower is better."""
    direction = 'lower'

    def score(self, image, reference):
        return float(np.abs(image.astype(np.float64) - reference.astype(np.float64)).mean())


class UpscaleBenchTest(TestCase):

    def setUp(self):
        import cv2
        from wama.model_manager.models import AIModel
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        images = os.path.join(self.folder, 'images')
        os.makedirs(images)
        rng = np.random.default_rng(0)
        for name in ('b.png', 'a.png', 'notes.txt'):
            if name.endswith('.png'):
                cv2.imwrite(os.path.join(images, name),
                            rng.integers(0, 255, (50, 66, 3), dtype=np.uint8))
            else:
                open(os.path.join(images, name), 'w').close()
        self.sample = os.path.join(self.folder, 'reference.json')
        with open(self.sample, 'w', encoding='utf-8') as f:
            json.dump({'name': 'tiny_v1', 'format': 'image_folder', 'images': 'images'}, f)
        self.model = AIModel.objects.create(
            model_key='enhancer:fake4', name='fake4', model_type='upscaling', source='enhancer',
            is_available=True, is_downloaded=True, capabilities={'task': 'upscale', 'scale': 4})

    def _run(self, upscaler=_ResizeUpscaler, **options):
        from wama.model_manager.services import bench
        with mock.patch('wama.common.backends.manager.backend_for_key', return_value=upscaler), \
                mock.patch.object(bench, '_quality_metric', return_value=_MeanAbsMetric()), \
                mock.patch('wama.common.services.resource_governor.gpu_safe_mode',
                           return_value=False):
            return bench.run_bench('upscale', self.sample, **options)[0]

    def test_the_reference_lists_its_images_in_a_reproducible_order(self):
        from wama.model_manager.services.bench import read_image_reference
        self.assertEqual(['a.png', 'b.png'], read_image_reference(self.sample)['entries'],
                         'sorted, and only images')

    def test_the_measure_is_recorded_on_a_scale_named_by_the_factor(self):
        from wama.common.models import ResultEvaluation
        result = self._run(record=True)
        self.assertIsNone(result['error'])
        self.assertEqual(4, result['scale'])
        row = ResultEvaluation.objects.get(model_key='enhancer:fake4')
        self.assertEqual(('lpips', 'lower', 'bicubic_x4_v1'),
                         (row.metric, row.direction, row.protocol))
        self.assertEqual(2, row.detail['reference_length'])
        self.assertAlmostEqual(result['lpips'], row.value, places=4)

    def test_without_record_nothing_is_written(self):
        from wama.common.models import ResultEvaluation
        self._run()
        self.assertFalse(ResultEvaluation.objects.exists())

    def test_the_speed_goes_to_the_common_eta_loop_per_input_megapixel(self):
        from wama.model_manager.services.eta_estimator import learned_speed
        self._run()
        unit, _seconds, samples = learned_speed('enhancer:fake4')
        self.assertEqual(('megapixel', 1), (unit, samples))

    def test_an_output_of_the_wrong_size_is_an_error_not_a_score(self):
        class Twice(_ResizeUpscaler):
            factor = 2
        self.assertIn('au lieu de', self._run(upscaler=Twice)['error'])

    def test_a_model_without_a_factor_is_refused(self):
        self.model.capabilities = {'task': 'upscale'}
        self.model.save(update_fields=['capabilities'])
        self.assertIn('scale', self._run()['error'])

    def test_a_denoiser_is_measured_on_the_same_known_noise_whatever_the_model(self):
        """2026-12-04: what separates the denoisers the selector draws by their task. One that
        returns its input scores the noise itself; one that restores scores less."""
        from wama.common.models import ResultEvaluation
        from wama.model_manager.services import bench
        received = []

        class Untouched(_ResizeUpscaler):
            def upscale_image(self, image, blend_factor=0.0):
                received.append(image.copy())
                return image

        class Blurred(Untouched):
            def upscale_image(self, image, blend_factor=0.0):
                import cv2
                return cv2.blur(image, (5, 5))

        flat = np.full((50, 66, 3), 128, dtype=np.uint8)
        import cv2
        for name in ('a.png', 'b.png'):
            cv2.imwrite(os.path.join(self.folder, 'images', name), flat)
        self.model.capabilities = {'task': 'denoise', 'scale': 1}
        self.model.save(update_fields=['capabilities'])

        def run(upscaler, **options):
            with mock.patch('wama.common.backends.manager.backend_for_key', return_value=upscaler), \
                    mock.patch.object(bench, '_quality_metric', return_value=_MeanAbsMetric()), \
                    mock.patch('wama.common.services.resource_governor.gpu_safe_mode',
                               return_value=False):
                return bench.run_bench('denoise', self.sample, **options)[0]

        noise, restored = run(Untouched, record=True), run(Blurred)
        self.assertIsNone(noise['error'])
        self.assertGreater(noise['lpips'], 2 * restored['lpips'])
        row = ResultEvaluation.objects.get(object_type=bench.DENOISE_OBJECT)
        self.assertEqual('gaussian25_v1', row.protocol)
        first, again = received[1], received[:]        # the warm-up is the first image too
        run(Untouched)
        np.testing.assert_array_equal(first, received[len(again) + 1])

    def test_a_sample_is_another_population_than_the_whole_set(self):
        from wama.common.models import ResultEvaluation
        self._run(record=True)
        whole = ResultEvaluation.objects.get().reference_sha256
        self._run(record=True, limit=1)
        self.assertNotEqual(whole, ResultEvaluation.objects.get().reference_sha256)


def _car(length=4.0, seed=0):
    """Points on a car-like shape (a body, a cabin set back): no symmetry front to back, height along Z."""
    rng, points = np.random.default_rng(seed), []
    for size, centre in (((length, 1.8, .8), (0, 0, .4)), ((length / 2, 1.5, .7), (length / 6, 0, 1.15))):
        face = rng.uniform(-.5, .5, (60000, 3))
        axis = rng.integers(0, 3, 60000)
        face[np.arange(60000), axis] = rng.choice((-.5, .5), 60000)
        points.append(face * size + centre)
    return np.concatenate(points)


class ObjectShapeBenchTest(TestCase):
    """2026-12-30: a known object is photographed, the model makes it again, what is SEEN of both is compared."""

    @staticmethod
    def _turned(points, degrees, scale=1.0):
        cos, sin = np.cos(np.radians(degrees)), np.sin(np.radians(degrees))
        return points @ np.array([[cos, -sin, 0], [sin, cos, 0], [0, 0, 1]]).T * scale + 3

    def test_size_and_orientation_are_not_errors_proportions_are(self):
        from wama.model_manager.services.object_bench import surface_gap
        truth = _car()
        for degrees in (0, 35, 180):
            with self.subTest(turned=degrees):
                gap = surface_gap(self._turned(_car(seed=1), degrees, 0.2), truth, 35)
                self.assertLess(gap['far'] / gap['points'], 0.02)
        flattened = surface_gap(_car(length=3.0, seed=1), truth, 35)
        self.assertGreater(flattened['far'] / flattened['points'], 0.3)

    def test_the_note_keeps_each_photo_and_the_model_plays_with_its_own_settings(self):
        import json

        from wama.common.models import ResultEvaluation
        from wama.model_manager.models import AIModel
        from wama.model_manager.services import bench, object_bench
        row = AIModel.objects.create(model_key='huggingface:object-x', name='x', model_type='vision', source='huggingface',
                                     is_downloaded=True, capabilities={'task': 'image-to-3d'})
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        entries = []
        for name in ('a', 'b'):
            for kind in ('png', 'glb'):
                open(os.path.join(folder, f'{name}.{kind}'), 'wb').close()
            np.save(os.path.join(folder, f'{name}.npy'), _car())
            entries.append({'image': f'{name}.png', 'object': f'{name}.glb', 'surface': f'{name}.npy', 'azimuth': 35})
        sample = os.path.join(folder, 'reference.json')
        with open(sample, 'w', encoding='utf-8') as handle:
            json.dump({'name': 'objects_x', 'entries': entries}, handle)
        made, played, placed = iter((self._turned(_car(seed=1), 35, 0.2), _car(length=3.0, seed=1))), [], []

        def photographed(path, to, matrix):
            """The bad object shows darker: only the pictures tell the two apart here."""
            placed.append((os.path.basename(path), np.asarray(matrix)))
            np.save(to, np.full((8, 4, 4, 3), 90 if len(placed) == 3 else 200, np.uint8))
        engine = mock.MagicMock()
        with mock.patch('wama.common.backends.manager.backend_instance_for_key', return_value=engine), \
                mock.patch('wama.common.backends.manager.run_contract', side_effect=lambda _b, **given: played.append(given)), \
                mock.patch('wama.common.utils.object3d.outer_surface', side_effect=lambda _o, to: np.save(to, next(made))), \
                mock.patch('wama.common.utils.object3d.outer_views', side_effect=photographed), \
                mock.patch.object(bench, '_quality_metric', return_value=_MeanAbsMetric()), \
                mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=False):
            measured = bench.run_bench('image-to-3d', sample, record=True)[0]
        self.assertIsNone(measured['error'])
        self.assertNotIn('resolution', played[0])
        note = ResultEvaluation.objects.get(object_type=object_bench.OBJECT_SHAPE_OBJECT)
        self.assertEqual((row.pk, 'lower'), (note.object_id, note.direction))
        self.assertEqual({'a.png', 'b.png'}, set(note.detail['per_item']))
        self.assertEqual(('lpips', 0), (note.metric, note.detail['per_item']['a.png'][0]))
        self.assertGreater(note.detail['per_item']['b.png'][0], 0)
        self.assertEqual(['object.glb', 'a.glb', 'object.glb', 'b.glb'], [name for name, _matrix in placed])
        # The object came back five times smaller and turned: its pictures are taken once it stands like the true one.
        found, truth = (matrix for _name, matrix in placed[:2])
        same = truth[0, 0] * 5 * np.array([[np.cos(np.radians(35)), np.sin(np.radians(35))], [-np.sin(np.radians(35)), np.cos(np.radians(35))]])
        self.assertLess(np.abs(found[:2, :2] - same).max(), 0.03 * found[2, 2])
        engine.unload.assert_called_once()


def _lpips_row():
    """The catalogue row of the instrument, as the discovery writes it (`quality-metric`, engine
    `lpips`) : the common gate resolves the backend from it."""
    from wama.model_manager.models import AIModel
    from wama.model_manager.services.bench import LPIPS_KEY
    return AIModel.objects.create(model_key=LPIPS_KEY, name='lpips', model_type='vision',
                                  source='pytorch_download', is_downloaded=True,
                                  capabilities={'task': 'quality-metric'},
                                  composition={'runtime': {'engine': 'lpips'}})


class LpipsIsInstalledByTheRouteTest(TestCase):
    """2026-10-18 : LPIPS's AlexNet was pulled by `torch.hub` at the first bench, beside the
    installer. It has a catalogue row (`quality-metric`) the route installs ; the bench installs it
    and WAITS (a command), then loads the installed file."""

    def test_the_declared_file_passes_the_lock_of_the_files_driver(self):
        from wama.model_manager.services.bench import LPIPS_FILES, lpips_folder
        from wama.model_manager.services.model_installer import declared_files_error
        self.assertIsNone(declared_files_error(
            {'kind': 'files', 'files': LPIPS_FILES, 'target_dir': str(lpips_folder())}))
        self.assertEqual('pytorch_download', LPIPS_FILES[0]['origin']['source'])

    def test_the_row_is_a_quality_metric_no_app_selection_draws(self):
        from wama.model_manager.services.bench import LPIPS_KEY
        from wama.model_manager.services.model_registry import ModelRegistry
        registry = object.__new__(ModelRegistry)
        registry._models, registry.discovery_errors = {}, []
        registry._discover_quality_metric_models()
        self.assertEqual([], registry.discovery_errors)
        self.assertEqual('quality-metric', registry._models[LPIPS_KEY].capabilities['task'])

    def test_a_missing_backbone_is_installed_by_the_route_and_awaited(self):
        """Still missing after the wait, the backend's `load` says so (one message, one place)."""
        from pathlib import Path
        from wama.model_manager.services import bench
        _lpips_row()
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        with mock.patch.object(bench, 'lpips_folder', return_value=folder), \
                mock.patch('wama.common.utils.model_readiness.install_and_wait',
                           return_value=False) as install, \
                mock.patch('torch.hub.load_state_dict_from_url') as hub:
            with self.assertRaisesMessage(RuntimeError, 'pull_model pytorch_download:lpips-alexnet'):
                bench._quality_metric()
        self.assertEqual(bench.LPIPS_KEY, install.call_args.args[0])
        hub.assert_not_called()


class LpipsThroughTheCommonContractTest(TestCase):
    """2026-11-07 : the bench loaded LPIPS itself (`lpips_metric`, a module dict per device, on the
    GPU), outside the launch gate, the governor's envelope and the common unloading (`loaded_by`).
    It is now the backend of the `quality-metric` contract, reached through the common gate."""

    def setUp(self):
        self.key = _lpips_row().model_key

    def test_the_line_resolves_its_backend_of_the_contract(self):
        from wama.common.backends.lpips_backend import LPIPSBackend
        from wama.common.backends.manager import _work_method, backend_for_key
        self.assertIs(LPIPSBackend, backend_for_key(self.key))
        self.assertEqual('score', _work_method(LPIPSBackend))
        self.assertIn(LPIPSBackend.direction, ('lower', 'higher'))

    def test_the_bench_gets_its_metric_from_the_common_gate(self):
        from pathlib import Path
        from wama.common.backends.lpips_backend import LPIPSBackend
        from wama.model_manager.services import bench
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        (folder / bench.LPIPS_WEIGHTS).write_bytes(b'')
        with mock.patch.object(bench, 'lpips_folder', return_value=folder), \
                mock.patch.object(LPIPSBackend, 'load', return_value=True) as load:
            first, second = bench._quality_metric(), bench._quality_metric()
        self.assertIsInstance(first, LPIPSBackend)
        self.assertIs(first, second, 'kept loaded by the common cache')
        load.assert_called_with(self.key)

    def test_the_manifest_requires_the_libraries_of_its_backend(self):
        from wama.common.manifests.builtin.model import _requires_librairies
        body = {'composition': {'runtime': {'engine': 'lpips'}},
                'capabilities': {'task': 'quality-metric'}}
        self.assertEqual(['lpips', 'torch'],
                         [r['key'] for r in _requires_librairies(body, self.key)])

    def test_the_discovery_retracts_the_loader_it_used_to_name(self):
        from wama.model_manager.services.model_registry import ModelRegistry
        from wama.model_manager.services.model_sync import merged_composition
        registry = object.__new__(ModelRegistry)
        registry._models, registry.discovery_errors = {}, []
        registry._discover_quality_metric_models()
        prior = {'runtime': {'engine': 'lpips', 'loaded_by': 'wama.model_manager.services.bench'}}
        self.assertEqual({'runtime': {'engine': 'lpips'}},
                         merged_composition(prior, registry._models[self.key].composition))

    def test_the_literal_list_is_the_key_the_bench_names(self):
        from wama.common.backends.lpips_backend import LPIPSBackend
        from wama.common.utils.model_keys import backend_model_id
        self.assertEqual({backend_model_id(self.key): {'model_key': self.key}},
                         LPIPSBackend.SUPPORTED_MODELS)


FAKE_METRIC = '''
import numpy as np
from .quality_metric_base import QualityMetricBackend


class FakeMetric(QualityMetricBackend):
    direction = __DIRECTION__

    def load(self, model=None):
        self._loaded = True
        return True

    def unload(self):
        self._loaded = False

    def score(self, image, reference):
        return float(np.abs(image.astype(np.float64) - reference.astype(np.float64)).mean())
'''


class QualityMetricSmokeTest(TestCase):
    """The contract's trial (`backend_proposals.SMOKES`) : a metric proposed by the `backend` role
    must rate an intact image better than a noisy one, in the direction it declares."""

    def _smoke(self, direction):
        from wama.common.services.backend_proposals import SMOKES
        return SMOKES['QualityMetricBackend'](
            FAKE_METRIC.replace('__DIRECTION__', repr(direction)), module='fake_metric_backend',
            model_key='huggingface:org/fake-metric', out_dir=None)

    def test_a_distance_declared_lower_passes(self):
        out = self._smoke('lower')
        self.assertTrue(out['ok'], out)

    def test_a_distance_declared_higher_or_undeclared_fails(self):
        self.assertIn("n'est pas mieux notée", self._smoke('higher')['error'])
        self.assertIn('hors contrat', self._smoke('')['error'])
