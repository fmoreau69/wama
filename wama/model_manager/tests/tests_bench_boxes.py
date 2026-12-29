"""The TRUE-BOX bench (2026-10-10) : a published annotation is read in its native format, the
reference only points at it (relative paths — it survives the move of the datasets tree), and
each model is matched greedily at IoU 0.5 — what the dataset marks unusable is neither a miss nor
a false alarm. The detectors are loaded ONCE for the whole set."""
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings

WIDER = """0--Parade/a.jpg
2
10 10 20 20 0 0 0 0 0 0
50 50 8 8 2 0 0 1 0 0
0--Parade/empty.jpg
0
0 0 0 0 0 0 0 0 0 0
1--Handshaking/b.jpg
1
5 5 100 120 0 0 0 0 0 0
"""


class WiderReaderTest(SimpleTestCase):

    def test_the_official_text_is_read_with_its_invalid_faces_set_apart(self):
        from wama.common.utils.dataset_formats import read_wider_face
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        path = os.path.join(folder, 'gt.txt')
        with open(path, 'w') as f:
            f.write(WIDER)
        entries = read_wider_face(path)
        self.assertEqual(['0--Parade/a.jpg', '0--Parade/empty.jpg', '1--Handshaking/b.jpg'],
                         [e['path'] for e in entries])
        self.assertEqual([[10, 10, 30, 30]], entries[0]['boxes'])
        self.assertEqual([[50, 50, 58, 58]], entries[0]['ignore'], 'invalid = 1 is set apart')
        self.assertEqual(([], []), (entries[1]['boxes'], entries[1]['ignore']),
                         'an image with no face carries one line of zeros, read as nothing')


class YoloReaderTest(SimpleTestCase):
    """2026-11-26 : a dataset published in YOLO (the plates of « License Plate Recognition v11 »)
    is read as published — labels next to their images, normalised boxes turned into pixels."""

    def test_the_labels_are_read_in_pixels_by_the_size_of_their_image(self):
        from PIL import Image

        from wama.common.utils.dataset_formats import annotations_digest, read_yolo
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        for name in ('images', 'labels'):
            os.makedirs(os.path.join(root, 'valid', name))
        Image.new('RGB', (200, 100)).save(os.path.join(root, 'valid', 'images', 'a.jpg'))
        Image.new('RGB', (50, 50)).save(os.path.join(root, 'valid', 'images', 'b.png'))
        with open(os.path.join(root, 'valid', 'labels', 'a.txt'), 'w') as f:
            f.write('0 0.5 0.5 0.2 0.4\n1 0.1 0.1 0.1 0.1\n')
        with open(os.path.join(root, 'valid', 'labels', 'b.txt'), 'w') as f:
            f.write('')
        with open(os.path.join(root, 'valid', 'labels', 'orphan.txt'), 'w') as f:
            f.write('0 0.5 0.5 0.2 0.2\n')
        labels = os.path.join(root, 'valid', 'labels')
        entries = read_yolo(labels)
        self.assertEqual(['a.jpg', 'b.png'], [e['path'] for e in entries],
                         'a label without its image is not an entry')
        self.assertEqual([[80, 30, 120, 70], [10, 5, 30, 15]], entries[0]['boxes'])
        self.assertEqual([[80, 30, 120, 70]], read_yolo(labels, class_ids=[0])[0]['boxes'])
        self.assertEqual(([], []), (entries[1]['boxes'], entries[1]['ignore']))
        before = annotations_digest(labels)
        with open(os.path.join(labels, 'b.txt'), 'w') as f:
            f.write('0 0.5 0.5 0.1 0.1\n')
        self.assertNotEqual(before, annotations_digest(labels), 'an edited label changes the digest')


class MatchTest(SimpleTestCase):

    def test_greedy_matching_by_confidence_with_ignored_objects(self):
        from wama.model_manager.services.bench import match_boxes
        truth = [[0, 0, 10, 10], [100, 100, 140, 140]]
        ignore = [[200, 200, 210, 210]]
        found = [([1, 1, 10, 10], 0.9), ([0, 0, 9, 10], 0.8),      # the second is a duplicate
                 ([201, 201, 210, 210], 0.7),                        # an ignored face : no fault
                 ([300, 300, 320, 320], 0.6)]                        # a false alarm
        counts = match_boxes(found, truth, ignore)
        self.assertEqual((2, 1, 1), (counts['truth'], counts['tp'], counts['fp']),
                         'the duplicate of a found face (two scales, two models) is MERGED : '
                         'neither a second hit nor a false alarm')
        self.assertEqual({'tiny': 1, 'medium': 1}, counts['truth_buckets'])
        self.assertEqual({'tiny': 1}, counts['hit_buckets'])


class ThresholdSweepTest(SimpleTestCase):
    """2026-11-26 (`ROADMAP §17quater` 2b) : the detectors go ONCE, at the lowest step ; each
    threshold is read by the common blur rule — the floor, the per-class defaults and the cost of
    qualifying what is not blurred are measured without running the model again."""

    def _run(self, floor, sweep=True, record=False):
        from wama.common.utils import detections as dets
        from wama.model_manager.services import bench

        def detect(**kw):
            doc = dets.new_document(media='image', width=200, height=200)
            doc['conf_floor'] = floor
            dets.add(doc, 0, [d for d in (
                dets.detection(box=[0, 0, 10, 10], label='face', conf=0.9),
                dets.detection(box=[50, 50, 60, 60], label='face', conf=0.12),
                dets.detection(box=[100, 100, 110, 110], label='face', conf=0.3))
                if d['conf'] >= floor])
            calls.append(kw['detection_threshold'])
            return doc
        calls = []
        ref = {'class': 'face', 'images': '/x', 'iou': 0.5, 'name': 'faces-set', 'annotations': '/a',
               'entries': [{'path': 'a.jpg', 'boxes': [[0, 0, 10, 10], [50, 50, 60, 60]],
                            'ignore': []}]}
        detectors = mock.Mock()
        detectors.detect.side_effect = detect
        entry = mock.Mock(model_key='m', pk=1)
        with mock.patch.object(bench, 'read_boxes_reference', return_value=ref), \
                mock.patch('wama.common.services.detection_ensemble.DetectorSet',
                           return_value=detectors), \
                mock.patch.object(bench, '_bench_descriptor', return_value={}), \
                mock.patch.object(bench, 'keep_other_set'), \
                mock.patch.object(bench._SpeedClock, 'record', return_value=None), \
                mock.patch('wama.common.utils.dataset_formats.annotations_digest',
                           return_value='sha'), \
                mock.patch.object(bench._SpeedClock, 'detect',
                                  lambda self, d, path, **kw: d.detect(media_path=path, **kw)):
            return bench._bench_boxes(entry, 'ref.json', conf=0.25, sweep=sweep,
                                      record=record), calls

    def test_one_pass_at_the_lowest_step_reads_every_threshold(self):
        from wama.model_manager.services import bench
        measure, calls = self._run(floor=0.02)
        self.assertEqual([bench.SWEEP_THRESHOLDS[0]], calls, 'one pass, at the lowest step')
        sweep = measure['sweep']
        self.assertEqual((1.0, 0.6667, 3), (sweep['0.10']['recall'], sweep['0.10']['precision'],
                                            sweep['0.10']['detections']))
        self.assertEqual((0.5, 0.5, 2), (sweep['0.25']['recall'], sweep['0.25']['precision'],
                                         sweep['0.25']['detections']))
        self.assertEqual((0.5, 0.5), (measure['recall'], measure['precision']),
                         'the main measure is the row of its threshold')

    def test_the_steps_under_the_applied_floor_are_not_reported(self):
        measure, _calls = self._run(floor=0.3)        # a model that keeps its own threshold
        self.assertNotIn('0.25', measure['sweep'], 'nothing was kept under 0.3 : not measured')
        self.assertEqual('0.30', min(measure['sweep']))
        self.assertEqual(0.5, measure['recall'],
                         'the main measure under the floor is the document as it is')


class ClassMeasureFamilyTest(TestCase):
    """2026-12-23 (decision of Fabien: the Anonymizer on the COMMON cascade, the class as a family):
    a recorded detection measure ranges its items under its class — what the cascade reads
    (`model_selector._quality_ladder(family=…)`), the path of every internal measure."""

    def test_the_recorded_boxes_measure_says_its_class_as_the_family_of_its_items(self):
        from wama.common.models import ResultEvaluation
        from wama.model_manager.services.internal_quality import (
            FAMILIES_KEY, PER_ITEM_KEY, internal_scores)
        ThresholdSweepTest._run(self, floor=0.02, sweep=False, record=True)
        row = ResultEvaluation.objects.get(model_key='m')
        self.assertEqual({'faces-set': [1, 2]}, row.detail[PER_ITEM_KEY])
        self.assertEqual({'face': ['faces-set']}, row.detail[FAMILIES_KEY])
        self.assertEqual(['face'], [s['family'] for s in internal_scores(['m'], family='face')['m']],
                         'read under its class')
        self.assertEqual(['face'], [s['family'] for s in internal_scores(['m'], family='license plate')['m']],
                         'never as the whole line, nor under another class (B1, `sole_family`)')


class ScoreCalibrationTest(TestCase):
    """2026-11-27 : the calibration of a detector's scores per (model, class) — the sweeps kept
    WITHOUT a value (the model selection never reads them), pooled over every measured set and
    made monotone : local precision, « the chance that the box is right »."""

    def _sweep(self, rows):
        return {f'{t:.2f}': {'tp': tp, 'detections': n} for t, tp, n in rows}

    def test_a_kept_sweep_never_enters_the_model_selection(self):
        from types import SimpleNamespace

        from wama.model_manager.services import score_calibration as sc
        from wama.model_manager.services.internal_quality import internal_scores
        entry = SimpleNamespace(pk=7, model_key='anonymizer:yolo:x.pt')
        sc.record_sweep(entry, label='face', sweep=self._sweep([(0.1, 60, 200), (0.5, 50, 60)]),
                        reference_name='set_a', reference_sha256='a' * 64)
        self.assertEqual({}, internal_scores(['anonymizer:yolo:x.pt']),
                         'no value : nothing for the selection to rank')
        self.assertEqual([(0.3, 0.0714), (0.75, 0.8333)], sc.curve('anonymizer:yolo:x.pt', 'Face'))

    def test_the_curve_pools_the_sets_is_monotone_and_can_leave_a_set_out(self):
        from types import SimpleNamespace

        from wama.model_manager.services import score_calibration as sc
        entry = SimpleNamespace(pk=8, model_key='m')
        sc.record_sweep(entry, label='plate', sweep=self._sweep([(0.1, 30, 100), (0.3, 20, 40), (0.5, 15, 20)]),
                        reference_name='easy', reference_sha256='b' * 64)
        sc.record_sweep(entry, label='plate', sweep=self._sweep([(0.1, 10, 100), (0.3, 9, 60), (0.5, 9, 20)]),
                        reference_name='hard', reference_sha256='c' * 64)
        pooled = sc.curve('m', 'license_plate')
        self.assertEqual([0.2, 0.4, 0.75], [s for s, _ in pooled])
        values = [v for _, v in pooled]
        self.assertEqual(values, sorted(values), 'a higher score is never worth less')
        self.assertEqual([(0.2, 0.0125), (0.4, 0.0125), (0.75, 0.45)],
                         sc.curve('m', 'plate', exclude=('easy',)), 'the hard set alone, merged where it contradicts')
        self.assertEqual(0.5, sc.calibrated([(0.25, 0.5)], 0.25))
        self.assertEqual(0.3, sc.calibrated([], 0.3), 'no curve : the score as it is')


class DepthOrderTest(TestCase):
    """2026-12-01 : the ORDER in depth on the true-box reference — of two faces of one image, the
    clearly taller one is the nearer. A pair is misordered when the model does not put it in
    front ; the row keeps its images (`PER_ITEM_KEY`), so the selection reads its uncertainty."""

    def test_only_tall_and_clearly_unequal_faces_make_a_pair(self):
        from wama.model_manager.services.bench import depth_order_pairs
        boxes = [[0, 0, 60, 60], [100, 0, 130, 30], [200, 0, 244, 44], [300, 0, 310, 10]]
        self.assertEqual([(0, 1)], depth_order_pairs(boxes),
                         '60 / 44 and 44 / 30 are under the ratio ; the 10 px face is too small')

    def test_a_pair_without_depth_is_not_judged_and_a_tie_is_an_error(self):
        from wama.model_manager.services.bench import misordered
        self.assertEqual((1, 2), misordered({0: 2.0, 1: 5.0, 2: 3.0, 3: 3.0, 4: None},
                                            [(0, 1), (2, 3), (0, 4)]))

    def test_the_row_keeps_its_images_and_the_speed_goes_to_the_eta_loop(self):
        import numpy as np

        from wama.common.models import ResultEvaluation
        from wama.model_manager.services import bench
        from wama.model_manager.services.internal_quality import PER_ITEM_KEY
        ref = {'name': 'faces', 'images': '/x', 'annotations': '/x/gt.txt', 'entries': [
            {'path': 'good.jpg', 'boxes': [[0, 0, 60, 60], [100, 0, 130, 30]], 'ignore': []},
            {'path': 'bad.jpg', 'boxes': [[0, 0, 60, 60], [100, 0, 130, 30]], 'ignore': []},
            {'path': 'none.jpg', 'boxes': [[0, 0, 60, 60]], 'ignore': []}]}
        maps = {'good.jpg': (2.0, 6.0), 'bad.jpg': (6.0, 2.0)}

        class Backend:
            current = None

            def load(self):
                pass

            def unload(self):
                pass

            def process(self, frame_bgr=None):
                near, far = maps[Backend.current]
                depth = np.full((80, 200), 10.0, dtype=np.float32)
                depth[0:60, 0:60], depth[0:30, 100:130] = near, far
                return depth, None

        def read(path):
            Backend.current = os.path.basename(path)
            return np.zeros((80, 200, 3), dtype=np.uint8)

        entry = mock.Mock(model_key='huggingface:zoedepth-kitti', pk=3)
        with mock.patch.object(bench, 'read_boxes_reference', return_value=ref), \
                mock.patch('cv2.imread', side_effect=read), \
                mock.patch('wama.common.backends.manager.backend_instance_for_key',
                           return_value=Backend()), \
                mock.patch('wama.common.backends.depth_engine.clear_model_cache'), \
                mock.patch('wama.common.services.resource_governor.gpu_safe_mode',
                           return_value=False), \
                mock.patch('wama.common.utils.dataset_formats.annotations_digest',
                           return_value='d' * 64), \
                mock.patch('wama.model_manager.services.eta_estimator.record_run') as speed:
            measure = bench._bench_depth_order(entry, 'ref.json', record=True)
        self.assertEqual((0.5, 2), (measure['ordered'], measure['outputs']),
                         'an image without a judgeable pair is not sampled')
        row = ResultEvaluation.objects.get(model_key='huggingface:zoedepth-kitti')
        self.assertEqual((0.5, 'lower', bench.DEPTH_ORDER_PROTOCOL),
                         (row.value, row.direction, row.protocol))
        self.assertEqual({'good.jpg': [0, 1], 'bad.jpg': [1, 1]}, row.detail[PER_ITEM_KEY])
        self.assertEqual(('huggingface:zoedepth-kitti', 2, 'image'),
                         (speed.call_args.args[0], speed.call_args.kwargs['size'],
                          speed.call_args.kwargs['unit']))


class DepthMetricTest(TestCase):
    """2026-12-01 : the METRES against a MEASURED depth (laser, lidar) — the published layouts read
    as they are (DIODE : `.npy` in metres + validity mask ; KITTI : 16-bit PNG, value / 256 m, 0 =
    unmeasured), AbsRel and δ1 per band of TRUE distance, as rendered (metres) and median-scaled
    (shape) ; the row keeps its images, the speed goes to the ETA loop."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='wama_test_depth_')
        self.addCleanup(shutil.rmtree, self.root, True)

    def test_the_published_layouts_are_read_as_they_are(self):
        import numpy as np
        from PIL import Image

        from wama.common.utils.dataset_formats import read_depth_map, read_diode, read_kitti_depth
        scan = os.path.join(self.root, 'diode', 'outdoor', 'scene_1', 'scan_1')
        os.makedirs(scan)
        Image.new('RGB', (4, 2)).save(os.path.join(scan, 'a.png'))
        np.save(os.path.join(scan, 'a_depth.npy'), np.array([[[2.0], [0.0], [8.0], [50.0]]] * 2,
                                                            dtype=np.float32).reshape(2, 4, 1))
        np.save(os.path.join(scan, 'a_depth_mask.npy'), np.array([[1, 1, 0, 1]] * 2, dtype=np.float32))
        Image.new('RGB', (4, 2)).save(os.path.join(scan, 'orphan.png'))
        (entry,) = read_diode(os.path.join(self.root, 'diode'))
        self.assertEqual(('outdoor', os.path.join('outdoor', 'scene_1', 'scan_1', 'a.png')),
                         (entry['group'], entry['path']), 'an image without its depth is not an entry')
        depth, valid = read_depth_map(entry, os.path.join(self.root, 'diode'))
        self.assertEqual((2, 4), depth.shape)
        self.assertEqual([True, False, False, True], valid[0].tolist(),
                         'zero and the published mask are not measured')
        kitti = os.path.join(self.root, 'kitti')
        os.makedirs(os.path.join(kitti, 'image'))
        os.makedirs(os.path.join(kitti, 'groundtruth_depth'))
        # The REAL form of the names : `image` is there twice in an image's, the depth swaps the first only.
        name = '2011_09_26_drive_0002_sync_{}_0000000026_image_02.png'
        Image.new('RGB', (2, 1)).save(os.path.join(kitti, 'image', name.format('image')))
        Image.fromarray(np.array([[512, 0]], dtype=np.uint16)).save(
            os.path.join(kitti, 'groundtruth_depth', name.format('groundtruth_depth')))
        (row,) = read_kitti_depth(kitti)
        depth, valid = read_depth_map(row, kitti)
        self.assertEqual(([2.0, 0.0], [True, False]), (depth[0].tolist(), valid[0].tolist()))

    def test_a_logarithmic_depth_is_read_between_the_bounds_the_file_carries(self):
        """2026-12-03, the MoGe evaluation set (DDAD) : 0 = not measured, 65535 = infinity, the rest a
        logarithmic position between `near` and `far`."""
        import numpy as np
        from PIL import Image, PngImagePlugin

        from wama.common.utils.dataset_formats import DEPTH_READERS, read_depth_map
        folder = os.path.join(self.root, 'DDAD', 'val', '000007')
        os.makedirs(folder)
        Image.new('RGB', (5, 1)).save(os.path.join(folder, 'image.jpg'))
        bounds = PngImagePlugin.PngInfo()
        bounds.add_text('near', '2.0')
        bounds.add_text('far', '200.0')
        middle = 1 + 65533 // 2
        Image.fromarray(np.array([[0, 1, middle, 65534, 65535]], dtype=np.uint16)).save(
            os.path.join(folder, 'depth.png'), pnginfo=bounds)
        (row,) = DEPTH_READERS['monocular_geometry'](self.root)
        self.assertEqual(('DDAD', os.path.join('DDAD', 'val', '000007', 'image.jpg')),
                         (row['group'], row['path']))
        depth, valid = read_depth_map(row, self.root)
        self.assertEqual([False, True, True, True, False], valid[0].tolist())
        for got, expected in zip(depth[0][1:4].tolist(), (2.0, 20.0, 200.0)):
            self.assertAlmostEqual(expected, got, delta=0.01)

    def test_the_errors_are_summed_per_band_of_true_distance(self):
        import numpy as np

        from wama.model_manager.services.bench import _summed, depth_errors, median_scaled
        truth = np.array([[1.0, 4.0, 20.0, 100.0]], dtype=np.float32)
        valid = np.ones_like(truth, dtype=bool)
        half = truth / 2
        errors = depth_errors(half, truth, valid)
        self.assertEqual({'n': 1, 'abs_rel': 0.5, 'missed': 1}, errors['0-2'])
        self.assertEqual(4, errors['all']['n'])
        self.assertEqual({'pixels': 4, 'abs_rel': 0.5, 'delta1': 0.0}, _summed([errors])['all'])
        self.assertEqual(1.0, _summed([depth_errors(median_scaled(half, truth, valid), truth,
                                                    valid)])['all']['delta1'],
                         'a map right up to its scale has the right shape')
        missing = depth_errors(np.zeros_like(truth), truth, valid)['all']
        self.assertEqual((4, 4.0), (missing['missed'], missing['abs_rel']), 'no depth, all missed')

    def test_the_row_keeps_its_images_and_the_speed_goes_to_the_eta_loop(self):
        import numpy as np

        from wama.common.models import ResultEvaluation
        from wama.model_manager.services import bench
        from wama.model_manager.services.internal_quality import PER_ITEM_KEY
        truth = np.full((4, 4), 10.0, dtype=np.float32)
        ref = {'name': 'depth', 'format': 'diode', 'root': self.root, 'entries': [
            {'path': 'good.png', 'depth': 'good_depth.npy', 'mask': None, 'encoding': 'npy_m',
             'group': 'outdoor'},
            {'path': 'bad.png', 'depth': 'bad_depth.npy', 'mask': None, 'encoding': 'npy_m',
             'group': 'indoors'}]}
        maps = {'good.png': 10.0, 'bad.png': 30.0}

        class Backend:
            current = None

            def load(self):
                pass

            def unload(self):
                pass

            def process(self, frame_bgr=None):
                return np.full((4, 4), maps[Backend.current], dtype=np.float32), None

        def read(path):
            Backend.current = os.path.basename(path)
            return np.zeros((4, 4, 3), dtype=np.uint8)

        entry = mock.Mock(model_key='huggingface:depthpro', pk=4)
        with mock.patch.object(bench, 'read_depth_reference', return_value=ref), \
                mock.patch('cv2.imread', side_effect=read), \
                mock.patch('wama.common.utils.dataset_formats.read_depth_map',
                           return_value=(truth, np.ones_like(truth, dtype=bool))), \
                mock.patch('wama.common.backends.manager.backend_instance_for_key',
                           return_value=Backend()), \
                mock.patch('wama.common.backends.depth_engine.clear_model_cache'), \
                mock.patch('wama.common.services.resource_governor.gpu_safe_mode',
                           return_value=False), \
                mock.patch('wama.model_manager.services.eta_estimator.record_run') as speed:
            measure = bench._bench_depth_metric(entry, 'ref.json', record=True)
        self.assertEqual(0.5, measure['metres']['all']['delta1'], 'one image right, one ×3 off')
        self.assertEqual(1.0, measure['shape']['all']['delta1'], 'both right up to their scale')
        self.assertEqual({'outdoor', 'indoors'}, set(measure['groups']))
        row = ResultEvaluation.objects.get(model_key='huggingface:depthpro')
        self.assertEqual((0.5, 'lower', bench.DEPTH_METRIC_PROTOCOL),
                         (row.value, row.direction, row.protocol))
        self.assertEqual({'good.png': [0, 16], 'bad.png': [16, 16]}, row.detail[PER_ITEM_KEY])
        self.assertEqual('metric_depth', row.detail['requirement'],
                         'the measure says what it decides : a draw that requires metres reads it')
        self.assertEqual(('huggingface:depthpro', 2, 'image'),
                         (speed.call_args.args[0], speed.call_args.kwargs['size'],
                          speed.call_args.kwargs['unit']))

    def test_recording_another_set_never_erases_the_measure_the_draw_reads(self):
        """2026-12-02 : one row per model and metric — recording KITTI (driving) would have replaced
        the DIODE measure. Every bench that records a NAMED set asks first, before any loading."""
        import ast
        import inspect

        from wama.common.models import ResultEvaluation
        from wama.model_manager.services import bench
        entry = mock.Mock(model_key='huggingface:depthpro', pk=4)
        row = {'app': bench.RECALL_APP, 'object_type': bench.DEPTH_METRIC_OBJECT, 'object_id': 4,
               'metric': bench.DEPTH_METRIC_METRIC}
        ResultEvaluation.objects.create(**row, model_key=entry.model_key, value=0.5, direction='lower',
                                        protocol=bench.DEPTH_METRIC_PROTOCOL, reference_name='first_set')
        with mock.patch.object(bench, 'read_depth_reference',
                               return_value={'name': 'second_set', 'entries': []}),                 mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=False),                 mock.patch('wama.common.backends.manager.backend_instance_for_key') as backend:
            with self.assertRaisesRegex(ValueError, 'first_set'):
                bench._bench_depth_metric(entry, 'ref.json', record=True)
            backend.assert_not_called()
        self.assertEqual('first_set', ResultEvaluation.objects.get(**row).reference_name)
        bench.keep_other_set(entry, row['object_type'], row['metric'], 'first_set')
        # The twins : whatever records under the name of its reference calls the guard.
        tree = ast.parse(inspect.getsource(bench))
        recorders = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name.startswith('_bench_')
                     and "'reference_name': ref.get('name')" in ast.get_source_segment(
                         inspect.getsource(bench), f)]
        self.assertGreaterEqual(len(recorders), 4)
        for f in recorders:
            with self.subTest(bench=f.name):
                self.assertIn('keep_other_set', {getattr(c.func, 'id', '') for c in ast.walk(f)
                                                 if isinstance(c, ast.Call)})


def _scorer_or_none():
    """The published scorer of the reading bench — vendored by the route, absent from a fresh worktree."""
    try:
        from wama.model_manager.services.bench import ocr_scorer
        return ocr_scorer()
    except RuntimeError:
        return None


def _own_interrupted_passes(case, root):
    """The interrupted passes of a test live in ITS folder (`pending_passes.folder`), returned."""
    folder = Path(root) / 'passes'
    patched = mock.patch('wama.model_manager.services.pending_passes.folder', return_value=folder)
    patched.start()
    case.addCleanup(patched.stop)
    return folder


class StoppedPassAnswersTest(SimpleTestCase):
    """2026-12-26, fresh-eyes review : the journal of an interrupted pass (`pending_passes`) is only ever
    ADDED to — two passes of one model at once keep each other's answers, a cut line costs that line,
    and a file that cannot be read for a moment is not overwritten."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='wama_test_passes_')
        self.addCleanup(shutil.rmtree, self.root, True)
        self.passes = _own_interrupted_passes(self, self.root)

    def _pass(self):
        from wama.model_manager.services.pending_passes import PendingPass
        return PendingPass('p_v1', 'albert:m', 'set')

    def test_two_passes_at_once_a_cut_line_and_an_unreadable_file_lose_nothing(self):
        from wama.model_manager.services import pending_passes
        read = pending_passes._read

        def _read_again(path):
            return read(path)[1]
        one, two = self._pass(), self._pass()
        one.keep('en-fr/1', 'a', {'ok': True}, 1.0)
        two.keep('fr-en/1', 'b', {'ok': True}, 1.0)
        one.drop(['en-fr/1'])
        self.assertEqual({'fr-en/1'}, set(self._pass().items), 'the other pass still waits')
        with open(one.path, 'a', encoding='utf-8') as f:
            f.write('{"item": "fr-en/2", "ask')
        odd = 'une ligne\u2028une autre \ud83d'      # a line separator, half a character
        two.keep('fr-en/3', 'c', {'text': odd}, 1.0)
        self.assertEqual({'fr-en/1', 'fr-en/3'}, set(self._pass().items))
        self.assertEqual(odd, self._pass().items['fr-en/3']['answer']['text'])
        two.count([], failures={'fr-en': {'provider': 1}})
        with mock.patch.object(pending_passes, '_read', side_effect=OSError('busy')):
            blind = self._pass()
            blind.keep('fr-en/4', 'd', {'ok': True}, 1.0)
            blind.count(['fr-en/4'], failures={})
            self.assertEqual({'fr-en': {'provider': 1}}, _read_again(one.path))
            blind.drop(['fr-en/4'])
        self.assertEqual({'fr-en/1', 'fr-en/3'}, set(self._pass().items))
        self._pass().drop(['fr-en/1', 'fr-en/3'])
        self.assertEqual([], list(self.passes.iterdir()))

    def test_a_model_without_a_first_note_still_tells_its_outages(self):
        self._pass().count([], failures={'en-fr': {'provider': 3}})
        from wama.model_manager.services.pending_passes import waiting_failures
        self.assertEqual([('albert:m', {'en-fr': {'provider': 3}})], waiting_failures())
        self.assertEqual([], waiting_failures(['albert:other']))


class OcrTestsBenchTest(TestCase):
    """2026-12-05 : the READING of documents against the published tests of a page bench
    (fr-bench-pdf2md, olmOCR-bench layout) — the layout read as published, every page through the OCR
    contract and the text the Reader keeps, judged by the published scorer (vendored as is) ; the
    score leaves the non-empty-page test out, as the bench does ; the speed enters the ETA loop only
    with `--record`."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='wama_test_ocr_')
        self.addCleanup(shutil.rmtree, self.root, True)
        self.passes = _own_interrupted_passes(self, self.root)

    def _page(self, group, name, tests):
        folder = os.path.join(self.root, group, name)
        os.makedirs(folder)
        open(os.path.join(folder, f'{name}.pdf'), 'wb').close()
        with open(os.path.join(folder, 'metadata.json'), 'w', encoding='utf-8') as f:
            json.dump({'pdf': f'{name}.pdf', 'page': 0, 'original_doc_path': 'x.pdf'}, f)
        with open(os.path.join(folder, 'tests.jsonl'), 'w', encoding='utf-8') as f:
            for k, test in enumerate(tests):
                f.write(json.dumps({'pdf': f'{name}.pdf', 'page': 0, 'id': f'{name}-{k}', **test}) + '\n')

    def test_the_published_layout_is_read_page_by_page(self):
        from wama.common.utils.dataset_formats import OCR_READERS
        self._page('handwritten_text', 'note_1', [{'type': 'present', 'text': 'Bonjour'}])
        os.makedirs(os.path.join(self.root, 'forms', 'no_tests'))     # a folder without its tests
        (entry,) = OCR_READERS['olmocr_tests'](self.root)
        self.assertEqual(('handwritten_text', os.path.join('handwritten_text', 'note_1', 'note_1.pdf')),
                         (entry['group'], entry['path']))
        self.assertEqual(('note_1.pdf', 'Bonjour'), (entry['tests'][0]['pdf_name'], entry['tests'][0]['text']),
                         'a test line carries the fields of its page, as the published scorer receives it')

    def test_a_reference_keeps_only_the_groups_it_names(self):
        from wama.model_manager.services.bench import read_ocr_reference
        self._page('handwritten_text', 'a', [{'type': 'present', 'text': 'x'}])
        self._page('charts', 'b', [{'type': 'present', 'text': 'y'}])
        reference = os.path.join(self.root, 'reference.json')
        with open(reference, 'w', encoding='utf-8') as f:
            json.dump({'name': 'hw', 'format': 'olmocr_tests', 'root': '.', 'groups': ['handwritten_text']}, f)
        self.assertEqual(['handwritten_text'], [e['group'] for e in read_ocr_reference(reference)['entries']])

    def test_the_families_of_a_reference_name_the_pages_of_each_page_type(self):
        """2026-12-06 : the type of a page chooses its reader — the reference says which of its
        published groups measure which type (`families`, data of the set, never code)."""
        from wama.model_manager.services.bench import page_families
        entries = [{'group': 'handwritten_text', 'path': 'h1'}, {'group': 'handwritten_small', 'path': 'h2'},
                   {'group': 'charts', 'path': 'c1'}, {'group': 'forms', 'path': 'f1'}]
        ref = {'families': {'handwritten': ['handwritten_text', 'handwritten_small'],
                            'chart': ['charts'], 'table': ['long_table']}}
        self.assertEqual({'handwritten': ['h1', 'h2'], 'chart': ['c1']}, page_families(ref, entries),
                         'a family with no measured page is not written')
        self.assertEqual({}, page_families({}, entries))

    def test_a_text_the_scorer_cannot_read_fails_its_tests_and_never_the_run(self):
        """A model that writes bytes the published scorer refuses (`html_to_markdown` : « binary data
        detected ») fails that page's tests ; the other pages keep their score (vécu le 2026-12-06)."""
        from types import SimpleNamespace

        from wama.model_manager.services.bench import score_page

        class Test:
            def __init__(self, **row):
                self.id = row.get('id', 'baseline')

            def run(self, text):
                if '\x00' in text:
                    raise ValueError('Invalid input: binary data detected')
                return ('lu' in text, '')
        scorer = SimpleNamespace(load_single_test=lambda row: Test(**row), BaselineTest=Test)
        tests = [{'pdf': 'p.pdf', 'page': 0, 'id': 'p-0'}]
        self.assertEqual([True, True], [ok for _t, ok in score_page(scorer, tests, 'texte lu')])
        self.assertEqual([False, False], [ok for _t, ok in score_page(scorer, tests, 'lu \x00\x01')])

    def test_the_published_scorer_judges_the_text_the_reader_keeps(self):
        scorer = _scorer_or_none()
        if scorer is None:
            self.skipTest('benchpdf2md is not installed (manage.py install_library benchpdf2md)')
        from wama.common.models import ResultEvaluation
        from wama.model_manager.services import bench
        from wama.model_manager.services.internal_quality import PER_ITEM_KEY
        self._page('handwritten_text', 'good', [
            {'type': 'present', 'text': 'Le Président', 'category': 'handwritten'},
            {'type': 'absent', 'text': 'Page 3', 'category': 'handwritten'}])
        self._page('forms', 'bad', [{'type': 'present', 'text': 'Nom : Dupont', 'category': 'forms'}])
        # A TABLE test : the published scorer imports a second vendored library at run time
        # (`vlmparse`, Markdown tables → HTML) — missed on 2026-12-05 by a test without one.
        self._page('long_table', 'grid', [{'type': 'table', 'cell': '12', 'up': 'Âge',
                                           'category': 'long_table'}])
        reference = os.path.join(self.root, 'reference.json')
        with open(reference, 'w', encoding='utf-8') as f:
            json.dump({'name': 'ocr_set', 'format': 'olmocr_tests', 'root': '.',
                       'families': {'table': ['long_table']}}, f)
        # olmOCR's JSON : the text kept is its `natural_text` (`ocr_markup.read_text`, as the Reader).
        outputs = {'good.pdf': json.dumps({'natural_text': '# Le Président\n\nest venu.'}),
                   'grid.pdf': '| Âge | Nom |\n|---|---|\n| 12 | Léa |'}

        class Backend:
            def run(self, work_file=None, mode=None, language=None):
                name = os.path.basename(work_file)
                if name not in outputs:
                    raise RuntimeError('page unreadable')
                return outputs[name]

        entry = mock.Mock(model_key='ollama:glm-ocr:latest', pk=7, execution='local')
        with mock.patch('wama.common.backends.manager.backend_instance_for_key', return_value=Backend()), \
                mock.patch('wama.common.backends.manager.run_contract',
                           side_effect=lambda engine, **values: engine.run(**values)), \
                mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=False), \
                mock.patch('wama.model_manager.services.eta_estimator.record_run') as speed:
            measure = bench._bench_ocr(entry, reference)
            speed.assert_not_called()          # without --record, the draw reads nothing new
            bench._bench_ocr(entry, reference, record=True)
        self.assertEqual({'tests': 4, 'passed': 3, 'rate': 0.75}, measure['scores']['all'],
                         'the unreadable page fails its test ; the non-empty-page tests are not counted')
        self.assertEqual({'tests': 1, 'passed': 1, 'rate': 1.0}, measure['scores']['long_table'],
                         'the cell under its heading, read from a Markdown table')
        self.assertEqual(0.6667, measure['scores']['baseline']['rate'])
        self.assertEqual([os.path.join('forms', 'bad', 'bad.pdf')], list(measure['failures']))
        self.assertEqual({'tests': 1, 'passed': 0, 'rate': 0.0}, measure['groups']['forms'])
        row = ResultEvaluation.objects.get(model_key='ollama:glm-ocr:latest')
        self.assertEqual((0.25, 'lower', bench.OCR_TESTS_PROTOCOL, 'ocr_set'),
                         (row.value, row.direction, row.protocol, row.reference_name))
        self.assertEqual([1, 1], row.detail[PER_ITEM_KEY][os.path.join('forms', 'bad', 'bad.pdf')])
        self.assertEqual({'table': [os.path.join('long_table', 'grid', 'grid.pdf')]},
                         row.detail['families'], 'the pages of each declared page type are kept')
        self.assertEqual(('ollama:glm-ocr:latest', 3, 'page'),
                         (speed.call_args.args[0], speed.call_args.kwargs['size'],
                          speed.call_args.kwargs['unit']))

    def test_a_page_lost_to_an_outage_is_read_again_before_the_note(self):
        """Reverification of 2026-12-25 (décision 3 de Fabien : « un mécanisme universel […] pour
        n'importe quelle évaluation de n'importe quel type ») : the reading bench takes up its pages
        lost to a PASSING outage like the translation bench (`network_retry.retry_rounds`), before the
        note ; a page the reader cannot read is a result, never asked again ; the note keeps both."""
        scorer = _scorer_or_none()
        if scorer is None:
            self.skipTest('benchpdf2md is not installed (manage.py install_library benchpdf2md)')
        from wama.common.models import ResultEvaluation
        from wama.model_manager.services import bench
        from wama.model_manager.services.internal_quality import PER_ITEM_KEY
        self._page('handwritten_text', 'good', [
            {'type': 'present', 'text': 'Le Président', 'category': 'handwritten'}])
        self._page('forms', 'bad', [{'type': 'present', 'text': 'Nom : Dupont', 'category': 'forms'}])
        reference = os.path.join(self.root, 'reference.json')
        with open(reference, 'w', encoding='utf-8') as f:
            json.dump({'name': 'ocr_retry', 'format': 'olmocr_tests', 'root': '.'}, f)
        calls = {}

        class Backend:
            def run(self, work_file=None, mode=None, language=None):
                name = os.path.basename(work_file)
                calls[name] = calls.get(name, 0) + 1
                if name == 'bad.pdf':
                    raise RuntimeError('page unreadable')
                if calls[name] == 1:
                    raise RuntimeError('Albert a refusé la requête (HTTP 503).')
                return '# Le Président'

        entry = mock.Mock(model_key='albert:reader', pk=8, execution='cloud')
        with mock.patch('wama.common.backends.manager.backend_instance_for_key', return_value=Backend()), \
                mock.patch('wama.common.backends.manager.run_contract',
                           side_effect=lambda engine, **values: engine.run(**values)), \
                mock.patch('wama.common.utils.network_retry.time.sleep'), \
                mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=False), \
                mock.patch('wama.model_manager.services.eta_estimator.record_run'), \
                override_settings(WAMA_FAILED_RETRIES=2):
            measure = bench._bench_ocr(entry, reference, record=True)
        self.assertEqual({'good.pdf': 2, 'bad.pdf': 1}, calls, 'the unreadable page is never asked again')
        self.assertEqual([os.path.join('forms', 'bad', 'bad.pdf')], list(measure['failures']))
        self.assertEqual((1, 1, 2), (measure['retried'], measure['recovered'],
                                     measure['failed_attempts']))
        row = ResultEvaluation.objects.get(model_key='albert:reader')
        # The share of each (2026-12-26) : the unreadable page is the MODEL's, the page an outage
        # delayed is its SOURCE's.
        self.assertEqual({'forms': {'measured': 1, 'items': 1, 'attempts': 1, 'recovered': 0,
                                    'model': 1, 'provider': 0, 'provider_lasting': 0},
                          'handwritten_text': {'measured': 1, 'items': 1, 'attempts': 1, 'recovered': 1,
                                               'model': 0, 'provider': 1, 'provider_lasting': 0}},
                         row.detail[bench.FAILED_ATTEMPTS_KEY])
        # 2026-12-26 (Fabien : « si fournisseur en cause, on ne range pas la note ») : a page the outage
        # left UNREAD after every round — the note is not replaced, its failures are kept.
        calls.clear()
        calls['good.pdf'] = 1                         # every attempt of the pass falls on the outage
        with mock.patch('wama.common.backends.manager.backend_instance_for_key', return_value=Backend()), \
                mock.patch('wama.common.backends.manager.run_contract',
                           side_effect=lambda engine, **values: (_ for _ in ()).throw(
                               RuntimeError('Albert a refusé la requête (HTTP 429).'))
                           if os.path.basename(values['work_file']) == 'good.pdf'
                           else engine.run(**values)), \
                mock.patch('wama.common.utils.network_retry.time.sleep'), \
                mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=False), \
                mock.patch('wama.model_manager.services.eta_estimator.record_run') as speed, \
                override_settings(WAMA_FAILED_RETRIES=2):
            measure = bench._bench_ocr(entry, reference, record=True)
        speed.assert_not_called()
        self.assertEqual([os.path.join('handwritten_text', 'good', 'good.pdf')], measure['unavailable'])
        again = ResultEvaluation.objects.get(model_key='albert:reader')
        self.assertEqual((row.value, row.reference_sha256, row.detail[PER_ITEM_KEY]),
                         (again.value, again.reference_sha256, again.detail[PER_ITEM_KEY]),
                         'the note ranged before stays')
        self.assertEqual({'measured': 2, 'items': 2, 'attempts': 4, 'recovered': 1, 'model': 0,
                          'provider': 4, 'provider_lasting': 1},
                         again.detail[bench.FAILED_ATTEMPTS_KEY]['handwritten_text'])
        # Fresh-eyes review of 2026-12-26 : the page left unread is not scored as an empty text in what
        # the command shows, like an unranged pair of the translation bench.
        self.assertEqual([os.path.join('forms', 'bad', 'bad.pdf')], list(measure['per_item']))
        # A page WAMA did NOT send (the day's ceiling of the key, kept for exchanges) : unranged too, but
        # neither measured nor charged to the source — the call never left.
        from wama.common.services.source_quota import LEFT_TO_EXCHANGES
        from wama.common.utils.llm_utils import PROVIDER_RATE_LIMITED_TEXT
        held = RuntimeError(f"Albert (reader) {PROVIDER_RATE_LIMITED_TEXT} — {LEFT_TO_EXCHANGES}")

        def holding(engine, **values):
            if os.path.basename(values['work_file']) == 'good.pdf':
                raise held
            return engine.run(**values)
        for key, pk in (('albert:reader', 8), ('albert:never_ranged', 9)):
            with mock.patch('wama.common.backends.manager.backend_instance_for_key', return_value=Backend()), \
                    mock.patch('wama.common.backends.manager.run_contract', side_effect=holding), \
                    mock.patch('wama.common.utils.network_retry.time.sleep') as waited, \
                    mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=False), \
                    mock.patch('wama.model_manager.services.eta_estimator.record_run'), \
                    override_settings(WAMA_FAILED_RETRIES=2):
                measure = bench._bench_ocr(mock.Mock(model_key=key, pk=pk, execution='cloud'), reference,
                                           record=True)
            waited.assert_not_called()
            self.assertEqual((1, [os.path.join('handwritten_text', 'good', 'good.pdf')], 0),
                             (measure['held'], measure['unavailable'], measure['provider_attempts']))
        self.assertEqual(again.detail[bench.FAILED_ATTEMPTS_KEY]['handwritten_text'],
                         ResultEvaluation.objects.get(model_key='albert:reader')
                         .detail[bench.FAILED_ATTEMPTS_KEY]['handwritten_text'],
                         'a page WAMA did not send is neither measured nor charged to anyone')
        self.assertFalse(ResultEvaluation.objects.filter(model_key='albert:never_ranged').exists(),
                         'a model never ranged gets no note out of a pass left without a result')
        # 2026-12-26 (Fabien : « garder un lot d'évaluation tant qu'il n'a pas été au bout ») : the page
        # already read is not read again ; one that raised is (a full graphics card is no reading) ; the
        # pass that ends ranges the note, with the failures of the days before, and leaves nothing behind.
        def read(key, pk, closed=''):
            calls.clear()
            calls['good.pdf'] = 1                     # the source answers again

            def contract(engine, **values):
                if os.path.basename(values['work_file']) == closed:
                    raise held
                return engine.run(**values)
            with mock.patch('wama.common.backends.manager.backend_instance_for_key', return_value=Backend()), \
                    mock.patch('wama.common.backends.manager.run_contract', side_effect=contract), \
                    mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=False), \
                    mock.patch('wama.model_manager.services.eta_estimator.record_run'):
                return bench._bench_ocr(mock.Mock(model_key=key, pk=pk, execution='cloud'), reference,
                                        record=True)
        self.assertEqual(2, len(list(self.passes.iterdir())), 'one interrupted pass per model')
        measure = read('albert:never_ranged', 9)
        self.assertEqual(({'good.pdf': 2, 'bad.pdf': 1}, 0, []),
                         (calls, measure['resumed'], measure['unavailable']))
        ended = ResultEvaluation.objects.get(model_key='albert:never_ranged')
        self.assertEqual(row.value, ended.value, 'the note of a pass made in one go')
        self.assertEqual((2, 2), tuple(ended.detail[bench.FAILED_ATTEMPTS_KEY]['forms'][k]
                                       for k in ('measured', 'model')), 'the two readings that were made')
        self.assertEqual(1, len(list(self.passes.iterdir())), 'the other model still waits')
        first = read('albert:over_days', 10, closed='bad.pdf')
        self.assertEqual((1, 1), (first['waiting'], first['unfinished']))
        last = read('albert:over_days', 10)
        self.assertEqual(({'good.pdf': 1, 'bad.pdf': 1}, 1), (calls, last['resumed']))
        self.assertEqual(row.value, ResultEvaluation.objects.get(model_key='albert:over_days').value)
        # The page itself changed at the same path : the reading of the old one is not the new one's.
        read('albert:over_days', 10, closed='bad.pdf')
        Path(self.root, 'handwritten_text', 'good', 'good.pdf').write_bytes(b'corrected')
        read('albert:over_days', 10)
        self.assertEqual({'good.pdf': 2, 'bad.pdf': 1}, calls)

    def test_a_reading_stopped_at_the_deadline_ranges_nothing_and_ends_the_next_night(self):
        """2026-12-28 : a reading placed in the night was still running at noon — only its START was
        bounded. A page starts if it would end in time ; the others wait, neither read nor failed, the
        note is ranged by the pass that ends, and what was read is not read again."""
        from datetime import datetime, timedelta, timezone
        from types import SimpleNamespace

        from wama.common.models import ResultEvaluation
        from wama.model_manager.services import bench

        class Test:
            def __init__(self, **row):
                self.id, self.type, self.category = row.get('id'), row.get('type'), 'forms'

            def run(self, text):
                return text == 'read', ''
        for name in ('a', 'b', 'c'):
            self._page('forms', name, [{'type': 'present', 'text': 'x'}])
        reference = os.path.join(self.root, 'reference.json')
        with open(reference, 'w', encoding='utf-8') as f:
            json.dump({'name': 'ocr_night', 'format': 'olmocr_tests', 'root': '.'}, f)
        calls = []

        def night(minutes, page_seconds):
            calls.clear()
            clock = iter(range(0, 10 ** 6, page_seconds))
            until = datetime.now(timezone.utc) + timedelta(minutes=minutes)
            with mock.patch('wama.common.backends.manager.backend_instance_for_key', return_value=mock.Mock()), \
                    mock.patch('wama.common.backends.manager.run_contract',
                               side_effect=lambda _e, work_file, **_: calls.append(work_file) or 'read'), \
                    mock.patch.object(bench, 'ocr_scorer', return_value=SimpleNamespace(
                        load_single_test=lambda row: Test(**row), BaselineTest=Test)), \
                    mock.patch.object(bench, 'time', SimpleNamespace(perf_counter=lambda: next(clock))), \
                    mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=False), \
                    mock.patch('wama.model_manager.services.eta_estimator.record_run'):
                return bench._bench_ocr(mock.Mock(model_key='ollama:slow', pk=21, execution='local'),
                                        reference, record=True, deadline=until)
        noted = ResultEvaluation.objects.filter(model_key='ollama:slow')
        first = night(10, 900)                    # the first page took longer than what is left
        self.assertEqual((1, 2, 2, {}), (len(calls), first['stopped'], first['unfinished'], first['failures']))
        self.assertFalse(noted.exists(), 'a part of the pages is not the note')
        late = night(-1, 1)
        self.assertEqual(([], 1, 2), (calls, late['resumed'], late['unfinished']),
                         'past the deadline nothing starts')
        last = night(60, 1)
        self.assertEqual((2, 1, 0), (len(calls), last['resumed'], last['unfinished']))
        note = noted.get()
        self.assertEqual((0.0, {'forms': 3}), (note.value, {
            group: counts['measured'] for group, counts in note.detail[bench.FAILED_ATTEMPTS_KEY].items()}),
            'each page counted once')

    def test_the_ocr_bench_measures_the_remote_readers_too(self):
        from wama.model_manager.models import EXECUTION_CLOUD
        from wama.model_manager.services import bench
        local = mock.Mock(is_downloaded=True, execution='local', capabilities={'task': 'ocr'})
        remote = mock.Mock(is_downloaded=False, execution=EXECUTION_CLOUD, capabilities={'task': 'ocr'})
        missing = mock.Mock(is_downloaded=False, execution='local', capabilities={'task': 'ocr'})
        with mock.patch.object(bench, 'models_for_task', return_value=[local, remote, missing]):
            self.assertEqual([local, remote], bench.ocr_candidates('ref.json'))
        self.assertIn('ocr', bench.ACCOUNT_BOUND)

    def test_a_named_model_the_task_does_not_draw_is_said_not_skipped(self):
        """2026-12-06 : two vision language models (task text-generation) asked of the reading
        bench were passed over without a word."""
        from wama.model_manager.services import bench
        reader = mock.Mock(model_key='albert:lightonocr-3-4b', vram_gb=None)
        reader.name = 'lightonocr'
        with mock.patch.dict(bench.CANDIDATES, {'ocr': lambda sample: [reader]}), \
                mock.patch.dict(bench.PROTOCOLS, {'ocr': lambda m, sample, **o: {'outputs': 1}}):
            measures = bench.run_bench('ocr', 'ref.json',
                                       models=['albert:lightonocr-3-4b', 'albert:gemma-4-31b-it'])
        by_model = {m['model']: m['error'] for m in measures}
        self.assertIsNone(by_model['albert:lightonocr-3-4b'])
        self.assertIn("pas un candidat de la tâche 'ocr'", by_model['albert:gemma-4-31b-it'])


class MeasuredElsewhereTest(TestCase):
    """2026-12-27, Fabien : a remote model already noted at another provider is not measured again, except
    by an explicit choice ; what the refusal must NOT stop : completing one's own note, a measure that is
    not kept, a note of a former protocol, a compressed local version."""

    def _played(self, key, **options):
        from wama.model_manager.services import bench
        folder = tempfile.mkdtemp(prefix='wama_test_elsewhere_')
        self.addCleanup(shutil.rmtree, folder, True)
        sample = os.path.join(folder, 'reference.json')
        with open(sample, 'w', encoding='utf-8') as f:
            json.dump({'name': 'any_set'}, f)
        candidates = bench.AIModel.objects.filter(model_key=key)
        with mock.patch.dict(bench.CANDIDATES, {'translation': lambda sample: list(candidates)}), \
                mock.patch.dict(bench.PROTOCOLS, {'translation': lambda m, sample, **o: {'outputs': 1}}):
            measure = bench.run_bench('translation', sample, models=[key], **options)[0]
        self.assertEqual(measure['outputs'] is None, bool(measure.get('measured_on')))
        return measure.get('measured_on') or 'played'

    def test_only_an_explicit_choice_measures_it_again(self):
        from wama.common.models import ResultEvaluation
        from wama.model_manager.models import EXECUTION_CLOUD, AIModel
        for key, repo, execution in (('one:m', 'org/m', EXECUTION_CLOUD), ('two:m', 'org/m', EXECUTION_CLOUD),
                                     ('two:other', 'org/other', EXECUTION_CLOUD), ('here:m', 'org/m', 'local'),
                                     ('here:m-q4', 'org/m', 'local')):
            AIModel.objects.create(model_key=key, name=key, source=key.split(':')[0], model_type='llm',
                                   execution=execution, platform_ref=f'huggingface:{repo}',
                                   extra_info={'quantization': 'Q4_K_M'} if key.endswith('q4') else {})
        from wama.model_manager.services import bench
        self.assertEqual(set(bench.ACCOUNT_BOUND), set(bench.REMOTE_NOTES), 'every bench a remote model enters')

        def noted(object_id, key, protocol=bench.TRANSLATION_PROTOCOL):
            return ResultEvaluation.objects.create(
                app='model_manager', object_type=bench.TRANSLATION_OBJECT, object_id=object_id, metric='any',
                value=1.0, model_key=key, direction='lower', protocol=protocol, reference_name='set_v1', detail={})
        former = noted(1, 'one:m', 'former_v0')
        self.assertEqual('played', self._played('two:m', record=True), 'a former protocol, another scale')
        former.delete()
        noted(1, 'one:m')
        self.assertEqual(['one:m'] * 2, [self._played(key, record=True) for key in ('two:m', 'here:m')])
        self.assertEqual(['played'] * 5, [
            self._played('two:m', record=True, remeasure=True), self._played('two:m'),
            self._played('one:m', record=True), self._played('two:other', record=True),
            self._played('here:m-q4', record=True)])
        # The refusal learns the SPEED (2026-12-29) : the note is shared, the place of computation is not, and
        # one twin without a speed ranks the whole pool on quality alone. Once known, it is not played again.
        from wama.model_manager.services.eta_estimator import learned_speed
        asked = []

        def protocol(m, sample, **options):
            asked.append((options['record'], options['limit'], options['alone']))
            return {'outputs': 40, 'clock': (1000, bench.TRANSLATION_UNIT, 5.0)}
        with mock.patch.dict(bench.CANDIDATES, {'translation': lambda s: list(AIModel.objects.filter(name='two:m'))}), \
                mock.patch.dict(bench.PROTOCOLS, {'translation': protocol}):
            said = [bench.run_bench('translation', __file__, models=['two:m'], record=True)[0] for _ in range(2)]
        self.assertEqual([(False, bench.CLOCK_ITEMS, True)], asked, 'its twin never answers for it')
        self.assertEqual((bench.TRANSLATION_UNIT, 0.005, 1), learned_speed('two:m'))
        self.assertEqual([True, False], ['Sa vitesse' in m['error'] for m in said])
        self.assertEqual(1, ResultEvaluation.objects.count(), 'nothing is noted')
        # A speed that cannot be taken (a daily limit) leaves the refusal as it is, and says why the note is refused.
        with mock.patch.dict(bench.CANDIDATES, {'translation': lambda s: list(AIModel.objects.filter(name='two:m'))}), \
                mock.patch.object(bench, '_clock', side_effect=RuntimeError('limit')):
            said = bench.run_bench('translation', __file__, models=['two:m'], record=True)[0]
        self.assertEqual(('one:m', False), (said.get('measured_on'), 'limit' in said['error']))
        # Measured by explicit choice : from then on it completes its OWN note.
        noted(2, 'two:m')
        self.assertEqual('played', self._played('two:m', record=True))

    def test_the_command_says_the_refusal_and_asks_for_named_models(self):
        from io import StringIO

        from django.core.management import CommandError, call_command
        said = {'model': 'two:m', 'measured_on': 'one:m', 'error': 'déjà mesuré chez « one:m »' + '.' * 120 + 'FIN'}
        out = StringIO()
        command = 'wama.model_manager.management.commands.bench'
        with mock.patch(f'{command}.run_bench', return_value=[said]), \
                mock.patch(f'{command}.models_for_task', return_value=[mock.Mock()]):
            with tempfile.NamedTemporaryFile(suffix='.json') as f:
                call_command('bench', task='upscale', media=f.name, stdout=out)
                with self.assertRaises(CommandError):
                    call_command('bench', task='upscale', media=f.name, remeasure=True, record=True, stdout=out)
        self.assertIn('FIN', out.getvalue(), 'the whole reason, not its first line cut')


class TranslationBenchTest(TestCase):
    """2026-12-20 (Fabien : « oui pour la tâche translation et FLORES+ ») : the TRANSLATION of the
    sentences of an aligned set (FLORES+ layout), each through the common translator with the
    designated model, judged against the published translation by chrF (sacrebleu) ; the pairs and
    their languages are data of the reference ; the item is the sentence, its gap `100 − chrF`."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='wama_test_translation_')
        self.addCleanup(shutil.rmtree, self.root, True)
        self.passes = _own_interrupted_passes(self, self.root)
        os.makedirs(os.path.join(self.root, 'devtest'))
        sentences = {'fra_Latn': ['Le chat dort.', 'Il pleut à Paris.', 'Une phrase seule.'],
                     'eng_Latn': ['The cat is sleeping.', 'It is raining in Paris.']}
        for lang, texts in sentences.items():
            with open(os.path.join(self.root, 'devtest', f'{lang}.jsonl'), 'w', encoding='utf-8') as f:
                for k, text in enumerate(texts):
                    f.write(json.dumps({'id': k + 1, 'text': text, 'iso_639_3': lang[:3]}) + '\n')
        self.reference = os.path.join(self.root, 'reference.json')
        with open(self.reference, 'w', encoding='utf-8') as f:
            json.dump({'name': 'tr_set', 'format': 'flores_jsonl', 'root': '.',
                       'files': {'fr': 'devtest/fra_Latn.jsonl', 'en': 'devtest/eng_Latn.jsonl'},
                       'pairs': [['fr', 'en'], ['en', 'fr']]}, f)

    def test_the_command_says_the_chrf_of_each_pair(self):
        """Seen at the first pass on FLORES+ (2026-12-20) : `translation` is in `CANDIDATES`, so the
        command printed it as a recall bench (« rappel None dans-contenant None ms/img »)."""
        from io import StringIO

        from django.core.management import call_command
        from wama.model_manager.management.commands import bench as command
        measure = {'model': 'ilaas:m', 'error': None, 'outputs': 10, 'mean_confidence': None,
                   'inference_s': 29.6, 'vram_gb': None, 'saturated': False, 'chrf_gap': 0.385,
                   's_per_sentence': 2.96, 'failures': {'en-fr/4': 'quota'},
                   'scores': {'fr-en': {'chrf': 63.1, 'sentences': 5}, 'en-fr': {'chrf': 60.2, 'sentences': 5}}}
        out = StringIO()
        with mock.patch.dict(command.CANDIDATES, {'translation': lambda media: ['ilaas:m']}), \
                mock.patch.object(command, 'run_bench', return_value=[measure]):
            call_command('bench', task='translation', media=self.reference, stdout=out)
        text = out.getvalue()
        for told in ('chrF moyen par phrase 61.5', 'fr-en    chrF du corpus 63.1', 'phrases en echec 1',
                     'echec en-fr/4 : quota'):
            self.assertIn(told, text)
        self.assertNotIn('rappel', text)

    def test_a_reference_pairs_the_sentences_present_in_both_languages(self):
        from wama.model_manager.services.bench import read_translation_reference, sampled_by_pair
        ref = read_translation_reference(self.reference)
        self.assertEqual(['fr-en/1', 'fr-en/2', 'en-fr/1', 'en-fr/2'], [e['path'] for e in ref['entries']],
                         'the sentence with no English is left out')
        first = ref['entries'][0]
        self.assertEqual(('Le chat dort.', 'The cat is sleeping.', 'fr', 'en'),
                         (first['source'], first['reference'], first['source_lang'], first['target_lang']))
        # The sample is taken IN each pair : as many sentences per direction, even for an odd total
        # (a regular sample of the whole list would take two French sentences and one English).
        self.assertEqual(['fr-en/1', 'en-fr/1'],
                         [e['path'] for e in sampled_by_pair(ref['entries'], ref['pairs'], 3)])
        # Counter-check : a pair whose language has no file is refused, never guessed.
        with open(self.reference, 'w', encoding='utf-8') as f:
            json.dump({'format': 'flores_jsonl', 'root': '.', 'files': {'fr': 'devtest/fra_Latn.jsonl'},
                       'pairs': [['fr', 'de']]}, f)
        with self.assertRaisesRegex(ValueError, 'de'):
            read_translation_reference(self.reference)

    def test_each_sentence_goes_through_the_common_translator_and_is_judged_by_chrf(self):
        try:
            import sacrebleu  # noqa: F401
        except ImportError:
            self.skipTest('sacrebleu is not installed')
        from wama.common.models import ResultEvaluation
        from wama.model_manager.services import bench
        from wama.model_manager.services.internal_quality import PER_ITEM_KEY
        answers = {'Le chat dort.': 'The cat is sleeping.', 'The cat is sleeping.': 'Le chat dort.',
                   'It is raining in Paris.': 'Il pleut à Paris.'}
        built, passes = [], []

        class Service:
            def __init__(self, model='', user=None, use_cache=True, twins=True, **_):
                built.append((model, user, use_cache))
                passes.append(twins)

            def translate(self, text, source_lang, target_lang, **_):
                if text not in answers:
                    return {'ok': False, 'error': 'modèle refusé'}
                return {'ok': True, 'text': answers[text]}

        entry = mock.Mock(model_key='ollama:translator', pk=11, execution='local')
        account = mock.Mock(is_authenticated=True)
        with mock.patch('wama.common.utils.translator.TranslatorService', Service), \
                mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=False), \
                mock.patch('wama.model_manager.services.eta_estimator.record_run') as speed:
            measure = bench._bench_translation(entry, self.reference, user=account)
            speed.assert_not_called()          # without --record, the draw reads nothing new
            bench._bench_translation(entry, self.reference, record=True, user=account)
            bench._bench_translation(entry, self.reference, user=account, alone=True)
        self.assertEqual([True, False, False], passes, 'a note, or a speed, is never the one of its twin')
        self.assertEqual(('ollama:translator', account, False), built[0],
                         'the designated model, for the account, without the cache')
        self.assertEqual(['fr-en/2'], list(measure['failures']), 'a refused sentence is a result')
        self.assertEqual([0.0, 100.0], measure['per_item']['fr-en/1'])
        self.assertEqual([100.0, 100.0], measure['per_item']['fr-en/2'])
        self.assertEqual(100.0, measure['scores']['en-fr']['chrf'])
        row = ResultEvaluation.objects.get(model_key='ollama:translator')
        self.assertEqual((0.25, 'lower', bench.TRANSLATION_PROTOCOL, 'tr_set', 4),
                         (row.value, row.direction, row.protocol, row.reference_name,
                          row.detail['sentences']))
        self.assertEqual([100.0, 100.0], row.detail[PER_ITEM_KEY]['fr-en/2'])
        self.assertEqual(('ollama:translator', 'char'),
                         (speed.call_args.args[0], speed.call_args.kwargs['unit']))
        # The measure system replays it as it was read : the same number of sentences.
        self.assertEqual(4, bench._items_read(row.detail))
        self.assertEqual(bench.TRANSLATION_OBJECT, next(
            k for k, v in bench.REPLAY.items() if v == 'translation'))
        # Like every bench that loads a LOCAL model (revérification du 2026-12-20) : refused, and
        # said, under `WAMA_GPU_SAFE_MODE` ; a remote one loads nothing here and is still measured.
        with mock.patch('wama.common.utils.translator.TranslatorService', Service), \
                mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=True):
            with self.assertRaisesRegex(RuntimeError, 'WAMA_GPU_SAFE_MODE'):
                bench._bench_translation(entry, self.reference, user=account)
            from wama.model_manager.models import EXECUTION_CLOUD
            remote = mock.Mock(model_key='ilaas:translator', pk=12, execution=EXECUTION_CLOUD)
            self.assertIn('fr-en/1', bench._bench_translation(remote, self.reference,
                                                              user=account)['per_item'])

    def test_a_sentence_lost_to_a_provider_outage_is_translated_again_before_the_note(self):
        """2026-12-25 (Fabien : « refais les phrases en échec avant de ranger la note ») : a sentence
        the PROVIDER did not answer (503, rate limit) is asked again, in spaced rounds after the
        pass, before the note is computed ; what the MODEL answered (a refusal) is a result, never
        asked again ; an outage that lasts every round stays a failure, said. The time counted is the
        RETAINED answer's (fresh review of the same day) : an attempt lost to an outage, then asked
        again, never slows the speed WAMA learns for the model."""
        try:
            import sacrebleu  # noqa: F401
        except ImportError:
            self.skipTest('sacrebleu is not installed')
        from wama.common.utils.network_retry import RATE_LIMIT_WAITS_S
        from wama.model_manager.services import bench
        outage = 'ILaaS (ESR) (m) a refusé la requête (HTTP 503) sans dire pourquoi.'
        calls, clock, held = {}, [0.0], [0.0]

        class Service:
            def __init__(self, **_):
                pass

            def translate(self, text, source_lang, target_lang, **_):
                calls[text] = calls.get(text, 0) + 1
                if text == 'Le chat dort.':
                    clock[0] += 10.0
                    return {'ok': False, 'error': 'refus du modèle : « je ne peux pas »'}
                if text == 'The cat is sleeping.' or (text == 'Il pleut à Paris.' and calls[text] == 1):
                    clock[0] += 10.0
                    return {'ok': False, 'error': outage}
                clock[0] += 1.0 + 7.0          # 7 s waiting for the ceiling WAMA keeps to exchanges
                held[0] += 7.0
                return {'ok': True, 'text': {'Il pleut à Paris.': 'It is raining in Paris.'}.get(text, 'x')}

        entry = mock.Mock(model_key='ilaas:m', pk=12, execution='cloud')
        # The number of rounds is the instance setting of the « Seuils et limites » page (Fabien,
        # 2026-12-25 : « par défaut 3 relances maximum par échec ») — two here, to see it is read.
        with mock.patch('wama.common.utils.translator.TranslatorService', Service), \
                mock.patch.object(bench.time, 'sleep') as pause, \
                mock.patch.object(bench.time, 'perf_counter', side_effect=lambda: clock[0]), \
                mock.patch.object(bench, 'time_waited', side_effect=lambda: held[0]), \
                override_settings(WAMA_FAILED_RETRIES=2):
            measure = bench._bench_translation(entry, self.reference, user=mock.Mock())
        # WAMA's own wait is not the model's time (2026-12-29).
        # Only the RANGED sentences count their time (2026-12-26) : the refusal 10, the recovered one 1.
        self.assertEqual(10.0 + 1.0, measure['inference_s'], 'each sentence counts its retained answer only')
        self.assertEqual(['fr-en/1', 'en-fr/1'], list(measure['failures']),
                         'the refusal stays, the outage that lasted stays, the recovered one goes')
        # 2026-12-26 (Fabien : « si fournisseur en cause, on ne range pas la note […] on soumet à la
        # relance ») : the pair whose sentence the outage left without an answer is NOT ranged.
        self.assertEqual({'en-fr': 1}, measure['unranged'])
        self.assertEqual(['fr-en'], sorted(measure['scores']))
        self.assertEqual({'fr-en/1', 'fr-en/2'}, set(measure['per_item']))
        self.assertEqual(1 + 3, measure['provider_attempts'], 'the recovered sentence 1, the lasting 3')
        self.assertEqual(1, calls['Le chat dort.'], 'a model refusal is never asked again')
        self.assertEqual(2, calls['Il pleut à Paris.'])
        self.assertEqual(1 + 2, calls['The cat is sleeping.'], 'one attempt, then the two relaunches')
        self.assertEqual([mock.call(w) for w in RATE_LIMIT_WAITS_S[:2]], pause.call_args_list)
        self.assertEqual([0.0, 100.0], measure['per_item']['fr-en/2'], 'judged on its second answer')
        self.assertEqual((2, 1), (measure['retried'], measure['recovered']))
        # The knowledge of the failures is KEPT (Fabien, same day : « conserver la connaissance des
        # échecs ») : the refusal 1, the recovered sentence 1, the lasting outage 3.
        self.assertEqual(1 + 1 + 3, measure['failed_attempts'])
        # RANGED : the note keeps the earlier measure of the pair the outage left, and the failures of
        # every sentence called. First a pass where everything answers, then the outage again.
        from wama.common.models import ResultEvaluation
        from wama.model_manager.services.internal_quality import PER_ITEM_KEY

        class Answers(Service):
            def translate(self, text, source_lang, target_lang, **_):
                return {'ok': True, 'text': text}

        def record(service, **options):
            calls.clear()
            with mock.patch('wama.common.utils.translator.TranslatorService', service), \
                    mock.patch.object(bench.time, 'sleep'), \
                    mock.patch('wama.model_manager.services.eta_estimator.record_run') as speed, \
                    override_settings(WAMA_FAILED_RETRIES=2):
                bench._bench_translation(entry, self.reference, user=mock.Mock(), record=True, **options)
            return speed, ResultEvaluation.objects.get(model_key='ilaas:m')

        _speed, before = record(Answers)
        speed, after = record(Service)
        self.assertEqual(before.detail['scores']['en-fr'], after.detail['scores']['en-fr'])
        self.assertEqual(before.detail[PER_ITEM_KEY]['en-fr/1'], after.detail[PER_ITEM_KEY]['en-fr/1'])
        self.assertNotEqual(before.detail['scores']['fr-en'], after.detail['scores']['fr-en'])
        self.assertEqual(1, speed.call_count, 'the ranged pair teaches its speed')
        self.assertEqual({'measured': 4, 'items': 1, 'attempts': 3, 'recovered': 0, 'model': 0,
                          'provider': 3, 'provider_lasting': 1},
                         after.detail[bench.FAILED_ATTEMPTS_KEY]['en-fr'], 'its two sentences were called')
        # Nothing to range at all (the outage pair alone) : the note's measure does not move, its kept
        # failures grow, and no speed is learnt.
        speed, alone = record(Service, pairs=['en-fr'])
        speed.assert_not_called()
        self.assertEqual((after.value, after.reference_sha256, after.detail['scores']),
                         (alone.value, alone.reference_sha256, alone.detail['scores']))
        # The sentence that had answered was kept from the pass before : neither asked nor counted twice.
        self.assertEqual((5, 2, 6), tuple(alone.detail[bench.FAILED_ATTEMPTS_KEY]['en-fr'][k]
                                          for k in ('measured', 'provider_lasting', 'provider')))
        # Fresh-eyes review of 2026-12-26. (a) What WAMA refused ITSELF (the day's ceiling of the key,
        # kept for exchanges : the Ministral wave of the night) leaves the pair unranged, but it was no
        # call — neither measured, nor charged to the source, nor taken up within the minute.
        from wama.common.services.source_quota import LEFT_TO_EXCHANGES
        from wama.common.utils.llm_utils import PROVIDER_KEY_REFUSED_TEXT, PROVIDER_RATE_LIMITED_TEXT

        def refusing(text_of_refusal):
            class Refusing(Service):
                def translate(self, text, source_lang, target_lang, **_):
                    calls[text] = calls.get(text, 0) + 1
                    if text == 'The cat is sleeping.':
                        return {'ok': False, 'error': text_of_refusal}
                    return {'ok': True, 'text': text}
            return Refusing
        held = f"ILaaS (ESR) (m) {PROVIDER_RATE_LIMITED_TEXT} — {LEFT_TO_EXCHANGES}"
        _speed, kept_back = record(refusing(held), pairs=['en-fr'])
        self.assertEqual(alone.detail['scores'], kept_back.detail['scores'])
        self.assertEqual(1, calls['The cat is sleeping.'], 'the day ceiling does not open within the minute')
        self.assertEqual((5, 2, 6, 0), tuple(kept_back.detail[bench.FAILED_ATTEMPTS_KEY]['en-fr'][k]
                                             for k in ('measured', 'provider_lasting', 'provider', 'model')))
        # (b) A key the source refuses is not the model's either : the pair is not ranged at chrF 0, the
        # refusal goes to the source, and it is not asked again (it does not pass by itself).
        _speed, keyless = record(refusing(f"ILaaS (ESR) (m) {PROVIDER_KEY_REFUSED_TEXT} : vérifiez-la"),
                                 pairs=['en-fr'])
        self.assertEqual(alone.detail['scores'], keyless.detail['scores'])
        self.assertEqual(1, calls['The cat is sleeping.'])
        self.assertEqual((6, 3, 7, 0), tuple(keyless.detail[bench.FAILED_ATTEMPTS_KEY]['en-fr'][k]
                                             for k in ('measured', 'provider_lasting', 'provider', 'model')))

    def test_an_interrupted_pair_ends_over_the_days_without_asking_twice(self):
        """2026-12-26 (Fabien : « il faut garder un lot d'évaluation tant qu'il n'a pas été au bout quand
        la raison est clairement un problème de disponibilité du fournisseur (quota). La suppression ne
        serait faite qu'au succès ») : what answered — a model's refusal included — waits for the next
        pass, which asks only the rest ; a sentence that CHANGED is asked again ; the note of the pair is
        the one of a pass made in one go, with the failures of the days before ; then nothing is left."""
        try:
            import sacrebleu  # noqa: F401
        except ImportError:
            self.skipTest('sacrebleu is not installed')
        from wama.common.models import ResultEvaluation
        from wama.common.services.source_quota import LEFT_TO_EXCHANGES
        from wama.common.utils.llm_utils import PROVIDER_RATE_LIMITED_TEXT
        from wama.model_manager.services import bench
        asked, closed = [], set()

        class Service:
            def __init__(self, **_):
                pass

            def translate(self, text, source_lang, target_lang, **_):
                if text in closed:
                    return {'ok': False, 'error': f'Albert (m) {PROVIDER_RATE_LIMITED_TEXT} — {LEFT_TO_EXCHANGES}'}
                asked.append(text)
                if text == 'Le chat dort.':
                    return {'ok': False, 'error': 'refus du modèle : « je ne peux pas »'}
                return {'ok': True, 'text': text}

        def run(key, record=True, service=Service, pair='fr-en'):
            asked.clear()
            with mock.patch('wama.common.utils.translator.TranslatorService', service), \
                    mock.patch.object(bench.time, 'sleep'), \
                    mock.patch('wama.model_manager.services.eta_estimator.record_run'):
                return bench._bench_translation(mock.Mock(model_key=key, pk=len(key), execution='cloud'),
                                                self.reference, user=mock.Mock(), record=record, pairs=[pair])

        def note(key):
            return ResultEvaluation.objects.filter(model_key=key).first()
        run('albert:whole')                                   # the pass made in one go
        closed.add('Il pleut à Paris.')
        first = run('albert:m')
        self.assertEqual((['Le chat dort.'], 1, 1, 0),
                         (asked, first['held'], first['waiting'], first['resumed']))
        self.assertIsNone(note('albert:m'), 'nothing is ranged before the end')
        # What the replay task of WAMA reads : unfinished, its entry is forgotten and taken up again.
        self.assertEqual(1, first['unfinished'])
        run('albert:m')
        self.assertEqual([], asked, 'the day after, still closed : what answered is not asked again')
        self.assertEqual(1, len(list(self.passes.iterdir())))
        closed.clear()
        run('albert:m', record=False)
        self.assertEqual(2, len(asked), 'a pass that ranges nothing resumes nothing')
        last = run('albert:m')
        self.assertEqual((['Il pleut à Paris.'], 1, {}), (asked, last['resumed'], last['unranged']))
        self.assertEqual((note('albert:whole').value, note('albert:whole').detail['scores']),
                         (note('albert:m').value, note('albert:m').detail['scores']))
        self.assertEqual(note('albert:whole').detail[bench.FAILED_ATTEMPTS_KEY],
                         note('albert:m').detail[bench.FAILED_ATTEMPTS_KEY],
                         'the refusal of the first day is in the note, counted once')
        self.assertEqual([], list(self.passes.iterdir()), 'erased at the success, not before')
        self.assertEqual((0, ['fr-en']), (last['unfinished'], list(note('albert:m').detail['answered_from'])))
        self.assertNotIn('answered_from', note('albert:whole').detail)
        # A process killed in the middle (here an interruption, before any count) loses no answer, and
        # the refusal it had no time to count is counted by the pass that ends.
        class Killed(Service):
            def translate(self, text, source_lang, target_lang, **options):
                if text == 'Il pleut à Paris.':
                    raise KeyboardInterrupt
                return super().translate(text, source_lang, target_lang, **options)
        with self.assertRaises(KeyboardInterrupt):
            run('albert:killed', service=Killed)
        run('albert:killed')
        self.assertEqual(['Il pleut à Paris.'], asked)
        self.assertEqual(note('albert:whole').detail[bench.FAILED_ATTEMPTS_KEY],
                         note('albert:killed').detail[bench.FAILED_ATTEMPTS_KEY])
        # The instruction changed between the two days, or the answer is too old : asked again.
        closed.add('Il pleut à Paris.')
        for name, changed in (('prompt', mock.patch('wama.common.utils.translator.PROMPT_VERSION', 99)),
                              ('aged', mock.patch('wama.model_manager.services.pending_passes.RESUME_DAYS', -1))):
            run(f'albert:{name}')
            with changed:
                run(f'albert:{name}')
            self.assertEqual(['Le chat dort.'], asked, name)
        closed.clear()
        for waiting in self.passes.iterdir():
            waiting.unlink()
        # An error of the MACHINE is no answer : it is asked again, the graphics card freed.
        class OutOfMemory(Killed):
            def translate(self, text, source_lang, target_lang, **options):
                if text == 'Le chat dort.':
                    raise RuntimeError('CUDA out of memory')
                return super().translate(text, source_lang, target_lang, **options)
        with self.assertRaises(KeyboardInterrupt):
            run('albert:memory', service=OutOfMemory)
        run('albert:memory')
        self.assertEqual({'Le chat dort.', 'Il pleut à Paris.'}, set(asked))
        # Another pass of the same model ranges ITS pair while this one is still measuring : both stay.
        class Meanwhile(Service):
            def translate(self, text, source_lang, target_lang, **options):
                if text == 'Il pleut à Paris.':
                    run('albert:at-once', pair='en-fr')
                return super().translate(text, source_lang, target_lang, **options)
        run('albert:at-once', service=Meanwhile)
        self.assertEqual(['en-fr', 'fr-en'], sorted(note('albert:at-once').detail['scores']))
        # A pair measured AGAIN keeps the measure it replaces ; the other pair, untouched, is not one.
        self.assertNotIn('earlier_measures', note('albert:at-once').detail)
        row = note('albert:at-once')
        row.detail.update(answered_from={'fr-en': '2026-12-20'}, item_space='a_set|a_judge',
                          failures_by_pair={'fr-en': 1})
        row.save()
        before = row.detail
        run('albert:at-once')
        replaced, = [one['replaced_groups'] for one in note('albert:at-once').detail['earlier_measures']]
        self.assertEqual(['fr-en'], list(replaced))
        own = [v for path, v in before['per_item'].items() if path.startswith('fr-en/')]
        self.assertEqual({**before['scores']['fr-en'], **before['group_marks']['fr-en'],
                          'value': round(sum(e for e, _n in own) / sum(n for _e, n in own), 4),
                          'answered_from': '2026-12-20', 'item_space': 'a_set|a_judge', 'failures': 1},
                         replaced['fr-en'])
        # The sentence changed between the two days : its answer is no longer the answer to it.
        closed.add('Il pleut à Paris.')
        run('albert:changed')
        french = Path(self.root) / 'devtest' / 'fra_Latn.jsonl'
        french.write_text(french.read_text(encoding='utf-8').replace('Le chat dort.', 'Le chien dort.'),
                          encoding='utf-8')
        closed.clear()
        run('albert:changed')
        self.assertEqual({'Le chien dort.', 'Il pleut à Paris.'}, set(asked))

    def test_a_translation_stopped_at_the_deadline_ends_the_next_night(self):
        """2026-12-28 : stopped before its FIRST note, a pass ranges none of its pairs, even a complete
        one — the model would no longer be due, its pairs would become those all have in common ; a model
        that already has a note completes it with the pairs that ended."""
        try:
            import sacrebleu  # noqa: F401
        except ImportError:
            self.skipTest('sacrebleu is not installed')
        from datetime import datetime, timedelta, timezone

        from wama.common.models import ResultEvaluation
        from wama.model_manager.services import bench
        asked = []

        class Service:
            def __init__(self, **_):
                pass

            def translate(self, text, source_lang, target_lang, **_):
                asked.append(text)
                return {'ok': True, 'text': text}

        def night(key, sentences=None, pairs=()):
            """A pass whose deadline falls after `sentences` sentences."""
            asked.clear()
            with mock.patch('wama.common.utils.translator.TranslatorService', Service), \
                    mock.patch('wama.common.utils.network_retry.ends_after', side_effect=lambda until, *_:
                               until is not None and sentences is not None and len(asked) >= sentences), \
                    mock.patch('wama.model_manager.services.eta_estimator.record_run'):
                return bench._bench_translation(
                    mock.Mock(model_key=key, pk=len(key), execution='cloud'), self.reference,
                    user=mock.Mock(), record=True, pairs=pairs,
                    deadline=datetime.now(timezone.utc) + timedelta(hours=1))

        def scores(key):
            return [sorted(d['scores']) for d in ResultEvaluation.objects.filter(
                model_key=key).values_list('detail', flat=True)]
        first = night('albert:first', sentences=3)
        self.assertEqual((3, 1, 1, {}), (len(asked), first['stopped'], first['unfinished'], first['failures']))
        self.assertEqual([], scores('albert:first'))
        last = night('albert:first')
        self.assertEqual((1, 3, 0), (len(asked), last['resumed'], last['unfinished']))
        self.assertEqual([['en-fr', 'fr-en']], scores('albert:first'))
        done, other = list(first['unranged'])
        night('albert:completed', pairs=[done])
        night('albert:completed', sentences=1, pairs=[other])
        self.assertEqual([[done]], scores('albert:completed'), 'the note in place stays')
        # By DAY the deadline only says « a person waits » (`TurnToGive`, 2026-12-29) : an outage keeps
        # its own pair back, the pairs that ended are ranged.
        from wama.common.utils.task_skeleton import TurnToGive
        real = Service.translate
        Service.translate = lambda self, text, source_lang, target_lang, **_: (
            real(self, text, source_lang, target_lang) if source_lang == 'fr'
            else {'ok': False, 'error': 'HTTP 503 service unavailable'})
        by_day = bench._bench_translation
        for key, until in (('albert:by-day', None),
                           ('albert:by-night', datetime.now(timezone.utc) + timedelta(hours=1))):
            with mock.patch('wama.common.utils.translator.TranslatorService', Service), \
                    mock.patch('wama.common.utils.network_retry.time.sleep'), \
                    mock.patch('wama.common.utils.network_retry.ends_after', return_value=False), \
                    mock.patch('wama.model_manager.services.eta_estimator.record_run'):
                by_day(mock.Mock(model_key=key, pk=len(key), execution='cloud'), self.reference,
                       user=mock.Mock(), record=True, deadline=TurnToGive(until))
        self.assertEqual(([['fr-en']], []), (scores('albert:by-day'), scores('albert:by-night')))

    def test_the_note_keeps_the_failures_of_each_pair_recovered_or_not(self):
        """2026-12-25 (Fabien : « garder l'information de l'échec […] conserver la connaissance des
        échecs pour ajouter une mesure de nombre d'échecs des modèles ») : the note keeps, per pair,
        the sentences that failed at least once, their failed attempts and how many a relaunch
        recovered. Reverification of the same day : the knowledge ACCUMULATES — a pair measured again
        adds to what it kept (an older note's `sentences` read as `items`), and each pair counts the
        sentences it measured, the denominator of the rate, even without a failure."""
        from wama.model_manager.services import bench
        from wama.model_manager.services.internal_quality import PER_ITEM_KEY
        # A note recorded before the accumulation : its failed sentences, and the sentences it held
        # — the denominator its past failures keep (else 11 failed « out of 2 measured »).
        kept = {bench.FAILED_ATTEMPTS_KEY: {'de-en': {'sentences': 2, 'attempts': 5, 'recovered': 1},
                                            'fr-en': {'sentences': 9, 'attempts': 9, 'recovered': 0}},
                PER_ITEM_KEY: {**{f'fr-en/{k}': [0.0, 1.0] for k in range(10, 19)},
                               **{f'de-en/{k}': [0.0, 1.0] for k in range(3)}}}
        line = bench._merged_translation_line(
            kept, {'fr-en/1': [0.0, 100.0], 'fr-en/2': [100.0, 100.0], 'en-fr/1': [0.0, 100.0]},
            {'fr-en': {'chrf': 50.0}}, {'fr-en/2': 'refus du modèle', 'it-en/1': 'HTTP 429'}, 2.0,
            {'pairs_declared': ['de-en', 'en-fr', 'fr-en', 'it-en']},
            attempts={'fr-en/1': 2, 'fr-en/2': 1, 'it-en/1': 4}, provider={'fr-en/1': 2, 'it-en/1': 4},
            unavailable=['it-en/1'], unranged_items=['it-en/1', 'it-en/2'])
        # The share of each (2026-12-26) : a group kept before the split is read by `failure_split`
        # — its relaunched sentences were the provider's, the others the model's — then accumulates.
        self.assertEqual({'de-en': {'sentences': 2, 'attempts': 5, 'recovered': 1, 'measured': 3},
                          'en-fr': {'measured': 1},
                          'fr-en': {'items': 11, 'attempts': 12, 'recovered': 1, 'measured': 11,
                                    'model': 10, 'provider': 2, 'provider_lasting': 0},
                          'it-en': {'items': 1, 'attempts': 4, 'recovered': 0, 'measured': 2,
                                    'model': 0, 'provider': 4, 'provider_lasting': 1}},
                         line[bench.FAILED_ATTEMPTS_KEY])
        # A pair the outage left unranged : its sentences were CALLED (they count), never ranged.
        self.assertNotIn('it-en', line['scores'])
        self.assertNotIn('it-en/1', line[PER_ITEM_KEY])
        self.assertEqual({'fr-en': 1}, line['failures_by_pair'], 'the failures of the ranged pairs only')

    def test_a_pair_has_one_name_for_its_sentences_its_sample_and_its_filter(self):
        """2026-12-25 review : the sentences were named by the draw's pair name (`translation_group`,
        `zh-CN` → `zh`), the sample and the `--pairs` filter by the raw keys — both empty, silently,
        for a reference keyed `zh-CN`. One name : `pair_group`."""
        from wama.model_manager.services import bench
        self.assertEqual('zh-en', bench.pair_group('zh-CN', 'en'))
        self.assertEqual('xx-xx', bench.pair_group('xx', 'xx'), 'a pair the draw does not name : raw')
        entries = [{'group': 'zh-en', 'path': f'zh-en/{i}'} for i in range(4)]
        self.assertEqual(2, len(bench.sampled_by_pair(entries, [('zh-CN', 'en')], 2)))
        # The whole pass (second fresh review) : a reference keyed `fr-FR`, recorded with
        # `--pairs fr-en` — the filter knows the name, measures that pair only, and the note declares
        # its pairs under the same name.
        try:
            import sacrebleu  # noqa: F401
        except ImportError:
            self.skipTest('sacrebleu is not installed')
        from wama.common.models import ResultEvaluation
        regional = os.path.join(self.root, 'regional.json')
        with open(regional, 'w', encoding='utf-8') as f:
            json.dump({'name': 'tr_regional', 'format': 'flores_jsonl', 'root': '.',
                       'files': {'fr-FR': 'devtest/fra_Latn.jsonl', 'en': 'devtest/eng_Latn.jsonl'},
                       'pairs': [['fr-FR', 'en'], ['en', 'fr-FR']]}, f)

        class Service:
            def __init__(self, **_):
                pass

            def translate(self, text, source_lang, target_lang, **_):
                return {'ok': True, 'text': text}

        entry = mock.Mock(model_key='ollama:regional', pk=13, execution='local')
        with mock.patch('wama.common.utils.translator.TranslatorService', Service), \
                mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=False), \
                mock.patch('wama.model_manager.services.eta_estimator.record_run'), \
                mock.patch('wama.common.reports.rebuild_reports_reading'), \
                mock.patch('wama.common.catalog.measures.dataset_of_reference', return_value=''):
            measure = bench._bench_translation(entry, regional, record=True, pairs=['fr-en'])
            # A sampled pass (no record) : the filtered pairs are what the sample is taken in.
            sampled = bench._bench_translation(entry, regional, pairs=['fr-en'], limit=1)
        self.assertEqual(['fr-en/1', 'fr-en/2'], sorted(measure['per_item']))
        self.assertEqual(['fr-en/1'], sorted(sampled['per_item']))
        note = ResultEvaluation.objects.get(model_key='ollama:regional')
        self.assertEqual(['en-fr', 'fr-en'], note.detail['pairs_declared'])
        # Two pairs of one name would mix their sentences : refused.
        with open(regional, 'w', encoding='utf-8') as f:
            json.dump({'name': 'tr_twice', 'format': 'flores_jsonl', 'root': '.',
                       'files': {'fr-FR': 'devtest/fra_Latn.jsonl', 'fr-CA': 'devtest/fra_Latn.jsonl',
                                 'en': 'devtest/eng_Latn.jsonl'},
                       'pairs': [['fr-FR', 'en'], ['fr-CA', 'en']]}, f)
        with self.assertRaisesRegex(ValueError, 'fr-en'):
            bench.read_translation_reference(regional)

    def test_a_recorded_note_is_completed_pair_by_pair(self):
        """2026-12-24 (Fabien : un rapport « qui se complète au fur et à mesure des traductions ») :
        `--record --pairs` complète la note du modèle ; une paire remesurée REMPLACE ses phrases ; la
        note d'un autre jeu dont toutes les phrases sont dans la référence est reprise, ses échecs
        comptés compris ; l'empreinte suit l'ordre DÉCLARÉ des phrases, celle d'une note faite d'un
        seul passage (relecture neuve du soir : triée, elle ne se comparait plus aux notes d'avant)."""
        try:
            import sacrebleu  # noqa: F401
        except ImportError:
            self.skipTest('sacrebleu is not installed')
        from wama.common.models import ResultEvaluation
        from wama.model_manager.services import bench
        from wama.model_manager.services.internal_quality import PER_ITEM_KEY
        answers = {'Le chat dort.': 'The cat is sleeping.', 'It is raining in Paris.': 'Il pleut à Paris.'}

        class Service:
            def __init__(self, **_):
                pass

            def translate(self, text, source_lang, target_lang, **_):
                return {'ok': True, 'text': answers.get(text, 'rien')}

        entry = mock.Mock(model_key='ollama:translator', pk=11, execution='local')
        row = lambda: ResultEvaluation.objects.get(model_key='ollama:translator')  # noqa: E731
        with mock.patch('wama.common.utils.translator.TranslatorService', Service), \
                mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=False), \
                mock.patch('wama.model_manager.services.eta_estimator.record_run'), \
                mock.patch('wama.common.reports.rebuild_reports_reading') as rebuild, \
                mock.patch('wama.common.catalog.measures.dataset_of_reference',
                           side_effect=lambda name, corpus=None: 'tr_corpus' if name == 'tr_set' else ''):
            # A note of ANOTHER set, its sentences inside this reference : carried.
            ResultEvaluation.objects.create(
                app=bench.RECALL_APP, object_type=bench.TRANSLATION_OBJECT, object_id=11,
                metric=bench.TRANSLATION_METRIC, model_key='ollama:translator', value=0.5,
                direction='lower', protocol=bench.TRANSLATION_PROTOCOL, reference_name='fr_set',
                detail={PER_ITEM_KEY: {'fr-en/1': [0.0, 100.0], 'fr-en/2': [100.0, 100.0]},
                        'scores': {'fr-en': {'chrf': 50.0, 'sentences': 2}}, 'ms_per_sentence': 1000.0,
                        'failures': 1})
            bench._bench_translation(entry, self.reference, record=True, pairs=['en-fr'])
            first = row()
            self.assertEqual(1, first.detail['failures'], 'a note before the per-pair count keeps its total')
            self.assertEqual(('tr_set', 4, ['en-fr', 'fr-en']),
                             (first.reference_name, first.detail['sentences'], sorted(first.detail['scores'])))
            self.assertEqual([100.0, 100.0], first.detail[PER_ITEM_KEY]['fr-en/2'], 'carried as it was')
            self.assertEqual(['en-fr', 'fr-en'], first.detail['pairs_declared'])
            # B1 (2026-12-24) : a note of ONE family, its task — it ranks the translator's draws only.
            from wama.model_manager.services.internal_quality import FAMILIES_KEY, sole_family
            self.assertEqual({'translation': sorted(first.detail[PER_ITEM_KEY])},
                             first.detail[FAMILIES_KEY])
            self.assertEqual('translation', sole_family(first.detail))
            # 2026-12-25 : the note DECLARES its item space — its set and its judge (library, version).
            from wama.model_manager.services.internal_quality import ITEM_SPACE_KEY
            self.assertRegex(first.detail[ITEM_SPACE_KEY], r'^tr_corpus\|.*:sacrebleu:.*version:')
            rebuild.assert_called_with(bench.TRANSLATION_METRIC)
            # The pair measured again replaces its sentences, never adds to them.
            answers['Il pleut à Paris.'] = 'It is raining in Paris.'
            bench._bench_translation(entry, self.reference, record=True, pairs=['fr-en'])
            second = row()
            self.assertEqual(4, second.detail['sentences'])
            self.assertEqual([0.0, 100.0], second.detail[PER_ITEM_KEY]['fr-en/2'])
            self.assertLess(second.value, first.value)
            self.assertEqual(first.reference_sha256, second.reference_sha256,
                             'same sentences, same population : the digest is the sentences measured')
            self.assertEqual(0, second.detail['failures'], 'its pair measured again : the old total goes')
            from sacrebleu.metrics import CHRF
            chrf = CHRF()
            chrf.sentence_score('a', ['a'])
            one_pass = hashlib.sha256('\n'.join(['fr-en/1', 'fr-en/2', 'en-fr/1', 'en-fr/2']).encode('utf-8'))
            one_pass.update(f'flores_jsonl:{bench.TRANSLATION_SCORER}:{chrf.get_signature()}'.encode('utf-8'))
            self.assertEqual(one_pass.hexdigest(), second.reference_sha256,
                             'the declared order : the digest of the same sentences measured in one pass')
            self.assertEqual(['en-fr', 'fr-en'], bench.translation_pairs_in_common('tr_set'))
            # Sentences carried from a note judged by ANOTHER judge : the note declares no space (it
            # is no longer compared on common sentences), and nothing it carried is lost.
            other = dict(second.detail, **{ITEM_SPACE_KEY: 'tr_corpus|flores_jsonl:sacrebleu:version:0.1'})
            ResultEvaluation.objects.filter(pk=second.pk).update(detail=other)
            bench._bench_translation(entry, self.reference, record=True, pairs=['fr-en'])
            third = row()
            self.assertNotIn(ITEM_SPACE_KEY, third.detail)
            self.assertEqual(4, third.detail['sentences'], 'the en-fr sentences stay')
            # A recorded note is made of WHOLE pairs : a sample is refused, with or without pairs.
            for asked in ({'pairs': ['fr-en']}, {}):
                with self.assertRaisesRegex(ValueError, 'limit'):
                    bench._bench_translation(entry, self.reference, record=True, limit=1, **asked)
        # Counter-check : a note of a set this reference does NOT contain is still protected.
        ResultEvaluation.objects.filter(model_key='ollama:translator').update(
            reference_name='de_set', detail={PER_ITEM_KEY: {'de-en/1': [0.0, 100.0]}})
        with mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=False):
            with self.assertRaisesRegex(ValueError, 'de_set'):
                bench._bench_translation(entry, self.reference, record=True, pairs=['fr-en'])

    def test_the_translation_bench_draws_translators_and_measures_remote_ones_for_an_account(self):
        from wama.model_manager.models import EXECUTION_CLOUD
        from wama.model_manager.services import bench
        local = mock.Mock(is_downloaded=True, execution='local')
        remote = mock.Mock(is_downloaded=False, execution=EXECUTION_CLOUD)
        missing = mock.Mock(is_downloaded=False, execution='local')
        with mock.patch.object(bench, 'models_for_task', return_value=[local, remote, missing]) as task:
            self.assertEqual([local, remote], bench.translation_candidates('ref.json'))
            # One rule for what the bench can run (revérification du 2026-12-20 : written three times).
            self.assertEqual([local, remote], bench.ocr_candidates('ref.json'))
            self.assertEqual([local, remote], bench.runnable_for_task('ocr', secondary=True))
        self.assertEqual(('translation', 'ocr', 'ocr'), tuple(c.args[0] for c in task.call_args_list))
        self.assertTrue(task.call_args.kwargs['secondary'])
        for table in (bench.ACCOUNT_BOUND, bench.RECORDING, bench.SAMPLING, bench.GROUND_TRUTH):
            self.assertIn('translation', table)


class CodeFixBenchTest(TestCase):
    """M7 (2026-12-21, Fabien : « ok pour M7 en copie jetable, lance la mesure du code ») : real fixes
    of the history replayed in a disposable worktree — the guard red at the parent, green with the
    true fix, then a model's edits judged by the same guard. No git, no worktree here : the history
    and the attempts are given."""

    @staticmethod
    def _commit(subject='fix(x) : y', parents=('p',), files=()):
        return {'sha': 's' * 40, 'parents': list(parents), 'date': '2026-12-01T00:00:00+01:00',
                'subject': subject, 'files': list(files)}

    def test_a_task_is_one_fix_touching_one_test_file_and_one_or_two_modified_code_files(self):
        from wama.model_manager.services import code_bench as cb
        test, code, doc = ('wama/a/tests/tests_x.py', '4', '0'), ('wama/a/x.py', '3', '1'), ('docs/a.md', '1', '0')
        with mock.patch.object(cb, '_git', return_value='M\twama/a/x.py\n') as git:
            task = cb._as_task(self._commit(files=[test, code, doc]))
            self.assertEqual((['wama/a/x.py'], 'wama/a/tests/tests_x.py', 4),
                             (task['code'], task['test'], task['lines']))
            for told, commit in (
                    ('not a fix', self._commit('feat(x) : y', files=[test, code])),
                    ('a merge', self._commit(parents=('p', 'q'), files=[test, code])),
                    ('two test files', self._commit(files=[test, ('wama/a/tests.py', '1', '0'), code])),
                    ('no code', self._commit(files=[test, doc])),
                    ('three code files', self._commit(files=[test, code, ('wama/b.py', '1', '0'),
                                                              ('wama/c.py', '1', '0')])),
                    ('a manifest', self._commit(files=[test, code, ('manifests/m.json', '1', '0')])),
                    ('a migration is not code', self._commit(files=[test, ('wama/a/migrations/0001_x.py', '1', '0')]))):
                with self.subTest(told):
                    self.assertIsNone(cb._as_task(commit))
            git.return_value = 'A\twama/a/x.py\n'
            self.assertIsNone(cb._as_task(self._commit(files=[test, code])),
                              'a code file ADDED is no correction a model proposes by edits')
        self.assertEqual('wama.a.tests.tests_x', cb.guard_label('wama/a/tests/tests_x.py'))

    def test_each_tree_has_its_own_test_database_built_without_migrations(self):
        from wama.model_manager.services import code_bench as cb
        one, two = cb.tree_database('abc'), cb.tree_database('abc-ollama-m')
        self.assertNotEqual(one, two, 'two passes in parallel never share their base')
        self.assertTrue(one.startswith(cb.TEST_DATABASE) and two.startswith(cb.TEST_DATABASE))
        namespace = {}
        settings_text = cb._tree_settings(one).replace('from wama.settings import *  # noqa: F401,F403\n', '')
        settings_text = settings_text.replace('from wama.settings import DATABASES\n',
                                              "DATABASES = {'default': {'NAME': 'wama_db'}}\n")
        exec(settings_text, namespace)
        self.assertEqual({'NAME': one, 'MIGRATE': False, 'TEMPLATE': cb.TEMPLATE_DATABASE},
                         namespace['DATABASES']['default']['TEST'])
        self.assertEqual('wama_db', namespace['DATABASES']['default']['NAME'], 'the real base untouched')
        # Whatever the age of the commit replayed, its tasks and its cache stay in the process : before
        # 2026-09-29 a test under WSL sent its tasks to the production workers (revérification 2026-12-21).
        self.assertEqual(('memory://', 'cache+memory://'),
                         (namespace['CELERY_BROKER_URL'], namespace['CELERY_RESULT_BACKEND']))
        self.assertEqual('django.core.cache.backends.locmem.LocMemCache',
                         namespace['CACHES']['default']['BACKEND'])

    def test_the_tree_gets_the_env_without_the_keys_of_the_providers(self):
        from wama.model_manager.services import code_bench as cb
        env = ('DJANGO_SECRET_KEY=a\nWAMA_DB_PASSWORD=b\nANTHROPIC_API_KEY=c\nHF_TOKEN=d\n'
               'WAMA_DISCORD_TOKEN=e\nWAMA_EMAIL_PASSWORD=f\nexport X_WEBHOOK_URL=g\nWAMA_GPU_SAFE_MODE=1\n')
        self.assertEqual('DJANGO_SECRET_KEY=a\nWAMA_DB_PASSWORD=b\nWAMA_GPU_SAFE_MODE=1\n',
                         cb.tree_env_file(env))

    def _reference(self):
        root = tempfile.mkdtemp(prefix='wama_test_code_fix_')
        self.addCleanup(shutil.rmtree, root, True)
        path = os.path.join(root, 'reference.json')
        tasks = [{'id': f't{i}', 'sha': f'{i}' * 40, 'parent': 'p', 'date': f'2026-12-0{i}T00:00:00+01:00',
                  'test': 'wama/a/tests/tests_x.py', 'code': ['wama/a/x.py'], 'playable': True}
                 for i in range(1, 4)]
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'name': 'code_set', 'tasks': tasks}, f)
        return path

    def test_a_pass_is_the_share_of_failed_tasks_recorded_in_the_coding_family(self):
        from wama.common.models import ResultEvaluation
        from wama.model_manager.services import code_bench as cb
        from wama.model_manager.services.internal_quality import FAMILIES_KEY, PER_ITEM_KEY
        sample = self._reference()
        entry = mock.Mock(model_key='ilaas:m', pk=7, execution='cloud', benchmark_meta={})
        attempts = {'t1': {'ilaas:m': {'verdict': 'passed', 'seconds': 10}},
                    't2': {'ilaas:m': {'verdict': 'no_edit', 'seconds': 5}},
                    't3': {'ilaas:m': {'verdict': 'failed', 'seconds': 20}}}
        with mock.patch.object(cb, '_load_attempts', return_value=attempts), \
                mock.patch.object(cb, 'attempt_task') as attempt, \
                mock.patch('wama.model_manager.services.eta_estimator.record_run') as speed:
            measure = cb.bench_code_fix(entry, sample)
            cb.bench_code_fix(entry, sample, record=True)
            cb.bench_code_fix(entry, sample, record=True)
        attempt.assert_not_called()             # a pass already played is never replayed
        # … and its note, written again, replaced no measure.
        self.assertNotIn('earlier_measures', ResultEvaluation.objects.get(model_key='ilaas:m').detail)
        # No speed learned : the time of a task is mostly the harness's, and the unit « task » would
        # overwrite the one the model learned elsewhere (revérification 2026-12-21).
        speed.assert_not_called()
        self.assertEqual(0.6667, measure['failed_rate'])
        row = ResultEvaluation.objects.get(model_key='ilaas:m')
        self.assertEqual((0.6667, 'lower', cb.CODE_FIX_PROTOCOL, 'code_set'),
                         (row.value, row.direction, row.protocol, row.reference_name))
        self.assertEqual({cb.CODE_FAMILY: ['t1', 't2', 't3']}, row.detail[FAMILIES_KEY])
        self.assertEqual([0, 1], row.detail[PER_ITEM_KEY]['t1'])
        self.assertEqual('2026-12-02', row.detail['task_dates']['t2'], 'kept for the contamination')
        # A pass that broke (the harness, not the model) is never recorded — and never kept : it is
        # played again next time, and a second error is not written to the attempts either.
        attempts['t3']['ilaas:m'] = {'verdict': 'error', 'seconds': 1}
        ResultEvaluation.objects.all().delete()
        with mock.patch.object(cb, '_load_attempts', return_value=attempts), \
                mock.patch.object(cb, 'attempt_task', return_value={'verdict': 'error', 'seconds': 1}) as again, \
                mock.patch.object(cb, '_save_attempt') as save:
            cb.bench_code_fix(entry, sample, record=True)
        self.assertEqual(['t3'], [c.args[0]['id'] for c in again.call_args_list])
        save.assert_not_called()
        self.assertFalse(ResultEvaluation.objects.exists())

    def test_a_night_pass_starts_no_attempt_that_would_end_after_the_deadline(self):
        """Décision C8 (2026-12-21) : the code bench runs in the night window. An attempt starts only
        if its expected time (the median of those played) ends before the deadline ; the others stay
        to play (`unfinished`), nothing is recorded, and the next night resumes from the cache."""
        from datetime import datetime, timedelta, timezone
        from wama.common.models import ResultEvaluation
        from wama.model_manager.services import code_bench as cb
        sample = self._reference()
        entry = mock.Mock(model_key='ilaas:m', pk=7, execution='cloud', benchmark_meta={})
        attempts = {'t1': {'ilaas:m': {'verdict': 'passed', 'seconds': 600}}}
        soon = datetime.now(timezone.utc) + timedelta(minutes=5)
        with mock.patch.object(cb, '_load_attempts', return_value=attempts), \
                mock.patch.object(cb, 'attempt_task') as attempt:
            measure = cb.bench_code_fix(entry, sample, record=True, deadline=soon)
        attempt.assert_not_called()
        self.assertEqual((2, ['t1']), (measure['unfinished'], sorted(measure['per_item'])))
        self.assertFalse(ResultEvaluation.objects.exists(), 'an unfinished pass is never recorded')
        later = datetime.now(timezone.utc) + timedelta(hours=1)
        with mock.patch.object(cb, '_load_attempts', return_value=attempts), \
                mock.patch.object(cb, '_save_attempt'), \
                mock.patch.object(cb, 'attempt_task',
                                  return_value={'verdict': 'failed', 'seconds': 600}) as attempt:
            measure = cb.bench_code_fix(entry, sample, record=True, deadline=later)
        self.assertEqual((['t2', 't3'], 0), ([c.args[0]['id'] for c in attempt.call_args_list],
                                             measure['unfinished']))
        self.assertTrue(ResultEvaluation.objects.filter(model_key='ilaas:m').exists())
        self.assertEqual(600.0, cb.expected_seconds(attempts, 'other:model'), 'the others, else')
        self.assertEqual(float(cb.ROLE_TIMEOUT_S), cb.expected_seconds({}, 'ilaas:m'))
        # A task stopped before the call (`window`) foresees nothing (revérification 2026-12-21).
        attempts['t2'] = {'ilaas:m': {'verdict': 'window', 'seconds': 2}}
        self.assertEqual(600.0, cb.expected_seconds(attempts, 'ilaas:m'))

    def test_a_task_validated_before_the_scope_check_is_checked_again(self):
        """Revérification 2026-12-21: e417d16565dc was validated before the role's scope was checked —
        the role refused it for every model (`assistant_engine.py` > 60 000 numbered characters), an
        error that blocked any recording. Re-read, a refused task leaves the playable ones."""
        from wama.model_manager.services import code_bench as cb
        task = {'id': 't1', 'parent': 'p', 'sha': 's', 'test': 'wama/a/tests/tests_x.py', 'playable': True}
        tree = mock.MagicMock()
        tree.__enter__.return_value = tree
        with mock.patch.object(cb, 'DisposableTree', return_value=tree), \
                mock.patch.object(cb, 'scope_refusal', return_value='x.py fait 124104 caractères'):
            refused = cb.recheck_scope(task)
        with mock.patch.object(cb, 'DisposableTree', return_value=tree), \
                mock.patch.object(cb, 'scope_refusal', return_value=''):
            kept = cb.recheck_scope(task)
        self.assertFalse(refused['playable'])
        self.assertIn('124104', refused['reason'])
        self.assertEqual((True, True), (kept['playable'], kept[cb.SCOPE_CHECKED]))

    def test_a_local_timeout_is_replayed_once_and_an_error_leaves_the_pass_unfinished(self):
        """Revérification 2026-12-21: a local timeout also covers the load and Ollama's queue — kept as
        `timeout`, replayed at the next pass, and only a SECOND one fails the model. Until then, like
        an error, the task is still to play: the pass is unfinished, so the night entry is forgotten
        and resumed (an unfinished-but-ended pass waited `ENTRY_RETRY_DAYS`)."""
        from wama.common.models import ResultEvaluation
        from wama.model_manager.services import code_bench as cb
        sample = self._reference()
        entry = mock.Mock(model_key='ollama:m', pk=7, execution='local', benchmark_meta={})
        attempts = {'t1': {'ollama:m': {'verdict': 'passed', 'seconds': 10}},
                    't2': {'ollama:m': {'verdict': 'failed', 'seconds': 10}}}
        saved = {}
        with mock.patch.object(cb, '_load_attempts', return_value=attempts), \
                mock.patch.object(cb, '_save_attempt', side_effect=lambda t, m, r: saved.update({t: r})), \
                mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=False), \
                mock.patch.object(cb, 'attempt_task', return_value={'verdict': 'timeout', 'seconds': 900}):
            first = cb.bench_code_fix(entry, sample, record=True)
        self.assertEqual(('timeout', 1), (saved['t3']['verdict'], first['unfinished']))
        self.assertFalse(ResultEvaluation.objects.exists(), 'a pending timeout is never recorded')
        attempts['t3'] = {'ollama:m': saved['t3']}
        with mock.patch.object(cb, '_load_attempts', return_value=attempts), \
                mock.patch.object(cb, '_save_attempt', side_effect=lambda t, m, r: saved.update({t: r})), \
                mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=False), \
                mock.patch.object(cb, 'attempt_task', return_value={'verdict': 'timeout', 'seconds': 900}):
            second = cb.bench_code_fix(entry, sample, record=True)
        self.assertEqual(('no_answer', 0), (saved['t3']['verdict'], second['unfinished']))
        self.assertTrue(ResultEvaluation.objects.filter(model_key='ollama:m').exists())
        # An error is still to play: counted unfinished, never recorded.
        ResultEvaluation.objects.all().delete()
        attempts['t3'] = {}
        with mock.patch.object(cb, '_load_attempts', return_value=attempts), \
                mock.patch.object(cb, '_save_attempt'), \
                mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=False), \
                mock.patch.object(cb, 'attempt_task', return_value={'verdict': 'error', 'seconds': 1}):
            third = cb.bench_code_fix(entry, sample, record=True)
        self.assertEqual(1, third['unfinished'])
        self.assertFalse(ResultEvaluation.objects.exists())

    def test_a_guard_that_did_not_run_is_an_error_of_the_harness_not_of_the_model(self):
        from wama.model_manager.services import code_bench as cb
        task = {'id': 't1', 'parent': 'p', 'code': ['wama/a/x.py'], 'test': 'wama/a/tests/tests_x.py',
                'sha': 's'}
        tree = mock.MagicMock()
        tree.__enter__.return_value = tree
        for told, guard, verdict in (
                ('the base was not created', (False, 'django.db.utils.OperationalError: no base'), 'error'),
                ('an edit broke the import : it ran', (False, 'Ran 1 test in 0.1s\nFAILED (errors=1)'), 'failed'),
                ('stopped at its delay', (False, f'{cb.TIMEOUT_MARK} 1200 s dépassé'), 'failed'),
                ('green', (True, 'Ran 1 test\nOK'), 'passed')):
            tree.run_guard.return_value = guard
            with self.subTest(told), mock.patch.object(cb, 'DisposableTree', return_value=tree), \
                    mock.patch.object(cb, 'shown_scope', return_value=['wama/a/x.py']), \
                    mock.patch.object(cb.subprocess, 'run', return_value=mock.Mock(
                        returncode=0, stdout='[task] → wama-dev-ai/outputs/task_x.json\n'
                                             '[task] verdict : clean\n', stderr='')) as run, \
                    mock.patch.object(cb, 'repo_root', return_value=Path('/r')):
                self.assertEqual(verdict, cb.attempt_task(task, 'ilaas:m')['verdict'])
                # 2026-12-24 : the bench MEASURES the named model — the development floor, which
                # refuses a named model below it, must not stop the measure that would place it.
                from wama.common.services.development_models import ROLE_MEASURES_ENV
                role_call = next(c for c in run.call_args_list if '--model' in c.args[0])
                self.assertEqual('1', role_call.kwargs['env'][ROLE_MEASURES_ENV])


    def test_a_local_model_is_refused_under_the_gpu_safe_mode(self):
        from wama.model_manager.services import code_bench as cb
        entry = mock.Mock(model_key='ollama:m', pk=8, execution='local', benchmark_meta={})
        with mock.patch('wama.common.services.resource_governor.gpu_safe_mode', return_value=True):
            with self.assertRaisesRegex(RuntimeError, 'WAMA_GPU_SAFE_MODE'):
                cb.bench_code_fix(entry, self._reference())

    def test_the_code_bench_is_wired_like_the_other_benches(self):
        from wama.model_manager.models import EXECUTION_CLOUD, ModelTask
        from wama.model_manager.services import bench
        from wama.model_manager.services import code_bench as cb
        for table in (bench.ACCOUNT_BOUND, bench.RECORDING, bench.SAMPLING, bench.GROUND_TRUTH):
            self.assertIn(cb.CODE_FIX_TASK, table)
        self.assertEqual(cb.CODE_FIX_TASK, bench.REPLAY[cb.CODE_FIX_OBJECT])
        # Replayed by the per-task measures, at NIGHT only (décision C8 of Fabien, 2026-12-21 : « file
        # de nuit ») : the replay is open. The deadline of the night reaches every bench that knows how
        # to stop (2026-12-28 : the reading of pages ran on for hours after it), and those alone.
        with mock.patch.object(bench, 'benchmark_reference', return_value=self._reference()):
            _limit, _threshold, reason = bench.replay_options(cb.CODE_FIX_TASK, 'code_set', [{}])
        self.assertEqual('', reason)
        self.assertIn(cb.CODE_FIX_TASK, bench.NIGHT_REPLAY)
        until = mock.sentinel.deadline
        with mock.patch.object(bench, 'run_bench') as run, \
                mock.patch.object(bench, 'benchmark_reference', return_value='ref'):
            for protocol in (cb.CODE_FIX_TASK, ModelTask.OCR.value, ModelTask.TRANSLATION.value):
                bench.replay(protocol, 'a_set', 'ollama:m', deadline=until)
                self.assertIs(until, run.call_args.kwargs['deadline'], protocol)
            self.assertEqual({cb.CODE_FIX_TASK}, set(bench.NIGHT_REPLAY), 'the others enter by day too')
            bench.replay(bench.ModelTask.UPSCALE.value, 'div2k', 'enhancer:m', deadline=until)
            self.assertNotIn('deadline', run.call_args.kwargs, 'a short bench gets no deadline')
        self.assertEqual(ModelTask.TEXT_GENERATION.value, bench.MODEL_TASK_OF[cb.CODE_FIX_TASK])
        local = mock.Mock(execution='local')
        remote = mock.Mock(execution=EXECUTION_CLOUD)
        with mock.patch.object(bench, 'runnable_for_task', return_value=[local, remote]) as runnable:
            self.assertEqual([local], cb.code_fix_candidates('ref.json'),
                             'a remote model enters by being NAMED, never by default')
        self.assertEqual(ModelTask.TEXT_GENERATION.value, runnable.call_args.args[0])

    def test_a_local_window_is_sized_to_the_context_and_a_too_small_one_fails_the_model(self):
        """2026-12-21 : 19 attempts of two local models out of 20 broke on the window of the roles
        (16 384 tokens — Ollama refused the prompt or answered empty). The window of the CALL follows the
        context shown, bounded by the model's ; a context the model cannot read fails the MODEL."""
        from wama.model_manager.services import code_bench as cb
        windows = {'ollama:big': 262144 * 4 * 0.6, 'ollama:small': 8192 * 4 * 0.6, 'ilaas:m': None}
        with mock.patch('wama.common.services.assistant_engine._window_chars', side_effect=windows.get):
            ctx, refusal = cb.window_for('ollama:big', 100000)
            self.assertEqual('', refusal)
            self.assertGreaterEqual(ctx, 100000 / cb.CHARS_PER_TOKEN + cb.ANSWER_TOKENS)
            self.assertEqual((16384, ''), cb.window_for('ollama:big', 1000), 'never below the roles')
            self.assertIn('fenêtre du modèle', cb.window_for('ollama:small', 100000)[1])
            self.assertEqual((0, ''), cb.window_for('ilaas:m', 100000), 'a remote model keeps its own')
        per_item = {}
        task = {'id': 't1', 'parent': 'p', 'code': ['wama/a/x.py'], 'test': 'wama/a/tests/tests_x.py', 'sha': 's'}
        tree = mock.MagicMock()
        tree.__enter__.return_value = tree
        with mock.patch.object(cb, 'DisposableTree', return_value=tree), \
                mock.patch.object(cb, 'shown_scope', return_value=['wama/a/x.py']), \
                mock.patch.object(cb, 'role_context', return_value=(100000, '')), \
                mock.patch.object(cb, 'window_for', return_value=(0, 'trop long')), \
                mock.patch.object(cb.subprocess, 'run') as run, \
                mock.patch.object(cb, 'repo_root', return_value=Path('/r')):
            per_item = cb.attempt_task(task, 'ollama:small')
        run.assert_not_called()
        self.assertEqual('window', per_item['verdict'])

    def test_a_spent_budget_fails_a_local_model_and_a_relayed_answer_is_no_ones(self):
        """2026-12-21 probe : gemma4:12b thought to the end of its window and answered nothing, on 37
        tasks out of 37 ; qwen3.8 reached the role's delay on 5. As errors they were replayed at every
        pass and the model could never be ranked : a local model that spends its budget FAILS. A remote
        timeout stays an error (a provider cut), and an answer written by a RELAY (`role_utils._relay`)
        is not the measured model's — an error, never credited to it."""
        import subprocess

        from wama.model_manager.services import code_bench as cb
        root = Path(tempfile.mkdtemp(prefix='wama_test_code_fix_relay_'))
        self.addCleanup(shutil.rmtree, root, True)
        (root / 'out.json').write_text(json.dumps({'relayed': [{'model': 'other'}]}), encoding='utf-8')
        task = {'id': 't1', 'parent': 'p', 'code': ['wama/a/x.py'], 'test': 'wama/a/tests/tests_x.py', 'sha': 's'}
        tree = mock.MagicMock()
        tree.__enter__.return_value = tree

        def attempt(model_key, returncode, log):
            done = subprocess.CompletedProcess([], returncode, stdout=log, stderr='')
            with mock.patch.object(cb, 'DisposableTree', return_value=tree), \
                    mock.patch.object(cb, 'shown_scope', return_value=['wama/a/x.py']), \
                    mock.patch.object(cb, 'role_context', return_value=(1000, '')), \
                    mock.patch.object(cb, 'window_for', return_value=(0, '')), \
                    mock.patch.object(cb.subprocess, 'run', return_value=done), \
                    mock.patch.object(cb, 'repo_root', return_value=root):
                return cb.attempt_task(task, model_key)['verdict']

        from wama.common.utils.llm_utils import EMPTY_RESPONSE_ERROR
        # Answered WITHOUT text is the model's, whatever the provider — the rule of the assistant and
        # of `llm_gateway_check.probe_outcome` (revérification 2026-12-21: one constant, not two).
        self.assertEqual('no_answer', attempt('ollama:m', 1, f'RuntimeError: ollama : {EMPTY_RESPONSE_ERROR}'))
        self.assertEqual('no_answer', attempt('ilaas:m', 1, f'RuntimeError: ilaas : {EMPTY_RESPONSE_ERROR}'))
        # A local timeout also covers the load and Ollama's queue: kept to be replayed once.
        # The text is the one the call WRITES (`llm_utils.local_error_text`), not a copy of it.
        from wama.common.utils.llm_utils import local_error_text
        late = local_error_text('m', type('ReadTimeout', (Exception,), {})('timed out'))
        self.assertEqual('timeout', attempt('ollama:m', 1, f'RuntimeError: ollama : {late}'))
        self.assertEqual('error', attempt('ilaas:m', 1, 'RuntimeError: ilaas : timed out'),
                         'a remote timeout may be a provider cut')
        relay_cut = f'[role_utils] ilaas sature — relais UNE fois : ollama:x\nRuntimeError: ollama : {late}'
        self.assertEqual('error', attempt('ilaas:m', 1, relay_cut),
                         "the local relay of a remote model spent ITS budget, not the remote model's")
        relay_empty = f'RuntimeError: ollama (relais de ilaas) : {EMPTY_RESPONSE_ERROR}'
        self.assertEqual('error', attempt('ilaas:m', 1, relay_empty), 'a relay answered, not the model')
        self.assertEqual('error', attempt('ollama:m', 1, 'Traceback : database is locked'),
                         'anything else stays the harness')
        self.assertEqual('error', attempt('ilaas:m', 0, '[task] → out.json\n[task] verdict : clean'),
                         'a relayed answer is not the measured model')

    def test_a_reference_whose_tasks_change_is_not_rewritten_under_the_same_name(self):
        """Rebuilt a month later, the sliding window gave other tasks under the same name : models ranked
        on the old one no longer compare (revérification 2026-12-21). Every task validated stays."""
        from io import StringIO

        from django.core.management import call_command
        from django.test import override_settings
        from wama.model_manager.services import code_bench as cb
        base = tempfile.mkdtemp(prefix='wama_test_code_fix_base_')
        self.addCleanup(shutil.rmtree, base, True)
        reference = self._reference()                         # t1, t2, t3
        old = {'id': 't0', 'date': '2026-11-01T00:00:00+01:00', 'playable': True}
        os.makedirs(os.path.join(base, 'logs', 'code_bench'))
        with open(os.path.join(base, 'logs', 'code_bench', 'validation.json'), 'w', encoding='utf-8') as f:
            json.dump({'t0': old}, f)                          # validated a month ago, out of today's window
        new = {'id': 't4', 'date': '2026-12-04T00:00:00+01:00', 'playable': True, 'seconds': 1,
               'test': 'wama/a/tests/tests_x.py'}
        with override_settings(BASE_DIR=base), \
                mock.patch.object(cb, 'candidate_tasks', return_value=[new]), \
                mock.patch.object(cb, 'validate_task', return_value=new), \
                mock.patch.object(cb, 'recheck_scope',
                                  side_effect=lambda t: {**t, cb.SCOPE_CHECKED: True}) as recheck, \
                mock.patch('wama.model_manager.services.bench.benchmark_reference', return_value=reference):
            out = StringIO()
            call_command('build_code_bench', stdout=out)
            self.assertIn('non réécrite', out.getvalue())
            # A task validated before the scope check is read again, once (revérification 2026-12-21).
            self.assertEqual(['t0', 't4'], sorted(c.args[0]['id'] for c in recheck.call_args_list))
            with open(reference, encoding='utf-8') as f:
                self.assertEqual(['t1', 't2', 't3'], [t['id'] for t in json.load(f)['tasks']])
            call_command('build_code_bench', rewrite=True, stdout=StringIO())
        with open(reference, encoding='utf-8') as f:
            self.assertEqual(['t4', 't0'], [t['id'] for t in json.load(f)['tasks']], 'the old one is kept')

    def test_the_command_says_the_tasks_passed(self):
        from io import StringIO

        from django.core.management import call_command
        from wama.model_manager.management.commands import bench as command
        from wama.model_manager.services import code_bench as cb
        measure = {'model': 'ilaas:m', 'error': None, 'outputs': 3, 'mean_confidence': None,
                   'inference_s': 35.0, 'vram_gb': None, 'saturated': False, 'failed_rate': 0.6667,
                   'verdicts': {'t1': 'passed', 't2': 'no_edit', 't3': 'failed'}}
        out = StringIO()
        with mock.patch.dict(command.CANDIDATES, {cb.CODE_FIX_TASK: lambda media: ['ilaas:m']}), \
                mock.patch.object(command, 'run_bench', return_value=[measure]):
            call_command('bench', task=cb.CODE_FIX_TASK, media=self._reference(), stdout=out)
        text = out.getvalue()
        self.assertIn('taches reussies 1/3  [failed 1  no_edit 1  passed 1]', text)
        self.assertNotIn('rappel', text)


class ContainmentCountsTest(SimpleTestCase):
    """The recall bench on containers (moved here from `tests_detection_ensemble`, 2026-10-12 :
    a test of the bench is part of the bench, not a consumer of it)."""

    def test_a_near_container_is_found_when_a_detection_centre_falls_in_it(self):
        from wama.common.utils import detections as dets
        from wama.model_manager.services.bench import containment_counts
        ref = {'min_height': 45, 'containers': [
            [[0, 0, 100, 60], [200, 0, 260, 30]],       # near, far
            [[0, 0, 100, 60]]]}
        doc = dets.new_document(media='video', width=64, height=48, fps=10, frame_count=5,
                                engine='x', models=[], classes=['plate'])
        dets.add(doc, 0, [dets.detection(box=[40, 40, 50, 46], label='plate'),
                          dets.detection(box=[300, 100, 310, 104], label='plate')])
        self.assertEqual({'near': 2, 'found': 1, 'missed': 1, 'detections': 2, 'inside': 1},
                         containment_counts(doc, ref))


class ReferenceTest(SimpleTestCase):

    def test_the_reference_points_at_the_native_annotation_by_relative_paths(self):
        from wama.model_manager.services.bench import read_boxes_reference
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        os.makedirs(os.path.join(root, 'sources', 'wider', 'images'))
        with open(os.path.join(root, 'sources', 'wider', 'gt.txt'), 'w') as f:
            f.write(WIDER)
        bench = os.path.join(root, 'benchmarks', 'faces')
        os.makedirs(bench)
        with open(os.path.join(bench, 'reference.json'), 'w') as f:
            json.dump({'class': 'face', 'format': 'wider_face',
                       'images': '../../sources/wider/images',
                       'annotations': '../../sources/wider/gt.txt'}, f)
        # The whole tree MOVES : the reference still resolves.
        moved = root + '_moved'
        shutil.move(root, moved)
        self.addCleanup(shutil.rmtree, moved, True)
        ref = read_boxes_reference(os.path.join(moved, 'benchmarks', 'faces', 'reference.json'))
        self.assertEqual(3, len(ref['entries']))
        self.assertTrue(ref['images'].startswith(moved))


class SpeedClockTest(SimpleTestCase):
    """The CLEAN processing time : the medium is read from a local copy made off the clock, the
    first pass warms the model up and is not counted."""

    def test_only_the_detection_calls_after_the_warm_up_are_counted(self):
        from wama.model_manager.services import bench
        source = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, source, True)
        path = os.path.join(source, 'a.JPG')
        with open(path, 'wb') as f:
            f.write(b'jpeg')
        seen = []
        detectors = mock.Mock()
        detectors.detect.side_effect = lambda **kw: seen.append(kw['media_path']) or {}
        clock = bench._SpeedClock()
        ticks = iter([0.0, 0.25, 1.0, 1.5])            # two counted calls : 0.25 s then 0.5 s
        with mock.patch.object(bench.time, 'perf_counter', side_effect=lambda: next(ticks)):
            for _ in range(2):
                clock.detect(detectors, path, classes2blur=['face'])
        folder = clock.folder
        clock.close()
        self.assertEqual(3, len(seen), 'one warm-up pass, then one pass per image')
        self.assertTrue(all(p.startswith(folder) and p.endswith('.jpg') for p in seen),
                        'the detector reads the LOCAL copy, never the share')
        self.assertEqual((2, 375.0), (clock.count, clock.ms_per_item()))
        self.assertEqual(250.0, clock.ms_per_item(3), 'a video : divided by its images')
        self.assertFalse(os.path.exists(folder))

    def test_the_clean_time_goes_to_the_common_eta_loop(self):
        """No speed store of its own : seconds per image under the CATALOGUE key, like the
        tokens of an LLM bench — where the slider of every app reads it."""
        from wama.model_manager.services import bench
        clock = bench._SpeedClock()
        clock.total, clock.count = 0.75, 2
        with mock.patch('wama.model_manager.services.eta_estimator.record_run') as record:
            self.assertEqual(375.0, clock.record('anonymizer:yolo:f.pt'))
        record.assert_called_once_with('anonymizer:yolo:f.pt', size=2, unit='image',
                                       process_seconds=0.75)
        clock.close()
        empty = bench._SpeedClock()
        with mock.patch('wama.model_manager.services.eta_estimator.record_run') as record:
            self.assertIsNone(empty.record('anonymizer:yolo:f.pt'))
        record.assert_not_called()
        empty.close()


class DetectorSetTest(SimpleTestCase):

    def test_the_models_are_loaded_once_for_many_media(self):
        from wama.common.services import detection_ensemble
        from wama.common.utils import detections as dets
        yolo = mock.Mock()
        yolo.return_value.detect.return_value = dets.new_document(media='image', width=8, height=8)
        with mock.patch.object(detection_ensemble, 'engine_of', return_value='ultralytics'), \
                mock.patch('wama.common.backends.anonymize.Anonymize', yolo):
            detectors = detection_ensemble.DetectorSet([{'model_key': 'anonymizer:yolo:f.pt',
                                                         'path': '/w/f.pt'}])
            for k in range(5):
                detectors.detect(media_path=f'/in/{k}.jpg', classes2blur=['face'])
        self.assertEqual(1, yolo.call_count)
        self.assertEqual(1, yolo.return_value.load_model.call_count)
        self.assertEqual(5, yolo.return_value.detect.call_count)


class OpenVocabularyCandidatesTest(SimpleTestCase):
    """2026-11-24 (`ROADMAP §17quater` A.3) : the concept router gives what no dedicated detector
    covers to a model that READS a description — so a recall bench measures those too, the class
    of the reference given to them as their description (the path the router takes)."""

    def _model(self, key, task, classes=(), inputs=('work_file',)):
        from types import SimpleNamespace
        return SimpleNamespace(model_key=key, name=key, local_path='', capabilities={
            'task': task, 'classes': list(classes), 'inputs_required': list(inputs)})

    def test_a_model_that_reads_a_description_is_a_candidate_and_gets_the_class_as_prompt(self):
        from wama.model_manager.services import bench
        face = self._model('a:face', 'detect', ['face'])
        coco = self._model('a:coco', 'detect', ['car'])
        sam3 = self._model('a:sam3', 'segment', inputs=('work_file', 'prompt'))
        locate = self._model('h:locate', 'zero-shot-object-detection', inputs=('work_file', 'prompt'))
        by_task = {'detect': [face, coco], 'segment': [sam3],
                   'zero-shot-object-detection': [locate]}
        with mock.patch.object(bench, 'models_for_task', side_effect=lambda t: by_task.get(t, [])):
            self.assertEqual(['a:face', 'a:sam3', 'h:locate'],
                             [m.model_key for m in bench._class_candidates('face')])
        self.assertEqual('face', bench._bench_descriptor(sam3, 'face')['prompt'])
        self.assertNotIn('prompt', bench._bench_descriptor(face, 'face'),
                         'a class detector keeps its classes, no description')
