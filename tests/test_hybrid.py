import hashlib
import json
import math
from pathlib import Path
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import coast_shapes  # noqa: E402
import fit_earth  # noqa: E402
import hybrid  # noqa: E402


def make_base(field, fine_terms=None, coarse_terms=None, digest="base-digest"):
    field = np.asarray(field, dtype=np.float32)
    height, width = field.shape
    fine_terms = [] if fine_terms is None else list(fine_terms)
    coarse_terms = [] if coarse_terms is None else list(coarse_terms)
    return {
        "width": width,
        "height": height,
        "count": len(fine_terms),
        "digest": digest,
        "fine_terms": fine_terms,
        "coarse_terms": coarse_terms,
        "field": field,
        "sign_error": 0.0,
    }


def manual_candidate(ellipse, area=10, gain=10, isolated=False, features=None):
    return {
        "ellipse": ellipse,
        "area": area,
        "gain": gain,
        "isolated": isolated,
        "features": (float(area), 1.0, 1.0, 1.0, 1.0, 0.0, 1.0,
                     1.0 if ellipse[0] else 0.0,
                     1.0 if isolated else 0.0) if features is None
                    else features,
    }


def composed_expected(base_field, ellipses):
    expected = np.clip(np.asarray(base_field, dtype=np.float32),
                       -1.0, 1.0).astype(np.float32)
    height, width = expected.shape
    for land in (True, False):
        for ellipse in ellipses:
            if ellipse[0] is not land:
                continue
            ys, xs, q = coast_shapes.support((height, width), ellipse, 2.0)
            if ys.size == 0:
                continue
            if land:
                expected[ys, xs] = np.maximum(
                    expected[ys, xs], (1.0 - q).astype(np.float32))
            else:
                expected[ys, xs] = np.minimum(
                    expected[ys, xs], (q - 1.0).astype(np.float32))
    return expected


class HybridTests(unittest.TestCase):
    def test_compose_mixed_seam_water_conflict_and_hand_field(self):
        shape = (12, 20)
        target = np.zeros(shape, dtype=bool)
        target[4:7, 18:20] = True
        target[4:7, 0:2] = True
        target[1, 8] = True
        base_field = np.full(shape, -0.5, dtype=np.float32)
        base_field[3:7, 7:13] = 0.8
        base_field[1, 8] = 2.5
        base_field[0, 0] = -2.5
        base = make_base(
            base_field,
            fine_terms=[(2, 0, 0, 0.5), (1, 1, 2, -0.25)],
            coarse_terms=[(2, 0, 0, 1.0)],
            digest="compose-base",
        )
        fitted = base_field > 0.0
        candidates = coast_shapes.candidates(target, fitted)
        self.assertEqual(len(candidates), 2)
        self.assertEqual({item["ellipse"][0] for item in candidates},
                         {True, False})
        land_ellipse = next(item["ellipse"] for item in candidates
                            if item["ellipse"][0])
        conflict = manual_candidate(
            (False, land_ellipse[1], land_ellipse[2],
             land_ellipse[3], land_ellipse[4], land_ellipse[5]),
            area=1, gain=0.001, isolated=False)
        all_candidates = candidates + [conflict]
        base_field_before = base_field.copy()
        target_before = target.copy()
        candidate_snapshot = json.dumps(all_candidates, sort_keys=True)
        model = hybrid.refine(
            base, target, all_candidates, residual_terms=10, ranking="exact")
        np.testing.assert_array_equal(base_field, base_field_before)
        np.testing.assert_array_equal(target, target_before)
        self.assertEqual(
            json.dumps(all_candidates, sort_keys=True), candidate_snapshot)
        self.assertEqual(model["width"], 20)
        self.assertEqual(model["height"], 12)
        self.assertEqual(model["count"],
                         len(base["fine_terms"]) + len(model["ellipses"]))
        self.assertEqual(model["fine_terms"], base["fine_terms"])
        self.assertEqual(model["coarse_terms"], base["coarse_terms"])
        self.assertEqual(len(model["ellipses"]), 2)
        self.assertEqual(model["selection"]["land"], 1)
        self.assertEqual(model["selection"]["water"], 1)
        self.assertEqual(model["selection"]["counts"],
                         {"land": 1, "water": 1})
        self.assertGreaterEqual(model["selection"]["rejected"]["conflict"], 1)
        self.assertEqual(model["field"].dtype, np.float32)
        expected = composed_expected(base_field, model["ellipses"])
        np.testing.assert_array_equal(model["field"], expected)
        self.assertAlmostEqual(
            model["sign_error"],
            float(np.mean((expected > 0) != target)))
        self.assertAlmostEqual(float(expected[1, 8]), 1.0)
        self.assertAlmostEqual(float(expected[0, 0]), -1.0)
        seam_ellipse = next(e for e in model["ellipses"] if e[0])
        ys, xs, q = coast_shapes.support(shape, seam_ellipse, 1.0)
        inside = q < 1.0
        self.assertTrue(np.any(xs[inside] >= 18))
        self.assertTrue(np.any(xs[inside] <= 1))

    def test_overlapping_interiors_conflict_and_water_tail_priority(self):
        shape = (8, 10)
        base_field = np.full(shape, -0.5, dtype=np.float32)
        target = np.zeros(shape, dtype=bool)
        land_ellipse = (True, 5.0, 4.0, 0.25, 0.0, 0.25)
        ys, xs, q = coast_shapes.support(shape, land_ellipse, 1.0)
        target[ys[q < 1.0], xs[q < 1.0]] = True
        base = make_base(base_field)
        first = manual_candidate(land_ellipse, area=20, gain=10)
        second = manual_candidate(
            (False, 5.0, 4.0, 0.25, 0.0, 0.25), area=20, gain=10)
        model = hybrid.refine(
            base, target, [first, second], residual_terms=2, ranking="exact")
        self.assertEqual(len(model["ellipses"]), 1)
        self.assertIs(model["ellipses"][0][0], True)
        self.assertEqual(model["selection"]["land"], 1)
        self.assertEqual(model["selection"]["water"], 0)
        self.assertGreaterEqual(model["selection"]["rejected"]["conflict"], 1)
        expected = composed_expected(base_field, model["ellipses"])
        np.testing.assert_array_equal(model["field"], expected)

    def test_initialization_freedom_under_independent_checks(self):
        # Explicit independence of term fitting from hybrid selection.
        shape = (10, 14)
        target = np.ones(shape, dtype=bool)
        base = make_base(np.full(shape, -0.25, dtype=np.float32),
                         fine_terms=[(1, 0, 0, 0.5)],
                         coarse_terms=[(1, 0, 0, 1.0)])
        model_zero = hybrid.refine(
            base, target, [], residual_terms=0, ranking="exact")
        self.assertEqual(model_zero["ellipses"], [])
        self.assertEqual(model_zero["count"], 1)
        np.testing.assert_array_equal(
            model_zero["field"], np.full(shape, -0.25, dtype=np.float32))
        deterministic = hybrid.refine(
            base, target,
            [manual_candidate((True, 7.0, 5.0, 0.2, 0.0, 0.2),
                              area=8, gain=5)],
            residual_terms=1, ranking="exact")
        repeat = hybrid.refine(
            base, target,
            [manual_candidate((True, 7.0, 5.0, 0.2, 0.0, 0.2),
                              area=8, gain=5)],
            residual_terms=1, ranking="exact")
        self.assertEqual(deterministic["digest"], repeat["digest"])
        np.testing.assert_array_equal(deterministic["field"], repeat["field"])
        self.assertNotEqual(
            deterministic["digest"],
            hybrid._hybrid_digest(
                {**base, "digest": "different-base-digest"},
                base["width"], base["height"],
                base["fine_terms"], base["coarse_terms"],
                deterministic["ellipses"]))

    def test_budgets_and_validation(self):
        shape = (8, 10)
        base = make_base(np.zeros(shape, dtype=np.float32))
        target = np.zeros(shape, dtype=bool)
        candidate = manual_candidate((True, 5.0, 4.0, 0.2, 0.0, 0.2))
        for bad_residual in (-1, 1.5, True, "2"):
            with self.assertRaises(ValueError):
                hybrid.refine(base, target, [], residual_terms=bad_residual)
        with self.assertRaises(ValueError):
            hybrid.refine(base, target, [candidate],
                          residual_terms=1, ranking="nearest")
        big_base = make_base(
            np.zeros(shape, dtype=np.float32),
            fine_terms=[(1, 0, 0, 1.0)] * 19995)
        with self.assertRaises(ValueError):
            hybrid.refine(big_base, target, [], residual_terms=5)
        with self.assertRaises(ValueError):
            hybrid.refine(make_base(np.zeros(shape, dtype=np.float32),
                                    fine_terms=[(1, 0, 0, 1.0)]),
                          np.zeros((7, 10), dtype=bool),
                          [], residual_terms=1)
        with self.assertRaises(ValueError):
            hybrid.refine(base, np.zeros(shape, dtype=np.int8),
                          [], residual_terms=1)
        tiny = np.zeros((16, 32), dtype=np.float32)
        for kwargs in (
            {"base_terms": -1, "residual_terms": 1},
            {"base_terms": 544, "residual_terms": -1},
            {"base_terms": 1.5, "residual_terms": 1},
            {"base_terms": True, "residual_terms": 1},
            {"base_terms": 19500, "residual_terms": 500},
            {"ranking": "bogus"},
        ):
            args = {"fit_width": 32}
            args.update(kwargs)
            with self.assertRaises(ValueError):
                hybrid.fit_hybrid(tiny, **args)
        with self.assertRaises(ValueError):
            coast_shapes.locally_safe(target, base["field"] > 0,
                                      candidate["ellipse"], margin=0)
        for bad_margin in (-1, 1.5, True):
            with self.assertRaises(ValueError):
                coast_shapes.locally_safe(target, base["field"] > 0,
                                          candidate["ellipse"],
                                          margin=bad_margin)

    def test_rankings_actual_mlp_linear_and_fallback(self):
        shape = (24, 80)
        target = np.zeros(shape, dtype=bool)
        target[8:13, 8:13] = True
        target[7:13, 28:34] = True
        target[9:13, 48:54] = True
        target[7:14, 68:73] = True
        base = make_base(np.full(shape, -0.5, dtype=np.float32))
        fitted = base["field"] > 0.0
        candidates = coast_shapes.candidates(target, fitted)
        self.assertEqual(len(candidates), 4)
        self.assertEqual(len({int((c["ellipse"][1] * 4) // 80)
                              for c in candidates}), 4)

        for method in ("mlp", "linear"):
            with mock.patch.object(
                    hybrid.coast_rank, "crossfit_scores",
                    wraps=hybrid.coast_rank.crossfit_scores) as spy:
                model = hybrid.refine(
                    base, target, candidates, residual_terms=2,
                    ranking=method)
            self.assertTrue(spy.called)
            self.assertEqual(spy.call_args.kwargs["method"], method)
            self.assertEqual(model["selection"]["requested_ranking"], method)
            self.assertEqual(model["selection"]["effective_ranking"], method)
            self.assertFalse(model["selection"]["fallback"])
            self.assertEqual(model["selection"]["selected"], 2)
            self.assertEqual(model["selection"]["land"], 2)
            self.assertEqual(model["ellipses"][0][0], True)
            np.testing.assert_array_equal(
                model["field"],
                composed_expected(base["field"], model["ellipses"]))
        for method in ("area", "exact"):
            model = hybrid.refine(
                base, target, candidates, residual_terms=2, ranking=method)
            self.assertEqual(model["selection"]["effective_ranking"], method)
            self.assertFalse(model["selection"]["fallback"])
            self.assertEqual(len(model["ellipses"]), 2)

        # Zero candidates is an explicit fallback to exact.
        for method in ("mlp", "linear"):
            empty = hybrid.refine(
                base, target, [], residual_terms=2, ranking=method)
            self.assertEqual(empty["selection"]["requested_ranking"], method)
            self.assertEqual(empty["selection"]["effective_ranking"], "exact")
            self.assertIs(empty["selection"]["fallback"], True)
            self.assertEqual(empty["selection"]["selected"], 0)
            self.assertEqual(empty["ellipses"], [])
            np.testing.assert_array_equal(
                empty["field"], np.clip(base["field"], -1, 1))

        # One longitude group also explicitly falls back to exact.
        one_band = candidates[:1]
        fallback = hybrid.refine(
            base, target, one_band, residual_terms=1, ranking="mlp")
        exact = hybrid.refine(
            base, target, one_band, residual_terms=1, ranking="exact")
        self.assertEqual(fallback["selection"]["requested_ranking"], "mlp")
        self.assertEqual(fallback["selection"]["effective_ranking"], "exact")
        self.assertIs(fallback["selection"]["fallback"], True)
        self.assertEqual(fallback["selection"]["fallback_reason"],
                         "fewer_than_2_longitude_groups")
        self.assertEqual(fallback["ellipses"], exact["ellipses"])
        self.assertEqual(fallback["digest"], exact["digest"])
        np.testing.assert_array_equal(fallback["field"], exact["field"])

        # Isolated bonus is identical across ranking modes and ties are stable.
        manual = [dict(item) for item in candidates]
        manual[0]["isolated"] = False
        manual[1]["isolated"] = True
        manual[2]["isolated"] = True
        manual[3]["isolated"] = True
        for method in ("area", "exact", "mlp", "linear"):
            result = hybrid.refine(
                base, target, manual, residual_terms=1, ranking=method)
            self.assertEqual(result["selection"]["selected"], 1)
            self.assertIn(result["ellipses"][0], [m["ellipse"] for m in manual])
        tie_manual = [manual_candidate(
            (True, 12.0, 12.0, 0.2, 0.0, 0.2), area=5, gain=7),
            manual_candidate((True, 60.0, 12.0, 0.2, 0.0, 0.2),
                             area=5, gain=7)]
        stable_target = np.zeros(shape, dtype=bool)
        for item in tie_manual:
            ys, xs, q = coast_shapes.support(shape, item["ellipse"], 1.0)
            stable_target[ys[q < 1.0], xs[q < 1.0]] = True
        tied = hybrid.refine(
            base, stable_target, tie_manual, residual_terms=1,
            ranking="exact")
        self.assertEqual(len(tied["ellipses"]), 1)
        self.assertEqual(tied["ellipses"][0], tie_manual[0]["ellipse"])

    def test_tiny_fit_hybrid_end_to_end_and_input_unchanged(self):
        width = 64
        height = width // 2
        y, x = np.mgrid[0:height, 0:width]
        u = (x + 0.5) / width
        v = (y + 0.5) / height
        sdf = (np.sin(u * 4.0 * np.pi)
               + np.cos(v * 2.0 * np.pi) - 0.15).astype(np.float32)
        sdf_before = sdf.copy()
        model = hybrid.fit_hybrid(
            sdf, fit_width=32, base_terms=544, residual_terms=20,
            iterations=1, ranking="exact")
        np.testing.assert_array_equal(sdf, sdf_before)
        for key in ("width", "height", "count", "digest", "fine_terms",
                    "coarse_terms", "field", "sign_error", "ellipses",
                    "selection"):
            self.assertIn(key, model)
        self.assertEqual((model["width"], model["height"]), (64, 32))
        self.assertEqual(model["field"].dtype, np.float32)
        self.assertEqual(model["count"],
                         len(model["fine_terms"]) + len(model["ellipses"]))
        self.assertLessEqual(model["count"], 544 + 20)
        self.assertEqual(model["fine_terms"],
                         model["fine_terms"][:len(model["fine_terms"])])
        self.assertTrue(all(isinstance(e, tuple) and len(e) == 6
                            for e in model["ellipses"]))
        self.assertRegex(model["digest"], r"^[0-9a-f]{64}$")
        self.assertAlmostEqual(
            model["sign_error"],
            float(np.mean((model["field"] > 0) != (sdf > 0))))
        json.dumps(model["selection"], sort_keys=True)
        self.assertEqual(model["selection"]["requested_ranking"], "exact")
        self.assertEqual(model["selection"]["effective_ranking"], "exact")


if __name__ == "__main__":
    unittest.main()
