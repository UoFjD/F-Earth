import copy
import json
import math
from pathlib import Path
import re
import sys
import unittest

from shapely.geometry import LineString, Point

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import atlas_water  # noqa: E402
import terra_segments as ts  # noqa: E402

_PROTO = re.compile(
    r'^  \{\n    type = "noise-expression",\n    name = "([^"]+)",\n'
    r'    expression = "((?:\\.|[^"])*)",\n(.*?)^  \},',
    re.M | re.S)
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def parse_prototypes(text):
    assert text.startswith("data:extend({\n")
    assert text.endswith("})\n")
    prototypes = {}
    for name, escaped, body in _PROTO.findall(text):
        expression = json.loads('"' + escaped + '"')
        locals_ = {}
        if "local_expressions = {" in body:
            block = body.split("local_expressions = {", 1)[1]
            block = block.split("\n    },", 1)[0]
            for line in block.splitlines():
                line = line.strip()
                if not line:
                    continue
                key, quoted = line.split(" = ", 1)
                locals_[key] = json.loads(quoted.rstrip(","))
        prototypes[name] = {
            "expression": expression, "locals": locals_,
            "body": body, "seg_fn": ts.SEG_FN in body,
            "axis_fn": ts.AXIS_SEG_FN in body,
        }
    return prototypes


class Model:
    def __init__(self, text):
        self.prototypes = parse_prototypes(text)

    def value(self, name, **env):
        cache = {}
        base = {
            "map_seed": 42, "fe_scale": 270.0, "fe_lon": 0.0, "fe_lat": 0.0,
            "fe_bend_fe_lon": 0.0, "fe_bend_fe_lat": 0.0,
            "x": 0.0, "y": 0.0,
        }
        base.update(env)

        def clamp(value, low, high):
            return min(high, max(low, value))

        def seg(px, py, ax, ay, ux, uy, a, b):
            dx, dy = px - ax, py - ay
            t = clamp(dx * a + dy * b, 0.0, 1.0)
            ex, ey = dx - t * ux, dy - t * uy
            return ex * ex + ey * ey

        def axis_seg(px, py, ax, ay, m, lo, hi, fac):
            dx, dy = px - ax, py - ay
            p = dx + m * dy
            along = p - clamp(p, lo, hi)
            off = dy - m * dx
            return (along * along + off * off) * fac

        functions = {
            "_if": lambda cond, yes, no: yes if cond else no,
            "min": min, "max": max, "clamp": clamp, "abs": abs,
            "floor": math.floor, "sqrt": math.sqrt, "seg": seg,
            "axis_seg": axis_seg, "basis_noise": lambda *args: 0.0,
        }

        def evaluate_text(expression, scope):
            local = dict(scope)
            for token in set(_IDENT.findall(expression)):
                if token in self.prototypes and token not in local:
                    local[token] = prototype(token)
            code = expression.replace("if(", "_if(").replace("^", "**")
            return eval(code, {"__builtins__": {}, **functions}, local)

        def prototype(name):
            if name in cache:
                return cache[name]
            item = self.prototypes[name]
            scope = dict(base)
            for key, expression in item["locals"].items():
                scope[key] = evaluate_text(expression, scope)
            value = evaluate_text(item["expression"], scope)
            cache[name] = value
            return value

        return prototype(name)


def parse_function(text):
    parameter_text = re.search(r"parameters = \{([^}]*)\}", text).group(1)
    parameters = re.findall(r'"([^"]+)"', parameter_text)
    expression = json.loads(
        re.search(r'expression = ("(?:\\.|[^"])*")', text).group(1))
    local_block = text.split("local_expressions = {", 1)[1]
    local_pairs = re.findall(
        r'([A-Za-z_][A-Za-z0-9_]*) = ("(?:\\.|[^"])*")', local_block)
    local_pairs = [(key, json.loads(value)) for key, value in local_pairs]

    def function(*arguments):
        environment = dict(zip(parameters, arguments))
        functions = {"clamp": lambda value, low, high: max(
            low, min(high, value))}
        for key, value in local_pairs:
            environment[key] = eval(
                value, {"__builtins__": {}, **functions}, environment)
        return eval(
            expression, {"__builtins__": {}, **functions}, environment)

    return function


def evaluate_call(call, function, frame):
    name, arguments = call.split("(", 1)
    values = []
    for argument in arguments[:-1].split(", "):
        values.append(frame[argument] if argument in frame
                      else float(argument))
    return function(*values)


def river(rank, points):
    return {"rank": rank, "points": list(points), "name": "fixture"}


class AtlasWaterTests(unittest.TestCase):
    def test_neutral_inputs_structure_and_determinism(self):
        self.assertEqual(atlas_water.emit_waterways([], []),
                         atlas_water.emit_waterways([], []))
        text = atlas_water.emit_waterways([], [])
        prototypes = parse_prototypes(text)
        self.assertTrue({
            "fe_river_x", "fe_river_y", "fe_river_cut", "fe_canal_cut",
            "fe_water_cut", "fe_ford_mask",
        } <= set(prototypes))
        self.assertNotIn("seg(", text)
        self.assertNotIn("axis_seg(", text)
        self.assertNotIn("local_functions", text)
        for token in ("fe_rivers_on", "fe_canals_on", "fe_fords_on"):
            self.assertNotIn(token, text)
        self.assertEqual(prototypes["fe_river_cut"]["expression"], "100")
        self.assertEqual(prototypes["fe_canal_cut"]["expression"], "100")
        self.assertEqual(prototypes["fe_water_cut"]["expression"], "100")
        self.assertEqual(prototypes["fe_ford_mask"]["expression"], "0")
        model = Model(text)
        for name in ("fe_river_x", "fe_river_y", "fe_river_cut",
                     "fe_canal_cut", "fe_water_cut"):
            self.assertEqual(model.value(name), 100.0)
        self.assertEqual(model.value("fe_ford_mask"), 0.0)

        tiny = [{"rank": 1, "points": [(0, 0), (1e-8, 0)]}]
        neutral = atlas_water.emit_waterways(tiny, [])
        self.assertNotIn("seg(", neutral)
        self.assertNotIn("axis_seg(", neutral)

    def test_grouping_sharing_widths_and_no_input_mutation(self):
        rivers = [
            {"rank": 1, "name": "r1", "points": [(0, 0), (2, 0)]},
            {"rank": 2, "name": "r2", "points": [(5, 0), (5, 2)]},
            {"rank": 3, "name": "r3", "points": [(10, 10), (10.2, 11)]},
            {"rank": 4, "name": "r4", "points": [(20, 20), (22, 20)]},
            {"rank": 1, "name": "r5", "points": [(0, 5), (1, 5), (2, 5.2)]},
        ]
        canals = [
            {"name": "c1", "points": [(0, 0), (1, 0), (1, 1)]},
            {"name": "c2", "points": [(-5, 0), (-4, 0)], "meta": 42},
        ]
        rivers_before = copy.deepcopy(rivers)
        canals_before = copy.deepcopy(canals)
        text = atlas_water.emit_waterways(rivers, canals)
        self.assertEqual(text, atlas_water.emit_waterways(rivers, canals))
        self.assertEqual(rivers, rivers_before)
        self.assertEqual(canals, canals_before)
        prototypes = parse_prototypes(text)
        self.assertEqual(text.count("axis_seg("), 6)
        self.assertEqual(len(re.findall(r"(?<!axis_)seg\(", text)), 3)
        self.assertEqual(sum(item["axis_fn"] for item in prototypes.values()),
                         4)
        self.assertEqual(sum(item["seg_fn"] for item in prototypes.values()),
                         1)
        for name in ("fe_river_main_h", "fe_river_main_v",
                     "fe_river_minor_h", "fe_river_minor_v",
                     "fe_canal_dist"):
            self.assertIn(name, prototypes)
        for name in ("fe_river_main_h", "fe_river_main_v",
                     "fe_river_minor_h", "fe_river_minor_v"):
            self.assertTrue(prototypes[name]["axis_fn"])
            self.assertFalse(prototypes[name]["seg_fn"])
            self.assertEqual(prototypes[name]["locals"], {
                "X": "fe_bend_fe_lon", "Y": "fe_bend_fe_lat"})
        self.assertTrue(prototypes["fe_canal_dist"]["seg_fn"])
        self.assertFalse(prototypes["fe_canal_dist"]["axis_fn"])
        self.assertEqual(prototypes["fe_canal_dist"]["locals"], {
            "XP": "fe_lon", "YP": "fe_lat"})
        self.assertEqual(text.count("basis_noise("), 1)
        self.assertIn("(fe_scale / 270) ^ 0.75",
                      prototypes["fe_water_scale"]["expression"])
        self.assertIn("4.5", prototypes["fe_river_main_width"]["expression"])
        self.assertIn("2.75", prototypes["fe_river_minor_width"]["expression"])
        self.assertIn("1.5, 24",
                      prototypes["fe_river_main_width"]["expression"])
        self.assertIn("sqrt(fe_river_main_h)",
                      prototypes["fe_river_x"]["expression"])
        self.assertIn("fe_river_minor_width",
                      prototypes["fe_river_x"]["expression"])
        self.assertIn("sqrt(fe_river_minor_v)",
                      prototypes["fe_river_y"]["expression"])
        self.assertIn("fe_river_main_width",
                      prototypes["fe_river_y"]["expression"])
        for name in ("fe_river_x", "fe_river_y", "fe_river_cut",
                     "fe_canal_cut", "fe_water_cut", "fe_ford_mask"):
            self.assertNotIn("seg(", prototypes[name]["expression"])
        self.assertEqual(
            prototypes["fe_water_cut"]["expression"],
            "min(fe_river_cut, fe_canal_cut)")
        self.assertEqual(
            prototypes["fe_river_cut"]["expression"],
            "max(-2.8, min(fe_river_x, fe_river_y))")
        self.assertEqual(
            prototypes["fe_canal_cut"]["expression"],
            "max(-2.8, sqrt(fe_canal_dist) * fe_scale - "
            "clamp(4.0 * fe_water_scale, 1.5, 24))")
        self.assertEqual(
            prototypes["fe_ford_mask"]["expression"],
            "if((min(fe_river_x, fe_river_y) < 0) * "
            "(fe_canal_cut >= 0), if(fe_river_x <= fe_river_y, fx, fy), 0)")
        for token in ("fe_rivers_on", "fe_canals_on", "fe_fords_on"):
            self.assertNotIn(token, text)

    def test_axis_segment_projection_matches_shapely_across_edges(self):
        for fragment in (
                'parameters = {"px", "py", "ax", "ay", "m", "lo", "hi", "fac"}',
                'expression = "(along * along + off * off) * fac"',
                'dx = "px - ax"', 'dy = "py - ay"', 'p = "dx + m * dy"',
                'along = "p - clamp(p, lo, hi)"', 'off = "dy - m * dx"'):
            self.assertIn(fragment, ts.AXIS_SEG_FN)
        function = parse_function(ts.AXIS_SEG_FN)
        segments = [
            ((2.0, 1.0), (-3.0, -1.5)),
            ((1.0, 2.0), (1.2, 7.0)),
            ((0.0, 0.0), (5.0, 0.0)),
            ((0.0, 0.0), (0.0, 5.0)),
            ((0.0, 0.0), (2.0, 2.0)),
            ((2.0, 2.0), (0.0, 0.0)),
            ((0.0, 0.0), (2.0, -2.0)),
            ((0.0, 0.0), (1e-5, 0.0)),
            ((0.0, 0.0), (1e-5, 1e-5)),
        ]
        for start, end in segments:
            call = ts.axis_seg_call(start, end, "river")
            self.assertEqual(call, ts.axis_seg_call(start, end, "river"))
            self.assertTrue(call.startswith(
                ("axis_seg(X, Y, ", "axis_seg(Y, X, ")))
            arguments = call[len("axis_seg("):-1].split(", ")
            m = float(arguments[4])
            lo, hi = float(arguments[5]), float(arguments[6])
            fac = float(arguments[7])
            self.assertLessEqual(abs(m), 1.0)
            self.assertLessEqual(lo, 0.0)
            self.assertGreaterEqual(hi, 0.0)
            self.assertAlmostEqual(fac, 1.0 / (1.0 + m * m), places=6)
            reverse = ts.axis_seg_call(end, start, "river")
            self.assertEqual(reverse,
                             ts.axis_seg_call(end, start, "river"))
            dx, dy = end[0] - start[0], end[1] - start[1]
            midpoint = ((start[0] + end[0]) / 2.0,
                        (start[1] + end[1]) / 2.0)
            before = (start[0] - dx, start[1] - dy)
            after = (end[0] + dx, end[1] + dy)
            normal = (midpoint[0] - dy * 0.3, midpoint[1] + dx * 0.3)
            line = LineString([start, end])
            for point in (start, end, midpoint, before, after, normal):
                expected = line.distance(Point(point)) ** 2
                frame = {"X": point[0], "Y": point[1]}
                got = evaluate_call(call, function, frame)
                got_reverse = evaluate_call(reverse, function, frame)
                tolerance = max(1e-10, expected * 1e-6 + 1e-9)
                self.assertAlmostEqual(got, expected, delta=tolerance)
                self.assertAlmostEqual(got_reverse, expected, delta=tolerance)

        # Near-vertical segments swap the frame axes and anchor order, while
        # preserving the original start endpoint (never the end endpoint).
        vertical_call = ts.axis_seg_call(
            (1.0, 2.0), (1.2, 7.0), "river")
        self.assertTrue(vertical_call.startswith("axis_seg(Y, X, "))
        vertical = vertical_call.split(", ")
        self.assertEqual(vertical[2:5], ["2", "1", "0.04"])
        negative = ts.axis_seg_call(
            (2.0, 1.0), (-3.0, -1.5), "river").split(", ")
        self.assertEqual(negative[2:5], ["2", "1", "0.5"])
        self.assertTrue(ts.axis_seg_call(
            (0, 0), (2, 0), "passage").startswith("axis_seg(XP, YP, "))

        for a, b in (
                ((0.0, 0.0), (0.0, 0.0)),
                ((1.0, 2.0), (1.0, 2.0)),
                ((0.0, 0.0), (9e-7, 0.0)),
                ((1.0, 2.0), (1.0 + 1e-7, 2.0))):
            self.assertIsNone(ts.axis_seg_call(a, b, "river"))
            self.assertIsNone(ts.seg_call(a, b, "river"))
        tiny = ts.axis_seg_call((0.0, 0.0), (1.5e-6, 0.0), "river")
        self.assertIsNotNone(tiny)
        self.assertAlmostEqual(
            evaluate_call(tiny, function, {"X": 1.5e-6, "Y": 0.0}),
            0.0, delta=1e-12)
        self.assertAlmostEqual(
            evaluate_call(tiny, function, {"X": -2e-6, "Y": 0.0}),
            (2e-6) ** 2, delta=1e-12)

    def test_both_orientations_fords_and_canal_precedence(self):
        rivers = [
            {"rank": 1, "points": [(0, 0), (2, 0)]},
            {"rank": 1, "points": [(5, 10), (5, 12)]},
        ]
        canals = [{"points": [(0, 0), (0, 2)]}]
        text = atlas_water.emit_waterways(rivers, canals)
        model = Model(text)
        base = dict(fe_scale=270.0, x=0.0, y=0.0)
        inside_delta = 1.0 / 270.0

        horizontal = dict(base, fe_lon=0.8, fe_lat=inside_delta,
                          fe_bend_fe_lon=0.8, fe_bend_fe_lat=inside_delta)
        self.assertLess(model.value("fe_river_x", **horizontal), 0.0)
        self.assertGreater(model.value("fe_river_y", **horizontal), 0.0)
        self.assertLess(model.value("fe_river_cut", **horizontal), 0.0)
        self.assertEqual(model.value("fe_ford_mask", **horizontal), 1.0)
        self.assertEqual(model.value(
            "fe_ford_mask", **dict(horizontal, fe_lon=1.3)), 0.0)

        vertical = dict(base, fe_lon=5.0, fe_lat=10.0,
                        fe_bend_fe_lon=5.0, fe_bend_fe_lat=10.0)
        self.assertGreater(model.value("fe_river_x", **vertical), 0.0)
        self.assertLess(model.value("fe_river_y", **vertical), 0.0)
        self.assertEqual(model.value("fe_ford_mask", **vertical), 1.0)
        self.assertEqual(model.value(
            "fe_ford_mask", **dict(vertical, fe_lat=10.5)), 0.0)

        # Canal geometry is active at the shared point and suppresses the ford.
        overlap = dict(base, fe_lon=0.0, fe_lat=0.0,
                       fe_bend_fe_lon=0.0, fe_bend_fe_lat=0.0)
        river_cut = model.value("fe_river_cut", **overlap)
        canal_cut = model.value("fe_canal_cut", **overlap)
        self.assertEqual(model.value("fe_ford_mask", **overlap), 0.0)
        self.assertLess(canal_cut, 0.0)
        self.assertEqual(
            model.value("fe_water_cut", **overlap),
            min(river_cut, canal_cut))

        # A canal-only layer keeps the other cuts neutral and has no fords.
        canal_text = atlas_water.emit_waterways([], canals)
        canal_model = Model(canal_text)
        for token in ("fe_rivers_on", "fe_canals_on", "fe_fords_on"):
            self.assertNotIn(token, canal_text)
        self.assertEqual(canal_model.value("fe_river_x", **overlap), 100.0)
        self.assertEqual(canal_model.value("fe_river_cut", **overlap), 100.0)
        self.assertEqual(canal_model.value("fe_ford_mask", **overlap), 0.0)
        canal_only = canal_model.value("fe_canal_cut", **overlap)
        self.assertLess(canal_only, 0.0)
        self.assertEqual(
            canal_model.value("fe_water_cut", **overlap), canal_only)

    def test_invalid_inputs_fail_closed(self):
        bad_rivers = [
            None, 3, [None], [{}],
            [{"rank": 0, "points": [(0, 0), (1, 1)]}],
            [{"rank": 5, "points": [(0, 0), (1, 1)]}],
            [{"rank": True, "points": [(0, 0), (1, 1)]}],
            [{"rank": 1, "points": [(0, 0)]}],
            [{"rank": 1, "points": [(0, 0), (0, 0)]}],
            [{"rank": 1, "points": [(0, float("nan")), (1, 1)]}],
            [{"rank": 1, "points": [(0, 0), (float("inf"), 1)]}],
            [{"rank": 1, "points": [(0, 0), (181, 1)]}],
            [{"rank": 1, "points": [(179, 0), (-179, 1)]}],
        ]
        for bad in bad_rivers:
            with self.subTest(rivers=bad):
                with self.assertRaises(ValueError):
                    atlas_water.emit_waterways(bad, [])
        bad_canals = [
            None, 3, [None],
            [{"points": [(0, 0)]}],
            [{"points": [(0, 0), (0, 0)]}],
            [{"points": [(0, 0), (1, float("nan"))]}],
            [{"points": [(179, 0), (-179, 0)]}],
        ]
        for bad in bad_canals:
            with self.subTest(canals=bad):
                with self.assertRaises(ValueError):
                    atlas_water.emit_waterways([], bad)


if __name__ == "__main__":
    unittest.main()
