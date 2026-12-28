"""Multiresolution fitting helpers: strided base fit, lifting and rendering."""
from __future__ import annotations

import math

import numpy as np

import fit_earth

_RENDER_BLOCK_ELEMS = 1_000_000


def _normalize_terms(width, height, terms):
    normalized = []
    try:
        iterator = iter(terms)
    except TypeError as exc:
        raise ValueError("terms must be an iterable of (step, row, col, value)") from exc
    for term in iterator:
        try:
            step, row, col, value = term
        except (TypeError, ValueError) as exc:
            raise ValueError("each term must be (step, row, col, value)") from exc
        for name, item in (("step", step), ("row", row), ("col", col)):
            if isinstance(item, bool) or not isinstance(
                    item, (int, np.integer)):
                raise ValueError(f"term {name} must be an integer")
        step, row, col = int(step), int(row), int(col)
        if step <= 0:
            raise ValueError("term step must be positive")
        if width % step != 0 or height % step != 0:
            raise ValueError("term step must divide both lattice dimensions")
        if row < 0 or row > height // step:
            raise ValueError("term row outside lattice bounds")
        if col < 0 or col >= width // step:
            raise ValueError("term col outside lattice bounds")
        if isinstance(value, bool) or not isinstance(
                value, (int, float, np.integer, np.floating)):
            raise ValueError("term value must be a finite real number")
        value = float(value)
        if not math.isfinite(value):
            raise ValueError("term value must be finite")
        normalized.append((step, row, col, value))
    normalized.sort()
    return normalized


def _upsample_periodic(grid, step, width, height):
    output = np.empty((height, width), dtype=np.float32)
    block_rows = max(1, _RENDER_BLOCK_ELEMS // max(width, 1))
    if step == 1:
        for y0 in range(0, height, block_rows):
            y1 = min(height, y0 + block_rows)
            output[y0:y1] = grid[y0:y1].astype(np.float32)
        return output

    columns = np.arange(width, dtype=np.intp)
    left_col = columns // step
    frac_col = (columns - left_col * step).astype(np.float64) / step
    right_col = (left_col + 1) % grid.shape[1]
    one_minus_col = 1.0 - frac_col

    for y0 in range(0, height, block_rows):
        y1 = min(height, y0 + block_rows)
        rows = np.arange(y0, y1, dtype=np.intp)
        row_index = rows // step
        frac_row = (rows - row_index * step).astype(np.float64) / step
        lower = grid[row_index]
        upper = grid[row_index + 1]

        low_values = lower[:, left_col]
        low_values *= one_minus_col
        temp = lower[:, right_col]
        temp *= frac_col
        low_values += temp
        del temp

        high_values = upper[:, left_col]
        high_values *= one_minus_col
        temp = upper[:, right_col]
        temp *= frac_col
        high_values += temp
        del temp

        low_values *= (1.0 - frac_row)[:, None]
        high_values *= frac_row[:, None]
        low_values += high_values
        output[y0:y1] = low_values.astype(np.float32)
    return output


def render_terms(width, terms):
    """Render tent terms to a (width // 2, width) float32 sample lattice."""
    if isinstance(width, bool) or not isinstance(width, (int, np.integer)):
        raise ValueError("width must be a power of two")
    width = int(width)
    if width < 2 or (width & (width - 1)) != 0:
        raise ValueError("width must be a power of two")
    height = width // 2
    normalized = _normalize_terms(width, height, terms)
    if not normalized or not any(term[3] != 0.0 for term in normalized):
        return np.zeros((height, width), dtype=np.float32)

    by_step = {}
    for step, row, col, value in normalized:
        if value == 0.0:
            continue
        bucket = by_step.setdefault(step, ([], [], []))
        bucket[0].append(row)
        bucket[1].append(col)
        bucket[2].append(value)
    steps = sorted(by_step, reverse=True)
    max_step, min_step = steps[0], steps[-1]

    def add_level(grid, step):
        bucket = by_step.get(step)
        if bucket is None:
            return
        rows = np.asarray(bucket[0], dtype=np.intp)
        cols = np.asarray(bucket[1], dtype=np.intp)
        values = np.asarray(bucket[2], dtype=np.float64)
        np.add.at(grid, (rows, cols), values)

    grid = np.zeros((height // max_step + 1, width // max_step),
                    dtype=np.float64)
    add_level(grid, max_step)
    step = max_step
    while step > min_step:
        step //= 2
        grid = fit_earth.prolongate2(grid)
        add_level(grid, step)
    return _upsample_periodic(grid, min_step, width, height)


def fit_base(sdf, *, fit_width=4096, terms=11500, iterations=20):
    """Fit on a strided dyadic lattice, lift terms and render full resolution."""
    array = np.asarray(sdf)
    height, width = fit_earth._validate_sdf(array)
    if isinstance(fit_width, bool) or not isinstance(
            fit_width, (int, np.integer)):
        raise ValueError("fit_width must be a power of two >= 32")
    fit_width = int(fit_width)
    if fit_width < 32 or (fit_width & (fit_width - 1)) != 0:
        raise ValueError("fit_width must be a power of two >= 32")
    if fit_width > width:
        raise ValueError("fit_width must not exceed the SDF width")
    if width % fit_width != 0:
        raise ValueError("full width must be an exact dyadic multiple of fit_width")
    factor = width // fit_width
    if factor < 1 or (factor & (factor - 1)) != 0:
        raise ValueError("width ratio must be a dyadic integer >= 1")

    strided = array[::factor, ::factor]
    base = fit_earth.fit_sdf(strided, terms=terms, iterations=iterations)
    lifted_fine = [
        (int(step) * factor, int(row), int(col), float(value))
        for step, row, col, value in base["fine_terms"]
    ]
    lifted_coarse = [
        (int(step) * factor, int(row), int(col), float(value))
        for step, row, col, value in base["coarse_terms"]
    ]
    field = render_terms(width, lifted_fine)
    digest = fit_earth.compute_digest(
        width, height, lifted_fine, lifted_coarse)
    mismatches = 0
    block_rows = max(1, _RENDER_BLOCK_ELEMS // max(width, 1))
    for y0 in range(0, height, block_rows):
        y1 = min(height, y0 + block_rows)
        mismatches += int(np.count_nonzero(
            (field[y0:y1] > 0) != (array[y0:y1] > 0)))
    sign_error = float(mismatches) / float(height * width)
    return {
        "width": int(width),
        "height": int(height),
        "count": int(base["count"]),
        "digest": digest,
        "fine_terms": lifted_fine,
        "coarse_terms": lifted_coarse,
        "field": field,
        "sign_error": sign_error,
    }
