"""Plan de sol par profondeur : le SIGNE du pitch et la focale VERTICALE.

Deux défauts mesurés le 2026-09-28, aucun test n'existait sur ce module :
  • `plane_pitch_height` rendait une caméra penchée vers le bas avec un pitch NÉGATIF, alors que
    tout l'aval (`GroundProjector`, calib 2a, garde-fou −10…35°) suppose « positif = vers le bas ».
    La validation du 2026-08-05 était circulaire : sa route synthétique était générée avec la
    convention même qu'elle vérifiait ;
  • `deproject_depth` n'avait qu'une focale, or le rig ENA a des pixels non carrés (110° H / 61° V
    sur ~384×248 → fx ≈ 134, fy ≈ 210 px).

⭐ La route synthétique est construite ICI par ROTATION explicite de la caméra (axes de la caméra
exprimés dans le repère « niveau »), sans la formule testée : c'est ce qui rompt la circularité.
"""
import math

import numpy as np
from django.test import SimpleTestCase

from wama_data.functions.geometry.depth_geometry import (anchor_depth_scale, contact_depth,
                                                          deproject_depth, fit_plane_ransac,
                                                          ground_plane_from_depth, masked_depth,
                                                          plane_pitch_height)

W, H, FX, FY = 384, 248, 134.0, 210.0


def synthetic_road_depth(pitch_down_deg, height_m, fx=FX, fy=FY, w=W, h=H):
    """Profondeur (le long de l'axe optique) d'une route plate vue par une caméra penchée de
    `pitch_down_deg` vers le bas, à `height_m`. Repère niveau : Y vers le bas ; axe optique de la
    caméra = (0, sin θ, cos θ), axe « bas » = (0, cos θ, −sin θ). Le rayon d'un pixel coupe le sol
    Y = h pour une profondeur z = h / (dy·cos θ + sin θ), dy = (v − cy) / fy."""
    th = math.radians(pitch_down_deg)
    v = np.arange(h, dtype=np.float64)[:, None].repeat(w, axis=1)
    dy = (v - h / 2.0) / fy
    den = dy * math.cos(th) + math.sin(th)
    return np.where(den > 1e-3, height_m / den, np.nan).astype(np.float32)


def fit_camera_orientation(depth, fx, fy=None):
    pts = deproject_depth(depth, fx, focal_y_px=fy, z_min=0.5, z_max=60.0, max_points=20000)
    normal, offset, _, _ = fit_plane_ransac(pts, min_inliers=100)
    return plane_pitch_height(normal, offset)


class PitchSignTest(SimpleTestCase):
    def test_a_camera_pitched_down_has_a_positive_pitch(self):
        pitch, height = fit_camera_orientation(synthetic_road_depth(22.0, 2.4), FX, FY)
        self.assertAlmostEqual(pitch, 22.0, delta=0.1)
        self.assertAlmostEqual(height, 2.4, delta=0.01)

    def test_a_smaller_tilt_reads_smaller_and_still_positive(self):
        # Contre-épreuve du sens : 8° vers le bas se lit 8°, pas 22° ni −8°.
        pitch, _ = fit_camera_orientation(synthetic_road_depth(8.0, 2.4), FX, FY)
        self.assertAlmostEqual(pitch, 8.0, delta=0.1)


def level_ground_hit(x, y, pitch_down_deg, height_m):
    """Point au sol (latéral, avant) du rayon de coordonnées normalisées (x, y) d'une caméra penchée,
    par ROTATION explicite (axes de la caméra exprimés dans le repère niveau, comme
    `synthetic_road_depth`) — sans la formule testée."""
    th = math.radians(pitch_down_deg)
    right, down, optical = (1.0, 0.0, 0.0), (0.0, math.cos(th), -math.sin(th)), (0.0, math.sin(th), math.cos(th))
    ray = [x * right[i] + y * down[i] + optical[i] for i in range(3)]
    t = height_m / ray[1]
    return t * ray[0], t * ray[2]


class GroundPointAtPitchTest(SimpleTestCase):
    """`ground_point_at_pitch` (2026-12-20) : le même pixel sous un autre tangage."""

    def test_the_same_pixel_lands_where_the_other_pitch_puts_it(self):
        from wama_data.functions.geometry.depth_geometry import ground_point_at_pitch
        for x, y in ((0.0, 0.05), (-0.8, 0.02), (0.6, 0.3), (1.2, -0.1)):
            lat0, fwd0 = level_ground_hit(x, y, 19.0, 2.4)
            lat1, fwd1 = level_ground_hit(x, y, 20.75, 2.4)
            got = ground_point_at_pitch(lat0, fwd0, 2.4, 19.0, 20.75)
            self.assertAlmostEqual(lat1, got[0], places=6)
            self.assertAlmostEqual(fwd1, got[1], places=6)
        lat, fwd = level_ground_hit(0.3, 0.1, 17.0, 2.4)
        self.assertEqual((round(lat, 9), round(fwd, 9)),
                         tuple(round(v, 9) for v in ground_point_at_pitch(lat, fwd, 2.4, 17.0, 17.0)))

    def test_far_it_moves_a_lot_and_beyond_the_horizon_it_gives_up(self):
        from wama_data.functions.geometry.depth_geometry import ground_point_at_pitch
        _, near = ground_point_at_pitch(0.0, 5.0, 2.4, 17.5, 16.25)
        _, far = ground_point_at_pitch(0.0, 30.0, 2.4, 17.5, 16.25)
        self.assertLess(near / 5.0, 1.1)
        self.assertGreater(far / 30.0, 1.3, 'au loin, 1,25° de tangage en moins éloigne le point d’un tiers')
        self.assertIsNone(ground_point_at_pitch(0.0, 60.0, 2.4, 17.5, 14.0), 'rayon passé au-dessus de l’horizon')
        self.assertIsNone(ground_point_at_pitch(0.0, None, 2.4, 17.5, 16.0))


class VerticalFocalTest(SimpleTestCase):
    def test_the_vertical_focal_recovers_pitch_and_height_on_non_square_pixels(self):
        pitch, height = fit_camera_orientation(synthetic_road_depth(22.0, 2.4), FX, FY)
        self.assertAlmostEqual(pitch, 22.0, delta=0.1)
        self.assertAlmostEqual(height, 2.4, delta=0.01)

    def test_counterproof_the_horizontal_focal_alone_distorts_pitch_and_height(self):
        # Sans fy, la même route donne ~32° / ~3,4 m : le paramètre n'est pas décoratif.
        pitch, height = fit_camera_orientation(synthetic_road_depth(22.0, 2.4), FX)
        self.assertGreater(abs(pitch - 22.0), 5.0)
        self.assertGreater(abs(height - 2.4), 0.5)

    def test_omitting_the_vertical_focal_keeps_square_pixels(self):
        depth = synthetic_road_depth(15.0, 2.0, fx=FX, fy=FX)
        a = deproject_depth(depth, FX, z_min=0.5, max_points=5000)
        b = deproject_depth(depth, FX, focal_y_px=FX, z_min=0.5, max_points=5000)
        np.testing.assert_array_equal(a, b)

    def test_ground_plane_from_depth_forwards_the_vertical_focal(self):
        depth = synthetic_road_depth(22.0, 2.4)
        res = ground_plane_from_depth(depth, np.ones(depth.shape, dtype=bool), FX, focal_y_px=FY,
                                      z_min=0.5, max_points=20000)
        self.assertAlmostEqual(res['pitch_deg'], 22.0, delta=0.1)
        self.assertAlmostEqual(res['height_m'], 2.4, delta=0.01)


class ScaleAnchoringTest(SimpleTestCase):
    """Un modèle qui rend la FORME juste à un facteur d'échelle près (ZoeDepth sur le rig ENA,
    ×0,33 mesuré le 2026-09-28) : le pitch ne bouge pas, la hauteur ajustée porte le facteur."""

    def test_a_global_depth_scale_leaves_the_pitch_and_scales_the_height(self):
        pitch, height = fit_camera_orientation(synthetic_road_depth(22.0, 2.4) * 0.33, FX, FY)
        self.assertAlmostEqual(pitch, 22.0, delta=0.1)
        self.assertAlmostEqual(height, 2.4 * 0.33, delta=0.01)

    def test_the_known_camera_height_recovers_the_scale(self):
        _, height = fit_camera_orientation(synthetic_road_depth(22.0, 2.4) * 0.33, FX, FY)
        self.assertAlmostEqual(anchor_depth_scale(height, 2.4), 1 / 0.33, delta=0.02)

    def test_an_absurd_factor_or_a_missing_height_is_refused(self):
        self.assertIsNone(anchor_depth_scale(0.05, 2.4))     # ×48 : une carte fausse
        self.assertIsNone(anchor_depth_scale(None, 2.4))
        self.assertIsNone(anchor_depth_scale(0.8, 0))
        self.assertAlmostEqual(anchor_depth_scale(0.8, 2.4), 3.0)


class LargeCloudTest(SimpleTestCase):
    def test_a_large_clean_cloud_fits_without_building_an_n_by_n_matrix(self):
        # 80 000 points tous inliers : la SVD pleine demandait U en 80 000² (~25 Go) → MemoryError.
        depth = synthetic_road_depth(22.0, 2.4, w=640, h=400, fx=224.0, fy=339.0)
        pts = deproject_depth(depth, 224.0, focal_y_px=339.0, z_min=0.5, max_points=80000)
        self.assertGreater(len(pts), 60000)
        normal, offset, n_inl, _ = fit_plane_ransac(pts, min_inliers=100)
        self.assertGreater(n_inl, 60000)
        self.assertAlmostEqual(plane_pitch_height(normal, offset)[0], 22.0, delta=0.1)


class ObjectDepthTest(SimpleTestCase):
    def test_an_object_reads_the_median_under_its_mask_and_the_contact_its_bottom(self):
        depth = np.full((40, 40), 20.0, dtype=np.float32)
        depth[10:20, 10:20] = 3.0                   # a face, near
        depth[19, 12] = np.nan                      # a hole in the map changes nothing
        mask = np.zeros((40, 40), dtype=bool)
        mask[10:20, 10:20] = True
        self.assertEqual(3.0, masked_depth(depth, mask))
        self.assertIsNone(masked_depth(depth, np.zeros((40, 40), dtype=bool)), 'nothing under it')
        self.assertEqual(20.0, contact_depth(depth, [10, 10, 20, 24]),
                         'the contact is read below the box : the ground, not the face')
