from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "m4"))
import check_snow  # noqa: E402


class SnowMaskTests(unittest.TestCase):
    def test_identical_masks_have_no_differences(self):
        mask = np.zeros((6, 6), dtype=np.uint8)
        mask[0, 0] = 1
        mask[1, 1] = 1
        mask[2, 2] = 2
        mask[3, 3] = 3
        result = check_snow.compare_masks(mask, mask.copy())
        self.assertEqual(result, {
            "baseline_frozen": 2,
            "candidate_frozen": 2,
            "false_negatives": 0,
            "false_positives": 0,
            "intersection_over_union": 1.0,
            "water_xor": 0,
            "volcanic_xor": 0,
        })

    def test_shift_with_same_count_reports_disjoint_tiles(self):
        baseline = np.zeros((5, 5), dtype=np.uint8)
        candidate = np.zeros((5, 5), dtype=np.uint8)
        baseline[1:3, 1:3] = 1
        candidate[1:3, 2:4] = 1
        result = check_snow.compare_masks(baseline, candidate)
        self.assertEqual(result["baseline_frozen"], 4)
        self.assertEqual(result["candidate_frozen"], 4)
        self.assertEqual(result["false_negatives"], 2)
        self.assertEqual(result["false_positives"], 2)
        self.assertAlmostEqual(result["intersection_over_union"], 2 / 6)

    def test_no_snow_has_none_iou(self):
        baseline = np.zeros((4, 4), dtype=np.uint8)
        baseline[0, 0] = 3
        candidate = baseline.copy()
        candidate[0, 1] = 2
        result = check_snow.compare_masks(baseline, candidate)
        self.assertEqual(result["baseline_frozen"], 0)
        self.assertEqual(result["candidate_frozen"], 0)
        self.assertIsNone(result["intersection_over_union"])
        self.assertEqual(result["false_negatives"], 0)
        self.assertEqual(result["false_positives"], 0)

    def test_mismatched_shapes_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "shape"):
            check_snow.compare_masks(
                np.zeros((3, 3), dtype=np.uint8),
                np.zeros((3, 4), dtype=np.uint8))

    def test_water_and_volcanic_changes_are_counted(self):
        baseline = np.zeros((4, 4), dtype=np.uint8)
        candidate = np.zeros((4, 4), dtype=np.uint8)
        baseline[0, :3] = [1, 3, 2]
        candidate[0, :3] = [1, 0, 2]
        candidate[1, :2] = [3, 2]
        result = check_snow.compare_masks(baseline, candidate)
        self.assertEqual(result["baseline_frozen"], 1)
        self.assertEqual(result["candidate_frozen"], 1)
        self.assertEqual(result["false_negatives"], 0)
        self.assertEqual(result["false_positives"], 0)
        self.assertEqual(result["water_xor"], 2)
        self.assertEqual(result["volcanic_xor"], 1)

    def test_mixed_snow_land_requires_both_frozen_and_bare_land(self):
        mask = np.zeros((2, 2), dtype=np.uint8)
        self.assertFalse(check_snow.mixed_snow_land(mask))
        mask[0, 0] = 1
        self.assertTrue(check_snow.mixed_snow_land(mask))
        mask[0, 1] = 3
        mask[1, :] = 3
        self.assertFalse(check_snow.mixed_snow_land(mask))


if __name__ == "__main__":
    unittest.main()
