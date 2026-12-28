"""Checks for the independent audit code, without Factorio or source files."""
from pathlib import Path
import sys
import unittest

import numpy as np
import shapely as sh

sys.path.insert(0, str(Path(__file__).resolve().parent / "m2"))
from check_vector import scanlines
from check_routes import minimum_fill
import vector_coast


class VectorDiagnosticTests(unittest.TestCase):
    def test_scanlines_agree_with_polygon_containment_at_the_seam_and_holes(self):
        frame = sh.box(-72, -51, 55, 65) - sh.box(-45, -30, 3, 14)
        geometry = sh.MultiPolygon([
            frame, sh.box(-34, -14, -11, 0),
            sh.box(-180, 5, -155, 11), sh.box(160, 5, 180, 11),
            sh.Polygon([(86, -32), (109, -19), (93, 33)]),
        ])
        width = 256
        lon = (np.arange(width) + .5) * 360 / width - 180
        lat = 90 - (np.arange(width // 2) + .5) * 360 / width
        ref = sh.contains_xy(geometry, lon, lat[:, None])
        result = scanlines(vector_coast.winding_edges(geometry), width)
        np.testing.assert_array_equal(result, ref)
        self.assertFalse(scanlines([], width).any())
        with self.assertRaises(ValueError):
            scanlines([(0., -40., 18., 43.)], width)

    def test_fill_cost_does_not_reward_a_missing_shore(self):
        dry = np.ones((13, 20), dtype=bool)
        dry[:, 7:12] = False
        west = np.zeros_like(dry)
        east = np.zeros_like(dry)
        west[:, 1:5] = True
        east[:, -5:-1] = True
        self.assertEqual(minimum_fill(dry, west, east), 5)
        dry[4, 8:10] = True
        self.assertEqual(minimum_fill(dry, west, east), 3)
        dry[3, :] = True
        self.assertEqual(minimum_fill(dry, west, east), 0)
        dry[:, :7] = False
        self.assertIsNone(minimum_fill(dry, west, east))
        self.assertIsNone(minimum_fill(dry, east, west))


if __name__ == "__main__":
    unittest.main()
