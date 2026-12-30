"""Géométrie des caméras LATÉRALES (2026-10-02) — champ cohérent avec l'image, orientation mesurée.

Mesuré sur ENA_CASA : le couple saisi 97° H × 53° V (fiche F1015) donnait deux focales sur la vidéo
384×244 ; le sténopé à 53° V fait ~76° H. Et les orientations saisies ±75° valent ~67,5° (droite)
et ~−77,5° (gauche), mesurées par le mouvement connu (`known_motion_yaw`) avec la caméra avant en
contrôle — doublons de jonction 35 → 24, relais ratés 33 → 22 (`CAM_ANALYZER_CHANGELOG.md`).
"""
import json
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, RequestFactory

from wama_lab.cam_analyzer import views
from wama_lab.cam_analyzer.utils.camera_intrinsics import (apply_yaw_control, measured_yaw,
                                                           straight_windows, YAW_CONTROL_MAX_DEG)
from wama_lab.cam_analyzer.utils.prediction_adapter import (camera_yaw_map, configured_yaw_map,
                                                            square_pixel_fov)

SID = '00000000-0000-0000-0000-00000000fa11'


class SquarePixelFovTest(SimpleTestCase):

    def test_one_field_sets_the_other_through_the_image_proportions(self):
        self.assertAlmostEqual(square_pixel_fov(384, 244, fov_v=53.0)[0], 76.25, delta=0.05)
        self.assertAlmostEqual(square_pixel_fov(408, 244, fov_v=53.0)[0], 79.6, delta=0.05)
        h, v = square_pixel_fov(384, 248, fov_h=75.7)
        self.assertAlmostEqual(v, 53.3, delta=0.1)      # le couple MESURÉ de la caméra avant
        self.assertAlmostEqual(square_pixel_fov(384, 244, fov_h=h)[0], h, delta=0.01)

    def test_the_datasheet_pair_is_not_one_focal(self):
        """97° H ↔ 53° V : sur 384×244, 53° V impose ~76° H — pas 97°."""
        self.assertGreater(abs(square_pixel_fov(384, 244, fov_v=53.0)[0] - 97.0), 15.0)

    def test_nothing_without_an_image_size(self):
        self.assertIsNone(square_pixel_fov(None, 244, fov_v=53.0))
        self.assertIsNone(square_pixel_fov(384, 244))


class CameraFovEndpointTest(SimpleTestCase):

    def _post(self, body):
        req = RequestFactory().post(f'/x/{SID}/camera-yaw/', data=json.dumps(body),
                                    content_type='application/json')
        req.user = SimpleNamespace(is_authenticated=True, id=1)
        cams = [SimpleNamespace(position='right', width=384, height=244),
                SimpleNamespace(position='left', width=408, height=244)]
        session = SimpleNamespace(id=SID, config={}, cameras=SimpleNamespace(all=lambda: cams),
                                  save=lambda **k: None)
        with mock.patch.object(views, 'get_object_or_404', return_value=session):
            resp = views.set_camera_yaw(req, SID)
        return resp, session

    def test_the_vertical_field_gives_each_side_camera_its_own_horizontal(self):
        resp, s = self._post({'camera_yaw': {'right': 67.5}, 'camera_fov': {'right': {'v': 53}, 'left': {'v': 53}}})
        self.assertEqual(resp.status_code, 200)
        self.assertAlmostEqual(s.config['camera_fov']['right']['h'], 76.25, delta=0.05)
        self.assertAlmostEqual(s.config['camera_fov']['left']['h'], 79.6, delta=0.05)
        self.assertEqual(s.config['camera_fov']['right']['v'], 53.0)

    def test_an_incoherent_pair_is_refused(self):
        resp, s = self._post({'camera_fov': {'right': {'h': 97, 'v': 53}}})
        self.assertEqual(resp.status_code, 400)
        self.assertNotIn('camera_fov', s.config)

    def test_a_coherent_pair_is_kept(self):
        resp, s = self._post({'camera_fov': {'right': {'h': 76.2, 'v': 53}}})
        self.assertEqual(resp.status_code, 200)
        self.assertAlmostEqual(s.config['camera_fov']['right']['h'], 76.25, delta=0.05)


def _measures(front_yaw=-0.5, front_measured=True, right_measured=True):
    return {'front': {'yaw_deg': front_yaw, 'measured': front_measured},
            'right': {'yaw_deg': 67.6, 'measured': right_measured},
            'left': {'yaw_deg': -77.4, 'measured': True},
            'rear': {'yaw_deg': 178.0, 'measured': True}}


class YawControlTest(SimpleTestCase):

    def test_side_cameras_are_applicable_when_the_front_control_holds(self):
        m = _measures()
        ctl = apply_yaw_control(m, 0.0)
        self.assertTrue(ctl['ok'])
        self.assertTrue(m['right']['applicable'] and m['left']['applicable'])
        self.assertFalse(m['front']['applicable'], "l'avant est le contrôle, jamais corrigé")
        self.assertFalse(m['rear']['applicable'], "l'arrière n'a pas été confronté aux doublons")

    def test_a_failed_control_rejects_every_side_camera(self):
        m = _measures(front_yaw=YAW_CONTROL_MAX_DEG + 1.0)
        self.assertFalse(apply_yaw_control(m, 0.0)['ok'])
        self.assertFalse(m['right']['applicable'] or m['left']['applicable'])
        m = _measures(front_measured=False)
        self.assertFalse(apply_yaw_control(m, 0.0)['ok'])
        self.assertFalse(m['left']['applicable'])

    def test_a_flat_side_measurement_is_not_applied(self):
        m = _measures(right_measured=False)
        apply_yaw_control(m, 0.0)
        self.assertFalse(m['right']['applicable'])
        self.assertTrue(m['left']['applicable'])


class MeasuredYawFlagTest(SimpleTestCase):

    def _session(self, on, applicable=True):
        rs = {'camera_intrinsics': {'right': {'mount_yaw': {'yaw_deg': 67.6, 'applicable': applicable}}}}
        return SimpleNamespace(config={'camera_yaw': {'right': 75.0}, 'features': {'measured_camera_yaw': on}},
                               results_summary=rs)

    def test_the_measured_yaw_replaces_the_typed_one_only_under_the_flag(self):
        self.assertEqual(camera_yaw_map(self._session(True))['right'], 67.6)
        self.assertEqual(camera_yaw_map(self._session(False))['right'], 75.0)
        self.assertEqual(configured_yaw_map(self._session(True))['right'], 75.0)

    def test_a_non_applicable_measure_changes_nothing(self):
        s = self._session(True, applicable=False)
        self.assertIsNone(measured_yaw(s, 'right'))
        self.assertEqual(camera_yaw_map(s)['right'], 75.0)

    def test_the_flag_is_off_by_default(self):
        from wama_lab.cam_analyzer.utils.features import FEATURES
        flag = {f.key: f for f in FEATURES}['measured_camera_yaw']
        self.assertFalse(flag.default)
        self.assertEqual(flag.scope, 'hybrid')   # la page l'applique aux cônes et aux objets non suivis

    def test_the_js_mirror_reads_the_effective_yaw(self):
        from pathlib import Path
        from django.conf import settings
        src = (Path(settings.BASE_DIR) / 'wama_lab' / 'cam_analyzer' / 'static' / 'cam_analyzer'
               / 'js' / 'index.js').read_text(encoding='utf-8')
        self.assertIn("camFeat.measured_camera_yaw && measuredYaw[p] != null", src)
        self.assertIn("_drawCam(cp, camGeo[cp].yaw)", src)
        self.assertNotIn("_drawCam(cp, camYaw[cp])", src)


class StraightWindowsTest(SimpleTestCase):

    def test_straight_driving_gives_windows_and_a_turn_does_not(self):
        import math
        rows, e, n = [], 0.0, 0.0
        for i in range(400):
            t = i * 0.5
            h = 0.0 if t < 100 else min(90.0, 9.0 * (t - 100))
            rows.append((t, e, n, h))
            e += 2.0 * math.sin(math.radians(h)); n += 2.0 * math.cos(math.radians(h))
        w = straight_windows(rows)
        self.assertTrue(w)
        for t0, t1, turn in w:
            self.assertLess(abs(turn), 4.0)
            self.assertFalse(100.0 < t1 and t0 < 110.0, (t0, t1))


class LensDistortionTest(SimpleTestCase):
    """Distorsion des latérales (2026-10-03) : modèle radial INVERSE, et plancher de la calibration."""

    def test_the_inverse_model_is_monotonic_up_to_the_image_corner(self):
        """Brown-Conrady à k1 = −0,42 ne représentait aucun point au-delà de r = 0,59 : les bords
        (r ≈ 0,8) devenaient du bruit. Le modèle inverse est explicite et croissant."""
        from wama_lab.cam_analyzer.utils.ground_projection import undistort_radial_inverse
        fx, cx, cy = 244.6, 192.0, 122.0
        xs = [undistort_radial_inverse(u, 122.0, 0.7, fx, fx, cx, cy)[0] for u in range(192, 385, 8)]
        self.assertTrue(all(b > a for a, b in zip(xs, xs[1:])))
        self.assertEqual(undistort_radial_inverse(300.0, 50.0, 0.0, fx, fx, cx, cy), (300.0, 50.0))

    def test_the_measured_left_value_matches_the_datasheet_edge_angle(self):
        """k = 0,5 sur la gauche (408 px, 79,6° au centre) redonne ~97° de bord à bord : la fiche F1015."""
        import math
        from wama_lab.cam_analyzer.utils.ground_projection import undistort_radial_inverse
        fx = 204.0 / math.tan(math.radians(79.64) / 2)
        u = undistort_radial_inverse(408.0, 122.0, 0.5, fx, fx, 204.0, 122.0)[0]
        self.assertAlmostEqual(2 * math.degrees(math.atan((u - 204.0) / fx)), 97.0, delta=2.0)

    def test_the_ground_calibration_declines_to_explain_a_minority(self):
        """Le coût moyennait sur les seuls immobiles restés à portée : écarter les autres le faisait baisser
        (4 voitures sur 24 retenues, étalement 0,09 m)."""
        from pathlib import Path
        from django.conf import settings
        src = (Path(settings.BASE_DIR) / 'wama_lab' / 'cam_analyzer' / 'utils'
               / 'homography_estimator.py').read_text(encoding='utf-8')
        self.assertIn('if len(spreads) < max(3, (len(obs) + 1) // 2):', src)

    def test_the_switch_is_declared_off_and_feeds_the_geometry(self):
        from wama_lab.cam_analyzer.utils.features import FEATURES
        f = {x.key: x for x in FEATURES}['lens_distortion']
        self.assertFalse(f.default)
        cfg = {'camera_distortion': {'left': 0.5}, 'features': {'lens_distortion': True}}
        from wama_lab.cam_analyzer.utils.prediction_adapter import camera_geometry
        self.assertEqual(camera_geometry(SimpleNamespace(config=cfg))['left']['k1'], 0.5)
        cfg['features']['lens_distortion'] = False
        self.assertEqual(camera_geometry(SimpleNamespace(config=cfg))['left']['k1'], 0.0)

    def test_the_measured_distortion_replaces_the_entry_when_the_measure_is_clear(self):
        """⚑ measured_lens_distortion (2026-10-06) : la distorsion des lignes droites, pour les QUATRE
        caméras ; une mesure sans minimum net laisse la saisie en vigueur."""
        from wama_lab.cam_analyzer.utils.features import FEATURES
        from wama_lab.cam_analyzer.utils.prediction_adapter import camera_geometry
        self.assertFalse({x.key: x for x in FEATURES}['measured_lens_distortion'].default)
        rs = {'camera_intrinsics': {'front': {'plumb_line': {'k': 0.4, 'clear': True}},
                                    'left': {'plumb_line': {'k': 0.9, 'clear': False}}}}
        cfg = {'camera_distortion': {'left': 0.5}, 'features': {'lens_distortion': True,
                                                                 'measured_lens_distortion': True}}
        geo = camera_geometry(SimpleNamespace(config=cfg, results_summary=rs))
        self.assertEqual(geo['front']['k1'], 0.4)     # mesurée, nette : appliquée (saisie : aucune)
        self.assertEqual(geo['left']['k1'], 0.5)      # mesure sans verdict : la saisie reste
        self.assertEqual(geo['rear']['k1'], 0.0)      # ni mesure ni saisie
        cfg['features']['measured_lens_distortion'] = False
        geo = camera_geometry(SimpleNamespace(config=cfg, results_summary=rs))
        self.assertEqual(geo['front']['k1'], 0.0)

    def test_the_camera_pass_measures_the_distortion_of_the_four_cameras(self):
        import inspect
        from wama_lab.cam_analyzer.utils import camera_intrinsics as ci
        src = inspect.getsource(ci.measure_camera_intrinsics)
        self.assertIn("['plumb_line'] = res", src)
        self.assertIn('for pos in YAW_MEASURABLE:', src)
        self.assertEqual(set(ci.YAW_MEASURABLE), {'front', 'rear', 'left', 'right'})


class CalibrationGeometryTest(SimpleTestCase):
    """La calibration sol retient la géométrie de caméra avec laquelle elle est faite ; une autre en service la
    rend PÉRIMÉE (2026-10-07 : basculer ⚑ measured_lens_distortion gardait des tangages de l'ancienne)."""

    def _session(self, k_left):
        from wama_lab.cam_analyzer.utils.homography_estimator import calibration_geometry
        from wama_lab.cam_analyzer.utils.prediction_adapter import camera_geometry
        cfg = {'camera_distortion': {'left': 0.5}, 'features': {'lens_distortion': True}}
        geo = camera_geometry(SimpleNamespace(config=cfg))
        cfg['ground_calib'] = {'left': {'pitch_deg': 15.5, 'height_m': 2.3,
                                        'geometry': calibration_geometry(geo['left'])},
                               'rear': {'pitch_deg': 19.0, 'height_m': 2.3}}       # ancienne : sans géométrie
        cfg['camera_distortion']['left'] = k_left
        return SimpleNamespace(config=cfg)

    def test_a_calibration_made_with_the_geometry_in_service_is_current(self):
        from wama_lab.cam_analyzer.utils.homography_estimator import stale_calibrations
        self.assertEqual(stale_calibrations(self._session(0.5)), ['rear'])     # seule l'ancienne, sans géométrie

    def test_a_changed_distortion_makes_the_calibration_stale(self):
        from wama_lab.cam_analyzer.utils.homography_estimator import stale_calibrations
        self.assertEqual(stale_calibrations(self._session(0.53)), ['left', 'rear'])

    def test_the_tracking_recalibrates_a_stale_calibration(self):
        import inspect
        from wama_lab.cam_analyzer import tasks
        from wama_lab.cam_analyzer.utils.tracking_inputs import prepare_tracking_inputs
        self.assertIn('prepare_tracking_inputs(', inspect.getsource(tasks._run_global_tracking))
        src = inspect.getsource(prepare_tracking_inputs)
        self.assertIn('_stale = stale_calibrations(session)', src)
        # la règle est sortie dans `ground_calib_refresh_needed` (⚑ stable_ground_calib, 2026-12-23) : une
        # géométrie changée recalibre, la bascule cochée ou non
        from wama_lab.cam_analyzer.utils.homography_estimator import ground_calib_refresh_needed
        self.assertIn('ground_calib_refresh_needed(_gc, _desired, _stale,', src)
        for keep in (False, True):
            self.assertTrue(ground_calib_refresh_needed({'left': {'source': 'homographie'}}, 'homographie',
                                                        ['left'], keep_fallbacks=keep))
        from wama_lab.cam_analyzer.utils import homography_estimator as he
        self.assertIn("'geometry': r.get('geometry')", inspect.getsource(he.store_ground_calib))
        self.assertEqual(inspect.getsource(he.estimate_camera).count("'geometry': calibration_geometry(geo)"), 2)


#: Le CAS DE CONTRÔLE de toute formule géométrique (`CAM_ANALYZER_CHANGELOG.md`, procédure de non-régression) :
#: caméra avant d'ENA_CASA, image 6176 (t = 514,67 s), trois voitures — boîte (px) et distance écrite à
#: l'annotation (m, champ vertical supposé de 60°). Il vivait dans la session `8cecc4a6` ; recopié ici le
#: 2026-12-30, avant le retrait de cette session.
REFERENCE_IMAGE = (384, 248)
REFERENCE_CARS = {
    537: {'bbox': [204.2, 78.1, 236.3, 91.8], 'distance_m': 23.52},
    499: {'bbox': [1.8, 88.3, 74.1, 122.9], 'distance_m': 9.31},
    546: {'bbox': [148.5, 74.3, 158.7, 82.4], 'distance_m': 39.77},
}
#: L'homographie que SAM3 avait tirée d'un passage piéton : celle qui a été DÉBRANCHÉE (`43cf064`).
REJECTED_HOMOGRAPHY = [[0.07000660792863922, -0.008792497069167038, -1.9999999999996143],
                       [0.07803794719552849, -0.17287094986939994, 40.03928801777236],
                       [0.021228391889291938, 0.0043962485345825884, 1.0]]


class ReferenceFrameTest(SimpleTestCase):
    """Image 6176 : où les trois voitures sont placées, et ce qui avait fait écarter l'homographie."""

    def _placed(self, track):
        """Position dans le repère de la navette (droite, avant), par la hauteur de boîte — la voie du TTC."""
        from wama_lab.cam_analyzer.utils.prediction_adapter import camera_geometry, cam_to_vehicle, pinhole_ego
        geo = camera_geometry(SimpleNamespace(config={}))['front']
        ego = pinhole_ego(REFERENCE_CARS[track], *REFERENCE_IMAGE, fov_h_deg=geo['fov_h'],
                          dist_scale=geo['dist_scale'], k1=geo['k1'])
        return ego and cam_to_vehicle(*ego, geo['yaw'], geo['mount'])

    def test_the_cars_land_where_the_reference_says(self):
        right, ahead = self._placed(537)
        self.assertAlmostEqual(right, 4.8, delta=0.1)      # valeurs écrites au journal (`43cf064`)
        self.assertAlmostEqual(ahead, 27.6, delta=0.1)
        right, ahead = self._placed(546)
        self.assertAlmostEqual(right, -11.1, delta=0.1)    # à gauche dans l'image, à gauche au sol
        self.assertAlmostEqual(ahead, 43.5, delta=0.1)     # plus petite que 537, donc plus loin

    def test_a_car_cut_by_the_image_edge_has_no_position(self):
        """499 touche le bord gauche (x = 1,8 px) : son centre est faux. Le journal lui donnait −10,7 m avant
        que la boîte coupée ne soit écartée."""
        self.assertIsNone(self._placed(499))

    def test_the_rejected_homography_still_shows_why_it_was_rejected(self):
        """Elle met 546 à DROITE et ne sépare 537 de 546 que de 1,4 m en profondeur, contre 16 m par la
        hauteur de boîte : une formule neuve qui rend ces valeurs a repris la calibration écartée."""
        from wama_lab.cam_analyzer.utils.ground_projection import GroundProjector
        projector = GroundProjector({'homography': REJECTED_HOMOGRAPHY}, REFERENCE_IMAGE)
        found = {k: projector.distances_for_bbox(car['bbox'])['ground_xy'] for k, car in REFERENCE_CARS.items()}
        self.assertEqual(found, {537: [2.075, 6.803], 499: [-0.181, 9.274], 546: [1.737, 8.173]})
        self.assertGreater(found[546][0], 0)
        self.assertLess(self._placed(546)[0], 0)
        self.assertGreater(self._placed(546)[1] - self._placed(537)[1], 10 * (found[546][1] - found[537][1]))
