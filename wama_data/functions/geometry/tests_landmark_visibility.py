"""Garde de `landmark_view_spans` : quand un repère de la carte est dans le champ d'une caméra."""
from django.test import SimpleTestCase

from wama_data.functions.geometry.landmark_visibility import landmark_view_spans

# une route plein nord, 1 m/s, de t=0 à t=100 ; un passage piéton (4 m × 8 m) en travers, à 50 m au nord
ROAD = [(float(t), 0.0, float(t), 0.0) for t in range(0, 101, 1)]
CROSSING = [(-4.0, 49.0), (4.0, 49.0), (4.0, 53.0), (-4.0, 53.0)]


class LandmarkViewSpansTest(SimpleTestCase):

    def test_a_front_camera_sees_the_crossing_from_range_until_it_passes_over_it(self):
        spans = landmark_view_spans(ROAD, [CROSSING], yaw_deg=0.0, fov_h_deg=90.0, max_range_m=20.0,
                                    margin_deg=0.0, pad_s=0.0)
        self.assertEqual(len(spans), 1)
        start, end = spans[0]
        # vu dès que le bord proche est à 20 m (t = 29), perdu quand il passe sous le champ (bord lointain
        # au niveau de la caméra, t ≈ 53 — le champ de 90° voit encore les coins latéraux un peu avant)
        self.assertAlmostEqual(start, 29.0, delta=0.3)
        self.assertTrue(48.0 < end < 53.5, end)

    def test_a_rear_camera_sees_it_only_after_passing(self):
        spans = landmark_view_spans(ROAD, [CROSSING], yaw_deg=180.0, fov_h_deg=90.0, max_range_m=20.0,
                                    margin_deg=0.0, pad_s=0.0)
        self.assertEqual(len(spans), 1)
        self.assertTrue(spans[0][0] > 49.0, spans)
        # le bord à 53 m, dépassé en dernier, reste vu jusqu'à 20 m derrière la caméra
        self.assertAlmostEqual(spans[0][1], 73.0, delta=0.3)

    def test_a_lateral_camera_sees_it_abeam_only(self):
        spans = landmark_view_spans(ROAD, [CROSSING], yaw_deg=90.0, fov_h_deg=40.0, max_range_m=20.0,
                                    margin_deg=0.0, pad_s=0.0)
        self.assertEqual(len(spans), 1)
        start, end = spans[0]
        self.assertTrue(40.0 < start < 51.0 and 51.0 < end < 62.0, spans)

    def test_the_mount_shifts_the_view(self):
        """Une caméra avant montée 4,5 m devant l'origine voit le repère 4,5 m (4,5 s) plus tôt."""
        base = landmark_view_spans(ROAD, [CROSSING], yaw_deg=0.0, fov_h_deg=90.0, max_range_m=20.0,
                                   margin_deg=0.0, pad_s=0.0)
        mounted = landmark_view_spans(ROAD, [CROSSING], yaw_deg=0.0, fov_h_deg=90.0, mount=(0.0, 4.5),
                                      max_range_m=20.0, margin_deg=0.0, pad_s=0.0)
        self.assertAlmostEqual(base[0][0] - mounted[0][0], 4.5, delta=0.3)

    def test_a_landmark_out_of_range_or_out_of_the_field_is_never_seen(self):
        far = [(200.0, 49.0), (204.0, 49.0), (204.0, 53.0), (200.0, 53.0)]
        self.assertEqual(landmark_view_spans(ROAD, [far], yaw_deg=0.0, fov_h_deg=90.0, max_range_m=40.0), [])
        right_side = [(6.0, 49.0), (10.0, 49.0), (10.0, 53.0), (6.0, 53.0)]
        self.assertEqual(landmark_view_spans(ROAD, [right_side], yaw_deg=-90.0, fov_h_deg=20.0,
                                             max_range_m=40.0), [])
        self.assertEqual(landmark_view_spans(ROAD, [], yaw_deg=0.0, fov_h_deg=90.0), [])

    def test_a_large_landmark_is_seen_even_when_no_vertex_enters_the_field(self):
        """Un passage très large dont les sommets restent hors du champ étroit : son bord, densifié, y entre."""
        wide = [(-30.0, 49.0), (30.0, 49.0), (30.0, 53.0), (-30.0, 53.0)]
        spans = landmark_view_spans(ROAD, [wide], yaw_deg=0.0, fov_h_deg=10.0, max_range_m=20.0,
                                    margin_deg=0.0, pad_s=0.0)
        self.assertTrue(spans, spans)

    def test_padding_widens_and_merges(self):
        two = [CROSSING, [(-4.0, 59.0), (4.0, 59.0), (4.0, 63.0), (-4.0, 63.0)]]
        spans = landmark_view_spans(ROAD, two, yaw_deg=90.0, fov_h_deg=20.0, max_range_m=10.0,
                                    margin_deg=0.0, pad_s=0.0)
        padded = landmark_view_spans(ROAD, two, yaw_deg=90.0, fov_h_deg=20.0, max_range_m=10.0,
                                     margin_deg=0.0, pad_s=5.0)
        self.assertEqual(len(spans), 2)
        self.assertEqual(len(padded), 1)
