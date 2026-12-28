import json
import math
from pathlib import Path
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import emit_earth  # noqa: E402
import vector_coast  # noqa: E402

_BANDS = (
    ("0.63 / vg", "0.027 / vg"),
    ("0.165 / vg", "0.014 / vg"),
    ("0.05 / vg", "0.005 / vg"),
    ("min(0.019, 7 / fe_scale)", "min(0.0014, 0.6 / fe_scale)"),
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
        for token in ("data:extend", "fe_bend_fe_lon", "fe_bend_fe_lat",
                      "basis_noise", "vfade", "vu =", "vv =", "vg ="):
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
        self.assertNotIn("fe_bend", plain)

    def test_bent_prototypes_locals_wrap_safety_and_fine_wiring(self):
        default = self.emit()
        text = self.emit(bent=True)
        prefix, suffix = text.split("return {", 1)
        prototypes = _prototypes(prefix)
        self.assertEqual(len(prototypes), 2)
        self.assertEqual(prefix.count('type = "noise-expression"'), 2)
        self.assertEqual(prefix.count("\n  },\n"), 2)
        self.assertEqual([item["name"] for item in prototypes],
                         ["fe_bend_fe_lon", "fe_bend_fe_lat"])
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

    def test_bent_band_expressions_seeds_amps_and_eight_basis_calls(self):
        text = self.emit(bent=True)
        prefix, suffix = text.split("return {", 1)
        prototypes = _prototypes(prefix)
        self.assertEqual(text.count("basis_noise("), 8)
        self.assertEqual(prefix.count("basis_noise("), 8)
        self.assertEqual(suffix.count("basis_noise("), 0)
        for item, axis, first_seed in zip(
                prototypes, ("vu", "vv"), (8821, 8822)):
            expression = item["expression"]
            bands = []
            for index, (wave, amp) in enumerate(_BANDS):
                bands.append(
                    f"{amp} * clamp(basis_noise(vu / ({wave}), "
                    f"vv / ({wave}), map_seed, {first_seed + 2 * index}, "
                    "1, 1), -1, 1)")
            self.assertEqual(
                expression,
                f"{axis} + vfade * (" + " + ".join(bands) + ")")
            self.assertEqual(expression.count("basis_noise("), 4)
            self.assertEqual(expression.count("map_seed"), 4)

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
