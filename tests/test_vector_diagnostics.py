"""Checks for the independent audit code, without Factorio or source files."""
from pathlib import Path
import sys
import unittest

import numpy as np
import shapely as sh

sys.path.insert(0, str(Path(__file__).resolve().parent / "m2"))
from check_alerts import ALERTS, connection, lost_channels, window
from check_shoreline import counts
from check_warp import orientation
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

    def test_water_alerts_exclude_detours_on_padding_and_diagonals(self):
        mask = np.zeros((9, 12), dtype=bool)
        mask[1:-1, 5] = True
        ends = [(2, 3), (8, 3)]
        self.assertEqual(connection(mask, ends), "open")
        self.assertEqual(connection(mask[1:-1], ends), "separated")
        mask[4, 5] = False
        self.assertEqual(connection(mask[1:-1], ends), "open")
        mask[4, 2] = True
        self.assertEqual(connection(mask[1:-1], ends), "land_at_endpoint")
        self.assertEqual(connection(np.eye(2, dtype=bool), [(1, 0), (0, 1)]),
                         "separated")

    def test_alerts_stay_within_chunk_coverage_at_both_scales(self):
        for scale in (270, 450):
            for alert in ALERTS:
                x, y, w, h, crop, ends = window(alert, scale)
                self.assertTrue(all(not n % 32 for n in (x, y, w, h)))
                for bounds, size in zip(crop, (h, w)):
                    self.assertTrue(0 <= bounds.start < bounds.stop <= size)
                for col, row in ends:
                    self.assertTrue(0 <= row < crop[0].stop - crop[0].start)
                    self.assertTrue(0 <= col < crop[1].stop - crop[1].start)

    def test_one_alert_can_cover_two_distinct_waterways(self):
        actual = np.ones((9, 12), dtype=bool)
        actual[:, :2] = actual[:, -2:] = False
        reference = actual.copy()
        reference[2, :] = reference[6, :] = False
        ends = [(1, 4), (10, 4)]
        self.assertEqual(lost_channels(reference, actual, ends), 2)
        self.assertEqual(lost_channels(reference, reference, ends), 0)
        reference[2, 4] = True
        self.assertEqual(lost_channels(reference, actual, ends), 1)
        reference[6, 4] = True
        self.assertEqual(lost_channels(reference, actual, ends), 0)

    def test_shoreline_excludes_cropped_edges_and_short_islands(self):
        mask = np.zeros((160, 150), bool)
        mask[:80] = True
        record = counts(mask)
        self.assertGreater(record["samples"], 0)
        self.assertEqual(record["samples"], record["within3"])
        mask[100:105, 100:105] = True
        self.assertEqual(counts(mask), record)
        self.assertEqual(counts(np.ones_like(mask))["samples"], 0)

    def test_warp_orientation_wraps_longitude_without_hiding_folds(self):
        samples = np.array([[[179., 1.], [-60., 4.]],
                            [[-180., 1.], [-61., 4.]],
                            [[179., 0.], [-60., 3.]]])
        np.testing.assert_array_equal(orientation(samples, 1), [1., -1.])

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
