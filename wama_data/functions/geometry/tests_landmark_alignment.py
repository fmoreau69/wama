"""Position le long de la route lue sur des repères au sol (brique WAMA Data `landmark_alignment`).

Repère : x latéral, y le long de la marche. Une bande de passage piéton vue par une caméra est un
rectangle de 4 m le long de la route ; sur la carte, le même passage."""
import pandas as pd
from django.test import SimpleTestCase

from wama.common.catalog.data_types import DataType, TypedFrame
from wama_data.functions.geometry.landmark_alignment import (abeam_offset_frame, abeam_offsets,
                                                             alignment_rejection, along_alignment,
                                                             along_slopes, usable_alignment)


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
        ne compte pas. Le passage B, deux images : leur médiane, sans intervalle."""
        obs = [('A', 'left', 1.0, 0.5), ('A', 'left', 1.2, -1.0), ('A', 'right', 0.8, 2.0),
               ('A', 'left', 1.1, 1.5), ('A', 'front', 3.0, 8.0),
               ('B', 'left', -2.0, 0.2), ('B', 'left', -1.0, 0.4)]
        a, b = abeam_offsets(obs)
        self.assertEqual((a['pass'], a['frames'], a['offset_m'], a['cameras']), ('A', 4, 1.05, ['left', 'right']))
        self.assertLessEqual(a['ci95_m'][0], 1.05)
        self.assertGreaterEqual(a['ci95_m'][1], 1.05)
        self.assertGreater(a['sigma_m'], 0)
        self.assertEqual((b['frames'], b['offset_m'], b['ci95_m'], b['sigma_m']), (2, -1.5, None, None))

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


class AbeamOffsetFrameTest(SimpleTestCase):

    def test_the_function_reads_a_table_and_gives_its_slopes_beside(self):
        df = pd.DataFrame([{'pass': 'A', 'camera': 'left', 'shift_m': s, 'm': m}
                           for s, m in ((1.0, 0.1), (1.2, 0.2), (0.8, -0.3))]
                          + [{'pass': 'A', 'camera': 'front', 'shift_m': 0.2, 'm': 6.0}])
        out = abeam_offset_frame(TypedFrame(df, DataType.TABLE))
        self.assertEqual(list(out.df['offset_m']), [1.0])
        self.assertIn('front', out.meta['slopes'])
