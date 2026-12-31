"""Relief du sol (2026-12-31) : seul l'écart du terrain au plan qui porte le véhicule déplace un point."""
import math
import unittest
from unittest import mock

import numpy as np

from wama_data.functions.geo import terrain
from wama_data.functions.geo.terrain import LocalRelief, TerrainUnavailable, elevation_grid

BOX = (43.0, 7.0, 43.01, 7.01)
HEIGHT = 2.4
MOUNT = (0.0, 4.5)
EAST, NORTH = 400.0, 500.0


def _local(lat, lon):
    return (lon - 7.0) * 81000.0, (lat - 43.0) * 111000.0


def _relief(surface):
    """Grille au mètre d'une surface z = surface(est, nord)."""
    row, col = np.mgrid[0:1110, 0:810]
    return LocalRelief(surface(col + 0.5, 1110 - row - 0.5), BOX, _local)


def _ground(relief, point, yaw=0.0, heading=0.0):
    return relief.on_ground(point, yaw, MOUNT, HEIGHT, EAST, NORTH, heading)


class RayOnTerrainTest(unittest.TestCase):

    def assert_unchanged(self, relief):
        for heading in (0.0, 135.0):
            for yaw in (0.0, 90.0, -90.0, 180.0):
                for point in ((0.0, 8.0), (3.0, 20.0), (-6.0, 33.0), (25.0, 33.0), (-55.0, 39.0), (0.0, 60.0), (0.0, 200.0)):
                    found = _ground(relief, point, yaw, heading)
                    self.assertLess(math.hypot(found[0] - point[0], found[1] - point[1]), 1e-3)

    def test_a_flat_road_changes_nothing(self):
        self.assert_unchanged(_relief(lambda e, n: 0.0 * e + 5.0))

    def test_a_constant_slope_and_cross_slope_change_nothing(self):
        self.assert_unchanged(_relief(lambda e, n: 0.03 * n + 0.02 * e + 5.0))

    def test_a_road_that_rises_brings_the_point_closer(self):
        found = _ground(_relief(lambda e, n: np.where(n > NORTH + 10, 0.2, 0.0)), (0.0, 20.0))
        self.assertAlmostEqual(found[1], 20.0 * (1 - 0.2 / HEIGHT), delta=0.01)

    def test_a_road_that_drops_pushes_the_point_away_along_the_same_ray(self):
        found = _ground(_relief(lambda e, n: np.where(n > NORTH + 10, -0.2, 0.0)), (3.0, 20.0))
        self.assertAlmostEqual(math.hypot(*found), math.hypot(3.0, 20.0) * (1 + 0.2 / HEIGHT), delta=0.01)
        self.assertAlmostEqual(found[0] / found[1], 3.0 / 20.0, places=9)

    def test_each_camera_reads_the_ground_on_its_own_side(self):
        """Marche à l'est du véhicule cap au nord : seule la caméra droite la voit."""
        relief = _relief(lambda e, n: np.where(e > EAST + 5, 0.2, 0.0))
        self.assertLess(_ground(relief, (0.0, 15.0), yaw=90.0)[1], 14.0)
        for yaw in (0.0, 180.0, -90.0):
            self.assertAlmostEqual(_ground(relief, (0.0, 15.0), yaw=yaw)[1], 15.0, places=6)

    def test_a_ray_that_meets_no_ground_in_range_gives_no_point(self):
        self.assertIsNone(_ground(_relief(lambda e, n: np.where(n > NORTH + 10, -2.0, 0.0)), (0.0, 30.0)))

    def test_a_far_flat_point_is_followed_to_the_rise_that_stops_its_ray(self):
        found = _ground(_relief(lambda e, n: np.where(n > NORTH + 10, 1.5, 0.0)), (0.0, 70.0))
        self.assertAlmostEqual(found[1], 70.0 * (1 - 1.5 / HEIGHT), delta=0.3)

    def test_a_point_the_ground_pushes_out_of_range_is_no_measure(self):
        self.assertIsNone(_ground(_relief(lambda e, n: np.where(n > NORTH + 10, -0.4, 0.0)), (0.0, 38.0)))

    def test_missing_altitude_leaves_the_flat_point(self):
        holes = _relief(lambda e, n: np.where(n > NORTH + 10, np.nan, 0.0))
        self.assertEqual(_ground(holes, (0.0, 20.0)), (0.0, 20.0))
        outside = _relief(lambda e, n: 0.0 * e)
        self.assertEqual(outside.on_ground((0.0, 20.0), 0.0, MOUNT, HEIGHT, 5000.0, 5000.0, 0.0), (0.0, 20.0))


class ElevationGridTest(unittest.TestCase):

    def _tile(self, lat0, lon0, lat1, lon1, width, height, **_kw):
        """Un serveur qui rend la latitude du centre de chaque ligne : un collage faux se voit."""
        rows = lat1 - (lat1 - lat0) * (np.arange(height) + 0.5) / height
        return np.repeat(rows[:, None], width, 1).astype(np.float32)

    def test_a_large_area_is_the_seamless_sum_of_its_tiles(self):
        with mock.patch.object(terrain, '_fetch_tile', side_effect=self._tile) as one:
            whole = elevation_grid(43.0, 7.0, 43.003, 7.003)
        with mock.patch.object(terrain, '_fetch_tile', side_effect=self._tile) as many, \
                mock.patch.object(terrain, 'TILE_CELLS', 200):
            tiled = elevation_grid(43.0, 7.0, 43.003, 7.003)
        self.assertEqual(one.call_count, 1)
        self.assertGreater(many.call_count, 4)
        self.assertEqual(whole['z'].shape, tiled['z'].shape)
        self.assertLess(float(np.abs(whole['z'] - tiled['z']).max()), 1e-5)
        self.assertTrue((np.diff(whole['z'][:, 0]) <= 0).all(), 'la première ligne est le bord nord')

    def test_an_area_without_altitudes_is_an_error_never_a_flat_ground(self):
        with mock.patch.object(terrain, '_fetch_tile', return_value=np.full((10, 10), -9999.0, np.float32)):
            with self.assertRaises(TerrainUnavailable):
                elevation_grid(43.0, 7.0, 43.0000451, 7.0000618)

    def test_a_server_message_is_not_read_as_altitudes(self):
        reply = mock.Mock(content=b'<ServiceException/>', raise_for_status=lambda: None)
        with mock.patch('requests.get', return_value=reply), self.assertRaises(TerrainUnavailable):
            terrain._fetch_tile(43.0, 7.0, 43.001, 7.001, 10, 10)


if __name__ == '__main__':
    unittest.main(verbosity=2)
