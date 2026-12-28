import json
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import generalize as gen  # noqa: E402


class GeneralizeTests(unittest.TestCase):
    def test_periodic_labels_validation_and_empty_inputs(self):
        water = np.zeros((4, 6), dtype=bool)
        labels, count = gen.periodic_labels(water, 8)
        self.assertEqual(labels.dtype, np.int32)
        self.assertEqual(labels.shape, water.shape)
        self.assertEqual(count, 0)
        self.assertFalse(labels.any())

        land = np.ones((3, 5), dtype=bool)
        original = land.copy()
        labels, count = gen.periodic_labels(land, 4)
        self.assertEqual(count, 1)
        np.testing.assert_array_equal(labels, np.ones((3, 5), dtype=np.int32))
        np.testing.assert_array_equal(land, original)

        for bad_mask in (np.zeros(4, dtype=bool),
                         np.zeros((2, 2, 2), dtype=bool),
                         np.zeros((0, 4), dtype=bool),
                         np.zeros((4, 0), dtype=bool)):
            with self.assertRaises(ValueError):
                gen.periodic_labels(bad_mask, 8)
        for bad_connectivity in (0, 3, 5, True, False, 4.0, "4", None):
            with self.assertRaises(ValueError):
                gen.periodic_labels(water, bad_connectivity)
        labels, count = gen.periodic_labels(water, np.int64(4))
        self.assertEqual((labels.shape, count), ((4, 6), 0))

    def test_periodic_labels_seam_diagonals_and_connectivity(self):
        seam = np.zeros((3, 4), dtype=bool)
        seam[1, 0] = seam[1, 3] = True
        for connectivity in (4, 8):
            labels, count = gen.periodic_labels(seam, connectivity)
            self.assertEqual(count, 1)
            self.assertEqual(labels[1, 0], 1)
            self.assertEqual(labels[1, 3], 1)

        diagonal = np.zeros((4, 5), dtype=bool)
        diagonal[1, 4] = diagonal[2, 0] = True
        labels4, count4 = gen.periodic_labels(diagonal, 4)
        labels8, count8 = gen.periodic_labels(diagonal, 8)
        self.assertEqual(count4, 2)
        self.assertEqual(count8, 1)
        self.assertEqual(labels8[1, 4], labels8[2, 0])

        reverse_diagonal = np.zeros((4, 5), dtype=bool)
        reverse_diagonal[1, 0] = reverse_diagonal[2, 4] = True
        self.assertEqual(gen.periodic_labels(reverse_diagonal, 4)[1], 2)
        self.assertEqual(gen.periodic_labels(reverse_diagonal, 8)[1], 1)

        internal = np.zeros((3, 3), dtype=bool)
        internal[0, 0] = internal[1, 1] = True
        self.assertEqual(gen.periodic_labels(internal, 4)[1], 2)
        self.assertEqual(gen.periodic_labels(internal, 8)[1], 1)

    def test_periodic_labels_never_wrap_poles(self):
        poles = np.zeros((5, 4), dtype=bool)
        poles[0, 0] = True
        poles[4, 0] = True
        for connectivity in (4, 8):
            labels, count = gen.periodic_labels(poles, connectivity)
            self.assertEqual(count, 2)
            self.assertNotEqual(labels[0, 0], labels[4, 0])

        corner = np.zeros((5, 4), dtype=bool)
        corner[0, 0] = True
        corner[4, 3] = True
        self.assertEqual(gen.periodic_labels(corner, 8)[1], 2)

    def test_periodic_labels_transitivity_and_row_major_ids(self):
        chain = np.zeros((5, 6), dtype=bool)
        chain[0, 0] = True
        chain[1, 5] = True
        chain[2, 0] = True
        labels, count = gen.periodic_labels(chain, 8)
        self.assertEqual(count, 1)
        self.assertEqual(labels[0, 0], 1)
        self.assertEqual(labels[1, 5], 1)
        self.assertEqual(labels[2, 0], 1)
        self.assertEqual(gen.periodic_labels(chain, 4)[1], 3)

        ordered = np.zeros((4, 6), dtype=bool)
        ordered[0, 3] = True
        ordered[0, 5] = True
        ordered[1, 1] = True
        ordered[3, 4] = True
        labels, count = gen.periodic_labels(ordered, 8)
        self.assertEqual(count, 4)
        self.assertEqual(labels[0, 3], 1)
        self.assertEqual(labels[0, 5], 2)
        self.assertEqual(labels[1, 1], 3)
        self.assertEqual(labels[3, 4], 4)
        self.assertEqual(int(labels.min()), 0)
        self.assertEqual(sorted(set(labels.ravel().tolist())),
                         [0, 1, 2, 3, 4])

    def test_generalize_validation_and_determinism(self):
        mask = np.zeros((10, 12), dtype=bool)
        mask[0:5, 0] = True
        mask[2, 2] = True
        original = mask.copy()
        target1, stats1 = gen.generalize(mask, min_land_pixels=5, near_radius=2)
        target2, stats2 = gen.generalize(mask, min_land_pixels=5, near_radius=2)
        self.assertEqual(target1.dtype, np.bool_)
        np.testing.assert_array_equal(target1, target2)
        np.testing.assert_array_equal(mask, original)
        self.assertFalse(np.any(target1 & ~mask))
        self.assertEqual(stats1, stats2)
        json.dumps(stats1, sort_keys=True)
        for key in ("raw_land_components", "removed_components",
                    "removed_pixels", "removed_component_ids"):
            self.assertIn(key, stats1)
        self.assertTrue(np.all(target1 <= mask))

        for bad_mask in (np.zeros(4, dtype=bool),
                         np.zeros((0, 3), dtype=bool),
                         np.zeros((2, 2, 2), dtype=bool)):
            with self.assertRaises(ValueError):
                gen.generalize(bad_mask)
        for bad_min in (0, -1, 1.5, True, "5"):
            with self.assertRaises(ValueError):
                gen.generalize(mask, min_land_pixels=bad_min)
        for bad_radius in (-1, 1.5, True, "8"):
            with self.assertRaises(ValueError):
                gen.generalize(mask, near_radius=bad_radius)
        unchanged, stats = gen.generalize(mask, min_land_pixels=5, near_radius=0)
        np.testing.assert_array_equal(unchanged, mask)
        self.assertEqual(stats["removed_components"], 0)

    def test_generalize_near_stable_remote_tiny_neighbors_and_wrap(self):
        mask = np.zeros((10, 12), dtype=bool)
        mask[0:5, 0] = True       # stable component, area 5
        mask[2, 2] = True         # near stable (Chebyshev 2) -> remove
        mask[2, 4] = True         # near tiny at col2, far from stable -> keep
        mask[6, 2] = True         # near stable corner (Chebyshev 2) -> remove
        mask[1, 10] = True        # near across horizontal seam -> remove
        mask[8, 10] = True        # near tiny col10 row1? distance 7 -> keep
        original = mask.copy()
        target, stats = gen.generalize(mask, min_land_pixels=5, near_radius=2)
        self.assertFalse(target[2, 2])
        self.assertTrue(target[2, 4])
        self.assertFalse(target[6, 2])
        self.assertFalse(target[1, 10])
        self.assertTrue(target[8, 10])
        self.assertTrue(np.all(target <= original))
        self.assertFalse(np.any(target & ~original))
        self.assertEqual(stats["raw_land_components"], 6)
        self.assertEqual(stats["removed_components"], 3)
        self.assertEqual(stats["removed_pixels"], 3)
        self.assertEqual(stats["removed_component_ids"],
                         sorted(stats["removed_component_ids"]))

        # Vertical poles do not wrap: bottom speck is not near top coast.
        poles = np.zeros((7, 5), dtype=bool)
        poles[0, :] = True
        poles[6, 0] = True
        target, stats = gen.generalize(poles, min_land_pixels=5, near_radius=2)
        self.assertTrue(target[6, 0])
        self.assertEqual(stats["removed_components"], 0)

    def test_generalize_non_transitive_nearness(self):
        mask = np.zeros((5, 7), dtype=bool)
        mask[0:5, 0] = True
        mask[2, 2] = True   # near stable
        mask[2, 4] = True   # near col2, but too far from stable
        target, stats = gen.generalize(mask, min_land_pixels=5, near_radius=2)
        self.assertFalse(target[2, 2])
        self.assertTrue(target[2, 4])
        self.assertEqual(stats["removed_components"], 1)
        self.assertEqual(stats["removed_pixels"], 1)

    def test_generalize_preserves_enclosing_ring_and_water_holes(self):
        mask = np.zeros((8, 12), dtype=bool)
        center_row, center_col = 3, 4
        ring = [(2, 4), (4, 4), (3, 3), (3, 5)]
        for row, col in ring:
            mask[row, col] = True
        mask[1:4, 8:10] = True  # stable block near the ring
        mask[1, 6] = True       # solid tiny neighbor of stable -> remove
        self.assertFalse(mask[center_row, center_col])
        target, stats = gen.generalize(mask, min_land_pixels=5, near_radius=3)
        for row, col in ring:
            self.assertTrue(target[row, col])
        self.assertFalse(target[center_row, center_col])
        self.assertFalse(target[1, 6])
        self.assertTrue(np.all(target <= mask))
        self.assertFalse(np.any(target & ~mask))
        self.assertEqual(stats["protected_enclosing_components"], 1)
        self.assertEqual(stats["removed_components"], 1)
        self.assertEqual(stats["removed_pixels"], 1)

        land = np.ones((9, 9), dtype=bool)
        land[4, 4] = False
        lake = land.copy()
        target, stats = gen.generalize(land, min_land_pixels=5, near_radius=8)
        np.testing.assert_array_equal(target, lake)
        self.assertEqual(stats["removed_components"], 0)
        self.assertFalse(target[4, 4])

    def test_generalize_remote_tiny_group_preserved(self):
        mask = np.zeros((12, 12), dtype=bool)
        mask[10, 10] = True
        mask[10, 8] = True
        mask[8, 10] = True
        mask[1, 1] = True
        target, stats = gen.generalize(mask, min_land_pixels=5, near_radius=2)
        np.testing.assert_array_equal(target, mask)
        self.assertEqual(stats["raw_land_components"], 4)
        self.assertEqual(stats["removed_components"], 0)
        self.assertEqual(stats["removed_pixels"], 0)


if __name__ == "__main__":
    unittest.main()
