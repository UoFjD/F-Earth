from pathlib import Path
import sys
import unittest

import shapely as sh

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from atlas_outlets import reconnect


class OutletTests(unittest.TestCase):
    reference = sh.box(-1, -1, 0, 1)
    reduced = sh.box(-1, -1, .12, 1)

    def connect(self, points, ref=None, coast=None):
        parts = [{"points": line} for line in points]
        result, report = reconnect(parts, parts, self.reference if ref is None else ref,
                                   self.reduced if coast is None else coast)
        return [r["points"] for r in result], report

    def test_lost_mouth_and_reversal(self):
        source = [[(-.5, 0), (0, 0)]]
        lines, report = self.connect(source)
        self.assertEqual(len(source[0]), 2)
        self.assertEqual(report, dict(added=1, routed=0, routed_segments=0, unresolved=0))
        self.assertGreater(lines[0][-1][0], .12)
        self.assertEqual(lines[0][:-1], source[0])
        self.assertEqual(self.connect([source[0][::-1]])[0], [lines[0][::-1]])

    def test_interior_end_junction_and_existing_outlet(self):
        for lines in ([[(0, 0), (-.5, -.1)], [(-.5, 0), (0, 0)]],
                      [[(-.5, 0), (-.04, 0)]], [[(-.5, 0), (.25, 0)]]):
            self.assertEqual(self.connect(lines)[0], lines)

    def test_bent_outlet_goes_around_original_land(self):
        ref = self.reference.union(sh.box(.04, -.12, .09, .12))
        shore = sh.box(-1, -1, .16, 1)
        original = {"points": [(-.5, 0), (0, 0)], "name": "test", "rank": 2}
        result, stats = reconnect([original], [original], ref, shore)
        self.assertEqual(result[0]["points"][:2], original["points"])
        self.assertEqual(stats["routed"], 1)
        self.assertEqual(stats["added"], 1)
        self.assertEqual(len(result), 1)
        self.assertFalse(sh.intersects(sh.LineString(result[0]["points"]), sh.box(.04, -.12, .09, .12)))
        self.assertLessEqual(stats["routed_segments"], 16)

    def test_no_shortcut_through_island_or_far_lake(self):
        river = [[(-.5, 0), (0, 0)]]
        island = sh.box(.055, -.95, .0551, .95)
        lines, stats = self.connect(river, self.reference.union(island))
        self.assertEqual(lines, river)
        self.assertEqual(stats["unresolved"], 1)
        self.assertEqual(self.connect(river, coast=sh.box(-1, -1, 1, 1))[0], river)
