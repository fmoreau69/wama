"""⚑ ortho_correction côté serveur — la bascule CHOISIT, le serveur et le JS appliquent la MÊME chose.

Jusqu'au 2026-09-28 la correction ortho n'était appliquée qu'à l'AFFICHAGE (`_applyOrthoCorrection`) :
le tracking, les marquages et la prédiction lisaient la trace brute alors que la bascule se disait
`compute`. Et sa tâche ne calculait rien bascule OFF. Gardé ici : l'application au point d'accès
unique (`ego_pose.effective_gps_track`), le miroir JS (exécuté dans V8 sur le fichier SERVI), et la
règle « jamais la correction sur elle-même » pour les calculs qui la fondent.
⚠ `py_mini_racer` n'est que dans venv_win : le test du miroir SKIPPE sous venv_linux.
"""
import inspect
import json
from pathlib import Path
from types import SimpleNamespace

from django.conf import settings
from django.test import SimpleTestCase

from wama_lab.cam_analyzer.utils.ego_pose import apply_ortho_correction, effective_gps_track

GPS = [{'ts': 10.0, 'lat': 43.6188, 'lon': 7.0751, 'heading': 0.0},
       {'ts': 20.0, 'lat': 43.6190, 'lon': 7.0751, 'heading': 0.0},
       {'ts': 30.0, 'lat': 43.6192, 'lon': 7.0751, 'heading': 0.0}]
ANCHORS = [{'ts': 10.0, 'de_m': -3.0, 'dn_m': 1.0, 'n': 4, 'alpha': 1.0},
           {'ts': 30.0, 'de_m': -1.0, 'dn_m': 0.0, 'n': 2, 'alpha': 1.0}]


def _session(on):
    return SimpleNamespace(gps_track=GPS, config={'features': {'ortho_correction': on, 'shuttle_filter': False,
                                                               'lane_map_recalage': False}},
                           results_summary={'ortho_correction': {'anchors': ANCHORS}})


class OrthoToggleTest(SimpleTestCase):
    def test_off_returns_the_track_untouched(self):
        self.assertIs(effective_gps_track(_session(False)), GPS)

    def test_on_moves_the_positioning_track(self):
        out = effective_gps_track(_session(True))
        self.assertAlmostEqual((out[0]['lon'] - GPS[0]['lon']) * 111320 * 0.7243, -3.0, delta=0.01)
        self.assertAlmostEqual((out[0]['lat'] - GPS[0]['lat']) * 111320, 1.0, delta=0.01)
        self.assertEqual(out[0]['lat_preortho'], GPS[0]['lat'])

    def test_the_measure_and_the_lane_computation_read_the_track_without_it(self):
        self.assertIs(effective_gps_track(_session(True), ortho=False), GPS)
        self.assertIs(effective_gps_track(_session(True), lane_map=False), GPS)


class SelfCorrectionTest(SimpleTestCase):
    def test_world_markings_are_placed_without_the_ortho_correction(self):
        # le recalage ortho MESURE sur ces marquages : les placer corrigés lui ferait mesurer un
        # résidu, et la correction suivante oscillerait
        from wama_lab.cam_analyzer.utils import marking_world
        self.assertIn('effective_gps_track(session, ortho=False)', inspect.getsource(marking_world))

    def test_the_correction_is_computed_whatever_the_toggle(self):
        from wama_lab.cam_analyzer import tasks
        src = inspect.getsource(tasks.compute_ortho_correction_task)
        self.assertNotIn("get('ortho_correction'", src)
        self.assertIn("mark_completed(session, 'ortho_correction'", src)


class AbeamAnchorsTest(SimpleTestCase):
    """⚑ abeam_anchors (2026-12-23, accord de Fabien) : la correction prend ses ancres là où la navette est
    AU NIVEAU d'un passage piéton (`marking_control`, `pose_along`) — un passage par ancre, à l'instant de
    ses images au niveau du passage, au cap de la pose à cet instant ; seulement les passages qui disent
    leur incertitude (mesuré sur ENA_CASA : ceux qui ne la disaient pas contredisaient la caméra avant)."""

    @staticmethod
    def _session(lines):
        return SimpleNamespace(gps_track=GPS, config={'features': {'shuttle_filter': False,
                                                                   'lane_map_recalage': False}},
                               results_summary={'marking_control': {'windows_with_ortho': 2, 'pose_along': {
                                   'gps': {'passes': lines}, 'lane': {'passes': []}}}})

    def test_each_pass_that_says_its_uncertainty_becomes_an_anchor_in_the_shape_the_correction_reads(self):
        from wama_data.functions.driving.trajectory_offset import decompose_passes
        from wama_lab.cam_analyzer.utils.ortho_markings import abeam_correction_passes
        lines = [{'pass': '0', 'frames': 5, 'offset_m': 2.0, 'sigma_m': 0.4, 't_p50': 20.0},
                 {'pass': '1', 'frames': 2, 'offset_m': -1.0, 'sigma_m': None, 't_p50': 25.0}]
        passes, report = abeam_correction_passes(self._session(lines))
        self.assertEqual(passes, [{'key': '0', 'ts': 20.0, 'heading_deg': 0.0, 'along_m': 2.0, 'n': 5,
                                   'sigma_m': 0.4}])
        self.assertEqual((report['source'], report['track'], report['windows'], report['measured'],
                          report['skipped']), ('abeam', 'gps', 2, 1, {'1': 'sans incertitude'}),
                         "la pose recalée par la voie n'est mesurée que si ⚑ lane_map_recalage la sert")
        # le contrat de `decompose_passes` est tenu : la forme se lit telle quelle
        self.assertEqual(decompose_passes(passes)['camera']['n_passes'], 1)

    def test_without_the_camera_control_it_says_what_to_run(self):
        from wama_lab.cam_analyzer.utils.ortho_markings import abeam_correction_passes
        passes, report = abeam_correction_passes(self._session([]))
        self.assertEqual(passes, [])
        self.assertIn('Contrôle des caméras', report['reason'])

    def test_the_task_reads_its_anchors_by_the_toggles(self):
        from wama_lab.cam_analyzer import tasks
        src = inspect.getsource(tasks.compute_ortho_correction_task)
        self.assertIn("abeam = enabled(session, 'abeam_anchors')", src)
        self.assertIn("ortho_correction_anchors(session, abeam, abeam and enabled(session, "
                      "'abeam_front_fallback'))", src)


class CorrectionAnchorsTest(SimpleTestCase):
    """`tasks.ortho_correction_anchors` joué sur des mesures doubles (2026-12-23, revérification) : sous
    ⚑ abeam_anchors, les ancres au niveau ; sous ⚑ abeam_front_fallback en plus, celles de la caméra avant
    là seulement où aucune ancre au niveau n'atteint — calculées par le MÊME chemin que sans ⚑ abeam_anchors
    — et le contrôle par la caméra avant toujours sur les SEULES ancres au niveau."""

    ABEAM = [{'key': '1', 'ts': 100.0, 'heading_deg': 0.0, 'along_m': 2.0, 'n': 5, 'sigma_m': 0.3},
             {'key': '2', 'ts': 500.0, 'heading_deg': 180.0, 'along_m': -1.0, 'n': 5, 'sigma_m': 0.3}]
    # la caméra avant : '1' et '2' au niveau des ancres au niveau, '4' à 30 s de '1' (atteint), '3' à
    # 200 s de chacune (non atteint)
    FRONT = [{'key': '1', 'ts': 102.0, 'heading_deg': 0.0, 'along_m': 1.0, 'n': 8},
             {'key': '2', 'ts': 498.0, 'heading_deg': 180.0, 'along_m': -0.5, 'n': 8},
             {'key': '3', 'ts': 300.0, 'heading_deg': 0.0, 'along_m': 2.5, 'n': 8},
             {'key': '4', 'ts': 130.0, 'heading_deg': 180.0, 'along_m': 0.0, 'n': 8}]

    def _run(self, abeam, fallback_on, front_reason=None):
        from unittest import mock
        from wama_lab.cam_analyzer import tasks
        seen = []

        def measure(session, anchors=None):
            seen.append(anchors)
            if front_reason:
                return [], {'windows': 0, 'reason': front_reason}
            shift = 0.1 if anchors else 0.0
            return [dict(p, along_m=p['along_m'] + shift) for p in self.FRONT], {'windows': 4}

        session = SimpleNamespace(intersection_windows=[{'lat': 43.6, 'lon': 7.07}] * 5)
        with mock.patch('wama_lab.cam_analyzer.utils.ortho_markings.abeam_correction_passes',
                        return_value=(self.ABEAM, {'windows': 2})), \
                mock.patch('wama_lab.cam_analyzer.utils.ortho_markings.measure_passes', side_effect=measure), \
                mock.patch('wama_data.functions.geo.ign_vector.sky_mask_at',
                           return_value={'available': True, 'mean_deg': 6.0}):
            return tasks.ortho_correction_anchors(session, abeam, fallback_on), seen

    def test_without_the_fallback_the_abeam_anchors_alone_and_no_mask(self):
        built, seen = self._run(True, False)
        self.assertEqual([a['ts'] for a in built['anchors']], [100.0, 500.0])
        self.assertEqual(built['masks'], {})
        self.assertNotIn('fallback', built['report'])
        self.assertEqual(built['report']['front_check']['passes'], 2)
        self.assertEqual(seen[-1], built['anchors'], "le contrôle mesure sous les ancres au niveau")

    def test_the_fallback_takes_the_front_anchor_only_where_no_abeam_anchor_reaches(self):
        without, _ = self._run(True, False)
        built, seen = self._run(True, True)
        off, _ = self._run(False, False)
        self.assertEqual([a['ts'] for a in built['anchors']], [100.0, 300.0, 500.0])
        fb = built['report']['fallback']
        self.assertEqual((fb['anchors'], fb['windows'], fb['reason'], fb['separable']), (1, ['3'], None, True))
        self.assertEqual(built['masks'], {'3': 6.0}, "seul le masque du passage repris")
        # même chemin que sans ⚑ abeam_anchors : l'ancre reprise est celle de la caméra avant seule
        self.assertIn(built['anchors'][1], off['anchors'])
        # médiane de la caméra avant 0,5 m : le passage '3' garde 2,0 m, atténué de moitié (6° de ciel bouché)
        self.assertEqual(fb['passes'], [{'key': '3', 'ts': 300.0, 'along_m': 2.0, 'shift_m': 1.0,
                                         'alpha': 0.5}])
        self.assertEqual(built['report']['front_check'], without['report']['front_check'],
                         "le contrôle reste sur les seules ancres au niveau")
        self.assertEqual(len(seen[-1]), 2)

    def test_a_failed_front_measure_is_said_not_taken_for_nothing_to_do(self):
        from wama_lab.cam_analyzer.tasks import ortho_correction_message
        built, _ = self._run(True, True, front_reason='pas de caméra avant')
        fb = built['report']['fallback']
        self.assertEqual((fb['anchors'], fb['reason']), (0, 'pas de caméra avant'))
        msg = ortho_correction_message(built['dec'], built['report'], 0, 2, 2)
        self.assertIn('repli par la caméra avant impossible : pas de caméra avant', msg)
        self.assertNotIn('aucun passage laissé', msg)


class JsMirrorTest(SimpleTestCase):
    def test_the_display_applies_exactly_what_the_server_applies(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        from wama_lab.cam_analyzer.tests.tests_overlay_js import extract_function
        src = (Path(settings.BASE_DIR) / 'staticfiles/cam_analyzer/js/index.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval('var camFeat = {ortho_correction: true}; var orthoCorrection = {anchors: %s};'
                 % json.dumps(ANCHORS))
        ctx.eval(extract_function(src, '_orthoOffsetAt'))
        ctx.eval(extract_function(src, '_applyOrthoCorrection'))
        track = GPS + [{'ts': 15.0, 'lat': 43.6189, 'lon': 7.0751}]
        js = json.loads(ctx.eval('JSON.stringify(_applyOrthoCorrection(%s))' % json.dumps(track)))
        py = apply_ortho_correction(track, ANCHORS)
        for a, b in zip(js, py):
            self.assertAlmostEqual(a['lat'], b['lat'], places=9)
            self.assertAlmostEqual(a['lon'], b['lon'], places=9)
