"""La calibration sol se juge sur les immobiles COMPACTS, pas sur les garés (2026-10-01).

Sous ⚑ parked_off_road, les garés sont qualifiés hors chaussée — 1433 à 1694 objets, observés à 19 m —
et la calibration y mesurait 2,7 à 7,8 m d'étalement : toutes les caméras rejetées, placement 100 %
pinhole. Sur les compacts (115 à 155 objets, 13 m) : 0,64 à 1,45 m, toutes acceptées.
"""
import inspect

from django.test import SimpleTestCase

from wama_lab.cam_analyzer.utils import multicam_tracker
from wama_lab.cam_analyzer.utils.homography_estimator import calibration_reference


class CalibrationReferenceTest(SimpleTestCase):
    def test_the_compact_reference_wins_over_the_parked_vehicles(self):
        rs = {'calibration_reference_gids': [3, 4], 'stationary_global_tracks': [1, 2, 3, 4, 5]}
        self.assertEqual(calibration_reference(rs), {3, 4})

    def test_an_empty_reference_is_a_measure_not_a_missing_value(self):
        """Aucun immobile compact : la calibration n'a rien sur quoi se juger — elle ne doit pas
        retomber en silence sur les garés, qui sont précisément la population qui la fausse."""
        rs = {'calibration_reference_gids': [], 'stationary_global_tracks': [1, 2]}
        self.assertEqual(calibration_reference(rs), set())

    def test_a_tracking_older_than_the_reference_falls_back_on_parked_vehicles(self):
        self.assertEqual(calibration_reference({'stationary_global_tracks': [7]}), {7})
        self.assertEqual(calibration_reference(None), set())

    def test_the_compactness_gates_run_whatever_the_parked_rule(self):
        """La référence est remplie AVANT la branche « hors voies », qui sort de la boucle."""
        src = inspect.getsource(multicam_tracker.annotate_global_tracks)
        gate = src.index('def _compactness_gate')
        loop = src[src.index('for gid, hist in track_hist.items():', gate):]
        self.assertLess(loop.index('calibration_reference.append(gid)'),
                        loop.index('if _footprint is not None:'))
        self.assertIn("'calibration_reference_gids': calibration_reference", src)

    def test_the_placement_metric_measures_the_same_population_as_the_calibration(self):
        src = inspect.getsource(multicam_tracker.annotate_global_tracks)
        block = src[src.index('_pos_by_stat = '):src.index('placement_spread = track_position_spread')]
        self.assertIn('calibration_reference', block)
        self.assertNotIn('_stat_set', block)


class OrthoPerPassMeasureTest(SimpleTestCase):
    """Mesure PAR PASSAGE du recalage ortho (2026-10-01) : ce qu'elle rend est rangé tel quel dans
    `results_summary` — un flottant numpy y casserait l'écriture JSON."""

    def test_the_measure_casts_projected_values_to_python_floats(self):
        src = inspect.getsource(__import__(
            'wama_lab.cam_analyzer.utils.ortho_markings', fromlist=['measure_passes']).measure_passes)
        self.assertIn('delta = float(map_near - min(pts))', src)
        self.assertIn('stamps.append(float(tg))', src)

    def test_the_correction_pass_measures_per_pass_not_per_place(self):
        from wama_lab.cam_analyzer import tasks
        # le calcul des ancres vit dans `ortho_correction_anchors` depuis le 2026-12-23 (un seul chemin
        # pour les ancres de la caméra avant, avec ou sans ⚑ abeam_anchors) ; la tâche l'appelle
        self.assertIn('ortho_correction_anchors(session', inspect.getsource(tasks.compute_ortho_correction_task))
        src = inspect.getsource(tasks.ortho_correction_anchors)
        self.assertIn('measure_passes(session)', src)
        self.assertIn('decompose_passes(passes)', src)
        self.assertIn('reach_s=PASS_REACH_S', src)
        self.assertNotIn('decompose(rec)', src)


class OrthoCorrectionMessageTest(SimpleTestCase):
    """La ligne de console ne doit jamais faire échouer la passe APRÈS l'enregistrement des ancres
    (2026-10-01 : `dec['camera']['de_m']`, ancien format, avait fait passer la passe en échec)."""

    def _dec(self, separable=True):
        from wama_data.functions.driving.trajectory_offset import decompose_passes
        hs = (8.0, 180.0) if separable else (8.0, 9.0)
        return decompose_passes([{'key': str(i), 'ts': 100.0 * i, 'heading_deg': h, 'along_m': a, 'n': 10}
                                 for i, (h, a) in enumerate(zip(hs, (1.2, -0.8)))])

    def test_with_anchors(self):
        from wama_lab.cam_analyzer.tasks import ortho_correction_message
        from wama_data.functions.driving.trajectory_offset import build_anchors, correction_report
        dec = self._dec()
        rep = correction_report(build_anchors([{}, {}], dec, reach_s=60.0))
        msg = ortho_correction_message(dec, rep, 0, 2, 14)
        self.assertIn('2/14 passages mesurés', msg)
        self.assertIn('le long de la marche', msg)
        self.assertIn('atténuation moyenne', msg)
        # ⚑ abeam_anchors (2026-12-23) : la part commune est celle de la navette, les ancres pèsent
        # entier, et le contrôle indépendant par la caméra avant est dit
        rep.update(source='abeam', front_check={'passes': 7, 'sd_before_m': 1.19, 'sd_after_m': 0.53})
        msg = ortho_correction_message(dec, rep, 0, 2, 14)
        self.assertIn('navette au niveau du passage piéton', msg)
        self.assertIn('part commune à tous les passages (antenne, montage des caméras, latence)', msg)
        self.assertIn('à poids entier', msg)
        self.assertNotIn('atténuation', msg)
        self.assertIn('sur 7 passages ancrés : dispersion 1.19 m sans correction → 0.53 m avec', msg)
        self.assertNotIn('caméra avant (fenêtres', msg, "aucun repli dit sans ⚑ abeam_front_fallback")
        # ⚑ abeam_front_fallback (2026-12-23) : les passages repris par la caméra avant sont nommés, et
        # leur atténuation dite — même quand aucun n'en avait besoin
        rep['fallback'] = {'anchors': 2, 'windows': ['9', '25'], 'camera_along_m': 0.19,
                           'passes': [{'shift_m': 0.27}, {'shift_m': 1.46}]}
        msg = ortho_correction_message(dec, rep, 2, 2, 14)
        self.assertIn('dont 2 passages sans ancre au niveau, corrigés par la caméra avant (fenêtres 9, 25, '
                      'de 0.3 à 1.5 m, atténués par le masque de ciel, 2 masques satellite)', msg)
        # la caméra avant ne pouvait rien reprendre : la raison est dite, pas « aucun passage laissé »
        rep['fallback'] = {'anchors': 0, 'windows': [], 'separable': False, 'reason': None}
        self.assertIn("repli par la caméra avant impossible : ses passages sont d'un seul sens",
                      ortho_correction_message(dec, rep, 0, 2, 14))
        rep['fallback'] = {'anchors': 0, 'windows': [], 'camera_along_m': 0.19}
        self.assertIn('aucun passage laissé sans ancre au niveau', ortho_correction_message(dec, rep, 0, 2, 14))
        # passages au niveau d'un seul sens : la correction de repli est dite, pas « aucune correction »
        one_way = self._dec(separable=False)
        rep['fallback'] = {'anchors': 2, 'windows': ['9', '25'], 'camera_along_m': 0.19}
        self.assertNotIn('indiscernables', ortho_correction_message(one_way, rep, 2, 2, 14))

    def test_without_anchor_or_separability_it_still_speaks(self):
        from wama_lab.cam_analyzer.tasks import ortho_correction_message
        from wama_data.functions.driving.trajectory_offset import correction_report
        self.assertIn('aucune ancre', ortho_correction_message(self._dec(), correction_report([]), 0, 2, 14))
        self.assertIn('indiscernables', ortho_correction_message(self._dec(separable=False),
                                                                 correction_report([]), 0, 2, 14))
