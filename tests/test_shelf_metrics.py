from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "m4"))
import shelf_metrics


class ShelfMetricTests(unittest.TestCase):
    def test_straight_coast_width_seven_interface_and_thresholds(self):
        before = np.ones((40, 40), dtype=np.int8)
        before[:, :12] = 0
        after = before.copy()
        after[:, 19:] = 2
        result = shelf_metrics.compare(before, after)
        self.assertEqual(result["land_changed"], 0)
        self.assertEqual(result["ford_changed"], 0)
        self.assertEqual(result["near_water"], 80)
        self.assertEqual(result["near_deep"], 0)
        self.assertEqual(result["far_water"], 96)
        self.assertEqual(result["far_plain"], 0)
        self.assertEqual(result["interface_count"], 16)
        self.assertEqual(result["interface_in_band"], 16)
        self.assertEqual(result["interface_p10"], 7.0)
        self.assertEqual(result["interface_p50"], 7.0)
        self.assertEqual(result["interface_p90"], 7.0)

    def test_unchanged_land_with_depth_edits(self):
        before = np.ones((36, 36), dtype=np.int8)
        before[:, :11] = 0
        after = before.copy()
        after[:, 11:21] = 2
        result = shelf_metrics.compare(before, after)
        self.assertEqual(result["land_changed"], 0)
        self.assertEqual(result["ford_changed"], 0)
        self.assertEqual(result["near_water"], 48)
        self.assertEqual(result["near_deep"], 48)
        self.assertEqual(result["far_water"], 36)
        self.assertEqual(result["far_plain"], 36)
        self.assertEqual(result["interface_count"], 12)
        self.assertEqual(result["interface_in_band"], 0)
        self.assertEqual(result["interface_p50"], 11.0)

    def test_all_sea_crop_has_infinite_distance_and_no_percentiles(self):
        before = np.ones((30, 30), dtype=np.int8)
        after = before.copy()
        after[:, 15:] = 2
        result = shelf_metrics.compare(before, after)
        self.assertEqual(result["land_changed"], 0)
        self.assertEqual(result["near_water"], 0)
        self.assertEqual(result["far_water"], 36)
        self.assertEqual(result["far_plain"], 18)
        self.assertEqual(result["interface_count"], 6)
        self.assertEqual(result["interface_in_band"], 0)
        self.assertIsNone(result["interface_p10"])
        self.assertIsNone(result["interface_p50"])
        self.assertIsNone(result["interface_p90"])

    def test_unexpected_land_and_ford_changes_use_full_arrays(self):
        before = np.ones((30, 30), dtype=np.int8)
        before[0, 2] = 3
        before[15, 17] = 3
        after = before.copy()
        after[0, 0] = 0
        after[0, 1] = 3
        after[0, 2] = 1
        after[15, 15] = 0
        after[15, 16] = 3
        result = shelf_metrics.compare(before, after)
        self.assertEqual(result["land_changed"], 2)
        self.assertEqual(result["ford_changed"], 3)
        self.assertEqual(result["far_water"], 35)

    def test_invalid_inputs_are_rejected(self):
        good = np.zeros((26, 26), dtype=np.int8)
        for before, after, margin in (
                (good, good[:, :-1], 12),
                (good[0], good[0], 12),
                (good, good, 10),
                (good, good, 13),
                (good, good, 24),
                (np.full((26, 26), -1, dtype=np.int8), good, 12),
                (good, np.full((26, 26), 4, dtype=np.int8), 12),
                (good.astype(float), good.astype(float), 12),
                (good, good, 12.5)):
            with self.subTest(margin=margin, shape=after.shape):
                with self.assertRaises(ValueError):
                    shelf_metrics.compare(before, after, margin=margin)


if __name__ == "__main__":
    unittest.main()
