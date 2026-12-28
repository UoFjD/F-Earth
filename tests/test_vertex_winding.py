"""Signed, half-open crossings in the experimental Atlas vertex compiler."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fast_winding as fw
import vertex_winding as vw
from test_fast_winding import evaluate


class VertexWindingTests(unittest.TestCase):
    def test_directed_corners_do_not_drop_lower_or_add_upper_bound(self):
        # At y=1 the outgoing and incoming thresholds trade order.
        for edges in [[(1, 0, 0, 1), (0, 1, 1, 2)], [(1, 2, 0, 1), (0, 1, 1, 0)]]:
            a = fw.winding_expression(edges, rebase=True)
            b = vw.winding_expression(iter(edges))
            for v in (0, .25, fw._prev32(1), 1, fw._next32(1), 1.75, 2):
                for u in (-1, 0, .25, .75, 1):
                    self.assertEqual(evaluate(a, u, v), evaluate(b, u, v))

    def test_pairs_across_different_runs_are_signed_and_balanced(self):
        a = [(0, 0, 2, 2), (-2, 2, 0, 0)]
        b = vw.winding_expression(a)
        self.assertIn("u>=", b)
        self.assertEqual(evaluate(b, 0, 1), 1)
        self.assertEqual(evaluate(b, 2, 1), 0)
        self.assertEqual(evaluate(b, -2, 1), 0)
        self.assertEqual(evaluate(b, 0, 2), 0)
        self.assertEqual(evaluate(b, -2, -1), 0)
        reverse = vw.winding_expression([(x1, y1, x, y) for x, y, x1, y1 in a])
        self.assertEqual(evaluate(reverse, 0, 1), -1)
        self.assertEqual(vw.winding_expression([]), "0")

    def test_vertex_tolerance_cannot_hide_distant_or_repeated_switches(self):
        low = fw._make_line(10, 0, 2, 0)
        far = fw._make_line(120, 0, 2, 1e8)
        close = fw._make_line(10+2**-19, 0, 2, 1)
        # The adverse latitude span of the steep line is tiny, but an
        # incorrect wedge could reach more than 100 degrees in longitude.
        self.assertFalse(vw._direction(vw._arm([far], [], True),
                                       vw._arm([low], [], True), 0))
        self.assertTrue(vw._direction(vw._arm([close], [], True),
                                      vw._arm([low], [], True), 0))
        kink = fw._make_line(16, 0, 2, -1)
        self.assertFalse(vw._direction(vw._arm([close, kink], ["min"], True),
                                       vw._arm([low], [], True), 0))

    def test_random_rings_match_legacy_and_retain_partial_bins(self):
        rng = np.random.default_rng(472)
        for _ in range(8):
            x, y = rng.uniform(-90, 90), rng.uniform(-65, 65)
            coords = [(x+np.cos(a), y+np.sin(a)) for a in np.linspace(.12, 6.24, 10)]
            edges = [(*a, *b) for a, b in zip(coords, coords[1:]+coords[:1])]
            a = fw.winding_expression(edges, rebase=True)
            b = vw.winding_expression(edges)
            for u, v in (rng.uniform(-2, 2, (16, 2)) + [x, y]).tolist():
                self.assertEqual(evaluate(a, u, v), evaluate(b, u, v))
        expr = vw.winding_expression([(0, 29, 1, 31), (1, 31, 0, 32)])
        self.assertEqual(evaluate(expr, -1, 30, lat0=30, ymin=-2, ymax=2), 1)
        self.assertEqual(evaluate(expr, -1, 30, lat0=80, ymin=-2, ymax=2), 0)

    def test_wrong_order_at_even_one_distant_ulp_keeps_gate(self):
        # The proof is inclusive at the lower endpoint and in both axes.
        line = fw._make_line(10, 0, 1, 0)
        a = vw._arm([line], [], True)
        edge = 10 + vw.VERTEX_RADIUS
        b = vw._arm([line._replace(x=edge)], [], True)
        too_far = vw._arm([line._replace(x=fw._next32(edge))], [], True)
        self.assertTrue(vw._ordered(b, a, 0, vw.VERTEX_RADIUS, 10, 0))
        self.assertFalse(vw._ordered(too_far, a, 0, 0, 10, 0))
        self.assertFalse(vw._ordered(b, a, 0, fw._next32(vw.VERTEX_RADIUS), 10, 0))

    def test_enclosure_contains_mixed_min_max_on_both_sides_of_zero(self):
        lines = [fw._make_line(x, 0, 1, m) for x, m in ((1, 2), (3, -1), (-5, 7))]
        arm = vw._arm(lines, ["min", "max"], True)
        for low, high in ((-91, 91), (-2, 0), (0, 1), (1, 90)):
            lower, upper = arm.bounds(low, high)
            for y in np.linspace(low, high, 101, dtype="f"):
                a, b, c = [fw._bounds(line, float(y)) for line in lines]
                for i in (0, 1):
                    crossing = max(min(a[i], b[i]), c[i])
                    self.assertLessEqual(lower, crossing)
                    self.assertGreaterEqual(upper, crossing)
