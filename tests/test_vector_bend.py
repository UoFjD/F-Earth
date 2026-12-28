import json
import math
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import emit_earth  # noqa: E402
import fast_winding  # noqa: E402
import vector_coast  # noqa: E402

_STAGES = (
    ("0.63 / vg", "0.021 / vg"),
    ("0.165 / vg", "0.011 / vg"),
    ("0.05 / vg", "0.0036 / vg"),
    ("min(0.019, 7 / fe_scale)", "min(0.001, 0.43 / fe_scale)"),
)
_NAMES = (
    ("fe_bend_u1", "fe_bend_v1"),
    ("fe_bend_u2", "fe_bend_v2"),
    ("fe_bend_u3", "fe_bend_v3"),
    ("fe_bend_fe_lon", "fe_bend_fe_lat"),
)
_VECTOR_LOCALS = {
    "vector_period": "360 * fe_scale",
    "vector_x": (
        "floor(x) - vector_period * floor(floor(x) / vector_period + 0.5)"),
    "vector_lon_raw": "fe_lon0 + vector_x / fe_scale",
}
_PROTOTYPE = re.compile(
    r'  \{\n    type = "noise-expression",\n    name = "([^"]+)",\n'
    r'    expression = "((?:\\.|[^"])*)",\n    local_expressions = \{\n'
    r'(.*?)\n    \},\n  \},', re.S)


def _locals(block):
    section = block.split("local_expressions = {", 1)[1]
    section = section.split("\n    },", 1)[0]
    result = {}
    for line in section.splitlines():
        line = line.strip()
        if not line:
            continue
        key, quoted = line.split(" = ", 1)
        result[key] = json.loads(quoted.rstrip(","))
    return result


def _prototypes(prefix):
    assert prefix.startswith("data:extend({\n")
    assert prefix.endswith("})\n")
    found = _PROTOTYPE.findall(prefix)
    prototypes = []
    for name, escaped, body in found:
        prototypes.append({
            "name": name,
            "expression": json.loads('"' + escaped + '"'),
            "locals": _locals(
                "local_expressions = {\n" + body + "\n    },"),
        })
    return prototypes


class VectorBendExportTests(unittest.TestCase):
    def setUp(self):
        self.width = 64
        self.height = 32
        self.edges = [(0.0, 0.0, 1.0, 1.0), (-1.0, 2.0, 0.5, 3.0)]
        self.digest = "abc123"
        self.coarse = [(1, 0, 0, 0.5), (2, 1, 1, -0.25)]

    def emit(self, **kwargs):
        return emit_earth.emit_vector_lua(
            self.width, self.height, len(self.edges), self.digest,
            self.coarse, self.edges, **kwargs)

    def test_default_export_is_unmodified_and_bent_does_not_leak(self):
        default = self.emit()
        self.assertEqual(default, self.emit(bent=False))
        self.assertTrue(default.startswith("return {\n"))
        for token in ("data:extend", "fe_bend_", "basis_noise",
                      "vfade", "vu =", "vv =", "vg ="):
            self.assertNotIn(token, default)
        fine = default.split("  coarse = {", 1)[0]
        fine_locals = _locals(fine)
        expected = dict(_VECTOR_LOCALS)
        expected["fe_lon"] = (
            "vector_lon_raw - 360 * floor((vector_lon_raw + 180) / 360)")
        expected["vector_winding"] = vector_coast.winding_expression(
            self.edges)
        self.assertEqual(fine_locals, expected)
        self.assertEqual(list(fine_locals), [
            "vector_period", "vector_x", "vector_lon_raw", "fe_lon",
            "vector_winding",
        ])
        self.assertIn('expression = "2 * (vector_winding > 0) - 1",', fine)
        bent = self.emit(bent=True)
        self.assertNotEqual(bent, default)
        self.assertEqual(self.emit(), default)
        legacy_vector = emit_earth.emit_lua(
            self.width, self.height, len(self.edges), self.digest, [],
            self.coarse, vector_edges=self.edges)
        self.assertEqual(legacy_vector, default)
        self.assertNotIn("data:extend", legacy_vector)
        plain = emit_earth.emit_lua(
            4, 2, 1, "d", [(1, 0, 0, 1.0)], [(1, 0, 0, 0.5)])
        self.assertNotIn("data:extend", plain)
        self.assertNotIn("fe_bend_", plain)

    def test_sequential_warp_prototypes_locals_and_wrap_safety(self):
        default = self.emit()
        text = self.emit(bent=True)
        prefix, suffix = text.split("return {", 1)
        prototypes = _prototypes(prefix)
        expected_names = [name for pair in _NAMES for name in pair]
        self.assertEqual(len(prototypes), 8)
        self.assertEqual(prefix.count('type = "noise-expression"'), 8)
        self.assertEqual(prefix.count("\n  },\n"), 8)
        self.assertEqual([item["name"] for item in prototypes],
                         expected_names)
        expected_locals = dict(_VECTOR_LOCALS)
        expected_locals.update({
            "vu": "vector_lon_raw - 360 * floor((vector_lon_raw + 180) / 360)",
            "vv": "fe_lat0 - floor(y) / fe_scale",
            "vfade": "clamp(min(180 - abs(vu), 90 - abs(vv)) / 0.5, 0, 1)",
            "vg": "max(1, fe_scale / 900)",
        })
        for item in prototypes:
            self.assertEqual(item["locals"], expected_locals)
            self.assertEqual(list(item["locals"]), [
                "vector_period", "vector_x", "vector_lon_raw", "vu",
                "vv", "vfade", "vg",
            ])
            self.assertIn("floor(x)", item["locals"]["vector_x"])
            self.assertLess(item["locals"]["vector_x"].index("floor(x)"),
                            item["locals"]["vector_x"].index("+ 0.5"))

        fine = suffix.split("  coarse = {", 1)[0]
        self.assertEqual(_locals(fine), {
            "fe_lon": "fe_bend_fe_lon",
            "fe_lat": "fe_bend_fe_lat",
            "vector_winding": vector_coast.winding_expression(self.edges),
        })
        self.assertEqual(list(_locals(fine)),
                         ["fe_lon", "fe_lat", "vector_winding"])
        self.assertIn('expression = "2 * (vector_winding > 0) - 1",', fine)
        self.assertEqual(suffix.split("  coarse = {", 1)[1],
                         default.split("  coarse = {", 1)[1])
        for token in ("vu =", "vv =", "vfade =", "vg =",
                      "vector_period =", "basis_noise"):
            self.assertNotIn(token, suffix)

        # Numeric sanity for the emitted wrap and seam/pole fade formula.
        for longitude in (180.0, 540.0, -180.0, -540.0):
            wrapped = longitude - 360 * math.floor((longitude + 180) / 360)
            self.assertEqual(abs(wrapped), 180.0)
            fade = min(180 - abs(wrapped), 90) / 0.5
            self.assertEqual(max(0.0, min(1.0, fade)), 0.0)
        self.assertEqual(
            max(0.0, min(1.0, min(180 - 90, 90 - 90) / 0.5)), 0.0)
        self.assertEqual(
            max(0.0, min(1.0, min(180 - 0, 90 - 0) / 0.5)), 1.0)

    def test_sequential_stage_wiring_limits_and_eight_basis_calls(self):
        text = self.emit(bent=True)
        prefix, suffix = text.split("return {", 1)
        prototypes = _prototypes(prefix)
        self.assertEqual(text.count("basis_noise("), 8)
        self.assertEqual(prefix.count("basis_noise("), 8)
        self.assertEqual(suffix.count("basis_noise("), 0)
        previous_u, previous_v = "vu", "vv"
        for stage, (wave, amp) in enumerate(_STAGES):
            lon_name, lat_name = _NAMES[stage]
            expected = [
                (lon_name, previous_u, 8821 + 2 * stage),
                (lat_name, previous_v, 8822 + 2 * stage),
            ]
            for offset, (name, axis, seed) in enumerate(expected):
                item = prototypes[2 * stage + offset]
                self.assertEqual(item["name"], name)
                expression = item["expression"]
                self.assertEqual(
                    expression,
                    f"{axis} + vfade * (({amp}) * clamp("
                    f"basis_noise({previous_u} / ({wave}), "
                    f"{previous_v} / ({wave}), map_seed, {seed}, 1, 1), "
                    "-1, 1))")
                self.assertEqual(expression.count("basis_noise("), 1)
                self.assertEqual(expression.count("map_seed"), 1)
            previous_u, previous_v = lon_name, lat_name
        self.assertIn("min(0.001, 0.43 / fe_scale)", prototypes[-1]
                      ["expression"])
        self.assertIn("min(0.019, 7 / fe_scale)", prototypes[-1]
                      ["expression"])

    def test_optimized_bent_uses_fast_winding_and_uv_aliases(self):
        legacy = self.emit(bent=True)
        self.assertEqual(legacy, self.emit(bent=True, optimized=False))
        optimized = self.emit(bent=True, optimized=True)
        self.assertNotEqual(optimized, legacy)
        prefix, suffix = optimized.split("return {", 1)
        self.assertEqual(prefix, legacy.split("return {", 1)[0])
        self.assertEqual(len(_prototypes(prefix)), 8)
        self.assertEqual(optimized.count("basis_noise("), 8)
        self.assertEqual(suffix.count("basis_noise("), 0)
        fine = suffix.split("  coarse = {", 1)[0]
        self.assertEqual(_locals(fine), {
            "u": "fe_bend_fe_lon",
            "v": "fe_bend_fe_lat",
            "vector_winding": fast_winding.winding_expression(self.edges),
        })
        self.assertEqual(list(_locals(fine)),
                         ["u", "v", "vector_winding"])
        self.assertNotIn("fe_lon =", fine)
        self.assertNotIn("fe_lat =", fine)
        self.assertIn('expression = "2 * (vector_winding > 0) - 1",', fine)
        self.assertEqual(suffix.split("  coarse = {", 1)[1],
                         legacy.split("  coarse = {", 1)[1])
        with mock.patch.object(
                fast_winding, "winding_expression",
                return_value="FAST") as fast, \
                mock.patch.object(
                    vector_coast, "winding_expression",
                    side_effect=AssertionError("slow path used")):
            text = self.emit(bent=True, optimized=True)
        fast.assert_called_once_with(self.edges, rebase=False)
        self.assertIn('vector_winding = "FAST",', text)
        with mock.patch.object(
                fast_winding, "winding_expression",
                side_effect=AssertionError("fast path used")), \
                mock.patch.object(
                    vector_coast, "winding_expression",
                    return_value="SLOW") as slow:
            text = self.emit(bent=True)
        slow.assert_called_once_with(self.edges)
        self.assertIn('vector_winding = "SLOW",', text)

    def test_optimized_validation_budget_and_keyword_only(self):
        with self.assertRaisesRegex(ValueError, "bent"):
            self.emit(optimized=True)
        with self.assertRaisesRegex(ValueError, "bent"):
            emit_earth.write_vector_lua(
                Path(tempfile.gettempdir()) / "unused-bend.lua",
                self.width, self.height, len(self.edges), self.digest,
                self.coarse, self.edges, optimized=True)
        edges = [(0.0, 0.0, 1.0, 1.0)] * 19992
        with self.assertRaisesRegex(ValueError, "20000"):
            emit_earth.emit_vector_lua(
                self.width, self.height, len(edges), self.digest, [],
                edges, bent=True, optimized=True)
        with self.assertRaises(TypeError):
            emit_earth.emit_vector_lua(
                self.width, self.height, len(self.edges), self.digest,
                self.coarse, self.edges, True, True)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "earth.lua"
            text = emit_earth.write_vector_lua(
                path, self.width, self.height, len(self.edges), self.digest,
                self.coarse, self.edges, bent=True, optimized=True)
            self.assertEqual(path.read_text(encoding="utf-8"), text)
            self.assertEqual(text, self.emit(bent=True, optimized=True))
            with self.assertRaises(TypeError):
                emit_earth.write_vector_lua(
                    path, self.width, self.height, len(self.edges),
                    self.digest, self.coarse, self.edges, True, True)

    def test_write_vector_lua_bent_default_and_keyword_only(self):
        with tempfile.TemporaryDirectory() as work:
            for bent in (False, True):
                path = Path(work) / ("earth_bent.lua" if bent
                                     else "earth_default.lua")
                text = emit_earth.write_vector_lua(
                    path, self.width, self.height, len(self.edges),
                    self.digest, self.coarse, self.edges, bent=bent)
                self.assertEqual(path.read_text(encoding="utf-8"), text)
                self.assertEqual(text, self.emit(bent=bent))
                self.assertNotIn(b"\r\n", path.read_bytes())
                self.assertTrue(text.endswith("\n"))
            with self.assertRaises(TypeError):
                emit_earth.emit_vector_lua(
                    self.width, self.height, len(self.edges), self.digest,
                    self.coarse, self.edges, True)
            with self.assertRaises(TypeError):
                emit_earth.write_vector_lua(
                    Path(work) / "bad.lua", self.width, self.height,
                    len(self.edges), self.digest, self.coarse, self.edges,
                    True)


if __name__ == "__main__":
    unittest.main()
