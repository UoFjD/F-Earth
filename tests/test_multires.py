import re
import unittest
from pathlib import Path
import sys
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import emit_earth  # noqa: E402
import fit_earth  # noqa: E402
import multires  # noqa: E402


def direct_tent_sum(width, terms):
    height = width // 2
    y = np.arange(height, dtype=np.float64)[:, None]
    x = np.arange(width, dtype=np.float64)[None, :]
    result = np.zeros((height, width), dtype=np.float64)
    for step, row, col, value in terms:
        center_x = col * step
        center_y = row * step
        dx = np.abs(x - center_x)
        dx = np.minimum(dx, width - dx)
        dy = np.abs(y - center_y)
        wx = np.maximum(0.0, 1.0 - dx / step)
        wy = np.maximum(0.0, 1.0 - dy / step)
        result += value * wy * wx
    return result.astype(np.float32)


def synthetic_sdf(width):
    height = width // 2
    y, x = np.mgrid[0:height, 0:width]
    u = (x + 0.5) / width
    v = (y + 0.5) / height
    field = np.sin(u * 4.0 * np.pi) + np.cos(v * 2.0 * np.pi) - 0.25
    return field.astype(np.float32)


class MultiresTests(unittest.TestCase):
    def test_render_terms_matches_direct_tent_sum_with_seams_and_virtual_row(self):
        width = 64
        terms = [
            (32, 1, 1, 0.75),   # coarse virtual south node
            (16, 2, 3, -0.5),
            (8, 4, 0, 0.25),    # virtual south and seam node col 0
            (8, 4, 7, 0.4),
            (4, 8, 15, -0.3),   # virtual south near seam
            (4, 1, 0, 0.2),
            (2, 15, 31, 0.6),
            (1, 31, 63, -0.4),
        ]
        expected = direct_tent_sum(width, terms)
        result = multires.render_terms(width, terms)
        self.assertEqual(result.shape, (32, 64))
        self.assertEqual(result.dtype, np.float32)
        np.testing.assert_allclose(result, expected, atol=3e-6, rtol=1e-5)

        with mock.patch.object(multires, "_RENDER_BLOCK_ELEMS", 13):
            blocked = multires.render_terms(width, list(reversed(terms)))
        np.testing.assert_array_equal(blocked, result)

        single = [(4, 2, 0, 2.0)]
        single_expected = direct_tent_sum(16, single)
        single_result = multires.render_terms(16, single)
        np.testing.assert_allclose(single_result, single_expected,
                                   atol=1e-6, rtol=1e-5)
        self.assertAlmostEqual(float(single_result[7, 15]), 1.125, places=5)
        self.assertEqual(single_result[0, 0], 0.0)

        empty = multires.render_terms(64, [])
        self.assertEqual(empty.shape, (32, 64))
        self.assertEqual(empty.dtype, np.float32)
        self.assertFalse(empty.any())
        zero = multires.render_terms(64, [(4, 2, 0, 0.0)])
        self.assertFalse(zero.any())

    def test_fit_base_lifts_terms_and_recomputes_full_digest(self):
        full_width = 256
        fit_width = 64
        factor = full_width // fit_width
        sdf = synthetic_sdf(full_width)
        fake_base = {
            "width": fit_width,
            "height": fit_width // 2,
            "count": 4,
            "digest": "base-digest",
            "fine_terms": [
                (2, 0, 0, 0.5),
                (1, 1, 2, -0.25),
                (1, 0, 1, 0.125),
                (1, 15, 31, 0.2),
            ],
            "coarse_terms": [(2, 0, 0, 1.0), (2, 1, 0, -0.5)],
            "field": np.zeros((fit_width // 2, fit_width)),
            "sign_error": 0.5,
        }
        with mock.patch.object(multires.fit_earth, "fit_sdf",
                               return_value=fake_base) as fit_sdf:
            model = multires.fit_base(
                sdf, fit_width=fit_width, terms=600, iterations=3)
        self.assertEqual(fit_sdf.call_count, 1)
        fitted = fit_sdf.call_args.args[0]
        self.assertEqual(fitted.shape, (fit_width // 2, fit_width))
        np.testing.assert_array_equal(fitted, sdf[::factor, ::factor])
        self.assertEqual(fit_sdf.call_args.kwargs,
                         {"terms": 600, "iterations": 3})
        self.assertEqual(set(model), {
            "width", "height", "count", "digest", "fine_terms",
            "coarse_terms", "field", "sign_error",
        })
        self.assertEqual((model["width"], model["height"]),
                         (full_width, full_width // 2))
        self.assertEqual(model["count"], 4)
        expected_fine = [
            (2 * factor, 0, 0, 0.5),
            (1 * factor, 1, 2, -0.25),
            (1 * factor, 0, 1, 0.125),
            (1 * factor, 15, 31, 0.2),
        ]
        expected_coarse = [
            (2 * factor, 0, 0, 1.0),
            (2 * factor, 1, 0, -0.5),
        ]
        self.assertEqual(model["fine_terms"], expected_fine)
        self.assertEqual(model["coarse_terms"], expected_coarse)
        self.assertEqual(
            model["digest"],
            fit_earth.compute_digest(full_width, full_width // 2,
                                     expected_fine, expected_coarse))
        expected_field = multires.render_terms(full_width, expected_fine)
        np.testing.assert_array_equal(model["field"], expected_field)
        expected_error = float(np.mean(
            (expected_field > 0) != (sdf > 0)))
        self.assertEqual(model["sign_error"], expected_error)
        with mock.patch.object(multires.fit_earth, "fit_sdf",
                               return_value=fake_base):
            again = multires.fit_base(
                sdf, fit_width=fit_width, terms=600, iterations=3)
        self.assertEqual(again["digest"], model["digest"])
        np.testing.assert_array_equal(again["field"], model["field"])

    def test_fit_base_actual_factors_1x_2x_4x(self):
        for factor in (1, 2, 4):
            fit_width = 32
            full_width = fit_width * factor
            sdf = synthetic_sdf(full_width)
            model = multires.fit_base(
                sdf, fit_width=fit_width, terms=544, iterations=1)
            self.assertEqual((model["width"], model["height"]),
                             (full_width, full_width // 2))
            self.assertEqual(model["count"], len(model["fine_terms"]))
            self.assertEqual(model["field"].shape,
                             (full_width // 2, full_width))
            self.assertEqual(model["field"].dtype, np.float32)
            self.assertTrue(all(step % factor == 0
                                for step, _, _, _ in model["fine_terms"]))
            self.assertTrue(all(step % factor == 0
                                for step, _, _, _ in model["coarse_terms"]))
            self.assertEqual(
                model["digest"],
                fit_earth.compute_digest(
                    full_width, full_width // 2,
                    model["fine_terms"], model["coarse_terms"]))
            self.assertEqual(
                model["sign_error"],
                float(np.mean((model["field"] > 0) != (sdf > 0))))
            base = fit_earth.fit_sdf(
                sdf[::factor, ::factor], terms=544, iterations=1)
            np.testing.assert_allclose(
                model["field"][::factor, ::factor], base["field"],
                atol=2e-5, rtol=1e-5)
            lua = emit_earth.emit_lua(
                model["width"], model["height"], model["count"],
                model["digest"], model["fine_terms"], model["coarse_terms"])
            self.assertTrue(lua.startswith("return {"))
            self.assertIn(f"  width = {full_width},", lua)
            self.assertRegex(model["digest"], r"^[0-9a-f]{64}$")

    def test_render_terms_and_fit_base_validation(self):
        valid_terms = [(4, 1, 0, 1.0)]
        for bad_width in (0, 1, 3, 6, -8, True, 2.5, "32"):
            with self.assertRaises(ValueError):
                multires.render_terms(bad_width, valid_terms)
        bad_term_lists = [
            5,
            [(4, 1, 0)],
            [(4, 1, 0, 1.0, 2.0)],
            [(0, 0, 0, 1.0)],
            [(-4, 0, 0, 1.0)],
            [(4.0, 0, 0, 1.0)],
            [(True, 0, 0, 1.0)],
            [(3, 0, 0, 1.0)],
            [(64, 0, 0, 1.0)],
            [(4, -1, 0, 1.0)],
            [(4, 5, 0, 1.0)],
            [(4, 0, -1, 1.0)],
            [(4, 0, 8, 1.0)],
            [(4, 0, 0, float("nan"))],
            [(4, 0, 0, float("inf"))],
            [(4, 0, 0, True)],
            [(4, 0, 0, "1")],
            [(4, 0, 0, 1.0 + 0j)],
        ]
        for terms in bad_term_lists:
            with self.assertRaises(ValueError):
                multires.render_terms(32, terms)

        good = synthetic_sdf(64)
        for bad_sdf in (
            np.zeros(64, dtype=np.float32),
            np.zeros((32, 63), dtype=np.float32),
            np.zeros((32, 66), dtype=np.float32),
            np.zeros((4, 8), dtype=np.float32),
            np.array([[np.nan] * 64] * 32, dtype=np.float32),
            np.ones((32, 64), dtype=np.complex64),
            np.zeros((32, 64), dtype=bool),
        ):
            with self.assertRaises(ValueError):
                multires.fit_base(bad_sdf, fit_width=32, terms=544,
                                  iterations=1)
        for bad_fit_width in (0, 1, 24, 48, 128, 32.0, True, "32"):
            with self.assertRaises(ValueError):
                multires.fit_base(good, fit_width=bad_fit_width, terms=544,
                                  iterations=1)
        with self.assertRaises(ValueError):
            multires.fit_base(good, fit_width=32, terms=543, iterations=1)
        with self.assertRaises(ValueError):
            multires.fit_base(good, fit_width=32, terms=20000, iterations=1)
        with self.assertRaises(ValueError):
            multires.fit_base(good, fit_width=32, terms=544, iterations=0)

    def test_render_terms_width_budget_and_determinism(self):
        width = 1024
        height = width // 2
        rows = range(0, height // 32 + 1)
        cols = range(0, width // 32)
        terms = [(32, int(row), int(col),
                  0.001 * ((row * 7 + col * 3) % 11 - 5))
                 for row in rows for col in cols]
        terms.append((16, 17, 3, -0.25))
        terms.append((1, height - 1, width - 1, 0.5))
        first = multires.render_terms(width, terms)
        second = multires.render_terms(width, terms)
        self.assertEqual(first.shape, (height, width))
        self.assertEqual(first.dtype, np.float32)
        self.assertEqual(first.nbytes, height * width * 4)
        np.testing.assert_array_equal(first, second)
        self.assertTrue(np.isfinite(first).all())


if __name__ == "__main__":
    unittest.main()
