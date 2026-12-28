"""Cross-fitted candidate-gain prediction for M2 coastline ranking."""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize

HIDDEN_UNITS = 12
L2 = 1e-3
INPUT_CLIP = 8.0
_STD_EPS = 1e-12


def _validate(features, gains, groups, method, seed, iterations):
    if method not in ("mlp", "linear"):
        raise ValueError("method must be 'mlp' or 'linear'")
    if isinstance(seed, bool) or not isinstance(seed, (int, np.integer)):
        raise ValueError("seed must be a non-negative integer")
    seed = int(seed)
    if seed < 0:
        raise ValueError("seed must be a non-negative integer")
    if isinstance(iterations, bool) or not isinstance(
            iterations, (int, np.integer)):
        raise ValueError("iterations must be a positive integer")
    iterations = int(iterations)
    if iterations < 1:
        raise ValueError("iterations must be a positive integer")

    feature_array = np.asarray(features)
    if feature_array.ndim != 2:
        raise ValueError("features must be a 2-D array")
    if feature_array.shape[1] < 1:
        raise ValueError("features must have at least one column")
    if feature_array.dtype.kind not in "fiu":
        raise ValueError("features must be real numeric values")
    feature_array = feature_array.astype(np.float64, copy=False)
    if not np.isfinite(feature_array).all():
        raise ValueError("features must be finite")

    gain_array = np.asarray(gains)
    if gain_array.ndim != 1:
        raise ValueError("gains must be a 1-D array")
    if gain_array.dtype.kind not in "fiu":
        raise ValueError("gains must be real numeric values")
    gain_array = gain_array.astype(np.float64, copy=False)
    if not np.isfinite(gain_array).all():
        raise ValueError("gains must be finite")
    if np.any(gain_array < 0.0):
        raise ValueError("gains must be non-negative")

    group_array = np.asarray(groups)
    if group_array.ndim != 1:
        raise ValueError("groups must be a 1-D array")
    if group_array.dtype.kind not in "iu":
        raise ValueError("groups must be integer IDs")
    group_array = group_array.astype(np.int64, copy=False)

    if not (feature_array.shape[0] == gain_array.shape[0]
            == group_array.shape[0]):
        raise ValueError("features, gains and groups must have equal length")
    unique = np.unique(group_array)
    if unique.size < 2:
        raise ValueError("at least two groups are required for cross-fitting")
    return feature_array, gain_array, group_array, seed, iterations


def _standardize(train_x):
    dimensions = train_x.shape[1]
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        mean = np.mean(train_x, axis=0)
        scale = np.std(train_x, axis=0)
    bad = ~(np.isfinite(mean) & np.isfinite(scale))
    ref_scale = np.ones(dimensions, dtype=np.float64)
    mean_ref = np.asarray(mean, dtype=np.float64)
    scale_ref = np.asarray(scale, dtype=np.float64)
    if bad.any():
        column = train_x[:, bad]
        magnitude = np.max(np.abs(column), axis=0)
        safe_magnitude = np.where(magnitude > 0.0, magnitude, 1.0)
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
            scaled = column / safe_magnitude
            scaled_mean = np.mean(scaled, axis=0)
            centered = scaled - scaled_mean
            scaled_scale = np.sqrt(np.mean(centered * centered, axis=0))
        ref_scale[bad] = safe_magnitude
        mean_ref[bad] = scaled_mean
        scale_ref[bad] = scaled_scale
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        original_scale = scale_ref * ref_scale
    varies = np.min(train_x, axis=0) != np.max(train_x, axis=0)
    usable = (np.isfinite(mean_ref) & np.isfinite(scale_ref)
              & np.isfinite(original_scale) & varies & (scale_ref > 0.0)
              & (original_scale > _STD_EPS))
    scale_ref = np.where(usable, scale_ref, 1.0)
    return ref_scale, mean_ref, scale_ref, usable


def _transform(x, ref_scale, mean_ref, scale_ref, usable):
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        normalized = (x / ref_scale - mean_ref) / scale_ref
    normalized = np.where(usable, normalized, 0.0)
    return np.clip(normalized, -INPUT_CLIP, INPUT_CLIP)


def _target_stats(train_y):
    mean = float(np.mean(train_y))
    centered = train_y - mean
    scale = float(np.std(centered))
    if not np.isfinite(scale) or scale <= _STD_EPS * max(1.0, abs(mean)):
        return mean, 1.0, np.zeros_like(centered), True
    return mean, scale, centered / scale, False


def _inverse_gains(predicted_log, train_log):
    if not np.isfinite(predicted_log).all():
        raise ValueError("non-finite prediction produced")
    upper = float(np.clip(np.max(train_log) + 10.0, 50.0, 700.0))
    clipped = np.clip(predicted_log, 0.0, upper)
    return np.expm1(clipped)


def _fit_linear(train_x, train_log, test_x):
    ref_scale, mean_ref, scale_ref, usable = _standardize(train_x)
    train_norm = _transform(
        train_x, ref_scale, mean_ref, scale_ref, usable)
    test_norm = _transform(
        test_x, ref_scale, mean_ref, scale_ref, usable)
    y_mean, y_scale, z, constant = _target_stats(train_log)
    if constant:
        return _inverse_gains(np.full(test_x.shape[0], y_mean), train_log)
    n = train_norm.shape[0]
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        gram = (train_norm.T @ train_norm
                + (n * L2) * np.eye(train_norm.shape[1]))
        weights = np.linalg.solve(gram, train_norm.T @ z)
        bias = float(np.mean(z - train_norm @ weights))
    if (not np.isfinite(weights).all()) or not np.isfinite(bias):
        raise ValueError("non-finite fitted parameters")
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        predicted_norm = test_norm @ weights + bias
        predicted_log = predicted_norm * y_scale + y_mean
    return _inverse_gains(predicted_log, train_log)


def _fit_mlp(train_x, train_log, test_x, seed, iterations):
    ref_scale, mean_ref, scale_ref, usable = _standardize(train_x)
    train_norm = _transform(
        train_x, ref_scale, mean_ref, scale_ref, usable)
    test_norm = _transform(
        test_x, ref_scale, mean_ref, scale_ref, usable)
    y_mean, y_scale, z, constant = _target_stats(train_log)
    if constant:
        return _inverse_gains(np.full(test_x.shape[0], y_mean), train_log)

    samples, dimensions = train_norm.shape
    hidden = HIDDEN_UNITS
    rng = np.random.default_rng(seed)
    limit1 = np.sqrt(6.0 / (dimensions + hidden))
    limit2 = np.sqrt(6.0 / (hidden + 1))
    w1 = rng.uniform(-limit1, limit1, size=(dimensions, hidden))
    b1 = np.zeros(hidden, dtype=np.float64)
    w2 = rng.uniform(-limit2, limit2, size=hidden)
    b2 = 0.0
    size1 = dimensions * hidden
    size2 = size1 + hidden
    size3 = size2 + hidden

    def pack(a, c, b, d):
        return np.concatenate((a.reshape(-1), c, b, np.array([d])))

    def unpack(theta):
        return (theta[:size1].reshape(dimensions, hidden),
                theta[size1:size2], theta[size2:size3], theta[size3])

    initial = pack(w1, b1, w2, b2)

    def objective(theta):
        first, bias1, second, bias2 = unpack(theta)
        hidden_pre = train_norm @ first + bias1
        hidden_act = np.tanh(hidden_pre)
        predicted = hidden_act @ second + bias2
        error = predicted - z
        loss = float(np.mean(error * error)
                     + L2 * (np.sum(first * first) + np.sum(second * second)))
        d_pred = (2.0 / samples) * error
        grad_bias2 = float(np.sum(d_pred))
        grad_second = hidden_act.T @ d_pred + 2.0 * L2 * second
        d_act = np.outer(d_pred, second)
        d_pre = d_act * (1.0 - hidden_act * hidden_act)
        grad_first = train_norm.T @ d_pre + 2.0 * L2 * first
        grad_bias1 = np.sum(d_pre, axis=0)
        gradient = pack(grad_first, grad_bias1, grad_second, grad_bias2)
        return loss, gradient

    result = minimize(
        objective, initial, jac=True, method="L-BFGS-B",
        options={"maxiter": iterations, "maxcor": 10,
                 "ftol": 1e-12, "gtol": 1e-8},
    )
    raw_theta = getattr(result, "x", None)
    if raw_theta is None:
        raise ValueError("optimizer returned invalid parameters")
    try:
        theta = np.asarray(raw_theta, dtype=np.float64)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("optimizer returned invalid parameters") from exc
    if theta.shape != initial.shape:
        raise ValueError("optimizer returned invalid parameters")
    if not np.isfinite(theta).all():
        raise ValueError("optimizer returned non-finite parameters")
    first, bias1, second, bias2 = unpack(theta)
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        hidden_act = np.tanh(test_norm @ first + bias1)
        predicted_norm = hidden_act @ second + bias2
        predicted_log = predicted_norm * y_scale + y_mean
    return _inverse_gains(predicted_log, train_log)


def crossfit_scores(features, gains, groups, *, method="mlp",
                    seed=20261228, iterations=80):
    """Predict non-negative gains out-of-group using shape features only."""
    feature_array, gain_array, group_array, seed, iterations = _validate(
        features, gains, groups, method, seed, iterations)
    predictions = np.empty(gain_array.shape[0], dtype=np.float64)
    for group_id in np.unique(group_array):
        held_out = group_array == group_id
        training = ~held_out
        train_x = feature_array[training]
        test_x = feature_array[held_out]
        train_log = np.log1p(gain_array[training])
        if method == "mlp":
            fold = _fit_mlp(train_x, train_log, test_x, seed, iterations)
        else:
            fold = _fit_linear(train_x, train_log, test_x)
        predictions[held_out] = fold
    predictions = np.asarray(predictions, dtype=np.float64)
    if not np.isfinite(predictions).all():
        raise ValueError("non-finite prediction produced")
    return np.maximum(predictions, 0.0)
