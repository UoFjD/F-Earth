import json
import math
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import coast_shapes  # noqa: E402
import generalize  # noqa: E402
import passages  # noqa: E402


def apply_ellipses(shape, fitted, ellipses):
    result = fitted.copy()
    for ellipse in ellipses:
        ys, xs, _ = coast_shapes.support(shape, ellipse, 1.0)
        result[ys, xs] = False
    return result


def water_label_at(mask, points):
    labels, _ = generalize.periodic_labels(mask, 4)
    values = [int(labels[y, x]) for y, x in points]
    return labels, values


def assert_ellipses_supported(testcase, target, ellipses):
    height, width = target.shape
    testcase.assertTrue(all(isinstance(ellipse, tuple) for ellipse in ellipses))
    for ellipse in ellipses:
        testcase.assertEqual(len(ellipse), 6)
        testcase.assertIs(ellipse[0], False)
        testcase.assertTrue(0.0 <= ellipse[1] < width)
        testcase.assertTrue(0.0 <= ellipse[2] < height)
        testcase.assertTrue(all(math.isfinite(value) for value in ellipse[1:]))
        ys, xs, q = coast_shapes.support((height, width), ellipse, 1.0)
        testcase.assertGreater(ys.size, 0)
        testcase.assertFalse(np.any(target[ys, xs]),
                             "ellipse samples target land")
        testcase.assertTrue(np.all(q <= 1.0))


def assert_no_unsupported_land(testcase, target, post):
    labels, _ = generalize.periodic_labels(post, 8)
    for label in np.unique(labels[post]).tolist():
        component = labels == label
        testcase.assertTrue(np.any(target & component),
                            "stranded false-land component")


def two_basin_straight(shape=(96, 192), gap_col=94):
    target = np.ones(shape, dtype=bool)
    target[30:66, 16:76] = False
    target[30:66, 116:176] = False
    target[46:50, 76:116] = False
    fitted = target.copy()
    fitted[46:50, gap_col:gap_col + 4] = True
    return target, fitted, ((50, 30), (50, 140))


def bent_map():
    shape = (112, 192)
    target = np.ones(shape, dtype=bool)
    target[30:56, 12:52] = False
    target[60:86, 132:172] = False
    target[40:44, 52:84] = False
    target[40:64, 80:84] = False
    target[60:64, 80:140] = False
    fitted = target.copy()
    fitted[48:64, 80:84] = True
    fitted[60:64, 84:96] = True
    return target, fitted, ((40, 30), (70, 150))


def pole_map(top):
    shape = (72, 192)
    target = np.ones(shape, dtype=bool)
    if top:
        target[0:16, 12:68] = False
        target[0:16, 124:180] = False
        target[0:5, 68:124] = False
        fitted = target.copy()
        fitted[0:5, 94:98] = True
        points = ((5, 30), (5, 160))
    else:
        target[56:72, 12:68] = False
        target[56:72, 124:180] = False
        target[67:72, 68:124] = False
        fitted = target.copy()
        fitted[67:72, 94:98] = True
        points = ((66, 30), (66, 160))
    return target, fitted, points


def isthmus_map():
    shape = (112, 176)
    target = np.ones(shape, dtype=bool)
    target[30:82, 10:40] = False
    target[30:82, 136:166] = False
    target[40:72, 40:136] = False
    target[40:62, 84:88] = True
    fitted = target.copy()
    gap = np.zeros(shape, dtype=bool)
    gap[40:72, 72:100] = True
    gap[40:62, 84:88] = False
    fitted[gap] = True
    return target, fitted, ((50, 25), (50, 150))


class PassageTests(unittest.TestCase):
    def test_straight_gap_restored_with_supported_short_chain(self):
        target, fitted, points = two_basin_straight()
        target_before, fitted_before = target.copy(), fitted.copy()
        ellipses, stats = passages.plan_passages(target, fitted, 64)
        np.testing.assert_array_equal(target, target_before)
        np.testing.assert_array_equal(fitted, fitted_before)
        self.assertEqual(json.loads(json.dumps(stats)), stats)
        self.assertEqual(stats["detected_gaps"], 1)
        self.assertEqual(stats["eligible_gaps"], 1)
        self.assertEqual(stats["connected_paths"], 1)
        self.assertEqual(stats["budget_skips"], 0)
        self.assertEqual(stats["terms"], len(ellipses))
        self.assertGreater(len(ellipses), 0)
        self.assertLessEqual(len(ellipses), 8)
        assert_ellipses_supported(self, target, ellipses)
        post = apply_ellipses(target.shape, fitted, ellipses)
        _, labels = water_label_at(~post, points)
        self.assertGreater(labels[0], 0)
        self.assertEqual(labels[0], labels[1])
        assert_no_unsupported_land(self, target, post)

    def test_bent_gap_follows_path_without_cutting_target_land(self):
        target, fitted, points = bent_map()
        ellipses, stats = passages.plan_passages(
            target, fitted, 96, min_area=48)
        self.assertEqual(stats["detected_gaps"], 1)
        self.assertEqual(stats["eligible_gaps"], 1)
        self.assertEqual(stats["connected_paths"], 1)
        self.assertGreaterEqual(len(ellipses), 2)
        self.assertLessEqual(len(ellipses), 12)
        assert_ellipses_supported(self, target, ellipses)
        post = apply_ellipses(target.shape, fitted, ellipses)
        _, labels = water_label_at(~post, points)
        self.assertGreater(labels[0], 0)
        self.assertEqual(labels[0], labels[1])
        assert_no_unsupported_land(self, target, post)

    def test_seam_and_rotated_input_are_equivalent_and_connected(self):
        shape = (96, 176)
        width = shape[1]
        target = np.ones(shape, dtype=bool)
        target[30:66, 142:174] = False
        target[30:66, 2:34] = False
        target[46:50, 168:176] = False
        target[46:50, 0:8] = False
        fitted = target.copy()
        fitted[46:50, 174:176] = True
        fitted[46:50, 0:2] = True
        target_before, fitted_before = target.copy(), fitted.copy()
        ellipses, stats = passages.plan_passages(target, fitted, 64)
        np.testing.assert_array_equal(target, target_before)
        np.testing.assert_array_equal(fitted, fitted_before)
        self.assertEqual(stats["detected_gaps"], 1)
        self.assertEqual(stats["eligible_gaps"], 1)
        self.assertEqual(stats["connected_paths"], 1)
        assert_ellipses_supported(self, target, ellipses)
        post = apply_ellipses(shape, fitted, ellipses)
        _, labels = water_label_at(~post, ((52, 160), (52, 20)))
        self.assertGreater(labels[0], 0)
        self.assertEqual(labels[0], labels[1])
        self.assertTrue(any(
            np.any((coast_shapes.support(shape, ellipse, 1.0)[1] >= 172))
            and np.any((coast_shapes.support(shape, ellipse, 1.0)[1] <= 3))
            for ellipse in ellipses))

        shift = 53
        rotated_target = np.roll(target, shift, axis=1)
        rotated_fitted = np.roll(fitted, shift, axis=1)
        rotated_ellipses, rotated_stats = passages.plan_passages(
            rotated_target, rotated_fitted, 64)
        self.assertEqual(rotated_stats, stats)
        assert_ellipses_supported(self, rotated_target, rotated_ellipses)
        rotated_post = apply_ellipses(
            shape, rotated_fitted, rotated_ellipses)
        rotated_points = (
            (52, (160 + shift) % width),
            (52, (20 + shift) % width),
        )
        _, rotated_labels = water_label_at(~rotated_post, rotated_points)
        self.assertGreater(rotated_labels[0], 0)
        self.assertEqual(rotated_labels[0], rotated_labels[1])
        self.assertEqual(len(rotated_ellipses), len(ellipses))
        for original, rolled in zip(ellipses, rotated_ellipses):
            self.assertIs(rolled[0], False)
            self.assertAlmostEqual(
                (rolled[1] - shift) % width, original[1] % width, places=9)
            self.assertAlmostEqual(rolled[2], original[2], places=9)
            for index in range(3, 6):
                self.assertAlmostEqual(rolled[index], original[index],
                                       places=12)

    def test_polar_clipping_top_and_bottom(self):
        for top in (True, False):
            with self.subTest(top=top):
                target, fitted, points = pole_map(top)
                ellipses, stats = passages.plan_passages(target, fitted, 64)
                self.assertEqual(stats["detected_gaps"], 1)
                self.assertEqual(stats["eligible_gaps"], 1)
                self.assertEqual(stats["connected_paths"], 1)
                self.assertGreater(len(ellipses), 0)
                assert_ellipses_supported(self, target, ellipses)
                for ellipse in ellipses:
                    self.assertTrue(0.0 <= ellipse[2] < target.shape[0])
                post = apply_ellipses(target.shape, fitted, ellipses)
                _, labels = water_label_at(~post, points)
                self.assertGreater(labels[0], 0)
                self.assertEqual(labels[0], labels[1])

    def test_true_isthmus_is_not_cut(self):
        target, fitted, points = isthmus_map()
        ellipses, stats = passages.plan_passages(
            target, fitted, 128, min_area=64)
        self.assertEqual(stats["detected_gaps"], 1)
        self.assertEqual(stats["eligible_gaps"], 1)
        self.assertEqual(stats["connected_paths"], 1)
        assert_ellipses_supported(self, target, ellipses)
        post = apply_ellipses(target.shape, fitted, ellipses)
        self.assertTrue(np.all(post[40:62, 84:88]))
        _, labels = water_label_at(~post, points)
        self.assertGreater(labels[0], 0)
        self.assertEqual(labels[0], labels[1])
        assert_no_unsupported_land(self, target, post)

    def test_no_stranded_false_land_specks(self):
        shape = (96, 200)
        target = np.ones(shape, dtype=bool)
        target[28:68, 12:58] = False
        target[28:68, 140:186] = False
        target[40:56, 58:140] = False
        fitted = target.copy()
        fitted[40:56, 86:94] = True
        # A false-land protrusion into the open middle of the channel.
        fitted[47:49, 94:112] = True
        ellipses, stats = passages.plan_passages(
            target, fitted, 64, min_area=48)
        self.assertEqual(stats["detected_gaps"], 1)
        self.assertEqual(stats["eligible_gaps"], 1)
        self.assertEqual(stats["connected_paths"], 1)
        self.assertEqual(stats["terms"], len(ellipses))
        assert_ellipses_supported(self, target, ellipses)
        post = apply_ellipses(shape, fitted, ellipses)
        assert_no_unsupported_land(self, target, post)
        _, labels = water_label_at(~post, ((48, 40), (48, 160)))
        self.assertGreater(labels[0], 0)
        self.assertEqual(labels[0], labels[1])

    def test_budget_is_atomic_and_reports_skips(self):
        target, fitted, points = two_basin_straight()
        target_before, fitted_before = target.copy(), fitted.copy()
        required, stats = passages.plan_passages(target, fitted, 64)
        self.assertEqual(stats["connected_paths"], 1)
        self.assertEqual(stats["eligible_gaps"], 1)
        self.assertGreater(len(required), 1)
        for budget in (0, len(required) - 1):
            with self.subTest(budget=budget):
                ellipses, skipped = passages.plan_passages(
                    target, fitted, budget)
                self.assertEqual(ellipses, [])
                self.assertEqual(skipped["detected_gaps"], 1)
                self.assertEqual(skipped["eligible_gaps"], 1)
                self.assertEqual(skipped["connected_paths"], 0)
                self.assertEqual(skipped["terms"], 0)
                self.assertGreaterEqual(skipped["budget_skips"], 1)
                np.testing.assert_array_equal(target, target_before)
                np.testing.assert_array_equal(fitted, fitted_before)
        exact, exact_stats = passages.plan_passages(
            target, fitted, len(required))
        self.assertEqual(exact, required)
        self.assertEqual(exact_stats["budget_skips"], 0)
        self.assertEqual(exact_stats["connected_paths"], 1)
        post = apply_ellipses(target.shape, fitted, exact)
        _, labels = water_label_at(~post, points)
        self.assertGreater(labels[0], 0)
        self.assertEqual(labels[0], labels[1])

    def test_two_gaps_skip_whole_second_path_without_partial_spend(self):
        shape = (140, 260)
        target = np.ones(shape, dtype=bool)
        target[20:60, 10:60] = False
        target[20:60, 100:150] = False
        target[36:44, 60:100] = False
        target[84:124, 30:86] = False
        target[84:124, 120:176] = False
        target[100:108, 86:120] = False
        fitted = target.copy()
        fitted[36:44, 76:84] = True
        fitted[100:108, 100:108] = True
        fitted_second = target.copy()
        fitted_second[100:108, 100:108] = True
        second_ellipses, second_stats = passages.plan_passages(
            target, fitted_second, 64, min_area=32)
        self.assertEqual(second_stats["connected_paths"], 1)
        terms_second = len(second_ellipses)
        self.assertGreater(terms_second, 0)

        target_before, fitted_before = target.copy(), fitted.copy()
        all_ellipses, all_stats = passages.plan_passages(
            target, fitted, 256, min_area=32)
        np.testing.assert_array_equal(target, target_before)
        np.testing.assert_array_equal(fitted, fitted_before)
        self.assertEqual(all_stats["detected_gaps"], 2)
        self.assertEqual(all_stats["eligible_gaps"], 2)
        self.assertEqual(all_stats["connected_paths"], 2)
        self.assertGreater(len(all_ellipses), terms_second)
        # The lower gap has larger sides, so it wins before scan order.
        self.assertEqual(all_ellipses[:terms_second], second_ellipses)
        assert_ellipses_supported(self, target, all_ellipses)

        truncated, truncated_stats = passages.plan_passages(
            target, fitted, terms_second, min_area=32)
        self.assertEqual(truncated_stats["detected_gaps"], 2)
        self.assertEqual(truncated_stats["eligible_gaps"], 2)
        self.assertEqual(truncated_stats["connected_paths"], 1)
        self.assertEqual(truncated_stats["budget_skips"], 1)
        self.assertEqual(truncated_stats["terms"], terms_second)
        self.assertEqual(truncated, second_ellipses)

        skipped, skipped_stats = passages.plan_passages(
            target, fitted, terms_second - 1, min_area=32)
        self.assertEqual(skipped, [])
        self.assertEqual(skipped_stats["connected_paths"], 0)
        self.assertEqual(skipped_stats["terms"], 0)
        self.assertEqual(skipped_stats["budget_skips"], 2)

    def test_global_priority_prefers_larger_sides_across_flip_and_seam(self):
        def tile(distance):
            tile_target = np.ones((90, 160), dtype=bool)
            tile_target[45 - distance:45 + distance,
                         62 - 2 * distance:62] = False
            tile_target[45 - distance:45 + distance,
                         80:80 + 2 * distance] = False
            tile_target[43:48, 60:82] = False
            tile_fitted = tile_target.copy()
            tile_fitted[:, 62:80] = True
            return tile_target, tile_fitted

        small_target, small_fitted = tile(11)
        large_target, large_fitted = tile(25)
        target = np.vstack((small_target, large_target))
        fitted = np.vstack((small_fitted, large_fitted))
        self.assertEqual(small_target.shape, large_target.shape)
        small_single, _ = passages.plan_passages(
            small_target, small_fitted, 64)
        large_single, _ = passages.plan_passages(
            large_target, large_fitted, 64)
        self.assertEqual(len(small_single), len(large_single))
        cost = len(large_single)
        self.assertGreater(cost, 1)
        self.assertLessEqual(cost, 8)
        budget = 6 if 4 <= cost <= 6 else cost
        self.assertGreaterEqual(budget, cost)
        self.assertLess(budget, 2 * cost)

        variants = []
        variants.append((target, fitted, (
            ((120, 30), (120, 110)), ((35, 50), (35, 90)))))
        flipped_target = target[::-1].copy()
        flipped_fitted = fitted[::-1].copy()
        variants.append((flipped_target, flipped_fitted, (
            ((30, 30), (30, 110)), ((125, 50), (125, 90)))))
        shift = 85

        def shift_columns(array):
            return np.roll(array, shift, axis=1)

        shifted_target = shift_columns(target)
        shifted_fitted = shift_columns(fitted)
        variants.append((shifted_target, shifted_fitted, (
            ((120, (30 + shift) % 160), (120, (110 + shift) % 160)),
            ((35, (50 + shift) % 160), (35, (90 + shift) % 160)))))
        flipped_shifted_target = shift_columns(flipped_target)
        flipped_shifted_fitted = shift_columns(flipped_fitted)
        variants.append((flipped_shifted_target, flipped_shifted_fitted, (
            ((30, (30 + shift) % 160), (30, (110 + shift) % 160)),
            ((125, (50 + shift) % 160), (125, (90 + shift) % 160)))))
        for index, (variant_target, variant_fitted, (large_points,
                                                    small_points)) in enumerate(
                variants):
            with self.subTest(variant=index):
                ellipses, stats = passages.plan_passages(
                    variant_target, variant_fitted, budget)
                self.assertEqual(stats["detected_gaps"], 2)
                self.assertEqual(stats["eligible_gaps"], 2)
                self.assertEqual(stats["connected_paths"], 1)
                self.assertEqual(stats["terms"], cost)
                self.assertEqual(stats["budget_skips"], 1)
                self.assertEqual(len(ellipses), cost)
                assert_ellipses_supported(self, variant_target, ellipses)
                post = apply_ellipses(
                    variant_target.shape, variant_fitted, ellipses)
                _, labels = water_label_at(~post, large_points)
                self.assertGreater(labels[0], 0)
                self.assertEqual(labels[0], labels[1])
                _, small_labels = water_label_at(~post, small_points)
                self.assertNotEqual(small_labels[0], small_labels[1])

    def test_recheck_skips_already_connected_and_duplicate_spending(self):
        shape = (100, 160)
        target = np.ones(shape, dtype=bool)
        target[20:80, 40:70] = False
        target[20:80, 90:120] = False
        target[30:36, 70:90] = False
        target[64:70, 70:90] = False
        fitted = target.copy()
        fitted[30:36, 78:82] = True
        fitted[64:70, 78:82] = True
        ellipses, stats = passages.plan_passages(
            target, fitted, 64, min_area=32)
        self.assertEqual(stats["detected_gaps"], 2)
        self.assertEqual(stats["eligible_gaps"], 2)
        self.assertEqual(stats["connected_paths"], 1)
        self.assertEqual(stats["terms"], len(ellipses))
        self.assertEqual(stats["terms"], 1)
        self.assertEqual(stats["budget_skips"], 0)
        assert_ellipses_supported(self, target, ellipses)
        post = apply_ellipses(shape, fitted, ellipses)
        _, labels = water_label_at(~post, ((25, 50), (25, 100)))
        self.assertEqual(labels[0], labels[1])
        self.assertTrue(np.all(post[64:70, 78:82]))

    def test_stability_and_input_preservation(self):
        target, fitted, _ = bent_map()
        target_before, fitted_before = target.copy(), fitted.copy()
        first = passages.plan_passages(target, fitted, 96, min_area=48)
        second = passages.plan_passages(target, fitted, 96, min_area=48)
        self.assertEqual(first, second)
        np.testing.assert_array_equal(target, target_before)
        np.testing.assert_array_equal(fitted, fitted_before)
        self.assertEqual(json.loads(json.dumps(first[1])), first[1])

    def test_no_gap_and_validation(self):
        target = np.ones((12, 20), dtype=bool)
        fitted = target.copy()
        ellipses, stats = passages.plan_passages(target, fitted, 8)
        self.assertEqual(ellipses, [])
        self.assertEqual(stats, {
            "detected_gaps": 0,
            "eligible_gaps": 0,
            "connected_paths": 0,
            "terms": 0,
            "budget_skips": 0,
        })
        for bad_budget in (-1, 1.5, True):
            with self.assertRaises(ValueError):
                passages.plan_passages(target, fitted, bad_budget)
        with self.assertRaises(ValueError):
            passages.plan_passages(target.astype(np.uint8), fitted, 1)
        with self.assertRaises(ValueError):
            passages.plan_passages(target, fitted[:-1], 1)
        with self.assertRaises(ValueError):
            passages.plan_passages(target, fitted, 1, min_area=0)


if __name__ == "__main__":
    unittest.main()
