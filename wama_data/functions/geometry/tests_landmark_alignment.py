"""Position le long de la route lue sur des repères au sol (brique WAMA Data `landmark_alignment`).

Repère : x latéral, y le long de la marche. Une bande de passage piéton vue par une caméra est un
rectangle de 4 m le long de la route ; sur la carte, le même passage."""
import pandas as pd
from django.test import SimpleTestCase

from wama.common.catalog.data_types import DataType, TypedFrame
from wama_data.functions.geometry.landmark_alignment import (abeam_offset_frame, abeam_offsets,
                                                             alignment_rejection, along_alignment,
                                                             along_slopes, length_matching_frame,
                                                             length_matching_value, usable_alignment,
                                                             with_camera_part)


def rect(x0, x1, y0, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


class AlongAlignmentTest(SimpleTestCase):

    def test_a_marking_seen_short_of_its_map_position_is_measured_with_its_plateau(self):
        """La carte place le passage 1 m plus loin que la caméra : glissement +1 m. Une bande de même
        longueur que le passage ne tolère que ±0,2 m (couverture ≥ 95 %)."""
        a = along_alignment([rect(2.0, 2.5, 0.0, 4.0)], [rect(-1.0, 6.0, 1.0, 5.0)])
        self.assertAlmostEqual(a['shift_m'], 1.0, places=2)
        self.assertAlmostEqual(a['plateau_m'], 0.4, places=2)
        self.assertEqual(a['cover'], 1.0)
        self.assertFalse(a['ambiguous'])
        self.assertIsNone(alignment_rejection(a))
        self.assertTrue(usable_alignment(a))

    def test_a_repeated_marking_within_the_search_is_ambiguous(self):
        """Deux passages identiques à 7 m l'un de l'autre : la caméra ne dit pas lequel elle voit."""
        a = along_alignment([rect(2.0, 2.5, 0.0, 4.0)],
                            [rect(-1.0, 6.0, 1.0, 5.0), rect(-1.0, 6.0, -6.0, -2.0)])
        self.assertTrue(a['ambiguous'])
        self.assertEqual(alignment_rejection(a), 'ambiguous')
        self.assertFalse(usable_alignment(a))

    def test_an_optimum_at_the_edge_of_the_search_is_not_trusted(self):
        a = along_alignment([rect(2.0, 2.5, 0.0, 4.0)], [rect(-1.0, 6.0, 7.9, 11.9)], search_m=8.0)
        self.assertTrue(a['at_search_edge'])
        self.assertEqual(alignment_rejection(a), 'at_search_edge')
        self.assertFalse(usable_alignment(a))

    def test_a_band_too_short_to_say_where_is_set_aside_under_its_own_cause(self):
        """Une bande vue sur 0,5 m dans un passage de 4 m tombe dedans sur 3,5 m de glissements : elle ne
        dit pas où est la navette, et l'image est écartée pour CETTE raison — pas comme ambiguë."""
        a = along_alignment([rect(2.0, 2.5, 0.0, 0.5)], [rect(-1.0, 6.0, 1.0, 5.0)])
        self.assertFalse(a['ambiguous'])
        self.assertGreater(a['plateau_m'], 3.0)
        self.assertEqual(alignment_rejection(a), 'wide_plateau')
        self.assertFalse(usable_alignment(a))

    def test_a_marking_the_map_does_not_have_measures_nothing(self):
        self.assertIsNone(along_alignment([rect(2.0, 2.5, 0.0, 4.0)], [rect(10.0, 14.0, 0.0, 4.0)]))
        self.assertIsNone(along_alignment([], [rect(-1.0, 6.0, 1.0, 5.0)]))


class AbeamOffsetsTest(SimpleTestCase):

    def test_only_frames_taken_abeam_count_and_their_spread_is_said(self):
        """Le passage A : quatre images au niveau du repère, une à 8 m (la part de la caméra y pèse) qui
        ne compte pas. Le passage B, deux images : leur médiane, sans dispersion."""
        obs = [('A', 'left', 1.0, 0.5), ('A', 'left', 1.2, -1.0), ('A', 'right', 0.8, 2.0),
               ('A', 'left', 1.1, 1.5), ('A', 'front', 3.0, 8.0),
               ('B', 'left', -2.0, 0.2), ('B', 'left', -1.0, 0.4)]
        a, b = abeam_offsets(obs)
        self.assertEqual((a['pass'], a['frames'], a['offset_m'], a['cameras']), ('A', 4, 1.05, ['left', 'right']))
        self.assertGreater(a['sigma_frames_m'], 0)
        self.assertEqual((b['frames'], b['offset_m'], b['sigma_frames_m']), (2, -1.5, None))

    def test_frames_close_in_time_are_drawn_together_as_one_block(self):
        """Six images d'un même passage, deux par demi-seconde : trois blocs d'une seconde, pas six images
        indépendantes. Les mêmes six images prises dans une seule seconde ne forment qu'un bloc et ne
        disent pas leur dispersion (décision « a » du 2026-12-22). L'instant médian de ces images est
        l'ancre d'une correction de la pose (⚑ abeam_anchors, 2026-12-23) ; sans le temps, il n'y en a pas."""
        shifts = (0.0, 0.1, 1.0, 1.1, 2.0, 2.1)
        spread = abeam_offsets([('A', 'left', s, 0.0, t) for s, t in zip(shifts, (0.0, 0.5, 1.0, 1.5, 2.0, 2.5))])[0]
        self.assertEqual((spread['frames'], spread['blocks'], spread['t_p50']), (6, 3, 1.25))
        self.assertGreater(spread['sigma_frames_m'], 0)
        packed = abeam_offsets([('A', 'left', s, 0.0, 0.1 * i) for i, s in enumerate(shifts)])[0]
        self.assertEqual((packed['blocks'], packed['sigma_frames_m']), (1, None))
        alone = abeam_offsets([('A', 'left', s, 0.0) for s in shifts])[0]
        self.assertEqual((alone['blocks'], alone['t_p50']), (6, None), "sans le temps, chaque image est son propre bloc")

    def test_numbered_passes_come_in_their_number_order(self):
        obs = [(key, 'left', 0.0, 0.0) for key in ('10', '2', '1')]
        self.assertEqual([p['pass'] for p in abeam_offsets(obs)], ['1', '2', '10'])


class AlongSlopesTest(SimpleTestCase):

    def test_a_camera_that_places_too_far_has_its_own_slope_and_the_others_none(self):
        """Trois passages d'erreurs de pose 1, −1 et 2 m, lues au niveau du repère par la gauche. L'avant
        voit les repères de 4 à 12 m et place 20 % trop loin : glissement = pose − 0,2 × m."""
        obs = []
        for key, e in (('p1', 1.0), ('p2', -1.0), ('p3', 2.0)):
            obs += [(key, 'left', e, m) for m in (-0.5, 0.0, 0.5)]
            obs += [(key, 'front', e - 0.2 * m, m) for m in (4.0, 8.0, 12.0)]
        slopes = along_slopes(obs, abeam_offsets(obs))
        self.assertEqual(slopes['front']['slope'], -0.2)
        self.assertEqual(slopes['front']['passes'], 3)
        self.assertLessEqual(slopes['front']['ci95'][0], -0.2)
        self.assertGreaterEqual(slopes['front']['ci95'][1], -0.2)
        self.assertEqual(slopes['left']['slope'], 0.0)


class CameraPartTest(SimpleTestCase):

    def test_the_camera_part_is_bounded_by_its_worst_slope_and_combined_with_the_frames(self):
        """La gauche a une pente de 0,1, intervalle [−0,05 ; 0,3] : au pire 0,3. Ses images au niveau du
        repère, à 2 m, −2 m et 1 m : bornes 0,6, 0,6 et 0,3, médiane 0,6, comptée comme uniforme
        (σ = 0,6 / √3 ≈ 0,35). Composée avec la part des images (0,3) : σ ≈ 0,46, intervalle ± 1,96 σ.
        Un passage sans part des images garde sa part de caméra, sans σ composé ; une caméra sans pente
        n'en ajoute aucune (décision « b » du 2026-12-22)."""
        passes = [{'pass': 'A', 'offset_m': 1.0, 'sigma_frames_m': 0.3},
                  {'pass': 'B', 'offset_m': -1.0, 'sigma_frames_m': None}]
        obs = [('A', 'left', 1.0, 2.0), ('A', 'left', 1.0, -2.0), ('A', 'left', 1.0, 1.0), ('A', 'front', 3.0, 8.0),
               ('B', 'left', -1.0, 1.0), ('B', 'roof', -1.0, 2.0)]
        a, b = with_camera_part(passes, obs, {'left': {'slope': 0.1, 'ci95': [-0.05, 0.3]}})
        self.assertEqual((a['sigma_camera_m'], a['sigma_m'], a['ci95_m']), (0.35, 0.46, [0.1, 1.9]))
        self.assertEqual((b['sigma_camera_m'], b['sigma_m'], b['ci95_m']), (0.09, None, None))
        self.assertNotIn('sigma_m', passes[0], "les lignes d'origine restent intactes")


class AbeamOffsetFrameTest(SimpleTestCase):

    def test_the_function_reads_a_table_and_gives_its_slopes_beside(self):
        df = pd.DataFrame([{'pass': 'A', 'camera': 'left', 'shift_m': s, 'm': m, 't': t}
                           for s, m, t in ((1.0, 0.1, 0.0), (1.2, 0.2, 1.0), (0.8, -0.3, 2.0))]
                          + [{'pass': 'A', 'camera': 'front', 'shift_m': 0.2, 'm': 6.0, 't': 3.0}])
        out = abeam_offset_frame(TypedFrame(df, DataType.TABLE))
        self.assertEqual(list(out.df['offset_m']), [1.0])
        self.assertEqual(list(out.df['blocks']), [3])
        self.assertIsNotNone(out.df['sigma_m'][0])
        self.assertIn('front', out.meta['slopes'])


class LengthMatchingTest(SimpleTestCase):
    """L'inclinaison d'une caméra par la LONGUEUR de repères connus (2026-12-23) : sous chaque valeur
    essayée, longueur au sol / longueur sur la carte ; retenue là où la médiane vaut 1."""
    GRID = [11.0, 11.5, 12.0, 12.5, 13.0]

    @staticmethod
    def ratios(true_value, grid, per_unit=0.1):
        return [1.0 + per_unit * (v - true_value) for v in grid]

    def test_the_value_is_where_the_median_ratio_crosses_one_with_its_interval_over_passes(self):
        """Quatre passages de deux repères ; leur valeur vraie va de 12,1 à 12,4 selon le passage : la
        médiane des rapports passe par 1 entre 12,0 et 12,5, l'intervalle tient les passages."""
        bands = [(f'p{i}', self.ratios(v, self.GRID)) for i, v in enumerate((12.1, 12.2, 12.3, 12.4))
                 for _ in range(2)]
        res = length_matching_value(self.GRID, bands)
        self.assertEqual((res['value'], res['passes'], res['bands'], res['per_unit']), (12.25, 4, 8, 0.1))
        self.assertLessEqual(res['ci95'][0], 12.25)
        self.assertGreaterEqual(res['ci95'][1], 12.25)
        self.assertLessEqual(res['ci95'][1] - res['ci95'][0], 0.31)
        self.assertEqual(res['sigma'], round((res['ci95'][1] - res['ci95'][0]) / 3.92, 2))
        self.assertEqual(res['median_at'][12.0], 0.975)

    def test_no_crossing_in_the_grid_means_no_value(self):
        """Contre-épreuve : des repères toujours trop courts (valeur vraie hors de la grille)."""
        self.assertIsNone(length_matching_value(self.GRID, [('p0', self.ratios(20.0, self.GRID))]))
        self.assertIsNone(length_matching_value(self.GRID, []))

    def test_under_the_minimum_of_passes_the_value_comes_without_an_interval(self):
        res = length_matching_value(self.GRID, [('p0', self.ratios(12.3, self.GRID)),
                                                ('p1', self.ratios(12.3, self.GRID))])
        self.assertEqual((res['value'], res['ci95'], res['sigma']), (12.3, None, None))

    def test_a_band_missing_a_grid_value_is_left_out(self):
        bands = [('p0', self.ratios(12.3, self.GRID)), ('p1', [None] + self.ratios(12.3, self.GRID)[1:])]
        self.assertEqual(length_matching_value(self.GRID, bands)['bands'], 1)

    def test_the_function_reads_one_row_per_band_and_value(self):
        df = pd.DataFrame([{'pass': p, 'band': b, 'value': v, 'ratio': r}
                           for p, b, t in (('p0', 'a', 12.2), ('p1', 'a', 12.3), ('p2', 'a', 12.4))
                           for v, r in zip(self.GRID, self.ratios(t, self.GRID))])
        out = length_matching_frame(TypedFrame(df, DataType.TABLE))
        self.assertEqual(list(out.df['value']), [12.3])
        self.assertEqual(list(out.df['passes']), [3])
