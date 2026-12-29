from pathlib import Path
import sys
import unittest

import numpy as np
import shapely as sh

sys.path.insert(0, str(Path(__file__).resolve().parent / "m2"))
import check_contour


class ContourTests(unittest.TestCase):
    def test_samples_cover_only_nonhorizontal_segment_offsets(self):
        edges = [(0.0, 0.0, 0.0, 2.0), (0.0, 5.0, 3.0, 5.0)]
        sets = check_contour.sample_sets(edges, 2.0, random_count=4)
        self.assertEqual(len(sets["random"]), 4)
        self.assertEqual(sets["random"].dtype, np.float32)
        for name, count in (("center", 1), ("normal_half_plus", 1),
                            ("normal_half_minus", 1), ("normal_double_plus", 1),
                            ("normal_double_minus", 1)):
            self.assertEqual(sets[name].shape, (count, 2))
        np.testing.assert_array_equal(sets["center"], [[0.0, 1.0]])
        np.testing.assert_array_equal(
            sets["normal_half_plus"], [[-1.0, 1.0]])
        np.testing.assert_array_equal(
            sets["normal_half_minus"], [[1.0, 1.0]])
        np.testing.assert_array_equal(
            sets["normal_double_plus"], [[-4.0, 1.0]])
        np.testing.assert_array_equal(
            sets["normal_double_minus"], [[4.0, 1.0]])

    def test_boundary_segments_include_horizontal_and_seam_distance_wraps(self):
        polygon = sh.Polygon([(0, 0), (4, 0), (4, 3), (0, 3)])
        segments = check_contour.boundary_segments(polygon)
        self.assertEqual(len(segments), 4)
        self.assertEqual(sum(1 for x0, y0, x1, y1 in segments if y0 == y1), 2)
        np.testing.assert_allclose(
            check_contour.nearest_distances(
                np.array([[2.0, 1.5]]), [(0.0, 0.0, 4.0, 0.0)]), [1.5])
        np.testing.assert_allclose(
            check_contour.nearest_distances(
                np.array([[-179.9, 0.5]]), [(179.9, 0.0, 179.9, 1.0)]),
            [0.2], atol=1e-6)

    def test_assess_compares_signs_only_and_reports_out_of_band(self):
        segments = [(-1.0, 0.0, 1.0, 0.0)]
        points = np.array([[0.0, 0.5], [0.0, 2.0], [0.0, 1.5]],
                          dtype=np.float32)
        results = np.array([[1.0, 2.0], [-1.0, 2.0], [-1.0, -2.0]])
        summary = check_contour.assess(points, results, segments, 1.0)
        self.assertEqual(summary["differing_signs"], 1)
        self.assertEqual(summary["count_above_limit"], 1)
        self.assertEqual(summary["max_distance_deg"], 2.0)
        self.assertEqual(summary["first_violations"][0]["x"], 0.0)
        self.assertEqual(summary["first_violations"][0]["y"], 2.0)
        same = np.array([[1.0, 2.0], [-2.0, -1.0], [0.0, 0.0]])
        clean = check_contour.assess(points, same, segments, 1.0)
        self.assertEqual(clean["differing_signs"], 0)
        self.assertEqual(clean["max_distance_deg"], 0.0)
        self.assertEqual(clean["first_violations"], [])

    def test_invalid_limits_and_degenerate_data_are_rejected(self):
        for limit in (0.0, -0.1, float("nan"), float("inf"), True):
            with self.subTest(limit=limit):
                with self.assertRaisesRegex(ValueError, "limit"):
                    check_contour.validate_limit(limit)
        with self.assertRaisesRegex(ValueError, "degenerate"):
            check_contour.assess(
                np.zeros((2, 2)), np.zeros((1, 2)),
                [(-1.0, 0.0, 1.0, 0.0)], 0.1)


if __name__ == "__main__":
    unittest.main()
