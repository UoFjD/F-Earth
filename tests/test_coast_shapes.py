import math
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import coast_shapes  # noqa: E402


def brute_support(shape, ellipse, limit):
    height, width = shape
    land, cx, cy, a, b, c = ellipse
    cx = cx % width
    xs = np.arange(width, dtype=np.float64)
    dx = xs - cx
    dx -= width * np.floor((dx + width / 2.0) / width)
    ys = np.arange(height, dtype=np.float64)
    dy = ys - cy
    q = (a * dx[None, :] ** 2
         + b * dx[None, :] * dy[:, None]
         + c * dy[:, None] ** 2)
    iy, ix = np.nonzero(q <= limit)
    return set(zip(iy.tolist(), ix.tolist())), q


class CoastShapesTests(unittest.TestCase):
    def test_support_periodic_local_sampling_and_validation(self):
        shape = (8, 10)
        ellipse = (True, 9.5, 3.25, 1.0, 0.0, 1.0)
        ys, xs, q = coast_shapes.support(shape, ellipse, 1.0)
        self.assertEqual(ys.ndim, 1)
        self.assertEqual(xs.ndim, 1)
        self.assertEqual(q.ndim, 1)
        self.assertEqual(ys.shape, xs.shape)
        self.assertEqual(xs.shape, q.shape)
        pairs = list(zip(ys.tolist(), xs.tolist()))
        self.assertEqual(set(pairs), {(3, 9), (3, 0), (4, 9), (4, 0)})
        self.assertEqual(len(pairs), len(set(pairs)))
        self.assertTrue(np.all(q <= 1.0))

        rotated = (False, 9.7, 4.2, 1.3, 0.4, 0.9)
        expected_set, q_full = brute_support(shape, rotated, 1.5)
        sys_y, sys_x, sys_q = coast_shapes.support(shape, rotated, 1.5)
        got_set = set(zip(sys_y.tolist(), sys_x.tolist()))
        self.assertEqual(got_set, expected_set)
        self.assertEqual(len(sys_y), len(got_set))
        for y, x, value in zip(sys_y.tolist(), sys_x.tolist(), sys_q.tolist()):
            self.assertAlmostEqual(value, float(q_full[y, x]), places=12)

        empty_y, empty_x, empty_q = coast_shapes.support(
            shape, (True, 4.5, 4.5, 1.0, 0.0, 1.0), 0.01)
        self.assertEqual(empty_y.size, 0)
        self.assertEqual(empty_x.size, 0)
        self.assertEqual(empty_q.size, 0)

        for bad_shape in ((8,), (8, 10, 1), (0, 10), (8, -1),
                          (8.0, 10), (True, 10)):
            with self.assertRaises(ValueError):
                coast_shapes.support(bad_shape, ellipse)
        for bad_ellipse in (
            (True, 0.0, 0.0, 1.0, 0.0),
            (1, 0.0, 0.0, 1.0, 0.0, 1.0),
            (True, 0.0, 0.0, 0.0, 0.0, 1.0),
            (True, 0.0, 0.0, 1.0, 3.0, 1.0),
            (True, 0.0, 0.0, 1.0, 0.0, 1.0 + 1j),
            (True, float("nan"), 0.0, 1.0, 0.0, 1.0),
        ):
            with self.assertRaises(ValueError):
                coast_shapes.support(shape, bad_ellipse)
        for bad_limit in (0.0, -1.0, float("nan"), float("inf"), True,
                          "1"):
            with self.assertRaises(ValueError):
                coast_shapes.support(shape, ellipse, bad_limit)

    def test_no_errors_returns_empty_and_preserves_inputs(self):
        target = np.zeros((12, 20), dtype=bool)
        target[3:6, 5:9] = True
        fitted = target.copy()
        target_before, fitted_before = target.copy(), fitted.copy()
        result = coast_shapes.candidates(target, fitted)
        self.assertEqual(result, [])
        np.testing.assert_array_equal(target, target_before)
        np.testing.assert_array_equal(fitted, fitted_before)
        self.assertEqual(coast_shapes.candidates(
            np.zeros((5, 8), dtype=bool), np.zeros((5, 8), dtype=bool)), [])

    def test_isolated_island_and_lake_candidates(self):
        shape = (24, 40)
        target = np.zeros(shape, dtype=bool)
        target[8:13, 10:15] = True
        fitted = np.zeros(shape, dtype=bool)
        target_before, fitted_before = target.copy(), fitted.copy()
        island_candidates = coast_shapes.candidates(target, fitted)
        np.testing.assert_array_equal(target, target_before)
        np.testing.assert_array_equal(fitted, fitted_before)
        self.assertEqual(len(island_candidates), 1)
        island = island_candidates[0]
        self.assertEqual(set(island), {
            "ellipse", "area", "isolated", "gain", "features",
        })
        self.assertEqual(island["area"], 25)
        self.assertIs(island["isolated"], True)
        self.assertGreater(island["gain"], 0)
        self.assertIsInstance(island["gain"], int)
        ellipse = island["ellipse"]
        self.assertEqual(len(ellipse), 6)
        self.assertIs(ellipse[0], True)
        self.assertTrue(0.0 <= ellipse[1] < shape[1])
        self.assertTrue(all(math.isfinite(value) for value in ellipse[1:]))
        self.assertIsInstance(island["features"], tuple)
        self.assertTrue(all(isinstance(value, float)
                            and math.isfinite(value)
                            for value in island["features"]))
        self.assertIn(1.0, island["features"][-2:])

        lake_target = np.ones(shape, dtype=bool)
        lake_target[10:15, 10:15] = False
        lake_fitted = np.ones(shape, dtype=bool)
        lake_candidates = coast_shapes.candidates(lake_target, lake_fitted)
        self.assertEqual(len(lake_candidates), 1)
        lake = lake_candidates[0]
        self.assertEqual(lake["area"], 25)
        self.assertIs(lake["isolated"], True)
        self.assertGreater(lake["gain"], 0)
        self.assertIs(lake["ellipse"][0], False)
        self.assertEqual(lake["features"][-2], 0.0)

    def test_seam_component_and_isolation(self):
        shape = (16, 32)
        target = np.zeros(shape, dtype=bool)
        target[6:10, 30:32] = True
        target[6:10, 0:2] = True
        fitted = np.zeros(shape, dtype=bool)
        candidates = coast_shapes.candidates(target, fitted)
        self.assertEqual(len(candidates), 1)
        candidate = candidates[0]
        self.assertEqual(candidate["area"], 16)
        self.assertIs(candidate["isolated"], True)
        ellipse = candidate["ellipse"]
        self.assertIs(ellipse[0], True)
        self.assertTrue(0.0 <= ellipse[1] < shape[1])
        ys, xs, q = coast_shapes.support(shape, ellipse, 1.0)
        inside = q < 1.0
        self.assertTrue(np.any(xs[inside] >= 30))
        self.assertTrue(np.any(xs[inside] <= 1))

        # A missing-land strip touching existing correct land is not isolated.
        coastal_target = np.zeros(shape, dtype=bool)
        coastal_target[4:8, 5:9] = True
        coastal_fitted = coastal_target.copy()
        coastal_fitted[4:6, 5:9] = False
        coastal = coast_shapes.candidates(coastal_target, coastal_fitted)
        self.assertEqual(len(coastal), 1)
        self.assertIs(coastal[0]["isolated"], False)

    def test_narrow_channel_preserved_between_islands(self):
        shape = (20, 30)
        target = np.zeros(shape, dtype=bool)
        target[10:15, 10:15] = True
        target[10:15, 16:21] = True
        fitted = np.zeros(shape, dtype=bool)
        candidates = coast_shapes.candidates(target, fitted, min_pixels=8)
        self.assertEqual(len(candidates), 2)
        for candidate in candidates:
            ys, xs, q = coast_shapes.support(
                shape, candidate["ellipse"], 1.0)
            inside = q < 1.0
            channel_hit = inside & (xs == 15) & (ys >= 10) & (ys < 15)
            self.assertFalse(np.any(channel_hit))
            self.assertGreater(candidate["gain"], 0)

    def test_full_wrap_components_are_skipped(self):
        shape = (12, 32)
        fitted = np.zeros(shape, dtype=bool)
        horizontal = np.zeros(shape, dtype=bool)
        horizontal[5:7, :] = True
        self.assertEqual(
            coast_shapes.candidates(horizontal, fitted), [])
        vertical = np.zeros(shape, dtype=bool)
        vertical[:, 10:12] = True
        self.assertEqual(
            coast_shapes.candidates(vertical, fitted), [])

    def test_deterministic_order_features_and_shift_invariance(self):
        shape = (24, 44)
        target = np.zeros(shape, dtype=bool)
        target[8:13, 10:15] = True
        target[16:20, 30:35] = False
        fitted = np.zeros(shape, dtype=bool)
        fitted[16:20, 30:35] = True
        first = coast_shapes.candidates(target, fitted)
        second = coast_shapes.candidates(target, fitted)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 2)
        self.assertEqual([item["ellipse"][0] for item in first],
                         [True, False])
        self.assertTrue(all(item["gain"] > 0 for item in first))

        moved_target = np.zeros(shape, dtype=bool)
        moved_target[8:13, 20:25] = True
        moved = coast_shapes.candidates(
            moved_target, np.zeros(shape, dtype=bool))
        original_target = np.zeros(shape, dtype=bool)
        original_target[8:13, 10:15] = True
        original = coast_shapes.candidates(
            original_target, np.zeros(shape, dtype=bool))
        self.assertEqual(len(moved), 1)
        self.assertEqual(len(original), 1)
        self.assertEqual(moved[0]["features"], original[0]["features"])
        self.assertEqual(original[0]["features"], first[0]["features"])
        self.assertEqual(moved[0]["area"], first[0]["area"])
        self.assertEqual(moved[0]["gain"], first[0]["gain"])
        self.assertNotEqual(moved[0]["ellipse"][1], first[0]["ellipse"][1])

    def test_locally_safe_counterexample_both_signs_and_seam_roll(self):
        y, x = np.indices((44, 52))
        base_target = y < 23
        base_fitted = base_target & ~((y >= 19) & (np.abs(x - 20) < 5))
        old_land = (True, 20.0, 20.5, 0.04572473708276177,
                    0.0, 0.23148148148148145)
        old_water = (False, 20.0, 20.5, 0.04572473708276177,
                     0.0, 0.23148148148148145)
        for shift in (0, 34):
            target = np.roll(base_target, shift, axis=1)
            fitted = np.roll(base_fitted, shift, axis=1)
            cx = (20.0 + shift) % 52
            bad_land = (True, cx) + old_land[2:]
            bad_water = (False, cx) + old_water[2:]
            self.assertFalse(
                coast_shapes.locally_safe(target, fitted, bad_land))
            land_candidates = coast_shapes.candidates(target, fitted)
            self.assertGreaterEqual(len(land_candidates), 1)
            for candidate in land_candidates:
                self.assertIs(candidate["ellipse"][0], True)
                self.assertTrue(coast_shapes.locally_safe(
                    target, fitted, candidate["ellipse"]))

            inv_target, inv_fitted = ~target, ~fitted
            self.assertFalse(coast_shapes.locally_safe(
                inv_target, inv_fitted, bad_water))
            water_candidates = coast_shapes.candidates(
                inv_target, inv_fitted)
            self.assertGreaterEqual(len(water_candidates), 1)
            for candidate in water_candidates:
                self.assertIs(candidate["ellipse"][0], False)
                self.assertTrue(coast_shapes.locally_safe(
                    inv_target, inv_fitted, candidate["ellipse"]))

        # Valid missing island and lake restorations remain locally safe.
        shape = (20, 32)
        island_target = np.zeros(shape, dtype=bool)
        island_target[6:12, 8:14] = True
        island_fitted = np.zeros(shape, dtype=bool)
        island = coast_shapes.candidates(island_target, island_fitted)
        self.assertEqual(len(island), 1)
        self.assertTrue(coast_shapes.locally_safe(
            island_target, island_fitted, island[0]["ellipse"]))
        lake_target = np.ones(shape, dtype=bool)
        lake_target[6:12, 8:14] = False
        lake_fitted = np.ones(shape, dtype=bool)
        lake = coast_shapes.candidates(lake_target, lake_fitted)
        self.assertEqual(len(lake), 1)
        self.assertTrue(coast_shapes.locally_safe(
            lake_target, lake_fitted, lake[0]["ellipse"]))

    def test_water_isolation_uses_four_neighbor_adjacency(self):
        shape = (12, 16)
        target = np.ones(shape, dtype=bool)
        fitted = np.ones(shape, dtype=bool)
        target[4:6, 5:11] = False
        # Diagonal correct water must not break water isolation.
        target[3, 4] = False
        fitted[3, 4] = False
        candidates = coast_shapes.candidates(target, fitted, min_pixels=8)
        self.assertEqual(len(candidates), 1)
        self.assertIs(candidates[0]["isolated"], True)

        # An orthogonal correct water pixel does break isolation.
        target[4, 4] = False
        fitted[4, 4] = False
        adjacent = coast_shapes.candidates(target, fitted, min_pixels=8)
        self.assertEqual(len(adjacent), 1)
        self.assertIs(adjacent[0]["isolated"], False)

    def test_validation_rejects_invalid_inputs(self):
        good = np.zeros((8, 12), dtype=bool)
        valid = coast_shapes.candidates(good, good)
        self.assertEqual(valid, [])
        with self.assertRaises(ValueError):
            coast_shapes.candidates(np.zeros(8, dtype=bool), good)
        with self.assertRaises(ValueError):
            coast_shapes.candidates(good, np.zeros((8, 11), dtype=bool))
        with self.assertRaises(ValueError):
            coast_shapes.candidates(np.zeros((8, 12), dtype=np.uint8), good)
        with self.assertRaises(ValueError):
            coast_shapes.candidates(np.zeros((0, 12), dtype=bool),
                                    np.zeros((0, 12), dtype=bool))
        for bad_min in (0, -1, 1.5, True, "8"):
            with self.assertRaises(ValueError):
                coast_shapes.candidates(good, good, min_pixels=bad_min)


if __name__ == "__main__":
    unittest.main()
