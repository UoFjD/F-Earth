import copy
import json
import math
from pathlib import Path
import re
import sys
import unittest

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
            "fe_rivers_on": 0.0, "fe_canals_on": 0.0,
            "fe_fords_on": 0.0, "x": 0.0, "y": 0.0,
        }
        base.update(env)

        def clamp(value, low, high):
            return min(high, max(low, value))

        def seg(px, py, ax, ay, ux, uy, a, b):
            dx, dy = px - ax, py - ay
            t = clamp(dx * a + dy * b, 0.0, 1.0)
            ex, ey = dx - t * ux, dy - t * uy
            return ex * ex + ey * ey

        functions = {
            "_if": lambda cond, yes, no: yes if cond else no,
            "min": min, "max": max, "clamp": clamp, "abs": abs,
            "floor": math.floor, "sqrt": math.sqrt, "seg": seg,
            "basis_noise": lambda *args: 0.0,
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
        self.assertNotIn("local_functions", text)
        model = Model(text)
        for name in ("fe_river_x", "fe_river_y", "fe_river_cut",
                     "fe_canal_cut", "fe_water_cut"):
            self.assertEqual(model.value(name), 100.0)
        self.assertEqual(model.value("fe_ford_mask"), 0.0)

        tiny = [{"rank": 1, "points": [(0, 0), (1e-8, 0)]}]
        neutral = atlas_water.emit_waterways(tiny, [])
        self.assertNotIn("seg(", neutral)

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
        self.assertEqual(text.count("seg("), 9)
        self.assertEqual(sum(item["seg_fn"] for item in prototypes.values()),
                         5)
        for name in ("fe_river_main_h", "fe_river_main_v",
                     "fe_river_minor_h", "fe_river_minor_v",
                     "fe_canal_dist"):
            self.assertIn(name, prototypes)
            self.assertTrue(prototypes[name]["seg_fn"])
        for name in ("fe_river_main_h", "fe_river_main_v",
                     "fe_river_minor_h", "fe_river_minor_v"):
            self.assertEqual(prototypes[name]["locals"], {
                "X": "fe_bend_fe_lon", "Y": "fe_bend_fe_lat"})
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
        self.assertIn("fe_canals_on > 0.5",
                      prototypes["fe_canal_cut"]["expression"])
        self.assertIn("fe_rivers_on > 0.5",
                      prototypes["fe_river_cut"]["expression"])

    def test_both_orientations_fords_and_gate_dependencies(self):
        rivers = [
            {"rank": 1, "points": [(0, 0), (2, 0)]},
            {"rank": 1, "points": [(5, 10), (5, 12)]},
        ]
        canals = [{"points": [(0, 0), (0, 2)]}]
        text = atlas_water.emit_waterways(rivers, canals)
        model = Model(text)
        base = dict(fe_scale=270.0, fe_rivers_on=1.0, fe_canals_on=1.0,
                    fe_fords_on=1.0, x=0.0, y=0.0)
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

        self.assertEqual(model.value(
            "fe_ford_mask", **dict(horizontal, fe_fords_on=0.0)), 0.0)
        self.assertEqual(model.value(
            "fe_ford_mask", **dict(horizontal, fe_rivers_on=0.0)), 0.0)
        self.assertEqual(model.value(
            "fe_river_cut", **dict(horizontal, fe_rivers_on=0.0)), 100.0)
        self.assertEqual(model.value(
            "fe_water_cut", **dict(horizontal, fe_rivers_on=0.0,
                                   fe_canals_on=0.0)), 100.0)

        # Canal is active at the shared point and suppresses the ford there.
        overlap = dict(base, fe_lon=0.0, fe_lat=0.0,
                       fe_bend_fe_lon=0.0, fe_bend_fe_lat=0.0)
        self.assertEqual(model.value("fe_ford_mask", **overlap), 0.0)
        self.assertLess(model.value("fe_canal_cut", **overlap), 0.0)
        self.assertEqual(model.value(
            "fe_ford_mask", **dict(overlap, fe_canals_on=0.0)), 1.0)
        self.assertEqual(model.value(
            "fe_canal_cut", **dict(overlap, fe_canals_on=0.0)), 100.0)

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
