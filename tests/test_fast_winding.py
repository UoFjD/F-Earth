from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fast_winding  # noqa: E402
import vector_coast  # noqa: E402


def evaluate(expression, u, v, *, scale=450.0, lat0=-42.88,
             ymin=-990000.0, ymax=990000.0):
    env = {
        "u": u, "v": v, "fe_lat0": lat0, "fe_scale": scale,
        "fe_ymin": ymin, "fe_ymax": ymax,
        "_if": lambda cond, yes, no: yes if cond else no,
        "max": max, "min": min,
    }
    return eval(expression.replace("if(", "_if("), {"__builtins__": {}}, env)


def legacy(edges, u, v):
    total = 0.0
    for x0, y0, x1, y1 in edges:
        slope = (x1 - x0) / (y1 - y0)
        total += ((v >= y0) - (v >= y1)) * (
            u < x0 + (v - y0) * slope)
    return total


class FastWindingTests(unittest.TestCase):
    def test_original_expression_and_iterable_unchanged(self):
        edge = (0.0, 0.0, 2.0, 1.0)
        expected = (
            "(((fe_lat >= 0.00000000000) - "
            "(fe_lat >= 1.00000000000)) * "
            "(fe_lon < (0.00000000000) + "
            "(fe_lat - (0.00000000000)) * (2.000000000000)))")
        self.assertEqual(vector_coast.winding_expression([edge]), expected)
        self.assertEqual(list(vector_coast._iter_winding_edges([edge])), [
            (0.0, 0.0, 2.0, 1.0, 2.0)])

    def test_single_edges_orientations_literals_and_compact_format(self):
        fast_up = fast_winding.winding_expression([(0.0, 0.0, 2.0, 1.0)])
        self.assertEqual(fast_up, (
            "if((fe_lat0 - fe_ymin / fe_scale >= (-0.1)) * "
            "(fe_lat0 - fe_ymax / fe_scale <= 1.1), "
            "((v>=0)-(v>=1))*(u<0+(v-0)*2), 0)"))
        self.assertNotIn("e-", fast_up.lower())
        for u, v in ((-0.5, 0.5), (0.5, 0.5), (1.5, 0.5), (0.5, 0.0)):
            self.assertEqual(evaluate(fast_up, u, v), legacy(
                [(0.0, 0.0, 2.0, 1.0)], u, v))
        down_edges = [(2.0, 1.0, 0.0, 0.0)]
        fast_down = fast_winding.winding_expression(down_edges)
        self.assertIn("((v>=1)-(v>=0))", fast_down)
        for u, v in ((0.5, 0.5), (1.5, 0.5)):
            self.assertEqual(evaluate(fast_down, u, v), legacy(
                down_edges, u, v))
            self.assertEqual(evaluate(fast_down, u, v),
                             -evaluate(fast_up, u, v))
        negative = fast_winding.winding_expression([(-1.0, -2.0, 3.0, 1.0)])
        self.assertIn("(-1)", negative)
        self.assertIn("(-2)", negative)
        self.assertIn("1.3333334", negative)
        vertical = fast_winding.winding_expression([(1.0, 0.0, 1.0, 2.0)])
        self.assertIn("1+(v-0)*0", vertical)

    def test_connected_increasing_decreasing_and_downward_runs(self):
        increasing = [(0.0, 0.0, 0.5, 1.0), (0.5, 1.0, 2.0, 2.0)]
        fast = fast_winding.winding_expression(increasing)
        self.assertIn("((v>=0)-(v>=2))*(u<max(", fast)
        for u, v in ((0.1, 0.25), (0.9, 0.75), (1.4, 1.25), (2.2, 1.75)):
            self.assertEqual(evaluate(fast, u, v), legacy(increasing, u, v))

        decreasing = [(0.0, 0.0, 2.0, 1.0), (2.0, 1.0, 3.0, 2.0)]
        fast = fast_winding.winding_expression(decreasing)
        self.assertIn("((v>=0)-(v>=2))*(u<min(", fast)
        for u, v in ((0.1, 0.25), (1.1, 0.75), (2.4, 1.25), (3.1, 1.75)):
            self.assertEqual(evaluate(fast, u, v), legacy(decreasing, u, v))

        downward = [(2.0, 2.0, 0.5, 1.0), (0.5, 1.0, 0.0, 0.0)]
        fast = fast_winding.winding_expression(downward)
        self.assertNotIn("((v>=0)-(v>=2))", fast)
        self.assertIn("((v>=1)-(v>=0))", fast)
        for u, v in ((0.1, 0.25), (0.9, 0.75), (1.4, 1.25), (2.2, 1.75)):
            self.assertEqual(evaluate(fast, u, v), legacy(downward, u, v))

        equal = [(0.0, 0.0, 1.0, 1.0), (1.0, 1.0, 2.0, 2.0)]
        fast = fast_winding.winding_expression(equal)
        self.assertNotIn("max(", fast)
        self.assertNotIn("min(", fast)
        self.assertEqual(fast.count("u<"), 2)

        mixed = [(0.0, 0.0, 0.0, 1.0), (0.0, 1.0, 2.0, 2.0),
                 (2.0, 2.0, 3.0, 3.0)]
        fast = fast_winding.winding_expression(mixed)
        self.assertEqual(fast.count("if("), 1)
        self.assertIn("u<min(max(", fast)
        self.assertIn("((v>=0)-(v>=3))", fast)
        for u, v in ((0.1, 0.25), (1.0, 1.5), (2.5, 2.5), (3.2, 2.9)):
            self.assertEqual(evaluate(fast, u, v), legacy(mixed, u, v))

        split = [(0.0, 0.0, 0.0, 1.0), (0.0, 1.0, 2.0, 2.0),
                 (2.0, 2.0, 3.5, 3.0)]
        fast = fast_winding.winding_expression(split)
        self.assertEqual(fast.count("u<"), 2)
        self.assertNotIn("u<min(max(", fast)
        for u, v in ((0.1, 0.25), (1.0, 1.5), (2.5, 2.5), (3.2, 2.9)):
            self.assertEqual(evaluate(fast, u, v), legacy(split, u, v))

        mixed_down = [(3.0, 3.0, 2.0, 2.0), (2.0, 2.0, 0.0, 1.0),
                      (0.0, 1.0, 0.0, 0.0)]
        fast = fast_winding.winding_expression(mixed_down)
        self.assertEqual(fast.count("if("), 1)
        self.assertIn("u<min(max(", fast)
        self.assertIn("((v>=3)-(v>=0))", fast)
        for u, v in ((0.1, 0.25), (1.0, 1.5), (2.5, 2.5), (3.2, 2.9)):
            self.assertEqual(evaluate(fast, u, v), legacy(mixed_down, u, v))

        paired = [(2.0, 0.0, 2.0, 1.0), (0.0, 1.0, 0.0, 0.0)]
        fast = fast_winding.winding_expression(paired)
        self.assertEqual(fast.count("((v>="), 1)
        self.assertIn("*((u<", fast)
        for u, v in ((0.5, 0.5), (1.0, 0.5), (2.5, 1.25)):
            self.assertEqual(evaluate(fast, u, v), legacy(paired, u, v))

    def test_disconnected_edges_bins_cross_band_overhang_and_guards(self):
        disconnected = [
            (0.0, 0.0, 1.0, 1.0), (1.0, 1.0, 2.0, 2.0),
            (5.0, 5.0, 6.0, 6.0),
        ]
        fast = fast_winding.winding_expression(disconnected)
        self.assertNotIn("max(", fast)
        self.assertNotIn("min(", fast)
        self.assertEqual(fast.count("u<"), 3)

        cross = [(0.0, 29.0, 1.0, 30.0), (1.0, 30.0, 4.0, 32.0)]
        fast = fast_winding.winding_expression(cross)
        self.assertEqual(fast.count("if("), 1)
        self.assertIn(">= 28.9", fast)
        self.assertIn("<= 32.1", fast)
        self.assertIn("u<max(", fast)

        two_bins = [(0.0, 0.0, 1.0, 1.0), (0.0, 31.0, 1.0, 32.0)]
        fast = fast_winding.winding_expression(two_bins)
        self.assertEqual(fast.count("if("), 2)
        self.assertIn(">= (-0.1)", fast)
        self.assertIn("<= 1.1", fast)
        self.assertIn(">= 30.9", fast)
        self.assertIn("<= 32.1", fast)

        negative_bin = fast_winding.winding_expression(
            [(0.0, -35.0, 1.0, -5.0)])
        self.assertIn(">= (-35.1)", negative_bin)
        self.assertIn("<= (-4.9)", negative_bin)

        edge = fast_winding.winding_expression([(0.0, 0.0, 2.0, 1.0)])
        self.assertEqual(evaluate(edge, 0.5, 0.5, scale=1.0, lat0=0.0,
                                  ymin=(0.0 - 0.5), ymax=(0.0 - 0.2)), 1.0)
        self.assertEqual(evaluate(edge, 0.5, 0.5, scale=1.0, lat0=0.0,
                                  ymin=(0.0 - (-0.5)),
                                  ymax=(0.0 - (-1.0))), 0.0)
        self.assertEqual(evaluate(edge, 0.5, 0.5, scale=1.0, lat0=0.0,
                                  ymin=(0.0 - 2.5), ymax=(0.0 - 1.5)), 0.0)

        full = fast_winding.winding_expression([(-180.0, -90.0, 180.0, 90.0)])
        self.assertIn("(-180)", full)
        self.assertIn("(-90)", full)
        self.assertIn("<= 90.1", full)
        self.assertNotIn("e-", full.lower())

    def test_adversarial_rounding_collapsed_and_group_cap(self):
        adversarial = [(0.0, 10.0, 0.2, 10.1),
                       (0.2, 10.1, 0.8, 10.2)]
        fast = fast_winding.winding_expression(adversarial)
        self.assertEqual(fast.count("u<"), 2)
        self.assertNotIn("max(", fast)
        self.assertNotIn("min(", fast)

        collapsed = [(0.0, 0.0, 1.0, 1e-12), (1.0, 1e-12, 2.0, 2.0)]
        fast = fast_winding.winding_expression(collapsed)
        self.assertEqual(fast.count("u<"), 2)
        self.assertIn("((v>=0)-(v>=0))", fast)

        edges, x, y = [], 0.0, 0.0
        for slope in range(1, 18):
            y1 = y + 0.001
            x1 = x + slope * 0.001
            edges.append((x, y, x1, y1))
            x, y = x1, y1
        with mock.patch.object(fast_winding, "_append_op", return_value="max"):
            fast = fast_winding.winding_expression(edges)
        self.assertEqual(fast.count("u<"), 2)
        self.assertEqual(fast.count("max("), 15)

    def test_empty_invalid_fail_closed_and_determinism(self):
        self.assertEqual(fast_winding.winding_expression([]), "0")
        edges = [(0.0, 0.0, 2.0, 1.0), (3.0, 1.0, 4.0, 2.0)]
        first = fast_winding.winding_expression(edges)
        second = fast_winding.winding_expression(iter(edges))
        self.assertEqual(first, second)
        self.assertEqual(edges, [(0.0, 0.0, 2.0, 1.0),
                                 (3.0, 1.0, 4.0, 2.0)])

        invalid = [
            None, "bad", 3, [()], [(0.0, 0.0, 1.0)],
            [(0.0, 0.0, 1.0, 0.0)],
            [(0.0, float("nan"), 1.0, 1.0)],
            [(0.0, 0.0, 181.0, 1.0)],
        ]
        for bad in invalid:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError) as coast_error:
                    vector_coast.winding_expression(bad)
                with self.assertRaises(ValueError) as fast_error:
                    fast_winding.winding_expression(bad)
                self.assertEqual(fast_error.exception.args,
                                 coast_error.exception.args)
        with self.assertRaisesRegex(ValueError, "finite"):
            fast_winding.winding_expression([(0.0, 0.0, 1.0, 1e-39)])


if __name__ == "__main__":
    unittest.main()
