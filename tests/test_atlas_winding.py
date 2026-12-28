"""Bounds for Atlas' shared latitude origins, independent of the GIS source."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fast_winding as fw


class AtlasWindingTests(unittest.TestCase):
    def test_shared_origins_do_not_move_latitude_gates(self):
        edges = [(51.625, 21.25, 52.125, 22.25), (52.125, 22.25, 53.125, 23.25)]
        standard = fw.winding_expression(edges)
        fast = fw.winding_expression(edges, rebase=True)
        self.assertIn("51.625+(v-21.25)", standard)
        self.assertIn("41+v*0.5", fast)
        for expr in (fast, standard):
            self.assertIn("((v>=21.25)-(v>=23.25))*(u<max(", expr)
        self.assertEqual(fw.winding_expression(edges, rebase=False), standard)

    def test_cancellation_and_long_extrapolation_keep_safe_anchor(self):
        # A nearly horizontal shoreline can lose many tiles to cancellation.
        steep = fw._make_line(172.22, 54.1234, 54.12341, 540000.)
        self.assertEqual(fw._rebase(steep, steep.low, steep.high), steep)
        line = fw._make_line(-65, 11.22, 11.24, -40.125)
        self.assertEqual(fw._rebase(line, -30, 40), line)
        # Check the whole min/max envelope, including extrapolated pieces.
        self.assertNotEqual(fw._rebase(line, line.low, line.high).y, line.y)

    def test_float32_crossing_stays_within_a_fraction_of_a_tile(self):
        rng = np.random.default_rng(184)
        lines = [fw._make_line(rng.uniform(-179, 179), y, y + 0.3, s)
                 for y, s in zip(rng.uniform(-88, 88, 800), rng.normal(0, 5, 800))]
        moved = 0
        for line in lines:
            lo, hi = line.low - 0.125, line.high + 0.125
            after = fw._rebase(line, lo, hi)
            if after == line:
                continue
            moved += 1
            self.assertEqual(after[2:], line[2:])
            v = np.linspace(lo, hi, 129, dtype="f")

            def results(l):
                d = v - np.float32(l.y)
                split = d * np.float32(l.slope) + np.float32(l.x)
                fused = (d.astype(float) * l.slope + l.x).astype("f")
                return (split, fused)

            for old in results(line):
                for new in results(after):
                    self.assertLessEqual(float(np.max(abs(old - new))), 2 ** -15)
        self.assertGreater(moved, 700)


if __name__ == "__main__":
    unittest.main()
