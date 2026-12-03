"""La géométrie du rig expose la focale VERTICALE — et le plan de sol par profondeur s'en sert.

`camera_geometry` calculait déjà le FOV V réel (pour `dist_scale`) sans le rendre ; depuis le
2026-09-28 il l'expose, et `estimate_ground_plane_ph` déprojette avec fx ET fy du rig au lieu de
la focale unique estimée par le modèle (Depth Pro l'estime ~2× trop grande sur ce rig).
"""
import inspect
from types import SimpleNamespace

from django.test import SimpleTestCase

from wama_lab.cam_analyzer.utils import depth_estimator
from wama_lab.cam_analyzer.utils.prediction_adapter import CAMERA_FOV_V, camera_geometry


class RigVerticalFovTest(SimpleTestCase):
    def test_camera_geometry_exposes_the_real_vertical_fov(self):
        geo = camera_geometry(SimpleNamespace(config={}))
        for pos, fov_v in CAMERA_FOV_V.items():
            self.assertEqual(geo[pos]['fov_v'], fov_v)

    def test_a_session_override_of_the_vertical_fov_is_honoured(self):
        geo = camera_geometry(SimpleNamespace(config={'camera_fov': {'left': {'v': 53.0}}}))
        self.assertEqual(geo['left']['fov_v'], 53.0)
        self.assertEqual(geo['right']['fov_v'], CAMERA_FOV_V['right'])

    def test_the_depth_ground_plane_deprojects_with_both_focals(self):
        # Garde par lecture de source : le calcul lit la base (DepthFrame), hors de portée d'un
        # test sans données ; on garde que la focale verticale ARRIVE à la déprojection.
        src = inspect.getsource(depth_estimator.ground_plane_from_stored_depth)
        self.assertIn("geo['fov_v']", src)
        self.assertIn('focal_y_px=focal_y_px', src)


class RigCameraHeightTest(SimpleTestCase):
    def test_camera_geometry_exposes_the_reference_height(self):
        from wama_lab.cam_analyzer.utils.prediction_adapter import CAMERA_HEIGHT_M
        geo = camera_geometry(SimpleNamespace(config={}))
        for pos, h in CAMERA_HEIGHT_M.items():
            self.assertEqual(geo[pos]['height_m'], h)

    def test_a_measured_height_overrides_the_estimate(self):
        geo = camera_geometry(SimpleNamespace(config={'camera_height': {'front': 2.27}}))
        self.assertEqual(geo['front']['height_m'], 2.27)
        self.assertEqual(geo['rear']['height_m'], 2.4)


class DepthModelChoiceTest(SimpleTestCase):
    def test_the_session_uses_the_engine_default_unless_it_names_a_known_model(self):
        from wama.common.backends.depth_engine import DEFAULT_DEPTH_MODEL
        self.assertEqual(depth_estimator.depth_model_for(SimpleNamespace(config={})), DEFAULT_DEPTH_MODEL)
        self.assertEqual(depth_estimator.depth_model_for(
            SimpleNamespace(config={'depth_model': 'depthpro'})), 'depthpro')
        self.assertEqual(depth_estimator.depth_model_for(
            SimpleNamespace(config={'depth_model': 'inconnu'})), DEFAULT_DEPTH_MODEL)

    def test_maps_stored_before_the_model_was_recorded_are_depth_pro(self):
        self.assertEqual(depth_estimator.stored_depth_model(SimpleNamespace(results_summary={})), 'depthpro')
        self.assertEqual(depth_estimator.stored_depth_model(
            SimpleNamespace(results_summary={'depth_model': 'zoedepth-kitti'})), 'zoedepth-kitti')


class StoredMapUnitTest(SimpleTestCase):
    """2026-12-03 — the engine corrects ZoeDepth's bound (10 → 80 m) : its maps are eight times larger. A
    session analysed before, after, or INTERRUPTED in between must give the same road and the same metres."""

    W, H, FOV_H, FOV_V, PITCH = 192, 124, 73.7, 51.7, 12.0

    def setUp(self):
        import tempfile
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def _session(self, bounds):
        """A road seen from 2.4 m, its map 0.5x too long under the corrected bound ; one map per bound
        (None : written before the maps said theirs), each contact in the unit of ITS image."""
        import math
        import os

        import numpy as np
        from wama.common.backends.depth_engine import DEPTH_MODELS
        fy = self.H / (2 * math.tan(math.radians(self.FOV_V) / 2))
        rows = np.arange(self.H)[:, None] - self.H / 2
        angle = np.arctan(rows / fy) + math.radians(self.PITCH)
        z = np.where(angle > 0.12, 2.4 / np.sin(np.maximum(angle, 0.12)) * np.cos(np.arctan(rows / fy)), 60.0)
        corrected = np.repeat(z / 0.5, self.W, axis=1)
        road = [{'type': 'road_mask', 'polygon': [[0, 80], [self.W, 80], [self.W, self.H], [0, self.H]]}]
        frames = []
        for n, bound in enumerate(bounds):
            path = os.path.join(self.folder.name, f'{n}.npz')
            unit = (bound or 10.0) / DEPTH_MODELS['zoedepth-kitti']['max_depth']
            extra = {} if bound is None else {'max_depth': np.float32(bound)}
            np.savez_compressed(path, depth=(corrected * unit).astype(np.float16), **extra)
            frames.append(SimpleNamespace(frame_number=n, depth_path=path, focal_px=None))
        contact = lambda bound: {                                                            # noqa: E731
            'bbox': [1, 1, 2, 2], 'distance_m': 10.0, 'depth_distance_m': 20.0 * (bound or 10.0) / 80.0,
            **({'depth_max_m': bound} if bound else {})}

        class Rows(list):
            filter = order_by = lambda self, *a, **k: self
            values_list = lambda self, *a, **k: list(self)                                  # noqa: E731

        cam = SimpleNamespace(
            position='front', width=self.W, height=self.H, depth_frames=Rows(frames),
            detections=Rows([(f.frame_number, road + [contact(b)]) for f, b in zip(frames, bounds)]))
        summary = {'depth_model': 'zoedepth-kitti'}
        return SimpleNamespace(
            config={'camera_fov': {'front': {'h': self.FOV_H, 'v': self.FOV_V}}}, results_summary=summary,
            cameras=SimpleNamespace(all=lambda: [cam], filter=lambda **k: SimpleNamespace(first=lambda: cam)))

    def test_the_road_and_the_distances_do_not_depend_on_the_age_of_the_maps(self):
        seen = {}
        for name, bounds in {'before': [None] * 4, 'after': [80.0] * 4,
                             'interrupted': [80.0, None, 80.0, None]}.items():
            session = self._session(bounds)
            plane = depth_estimator.ground_plane_from_stored_depth(session, 'front')
            self.assertNotIn('skipped', plane, name)
            report = depth_estimator.depth_distance_report(session, scales={'front': plane['scale']})
            seen[name] = plane
            with self.subTest(name=name):
                self.assertAlmostEqual(self.PITCH, plane['pitch_deg'], delta=0.3)
                self.assertAlmostEqual(0.5, plane['scale'], delta=0.02)
                self.assertLess(report['disagree_pinhole_m'], 0.4, 'the contact, anchored : 10 m')
        self.assertEqual(seen['before']['n_inliers'], seen['after']['n_inliers'])

    def test_a_map_says_the_bound_it_was_written_under(self):
        import numpy as np
        from unittest import mock
        with mock.patch('wama_lab.cam_analyzer.models.depth_output_dir', return_value=self.folder.name):
            path = depth_estimator._save_depth_map(None, 3, np.full((4, 4), 16.0), 100.0, 80.0)
            read = lambda bound: float(depth_estimator._load_depth_map(                     # noqa: E731
                SimpleNamespace(depth_path=path), bound)[0, 0])
            self.assertEqual([16.0, 16.0, 8.0], [read(None), read(80.0), read(40.0)])
            path = depth_estimator._save_depth_map(None, 4, np.full((4, 4), 16.0), 100.0, None)
            self.assertEqual(16.0, read(80.0), 'a model without bound : its map is not proportional to one')


class WindowSamplingTest(SimpleTestCase):
    """Profondeur à ~N images/s DANS les fenêtres d'intersection (2026-09-28)."""

    ROWS = [(n, n / 12.0) for n in range(12 * 60)]          # 60 s de vidéo à 12 images/s
    WINDOWS = [{'t_enter': 10.0, 't_exit': 20.0}, {'t_enter': 40.0, 't_exit': 45.0}]

    def test_the_rate_is_held_inside_each_window(self):
        fns = depth_estimator.frames_in_windows(self.ROWS, self.WINDOWS, 2.0)
        times = [fn / 12.0 for fn in fns]
        self.assertEqual(len([t for t in times if 10 <= t <= 20]), 21)   # 10 s à 2/s, bornes incluses
        self.assertEqual(len([t for t in times if 40 <= t <= 45]), 11)
        self.assertTrue(all(b - a >= 0.5 - 1e-6 for a, b in zip(times, times[1:])))

    def test_nothing_is_sampled_outside_the_windows(self):
        fns = depth_estimator.frames_in_windows(self.ROWS, self.WINDOWS, 2.0)
        self.assertTrue(all(10 <= fn / 12.0 <= 20 or 40 <= fn / 12.0 <= 45 for fn in fns))

    def test_zero_or_no_window_disables_and_a_bad_value_falls_back(self):
        self.assertEqual(depth_estimator.frames_in_windows(self.ROWS, self.WINDOWS, 0), [])
        self.assertEqual(depth_estimator.frames_in_windows(self.ROWS, [], 2.0), [])
        self.assertEqual(depth_estimator.depth_window_fps(SimpleNamespace(config={})), 2.0)
        self.assertEqual(depth_estimator.depth_window_fps(SimpleNamespace(config={'depth_window_fps': 0})), 0.0)
        self.assertEqual(depth_estimator.depth_window_fps(SimpleNamespace(config={'depth_window_fps': 'x'})), 2.0)


class ProjectionUsesEffectiveVerticalFovTest(SimpleTestCase):
    """Le projecteur sol et la calibration lisent le champ VERTICAL de `camera_geometry` (2026-10-02).

    Ils relisaient la table du rig (31° aux latérales) en la combinant au champ HORIZONTAL effectif
    (97°, surchargé par la session) : focales incohérentes, objets latéraux placés ×1,8 trop loin
    (G4813 : 6,6 m projetés, 3,7 m vrais)."""

    def _session(self, fov):
        cam = SimpleNamespace(width=384, height=248)
        return SimpleNamespace(
            config={'camera_fov': {'right': fov},
                    'ground_calib': {'right': {'pitch_deg': 11.5, 'height_m': 2.3}}},
            cameras=SimpleNamespace(filter=lambda **k: SimpleNamespace(first=lambda: cam)))

    def test_the_ground_projector_follows_the_session_vertical_fov(self):
        from wama_lab.cam_analyzer.utils.prediction_adapter import ground_projector_for
        near = []
        for v in (31.0, 53.0):
            s = self._session({'h': 97.0, 'v': v})
            gp = ground_projector_for(s, 'right', camera_geometry(s)['right'])
            near.append(gp.project(192, 181)[1])
        # même ligne d'image : un champ vertical plus large = une focale plus courte = plus près
        self.assertLess(near[1], near[0] * 0.75)

    def test_the_calibration_search_reads_the_same_field(self):
        from wama_lab.cam_analyzer.utils import homography_estimator
        src = inspect.getsource(homography_estimator.estimate_camera)
        self.assertIn("fov_v = geo.get('fov_v')", src)
