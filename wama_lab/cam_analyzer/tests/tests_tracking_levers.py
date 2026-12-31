"""Leviers de CONTINUITÉ du tracking 360° (2026-10-01, demande de Fabien : « ne pas dupliquer les
objets, ni les perdre » — sans pansement). Mesurés sur ENA_CASA avec la métrique #3
(`placement_metrics.tracking_continuity`) : chaînes éclatées 867 → 597, doublons 28 → 25, relais ratés
39 → 38. ⚠ Ce paragraphe disait aussi « aucune fusion abusive » : FAUX, corrigé le 2026-10-03 — la
métrique ne savait pas les voir. Le recollement fusionnait en chaîne des dizaines de véhicules
(46 478 allers-retours entre objets séparés) ; compteur `switchbacks` et ⚑ stitch_one_to_one ci-dessous.
"""
import inspect

from django.test import SimpleTestCase

from wama_lab.cam_analyzer.utils import multicam_tracker as mt
from wama_lab.cam_analyzer.utils.features import FEATURES


class TrackingLeversTest(SimpleTestCase):
    def setUp(self):
        self.src = inspect.getsource(mt.annotate_global_tracks)

    def test_locked_chains_are_served_before_new_ones(self):
        loop = self.src.index('for f, d, e, n, pos, relaxed in dets_here:')
        self.assertLess(self.src.index('dets_here.sort(key=_locked_first)'), loop,
                        "l'ordre doit être posé AVANT l'association de l'image")

    def test_the_birth_guard_lets_a_detector_renumbering_through(self):
        """Une boîte qui recouvre la dernière de l'autre chaîne = même objet renuméroté : permise.
        Sans cette clause, la garde fabriquait des pertes (+789 identifiants mesurés)."""
        guard = self.src[self.src.index('if _birth_guard:'):self.src.index('pe = tr[\'e\'] + tr[\'ve\'] * dt')]
        self.assertIn('box_iou(_lv[2], d.get(\'bbox\')) < DUPLICATE_BOX_IOU', guard)
        self.assertIn('t - _lv[1] <= 0.5', guard)

    def test_both_levers_are_declared_and_on(self):
        by_key = {f.key: f for f in FEATURES}
        for k in ('chain_lock_priority', 'birth_same_camera_guard'):
            self.assertTrue(by_key[k].default, k)
            self.assertEqual(by_key[k].scope, 'compute', k)

    def test_the_continuity_metric_is_reported(self):
        self.assertIn('tracking_continuity(_continuity_obs, root=_root)', self.src)
        self.assertIn("'continuity': continuity", self.src)


class StitchOneToOneTest(SimpleTestCase):
    """⚑ stitch_one_to_one (2026-10-03) : le recollement prolongeait une même fin par PLUSIEURS débuts
    et fondait des groupes présents en même temps — G2788 : 1584 observations sur 48 m."""

    def test_two_starts_competing_for_one_end_go_to_the_best_fit(self):
        spans = {'A': (0, 10), 'B': (11, 20), 'C': (11.5, 25)}
        links, _ = mt.one_to_one_stitches([(0.6, 'B', 'A'), (0.2, 'C', 'A')], spans)
        self.assertEqual(links, [('C', 'A')])

    def test_the_order_of_appearance_does_not_decide(self):
        """Le mauvais candidat apparu le PREMIER ne prend plus la fin au bon (1342 refus mesurés)."""
        spans = {'A': (0, 10), 'early': (10.5, 12), 'right': (11, 30)}
        links, _ = mt.one_to_one_stitches([(0.9, 'early', 'A'), (0.1, 'right', 'A')], spans)
        self.assertEqual(links, [('right', 'A')])

    def test_each_end_and_each_start_is_used_once(self):
        spans = {'A': (0, 10), 'D': (0, 9), 'B': (11, 20), 'C': (10, 20)}
        links, _ = mt.one_to_one_stitches([(0.1, 'B', 'A'), (0.2, 'C', 'A'), (0.3, 'C', 'D'),
                                           (0.4, 'B', 'D')], spans)
        self.assertEqual(sorted(links), [('B', 'A'), ('C', 'D')])

    def test_a_group_present_at_the_same_time_is_never_joined(self):
        spans = {'E': (0, 19), 'F': (24, 45), 'S': (20, 30)}
        links, refused = mt.one_to_one_stitches([(0.1, 'F', 'E'), (0.2, 'S', 'F')], spans)
        self.assertEqual(links, [('F', 'E')])
        self.assertEqual(refused, 1)

    def test_a_short_overlap_within_tolerance_is_allowed(self):
        """Une fin et un début qui se chevauchent de quelques images : même objet relayé."""
        spans = {'A': (0, 10.1), 'B': (10.0, 20)}
        self.assertEqual(mt.one_to_one_stitches([(0.3, 'B', 'A')], spans)[0], [('B', 'A')])

    def test_the_switch_is_declared_and_on(self):
        f = {x.key: x for x in FEATURES}['stitch_one_to_one']
        self.assertTrue(f.default, "correction d'un défaut mesuré (46 478 → 581 allers-retours)")
        self.assertEqual(f.scope, 'compute')
        self.assertIn('one_to_one_stitches(_pairs, _span)', inspect.getsource(mt.annotate_global_tracks))


class DuplicateChainMergeTest(SimpleTestCase):
    """⚑ duplicate_chain_merge (2026-10-04) : G459 à 525,1 s — deux images d'une seconde chaîne sur la
    voiture G449, recollées 5,7 s plus tard à une autre voiture, d'où un fantôme. Observations :
    (image, caméra, chaîne, identifiant, e, n, boîte)."""
    CAR = [100, 80, 150, 115]
    SAME_CAR = [102, 82, 152, 113]          # recouvrement ≈ 0,86 : le même véhicule vu deux fois
    OTHER = [200, 80, 250, 115]             # séparée : un autre véhicule

    def test_a_short_twin_chain_is_merged_into_the_long_one(self):
        obs = [(f, 'front', 569, 449, 0.0, -float(f), self.CAR) for f in range(10)]
        obs += [(f, 'front', 577, 459, 0.8, -float(f), self.SAME_CAR) for f in (4, 5)]
        self.assertEqual(mt.duplicate_chain_merges(obs), {459: 449})

    def test_only_a_short_duplicate_is_merged(self):
        """A/B du 2026-10-04 : fondre aussi des doublons LONGS réunissait une voiture et le passager
        d'une moto suivis par une même chaîne instable (G3174) — le levier vise la chaîne de
        quelques images."""
        obs = [(f, 'front', 1, 1, 0.0, -float(f), self.CAR) for f in range(40)]
        obs += [(f, 'front', 2, 2, 0.5, -float(f), self.SAME_CAR) for f in range(20)]
        self.assertEqual(mt.duplicate_chain_merges(obs), {}, '20 observations : pas un doublon court')
        self.assertEqual(mt.duplicate_chain_merges(obs, max_obs=20), {2: 1})

    def test_overlapping_boxes_of_two_cars_two_metres_apart_stay_two(self):
        """Une voiture masquée par une autre recouvre sa boîte, mais elle est À DISTANCE."""
        obs = [(0, 'front', 1, 1, 0.0, 0.0, self.CAR), (0, 'front', 2, 2, 0.0, -5.0, self.SAME_CAR)]
        self.assertEqual(mt.duplicate_chain_merges(obs), {})

    def test_two_ids_ever_seen_apart_in_one_image_are_never_merged(self):
        obs = [(0, 'front', 1, 1, 0.0, 0.0, self.CAR), (0, 'front', 2, 2, 0.5, 0.0, self.SAME_CAR),
               (3, 'front', 1, 1, 0.0, 0.0, self.CAR), (3, 'front', 2, 2, 3.0, 0.0, self.OTHER)]
        self.assertEqual(mt.duplicate_chain_merges(obs), {})

    def test_the_guard_holds_for_groups_not_only_pairs(self):
        """A doublon de B, C doublon de B, mais A et C vus séparés : on ne réunit pas A et C."""
        obs = [(f, 'front', 9, 'B', 0.0, 0.0, self.CAR) for f in range(20)]
        obs += [(1, 'front', 1, 'A', 0.3, 0.0, self.SAME_CAR), (2, 'front', 1, 'A', 0.3, 0.0, self.SAME_CAR),
                (1, 'left', 3, 'C', 0.2, 0.0, self.CAR), (1, 'left', 1, 'A', 0.1, 0.0, self.OTHER)]
        obs += [(5, 'front', 3, 'C', 0.4, 0.0, self.SAME_CAR)]
        merges = mt.duplicate_chain_merges(obs)
        self.assertEqual(merges.get('A'), 'B')
        self.assertNotIn('C', merges, "C a été vu séparé de A, déjà fondu dans B")

    def test_different_cameras_are_not_duplicates_of_a_detector(self):
        """La règle est celle d'un doublon de DÉTECTEUR : une même image d'une même caméra."""
        obs = [(0, 'front', 1, 1, 0.0, 0.0, self.CAR), (0, 'left', 7, 2, 0.5, 0.0, self.SAME_CAR)]
        self.assertEqual(mt.duplicate_chain_merges(obs), {})

    def test_the_switch_is_declared_off_and_wired_before_the_stitch(self):
        f = {x.key: x for x in FEATURES}['duplicate_chain_merge']
        self.assertFalse(f.default, 'défaut OFF tant que l’A/B sur données réelles ne l’a pas tranché')
        self.assertEqual(f.scope, 'compute')
        src = inspect.getsource(mt.annotate_global_tracks)
        self.assertLess(src.index('duplicate_chain_merges(_continuity_obs)'), src.index('_endfit = {}'),
                        "fondre AVANT le recollement : la fin du doublon ne doit plus être un morceau")


class StitchBidirectionalTest(SimpleTestCase):
    """⚑ stitch_bidirectional (2026-10-05) — chiffres RÉELS de la Twingo G1588 (rejeu, 1779-1782 s) :
    elle accélère pour doubler — fin arrière ajustée à 3,7 m/s, tête avant à ~11 m/s."""
    END_A = (1779.00, 1778.50, 56.65, -221.20, -0.79, 3.66)      # fin de G1545 (arrière)
    START_B = (1780.17, 53.29, -205.88)                           # 1ʳᵉ observation de G1588 (gauche)
    HEAD_B = (1780.17, 1780.75, 54.06, -197.87, 0.86, 11.0)        # tête de G1588 (avant)

    def test_forward_only_misses_the_twingo(self):
        ratio, refused, back = mt.stitch_link_ratio(self.END_A, self.START_B, self.HEAD_B, 3.5)
        self.assertGreater(ratio, 1.0)
        self.assertFalse(refused or back)

    def test_both_ways_link_the_twingo(self):
        ratio, refused, back = mt.stitch_link_ratio(self.END_A, self.START_B, self.HEAD_B, 3.5,
                                                    bidirectional=True)
        self.assertLess(ratio, 1.0)
        self.assertTrue(back)
        self.assertFalse(refused)

    def test_two_moving_pieces_in_opposite_directions_are_refused(self):
        end = (522.83, 522.80, 53.95, -233.2, 0.0, -10.0)        # vers le sud, 10 m/s
        head = (528.50, 529.00, 54.33, -253.3, 0.3, 5.0)         # vers le nord, 5 m/s
        self.assertTrue(mt.stitch_link_ratio(end, (528.5, 54.29, -254.72), head, 3.5,
                                             bidirectional=True)[1])

    def test_g459_itself_is_left_to_the_duplicate_merge(self):
        """Le morceau arrière de G459 roule à 2,8 m/s, sous le seuil des morceaux qui « roulent » : la
        direction d'un morceau lent n'est que du bruit de placement (A/B : refuser dès 1 m/s coûtait
        162 recollements). G459 relève de ⚑ duplicate_chain_merge."""
        end = (522.83, 522.80, 53.95, -233.2, 0.0, -10.0)
        head = (528.50, 529.00, 54.33, -253.3, 0.3, 2.8)
        self.assertFalse(mt.stitch_link_ratio(end, (528.5, 54.29, -254.72), head, 3.5,
                                              bidirectional=True)[1])

    def test_slow_pieces_keep_the_forward_only_rule(self):
        """Un garé vu à l'avant puis « roulant » à 1-2 m/s à l'arrière (placement qui dérive) : pas de
        raccord par l'arrière — sans cette borne, 85 garés perdus à l'A/B du 2026-10-05."""
        end = (100.0, 99.5, 0.0, 0.0, 0.0, 0.8)
        head = (101.0, 101.5, 0.0, 6.0, 0.0, 1.5)
        fwd = mt.stitch_link_ratio(end, (101.0, 0.0, 6.0), head, 3.5)
        both = mt.stitch_link_ratio(end, (101.0, 0.0, 6.0), head, 3.5, bidirectional=True)
        self.assertEqual(fwd[0], both[0])
        self.assertFalse(both[2])

    def test_the_head_fit_skips_the_first_half_second(self):
        hist = [(i, 10.0 + i / 12, 0.0, 2.0 * (i / 12), 'car') for i in range(36)]
        hist[0] = (0, 10.0, 0.0, 30.0, 'car')            # entrée de champ corrompue
        t0, tb, e, n, ve, vn = mt.track_head_fit(hist)
        self.assertEqual(t0, 10.0)
        self.assertAlmostEqual(vn, 2.0, places=6)
        self.assertAlmostEqual(n, 2.0 * (tb - 10.0), places=6)


class GhostHermiteTest(SimpleTestCase):
    """⚑ ghost_hermite (2026-10-05) : la courbe du trou respecte les vitesses à ses deux bords."""

    def test_the_curve_leaves_and_arrives_along_the_velocities(self):
        p0, v0, p1, v1, T = (0.0, 0.0), (0.0, 10.0), (4.0, 20.0), (4.0, 10.0), 2.0
        self.assertEqual(mt.hermite_ghost(p0, v0, p1, v1, T, 0.0), p0)
        self.assertEqual(mt.hermite_ghost(p0, v0, p1, v1, T, 1.0), p1)
        e, n = mt.hermite_ghost(p0, v0, p1, v1, T, 0.05)
        self.assertLess(abs(e / n), 0.1, 'au départ, la courbe suit la vitesse (vers le nord)')

    def test_straight_and_steady_is_the_straight_line(self):
        p = mt.hermite_ghost((0.0, 0.0), (0.0, 5.0), (0.0, 10.0), (0.0, 5.0), 2.0, 0.3)
        self.assertAlmostEqual(p[0], 0.0)
        self.assertAlmostEqual(p[1], 3.0)

    def test_incoherent_velocities_fall_back_to_the_line(self):
        """Des vitesses opposées sur une corde courte inventeraient un détour : la droite reste."""
        p = mt.hermite_ghost((0.0, 0.0), (10.0, 0.0), (2.0, 0.0), (-10.0, 0.0), 3.0, 0.5)
        self.assertEqual(p, (1.0, 0.0))

    def test_switches_declared_off_and_wired(self):
        by_key = {f.key: f for f in FEATURES}
        for k in ('stitch_bidirectional', 'ghost_hermite'):
            self.assertFalse(by_key[k].default, k)
            self.assertEqual(by_key[k].scope, 'compute', k)
        src = inspect.getsource(mt.annotate_global_tracks)
        self.assertIn("bidirectional=_bidir", src)
        self.assertIn("use_hermite=_feat.get('ghost_hermite', False)", src)


class RangeCorrectionWiringTest(SimpleTestCase):
    """⚑ range_correction (2026-10-05) : courbe de biais de distance mesurée AUTOMATIQUEMENT à chaque
    tracking (garés), persistée, appliquée au calcul suivant — universel, rien à saisir par caméra."""
    CURVE = [{'lo': 4.0, 'hi': 10.0, 'ratio': 1.0}, {'lo': 10.0, 'hi': 15.0, 'ratio': 0.95},
             {'lo': 30.0, 'hi': 40.0, 'ratio': 0.6}]

    def test_the_fix_stretches_the_distance_and_keeps_the_direction(self):
        lat, lon = mt.range_fix((3.0, 20.0), self.CURVE)
        self.assertGreater(lon, 20.0)
        self.assertAlmostEqual(lat / lon, 3.0 / 20.0, places=9)
        self.assertEqual(mt.range_fix((3.0, 20.0), None), (3.0, 20.0))

    def test_declared_off_measured_every_run_and_persisted_by_the_task(self):
        f = {x.key: x for x in FEATURES}['range_correction']
        self.assertFalse(f.default)
        self.assertEqual(f.scope, 'compute')
        src = inspect.getsource(mt.annotate_global_tracks)
        self.assertIn('measure_range_bias(', src)
        self.assertIn("'range_bias': range_bias", src)
        self.assertRegex(src, r"range_fix\(ground_ego\(_gproj\[pos\], d\.get\('bbox'\), _reach\),\s+_rb_applied\.get\(\(pos, 'ground'\)\)")
        self.assertIn("range_fix(e, _rb_applied.get((pos, 'box')))", src)   # dans `_box_ego` (2026-12-19)
        from wama_lab.cam_analyzer import tasks
        task_src = inspect.getsource(tasks._run_global_tracking)
        # rangée par la règle commune aux deux mesures apprises (⚑ stable_learned_measures, 2026-12-28)
        self.assertIn('with_learned_measures(session.config, _basis, _measure_states, {', task_src)
        self.assertIn("'range_bias': {p: {k: v[k]", task_src)
        self.assertIn("'config'] if _config_changed", task_src)

    # ⚑ range_curve_same_pitch (2026-12-20) : une courbe sol apprise sous un autre tangage s'applique au
    # point RAMENÉ sous ce tangage — mesuré sur 4da52df3, arrière jusqu'à 36 % trop loin sinon.
    STORED = {'rear': {'reference': 'ground', 'pitch_deg': 17.5, 'ground': CURVE, 'box': CURVE},
              'front': {'reference': 'ground', 'pitch_deg': 13.05, 'ground': CURVE},
              'left': {'reference': 'ground', 'ground': CURVE, 'box': CURVE},     # d'avant : tangage inconnu
              'roof': {'reference': 'box', 'box': CURVE}}                         # sans projection sol
    HEIGHTS = {'rear': 2.4, 'front': 2.4, 'left': 2.4}

    def test_a_ground_curve_learned_under_another_pitch_is_applied_to_the_point_brought_back(self):
        applied, shifts, held = mt.range_curves_to_apply(
            self.STORED, {'rear': 16.25, 'front': 13.05, 'left': 22.5}, self.HEIGHTS, same_pitch=True)
        self.assertEqual(sorted(applied), [('front', 'ground'), ('left', 'box'), ('rear', 'box'),
                                           ('rear', 'ground'), ('roof', 'box')],
                         'la courbe de hauteur de boîte ne dépend pas du tangage')
        self.assertEqual(shifts, {'rear': (2.4, 16.25, 17.5)}, 'au tangage inchangé, rien à ramener')
        self.assertEqual(held, {'left': (None, 22.5)})
        _, _, held = mt.range_curves_to_apply(self.STORED, {'rear': 16.25}, {}, same_pitch=True)
        self.assertIn('rear', held, 'sans hauteur de caméra, rien ne ramène le point')

    def test_the_point_brought_back_takes_the_far_error_off(self):
        """Le cas mesuré : sous 16,25°, un point de l'arrière est placé plus loin que sous 17,5° ; ramené
        sous 17,5° avant la courbe, il revient où la courbe sait le corriger."""
        flat = [{'lo': 4.0, 'hi': 40.0, 'ratio': 1.0}]
        _, fwd = mt.range_fix((0.0, 39.0), flat, (2.4, 16.25, 17.5))
        self.assertLess(fwd, 30.0)
        self.assertEqual((0.0, 39.0), mt.range_fix((0.0, 39.0), flat, None))
        self.assertEqual((0.0, 90.0), mt.range_fix((0.0, 90.0), flat, (2.4, 16.25, 14.0)),
                         'au-delà de l’horizon du tangage d’apprentissage : tel quel')

    def test_without_the_switch_every_plausible_curve_applies_as_is(self):
        applied, shifts, held = mt.range_curves_to_apply(self.STORED, {'rear': 16.25}, same_pitch=False)
        self.assertEqual(sorted(applied), [('front', 'ground'), ('left', 'box'), ('left', 'ground'),
                                           ('rear', 'box'), ('rear', 'ground'), ('roof', 'box')])
        self.assertEqual((shifts, held), ({}, {}))
        self.assertEqual(mt.range_curves_to_apply(None, {}, same_pitch=True), ({}, {}, {}))

    def test_the_pitch_is_kept_with_the_curve_and_persisted_by_the_task(self):
        f = {x.key: x for x in FEATURES}['range_curve_same_pitch']
        self.assertEqual((f.default, f.scope), (False, 'compute'))
        src = inspect.getsource(mt.annotate_global_tracks)
        self.assertIn("same_pitch=_feat.get('range_curve_same_pitch', False))", src)
        self.assertIn("_v['pitch_deg'] = _ref_pitch.get(_p)", src)
        self.assertLess(src.index('_ref_pitch = {'), src.index('range_curves_to_apply('),
                        'la courbe se juge contre le tangage de la projection de CE calcul')
        self.assertRegex(src, r"_rb_applied\.get\(\(pos, 'ground'\)\),[^\n]*\n\s+_rb_shift\.get\(pos\)")
        self.assertIn('shifts=_rb_shift,', src, 'le résiduel de contrôle ramène le point comme le placement')
        self.assertIn("'range_curves_shifted': _rb_shift", src)
        self.assertIn("'range_curves_held': _rb_held", src)
        from wama_lab.cam_analyzer import tasks
        task_src = inspect.getsource(tasks._run_global_tracking)
        self.assertIn("('ground', 'box', 'objects', 'reference', 'pitch_deg')", task_src)


class ObjectDimensionsTest(SimpleTestCase):
    """⚑ object_dimensions (2026-12-18, `CHAINE §[E]` 3bis) : la hauteur RÉELLE de chaque objet, apprise
    de près par la passe « Dimensions des objets », sert là où la distance vient de la hauteur d'une
    boîte ENTIÈRE — au placement pinhole du tracking et au TTC. Le calcul est gardé au monde Data
    (`wama_data/functions/geometry/tests_object_dimensions`) ; ici, la table et son câblage."""

    TABLE = {'front': {'12': [[100, 180, 1.12], [900, 950, 0.9]]}}

    def test_a_factor_belongs_to_one_segment_of_a_reused_local_id(self):
        """Un `track_id` local se réutilise d'une fenêtre à l'autre : le facteur ne vaut que sur SON
        segment, et 1,0 ailleurs (la hauteur de classe, comportement historique)."""
        from wama_lab.cam_analyzer.utils.object_dimensions import ObjectScales
        s = ObjectScales(self.TABLE)
        self.assertEqual(s.factor('front', 12, 150), 1.12)
        self.assertEqual(s.factor('front', 12, 920), 0.9)
        self.assertEqual(s.factor('front', 12, 500), 1.0)
        self.assertEqual(s.factor('rear', 12, 150), 1.0)
        self.assertEqual(s.factor('front', None, 150), 1.0)
        self.assertEqual(s.applied, 2, 'seules les détections réellement corrigées se comptent')

    def test_declared_off_and_read_where_the_box_height_places(self):
        f = {x.key: x for x in FEATURES}['object_dimensions']
        self.assertFalse(f.default)
        self.assertEqual(f.scope, 'compute')
        self.assertEqual(set(f.processes), {'global_tracking', 'indicators'})
        src = inspect.getsource(mt.annotate_global_tracks)
        self.assertIn("dist_scale=_g['dist_scale'] * _k", src)
        self.assertNotIn("dm = dm * _g['dist_scale'] * _k", src,
                         "jamais sur une boîte COUPÉE : sa hauteur est tronquée — mesuré au banc le 2026-12-18, "
                         "doublons 42 → 62 et relais ratés 47 → 56 quand le facteur y entrait")
        self.assertIn("'object_scales_applied'", src)
        self.assertLess(src.index('def _box_ego('), src.index('_k = _obj.factor('),
                        'le facteur se lit là où la hauteur de boîte place, pas pour chaque détection : '
                        '`object_scales_applied` comptait aussi les placées par la projection sol (2026-12-19)')
        self.assertEqual(1, src.count('_obj.factor('))
        from wama_lab.cam_analyzer.utils import prediction_adapter as pa
        self.assertIn("dist_scale=_g['dist_scale'] * _k", inspect.getsource(pa.annotate_prediction_indicators))

    def test_the_pass_is_registered_before_the_tracking_and_feeds_its_freshness(self):
        from wama_lab.cam_analyzer.utils import pass_tracking as pt
        order = list(pt.ORDER)
        self.assertLess(order.index('object_dimensions'), order.index('global_tracking'))
        self.assertIn('object_dimensions', pt.TRACKING_SIDE_INPUTS)
        self.assertNotIn('object_dimensions', pt._DEPENDS_ON['global_tracking'],
                         'une dépendance déclarée périmerait le tracking des sessions qui ne l’ont jamais jouée')


class FarObjectHeightTest(SimpleTestCase):
    """⚑ far_object_height (2026-12-19, `CHAINE §[E]` 3bis) : au loin, la hauteur de boîte prend le
    relais de la projection sol, par un fondu — jamais un saut — et sur une boîte entière seule."""

    def test_the_weight_fades_in_without_a_jump(self):
        w = mt.far_blend_weight
        start, blend = mt.FAR_HEIGHT_FROM_M, mt.FAR_HEIGHT_BLEND_M
        self.assertEqual(w((0.0, start - 1)), 0.0)
        self.assertEqual(w((0.0, start)), 0.0)
        self.assertAlmostEqual(w((0.0, start + blend / 2)), 0.5)
        self.assertEqual(w((0.0, start + blend + 5)), 1.0)
        self.assertAlmostEqual(w((3.0, 4.0), start=0.0, blend=10.0), 0.5, msg='la distance au sol, pas la seule profondeur')

    def test_the_relay_blends_far_keeps_the_ground_for_a_top_cut_box_and_computes_nothing_near(self):
        from wama_lab.cam_analyzer.utils.prediction_adapter import far_height_relay
        far = mt.FAR_HEIGHT_FROM_M + mt.FAR_HEIGHT_BLEND_M / 2
        calls = []

        def height():
            calls.append(1)
            return (2.0, far + 10.0)
        whole, cut_top = [100, 50, 140, 80], [100, 1, 140, 80]
        self.assertEqual(((0.0, 5.0), False), far_height_relay((0.0, 5.0), whole, (384, 248), height))
        self.assertEqual([], calls, 'de près, la hauteur de boîte ne se calcule même pas')
        pos, relayed = far_height_relay((0.0, far), whole, (384, 248), height)
        self.assertTrue(relayed)
        self.assertEqual((1.0, far + 5.0), pos, 'à mi-fondu, à mi-chemin des deux positions')
        self.assertEqual(((0.0, far), False), far_height_relay((0.0, far), cut_top, (384, 248), height),
                         'une boîte coupée en haut a une hauteur tronquée')
        self.assertEqual(((0.0, far), False), far_height_relay((0.0, far), whole, (384, 248), lambda: None))

    def test_declared_off_and_wired_after_the_ground_placement_of_both_cascades(self):
        """Le tracking 360° et le TTC placent un objet lointain de la même façon."""
        from wama_lab.cam_analyzer.utils import prediction_adapter as pa
        f = {x.key: x for x in FEATURES}['far_object_height']
        self.assertFalse(f.default)
        self.assertEqual((f.scope, set(f.processes)), ('compute', {'global_tracking', 'indicators'}))
        for fn, ground in ((mt.annotate_global_tracks, "ground_ego(_gproj[pos], d.get('bbox'), _reach)"),
                           (pa.annotate_prediction_indicators, "ego = ground_ego(_gproj[c.position], d.get('bbox'), _reach)")):
            src = inspect.getsource(fn)
            relay = src.index('ego, _relayed = far_height_relay(ego, ')
            self.assertLess(src.index(ground), relay)
            self.assertLess(relay, src.index("_psrc = 'pinhole'"),
                            'le relais ne joue que derrière une projection sol, qui refuse les boîtes coupées')
        self.assertIn("'far_height_used'", inspect.getsource(mt.annotate_global_tracks))


class OffRoadMovingTracksTest(SimpleTestCase):
    """Métrique #7 : « qui roule » se MESURE (2026-12-19) — ne pas être qualifié garé ne suffisait pas :
    un garé non reconnu est légitimement hors chaussée et gonflait la part des mobiles « sortis »."""

    def test_a_drifting_parked_car_does_not_roll_a_passing_car_does(self):
        drift = [(i, i * 1.0, 0.3 * (i % 3), 0.0, 'car') for i in range(60)]        # 60 s, ±0,6 m
        passing = [(i, i * 0.5, 0.0, 3.0 * i, 'car') for i in range(10)]            # 27 m en 4,5 s
        slow_long = [(i, i * 10.0, 0.0, 1.5 * i, 'car') for i in range(10)]         # 13,5 m en 90 s
        self.assertFalse(mt.track_rolls(drift))
        self.assertTrue(mt.track_rolls(reversed(passing)), 'les positions se lisent dans l’ordre des instants')
        self.assertFalse(mt.track_rolls(slow_long), 'une dérive lente et longue ne roule pas')
        self.assertFalse(mt.track_rolls(passing[:1]))
        src = inspect.getsource(mt.annotate_global_tracks)
        self.assertIn('and track_rolls(track_hist.get(g, ()))}', src)

    def test_the_ray_metric_judges_each_camera_raw_placement_of_the_same_moving_cars(self):
        """Métrique #9 (2026-12-20) : la population de la #7, mais placée par CHAQUE caméra (avant
        lissage), une position par objet, caméra et pas de temps, jugée contre la chaussée de son rayon."""
        src = inspect.getsource(mt.annotate_global_tracks)
        block = src[src.index('ray_road_intervals)'):src.index("'ray_by_source'")]
        self.assertIn('for _t, pos, g, e, n, ce, cn, _src in _rooted:', block)
        self.assertIn('if g not in _veh or _t < _ray_last.get((pos, g), -1e9) + RAY_ROAD_STEP_S:', block)
        self.assertIn('ray_road_gap(_r, ray_road_intervals((ce, cn), (e, n), _fp))', block)
        self.assertGreater(src.index('ray_road_intervals)'), src.index('_veh = {g for g, v in cls_votes.items()'))
        from wama_lab.cam_analyzer import tasks
        self.assertIn("_or.get('ray_by_camera')", inspect.getsource(tasks._run_global_tracking))


class ServerHeadingTest(SimpleTestCase):
    """Le cap d'un véhicule qui roule vient de la vitesse LISSÉE du serveur (2026-10-02) : la trace
    de la page, vidée à chaque saut, faisait dessiner un véhicule qui traverse dans l'axe de la route."""

    def test_the_smoothed_velocity_travels_with_the_smoothed_position(self):
        src = inspect.getsource(mt.annotate_global_tracks)
        block = src[src.index("d['world_en'] = [round(w[0], 2), round(w[1], 2)]"):]
        self.assertIn("d['world_vel'] = [round(wv[0], 2), round(wv[1], 2)]", block[:400])

    def test_the_velocity_is_purged_like_every_tracker_field(self):
        self.assertIn('world_vel', mt.TRACKER_FIELDS)

    def test_the_page_uses_it_under_its_switch(self):
        from pathlib import Path
        js = (Path(mt.__file__).resolve().parents[1] / 'static/cam_analyzer/js/index.js').read_text(encoding='utf-8')
        self.assertIn("camFeat.server_heading !== false && Array.isArray(det.world_vel)", js)
        self.assertIn("let _vEst = _srvSpeed;", js)
        self.assertTrue({f.key: f for f in FEATURES}['server_heading'].default)


class GroundReliefTest(SimpleTestCase):
    """⚑ ground_relief (2026-12-31) : chaque point au sol suit le terrain, aux cinq endroits qui projettent."""
    GEO = {'front': {'yaw': 0.0, 'mount': (0.0, 4.5)}}
    CALIB = {'front': {'pitch_deg': 13.0, 'height_m': 2.4}}
    TRACK = [{'ts': float(k), 'lat': 43.0 + 2e-5 * k, 'lon': 7.0, 'heading': 0.0} for k in range(60)]

    def setUp(self):
        import tempfile
        from types import SimpleNamespace
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        override = self.settings(MEDIA_ROOT=folder.name)
        override.enable()
        self.addCleanup(override.disable)
        self.session = SimpleNamespace(id='relief', user_id=1, gps_track=self.TRACK, results_summary={},
                                       config={'ground_calib': self.CALIB, 'features': {'ground_relief': True}},
                                       profile=None)

    @staticmethod
    def _step(lat_min, lon_min, lat_max, lon_max):
        """Le sol monte de 0,2 m au nord de la latitude 43,0002 (22 m)."""
        import numpy as np
        lat = lat_max - (lat_max - lat_min) * (np.arange(800) + 0.5) / 800
        z = np.repeat(np.where(lat > 43.0002, 0.2, 0.0)[:, None], 40, 1).astype(np.float32)
        return {'z': z, 'box': (lat_min, lon_min, lat_max, lon_max), 'step_m': 0.5, 'empty_share': 0.0}

    def _fetched(self, grid=None):
        from unittest import mock
        from wama_data.functions.geo import terrain
        from wama_lab.cam_analyzer.utils import ground_relief
        with mock.patch.object(terrain, 'elevation_grid', grid or self._step):
            return ground_relief.fetch_session_relief(self.session)

    def _relief(self, **features):
        from wama_lab.cam_analyzer.utils.ground_relief import session_relief
        from wama_lab.cam_analyzer.utils.prediction_adapter import make_local_frame
        return session_relief(self.session, make_local_frame(self.TRACK), self.GEO, {'ground_relief': True, **features})

    def test_the_pass_stores_the_grid_and_says_how_far_it_moves_a_point(self):
        report = self._fetched()
        self.assertEqual(report['altitude_m'], [0.0, 0.2])
        self.assertGreater(report['effect']['20m']['p90_m'], 1.0)
        self.assertEqual(report['digest'], self._fetched()['digest'])

    def test_a_ground_point_is_moved_only_under_the_toggle_and_with_a_grid(self):
        self.assertIsNone(self._relief(), 'aucune grille : sol plat, dit au journal')
        self._fetched()
        self.assertIsNone(self._relief(ground_relief=False))
        relief = self._relief()
        found = relief.place((0.0, 20.0), 'front', 0.0, 10.0, 0.0)
        self.assertAlmostEqual(found[1], 20.0 * (1 - 0.2 / 2.4), delta=0.1)
        self.assertIsNone(relief.place(None, 'front', 0.0, 10.0, 0.0))
        self.assertEqual(relief.report()['placed'], 1)

    def test_a_rising_street_brings_back_in_reach_what_flat_ground_put_beyond(self):
        """Relecture du 2026-12-31 : le sol plat écartait ces points AVANT que le terrain ne les voie."""
        from wama_lab.cam_analyzer.utils.ground_relief import flat_reach_m
        from wama_lab.cam_analyzer.utils.prediction_adapter import ground_ego

        class Far:
            image_size = None

            @staticmethod
            def project(_u, _v):
                return 0.0, 43.0
        self._fetched()
        relief = self._relief()
        self.assertIsNone(ground_ego(Far(), [0, 0, 1, 1], flat_reach_m(None)), 'bascule éteinte : portée ordinaire')
        far = ground_ego(Far(), [0, 0, 1, 1], flat_reach_m(relief))
        self.assertAlmostEqual(relief.place(far, 'front', 0.0, 10.0, 0.0)[1], 43.0 * (1 - 0.2 / 2.4), delta=0.1)
        self.assertIsNone(relief.place((0.0, 46.0), 'front', 0.0, 10.0, 0.0), 'ramené à 42 m : toujours trop loin')
        self.assertIsNone(relief.place(far, 'front', 0.0, 40.0, 0.0), 'marche dépassée : sol plat, toujours trop loin')
        self.assertEqual((relief.report()['placed'], relief.unreached), (1, 0))

    def test_a_hole_in_the_altitudes_is_counted_apart(self):
        import numpy as np

        def holed(*box):
            grid = self._step(*box)
            grid['z'][:, :] = np.where(grid['z'] > 0, np.nan, 0.0)
            grid['z'][0, 0] = 0.0
            return grid
        self._fetched(holed)
        relief = self._relief()
        self.assertEqual(relief.place((0.0, 20.0), 'front', 0.0, 10.0, 0.0), (0.0, 20.0))
        self.assertEqual({k: relief.report()[k] for k in ('placed', 'flat')}, {'placed': 0, 'flat': 1})

    def test_an_area_too_wide_is_not_downloaded(self):
        from unittest import mock
        from wama_data.functions.geo import terrain
        from wama_lab.cam_analyzer.utils import ground_relief
        self.session.gps_track = self.TRACK + [{**self.TRACK[-1], 'lat': 44.0, 'lon': 8.0}]
        with mock.patch.object(terrain, 'elevation_grid') as fetch, self.assertRaises(terrain.TerrainUnavailable):
            ground_relief.fetch_session_relief(self.session)
        fetch.assert_not_called()

    def test_a_trial_of_the_relief_without_altitudes_is_no_trial(self):
        from wama_lab.cam_analyzer.utils.flag_campaign import replay
        with self.assertRaisesMessage(ValueError, 'aucune altitude rangée'):
            replay(self.session, {'ground_relief': True})

    def test_an_area_without_altitudes_keeps_the_previous_grid(self):
        from unittest import mock
        from wama_data.functions.geo import terrain
        from wama_lab.cam_analyzer.utils import ground_relief
        self._fetched()
        with mock.patch.object(terrain, 'elevation_grid', side_effect=terrain.TerrainUnavailable('rien')), \
                self.assertRaises(terrain.TerrainUnavailable):
            ground_relief.fetch_session_relief(self.session)
        self.assertIsNotNone(self._relief())

    def test_measures_learned_on_flat_ground_do_not_serve_on_the_terrain(self):
        from unittest import mock
        from wama_lab.cam_analyzer.utils import homography_estimator as he, prediction_adapter as pa
        geo = {'front': {**self.GEO['front'], 'fov_h': 73.7, 'fov_v': 51.7, 'k1': 0.0}}
        with mock.patch.object(pa, 'camera_geometry', lambda s: geo):
            flat = he.learned_measures_basis(self.session)
            self.assertNotIn('relief', flat['front'], 'bascule sans grille : rien ne change')
            self._fetched()
            self.assertNotEqual(flat, he.learned_measures_basis(self.session))
            one = he.learned_measures_basis(self.session)
            self._fetched(lambda *box: {**self._step(*box), 'z': 2 * self._step(*box)['z']})
            self.assertNotEqual(one, he.learned_measures_basis(self.session), 'une autre grille, une autre mesure')
            self.session.config['features']['ground_relief'] = False
            self.assertEqual(flat, he.learned_measures_basis(self.session))

    #: Ce qui projette des pixels au sol et reste sur un sol PLAT, avec sa raison (dite dans l'en-tête de `ground_relief`).
    STILL_FLAT = {
        'prediction_adapter.ground_ego': 'rend le point du sol plat ; ses appelants le ramènent sur le terrain',
        'object_dimensions.contour_ground_points': 'idem',
        'homography_estimator._eval_params': "inclinaison de départ ; sert telle quelle à la caméra de référence",
        'tasks': "distances écrites à l'analyse",
        'ortho_markings': 'marquages au sol', 'marking_world': 'marquages au sol',
        'lane_map_recalage': 'lignes de voie', 'calibration': 'essai de calibration à la main',
        'ground_projection': 'la projection elle-même',
    }

    def test_every_place_that_projects_on_the_ground_follows_the_terrain_or_says_why_not(self):
        import ast
        import re
        from pathlib import Path
        followed, flat = set(), set()
        utils = Path(mt.__file__).parent
        for path in sorted(utils.glob('*.py')) + [utils.parent / 'tasks.py']:
            source = path.read_text(encoding='utf-8')
            lines = source.splitlines()
            for function in [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef)]:
                for call in [n for n in ast.walk(function) if isinstance(n, ast.Call)]:
                    name = getattr(call.func, 'attr', getattr(call.func, 'id', ''))
                    if name not in ('project', 'ground_ego', 'contour_ground_points', 'distances_for_bbox'):
                        continue
                    near = ' '.join(lines[call.lineno - 1:call.lineno + 4])
                    place = f'{path.stem}.{function.name}'
                    if re.search(r'relief\.(place|at)\(|relief\(', near):
                        followed.add(place)
                    else:
                        known = [key for key in self.STILL_FLAT if key in (place, path.stem)]
                        self.assertTrue(known, f'{path.name}:{call.lineno} projette sur un sol plat sans le dire')
                        flat.update(known)
        self.assertEqual(flat, set(self.STILL_FLAT), 'une exception devenue inutile se retire')
        self.assertLessEqual({'multicam_tracker.annotate_global_tracks', 'multicam_tracker.measure_range_bias',
                              'multicam_tracker.offset_pitch_search', 'object_dimensions.collect_views',
                              'prediction_adapter.annotate_prediction_indicators'}, followed)

    def test_the_tracking_hands_its_terrain_to_each_measure_it_learns(self):
        import ast
        import inspect
        import textwrap
        body = ast.parse(textwrap.dedent(inspect.getsource(mt.annotate_global_tracks)))
        for learner in ('measure_range_bias', 'steady_reference_camera', 'offset_pitch_search'):
            (call,) = [n for n in ast.walk(body) if isinstance(n, ast.Call) and getattr(n.func, 'id', '') == learner]
            self.assertEqual([k.value.id for k in call.keywords if k.arg == 'relief'], ['_relief'], learner)

    def test_a_curve_learned_at_another_pitch_is_applied_after_the_terrain(self):
        """Le changement d'inclinaison retrouve le pixel sur un sol plat : le terrain vient après, la courbe ensuite."""
        from wama_data.functions.geometry.depth_geometry import ground_point_at_pitch
        moved = ground_point_at_pitch(0.0, 20.0, 2.4, 15.0, 13.0)
        curve = [{'lo': 4.0, 'hi': 40.0, 'ratio': 1.0}]
        seen = []
        out = mt.range_fix((0.0, 20.0), curve, (2.4, 15.0, 13.0), lambda p: seen.append(p) or (0.0, 9.0))
        self.assertEqual(seen, [moved])
        self.assertAlmostEqual(out[1], 9.0, places=6)
        self.assertEqual(mt.range_fix((0.0, 20.0), None, None, lambda p: (0.0, 9.0)), (0.0, 9.0), 'sans courbe aussi')
        self.assertIsNone(mt.range_fix((0.0, 20.0), curve, None, lambda p: None), 'le rayon ne touche plus le sol')
        self.assertEqual(mt.range_fix((0.0, 60.0), curve, (2.4, 15.0, 1.0), lambda p: (0.0, 9.0)), (0.0, 9.0),
                         "tangage d'apprentissage qui ne voit pas ce point au sol : le terrain reste")

    def test_a_pass_without_the_shuttle_reads_the_terrain_where_the_shuttle_was_at_that_image(self):
        from unittest import mock
        from wama_lab.cam_analyzer.utils import ego_pose, ground_relief, prediction_adapter as pa
        self._fetched()
        with mock.patch.object(ego_pose, 'effective_gps_track', lambda s: self.TRACK), \
                mock.patch.object(pa, 'gps_time_mapping', lambda s: (1.0, 0.0)), \
                mock.patch.object(pa, 'antenna_offset', lambda s: (0.0, 0.0)):
            by_image = ground_relief.relief_by_image(self.session, self.GEO, {'ground_relief': True})
            self.assertIsNone(ground_relief.relief_by_image(self.session, self.GEO, {'ground_relief': False}))
        # la marche est à 22 m : à 12 images par seconde et 2,2 m/s, vue à 20 m à l'image 36, dépassée à l'image 240
        self.assertLess(by_image((0.0, 20.0), 'front', 36, 12.0)[1], 19.0)
        self.assertAlmostEqual(by_image((0.0, 20.0), 'front', 240, 12.0)[1], 20.0, places=3)
        self.assertLess(by_image((0.0, 20.0), 'front', 144, 48.0)[1], 19.0, 'la cadence de la caméra compte')

    def test_a_failed_pass_leaves_no_grid_to_serve(self):
        from wama_data.functions.geo.terrain import TerrainUnavailable
        from wama_lab.cam_analyzer.utils.ground_relief import relief_in_service
        self.session.gps_track = [{k: v for k, v in p.items() if k != 'heading'} for p in self.TRACK]
        with self.assertRaises(TerrainUnavailable):
            self._fetched()
        self.assertFalse(relief_in_service(self.session, {'ground_relief': True}))

    def test_the_curve_and_the_pitch_are_learned_on_the_terrain(self):
        from unittest import mock

        class Closer:
            @staticmethod
            def place(ego, pos, se, sn, sh):
                return None if ego is None else (ego[0] * 0.8, ego[1] * 0.8)

            def at(self, pos, se, sn, sh):
                return lambda ego: self.place(ego, pos, se, sn, sh)
        frames = {fn: OffsetPitchCalibTest._Frame([{'global_track_id': 1, 'class_name': 'car', 'bbox': [0, 30.0 - fn, 0, 0]}])
                  for fn in range(26)}
        geo = {'front': {'yaw': 0.0, 'mount': (0.0, 0.0), 'fov_h': 70.0, 'dist_scale': 1.0}}
        ranges = {}
        for name, relief in (('flat', None), ('terrain', Closer())):
            with mock.patch.object(mt, 'ground_ego', lambda gp, bb, reach=40.0: (bb[0], bb[1])), \
                    mock.patch.object(mt, 'pinhole_ego', lambda *a, **k: None), \
                    mock.patch('wama_data.functions.geometry.placement_metrics.static_range_ratios',
                               lambda obs: ({'ground': [(1.0, o[6]['ground']) for o in obs]}, 1)), \
                    mock.patch('wama_data.functions.geometry.placement_metrics.range_bias_curve', lambda pairs: pairs):
                got = mt.measure_range_bias({'front': (384, 248, frames)}, {1}, geo, {'front': object()},
                                            lambda fn: (0.0, float(fn), 0.0), relief=relief)
            ranges[name] = [r for _t, r in got['front']['ground']]
        for flat, moved in zip(ranges['flat'], ranges['terrain']):
            self.assertAlmostEqual(moved, 0.8 * flat)
        # … et le contrôle « après correction » est celui du même point, sur le même terrain
        same = [{'lo': 0.0, 'hi': 60.0, 'ratio': 1.0}]
        seen = {}
        with mock.patch.object(mt, 'ground_ego', lambda gp, bb, reach=40.0: (bb[0], bb[1])), \
                mock.patch.object(mt, 'pinhole_ego', lambda *a, **k: None):
            mt.measure_range_bias({'front': (384, 248, frames)}, {1}, geo, {'front': object()},
                                  lambda fn: (0.0, float(fn), 0.0), relief=Closer(), observed=seen,
                                  applied={('front', 'ground'): same})
        self.assertTrue(seen['front'])
        for ob in seen['front']:
            self.assertAlmostEqual(ob[6]['ground_corrige'], ob[6]['ground'])
        rig = OffsetPitchCalibTest()
        self.assertEqual(rig._search(18.0, relief=Closer())['right']['pitch_deg'], 13.0,
                         'un point rapproché de 20 % se compense en relevant la caméra')


class SteadyReferenceCameraTest(SimpleTestCase):
    """⚑ steady_reference_camera (2026-12-31) : la référence des inclinaisons se choisit avec sa marge d'erreur."""

    def test_the_tracker_judges_the_reference_on_pitches_that_owe_nothing_to_another_camera(self):
        from types import SimpleNamespace
        from unittest import mock
        asked, received = [], {}
        session = SimpleNamespace(config={'ground_calib': {'front': {'pitch_deg': 13.05}},
                                          'offset_pitch': {'front': {'pitch_deg': 14.0}}})

        def projectors(session, geo, measured_pitch, marking=None):
            asked.append(measured_pitch)
            return {'front': ('own', served)}

        def measure(per_cam, parked, geo, own, shuttle_at, **options):
            received.update(own=own, relief=options['relief'])
            options['observed'].update(front=['f'], left=['l'])
        judged = []

        def choose(name):
            return lambda obs: judged.append(obs) or (name, {'front': {'gap': 0.07}})

        def reference(name):
            with mock.patch.object(mt, 'session_ground_projectors', projectors), \
                    mock.patch.object(mt, 'measure_range_bias', measure), \
                    mock.patch('wama_data.functions.geometry.placement_metrics.reference_camera', choose(name)):
                return mt.steady_reference_camera(session, {}, set(), {}, None, relief='terrain')
        served = None
        self.assertEqual(reference('front')[:3], ('front', 0.07, 13.05), 'sa calibration, jamais le réglage sur une autre')
        served = 12.0
        self.assertEqual(reference('front')[2], 12.0, 'servie par les passages piétons')
        self.assertEqual(reference(None)[:3], (None, None, None))
        self.assertEqual(asked, [False] * 3, "l'inclinaison réglée sur une autre caméra ne prouve rien")
        self.assertEqual(received, {'own': {'front': 'own'}, 'relief': 'terrain'})
        self.assertEqual(judged[0], {'front': ['f']}, 'une caméra sans projection sol ne sert pas de référence')

    def test_the_tracker_chooses_the_reference_before_it_tunes_the_others(self):
        from pathlib import Path
        src = Path(mt.__file__).read_text(encoding='utf-8')
        choice = src.index("if _feat.get('steady_reference_camera', False):")
        self.assertLess(choice, src.index('camera_agreement.update(pairs='))
        self.assertLess(choice, src.index('offset_pitch = offset_pitch_search('))
        # ce que le choix rend est ce qui sert : l'ancre, et l'inclinaison sous laquelle elle est re-projetée
        self.assertRegex(src, r"_anchor, _anchor_gap, _own_pitch, camera_agreement\['anchor_choice'\] = steady_reference_camera\(")
        self.assertIn('camera_agreement.update(pairs=_pairs, anchor=_anchor,', src)
        self.assertIn('anchor_pitch=_own_pitch', src)
        self.assertIn('offset_pitch = tuned_under(offset_pitch, reference_rule(_feat))', src)

    def test_the_reference_is_placed_like_the_cameras_tuned_on_it(self):
        """L'ancre telle que le suivi l'a placée (sa courbe de portée, un ancien réglage) décalait les autres d'autant."""
        rig = OffsetPitchCalibTest()
        self.assertNotEqual(rig._search(15.0, spoiled_anchor=True)['right']['pitch_deg'], 18.0)
        self.assertEqual(rig._search(15.0, spoiled_anchor=True, anchor_pitch=18.0)['right']['pitch_deg'], 18.0)

    def test_the_observations_handed_over_are_the_ones_judged(self):
        from unittest import mock
        frames = {fn: OffsetPitchCalibTest._Frame([{'global_track_id': 1, 'class_name': 'car', 'bbox': [0, 30.0 - fn, 0, 0]}])
                  for fn in range(26)}
        geo = {'front': {'yaw': 0.0, 'mount': (0.0, 0.0), 'fov_h': 70.0, 'dist_scale': 1.0}}
        seen, judged = {}, []
        with mock.patch.object(mt, 'ground_ego', lambda gp, bb, reach=40.0: (bb[0], bb[1])), \
                mock.patch.object(mt, 'pinhole_ego', lambda *a, **k: (0.0, 1.0)), \
                mock.patch('wama_data.functions.geometry.placement_metrics.static_range_ratios',
                           lambda obs: judged.extend(obs) or ({}, 0)):
            mt.measure_range_bias({'front': (384, 248, frames)}, {1}, geo, {'front': object()},
                                  lambda fn: (0.0, float(fn), 0.0), observed=seen)
        self.assertEqual(len(judged), 26)
        self.assertEqual(seen, {'front': judged})

    def test_pitches_serve_only_under_the_rule_that_chose_their_reference(self):
        from wama_lab.cam_analyzer.utils import homography_estimator as he
        rule = he.reference_rule({'steady_reference_camera': True})
        self.assertIsNone(he.reference_rule({}))
        entry, basis = {'right': {'pitch_deg': 16.0, 'anchor': 'left'}}, {'front': 1}
        self.assertEqual(mt.tuned_under(entry, None), entry, 'règle historique : rien de plus dans la config')
        steady = mt.tuned_under(entry, rule)

        def states(pitches, **options):
            config = {'offset_pitch': pitches, 'range_bias': {'left': {}},
                      'learned_basis': {'offset_pitch': basis, 'range_bias': basis}}
            return he.learned_measures_states(config, basis, **options)
        for keep, same in ((False, 'learn'), (True, 'kept')):
            for pitches, own in ((entry, None), (steady, rule)):
                other = rule if own is None else None
                self.assertEqual(states(pitches, keep=keep, rule=own), {'offset_pitch': same, 'range_bias': same})
                self.assertEqual(states(pitches, keep=keep, rule=other), {'offset_pitch': 'outdated', 'range_bias': 'outdated'})
                self.assertEqual(states(pitches, keep=keep, rule=other, tuned=False),
                                 {'offset_pitch': 'outdated', 'range_bias': same}, 'réglage non servi : les courbes restent')
        self.assertEqual(states({}, rule=rule)['offset_pitch'], 'learn')

    def test_a_curve_goes_with_the_pitches_only_when_it_was_learned_under_them(self):
        """Relecture du 2026-12-31 : la bascule dit ce qui sert aujourd'hui, pas sous quoi la courbe a été apprise."""
        from wama_lab.cam_analyzer.utils import homography_estimator as he
        basis = {'right': {'pitch_deg': 16.5}, 'front': {'pitch_deg': 13.05}}
        for learned, expected in ((19.0, 'outdated'), (16.5, 'learn')):
            for tuned in (False, True):
                config = {'offset_pitch': {'right': {'pitch_deg': 19.0}},
                          'range_bias': {'right': {'pitch_deg': learned}, 'front': {'pitch_deg': 13.05}}}
                self.assertEqual(he.learned_measures_states(config, basis, rule='steady', tuned=tuned),
                                 {'offset_pitch': 'outdated', 'range_bias': expected})

    def test_no_computation_projects_under_pitches_of_the_other_rule(self):
        from types import SimpleNamespace
        from unittest import mock
        entry = {'objects': 50, 'from_deg': 16.0, 'pitch_deg': 18.0, 'gap_before_m': 1.0, 'gap_after_m': 0.0}
        for stored in (None, 'steady'):
            for on in (False, True):
                session = SimpleNamespace(config={'features': {'steady_reference_camera': on},
                                                  'offset_pitch': mt.tuned_under({'right': entry}, stored)})
                with mock.patch.object(mt, 'ground_projector_for', lambda s, pos, g, pitch_deg=None: 'gp'):
                    served = mt.session_ground_projectors(session, {'right': {}}, True, marking={})
                self.assertEqual(served['right'][1], 18.0 if on == (stored == 'steady') else None, (stored, on))

    def test_ticking_a_toggle_born_off_does_not_reuse_a_tracking_older_than_it(self):
        from wama_lab.cam_analyzer.utils.features import with_legacy
        for key in ('steady_reference_camera', 'ground_relief'):
            self.assertIs(with_legacy('global_tracking', {'range_correction': True}).get(key), False, key)

    def test_a_run_that_tunes_nothing_does_not_leave_the_former_draw_in_service(self):
        """Relecture du 2026-12-31 : référence introuvable, l'ancien réglage restait dans la config."""
        from wama_lab.cam_analyzer.utils import homography_estimator as he
        config = {'offset_pitch': {'right': {'pitch_deg': 16.0, 'anchor': 'left'}}, 'range_bias': {'left': {}}}
        found = he.learned_measures_states(config, {}, rule='steady')
        served = he.without_outdated_measures(config, found)
        self.assertNotIn('offset_pitch', he.with_learned_measures(served, {}, found, {'offset_pitch': {}, 'range_bias': {}}))

    def test_the_tracking_prepares_its_inputs_under_the_rule_of_its_toggles(self):
        from types import SimpleNamespace
        from unittest import mock
        from wama_lab.cam_analyzer.utils import homography_estimator as he, tracking_inputs
        session = SimpleNamespace(config={'offset_pitch': {'right': {'pitch_deg': 16.0}}, 'range_bias': {'left': {}}})
        with mock.patch.object(he, 'learned_measures_basis', lambda s: {}):
            _basis, _states, gone = tracking_inputs.prepare_tracking_inputs(session, {'steady_reference_camera': True}, list)
        self.assertEqual(set(gone), {'offset_pitch'})
        self.assertEqual(set(session.config) & set(he.LEARNED_MEASURES), {'range_bias'})


class OffsetPitchCalibTest(SimpleTestCase):
    """⚑ offset_pitch_calib (2026-10-05) : le tangage d'une caméra qui annule l'écart d'écartement de ses
    garés avec l'ancre — un garé ne bouge pas, sa distance à la route ne dépend pas de la caméra. Rig : la
    navette roule plein nord à 4 m/s ; caméra droite en (1 ; 3,4) regardant à l'est ; garés à 6 m à l'est.
    Projecteur simulé : distance × (1 + 0,05 × (18 − tangage)) — juste à 18°, trop loin en dessous."""
    GEO = {'right': {'yaw': 90.0, 'mount': (1.0, 3.4)}}

    class _Frame:
        def __init__(self, dets):
            self.detections = dets

    class _Proj:
        def __init__(self, pitch):
            self.k = 1.0 + 0.05 * (18.0 - pitch)

    def _scene(self, n=24):
        import numpy as np
        frames, anchor = {}, []
        for k in range(n):
            y = 20.0 + 15.0 * k
            for fn in range(0, 12 * 120):
                t = fn / 12.0
                sn = 4.0 * t
                if 3.0 <= y - sn - 4.5 <= 12.0 and fn % 3 == 0:     # l'avant le voit de près : juste
                    anchor.append((t, 'front', k, 6.0, y, 0.0, sn + 4.5))
                dy = y - sn - 3.4
                if -5.0 <= dy <= 5.0 and fn % 3 == 0:                # la droite le voit par le travers
                    # repère caméra (latéral, longitudinal) vrai de ce garé : longitudinal 5 m, latéral −dy
                    frames.setdefault(fn, self._Frame([]))
                    frames[fn].detections.append({'global_track_id': k, 'class_name': 'car',
                                                  'bbox': [-dy, 5.0, 0, 0]})
        path = np.asarray([(t / 2.0, 0.0, 2.0 * t) for t in range(400)])
        return {'right': (384, 248, frames)}, anchor, path

    def _search(self, p0, relief=None, spoiled_anchor=False, anchor_pitch=None):
        """`spoiled_anchor` : l'ancre voit les mêmes garés que la droite, placés 1 m trop loin par son ancien réglage."""
        from unittest import mock
        per_cam, anchor, path = self._scene()
        geo = self.GEO
        if spoiled_anchor:
            per_cam, geo = {**per_cam, 'front': per_cam['right']}, {**geo, 'front': geo['right']}
            anchor = [(o[0], o[1], o[2], o[3] + 1.0) + tuple(o[4:]) for o in anchor]
        with mock.patch.object(mt, 'ground_projector_for', lambda s, pos, g, pitch_deg=None: self._Proj(pitch_deg)), \
                mock.patch.object(mt, 'ground_ego', lambda gp, bb, reach=40.0: (bb[0], bb[1] * gp.k)):
            return mt.offset_pitch_search(None, per_cam, set(range(24)), geo, 'front', anchor, path,
                                          lambda fn: (0.0, 4.0 * fn / 12.0, 0.0), lambda fn: fn / 12.0,
                                          {'right': p0}, relief=relief, anchor_pitch=anchor_pitch)

    def test_the_search_finds_the_pitch_that_puts_the_parked_cars_where_the_anchor_sees_them(self):
        res = self._search(15.0)['right']
        self.assertAlmostEqual(res['gap_before_m'], 0.75, places=1)   # 5 m × 0,15 : trop loin de 0,75 m
        self.assertEqual(res['pitch_deg'], 18.0)
        self.assertAlmostEqual(res['gap_after_m'], 0.0, places=2)
        self.assertEqual(res['from_deg'], 15.0)
        self.assertEqual(res['objects'], 24)

    def test_a_camera_already_right_keeps_its_pitch(self):
        """Contre-épreuve : au bon tangage, rien ne bouge."""
        res = self._search(18.0)['right']
        self.assertEqual(res['pitch_deg'], 18.0)
        self.assertAlmostEqual(res['gap_before_m'], 0.0, places=2)

    def test_the_anchor_is_never_searched(self):
        self.assertEqual(mt.offset_pitch_search(None, {}, set(), {}, 'front', [], [], None, None,
                                                {'front': 13.0}), {})

    def test_a_proposal_applies_only_if_it_reduces_the_gap_on_enough_cars(self):
        ok = {'from_deg': 15.5, 'pitch_deg': 19.0, 'gap_before_m': 0.95, 'gap_after_m': 0.0, 'objects': 178}
        self.assertEqual(mt.offset_pitch_is_usable(ok), 19.0)
        self.assertIsNone(mt.offset_pitch_is_usable(dict(ok, objects=12)))
        self.assertIsNone(mt.offset_pitch_is_usable(dict(ok, gap_after_m=1.2)))
        self.assertIsNone(mt.offset_pitch_is_usable(dict(ok, pitch_deg=21.0)))
        self.assertIsNone(mt.offset_pitch_is_usable(None))
        self.assertIsNone(mt.offset_pitch_is_usable({'objects': 30}))
        # une caméra qui a CONVERGÉ garde son tangage (rejeu : la gauche retombait de 19° à 15,5°)
        converged = {'from_deg': 19.0, 'pitch_deg': 19.0, 'gap_before_m': 0.01, 'gap_after_m': 0.01, 'objects': 189}
        self.assertEqual(mt.offset_pitch_is_usable(converged), 19.0)

    def test_the_imposed_pitch_reaches_the_ground_projector(self):
        """Le tangage imposé change la projection ; sans lui, le tangage persisté sert."""
        from types import SimpleNamespace
        from wama_lab.cam_analyzer.utils.prediction_adapter import ground_projector_for
        cam = SimpleNamespace(width=384, height=248)
        session = SimpleNamespace(
            config={'ground_calib': {'left': {'pitch_deg': 15.5, 'height_m': 2.3}}},
            cameras=SimpleNamespace(filter=lambda **kw: SimpleNamespace(first=lambda: cam)))
        geo = {'fov_h': 79.6, 'fov_v': 55.0}
        stored = ground_projector_for(session, 'left', geo).project(192, 200)
        steeper = ground_projector_for(session, 'left', geo, pitch_deg=19.0).project(192, 200)
        same = ground_projector_for(session, 'left', geo, pitch_deg=15.5).project(192, 200)
        self.assertLess(steeper[1], stored[1])        # plus incliné : le même pixel touche le sol plus près
        self.assertAlmostEqual(same[1], stored[1], places=9)

    def test_declared_off_measured_every_run_and_persisted_by_the_task(self):
        f = {x.key: x for x in FEATURES}['offset_pitch_calib']
        self.assertFalse(f.default)
        self.assertEqual(f.scope, 'compute')
        src = inspect.getsource(mt.annotate_global_tracks)
        self.assertIn('offset_pitch_search(', src)
        self.assertIn("'offset_pitch': offset_pitch", src)
        self.assertIn("session_ground_projectors(\n                session, _geo, _feat.get('offset_pitch_calib', False))", src)
        self.assertIn('pitch_deg=pitch', inspect.getsource(mt.session_ground_projectors))
        from wama_lab.cam_analyzer.utils import object_dimensions as od
        self.assertIn('session_ground_projectors(', inspect.getsource(od.collect_views),
                      'la passe « Dimensions des objets » apprend contre la projection du tracking (2026-12-19)')
        from wama_lab.cam_analyzer.utils import ortho_markings as om
        control = inspect.getsource(om.camera_marking_control)
        self.assertIn('session_ground_projectors(', control,
                      'le contrôle des caméras juge la projection du tracking (2026-12-21)')
        self.assertNotIn('_projector_for(', control)
        self.assertIn('marking_control', f.processes, 'la bascule périme le contrôle qu\'elle change')
        from wama_lab.cam_analyzer import tasks
        self.assertIn("'offset_pitch': _op})", inspect.getsource(tasks._run_global_tracking))


class MarkingPitchTest(SimpleTestCase):
    """⚑ marking_pitch (2026-12-23, demande de Fabien : mesurer l'inclinaison sur un repère sûr, sans
    corriger un paramètre par l'erreur d'un autre) : l'inclinaison qui rend aux bandes de passage piéton vues
    entières la largeur du passage sur l'orthophoto. Caméra simulée : vue de face (cap 0°, montage à
    l'origine), un pixel = 5 cm, et une inclinaison qui étire le sol le long de la route de 5 % par degré
    au-dessus de 16° — la bonne valeur est donc 16°."""

    class _Projector:
        def __init__(self, pitch, per_degree=0.05, scale=1.0):
            self.k = scale * (1.0 + per_degree * (pitch - 16.0))

        def project(self, u, v):
            return (u / 20.0, v / 20.0 * self.k)

    @staticmethod
    def _session(**extra):
        from types import SimpleNamespace
        cfg = {'ground_calib': {'front': {'pitch_deg': 15.0, 'height_m': 2.4}}}
        cfg.update(extra)
        return SimpleNamespace(config=cfg, results_summary={})

    # une bande de 0,5 m de large, de 5 à 9 m devant sous 16°, dans un passage de 4 m le long de la route
    BAND = [[100, 100], [110, 100], [110, 180], [100, 180]]
    CROSSING = [(-4.0, 5.0), (8.0, 5.0), (8.0, 9.0), (-4.0, 9.0)]

    def _measure(self, band=BAND, per_degree=0.05, scale=1.0, passes=3):
        from unittest import mock
        from wama_lab.cam_analyzer.utils import ortho_markings as om
        candidates = [(w, band, [self.CROSSING]) for w in range(passes) for _ in range(2)]
        with mock.patch('wama_lab.cam_analyzer.utils.prediction_adapter.ground_projector_for',
                        side_effect=lambda s, pos, geo, pitch_deg=None: self._Projector(pitch_deg, per_degree, scale)):
            return om.length_pitch(self._session(), 'front', {'yaw': 0.0, 'mount': (0.0, 0.0)}, candidates)

    def test_the_pitch_is_the_one_that_gives_the_bands_the_width_of_the_crossing(self):
        res = self._measure()
        self.assertEqual((res['value'], res['ci95'], res['bands'], res['passes']), (16.0, [16.0, 16.0], 6, 3))
        self.assertEqual((res['from_deg'], res['height_m']), (15.0, 2.4), 'la grille part de la calibration')
        self.assertEqual(res['median_at']['15'], 0.95)
        self.assertEqual(res['geometry']['yaw'], 0.0)

    def test_a_camera_whose_band_length_does_not_follow_the_pitch_says_so(self):
        """Contre-épreuve : une latérale voit ses bandes en travers du champ — leur longueur n'y suit pas
        l'inclinaison (ici 0,8 de la largeur du passage, quelle qu'elle soit), rien ne se mesure, et la
        raison est dite."""
        res = self._measure(per_degree=0.0, scale=0.8)
        self.assertEqual(res, {'reason': 'la longueur des bandes ne passe pas par celle du passage dans la grille',
                               'bands': 6})

    def test_a_band_across_the_road_is_not_a_length_along_it(self):
        res = self._measure(band=[[100, 100], [180, 100], [180, 110], [100, 110]])
        self.assertEqual(res, {'reason': 'aucune bande entière le long de la route', 'bands': 0})

    def test_without_ground_calibration_nothing_is_measured(self):
        from types import SimpleNamespace
        from wama_lab.cam_analyzer.utils import ortho_markings as om
        self.assertEqual(om.length_pitch(SimpleNamespace(config={}), 'front', {'yaw': 0.0}, []),
                         {'reason': 'aucune calibration sol', 'bands': 0})

    def test_a_band_cut_by_the_image_edge_is_not_whole(self):
        from wama_lab.cam_analyzer.utils.ortho_markings import whole_band
        self.assertTrue(whole_band(self.BAND, 384, 248))
        self.assertFalse(whole_band([[0, 100], [110, 100], [110, 180]], 384, 248))
        self.assertFalse(whole_band([[100, 100], [110, 100], [110, 247]], 384, 248))
        self.assertFalse(whole_band(self.BAND, None, None))
        self.assertFalse(whole_band([[100, 100], [110, 100]], 384, 248))

    def test_the_band_is_matched_to_the_crossing_that_holds_it(self):
        from wama_lab.cam_analyzer.utils.ortho_markings import crossing_width_for_band
        band = [(5.0, 5.0), (5.5, 5.0), (5.5, 9.0), (5.0, 9.0)]
        self.assertEqual(crossing_width_for_band(band, [self.CROSSING], (0.0, 0.0)), 4.0)
        self.assertIsNone(crossing_width_for_band(band, [[(-4.0, 30.0), (8.0, 30.0), (8.0, 34.0), (-4.0, 34.0)]],
                                                  (0.0, 0.0)), 'un passage à plus de 8 m le long de la route')
        self.assertIsNone(crossing_width_for_band(band, [[(-4.0, 5.0), (4.5, 5.0), (4.5, 9.0), (-4.0, 9.0)]],
                                                  (0.0, 0.0)), 'un passage qui ne la contient pas en travers')
        far = [(5.0, 25.0), (5.5, 25.0), (5.5, 29.0), (5.0, 29.0)]
        self.assertIsNone(crossing_width_for_band(far, [[(-4.0, 25.0), (8.0, 25.0), (8.0, 29.0), (-4.0, 29.0)]],
                                                  (0.0, 0.0)), 'trop loin pour être vue entière')

    def _entry(self, **kw):
        from wama_lab.cam_analyzer.utils.homography_estimator import calibration_geometry
        entry = {'value': 12.28, 'ci95': [11.48, 12.95], 'bands': 33, 'passes': 13, 'height_m': 2.4,
                 'geometry': calibration_geometry({'yaw': 0.0, 'fov_h': 100.0})}
        entry.update(kw)
        return entry

    def test_a_measure_applies_with_enough_bands_a_narrow_interval_and_the_same_camera(self):
        from wama_lab.cam_analyzer.utils.ortho_markings import length_pitch_is_usable
        geo, cal = {'yaw': 0.0, 'fov_h': 100.0}, {'height_m': 2.4}
        self.assertEqual(length_pitch_is_usable(self._entry(), geo, cal), 12.28)
        self.assertIsNone(length_pitch_is_usable(self._entry(bands=19), geo, cal))
        self.assertIsNone(length_pitch_is_usable(self._entry(ci95=[11.0, 13.5]), geo, cal))
        self.assertIsNone(length_pitch_is_usable(self._entry(ci95=None), geo, cal))
        self.assertIsNone(length_pitch_is_usable({'reason': 'aucune calibration sol', 'bands': 0}, geo, cal))
        self.assertIsNone(length_pitch_is_usable(self._entry(), {'yaw': 2.0, 'fov_h': 100.0}, cal),
                          'mesurée sous une autre orientation de caméra')
        self.assertIsNone(length_pitch_is_usable(self._entry(), geo, {'height_m': 2.3}),
                          'mesurée à une autre hauteur de calibration')
        self.assertIsNone(length_pitch_is_usable(None))

    def test_the_measured_pitches_are_served_only_under_the_flag(self):
        from wama_lab.cam_analyzer.utils.ortho_markings import marking_pitches
        geo = {'front': {'yaw': 0.0, 'fov_h': 100.0}, 'left': {'yaw': 270.0, 'fov_h': 100.0}}
        session = self._session()
        session.config['ground_calib']['left'] = {'pitch_deg': 20.0, 'height_m': 2.3}
        session.results_summary = {'marking_control': {'length_pitch': {
            'front': self._entry(), 'left': {'reason': 'aucune bande entière le long de la route', 'bands': 0}}}}
        self.assertEqual(marking_pitches(session, geo), {}, 'bascule éteinte : rien')
        session.config['features'] = {'marking_pitch': True}
        self.assertEqual(marking_pitches(session, geo), {'front': 12.28})

    def test_the_landmark_pitch_comes_before_the_parked_cars_spacing(self):
        """Préséance : une caméra mesurée sur les bandes prend ce tangage, même sous ⚑ offset_pitch_calib ;
        une caméra sans mesure garde celui de l'écartement des garés."""
        from unittest import mock
        offset = {'from_deg': 15.0, 'pitch_deg': 13.55, 'gap_before_m': 0.5, 'gap_after_m': 0.0, 'objects': 100}
        session = self._session(offset_pitch={'front': offset, 'rear': dict(offset, pitch_deg=15.75)})
        geo = {'front': {}, 'rear': {}}
        with mock.patch.object(mt, 'ground_projector_for',
                               side_effect=lambda s, pos, g, pitch_deg=None: ('gp', pitch_deg)):
            imposed = mt.session_ground_projectors(session, geo, True, marking={'front': 12.28})
            off = mt.session_ground_projectors(session, geo, True, marking={})
            with mock.patch('wama_lab.cam_analyzer.utils.ortho_markings.marking_pitches',
                            return_value={'rear': 16.8}) as read:
                read_under_flag = mt.session_ground_projectors(session, geo, False)
        self.assertEqual({p: v[1] for p, v in imposed.items()}, {'front': 12.28, 'rear': 15.75})
        self.assertEqual({p: v[1] for p, v in off.items()}, {'front': 13.55, 'rear': 15.75})
        self.assertEqual({p: v[1] for p, v in read_under_flag.items()}, {'front': None, 'rear': 16.8})
        read.assert_called_once()

    def test_declared_off_in_the_camera_geometry_family_and_wired_through_the_control(self):
        from wama_lab.cam_analyzer.utils.features import FEATURE_FAMILIES
        from wama_lab.cam_analyzer.utils import ortho_markings as om
        f = {x.key: x for x in FEATURES}['marking_pitch']
        self.assertFalse(f.default)
        self.assertEqual(f.scope, 'compute')
        for process in ('global_tracking', 'object_dimensions', 'marking_control', 'indicators'):
            self.assertIn(process, f.processes)
        family = {fam.key: fam for fam in FEATURE_FAMILIES}['camera_geometry']
        self.assertEqual(family.features[family.features.index('steady_reference_camera') + 1], 'marking_pitch')
        control = inspect.getsource(om.camera_marking_control)
        self.assertIn('marking={}', control, 'le contrôle mesure sans relire sa mesure précédente')
        self.assertIn('length_pitch(session, cam.position, g, candidates)', control)
        # mesurée bascule éteinte aussi : une erreur ne fait pas échouer le contrôle (revérification du 2026-12-26)
        self.assertIn("pitches[cam.position] = {'reason': f'erreur de la mesure : {exc}'", control)
        tracker = inspect.getsource(mt.annotate_global_tracks)
        self.assertIn('_marks = marking_pitches(session, _geo)', tracker)
        # dit « servi » aux seules caméras projetées au sol dans ce calcul (revérification du 2026-12-26)
        self.assertIn("'marking_pitch_applied': {p: v for p, v in _marks.items() if p in _gproj}", tracker)


class StableGroundCalibTest(SimpleTestCase):
    """⚑ stable_ground_calib (2026-12-23) : sous ⚑ depth_estimation, le repli d'une caméra sur l'homographie
    ne fait plus refaire toute la calibration sol à chaque tracking (mesuré : gauche 20 → 24°)."""
    DEPTH_FRONT = {'front': {'source': 'depth'}, 'rear': {'source': 'homographie'}, 'left': {}}

    def test_by_default_a_fallback_recalibrates_at_every_tracking(self):
        """Le comportement d'avant, bascule éteinte, à l'identique."""
        from wama_lab.cam_analyzer.utils.homography_estimator import ground_calib_refresh_needed as need
        self.assertTrue(need(self.DEPTH_FRONT, 'depth', []))
        self.assertFalse(need({'front': {'source': 'depth'}}, 'depth', []))
        self.assertFalse(need({'rear': {'source': 'homographie'}}, 'homographie', []))

    def test_kept_only_a_change_of_wanted_source_recalibrates(self):
        from wama_lab.cam_analyzer.utils.homography_estimator import ground_calib_refresh_needed as need
        self.assertFalse(need(self.DEPTH_FRONT, 'depth', [], keep_fallbacks=True), 'repli légitime')
        self.assertTrue(need({'rear': {'source': 'homographie'}}, 'depth', [], keep_fallbacks=True),
                        'la profondeur vient d\'être cochée')
        self.assertTrue(need(self.DEPTH_FRONT, 'homographie', [], keep_fallbacks=True),
                        'la profondeur vient d\'être décochée')
        self.assertFalse(need({'rear': {'source': 'homographie'}}, 'homographie', [], keep_fallbacks=True))

    def test_missing_or_stale_always_recalibrates_and_nothing_without_a_source(self):
        from wama_lab.cam_analyzer.utils.homography_estimator import ground_calib_refresh_needed as need
        for keep in (False, True):
            self.assertTrue(need({}, 'depth', [], keep_fallbacks=keep))
            self.assertTrue(need(self.DEPTH_FRONT, 'depth', ['rear'], keep_fallbacks=keep))
            self.assertFalse(need({}, None, [], keep_fallbacks=keep))

    def test_declared_off_and_read_by_the_tracking(self):
        from wama_lab.cam_analyzer import tasks
        from wama_lab.cam_analyzer.utils.features import FEATURE_FAMILIES
        f = {x.key: x for x in FEATURES}['stable_ground_calib']
        self.assertFalse(f.default)
        self.assertEqual(f.scope, 'compute')
        self.assertIn('global_tracking', f.processes)
        self.assertIn('stable_ground_calib', {fam.key: fam for fam in FEATURE_FAMILIES}['camera_geometry'].features)
        from wama_lab.cam_analyzer.utils.tracking_inputs import prepare_tracking_inputs
        self.assertIn('prepare_tracking_inputs(', inspect.getsource(tasks._run_global_tracking))
        self.assertIn("keep_fallbacks=_ff0.get('stable_ground_calib', False)",
                      inspect.getsource(prepare_tracking_inputs))

    def _depth_pass(self, calib, **switches):
        """La passe « Calculs profondeur » jouée sur `calib`, sans base ni carte : (résumé, calibrations refaites)."""
        from unittest import mock
        from wama_lab.cam_analyzer import tasks
        from wama_lab.cam_analyzer.utils import depth_estimator, homography_estimator, pass_tracking
        session = mock.Mock(config={'ground_calib': calib, 'features': switches}, results_summary={}, user_id=1)
        plane = {'pitch_deg': 15.5, 'height_m': 2.4, 'scale': 1.0}
        redone = {'left': {'source': 'depth', 'pitch_deg': 15.5}}
        with mock.patch('wama_lab.cam_analyzer.models.AnalysisSession.objects') as sessions, \
                mock.patch('wama_lab.cam_analyzer.models.DepthFrame.objects'), \
                mock.patch.object(tasks, 'close_old_connections'), mock.patch.object(tasks, '_console'), \
                mock.patch.object(pass_tracking, 'mark_started'), mock.patch.object(pass_tracking, 'mark_failed'), \
                mock.patch.object(pass_tracking, 'mark_completed') as completed, \
                mock.patch.object(depth_estimator, 'ground_plane_from_stored_depth', return_value=plane), \
                mock.patch.object(depth_estimator, 'depth_distance_report', return_value=None), \
                mock.patch.object(homography_estimator, 'stale_calibrations', return_value=[]), \
                mock.patch.object(homography_estimator, 'store_ground_calib', return_value=redone) as store:
            sessions.select_related.return_value.get.return_value = session
            tasks.compute_depth_calc_task.run('x')
        self.assertEqual(session.results_summary['depth_planes']['left'], plane, 'le plan des cartes reste mesuré')
        return completed.call_args.kwargs['output_summary'], store.call_count

    def test_the_depth_pass_keeps_the_plane_in_service_when_ticked(self):
        """Décision de Fabien, 2026-12-30 : « Calculs profondeur » ré-estimait le plan à chaque lancement, bascule
        cochée ou non (gauche 20 → 15,5°, mobiles hors chaussée par caméra 24,6 → 35,0 %)."""
        depth = {'depth_estimation': True}
        summary, redone = self._depth_pass(self.DEPTH_FRONT, stable_ground_calib=True, **depth)
        self.assertEqual((redone, summary['ground_calib'], summary['ground_calib_kept']), (0, self.DEPTH_FRONT, True))
        summary, redone = self._depth_pass(self.DEPTH_FRONT, stable_ground_calib=False, **depth)
        self.assertEqual((redone, summary['ground_calib_kept']), (1, False), 'bascule éteinte : comme avant')
        for calib, why in (({}, 'aucune calibration'), ({'rear': {'source': 'homographie'}}, 'profondeur cochée depuis')):
            self.assertEqual(self._depth_pass(calib, stable_ground_calib=True, **depth)[1], 1, why)


class StableLearnedMeasuresTest(SimpleTestCase):
    """⚑ stable_learned_measures (2026-12-28, Fabien : « on mélange des calibrations et mesures plus ou moins
    périmées à de nouvelles ») : l'inclinaison par l'écartement des garés et les courbes de distance, apprises
    par un tracking pour le suivant, restent tant que leur calibration est en service — et ne servent plus
    dès qu'elle change."""
    BASIS = {'front': {'pitch_deg': 13.05, 'height_m': 2.4, 'geometry': {'k1': 0.69}}}
    OTHER = {'front': {'pitch_deg': 14.0, 'height_m': 2.4, 'geometry': {'k1': 0.69}}}
    OLD = {'offset_pitch': {'front': {'pitch_deg': 13.55}}, 'range_bias': {'front': {'objects': 245}}}
    NEW = {'offset_pitch': {'front': {'pitch_deg': 13.3}}, 'range_bias': {'front': {'objects': 273}}}

    def _config(self, **stamps):
        return {'features': {}, **self.OLD, **({'learned_basis': stamps} if stamps else {})}

    def _run(self, config, basis, keep, measured=NEW):
        """Ce que fait un tracking : la config qu'il SERT à son calcul, puis celle qu'il laisse."""
        from wama_lab.cam_analyzer.utils import homography_estimator as he
        states = he.learned_measures_states(config, basis, keep=keep)
        served = he.without_outdated_measures(config, states)
        return served, he.with_learned_measures(served, basis, states, measured)

    def test_switched_off_every_tracking_serves_the_previous_measures_then_replaces_them(self):
        """Le comportement d'avant, quelle que soit la calibration sous laquelle elles ont été apprises."""
        for stamps in ({}, dict.fromkeys(self.OLD, self.BASIS), dict.fromkeys(self.OLD, self.OTHER)):
            served, left = self._run(self._config(**stamps), self.BASIS, keep=False)
            for key in self.OLD:
                self.assertEqual(served[key], self.OLD[key])
                self.assertEqual(left[key], self.NEW[key])
                self.assertEqual(left['learned_basis'][key], self.BASIS, 'dit sous quoi elle a été apprise')

    def test_kept_two_trackings_in_a_row_serve_the_same_measures(self):
        config = self._config(**dict.fromkeys(self.OLD, self.BASIS))
        served, left = self._run(config, self.BASIS, keep=True)
        self.assertEqual((served, left), (config, config))
        self.assertEqual(self._run(left, self.BASIS, keep=True), (config, config))

    def test_a_measure_learned_under_another_calibration_is_neither_served_nor_kept(self):
        config = self._config(offset_pitch=self.OTHER, range_bias=self.BASIS)
        served, left = self._run(config, self.BASIS, keep=True)
        self.assertNotIn('offset_pitch', served)
        self.assertEqual(served['range_bias'], self.OLD['range_bias'], 'chaque mesure se juge à part')
        self.assertEqual((left['offset_pitch'], left['range_bias']),
                         (self.NEW['offset_pitch'], self.OLD['range_bias']))
        self.assertEqual(self._run(left, self.BASIS, keep=True), (left, left), 'réapprise, elle reste')

    def test_a_measure_this_tracking_could_not_relearn_does_not_come_back_as_current(self):
        config = self._config(**dict.fromkeys(self.OLD, self.OTHER))
        _served, left = self._run(config, self.BASIS, keep=True, measured={'range_bias': self.NEW['range_bias']})
        self.assertNotIn('offset_pitch', left)
        self.assertEqual(left['learned_basis'], {'range_bias': self.BASIS})
        # bascule éteinte, l'ancienne reste — sous SA calibration, pas sous la neuve
        _served, left = self._run(config, self.BASIS, keep=False, measured={'range_bias': self.NEW['range_bias']})
        self.assertEqual(left['learned_basis'], {'offset_pitch': self.OTHER, 'range_bias': self.BASIS})

    def test_a_new_session_learns_first_then_keeps(self):
        served, left = self._run({}, self.BASIS, keep=True)
        self.assertEqual(served, {})
        self.assertEqual({k: left[k] for k in self.NEW}, self.NEW)
        self.assertEqual(self._run(left, self.BASIS, keep=True, measured=self.OLD), (left, left))
        # des mesures d'avant la bascule ne disent pas sous quoi elles valent : réapprises une fois
        self.assertEqual(self._run(self._config(), self.BASIS, keep=True)[1]['range_bias'], self.NEW['range_bias'])

    def test_the_basis_follows_the_calibration_and_the_geometry_in_service(self):
        from types import SimpleNamespace
        from wama_lab.cam_analyzer.utils.homography_estimator import learned_measures_basis
        def basis(**config):
            return learned_measures_basis(SimpleNamespace(config=config, results_summary={}))
        calib = {'front': {'pitch_deg': 13.05, 'height_m': 2.4}}
        ref = basis(ground_calib=calib)
        self.assertEqual(ref, basis(ground_calib=calib, range_bias={'front': {}}))
        self.assertNotEqual(ref, basis(ground_calib={'front': {'pitch_deg': 13.05, 'height_m': 2.5}}))
        self.assertNotEqual(ref, basis(ground_calib={'front': {'pitch_deg': 14.0, 'height_m': 2.4}}))
        self.assertNotEqual(ref, basis(ground_calib=calib, camera_yaw={'left': -60.0}),
                            'la géométrie en service, même sans recalibration')
        import json
        self.assertEqual(ref, json.loads(json.dumps(ref)), 'relue de la base, elle se compare telle quelle')

    def test_declared_off_and_wired_around_the_computation(self):
        from wama_lab.cam_analyzer import tasks
        from wama_lab.cam_analyzer.utils.features import FEATURE_FAMILIES
        f = {x.key: x for x in FEATURES}['stable_learned_measures']
        self.assertFalse(f.default)
        self.assertEqual((f.scope, f.processes), ('compute', ('global_tracking',)))
        self.assertIsNone(f.legacy, 'la cocher ne périme pas un tracking fait : elle ne change que ce qu\'il laisse')
        family = {fam.key: fam for fam in FEATURE_FAMILIES}['camera_geometry'].features
        self.assertEqual(family[family.index('stable_ground_calib') + 1], 'stable_learned_measures')
        for key in ('range_bias', 'offset_pitch', 'learned_basis'):
            self.assertNotIn(f"_cfg['{key}']", inspect.getsource(tasks._run_global_tracking),
                             'une seule règle range les mesures apprises')

    def _track(self, config):
        """La VRAIE tâche, le calcul du suivi seul simulé : (config servie, session, champs enregistrés, console)."""
        import copy
        from types import SimpleNamespace
        from unittest import mock
        from wama_lab.cam_analyzer import tasks
        from wama_lab.cam_analyzer.utils import pass_tracking
        served, saved, said = [], [], []
        session = SimpleNamespace(
            id='s', pk='s', user_id=1, profile=None, config=copy.deepcopy(config), results_summary={},
            gps_track=[], intersection_windows=[], cameras=mock.MagicMock(), save=lambda **kw: saved.extend(kw.get('update_fields') or []))

        def compute(s):
            served.append(copy.deepcopy(s.config))
            return {'tracks': 0, 'offset_pitch': {'front': {'from_deg': 13.55, 'pitch_deg': 13.3, 'gap_before_m': 0.1,
                                               'gap_after_m': 0.0, 'objects': 100, 'anchor': 'left'}},
                    'range_bias': {'front': {'objects': 273, 'ground': [], 'box': [], 'reference': 'ground'}}}
        with mock.patch.object(tasks, '_console', lambda _u, msg, *a, **k: said.append(msg)), \
                mock.patch.object(mt, 'annotate_global_tracks', compute), \
                mock.patch.object(pass_tracking, 'mark_started'), \
                mock.patch.object(pass_tracking, 'mark_completed'), \
                mock.patch.object(pass_tracking, 'mark_failed'):
            tasks._run_global_tracking(session)
        return served[0], session, saved, said

    def test_the_task_serves_and_leaves_the_measures_the_rule_says(self):
        from types import SimpleNamespace
        from wama_lab.cam_analyzer.utils.homography_estimator import learned_measures_basis
        config = {'features': {'stable_learned_measures': True, 'gps_latency': False}, **self.OLD}
        basis = learned_measures_basis(SimpleNamespace(config=config, results_summary={}))
        config['learned_basis'] = {k: basis for k in self.OLD}
        # gardées : servies telles quelles, la config ne bouge pas, la mesure du jour reste au résumé
        served, session, saved, said = self._track(config)
        self.assertEqual((served, session.config), (config, config))
        self.assertNotIn('config', saved)
        self.assertEqual(session.results_summary['offset_pitch']['front']['pitch_deg'], 13.3)
        self.assertEqual(session.results_summary['learned_measures']['states'],
                         {'offset_pitch': 'kept', 'range_bias': 'kept'})
        self.assertTrue([m for m in said if m.startswith('Mesures apprises gardées')])
        # la calibration a changé : ni servies ni perdues, réapprises pour le suivant
        served, session, saved, said = self._track({**config, 'ground_calib': {'front': {
            'pitch_deg': 14.0, 'height_m': 2.4}}})
        self.assertFalse(set(self.OLD) & set(served))
        self.assertEqual(session.config['offset_pitch']['front']['pitch_deg'], 13.3)
        self.assertEqual(session.results_summary['learned_measures']['previous'], self.OLD)
        self.assertIn('config', saved)
        self.assertTrue([m for m in said if m.startswith('Mesures apprises écartées')])
        # bascule éteinte : la règle historique
        served, session, saved, _said = self._track({**config, 'features': {'gps_latency': False}})
        self.assertEqual(served['offset_pitch'], self.OLD['offset_pitch'])
        self.assertEqual(session.config['offset_pitch']['front']['pitch_deg'], 13.3)
        self.assertIn('config', saved)


class ParkedLongExposureTest(SimpleTestCase):
    """⚑ parked_long_exposure (2026-10-06) : les fragments d'un garé, hors voies et immobiles, réunis avant
    de juger — la position fixe et le cap se prennent sur toutes ses observations. Emprise simulée : une
    chaussée de 7 m le long de l'axe est (y ∈ [−3,5 ; 3,5])."""

    def _road(self):
        from shapely.geometry import box
        fp = box(-100, -3.5, 300, 3.5)
        return fp, fp.boundary

    @staticmethod
    def _hist(e, n, t0, k=12, step=0.0):
        return [(i, t0 + i / 12.0, e + step * i, n, 'car') for i in range(k)]

    def test_only_still_fragments_off_the_road_are_candidates(self):
        fp, edge = self._road()
        hist = {1: self._hist(10, 6.0, 0), 2: self._hist(10, 0.0, 0),          # garé ; arrêté SUR la voie
                3: self._hist(10, 6.0, 0, k=40, step=0.5),                     # roule hors voie (20 m)
                4: self._hist(30, 6.0, 0)}                                     # un vélo garé
        votes = {1: {'car': 3.0}, 2: {'car': 3.0}, 3: {'car': 3.0}, 4: {'bicycle': 1.0}}
        cands = mt.long_exposure_candidates(hist, votes, fp, edge)
        self.assertEqual(sorted(c[0] for c in cands), [1, 4])
        self.assertEqual(dict((c[0], c[4]) for c in cands)[4], 'two_wheel')

    def test_two_boxes_of_one_image_are_two_objects(self):
        obs = [(5, 'left', 1, 11, 0, 0, [0, 0, 40, 30]), (5, 'left', 2, 12, 0, 0, [100, 0, 140, 30]),
               (6, 'left', 1, 11, 0, 0, [0, 0, 40, 30]), (6, 'front', 3, 13, 0, 0, [0, 0, 40, 30])]
        conf = mt.distinct_box_conflicts(obs, {11, 12, 13}, lambda g: g)
        self.assertEqual(conf, {frozenset((11, 12))})          # 13 vu par une AUTRE caméra : pas un conflit

    def test_declared_off_measured_and_wired_before_the_parked_decision(self):
        f = {x.key: x for x in FEATURES}['parked_long_exposure']
        self.assertFalse(f.default)
        self.assertEqual(f.scope, 'compute')
        src = inspect.getsource(mt.annotate_global_tracks)
        self.assertIn("if _feat.get('parked_long_exposure', False) and _footprint is not None:", src)
        self.assertLess(src.index('long_exposure_groups(_frag'), src.index('stationary_gids = []'))
        self.assertIn("'parked_twins': parked_twins", src)


class TrajectoryTwinMergeTest(SimpleTestCase):
    """⚑ trajectory_twin_merge (2026-10-06) : le geste de la métrique « doublons »."""

    def test_declared_off_and_wired_after_the_stitch_never_across_families(self):
        f = {x.key: x for x in FEATURES}['trajectory_twin_merge']
        self.assertFalse(f.default)
        self.assertEqual(f.scope, 'compute')
        src = inspect.getsource(mt.annotate_global_tracks)
        self.assertIn("if _feat.get('trajectory_twin_merge', False):", src)
        self.assertLess(src.index('trajectory_twins(['), src.index('stationary_gids = []'))
        self.assertIn('if not families_conflict(_fam_tw.get(g), _fam_tw.get(r))', src)
        self.assertIn("'trajectory_twins': _twins", src)


class ParkedTwinMergeTest(SimpleTestCase):
    """⚑ parked_twin_merge (2026-10-28) : les garés en double SUSPECTS réunis, après les portes."""

    def test_declared_off_and_wired_after_the_gates_before_the_anchors(self):
        f = {x.key: x for x in FEATURES}['parked_twin_merge']
        self.assertFalse(f.default)
        self.assertEqual(f.scope, 'compute')
        src = inspect.getsource(mt.annotate_global_tracks)
        self.assertIn("if _feat.get('parked_twin_merge', False) and stationary_gids:", src)
        # après la décision des garés (porte par porte), avant leurs positions fixes et le cap
        self.assertLess(src.index("_gate_by_gid[gid] = compact"), src.index('parked_twin_groups(_objs, _two, twin_m=PARKED_TWIN_M)'))
        self.assertLess(src.index('parked_twin_groups(_objs, _two, twin_m=PARKED_TWIN_M)'), src.index('_anchor_tmp = {}'))
        self.assertIn("'parked_twin_merge': _ptm", src)
        # la racine d'un groupe n'entre pas dans la référence de calibration (compacité non jugée)
        self.assertIn('calibration_reference = [g for g in calibration_reference if g not in _pt]', src)

    def test_the_measure_counts_the_pairs_by_kind_on_the_final_anchors(self):
        src = inspect.getsource(mt.annotate_global_tracks)
        self.assertLess(src.index('_anchor_tmp[gid] = (me, mn, hd)'), src.index('parked_twin_kinds = '))
        self.assertIn("'parked_twin_kinds': parked_twin_kinds", src)


class ParkedAndTwinsReportTest(SimpleTestCase):
    """Les bilans des garés et des jumelles arrivent au RÉSUMÉ et en console (2026-10-07 : calculés par le
    tracker, ils n'étaient ni l'un ni l'autre — un premier tracking réel ne les montrait pas)."""

    def test_the_task_reports_the_parked_twins_and_the_levers(self):
        from wama_lab.cam_analyzer import tasks
        src = inspect.getsource(tasks._run_global_tracking)
        for key in ("rs['parked_twins']", "rs['parked_twin_kinds']", "rs['parked_twin_merge']",
                    "rs['parked_long_exposure']", "rs['trajectory_twins']"):
            self.assertIn(key, src)


class MovedAssociationPiecesTest(SimpleTestCase):
    """2026-11-26 (`ROADMAP §17quater` 2c) : the four association pieces live in the Data world
    (`wama_data.functions.kinematics.track_association`), moved word for word ; the global tracker
    reads them from there, its families of vehicles passed to the common vote."""

    def test_the_global_tracker_reads_the_moved_pieces(self):
        from wama_data.functions.kinematics import track_association as moved
        for name in ('claims_distinct_box', 'one_to_one_stitches', 'duplicate_chain_merges'):
            self.assertIs(getattr(moved, name), getattr(mt, name), name)
        self.assertEqual('four_wheel', mt.dominant_family({'car': 5.0, 'truck': 2.0}),
                         'its own families, through the common piece')



class Sam3ResampleZonesTest(SimpleTestCase):
    """REPRISE par ligne SAM3 (2026-12-24 — Fabien : « en une seule passe, par détection automatique des zones
    d'intérêt et repassage image par image […] la fréquence de la source ou une décimation à régler […] et pas
    forcément que les passages piétons ») : une ligne de prompts demande que ses zones soient reprises à une
    image sur N de la source ; ses zones viennent de la lecture de base (« détectée ») et/ou de la carte (un
    passage piéton de l'orthophoto en vue). Remplace le réglage de profil `sam3_crossing_fps` du matin.
    Pose simulée pour les zones « carte » : la navette roule plein nord à 1 m/s, temps GPS = temps vidéo +
    100 s ; un passage de 8 m × 4 m à 49-53 m du départ."""

    CROSSING = [[49.0, -4.0], [49.0, 4.0], [53.0, 4.0], [53.0, -4.0]]   # (lat, lon) ↦ (nord, est)

    def _run(self, ortho, track_len=101):
        from types import SimpleNamespace
        from unittest import mock
        import numpy as np
        from wama_data.functions.geometry import landmark_visibility as lv
        from wama_lab.cam_analyzer.utils import ortho_markings as om
        seen = []
        real = lv.landmark_view_spans

        def spy(traj, polygons, **kw):
            seen.append(len(polygons))
            return real(traj, polygons, **kw)

        traj = np.array([[100.0 + t, 0.0, float(t), 0.0] for t in range(track_len)])
        session = SimpleNamespace(results_summary={'ortho_markings': ortho})
        geo = {'front': {'yaw': 0.0, 'fov_h': 90.0, 'mount': (0.0, 0.0)},
               'rear': {'yaw': 180.0, 'fov_h': 90.0, 'mount': (0.0, 0.0)}}
        with mock.patch('wama_lab.cam_analyzer.utils.ego_pose.effective_gps_track',
                        return_value=[{}] * track_len), \
                mock.patch('wama_lab.cam_analyzer.utils.prediction_adapter.make_local_frame',
                           return_value=lambda lat, lon: (lon, lat)), \
                mock.patch('wama_lab.cam_analyzer.utils.prediction_adapter.shuttle_trajectory', return_value=traj), \
                mock.patch('wama_lab.cam_analyzer.utils.prediction_adapter.antenna_offset', return_value=(0, 0)), \
                mock.patch('wama_lab.cam_analyzer.utils.prediction_adapter.camera_geometry', return_value=geo), \
                mock.patch('wama_lab.cam_analyzer.utils.prediction_adapter.gps_time_mapping',
                           return_value=(1.0, 100.0)), \
                mock.patch.object(lv, 'landmark_view_spans', side_effect=spy):
            return om.crossing_view_spans(session, ['front', 'rear', 'left']), seen

    def test_a_row_asks_for_resampling_with_a_step_and_its_zone_sources(self):
        from wama_lab.cam_analyzer.utils.sam3_road_analyzer import resample_lines
        rows = [{'label': 'crossing', 'prompt': 'zebra crossing', 'resample_step': '1',
                 'resample_zones': ['map', 'detected', 'other']},
                {'label': 'shark_teeth', 'prompt': 'triangles', 'resample_step': 3},
                {'label': 'stop_line', 'prompt': 'stop line'},                       # pas de reprise
                {'label': 'empty', 'prompt': ' ', 'resample_step': 1},               # sans prompt
                {'label': 'bad', 'prompt': 'x', 'resample_step': 'n'}]
        self.assertEqual(resample_lines(rows), [
            {'label': 'crossing', 'step': 1, 'zones': ['map', 'detected']},
            {'label': 'shark_teeth', 'step': 3, 'zones': ['detected']}])

    def test_zones_surround_the_detections_and_join_the_map_spans(self):
        from wama_lab.cam_analyzer.utils.sam3_road_analyzer import resample_zones
        detected = {'label': 'crossing', 'step': 1, 'zones': ['detected']}
        self.assertEqual(resample_zones(detected, [10.5, 10.0, 20.0], 0.5, [[30.0, 31.0]]),
                         [[9.5, 11.0], [19.5, 20.5]])
        both = {**detected, 'zones': ['detected', 'map']}
        self.assertEqual(resample_zones(both, [10.0], 0.5, [[10.4, 12.0], [30.0, 31.0]]),
                         [[9.5, 12.0], [30.0, 31.0]])
        self.assertEqual(resample_zones({**detected, 'zones': ['map']}, [10.0], 0.5), [])

    def test_the_map_zones_are_a_declared_scope_reader_and_the_rows_are_watched(self):
        from wama_lab.cam_analyzer.models import AnalysisProfile
        from wama_lab.cam_analyzer.utils import pass_tracking as pt
        sam3 = {p.key: p for p in pt.PASSES}['sam3_markings']
        self.assertEqual(sam3.scope_readers, ('crossing_view_spans',))
        self.assertIn('sam3_markings_prompts', pt._WATCHED['sam3_markings'])
        self.assertNotIn('sam3_crossing_fps', {f.name for f in AnalysisProfile._meta.get_fields()})

    def test_spans_are_in_video_time_per_camera_and_the_crossings_are_deduplicated(self):
        # le même passage porté par deux fenêtres d'un carrefour ne compte qu'une fois
        out, seen = self._run({'3': [{'poly_latlon': self.CROSSING}], '4': [{'poly_latlon': self.CROSSING}]})
        self.assertEqual(seen, [1, 1])
        self.assertNotIn('left', out, 'une caméra sans géométrie déclarée est laissée de côté')
        # l'avant le voit dès que son bord proche est à 40 m (nord 9, temps vidéo 9) moins 1 s d'élargissement
        self.assertAlmostEqual(out['front'][0][0], 8.0, delta=0.3)
        # l'arrière, jusqu'à ce que son bord lointain soit à 40 m derrière (nord 93) plus 1 s
        self.assertAlmostEqual(out['rear'][-1][1], 94.0, delta=0.3)

    def test_without_crossings_or_track_it_says_why(self):
        self.assertIn('reason', self._run({})[0])
        self.assertIn('reason', self._run({'3': [{'poly_latlon': self.CROSSING}]}, track_len=1)[0])
        self.assertIn('reason', self._run({'3': [{'poly_latlon': [[1, 2]]}]})[0])

    def test_the_profile_rows_edit_the_step_and_the_zone_sources(self):
        from pathlib import Path
        from wama_lab.cam_analyzer import views
        js = (Path(views.__file__).parent / 'static/cam_analyzer/js/index.js').read_text(encoding='utf-8')
        self.assertIn("window._sam3FieldChange(${i}, 'resample_step', parseInt(this.value, 10) || null)", js)
        self.assertIn("window._sam3ZoneToggle(${i}, '${z}', this.checked)", js)
        self.assertIn("row.resample_zones = ['detected', 'map'].filter(z => zones.has(z));", js)


class ReusedTrackNumberTest(SimpleTestCase):
    """⚑ split_reused_track_ids (2026-12-26) : le suivi par caméra repart à 1 à chaque fenêtre, donc le même
    numéro désigne un AUTRE véhicule plus loin. Mesuré sur `4da52df3` : un événement de voie de 7 235 s, et
    13 899 TTC sous 3 s inventés à l'arrière. Chaque lecteur est éprouvé bascule allumée ET éteinte."""

    def _session(self, on):
        from types import SimpleNamespace
        return SimpleNamespace(config={'features': {'split_reused_track_ids': on}}, gps_track=[], id='fake')

    def _frames(self, *seen, **det):
        """Une image par (instant, champs de la détection), piste numéro 7."""
        from types import SimpleNamespace
        return [SimpleNamespace(timestamp=t, frame_number=int(t * 12),
                                detections=[{'track_id': 7, 'class_name': 'car', **det, **extra}])
                for t, extra in seen]

    def test_a_number_seen_again_after_a_gap_is_another_vehicle(self):
        from wama_lab.cam_analyzer.utils.local_tracks import LocalTracks
        tracks = LocalTracks()
        keys = [tracks.key(7, t) for t in (0.0, 3.9, 7.9, 12.0, 13.0)]
        self.assertEqual([(7, 0.0)] * 3 + [(7, 12.0)] * 2, keys, '4 s juste ne coupe pas, 4,1 s coupe')
        self.assertEqual((8, 13.0), tracks.key(8, 13.0))
        whole = LocalTracks(split=False)
        self.assertEqual({(7, 0.0)}, {whole.key(7, t) for t in (0.0, 500.0, 7000.0)})

    def test_a_lane_event_stops_with_its_vehicle(self):
        from types import SimpleNamespace
        from unittest import mock

        from wama_lab.cam_analyzer import models, tasks

        def events(on):
            rows, frames = [], self._frames((0.0, {}), (1.0, {}), (4.5, {'lane_id': None}), (8.0, {}), (7000.0, {}),
                                            (7001.0, {}), lane_id=2, in_shuttle_lane=True)
            query = mock.MagicMock()
            query.only.return_value.order_by.return_value.iterator.return_value = frames

            class Event(SimpleNamespace):
                objects = SimpleNamespace(filter=lambda **k: SimpleNamespace(delete=lambda: None),
                                          bulk_create=lambda new, **k: rows.extend(new))
            with mock.patch.object(models, 'LaneEvent', Event), \
                    mock.patch.object(models, 'DetectionFrame', SimpleNamespace(
                        objects=SimpleNamespace(filter=lambda **k: query))):
                tasks._compute_lane_events(SimpleNamespace(session=self._session(on)), [])
            return [(e.track_id, e.t_enter, e.t_exit) for e in rows]
        self.assertEqual([(7, 0.0, 8.0), (7, 7000.0, 7001.0)], events(True),
                         'une image sans voie ne coupe pas le passage : le véhicule était là')
        self.assertEqual([(7, 0.0, 7001.0)], events(False))

    def test_the_next_vehicle_does_not_inherit_the_distance_of_the_previous_one(self):
        from wama_lab.cam_analyzer import tasks

        def ttc(on):
            kin = tasks._track_kinematics(self._session(on))
            for i in range(12):
                kin.update(7, i / 12, 40.0)
            return [kin.update(7, 500 + i / 12, 8.0)['ttc_s'] for i in range(12)]
        self.assertEqual([None] * 12, ttc(True), 'arrêtée à 8 m : aucune approche')
        self.assertTrue(any(v is not None for v in ttc(False)), 'le défaut : un TTC venu des 40 m du précédent')

    def test_a_rerun_leaves_no_speed_of_the_previous_run(self):
        from wama_lab.cam_analyzer.utils.distance_speed import (TrackKinematics,
                                                                annotate_detections_with_distance)
        det = {'track_id': 7, 'class_name': 'car', 'bbox': [0, 0, 40, 40], 'relative_speed_kmh': 55.0, 'ttc_s': 0.8}
        annotate_detections_with_distance([det], 248, 50.0, 0.0, TrackKinematics())
        self.assertIn('distance_m', det)
        self.assertFalse({'relative_speed_kmh', 'ttc_s'} & set(det))

    def test_the_segment_detectors_judge_one_vehicle_at_a_time(self):
        """Une traversée : le numéro 7 passe de gauche à droite en 2 s, puis revient 7 s après sur un autre
        piéton — un seul « objet » vu 10 s et plus, donc aucune traversée rendue, bascule éteinte."""
        from types import SimpleNamespace

        from wama_lab.cam_analyzer import tasks
        front = SimpleNamespace(position='front', width=400, height=248, fps=12.0)
        frames = self._frames(*[(t, {'bbox': [x, 100, x + 20, 160]}) for t, x in
                                ((0.0, 0), (1.0, 100), (2.0, 200), (9.0, 300), (10.0, 200), (11.0, 100))],
                              class_name='person')
        with self._segments():
            split = tasks._detect_crossing(self._session(True), front, frames)
            whole = tasks._detect_crossing(self._session(False), front, frames)
        self.assertEqual([(0.0, 2.0), (9.0, 11.0)], [(s.start_time, s.end_time) for s in split])
        self.assertEqual([], whole)

    def test_an_overtaking_is_one_vehicle_too(self):
        from types import SimpleNamespace

        from wama_lab.cam_analyzer import tasks
        left = SimpleNamespace(position='left', width=400, height=248, fps=12.0)
        across = ((0, 40), (1, 140), (2, 240), (3, 340))          # une traversée de l'image en 3 s
        frames = self._frames(*[(start + t, {'bbox': [x - 20, 100, x + 20, 140]})
                                for start in (0, 600) for t, x in across], proximity=0.5)
        with self._segments():
            split = tasks._detect_overtaking(self._session(True), left, frames)
            whole = tasks._detect_overtaking(self._session(False), left, frames)
        self.assertEqual([(0, 3), (600, 603)], [(s.start_time, s.end_time) for s in split])
        self.assertEqual([(0, 603)], [(s.start_time, s.end_time) for s in whole])

    def _segments(self):
        from types import SimpleNamespace
        from unittest import mock

        from wama_lab.cam_analyzer import models
        return mock.patch.object(models, 'TemporalSegment', SimpleNamespace)

    def test_a_stop_at_an_intersection_belongs_to_one_vehicle(self):
        from unittest import mock

        from wama_lab.cam_analyzer.utils.intersection_analyzer import MIN_STOPPED_FRAMES, IntersectionAnalyzer
        from wama_lab.cam_analyzer.utils.local_tracks import LocalTracks
        n = MIN_STOPPED_FRAMES + 2
        frames = self._frames(*[(start + i / 12, {}) for start in (0.0, 30.0) for i in range(n)],
                              bbox=[180, 100, 220, 120])

        def tracks(on):
            seen = []
            with mock.patch.object(IntersectionAnalyzer, '_find_stopped_phase',
                                   lambda self, points, speed: seen.append(len(points))):
                IntersectionAnalyzer([], [], 12.0, 248).analyze_window(
                    {'intersection': {'name': 'x'}, 't_enter': 0, 't_exit': 60}, frames, LocalTracks(split=on))
            return seen
        self.assertEqual([n, n], tracks(True))
        self.assertEqual([2 * n], tracks(False))

    def test_every_reader_goes_through_the_switch(self):
        """Ce que les cas ci-dessus n'atteignent pas : le câblage dans les passes, et l'objet SANS identité
        360° des indicateurs (`caméra:numéro`)."""
        from pathlib import Path

        from wama_lab.cam_analyzer import tasks
        from wama_lab.cam_analyzer.utils import object_dimensions, prediction_adapter
        src = Path(tasks.__file__).read_text(encoding='utf-8')
        self.assertEqual(3, src.count('= _track_kinematics(session)'), 'analyse, passe « Distance », suivi en direct')
        self.assertNotIn('= TrackKinematics(', src)
        self.assertIn('analyzer.analyze_window(window, window_frames, _local_tracks(session))', src)
        pred = Path(prediction_adapter.__file__).read_text(encoding='utf-8')
        self.assertIn("_local = LocalTracks(split=_feat.get('split_reused_track_ids', True))", pred)
        self.assertIn("gid = '%s:%s@%s' % ((c.position,) + _vehicle)", pred)
        self.assertIn('tracks.key(tid, fn)', Path(object_dimensions.__file__).read_text(encoding='utf-8'))

    def test_the_fix_is_on_and_says_past_runs_were_made_without_it(self):
        f = {x.key: x for x in FEATURES}['split_reused_track_ids']
        self.assertTrue(f.default)
        self.assertIs(False, f.legacy, 'les calculs passés ne la portaient pas : ils se disent périmés')
