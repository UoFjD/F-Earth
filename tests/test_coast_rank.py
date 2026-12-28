import json
from pathlib import Path
import sys
import unittest
from unittest import mock
import warnings

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import coast_rank  # noqa: E402


def nonlinear_problem():
    rng = np.random.default_rng(7)
    n = 240
    features = rng.uniform(-2.0, 2.0, size=(n, 3))
    gains = (0.2
             + 2.0 * np.exp(-0.8 * (features[:, 0] ** 2
                                    + features[:, 1] ** 2))
             + 0.5 * np.maximum(features[:, 2], 0.0))
    groups = (np.arange(n) // 40).astype(np.int64)
    return features, gains, groups


class CoastRankTests(unittest.TestCase):
    def test_reproducible_and_original_order(self):
        features, gains, groups = nonlinear_problem()
        first = coast_rank.crossfit_scores(
            features, gains, groups, method="mlp", seed=20261228,
            iterations=40)
        second = coast_rank.crossfit_scores(
            features, gains, groups, method="mlp", seed=20261228,
            iterations=40)
        self.assertEqual(first.shape, (len(gains),))
        self.assertEqual(first.dtype, np.float64)
        np.testing.assert_array_equal(first, second)
        self.assertTrue(np.isfinite(first).all())
        self.assertTrue((first >= 0.0).all())

        linear_first = coast_rank.crossfit_scores(
            features, gains, groups, method="linear")
        linear_second = coast_rank.crossfit_scores(
            features, gains, groups, method="linear")
        np.testing.assert_array_equal(linear_first, linear_second)
        self.assertTrue(np.isfinite(linear_first).all())
        self.assertTrue((linear_first >= 0.0).all())

    def test_withheld_label_perturbation_cannot_change_group_prediction(self):
        features, gains, groups = nonlinear_problem()
        for method in ("mlp", "linear"):
            baseline = coast_rank.crossfit_scores(
                features, gains, groups, method=method, iterations=30)
            target_group = np.unique(groups)[2]
            held_out = groups == target_group
            perturbed_gains = gains.copy()
            perturbed_gains[held_out] = (
                perturbed_gains[held_out] * 0.01 + 137.0)
            changed = coast_rank.crossfit_scores(
                features, perturbed_gains, groups, method=method,
                iterations=30)
            np.testing.assert_array_equal(
                baseline[held_out], changed[held_out])

    def test_nonlinear_mlp_beats_linear_ridge(self):
        features, gains, groups = nonlinear_problem()
        linear = coast_rank.crossfit_scores(
            features, gains, groups, method="linear")
        mlp = coast_rank.crossfit_scores(
            features, gains, groups, method="mlp")
        target = np.log1p(gains)
        linear_error = float(np.mean((np.log1p(linear) - target) ** 2))
        mlp_error = float(np.mean((np.log1p(mlp) - target) ** 2))
        self.assertLess(mlp_error, linear_error * 0.5)
        self.assertLess(mlp_error, 0.05)

    def test_degenerate_features_targets_and_extreme_values(self):
        n = 24
        groups = np.repeat(np.arange(4), 6)
        constant = np.ones((n, 3), dtype=np.float64) * 2.5
        constant[:, 1] = 0.0
        for method in ("mlp", "linear"):
            zero = coast_rank.crossfit_scores(
                constant, np.zeros(n), groups, method=method)
            self.assertTrue(np.isfinite(zero).all())
            self.assertTrue((zero == 0.0).all())

            fixed = coast_rank.crossfit_scores(
                constant, np.full(n, 5.0), groups, method=method)
            self.assertTrue(np.isfinite(fixed).all())
            np.testing.assert_allclose(fixed, 5.0, rtol=0, atol=1e-9)

            tiny = coast_rank.crossfit_scores(
                constant, 1.0 + np.arange(n) * 1e-15, groups,
                method=method)
            self.assertTrue(np.isfinite(tiny).all())
            self.assertTrue((tiny >= 0.0).all())

        extreme = np.ones((n, 3), dtype=np.float64)
        extreme[:, 0] = np.linspace(-2.0, 2.0, n)
        extreme[0] = [1e12, -1e12, 5e8]
        gains = 0.1 + np.abs(np.linspace(-3.0, 3.0, n))
        for method in ("mlp", "linear"):
            predicted = coast_rank.crossfit_scores(
                extreme, gains, groups, method=method, iterations=20)
            self.assertTrue(np.isfinite(predicted).all())
            self.assertTrue((predicted >= 0.0).all())

        single = coast_rank.crossfit_scores(
            np.array([[0.0], [1.0]]), np.array([0.0, 2.0]),
            np.array([0, 1]), method="mlp", iterations=5)
        self.assertTrue(np.isfinite(single).all())
        self.assertTrue((single >= 0.0).all())

    def test_constant_training_feature_has_zero_heldout_contribution(self):
        base_features = np.random.default_rng(567).standard_normal((400, 5))
        groups = np.arange(400) % 4
        gains = np.abs(base_features[:, 1]) ** 2 * 10.0
        held_out = groups == 1
        for constant in (0.0, 33333.3, 1000000.1, 1.22e145):
            features = base_features.copy()
            features[:, 4] = constant
            changed_features = features.copy()
            changed_features[held_out, 4] = 30.0
            for method in ("linear", "mlp"):
                with self.subTest(constant=constant, method=method):
                    baseline = coast_rank.crossfit_scores(
                        features, gains, groups, method=method, iterations=30)
                    changed = coast_rank.crossfit_scores(
                        changed_features, gains, groups, method=method,
                        iterations=30)
                    np.testing.assert_array_equal(
                        baseline[held_out], changed[held_out])
                    self.assertTrue(np.isfinite(baseline).all())
                    self.assertTrue((baseline >= 0.0).all())

    def test_huge_finite_features_do_not_warn_or_overflow(self):
        n = 32
        groups = np.repeat(np.arange(4), n // 4)
        gains = 0.5 + np.abs(np.linspace(-2.0, 2.0, n))
        cases = []
        constant_huge = np.empty((n, 4), dtype=np.float64)
        constant_huge[:, 0] = np.linspace(-2.0, 2.0, n)
        constant_huge[:, 1] = 1e308
        constant_huge[:, 2] = -1e308
        constant_huge[:, 3] = 1e-300
        cases.append(constant_huge)
        varied_huge = np.empty((n, 3), dtype=np.float64)
        varied_huge[:, 0] = 1e308 * np.linspace(-1.0, 1.0, n)
        varied_huge[:, 1] = 1e200 * np.linspace(-1.0, 1.0, n)
        varied_huge[:, 2] = 1e308
        cases.append(varied_huge)
        huge_test = np.random.default_rng(3).uniform(0.0, 1.0, size=(n, 2))
        huge_test[groups == 1, 0] = 1e308
        cases.append(huge_test)
        for case_index, features in enumerate(cases):
            for method in ("linear", "mlp"):
                with self.subTest(case=case_index, method=method):
                    with warnings.catch_warnings(record=True) as caught:
                        warnings.simplefilter("always")
                        predicted = coast_rank.crossfit_scores(
                            features, gains, groups, method=method,
                            iterations=10)
                    runtime = [item for item in caught
                               if issubclass(item.category, RuntimeWarning)]
                    self.assertEqual(runtime, [])
                    self.assertEqual(predicted.shape, (n,))
                    self.assertTrue(np.isfinite(predicted).all())
                    self.assertTrue((predicted >= 0.0).all())

    def test_invalid_optimizer_and_nonfinite_parameters_raise(self):
        features = np.random.default_rng(5).normal(size=(12, 2))
        gains = np.arange(12, dtype=np.float64)
        groups = np.arange(12) % 3
        parameter_count = (features.shape[1] * coast_rank.HIDDEN_UNITS
                           + 2 * coast_rank.HIDDEN_UNITS + 1)

        class Result:
            def __init__(self, x):
                self.x = x

        for bad_x in (
            np.full(parameter_count, np.nan),
            np.full(parameter_count, np.inf),
            np.zeros(parameter_count - 1),
            None,
        ):
            with self.subTest(size=None if bad_x is None else bad_x.shape):
                with mock.patch.object(
                        coast_rank, "minimize", return_value=Result(bad_x)):
                    with self.assertRaises(ValueError):
                        coast_rank.crossfit_scores(
                            features, gains, groups, method="mlp",
                            iterations=2)

        huge_theta = np.full(parameter_count, 1e308)
        with mock.patch.object(
                coast_rank, "minimize", return_value=Result(huge_theta)):
            with self.assertRaises(ValueError):
                coast_rank.crossfit_scores(
                    features, gains, groups, method="mlp", iterations=2)

        for bad_weights in (
            np.full(2, np.nan),
            np.full(2, np.inf),
        ):
            with mock.patch.object(
                    coast_rank.np.linalg, "solve",
                    return_value=bad_weights):
                with self.assertRaises(ValueError):
                    coast_rank.crossfit_scores(
                        features, gains, groups, method="linear")

    def test_validation_rejects_invalid_inputs(self):
        features = np.array([[0.0, 1.0], [1.0, 0.0], [2.0, 1.0],
                             [0.5, -1.0]])
        gains = np.array([1.0, 2.0, 0.0, 3.0])
        groups = np.array([0, 0, 1, 1])
        crossfit = coast_rank.crossfit_scores

        for bad_features in (
            np.zeros(4),
            np.zeros((2, 2, 2)),
            np.zeros((4, 0)),
            np.array([[0.0, np.nan]] * 4),
            np.array([[0.0, np.inf]] * 4),
            np.ones((4, 2), dtype=bool),
            np.ones((4, 2), dtype=complex),
            np.array([["a", "b"]] * 4),
        ):
            with self.assertRaises(ValueError):
                crossfit(bad_features, gains, groups)
        for bad_gains in (
            np.zeros(3),
            np.zeros((4, 1)),
            np.array([1.0, -0.1, 2.0, 3.0]),
            np.array([1.0, np.nan, 2.0, 3.0]),
            np.array([1.0, np.inf, 2.0, 3.0]),
            np.ones(4, dtype=bool),
            np.ones(4, dtype=complex),
        ):
            with self.assertRaises(ValueError):
                crossfit(features, bad_gains, groups)
        for bad_groups in (
            np.zeros(3, dtype=int),
            np.array([0.0, 0.0, 1.0, 1.0]),
            np.array([0.5, 0.5, 1.0, 1.0]),
            np.array([True, False, True, False]),
            np.array(["a", "a", "b", "b"]),
            np.array([0, 0, 0, 0]),
            np.zeros((4, 1), dtype=int),
            np.array([0, 1, 2]),
        ):
            with self.assertRaises(ValueError):
                crossfit(features, gains, bad_groups)
        with self.assertRaises(ValueError):
            crossfit(features, gains, groups, method="tree")
        with self.assertRaises(ValueError):
            crossfit(features, gains, groups, seed=-1)
        with self.assertRaises(ValueError):
            crossfit(features, gains, groups, seed=True)
        with self.assertRaises(ValueError):
            crossfit(features, gains, groups, iterations=0)
        with self.assertRaises(ValueError):
            crossfit(features, gains, groups, iterations=1.5)
        with self.assertRaises(ValueError):
            crossfit(features, gains, groups, iterations=True)
        with self.assertRaises(ValueError):
            crossfit(np.zeros((0, 2)), np.zeros(0), np.zeros(0, dtype=int))
        # Sanity check that valid inputs are JSON-safe numeric output.
        scores = crossfit(features, gains, groups, iterations=5)
        json.dumps(scores.tolist())


if __name__ == "__main__":
    unittest.main()
