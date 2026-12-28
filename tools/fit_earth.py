"""Reproducible multiresolution tent fit and Lua emitter for F-Earth M1."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import struct

import numpy as np
from scipy.optimize import minimize

import emit_earth

DEFAULT_TERMS = 11500
DEFAULT_ITERATIONS = 20
MAX_TERMS = 20000
HINGE_SLOPE = 1.001
REGULARIZATION = 0.001


def level_steps(width):
    step = width // 32
    steps = []
    while step >= 1:
        steps.append(step)
        step //= 2
    return steps


def _validate_sdf(sdf):
    array = np.asarray(sdf)
    if array.ndim != 2:
        raise ValueError("SDF input must be a two-dimensional array")
    height, width = array.shape
    if height <= 0 or width != 2 * height:
        raise ValueError("SDF input shape must be H x 2H")
    if width < 32 or (width & (width - 1)) != 0:
        raise ValueError("SDF width must be a power of two >= 32")
    if array.dtype.kind not in "fiu":
        raise ValueError("SDF input must be numeric real values")
    if not np.isfinite(array).all():
        raise ValueError("SDF input must contain only finite values")
    return height, width


def _validate_limits(width, height, terms, iterations):
    if isinstance(terms, bool) or not isinstance(terms, (int, np.integer)):
        raise ValueError("terms must be an integer")
    terms = int(terms)
    if terms >= MAX_TERMS:
        raise ValueError(f"terms must be less than {MAX_TERMS}")
    steps = level_steps(width)
    shapes = [(height // step + 1, width // step) for step in steps]
    base_count = shapes[0][0] * shapes[0][1]
    if terms < base_count:
        raise ValueError(f"terms must be at least the dense coarse count {base_count}")
    if isinstance(iterations, bool) or not isinstance(iterations, (int, np.integer)):
        raise ValueError("iterations must be an integer")
    iterations = int(iterations)
    if iterations < 1:
        raise ValueError("iterations must be a positive integer")
    return terms, iterations, steps, shapes


def prolongate2(grid):
    """Exact 2x bilinear prolongation, periodic in columns only."""
    rows, cols = grid.shape
    horizontal = np.empty((rows, cols * 2), dtype=np.float64)
    horizontal[:, 0::2] = grid
    if cols > 1:
        horizontal[:, 1:-1:2] = 0.5 * (grid[:, :-1] + grid[:, 1:])
    horizontal[:, -1] = 0.5 * (grid[:, -1] + grid[:, 0])
    result = np.empty((rows * 2 - 1, cols * 2), dtype=np.float64)
    result[0::2, :] = horizontal
    if rows > 1:
        result[1::2, :] = 0.5 * (horizontal[:-1, :] + horizontal[1:, :])
    return result


def _adjoint_rows(rows):
    even = rows[:, 0::2]
    odd = rows[:, 1::2]
    result = even.copy()
    result += 0.5 * odd
    result[:, 0] += 0.5 * odd[:, -1]
    result[:, 1:] += 0.5 * odd[:, :-1]
    return result


def adjoint_prolongate2(gradient):
    """Exact transpose of prolongate2, including the horizontal seam."""
    fine_rows, fine_cols = gradient.shape
    rows = (fine_rows + 1) // 2
    cols = fine_cols // 2
    result = _adjoint_rows(gradient[0::2, :])
    if rows > 1:
        odd_rows = _adjoint_rows(gradient[1::2, :])
        result[:-1, :] += 0.5 * odd_rows
        result[1:, :] += 0.5 * odd_rows
    return result


def evaluate_field(coeffs, steps, height):
    grid = coeffs[0]
    for index in range(1, len(coeffs)):
        grid = prolongate2(grid)
        grid += coeffs[index]
    return grid[:height, :]


def _loss_and_gradient(field, target, land):
    diff = field - target
    diff_at_least_zero = diff >= 0
    active = land != diff_at_least_zero
    all_sq = float(np.vdot(diff, diff))
    active_values = diff[active]
    active_sq = float(np.vdot(active_values, active_values))
    del active_values
    loss = (active_sq + REGULARIZATION * all_sq) / diff.size
    gradient = diff
    gradient *= (2.0 / diff.size) * HINGE_SLOPE
    inactive = ~active
    gradient[inactive] *= REGULARIZATION / HINGE_SLOPE
    return loss, gradient


def _active_indices(active_masks):
    return [np.flatnonzero(mask.reshape(-1)) for mask in active_masks]


def _optimize_active(coeffs, active_masks, steps, shapes, target, land,
                     iterations):
    height = target.shape[0]
    indices = _active_indices(active_masks)
    flat_coeffs = [grid.reshape(-1) for grid in coeffs]
    segments = []
    segment_by_level = [None] * len(steps)
    offset = 0
    for level, index in enumerate(indices):
        if index.size:
            segment = (level, index, offset, int(index.size))
            segments.append(segment)
            segment_by_level[level] = segment
            offset += int(index.size)
    x0 = np.empty(offset, dtype=np.float64)
    for level, index, start, size in segments:
        x0[start:start + size] = flat_coeffs[level][index] * steps[level]

    final_grid = shapes[-1]
    grad_workspace = np.zeros(final_grid, dtype=np.float64)

    def objective(values):
        for level, index, start, size in segments:
            flat_coeffs[level][index] = values[start:start + size] / steps[level]
        field = evaluate_field(coeffs, steps, height)
        loss, grad_field = _loss_and_gradient(field, target, land)
        del field
        grad_workspace[:height, :] = grad_field
        del grad_field
        grad_values = np.empty_like(values)
        grad_grid = grad_workspace
        for level in range(len(steps) - 1, -1, -1):
            segment = segment_by_level[level]
            if segment is not None:
                _, index, start, size = segment
                grad_values[start:start + size] = (
                    grad_grid.reshape(-1)[index] / steps[level])
            if level > 0:
                grad_grid = adjoint_prolongate2(grad_grid)
        return loss, grad_values

    result = minimize(
        objective, x0, jac=True, method="L-BFGS-B",
        options={"maxiter": iterations, "maxcor": 10,
                 "ftol": 1e-12, "gtol": 1e-8},
    )
    final_x = result.x
    if not np.isfinite(final_x).all():
        raise ValueError("optimization produced non-finite coefficients")
    for level, index, start, size in segments:
        flat_coeffs[level][index] = final_x[start:start + size] / steps[level]
    return coeffs, result


def _top_local_indices(scores, valid_count, limit):
    if valid_count <= 0 or limit <= 0:
        return np.empty(0, dtype=np.int64)
    flat = scores.reshape(-1)
    take = min(limit, valid_count)
    if take >= valid_count:
        indices = np.flatnonzero(np.isfinite(flat))
        order = np.lexsort((indices, -flat[indices]))
        return indices[order]
    threshold_index = flat.size - take
    threshold = np.partition(flat, threshold_index)[threshold_index]
    above = np.flatnonzero(flat > threshold)
    if above.size > take:
        order = np.lexsort((above, -flat[above]))
        return above[order][:take]
    remaining = take - above.size
    tied = np.flatnonzero(flat == threshold)[:remaining]
    selected = np.concatenate((above, tied))
    order = np.lexsort((selected, -flat[selected]))
    return selected[order]


def _select_new_nodes(coeffs, steps, shapes, active_masks, target, land,
                      needed):
    if needed <= 0:
        return [np.empty(0, dtype=np.int64) for _ in steps]
    height, width = target.shape
    field = evaluate_field(coeffs, steps, height)
    _, grad_field = _loss_and_gradient(field, target, land)
    del field
    grad_grid = np.zeros(shapes[-1], dtype=np.float64)
    grad_grid[:height, :] = grad_field
    del grad_field

    candidates = []
    active_counts = [int(mask.sum()) for mask in active_masks]
    last_level = len(steps) - 1
    for level in range(last_level, -1, -1):
        step = steps[level]
        scores = np.abs(grad_grid)
        if step != 1:
            scores /= float(step) ** 0.9
        scores[active_masks[level]] = -np.inf
        excluded = 0
        if level == last_level and level > 0:
            scores[-1, :] = -np.inf
            excluded = scores.shape[1]
        valid_count = scores.size - active_counts[level] - excluded
        if valid_count > 0:
            indices = _top_local_indices(scores, valid_count, needed)
            if indices.size:
                flat_scores = scores.reshape(-1)
                for index in indices:
                    candidates.append(
                        (float(flat_scores[index]), level, int(index)))
        del scores
        if level > 0:
            grad_grid = adjoint_prolongate2(grad_grid)

    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
    chosen = candidates[:needed]
    by_level = [np.empty(0, dtype=np.int64) for _ in steps]
    grouped = [[] for _ in steps]
    for _, level, index in chosen:
        grouped[level].append(index)
    for level, indices in enumerate(grouped):
        if indices:
            by_level[level] = np.asarray(indices, dtype=np.int64)
    return by_level


def _active_terms(coeffs, active_masks, steps):
    terms = []
    for level, (step, grid, mask) in enumerate(zip(steps, coeffs, active_masks)):
        indices = np.flatnonzero(mask.reshape(-1))
        flat = grid.reshape(-1)
        rows, cols = np.divmod(indices, grid.shape[1])
        for row, col, index in zip(rows, cols, indices):
            terms.append((int(step), int(row), int(col), float(flat[index])))
    return terms


def compute_digest(width, height, fine_terms, coarse_terms):
    digest = sha256()
    digest.update(struct.pack("<II", int(width), int(height)))
    digest.update(struct.pack("<I", len(fine_terms)))
    for step, row, col, value in fine_terms:
        digest.update(struct.pack("<IIId",
                                  int(step), int(row), int(col), float(value)))
    digest.update(struct.pack("<I", len(coarse_terms)))
    for step, row, col, value in coarse_terms:
        digest.update(struct.pack("<IIId",
                                  int(step), int(row), int(col), float(value)))
    return digest.hexdigest()


def fit_sdf(sdf, terms=DEFAULT_TERMS, iterations=DEFAULT_ITERATIONS):
    height, width = _validate_sdf(sdf)
    terms, iterations, steps, shapes = _validate_limits(
        width, height, terms, iterations)
    land = np.asarray(sdf) > 0
    target = np.ones((height, width), dtype=np.int8)
    target[~land] = -1

    coeffs = [np.zeros(shape, dtype=np.float64) for shape in shapes]
    active_masks = [np.zeros(shape, dtype=bool) for shape in shapes]
    active_masks[0][:, :] = True

    coeffs, _ = _optimize_active(
        coeffs, active_masks, steps, shapes, target, land, iterations)
    coarse_grid = coeffs[0].copy()

    selectable = sum(mask.size for mask in active_masks)
    if len(steps) > 1:
        selectable -= shapes[-1][1]
    target_count = min(terms, selectable)
    current_count = int(active_masks[0].sum())
    while current_count < target_count:
        next_count = min(target_count,
                         max(current_count + 1,
                             int(math.ceil(current_count * 1.5))))
        needed = next_count - current_count
        added = _select_new_nodes(
            coeffs, steps, shapes, active_masks, target, land, needed)
        for level, indices in enumerate(added):
            if indices.size:
                active_masks[level].reshape(-1)[indices] = True
        current_count += sum(int(indices.size) for indices in added)
        if current_count < next_count:
            break
        coeffs, _ = _optimize_active(
            coeffs, active_masks, steps, shapes, target, land, iterations)

    fine_terms = _active_terms(coeffs, active_masks, steps)
    coarse_terms = []
    for row in range(coarse_grid.shape[0]):
        for col in range(coarse_grid.shape[1]):
            coarse_terms.append(
                (int(steps[0]), int(row), int(col), float(coarse_grid[row, col])))
    digest = compute_digest(width, height, fine_terms, coarse_terms)
    field = evaluate_field(coeffs, steps, height)
    sign_error = float(np.mean((field > 0) != land))
    return {
        "width": int(width),
        "height": int(height),
        "count": int(len(fine_terms)),
        "digest": digest,
        "fine_terms": fine_terms,
        "coarse_terms": coarse_terms,
        "field": field,
        "sign_error": sign_error,
    }


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Fit the deterministic F-Earth multiresolution tent model")
    parser.add_argument("input", type=Path, help="input SDF .npy (H x 2H)")
    parser.add_argument("output", type=Path, help="output generated Lua module")
    parser.add_argument("--terms", type=int, default=DEFAULT_TERMS)
    parser.add_argument("--iterations", type=int, default=DEFAULT_ITERATIONS)
    parser.add_argument("--field", type=Path,
                        help="optional output full fine prediction .npy")
    return parser


def main(argv=None):
    parser = _parse_args(argv)
    args = parser.parse_args(argv)
    try:
        sdf = np.load(args.input, allow_pickle=False)
        model = fit_sdf(sdf, terms=args.terms, iterations=args.iterations)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    emit_earth.write_lua(
        args.output, model["width"], model["height"], model["count"],
        model["digest"], model["fine_terms"], model["coarse_terms"])
    if args.field is not None:
        args.field.parent.mkdir(parents=True, exist_ok=True)
        with args.field.open("wb") as handle:
            np.save(handle, model["field"].astype(np.float32))
    metadata = {
        "width": model["width"],
        "height": model["height"],
        "count": model["count"],
        "digest": model["digest"],
        "sign_error": model["sign_error"],
        "iterations": int(args.iterations),
    }
    print(json.dumps(metadata, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
