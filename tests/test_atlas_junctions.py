import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import atlas_junctions  # noqa: E402


def line(name, points, rank=1):
    return {
        "name": name,
        "rank": rank,
        "points": [tuple(map(float, point)) for point in points],
    }


class AtlasJunctionTests(unittest.TestCase):
    def test_bend_repair_preserves_fields_orientation_and_sources(self):
        compact = [
            line("main", [(0, 0), (2, 0)], rank=3),
            line("tributary", [(1, 0.5), (1, 0.1005)], rank=2),
        ]
        detailed = [
            line("main", [(0, 0), (1, 0.1), (2, 0)], rank=3),
            line("tributary", [(1, 0.5), (1, 0.1005)], rank=2),
        ]
        compact[0]["source"] = "kept-extra"
        compact_before = copy.deepcopy(compact)
        detailed_before = copy.deepcopy(detailed)
        repaired, stats = atlas_junctions.repair_confluences(
            compact, detailed)
        self.assertEqual(stats, {
            "supported": 1,
            "broken_before": 1,
            "broken_after": 0,
            "added": 1,
        })
        self.assertEqual(repaired[0]["points"],
                         [(0.0, 0.0), (1.0, 0.1), (2.0, 0.0)])
        self.assertEqual(repaired[0]["name"], "main")
        self.assertEqual(repaired[0]["rank"], 3)
        self.assertEqual(repaired[0]["source"], "kept-extra")
        self.assertEqual(repaired[1]["points"], compact[1]["points"])
        self.assertEqual(compact, compact_before)
        self.assertEqual(detailed, detailed_before)

        compact_rev = [
            line("main", [(2, 0), (0, 0)]),
            line("tributary", [(1, 0.5), (1, 0.1005)]),
        ]
        detailed_rev = [
            line("main", [(2, 0), (1, 0.1), (0, 0)]),
            line("tributary", [(1, 0.5), (1, 0.1005)]),
        ]
        repaired_rev, stats_rev = atlas_junctions.repair_confluences(
            compact_rev, detailed_rev)
        self.assertEqual(stats_rev["added"], 1)
        self.assertEqual(repaired_rev[0]["points"],
                         [(2.0, 0.0), (1.0, 0.1), (0.0, 0.0)])

    def test_straight_supported_join_is_left_unchanged(self):
        compact = [
            line("main", [(0, 0), (2, 0)]),
            line("near", [(1, 0.5), (1, 0.003)]),
        ]
        detailed = copy.deepcopy(compact)
        repaired, stats = atlas_junctions.repair_confluences(
            compact, detailed)
        self.assertEqual(stats, {
            "supported": 1,
            "broken_before": 0,
            "broken_after": 0,
            "added": 0,
        })
        self.assertEqual(repaired, compact)

    def test_self_duplicates_and_near_parallel_are_not_supported(self):
        # A terminal endpoint near its own line is not evidence of a join.
        self_line = [line("self", [(0, 0), (2, 0), (2, 0.002), (0, 0.001)])]
        repaired, stats = atlas_junctions.repair_confluences(
            self_line, copy.deepcopy(self_line))
        self.assertEqual(stats["supported"], 0)
        self.assertEqual(stats["added"], 0)

        # A terminal coordinate occurring twice is a duplicate endpoint, not
        # an ambiguous confluence repair target.
        compact = [
            line("main", [(0, 0), (2, 0)]),
            line("t1", [(0, 1), (1, 0.1005)]),
            line("t2", [(2, 1), (1, 0.1005)]),
        ]
        detailed = [
            line("main", [(0, 0), (1, 0.1), (2, 0)]),
            line("t1", [(0, 1), (1, 0.1005)]),
            line("t2", [(2, 1), (1, 0.1005)]),
        ]
        repaired, stats = atlas_junctions.repair_confluences(
            compact, detailed)
        self.assertEqual(stats, {
            "supported": 0,
            "broken_before": 0,
            "broken_after": 0,
            "added": 0,
        })
        self.assertEqual(repaired, compact)

        # Near-by parallel lines whose finite segments do not reach the other
        # terminal endpoint are unsupported.
        compact = [
            line("a", [(0, 0), (1, 0)]),
            line("b", [(1.01, 0.003), (3, 0.003)]),
        ]
        repaired, stats = atlas_junctions.repair_confluences(
            compact, copy.deepcopy(compact))
        self.assertEqual(stats["supported"], 0)
        self.assertEqual(stats["added"], 0)

    def test_multiple_same_segment_anchors_and_repeated_coordinates(self):
        # Processing order is by gap, but output keeps along-line orientation.
        compact = [
            line("main", [(0, 0), (3, 0)]),
            line("t1", [(1, 1), (1, 0.0504)]),
            line("t2", [(2, 1), (2, 0.2004)]),
        ]
        detailed = [
            line("main", [(0, 0), (1, 0.05), (2, 0.2), (3, 0)]),
            line("t1", [(1, 1), (1, 0.0504)]),
            line("t2", [(2, 1), (2, 0.2004)]),
        ]
        repaired, stats = atlas_junctions.repair_confluences(
            compact, detailed)
        self.assertEqual(stats, {
            "supported": 2,
            "broken_before": 2,
            "broken_after": 0,
            "added": 2,
        })
        self.assertEqual(len(repaired[0]["points"]), 4)
        self.assertEqual(repaired[0]["points"][0], (0.0, 0.0))
        self.assertAlmostEqual(repaired[0]["points"][1][0], 1.0, places=3)
        self.assertAlmostEqual(repaired[0]["points"][1][1], 0.05, places=3)
        self.assertAlmostEqual(repaired[0]["points"][2][0], 2.0, places=3)
        self.assertAlmostEqual(repaired[0]["points"][2][1], 0.2, places=3)
        self.assertEqual(repaired[0]["points"][3], (3.0, 0.0))

        # Matching compact vertices must use ordered search so the second
        # occurrence of a repeated coordinate keeps its own station.
        compact = [
            line("loop", [(0, 0), (1, 0.1), (0, 0), (3, 0)]),
            line("trib", [(2, 1), (2, 0.1005)]),
        ]
        detailed = [
            line("loop", [(0, 0), (1, 0.1), (0, 0),
                          (2, 0.1), (3, 0)]),
            line("trib", [(2, 1), (2, 0.1005)]),
        ]
        repaired, stats = atlas_junctions.repair_confluences(
            compact, detailed)
        self.assertEqual(stats["added"], 1)
        self.assertEqual(stats["broken_after"], 0)
        self.assertEqual(repaired[0]["points"], [
            (0.0, 0.0), (1.0, 0.1), (0.0, 0.0),
            (2.0, 0.1), (3.0, 0.0)])

    def test_dateline_is_planar_and_new_long_jumps_are_rejected(self):
        # Wrapped longitudes would be 0.002 degrees apart, but planar distance
        # is nearly 360 degrees, so no join may be supported.
        compact = [
            line("east", [(179.999, -1), (179.999, 1)]),
            line("west", [(-179.999, -1), (-179.999, 1)]),
        ]
        repaired, stats = atlas_junctions.repair_confluences(
            compact, copy.deepcopy(compact))
        self.assertEqual(stats["supported"], 0)
        self.assertEqual(stats["added"], 0)

        # A valid planar chord recently simplified can receive a projection
        # that would make one new edge jump over 180 degrees; reject it.
        compact = [
            line("main", [(-100, 0), (70, 0)]),
            line("trib", [(-175, 1), (-175, 0.1005)]),
        ]
        detailed = [
            line("main", [(-100, 0), (-175, 0.1), (-50, 0), (70, 0)]),
            line("trib", [(-175, 1), (-175, 0.1005)]),
        ]
        repaired, stats = atlas_junctions.repair_confluences(
            compact, detailed)
        self.assertEqual(stats, {
            "supported": 1,
            "broken_before": 1,
            "broken_after": 1,
            "added": 0,
        })
        self.assertEqual(repaired, compact)

    def test_budget_prefers_largest_gaps_and_zero_budget(self):
        compact = [
            line("main", [(0, 0), (4, 0)]),
            line("t1", [(1, 1), (1, 0.0504)]),
            line("t2", [(2, 1), (2, 0.1504)]),
            line("t3", [(3, 1), (3, 0.2004)]),
        ]
        detailed = [
            line("main", [(0, 0), (1, 0.05), (2, 0.15),
                          (3, 0.2), (4, 0)]),
            line("t1", [(1, 1), (1, 0.0504)]),
            line("t2", [(2, 1), (2, 0.1504)]),
            line("t3", [(3, 1), (3, 0.2004)]),
        ]
        repaired, stats = atlas_junctions.repair_confluences(
            compact, detailed, max_extra=2)
        self.assertEqual(stats, {
            "supported": 3,
            "broken_before": 3,
            "broken_after": 1,
            "added": 2,
        })
        self.assertEqual(len(repaired[0]["points"]), 4)
        self.assertEqual(repaired[0]["points"][0], (0.0, 0.0))
        self.assertAlmostEqual(repaired[0]["points"][1][0], 2.0, places=3)
        self.assertAlmostEqual(repaired[0]["points"][1][1], 0.15, places=3)
        self.assertAlmostEqual(repaired[0]["points"][2][0], 3.0, places=3)
        self.assertAlmostEqual(repaired[0]["points"][2][1], 0.2, places=3)
        self.assertEqual(repaired[0]["points"][3], (4.0, 0.0))
        self.assertEqual(sum(
            len(item["points"]) - len(orig["points"])
            for item, orig in zip(repaired, compact)), 2)

        repaired_zero, stats_zero = atlas_junctions.repair_confluences(
            compact, detailed, max_extra=0)
        self.assertEqual(stats_zero, {
            "supported": 3,
            "broken_before": 3,
            "broken_after": 3,
            "added": 0,
        })
        self.assertEqual(repaired_zero, compact)

    def test_disturbance_is_recomputed_and_rejected(self):
        compact = [
            line("main", [(0, 0), (2, 0)]),
            line("broken", [(0.5, 1), (0.5, 0.2005)]),
            line("close", [(1.5, 1), (1.5, 0.001)]),
        ]
        detailed = [
            line("main", [(0, 0), (0.5, 0.2), (1.5, 0.0), (2, 0)]),
            line("broken", [(0.5, 1), (0.5, 0.2005)]),
            line("close", [(1.5, 1), (1.5, 0.001)]),
        ]
        repaired, stats = atlas_junctions.repair_confluences(
            compact, detailed)
        # Inserting the bend would repair one join but break the previously
        # close one; no net regression is accepted.
        self.assertEqual(stats, {
            "supported": 2,
            "broken_before": 1,
            "broken_after": 1,
            "added": 0,
        })
        self.assertEqual(repaired, compact)

    def test_alignment_tie_breaking_and_determinism(self):
        compact = [line("a", [(0, 0), (1, 0)])]
        with self.assertRaises(ValueError):
            atlas_junctions.repair_confluences(
                compact, compact + compact)
        with self.assertRaises(ValueError):
            atlas_junctions.repair_confluences(
                compact, [line("a", [(0, 0), (1, 0.1)])])
        with self.assertRaises(ValueError):
            atlas_junctions.repair_confluences(
                compact, [line("b", [(0, 0), (1, 0)])])
        with self.assertRaises(ValueError):
            atlas_junctions.repair_confluences(
                [{"name": "a", "rank": 1, "points": [(0, 0)]}],
                [{"name": "a", "rank": 1, "points": [(0, 0)]}])
        with self.assertRaises(ValueError):
            atlas_junctions.repair_confluences(
                [{"name": "a", "rank": 1, "points": [(0, 0), (0, float("nan"))]}],
                [{"name": "a", "rank": 1, "points": [(0, 0), (0, float("nan"))]}])
        for bad_extra in (-1, True, 1.5, "2"):
            with self.assertRaises(ValueError):
                atlas_junctions.repair_confluences(
                    compact, compact, max_extra=bad_extra)
        self.assertEqual(
            atlas_junctions.repair_confluences([], []),
            ([], {"supported": 0, "broken_before": 0,
                  "broken_after": 0, "added": 0}))

        # Identical detailed other lines tie deterministically to the lower
        # index.
        bend = 0.02
        compact_tie = [
            line("l0", [(0, 0), (2, 0)]),
            line("l1", [(0, 0), (2, 0)]),
            line("src", [(1, 1), (1, bend + 0.0005)]),
        ]
        detailed_tie = [
            line("l0", [(0, 0), (1, bend), (2, 0)]),
            line("l1", [(0, 0), (1, bend), (2, 0)]),
            line("src", [(1, 1), (1, bend + 0.0005)]),
        ]
        tie_before = copy.deepcopy((compact_tie, detailed_tie))
        first = atlas_junctions.repair_confluences(
            compact_tie, detailed_tie)
        second = atlas_junctions.repair_confluences(
            compact_tie, detailed_tie)
        self.assertEqual(first, second)
        self.assertEqual((compact_tie, detailed_tie), tie_before)
        repaired_tie, stats_tie = first
        self.assertEqual(stats_tie, {
            "supported": 1,
            "broken_before": 1,
            "broken_after": 0,
            "added": 1,
        })
        self.assertEqual(len(repaired_tie[0]["points"]), 3)
        self.assertEqual(repaired_tie[0]["points"][0], (0.0, 0.0))
        self.assertAlmostEqual(
            repaired_tie[0]["points"][1][0], 1.0, places=3)
        self.assertAlmostEqual(
            repaired_tie[0]["points"][1][1], bend, places=3)
        self.assertEqual(repaired_tie[0]["points"][2], (2.0, 0.0))
        self.assertEqual(repaired_tie[1], compact_tie[1])
        self.assertEqual(repaired_tie[2], compact_tie[2])


if __name__ == "__main__":
    unittest.main()
