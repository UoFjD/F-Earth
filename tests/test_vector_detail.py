import json
import math
from pathlib import Path
import sys
import unittest

from shapely import wkb
from shapely.geometry import MultiPolygon, Polygon, box

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import vector_detail  # noqa: E402


def parts_of(geometry):
    if geometry.geom_type == "Polygon":
        return [geometry]
    return list(geometry.geoms)


class VectorDetailTests(unittest.TestCase):
    def test_supplement_lakes_strict_containment_and_existing_lakes(self):
        base = Polygon(
            [(0, 0), (10, 0), (10, 10), (0, 10)],
            [[(1, 1), (1, 2), (2, 2), (2, 1)]])
        existing = box(1, 1, 2, 2)
        contained = box(4, 4, 5, 5)
        crossing = box(9, 9, 11, 11)
        touching = box(0, 0, 1, 1)
        tiny = box(5, 5, 5.05, 5.05)
        base_before = wkb.dumps(base)
        lakes_before = [wkb.dumps(item) for item in
                        (existing, contained, crossing, touching, tiny)]
        geometry, count = vector_detail.supplement_lakes(
            base, [existing, contained, crossing, touching, tiny],
            min_area=0.03)
        self.assertEqual(wkb.dumps(base), base_before)
        self.assertEqual(
            [wkb.dumps(item) for item in
             (existing, contained, crossing, touching, tiny)],
            lakes_before)
        self.assertEqual(count, 1)
        self.assertTrue(geometry.is_valid)
        self.assertAlmostEqual(geometry.area, 98.0)
        self.assertFalse(geometry.contains(box(4.2, 4.2, 4.8, 4.8)))
        self.assertFalse(geometry.intersects(box(4.1, 4.1, 4.9, 4.9)))
        self.assertTrue(geometry.contains(box(5.2, 5.2, 5.5, 5.5)))
        self.assertTrue(geometry.contains(box(9.2, 9.2, 9.8, 9.8)))
        self.assertEqual(len(geometry.interiors), 2)
        empty_geometry, empty_count = vector_detail.supplement_lakes(
            base, [], min_area=0.03)
        self.assertEqual(empty_count, 0)
        self.assertTrue(empty_geometry.equals(base))

    def test_restore_banks_island_mainland_gap_hole_and_repeatability(self):
        main_ref = box(-0.5, 0.0, 0.42, 1.0)
        island_ref = Polygon([(0.47, 0.5), (0.9, 0.0), (0.9, 1.0)])
        main_low = Polygon(
            [(-0.5, -1.0), (0.32, -1.0), (0.32, 2.0), (-0.5, 2.0)],
            [[(-0.4, 0.1), (-0.4, 0.3), (-0.2, 0.3), (-0.2, 0.1)]])
        island_low = box(0.57, -1.0, 0.9, 2.0)
        simplified = MultiPolygon([main_low, island_low])
        reference = [main_ref, island_ref]
        simplified_before = wkb.dumps(simplified)
        reference_before = [wkb.dumps(item) for item in reference]
        restored, stats = vector_detail.restore_banks(
            simplified, reference)
        self.assertEqual(wkb.dumps(simplified), simplified_before)
        self.assertEqual(
            [wkb.dumps(item) for item in reference], reference_before)
        self.assertTrue(restored.is_valid)
        self.assertGreaterEqual(stats["accepted"], 1)
        self.assertGreaterEqual(stats["accepted_pairs"], stats["accepted"])
        self.assertEqual(stats["eligible"], stats["eligible_pairs"])
        json.dumps(stats, sort_keys=True)
        parts = parts_of(restored)
        self.assertEqual(len(parts), 2)
        gap = parts[0].distance(parts[1])
        self.assertAlmostEqual(gap, 0.05, places=9)
        holes = [list(ring.coords) for part in parts
                 for ring in part.interiors]
        self.assertEqual(
            [list(ring.coords) for ring in main_low.interiors], holes)
        again, again_stats = vector_detail.restore_banks(
            simplified, reference)
        self.assertTrue(again.equals(restored))
        self.assertEqual(again_stats, stats)

    def test_unmatchable_obstructed_and_new_collision_channels(self):
        main_ref = box(-0.5, 0.0, 0.42, 1.0)
        island_ref = Polygon([(0.47, 0.5), (0.9, 0.0), (0.9, 1.0)])
        main_low = box(-0.5, -1.0, 0.32, 2.0)
        island_low = box(0.57, -1.0, 0.9, 2.0)

        unmatched, stats = vector_detail.restore_banks(
            main_low, [main_ref, island_ref])
        self.assertEqual(stats["accepted"], 0)
        self.assertGreaterEqual(stats["rejections"].get("unmatched", 0), 1)
        self.assertTrue(unmatched.equals(main_low))

        obstacle = box(0.435, 0.0, 0.455, 1.0)
        blocked, stats = vector_detail.restore_banks(
            MultiPolygon([main_low, island_low]),
            [main_ref, island_ref, obstacle])
        self.assertEqual(stats["accepted"], 0)
        self.assertGreaterEqual(stats["rejections"].get("blocked", 0), 1)
        self.assertEqual(len(parts_of(blocked)), 2)

        blocker_low = box(0.35, 0.2, 0.41, 0.8)
        collision, stats = vector_detail.restore_banks(
            MultiPolygon([main_low, island_low, blocker_low]),
            [main_ref, island_ref])
        self.assertEqual(stats["accepted"], 0)
        self.assertGreaterEqual(
            stats["rejections"].get("intersecting", 0), 1)
        self.assertEqual(len(parts_of(collision)), 3)

    def test_restore_banks_budget_and_max_gap(self):
        main_ref = box(-0.5, 0.0, 0.42, 1.0)
        island_ref = Polygon([(0.47, 0.5), (0.9, 0.0), (0.9, 1.0)])
        main_low = box(-0.5, -2.0, 0.32, 2.0)
        island_low = box(0.57, -2.0, 0.9, 2.0)
        simplified = MultiPolygon([main_low, island_low])
        rejected, stats = vector_detail.restore_banks(
            simplified, [main_ref, island_ref], max_added=1)
        self.assertEqual(stats["accepted"], 0)
        self.assertGreaterEqual(stats["rejections"].get("budget", 0), 1)
        self.assertTrue(rejected.equals(simplified))
        accepted, stats = vector_detail.restore_banks(
            simplified, [main_ref, island_ref], max_added=2)
        self.assertEqual(stats["accepted"], 1)
        self.assertLessEqual(stats["added_edges"], 2)
        self.assertGreater(stats["added_edges"], 0)
        none, stats = vector_detail.restore_banks(
            simplified, [main_ref, island_ref], max_gap=0.01)
        self.assertEqual(stats["accepted"], 0)
        self.assertTrue(none.equals(simplified))

    def test_restore_banks_seam_vertex_and_previous_anchor_protected(self):
        # Seam vertex at x=180 is nearest to the high reference point but protected.
        high_main = box(178.0, 0.0, 179.84, 10.0)
        high_island = Polygon([(179.9, 5.0), (180.0, 0.0), (180.0, 10.0)])
        low_main = box(178.0, 0.0, 179.74, 10.0)
        low_island = Polygon([
            (179.95, 0.0), (180.0, 0.0), (180.0, 5.0),
            (180.0, 10.0), (179.95, 10.0)])
        restored, stats = vector_detail.restore_banks(
            MultiPolygon([low_main, low_island]),
            [high_main, high_island], min_area=0.01)
        self.assertGreaterEqual(stats["accepted"], 1)
        seam_present = False
        for part in parts_of(restored):
            for x, y in list(part.exterior.coords):
                if abs(x - 180.0) <= 1e-12 and abs(y - 5.0) <= 1e-12:
                    seam_present = True
        self.assertTrue(seam_present)

        # Two islands on the same simplified bank protect the first anchor.
        high_bank = box(-0.5, 0.0, 0.42, 1.0)
        island_a = Polygon([(0.47, 0.3), (0.8, 0.1), (0.8, 0.5)])
        island_b = Polygon([(0.47, 0.7), (0.8, 0.5), (0.8, 0.9)])
        low_bank = box(-0.5, -1.0, 0.32, 2.0)
        low_a = box(0.57, 0.0, 0.8, 0.45)
        low_b = box(0.57, 0.55, 0.8, 1.0)
        restored, stats = vector_detail.restore_banks(
            MultiPolygon([low_bank, low_a, low_b]),
            [high_bank, island_a, island_b], min_area=0.01)
        self.assertGreaterEqual(stats["accepted"], 1)
        bank = min(parts_of(restored), key=lambda item: item.bounds[0])
        coords = [(round(x, 12), round(y, 12))
                  for x, y in bank.exterior.coords]
        self.assertIn((0.42, 0.3), coords)
        self.assertIn((0.42, 0.7), coords)


if __name__ == "__main__":
    unittest.main()
