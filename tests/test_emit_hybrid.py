import math
from pathlib import Path
import re
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import coast_shapes  # noqa: E402
import emit_earth  # noqa: E402
import multires  # noqa: E402

M1_EXPECTED = (
    'return {\n'
    '  width = 64,\n'
    '  height = 32,\n'
    '  count = 4,\n'
    '  digest = "deadbeef",\n'
    '  fine = {\n'
    '    expression = "v2_0 * ((0.5) * u2_0 + (-1) * u2_1)",\n'
    '    local_expressions = {\n'
    '      u2_0 = "max(0, 1 - min(fe_u, 64 - fe_u) / 2)",\n'
    '      u2_1 = "max(0, 1 - abs(fe_u - 2) / 2)",\n'
    '      v2_0 = "max(0, 1 - abs(fe_v - 0) / 2)",\n'
    '    },\n'
    '  },\n'
    '  coarse = {\n'
    '    expression = "v2_0 * (1.5) * u2_0",\n'
    '    local_expressions = {\n'
    '      u2_0 = "max(0, 1 - min(fe_u0, 64 - fe_u0) / 2)",\n'
    '      v2_0 = "max(0, 1 - abs(fe_v0 - 0) / 2)",\n'
    '    },\n'
    '  },\n'
    '}\n'
)


def convert_expression(expression):
    expression = re.sub(r"\bclamp\(", "np.clip(", expression)
    expression = re.sub(r"\bmax\(", "np.maximum(", expression)
    expression = re.sub(r"\bmin\(", "np.minimum(", expression)
    expression = re.sub(r"\babs\(", "np.abs(", expression)
    expression = re.sub(r"\bfloor\(", "np.floor(", expression)
    return expression


def evaluate_part(part, u_name, u, v_name, v):
    env = {u_name: u, v_name: v}
    for key, expression in part["local_expressions"].items():
        env[key] = eval(convert_expression(expression), {"np": np}, env)
    return eval(convert_expression(part["expression"]), {"np": np}, env)


def parse_sections(text):
    lines = text.splitlines()
    fine_start = lines.index("  fine = {")
    coarse_start = lines.index("  coarse = {")
    fine = {}
    coarse = {}
    for target, start, end in (("fine", fine_start + 1, coarse_start - 1),
                               ("coarse", coarse_start + 1, len(lines) - 1)):
        block = "\n".join(lines[start:end])
        expression = re.search(r'expression = "([^"]*)"', block).group(1)
        locals_table = {}
        for key, value in re.findall(r'^\s+([A-Za-z0-9_]+) = "([^"]*)"',
                                     block, flags=re.MULTILINE):
            if key != "expression":
                locals_table[key] = value
        if target == "fine":
            fine = {"expression": expression,
                    "local_expressions": locals_table}
        else:
            coarse = {"expression": expression,
                      "local_expressions": locals_table}
    return fine, coarse


def composed_field(base_field, ellipses):
    shape = base_field.shape
    expected = np.clip(base_field.astype(np.float32), -1.0, 1.0)
    expected = expected.astype(np.float32, copy=True)
    for is_land in (True, False):
        for ellipse in ellipses:
            if ellipse[0] is not is_land:
                continue
            ys, xs, q = coast_shapes.support(shape, ellipse, 2.0)
            if is_land:
                expected[ys, xs] = np.maximum(
                    expected[ys, xs], (1.0 - q).astype(np.float32))
            else:
                expected[ys, xs] = np.minimum(
                    expected[ys, xs], (q - 1.0).astype(np.float32))
    return expected


class EmitHybridTests(unittest.TestCase):
    def setUp(self):
        self.fine_terms = [(2, 0, 0, 0.5), (2, 0, 1, -1.0)]
        self.coarse_terms = [(2, 0, 0, 1.5)]
        self.base_expected = M1_EXPECTED

    def test_none_preserves_exact_m1_bytes_and_write_lua(self):
        text = emit_earth.emit_lua(
            64, 32, 4, "deadbeef", self.fine_terms, self.coarse_terms)
        self.assertEqual(text, M1_EXPECTED)
        text_none = emit_earth.emit_lua(
            64, 32, 4, "deadbeef", self.fine_terms, self.coarse_terms,
            ellipses=None)
        self.assertEqual(text_none, M1_EXPECTED)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "earth.lua"
            returned = emit_earth.write_lua(
                path, 64, 32, 4, "deadbeef", self.fine_terms,
                self.coarse_terms)
            self.assertEqual(returned, M1_EXPECTED)
            self.assertEqual(path.read_text(encoding="utf-8"), M1_EXPECTED)
            path2 = Path(work) / "hybrid.lua"
            written = emit_earth.write_lua(
                path2, 64, 32, 2, "deadbeef", self.fine_terms,
                self.coarse_terms, ellipses=[])
            self.assertEqual(written, path2.read_text(encoding="utf-8"))

    def test_explicit_empty_ellipses_clamps_base_and_preserves_coarse(self):
        text = emit_earth.emit_lua(
            64, 32, 2, "d", self.fine_terms, self.coarse_terms, ellipses=[])
        fine, coarse = parse_sections(text)
        base_fine = emit_earth.build_expression(
            64, self.fine_terms, "fe_u", "fe_v")
        self.assertEqual(
            fine["expression"],
            f"clamp({base_fine['expression']}, -1, 1)")
        self.assertEqual(fine["local_expressions"],
                         base_fine["local_expressions"])
        self.assertEqual(coarse["expression"], "v2_0 * (1.5) * u2_0")
        self.assertNotIn("ellipse", text.lower())
        base_coarse = emit_earth.build_expression(
            64, self.coarse_terms, "fe_u0", "fe_v0")
        self.assertEqual(coarse["local_expressions"],
                         base_coarse["local_expressions"])

        u = np.arange(64, dtype=np.float64)[None, :]
        v = np.arange(32, dtype=np.float64)[:, None]
        base_field = multires.render_terms(64, self.fine_terms)
        evaluated = evaluate_part(fine, "fe_u", u, "fe_v", v)
        np.testing.assert_allclose(
            evaluated, np.clip(base_field.astype(np.float64), -1, 1),
            atol=2e-6, rtol=1e-5)

    def test_mixed_hybrid_expression_evaluates_like_composition_with_seam_tilt(self):
        width, height = 64, 32
        fine_terms = [(2, 0, 0, 0.2), (1, 1, 2, -0.3)]
        coarse_terms = [(4, 0, 0, 0.5), (2, 1, 3, -0.25)]
        ellipses = [
            (True, 63.4, 8.0, 0.30, 0.12, 0.40),
            (True, 20.0, 12.0, 0.20, 0.0, 0.20),
            (False, 30.0, 20.0, 0.25, -0.10, 0.30),
            (False, 0.6, 24.0, 0.28, 0.08, 0.35),
        ]
        count = len(fine_terms) + len(ellipses)
        text = emit_earth.emit_lua(
            width, height, count, "mixed-digest", fine_terms, coarse_terms,
            ellipses=ellipses)
        fine, coarse = parse_sections(text)
        # Coarse section is byte-identical across M1, empty and hybrid modes.
        plain = emit_earth.emit_lua(
            width, height, len(fine_terms), "mixed-digest", fine_terms,
            coarse_terms)
        empty = emit_earth.emit_lua(
            width, height, len(fine_terms), "mixed-digest", fine_terms,
            coarse_terms, ellipses=[])
        expected_coarse = emit_earth.build_expression(
            width, coarse_terms, "fe_u0", "fe_v0")
        for candidate_text in (text, plain, empty):
            _, candidate_coarse = parse_sections(candidate_text)
            self.assertEqual(candidate_coarse, expected_coarse)
        self.assertIn("e0_dx", fine["local_expressions"])
        self.assertIn("floor(", fine["local_expressions"]["e0_dx"])
        self.assertNotIn("floor(", fine["local_expressions"]["e1_dx"])
        self.assertIn("floor(", fine["local_expressions"]["e3_dx"])
        self.assertIn("e0_dx", fine["expression"])
        self.assertIn("e0_dy", fine["expression"])
        for index in range(4):
            self.assertIn(f"e{index}_dx", fine["local_expressions"])
            self.assertIn(f"e{index}_dy", fine["local_expressions"])

        u = np.arange(width, dtype=np.float64)[None, :]
        v = np.arange(height, dtype=np.float64)[:, None]
        evaluated_fine = evaluate_part(fine, "fe_u", u, "fe_v", v)
        base_field = multires.render_terms(width, fine_terms)
        expected = composed_field(base_field, ellipses)
        np.testing.assert_allclose(
            evaluated_fine, expected.astype(np.float64),
            atol=3e-5, rtol=1e-5)
        u0 = np.arange(width, dtype=np.float64)[None, :]
        v0 = np.arange(height, dtype=np.float64)[:, None]
        evaluated_coarse = evaluate_part(coarse, "fe_u0", u0, "fe_v0", v0)
        coarse_expected = multires.render_terms(width, coarse_terms)
        np.testing.assert_allclose(
            evaluated_coarse, coarse_expected.astype(np.float64),
            atol=3e-5, rtol=1e-5)

    def test_malformed_ellipses_and_counts_are_rejected(self):
        width, height = 64, 32
        fine_terms = [(2, 0, 0, 0.5)]
        coarse_terms = [(2, 0, 0, 1.0)]
        valid = (True, 20.0, 10.0, 0.2, 0.0, 0.2)
        with self.assertRaises(ValueError):
            emit_earth.emit_lua(width, height, 2, "d", fine_terms,
                                coarse_terms, ellipses=[])
        with self.assertRaises(ValueError):
            emit_earth.emit_lua(width, height, 3, "d", fine_terms,
                                coarse_terms, ellipses=[valid])
        with self.assertRaises(ValueError):
            emit_earth.emit_lua(width, height, 1, "d", fine_terms,
                                coarse_terms, ellipses=5)
        bad_ellipses = [
            (True, 20.0, 10.0, 0.2, 0.0),
            (1, 20.0, 10.0, 0.2, 0.0, 0.2),
            (True, -0.1, 10.0, 0.2, 0.0, 0.2),
            (True, 64.0, 10.0, 0.2, 0.0, 0.2),
            (True, 20.0, -0.1, 0.2, 0.0, 0.2),
            (True, 20.0, 32.0, 0.2, 0.0, 0.2),
            (True, float("nan"), 10.0, 0.2, 0.0, 0.2),
            (True, 20.0, 10.0, 0.0, 0.0, 0.2),
            (True, 20.0, 10.0, 0.2, 0.0, 0.0),
            (True, 20.0, 10.0, 1.0, 2.0, 1.0),
            (True, 20.0, 10.0, 0.2, float("inf"), 0.2),
            (True, 20.0, 10.0, 0.2, True, 0.2),
            (False, 20.0, 10.0, 0.2, "0", 0.2),
            (True, 20.0 + 0j, 10.0, 0.2, 0.0, 0.2),
        ]
        for ellipse in bad_ellipses:
            with self.assertRaises(ValueError):
                emit_earth.emit_lua(
                    width, height, 2, "d", fine_terms, coarse_terms,
                    ellipses=[ellipse])
        many_zeros = [(1, 0, 0, 0.0)] * 20000
        with self.assertRaises(ValueError):
            emit_earth.emit_lua(
                width, height, 20000, "d", many_zeros, [], ellipses=[])
        for bad_count in (True, "2", 1.5):
            with self.assertRaises(ValueError):
                emit_earth.emit_lua(
                    width, height, bad_count, "d", fine_terms,
                    coarse_terms, ellipses=[])

    def test_balanced_hybrid_reduction_depth_and_determinism(self):
        width, height = 256, 128
        ellipses = []
        for index in range(16):
            x = 10.0 + (index % 8) * 28.0
            y = 20.0 + (index // 8) * 60.0
            ellipses.append((index % 2 == 0, x, y, 0.2, 0.05, 0.25))
        count = len(ellipses)
        first = emit_earth.emit_lua(
            width, height, count, "balanced", [], [], ellipses=ellipses)
        second = emit_earth.emit_lua(
            width, height, count, "balanced", [], [], ellipses=ellipses)
        self.assertEqual(first, second)
        fine, _ = parse_sections(first)
        expression = fine["expression"]
        depth = 0
        max_depth = 0
        for char in expression:
            if char == "(":
                depth += 1
                max_depth = max(max_depth, depth)
            elif char == ")":
                depth -= 1
        self.assertEqual(depth, 0)
        self.assertLess(max_depth, 20)
        self.assertIn("max(", expression)
        self.assertIn("min(", expression)
        u = np.arange(width, dtype=np.float64)[None, :]
        v = np.arange(height, dtype=np.float64)[:, None]
        evaluated = evaluate_part(fine, "fe_u", u, "fe_v", v)
        expected = composed_field(np.zeros((height, width), dtype=np.float32),
                                  ellipses)
        np.testing.assert_allclose(
            evaluated, expected.astype(np.float64), atol=3e-5, rtol=1e-5)


if __name__ == "__main__":
    unittest.main()
