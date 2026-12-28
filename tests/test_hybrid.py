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
import generalize  # noqa: E402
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


def broken_strait_masks():
    shape = (96, 160)
    target = np.ones(shape, dtype=bool)
    target[24:72, 12:56] = False
    target[24:72, 104:148] = False
    target[44:52, 56:104] = False
    fitted = target.copy()
    fitted[44:52, 76:84] = True
    field = np.where(fitted, 0.5, -0.5).astype(np.float32)
    return make_base(field, digest="strait-base"), target, fitted


def isthmus_masks():
    shape = (112, 176)
    target = np.ones(shape, dtype=bool)
    target[30:82, 10:40] = False
    target[30:82, 136:166] = False
    target[40:72, 40:136] = False
    target[40:62, 84:88] = True
    fitted = target.copy()
    gap = np.zeros(shape, dtype=bool)
    gap[40:72, 72:100] = True
    gap[40:62, 84:88] = False
    fitted[gap] = True
    field = np.where(fitted, 0.5, -0.5).astype(np.float32)
    return make_base(field, digest="isthmus-base"), target, fitted


def bay_masks(shift=0):
    shape = (96, 160)
    y, x = np.mgrid[0:shape[0], 0:shape[1]]
    fitted = np.ones(shape, dtype=bool)
    fitted[24:72, 12:56] = False
    target = fitted.copy()
    target[(x - 84) ** 2 + (y - 48) ** 2 <= 144] = False
    target[44:53, 56:77] = False
    field = np.where(fitted, 0.5, -0.5).astype(np.float32)
    if shift:
        target = np.roll(target, shift, axis=1)
        field = np.roll(field, shift, axis=1)
    base = make_base(field, digest="bay-base")
    candidate = manual_candidate(
        (False, float((84 + shift) % shape[1]), 48.0, 1.0 / 144.0,
         0.0, 1.0 / 144.0), area=452, gain=100, isolated=True)
    return base, target, candidate


def passage_ellipses_of(model):
    return [ellipse for ellipse in model["ellipses"]
            if ellipse[0] is False]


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

    def test_passage_planning_restores_broken_strait_and_accounts(self):
        base, target, _ = broken_strait_masks()
        base_field_before = base["field"].copy()
        target_before = target.copy()
        model = hybrid.refine(
            base, target, [], residual_terms=20, ranking="exact")
        np.testing.assert_array_equal(base["field"], base_field_before)
        np.testing.assert_array_equal(target, target_before)
        passages_stats = model["selection"]["passages"]
        self.assertEqual(set(passages_stats), {
            "budget", "detected_gaps", "eligible_gaps",
            "connected_paths", "terms", "budget_skips",
        })
        self.assertEqual(passages_stats["budget"], 4)
        self.assertEqual(passages_stats["detected_gaps"], 1)
        self.assertEqual(passages_stats["eligible_gaps"], 1)
        self.assertEqual(passages_stats["connected_paths"], 1)
        self.assertEqual(passages_stats["terms"], 2)
        self.assertEqual(passages_stats["budget_skips"], 0)
        self.assertNotIn("passage_budget", model["selection"])
        self.assertEqual(model["selection"]["selected"],
                         len(model["ellipses"]))
        self.assertEqual(model["selection"]["water"], 2)
        self.assertEqual(model["selection"]["land"], 0)
        self.assertEqual(model["selection"]["counts"],
                         {"land": 0, "water": 2})
        self.assertEqual(len(model["ellipses"]), 2)
        self.assertEqual(model["count"], len(model["fine_terms"]) + 2)
        for ellipse in model["ellipses"]:
            self.assertIs(ellipse[0], False)
            ys, xs, _ = coast_shapes.support(
                target.shape, ellipse, 1.0)
            self.assertFalse(np.any(target[ys, xs]))
        expected = composed_expected(base["field"], model["ellipses"])
        np.testing.assert_array_equal(model["field"], expected)
        before = base["field"] > 0.0
        before_labels, _ = generalize.periodic_labels(~before, 4)
        after_labels, _ = generalize.periodic_labels(
            ~(model["field"] > 0.0), 4)
        self.assertNotEqual(before_labels[30, 30],
                            before_labels[30, 130])
        self.assertEqual(after_labels[30, 30], after_labels[30, 130])
        self.assertLess(model["sign_error"],
                        float(np.mean(before != target)))
        repeat = hybrid.refine(
            base, target, [], residual_terms=20, ranking="exact")
        self.assertEqual(repeat["digest"], model["digest"])
        self.assertEqual(repeat["ellipses"], model["ellipses"])
        self.assertEqual(repeat["selection"], model["selection"])
        np.testing.assert_array_equal(repeat["field"], model["field"])
        self.assertEqual(
            model["digest"],
            hybrid._hybrid_digest(
                base, base["width"], base["height"], base["fine_terms"],
                base["coarse_terms"], model["ellipses"]))
        json.dumps(model["selection"], sort_keys=True)

    def test_passage_planning_does_not_cut_true_isthmus(self):
        base, target, _ = isthmus_masks()
        model = hybrid.refine(
            base, target, [], residual_terms=30, ranking="exact")
        passages_stats = model["selection"]["passages"]
        self.assertEqual(passages_stats["connected_paths"], 1)
        self.assertGreater(passages_stats["terms"], 0)
        self.assertEqual(passages_stats["terms"],
                         len(model["ellipses"]))
        for ellipse in model["ellipses"]:
            ys, xs, _ = coast_shapes.support(
                target.shape, ellipse, 1.0)
            self.assertFalse(np.any(target[ys, xs]))
        self.assertTrue(np.all(model["field"][40:62, 84:88] > 0.0))
        post = model["field"] > 0.0
        labels, _ = generalize.periodic_labels(~post, 4)
        self.assertEqual(labels[50, 25], labels[50, 150])
        expected = composed_expected(base["field"], model["ellipses"])
        np.testing.assert_array_equal(model["field"], expected)

    def test_passage_planning_conflicts_with_competing_land_ellipse(self):
        base, target, _ = broken_strait_masks()
        base["field"][36:44, 76:88] = -0.5
        base["digest"] = "competing-land-base"
        competing = manual_candidate(
            (True, 82.0, 44.0, 0.04, 0.0, 0.04),
            area=100, gain=100000, isolated=True)
        model = hybrid.refine(
            base, target, [competing], residual_terms=20, ranking="exact")
        rejected = model["selection"]["rejected"]
        self.assertGreaterEqual(
            rejected["conflict"] + rejected["redundant"]
            + rejected["unsafe"], 1)
        self.assertNotIn(competing["ellipse"], model["ellipses"])
        passage_terms = model["selection"]["passages"]["terms"]
        self.assertGreater(passage_terms, 0)
        self.assertEqual(
            model["selection"]["passages"]["connected_paths"], 1)
        self.assertEqual(model["selection"]["land"], 0)
        self.assertEqual(model["selection"]["water"], passage_terms)
        self.assertEqual(len(model["ellipses"]), passage_terms)
        np.testing.assert_array_equal(
            model["field"],
            composed_expected(base["field"], model["ellipses"]))

    def test_passage_budgets_zero_tight_ablation_and_unused_capacity(self):
        base, target, _ = broken_strait_masks()
        for bad_budget in (-1, 1.5, True, "2"):
            with self.assertRaises(ValueError):
                hybrid.refine(
                    base, target, [], residual_terms=5,
                    passage_budget=bad_budget)
        with self.assertRaises(ValueError):
            hybrid.refine(
                base, target, [], residual_terms=5, passage_budget=6)

        tight = hybrid.refine(
            base, target, [], residual_terms=2, passage_budget=1)
        self.assertEqual(tight["ellipses"], [])
        self.assertEqual(tight["selection"]["passages"]["budget"], 1)
        self.assertEqual(tight["selection"]["passages"]["terms"], 0)
        self.assertEqual(tight["selection"]["passages"]["budget_skips"], 1)
        self.assertEqual(tight["selection"]["selected"], 0)
        np.testing.assert_array_equal(
            tight["field"], np.clip(base["field"], -1.0, 1.0))
        exact = hybrid.refine(
            base, target, [], residual_terms=2, passage_budget=2)
        self.assertEqual(exact["selection"]["passages"]["terms"], 2)
        self.assertEqual(exact["selection"]["passages"]["connected_paths"], 1)
        default = hybrid.refine(
            base, target, [], residual_terms=10)
        self.assertEqual(default["selection"]["passages"]["budget"], 2)
        self.assertEqual(default["selection"]["passages"]["connected_paths"], 1)

        with mock.patch.object(
                hybrid.passages, "plan_passages",
                side_effect=AssertionError("passages should be disabled")):
            ablated = hybrid.refine(
                base, target, [], residual_terms=20, passage_budget=0)
        self.assertEqual(ablated["ellipses"], [])
        self.assertEqual(ablated["selection"]["passages"]["budget"], 0)
        self.assertEqual(ablated["selection"]["passages"]["terms"], 0)
        self.assertEqual(ablated["selection"]["passages"]["connected_paths"], 0)

        with mock.patch.object(
                hybrid.passages, "plan_passages",
                side_effect=AssertionError("passages should be skipped")), \
                mock.patch.object(
                    hybrid, "_rank_candidates",
                    side_effect=AssertionError("ranking should be skipped")):
            zero = hybrid.refine(
                base, target,
                [manual_candidate((True, 5.0, 5.0, 0.2, 0.0, 0.2))],
                residual_terms=0)
        self.assertEqual(zero["ellipses"], [])
        self.assertEqual(zero["selection"]["selected"], 0)
        self.assertEqual(zero["selection"]["passages"]["budget"], 0)
        self.assertEqual(zero["selection"]["passages"]["terms"], 0)
        self.assertEqual(zero["selection"]["rejected"],
                         {"conflict": 0, "redundant": 0, "unsafe": 0})
        np.testing.assert_array_equal(
            zero["field"], np.clip(base["field"], -1.0, 1.0))

        accounting_field = base["field"].copy()
        hole_candidates = []
        for y in range(4, 28, 3):
            for x in range(5, 155, 6):
                if not (target[y, x] and target[y + 1, x + 1]):
                    continue
                accounting_field[y:y + 2, x:x + 2] = -0.5
                hole_candidates.append(manual_candidate(
                    (True, x + 0.5, y + 0.5, 1.0, 0.0, 1.0),
                    area=4, gain=10, isolated=True))
                if len(hole_candidates) >= 40:
                    break
            if len(hole_candidates) >= 40:
                break
        self.assertEqual(len(hole_candidates), 40)
        accounting_base = make_base(
            accounting_field, digest="accounting-base")
        model = hybrid.refine(
            accounting_base, target, hole_candidates, residual_terms=30)
        self.assertEqual(model["selection"]["selected"], 30)
        self.assertEqual(model["selection"]["passages"]["budget"], 6)
        self.assertEqual(model["selection"]["passages"]["terms"], 2)
        self.assertEqual(model["selection"]["water"], 2)
        self.assertEqual(model["selection"]["land"], 28)
        self.assertEqual(model["count"], 30)
        ablated = hybrid.refine(
            accounting_base, target, hole_candidates, residual_terms=30,
            passage_budget=0)
        self.assertEqual(ablated["selection"]["selected"], 30)
        self.assertEqual(ablated["selection"]["land"], 30)
        self.assertEqual(ablated["selection"]["water"], 0)

    def test_late_passage_restores_bay_interior_and_seam(self):
        for shift in (0, 76):
            with self.subTest(shift=shift):
                base, target, candidate = bay_masks(shift)
                field_before = base["field"].copy()
                target_before = target.copy()
                model = hybrid.refine(
                    base, target, [candidate], residual_terms=40)
                np.testing.assert_array_equal(base["field"], field_before)
                np.testing.assert_array_equal(target, target_before)
                stats = model["selection"]["passages"]
                self.assertEqual(set(stats), {
                    "budget", "detected_gaps", "eligible_gaps",
                    "connected_paths", "terms", "budget_skips",
                })
                self.assertEqual(stats["budget"], 8)
                self.assertEqual(stats["detected_gaps"], 1)
                self.assertEqual(stats["eligible_gaps"], 1)
                self.assertEqual(stats["connected_paths"], 1)
                self.assertEqual(stats["terms"], 2)
                self.assertEqual(stats["budget_skips"], 0)
                self.assertNotIn("passage_budget", model["selection"])
                self.assertEqual(model["selection"]["selected"], 3)
                self.assertEqual(model["selection"]["water"], 3)
                self.assertEqual(model["selection"]["land"], 0)
                self.assertEqual(len(model["ellipses"]), 3)
                self.assertEqual(model["ellipses"][0], candidate["ellipse"])
                for ellipse in model["ellipses"][1:]:
                    self.assertIs(ellipse[0], False)
                    ys, xs, _ = coast_shapes.support(
                        target.shape, ellipse, 1.0)
                    self.assertFalse(np.any(target[ys, xs]))
                self.assertTrue(np.all(model["field"][target] > 0.0))
                post = model["field"] > 0.0
                labels, _ = generalize.periodic_labels(~post, 4)
                left = (48, (30 + shift) % target.shape[1])
                bay = (48, (84 + shift) % target.shape[1])
                self.assertGreater(labels[left], 0)
                self.assertEqual(labels[left], labels[bay])
                np.testing.assert_array_equal(
                    model["field"],
                    composed_expected(base["field"], model["ellipses"]))
                if shift:
                    ys, xs, _ = coast_shapes.support(
                        target.shape, model["ellipses"][0], 1.0)
                    self.assertTrue(np.any(xs >= 148))
                    self.assertTrue(np.any(xs <= 11))

                tight = hybrid.refine(
                    base, target, [candidate], residual_terms=20,
                    passage_budget=1)
                tight_stats = tight["selection"]["passages"]
                self.assertEqual(tight_stats["budget"], 1)
                self.assertEqual(tight_stats["detected_gaps"], 1)
                self.assertEqual(tight_stats["eligible_gaps"], 1)
                self.assertEqual(tight_stats["connected_paths"], 0)
                self.assertEqual(tight_stats["terms"], 0)
                self.assertEqual(tight_stats["budget_skips"], 1)
                self.assertEqual(len(tight["ellipses"]), 1)
                self.assertEqual(tight["ellipses"][0], candidate["ellipse"])
                tight_post = tight["field"] > 0.0
                tight_labels, _ = generalize.periodic_labels(~tight_post, 4)
                self.assertNotEqual(tight_labels[left], tight_labels[bay])
                np.testing.assert_array_equal(
                    tight["field"],
                    composed_expected(base["field"], tight["ellipses"]))

                ablated = hybrid.refine(
                    base, target, [candidate], residual_terms=40,
                    passage_budget=0)
                self.assertEqual(ablated["selection"]["passages"], {
                    "budget": 0,
                    "detected_gaps": 0,
                    "eligible_gaps": 0,
                    "connected_paths": 0,
                    "terms": 0,
                    "budget_skips": 0,
                })
                self.assertEqual(ablated["ellipses"], [candidate["ellipse"]])
                ablated_post = ablated["field"] > 0.0
                ablated_labels, _ = generalize.periodic_labels(
                    ~ablated_post, 4)
                self.assertNotEqual(
                    ablated_labels[left], ablated_labels[bay])
                np.testing.assert_array_equal(
                    ablated["field"],
                    composed_expected(base["field"], ablated["ellipses"]))

    def test_late_passage_backfill_avoids_reclosure(self):
        base, target, _ = broken_strait_masks()
        field = base["field"].copy()
        holes = []
        for y in range(2, 22, 3):
            for x in range(5, 155, 6):
                if not (target[y, x] and target[y + 1, x + 1]
                        and target[y, x + 1] and target[y + 1, x]):
                    continue
                field[y:y + 2, x:x + 2] = -0.5
                holes.append((x + 0.5, y + 0.5))
                if len(holes) >= 23:
                    break
            if len(holes) >= 23:
                break
        self.assertEqual(len(holes), 23)

        def land_candidate(cx, cy, gain):
            return manual_candidate(
                (True, float(cx), float(cy), 1.0, 0.0, 1.0),
                area=4, gain=gain, isolated=False)

        candidates = [
            land_candidate(cx, cy, 1000 - index)
            for index, (cx, cy) in enumerate(holes[:20])
        ]
        competing = manual_candidate(
            (True, 81.0, 47.0, 0.0625, 0.0, 0.0625),
            area=100, gain=500, isolated=False)
        candidates.append(competing)
        candidates.extend(
            land_candidate(cx, cy, 400 - 10 * index)
            for index, (cx, cy) in enumerate(holes[20:23]))
        backfill_base = make_base(field, digest="backfill-base")
        model = hybrid.refine(
            backfill_base, target, candidates, residual_terms=25)
        stats = model["selection"]["passages"]
        self.assertEqual(stats, {
            "budget": 5,
            "detected_gaps": 1,
            "eligible_gaps": 1,
            "connected_paths": 1,
            "terms": 2,
            "budget_skips": 0,
        })
        self.assertEqual(model["selection"]["selected"], 25)
        self.assertEqual(model["selection"]["land"], 23)
        self.assertEqual(model["selection"]["water"], 2)
        self.assertGreaterEqual(model["selection"]["rejected"]["conflict"], 1)
        self.assertNotIn(competing["ellipse"], model["ellipses"])
        self.assertEqual(len(model["ellipses"]), 25)
        self.assertTrue(all(e[0] is True for e in model["ellipses"][:20]))
        self.assertTrue(all(e[0] is False for e in model["ellipses"][20:22]))
        self.assertTrue(all(e[0] is True for e in model["ellipses"][22:]))
        post = model["field"] > 0.0
        labels, _ = generalize.periodic_labels(~post, 4)
        self.assertEqual(labels[30, 30], labels[30, 130])
        for ellipse in model["ellipses"][20:22]:
            ys, xs, _ = coast_shapes.support(
                target.shape, ellipse, 1.0)
            self.assertFalse(np.any(target[ys, xs]))
        np.testing.assert_array_equal(
            model["field"],
            composed_expected(backfill_base["field"], model["ellipses"]))

    def test_zero_residual_fit_skips_candidate_generation(self):
        width = 64
        height = width // 2
        y, x = np.mgrid[0:height, 0:width]
        u = (x + 0.5) / width
        v = (y + 0.5) / height
        sdf = (np.sin(u * 4.0 * np.pi)
               + np.cos(v * 2.0 * np.pi) - 0.15).astype(np.float32)
        with mock.patch.object(
                hybrid.coast_shapes, "candidates") as candidates_spy, \
                mock.patch.object(
                    hybrid.passages, "plan_passages") as passages_spy:
            model = hybrid.fit_hybrid(
                sdf, fit_width=32, base_terms=544, residual_terms=0,
                iterations=1, ranking="mlp")
        candidates_spy.assert_not_called()
        passages_spy.assert_not_called()
        self.assertEqual(model["ellipses"], [])
        self.assertEqual(model["count"], len(model["fine_terms"]))
        self.assertEqual(model["selection"]["selected"], 0)
        self.assertEqual(model["selection"]["passages"]["budget"], 0)
        self.assertEqual(model["selection"]["passages"]["terms"], 0)
        self.assertEqual(model["selection"]["effective_ranking"], "exact")
        self.assertIs(model["selection"]["fallback"], True)
        with self.assertRaises(ValueError):
            hybrid.fit_hybrid(
                np.zeros((16, 32), dtype=np.float32), fit_width=32,
                base_terms=544, residual_terms=10, passage_budget=11)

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
