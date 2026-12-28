import contextlib
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import emit_earth  # noqa: E402
import fit_earth  # noqa: E402


def synthetic_sdf(width=64):
    height = width // 2
    v, u = np.mgrid[0:height, 0:width]
    first = 0.19 * width - np.hypot(u - 0.30 * width, v - 0.45 * height)
    second = 0.16 * width - np.hypot(u - 0.72 * width, v - 0.55 * height)
    waves = 0.08 * width * (
        np.sin(u * (0.25 * 64.0 / width) + 0.4)
        + np.cos(v * (0.35 * 64.0 / width))
    ) - 0.03 * width
    field = np.maximum(np.maximum(first, second), waves)
    field += 0.008 * width * np.sin(u * 0.5) * np.cos(v * 0.4)
    return field.astype(np.float32)


def direct_tent_field(width, height, terms):
    u = np.arange(width, dtype=np.float64)[None, :]
    v = np.arange(height, dtype=np.float64)[:, None]
    result = np.zeros((height, width), dtype=np.float64)
    for step, row, col, value in terms:
        if col == 0:
            du = np.minimum(u, width - u)
        else:
            du = np.abs(u - col * step)
        dv = np.abs(v - row * step)
        hu = np.maximum(0.0, 1.0 - du / step)
        hv = np.maximum(0.0, 1.0 - dv / step)
        result += value * hv * hu
    return result


class FitEarthTests(unittest.TestCase):
    def test_prolongation_and_adjoint_are_exact_with_seam(self):
        rng = np.random.default_rng(20261228)
        coarse = rng.standard_normal((7, 8))
        fine = fit_earth.prolongate2(coarse)
        self.assertEqual(fine.shape, (13, 16))
        self.assertAlmostEqual(fine[0, 0], coarse[0, 0])
        self.assertAlmostEqual(fine[2, 2], coarse[1, 1])
        self.assertAlmostEqual(fine[0, -1],
                               0.5 * (coarse[0, -1] + coarse[0, 0]))
        self.assertAlmostEqual(fine[-1, -1],
                               0.5 * (coarse[-1, -1] + coarse[-1, 0]))
        self.assertAlmostEqual(fine[1, 0],
                               0.5 * (coarse[0, 0] + coarse[1, 0]))

        gradient = rng.standard_normal(fine.shape)
        adjoint = fit_earth.adjoint_prolongate2(gradient)
        self.assertEqual(adjoint.shape, coarse.shape)
        self.assertAlmostEqual(float(np.vdot(fine, gradient)),
                               float(np.vdot(coarse, adjoint)), places=10)

    def test_field_matches_direct_periodic_tent_sum(self):
        width, height = 64, 32
        steps = fit_earth.level_steps(width)
        self.assertEqual(steps, [2, 1])
        shapes = [(height // step + 1, width // step) for step in steps]
        rng = np.random.default_rng(7)
        coeffs = [np.zeros(shape, dtype=np.float64) for shape in shapes]
        terms = [
            (2, 0, 0, 0.75),
            (2, 0, 1, -0.5),
            (2, 16, 0, 0.25),
            (2, 16, 31, -1.25),
            (1, 0, 0, 0.4),
            (1, 15, 63, -0.6),
            (1, 31, 32, 0.8),
        ]
        for level, step in enumerate(steps):
            for term_step, row, col, value in terms:
                if term_step == step:
                    coeffs[level][row, col] += value
        for level, shape in enumerate(shapes):
            mask = rng.random(shape) < 0.002
            coeffs[level][mask] = rng.standard_normal(int(mask.sum())) * 0.01
        field = fit_earth.evaluate_field(coeffs, steps, height)
        expected = direct_tent_field(width, height, terms)
        # Add the tiny random background terms to the reference too.
        extra = []
        for level, (step, grid) in enumerate(zip(steps, coeffs)):
            for row, col in np.argwhere(grid != 0):
                val = grid[row, col]
                base = sum(v for s, r, c, v in terms
                           if s == step and r == row and c == col)
                if abs(val - base) > 1e-15:
                    extra.append((step, int(row), int(col), float(val - base)))
        expected += direct_tent_field(width, height, extra)
        np.testing.assert_allclose(field, expected, atol=1e-10)

    def test_emitter_shares_factors_wraps_seam_and_balances_sums(self):
        self.assertEqual(emit_earth.balanced_sum(["a", "b", "c", "d"]),
                         "((a + b) + (c + d))")
        terms = [
            (2, 0, 0, 0.5),
            (2, 0, 1, -1.0),
            (2, 1, 0, 2.0),
            (2, 1, 1, 0.25),
        ]
        coarse = [(2, 0, 0, 1.5), (2, 0, 1, -0.25)]
        text = emit_earth.emit_lua(64, 32, 4, "deadbeef", terms, coarse)
        self.assertTrue(text.startswith("return {\n"))
        self.assertIn("  width = 64,", text)
        self.assertIn("  height = 32,", text)
        self.assertIn("  count = 4,", text)
        self.assertIn('  digest = "deadbeef",', text)
        self.assertIn("  fine = {", text)
        self.assertIn("  coarse = {", text)
        self.assertIn("fe_u", text)
        self.assertIn("fe_v", text)
        self.assertNotIn(" u,", text)

        fine_text = text.split("  fine = {", 1)[1].split("  coarse = {", 1)[0]
        fine_factors = re.findall(r"^      ([uv]\d+_\d+) = ", fine_text,
                                  flags=re.MULTILINE)
        self.assertEqual(set(fine_factors),
                         {"u2_0", "u2_1", "v2_0", "v2_1"})
        self.assertIn(
            'u2_0 = "max(0, 1 - min(fe_u, 64 - fe_u) / 2)"', text)
        self.assertIn(
            'u2_1 = "max(0, 1 - abs(fe_u - 2) / 2)"', text)
        self.assertIn(
            'v2_1 = "max(0, 1 - abs(fe_v - 2) / 2)"', text)
        coarse_text = text.split("  coarse = {", 1)[1]
        self.assertIn("fe_u0", coarse_text)
        self.assertIn("fe_v0", coarse_text)
        self.assertIn(
            'u2_0 = "max(0, 1 - min(fe_u0, 64 - fe_u0) / 2)"', coarse_text)

    def test_synthetic_fit_is_deterministic_and_improves_error(self):
        sdf = synthetic_sdf(64)
        coarse = fit_earth.fit_sdf(sdf, terms=544, iterations=5)
        first = fit_earth.fit_sdf(sdf, terms=1200, iterations=5)
        second = fit_earth.fit_sdf(sdf, terms=1200, iterations=5)
        self.assertEqual(first["width"], 64)
        self.assertEqual(first["height"], 32)
        self.assertEqual(first["count"], 1200)
        self.assertEqual(len(first["fine_terms"]), 1200)
        self.assertEqual(len(first["coarse_terms"]), 544)
        self.assertEqual(len(second["coarse_terms"]), 544)
        self.assertEqual(first["field"].shape, (32, 64))
        self.assertEqual(len(first["digest"]), 64)
        self.assertRegex(first["digest"], r"^[0-9a-f]{64}$")
        self.assertEqual(first["digest"], second["digest"])
        self.assertEqual(first["fine_terms"], second["fine_terms"])
        self.assertEqual(first["sign_error"], second["sign_error"])
        self.assertLessEqual(first["sign_error"], coarse["sign_error"])
        self.assertLess(first["sign_error"], 0.01)

    def test_cli_writes_lua_metadata_and_field(self):
        sdf = synthetic_sdf(64)
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source = root / "sdf.npy"
            np.save(source, sdf)
            output = root / "nested" / "earth.lua"
            field_path = root / "nested" / "field.npy"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                status = fit_earth.main([
                    str(source), str(output), "--terms", "800",
                    "--iterations", "2", "--field", str(field_path),
                ])
            self.assertEqual(status, 0)
            self.assertTrue(output.is_file())
            text = output.read_text(encoding="utf-8")
            metadata = json.loads(stdout.getvalue())
            self.assertEqual(metadata["count"], 800)
            self.assertEqual(metadata["width"], 64)
            self.assertEqual(metadata["height"], 32)
            self.assertIn("sign_error", metadata)
            self.assertGreaterEqual(metadata["sign_error"], 0.0)
            self.assertLessEqual(metadata["sign_error"], 1.0)
            self.assertRegex(metadata["digest"], r"^[0-9a-f]{64}$")
            self.assertIn(f'  digest = "{metadata["digest"]}",', text)
            self.assertIn("  count = 800,", text)
            loaded = np.load(field_path)
            self.assertEqual(loaded.dtype, np.float32)
            self.assertEqual(loaded.shape, (32, 64))

            output_again = root / "again.lua"
            with contextlib.redirect_stdout(io.StringIO()):
                fit_earth.main([
                    str(source), str(output_again), "--terms", "800",
                    "--iterations", "2",
                ])
            self.assertEqual(output.read_text(encoding="utf-8"),
                             output_again.read_text(encoding="utf-8"))

    def test_fit_validates_inputs_and_term_budget(self):
        good = np.zeros((32, 64), dtype=np.float32)
        bad_inputs = [
            np.zeros((32, 64, 1), dtype=np.float32),
            np.zeros((32, 63), dtype=np.float32),
            np.zeros((32, 66), dtype=np.float32),
            np.zeros((16, 64), dtype=np.float32),
            np.zeros((4, 8), dtype=np.float32),
            np.zeros((32, 64), dtype=bool),
            np.array([[np.nan] * 64] * 32, dtype=np.float32),
            np.ones((32, 64), dtype=np.complex64),
        ]
        for bad in bad_inputs:
            with self.assertRaises(ValueError):
                fit_earth.fit_sdf(bad, terms=544, iterations=1)
        for terms in (0, 543, 20000, 20001, -5):
            with self.assertRaises(ValueError):
                fit_earth.fit_sdf(good, terms=terms, iterations=1)
        for iterations in (0, -1):
            with self.assertRaises(ValueError):
                fit_earth.fit_sdf(good, terms=544, iterations=iterations)
        tiny = np.ones((16, 32), dtype=np.float32)
        tiny[:, :8] = -1
        edge = fit_earth.fit_sdf(tiny, terms=544, iterations=1)
        self.assertEqual(edge["count"], 544)
        self.assertEqual(edge["field"].shape, (16, 32))


if __name__ == "__main__":
    unittest.main()
