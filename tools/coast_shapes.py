"""Offline ellipse candidate generation for M2 coastline corrections."""
from __future__ import annotations

import math

import numpy as np
from scipy import ndimage

import generalize

_SCALES = (0.75, 0.9, 1.0, 1.15, 1.35)
_MAX_COMPONENT_FRACTION = 0.25
_MAX_SUPPORT_BBOX = 1_000_000
_PIXEL_VARIANCE = 1.0 / 12.0
_STRUCT = {
    4: np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=bool),
    8: np.ones((3, 3), dtype=bool),
}


def _periodic_dx(x, cx, width):
    dx = np.asarray(x, dtype=np.float64) - float(cx)
    return dx - width * np.floor((dx + width / 2.0) / width)


def _validate_shape(shape):
    if isinstance(shape, (str, bytes)):
        raise ValueError("shape must be (height, width)")
    try:
        height, width = shape
    except (TypeError, ValueError) as exc:
        raise ValueError("shape must be (height, width)") from exc
    for value in (height, width):
        if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
            raise ValueError("shape dimensions must be positive integers")
        if value <= 0:
            raise ValueError("shape dimensions must be positive integers")
    return int(height), int(width)


def _validate_ellipse(ellipse):
    try:
        land, cx, cy, a, b, c = ellipse
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "ellipse must be (land, cx, cy, a, b, c)") from exc
    if not isinstance(land, (bool, np.bool_)):
        raise ValueError("ellipse land flag must be boolean")
    values = []
    for name, value in (("cx", cx), ("cy", cy), ("a", a),
                        ("b", b), ("c", c)):
        if isinstance(value, bool) or not isinstance(
                value, (int, float, np.integer, np.floating)):
            raise ValueError(f"ellipse {name} must be finite numeric")
        value = float(value)
        if not math.isfinite(value):
            raise ValueError(f"ellipse {name} must be finite numeric")
        values.append(value)
    cx, cy, a, b, c = values
    if a <= 0.0 or c <= 0.0:
        raise ValueError("ellipse quadratic must be positive definite")
    det = a * c - 0.25 * b * b
    if det <= 0.0:
        raise ValueError("ellipse quadratic must be positive definite")
    return bool(land), cx, cy, a, b, c, det


def support(shape, ellipse, limit=1.0):
    """Sample local integer pixel centers with q <= limit."""
    height, width = _validate_shape(shape)
    land, cx, cy, a, b, c, det = _validate_ellipse(ellipse)
    if isinstance(limit, bool) or not isinstance(
            limit, (int, float, np.integer, np.floating)):
        raise ValueError("limit must be a positive finite number")
    limit = float(limit)
    if not math.isfinite(limit) or limit <= 0.0:
        raise ValueError("limit must be a positive finite number")
    cx = cx % width
    rx = math.sqrt(limit * c / det)
    ry = math.sqrt(limit * a / det)
    y0 = max(0, int(math.floor(cy - ry)) - 1)
    y1 = min(height - 1, int(math.ceil(cy + ry)) + 1)
    if y0 > y1:
        empty_i = np.empty(0, dtype=np.intp)
        return empty_i, empty_i.copy(), np.empty(0, dtype=np.float64)
    x0 = int(math.floor(cx - rx)) - 1
    x1 = int(math.ceil(cx + rx)) + 1
    if x1 - x0 + 1 >= width:
        columns = np.arange(width, dtype=np.intp)
    else:
        columns = np.unique(np.arange(x0, x1 + 1, dtype=np.intp) % width)
    if columns.size == 0:
        empty_i = np.empty(0, dtype=np.intp)
        return empty_i, empty_i.copy(), np.empty(0, dtype=np.float64)
    rows = np.arange(y0, y1 + 1, dtype=np.intp)
    dx = _periodic_dx(columns.astype(np.float64), cx, width)
    dy = rows.astype(np.float64) - cy
    q = (a * dx[None, :] ** 2
         + b * dx[None, :] * dy[:, None]
         + c * dy[:, None] ** 2)
    hit = q <= limit
    hit_y, hit_x = np.nonzero(hit)
    return rows[hit_y], columns[hit_x], q[hit_y, hit_x]


def _group_error_components(labels):
    ys, xs = np.nonzero(labels)
    if ys.size == 0:
        return []
    values = labels[ys, xs]
    order = np.argsort(values, kind="stable")
    ys, xs, values = ys[order], xs[order], values[order]
    boundaries = np.flatnonzero(values[1:] != values[:-1]) + 1
    starts = np.concatenate(([0], boundaries))
    ends = np.concatenate((boundaries, [values.size]))
    return [(ys[start:end], xs[start:end])
            for start, end in zip(starts, ends)]


def _unwrap_component(ys, xs, width):
    if width > 1 and xs.min() == 0 and xs.max() == width - 1:
        anchor = float(xs[0])
        dx = ((xs.astype(np.float64) - anchor + width / 2.0) % width
              - width / 2.0)
        return anchor + dx
    return xs.astype(np.float64)


def _component_isolated(target, fitted, ys, xs, land):
    height, width = target.shape
    offsets = ((-1, 0), (1, 0), (0, -1), (0, 1))
    if land:
        offsets = tuple((dy, dx) for dy in (-1, 0, 1)
                        for dx in (-1, 0, 1) if dx or dy)
    for dy, dx in offsets:
        ny = ys + dy
        valid = (ny >= 0) & (ny < height)
        if not valid.any():
            continue
        nx = (xs[valid] + dx) % width
        nyv = ny[valid]
        t = target[nyv, nx]
        f = fitted[nyv, nx]
        correct = (t & f) if land else ((~t) & (~f))
        if correct.any():
            return False
    return True


def _component_model(ys, xs, width, height, area, land, isolated):
    xu = _unwrap_component(ys, xs, width)
    x_extent = float(xu.max() - xu.min() + 1.0)
    y_extent = float(ys.max() - ys.min() + 1.0)
    if x_extent >= 0.9 * width or y_extent >= 0.9 * height:
        return None
    cx_raw = float(np.mean(xu))
    cy = float(np.mean(ys))
    centered_x = xu - cx_raw
    centered_y = ys.astype(np.float64) - cy
    cov = np.array([
        [float(np.mean(centered_x * centered_x)) + _PIXEL_VARIANCE,
         float(np.mean(centered_x * centered_y))],
        [float(np.mean(centered_x * centered_y)),
         float(np.mean(centered_y * centered_y)) + _PIXEL_VARIANCE],
    ], dtype=np.float64)
    eigenvalues, eigenvectors = np.linalg.eigh(cov)
    eigenvalues = np.maximum(eigenvalues, 1e-9)
    eccentricity = math.sqrt(max(0.0, 1.0 - eigenvalues[0] / eigenvalues[1]))
    det_cov = float(eigenvalues[0] * eigenvalues[1])
    compactness = area / (4.0 * math.pi * math.sqrt(max(det_cov, 1e-30)))
    features = (
        float(area),
        x_extent,
        y_extent,
        x_extent / y_extent,
        area / (x_extent * y_extent),
        float(eccentricity),
        float(compactness),
        1.0 if land else 0.0,
        1.0 if isolated else 0.0,
    )
    base = ((eigenvectors * (1.0 / (4.0 * eigenvalues))[None, :])
            @ eigenvectors.T)
    matrices = [base / (scale * scale) for scale in _SCALES]
    circle_radius = math.sqrt(area / math.pi)
    matrices.append(np.eye(2) / (circle_radius * circle_radius))
    inscribed = 2.0 * math.sqrt(float(eigenvalues[0]))
    matrices.append(np.eye(2) / (inscribed * inscribed))
    cx = float(cx_raw % width)
    trials = []
    seen = set()
    for matrix in matrices:
        a = float(matrix[0, 0])
        b = float(2.0 * matrix[0, 1])
        c = float(matrix[1, 1])
        det = a * c - 0.25 * b * b
        if not (a > 0.0 and c > 0.0 and det > 0.0):
            continue
        key = (round(a, 12), round(b, 12), round(c, 12))
        if key in seen:
            continue
        seen.add(key)
        trials.append((cx, cy, a, b, c))
    return features, trials


def _label_local(mask, connectivity, full_width):
    if full_width:
        labels, _ = generalize.periodic_labels(mask, connectivity)
        return labels
    labels, _ = ndimage.label(mask, structure=_STRUCT[connectivity])
    return labels


def _local_window(shape, cx, cy, rx, ry, margin):
    height, width = shape
    row0 = max(0, int(math.floor(cy - ry)) - margin)
    row1 = min(height - 1, int(math.ceil(cy + ry)) + margin)
    if row0 > row1:
        return None
    col_start = int(math.floor(cx - rx)) - margin
    col_end = int(math.ceil(cx + rx)) + margin
    full_width = (col_end - col_start + 1) >= width
    if full_width:
        columns = np.arange(width, dtype=np.intp)
        dx = _periodic_dx(columns.astype(np.float64), cx, width)
    else:
        unwrapped_x = np.arange(col_start, col_end + 1, dtype=np.intp)
        columns = unwrapped_x % width
        dx = unwrapped_x.astype(np.float64) - cx
    rows = np.arange(row0, row1 + 1, dtype=np.intp)
    dy = rows.astype(np.float64) - cy
    return row0, row1, rows, dy, columns, dx, full_width


def locally_safe(target, fitted, ellipse, *, margin=4):
    """Reject ellipse flips that leave unsupported local fitted fragments."""
    if isinstance(margin, bool) or not isinstance(margin, (int, np.integer)):
        raise ValueError("margin must be a positive integer")
    margin = int(margin)
    if margin < 1:
        raise ValueError("margin must be a positive integer")
    target_array = np.asarray(target)
    fitted_array = np.asarray(fitted)
    if target_array.ndim != 2 or fitted_array.ndim != 2:
        raise ValueError("target and fitted must be two-dimensional arrays")
    if target_array.shape != fitted_array.shape:
        raise ValueError("target and fitted must have the same shape")
    if target_array.dtype != np.bool_ or fitted_array.dtype != np.bool_:
        raise ValueError("target and fitted must be boolean arrays")
    height, width = target_array.shape
    if height == 0 or width == 0:
        raise ValueError("target and fitted must not be empty")
    land, cx, cy, a, b, c, det = _validate_ellipse(ellipse)
    cx = cx % width
    rx = math.sqrt(c / det)
    ry = math.sqrt(a / det)
    window = _local_window((height, width), cx, cy, rx, ry, margin)
    if window is None:
        return True
    row0, row1, rows, dy, columns, dx, full_width = window
    q = (a * dx[None, :] ** 2
         + b * dx[None, :] * dy[:, None]
         + c * dy[:, None] ** 2)
    interior = (q < 1.0) if land else (q <= 1.0)
    patch_target = target_array[row0:row1 + 1][:, columns]
    before = fitted_array[row0:row1 + 1][:, columns]
    after = before.copy()
    after[interior] = land
    changed = interior & (after != before)
    if not changed.any():
        return True
    zone = ndimage.binary_dilation(changed, structure=_STRUCT[8])

    artificial = np.zeros(before.shape, dtype=bool)
    if row0 > 0:
        artificial[0, :] = True
    if row1 < height - 1:
        artificial[-1, :] = True
    if not full_width:
        artificial[:, 0] = True
        artificial[:, -1] = True

    for is_land_class in (True, False):
        class_after = after if is_land_class else ~after
        class_target = patch_target if is_land_class else ~patch_target
        connectivity = 8 if is_land_class else 4
        labels = _label_local(class_after, connectivity, full_width)
        adjacent_pixels = zone & class_after
        if not adjacent_pixels.any():
            continue
        adjacent_ids = np.unique(labels[adjacent_pixels])
        supported_ids = set(np.unique(
            labels[class_after & class_target]).tolist())
        extended_ids = set(np.unique(
            labels[class_after & artificial]).tolist())
        for component_id in adjacent_ids.tolist():
            if component_id == 0:
                continue
            if component_id in supported_ids or component_id in extended_ids:
                continue
            return False
    return True


def _topology_ok(target, ellipse, land):
    height, width = target.shape
    _, cx, cy, a, b, c, det = _validate_ellipse(ellipse)
    cx = cx % width
    rx = math.sqrt(c / det)
    ry = math.sqrt(a / det)
    window = _local_window((height, width), cx, cy, rx, ry, 1)
    if window is None:
        return True
    row0, row1, rows, dy, columns, dx, full_width = window
    q = (a * dx[None, :] ** 2
         + b * dx[None, :] * dy[:, None]
         + c * dy[:, None] ** 2)
    interior = (q < 1.0) if land else (q <= 1.0)
    patch = target[row0:row1 + 1][:, columns]
    desired_before = patch if land else ~patch
    desired_after = desired_before | interior
    zone = ndimage.binary_dilation(interior, structure=_STRUCT[8])

    desired_struct = 8 if land else 4
    opposite_struct = 4 if land else 8
    before_labels = _label_local(
        desired_before, desired_struct, full_width)
    after_labels = _label_local(
        desired_after, desired_struct, full_width)
    zone_before = zone & desired_before
    if zone_before.any():
        before_ids = before_labels[zone_before]
        after_ids = after_labels[zone_before]
        pairs = np.unique(np.stack((after_ids, before_ids), axis=1), axis=0)
        if pairs.shape[0] > 1:
            same_after = pairs[1:, 0] == pairs[:-1, 0]
            changed = pairs[1:, 1] != pairs[:-1, 1]
            if np.any(same_after & changed):
                return False

    opposite_before = ~desired_before
    opposite_after = ~desired_after
    opposite_labels = _label_local(
        opposite_before, opposite_struct, full_width)
    zone_opposite = zone & opposite_before
    if zone_opposite.any():
        before_zone_ids = np.unique(opposite_labels[zone_opposite])
        remaining_ids = np.unique(opposite_labels[opposite_after])
        if not np.isin(before_zone_ids, remaining_ids).all():
            return False
        remaining_before = opposite_labels[opposite_after]
        after_labels_opp = _label_local(
            opposite_after, opposite_struct, full_width)
        after_ids_opp = after_labels_opp[opposite_after]
        if remaining_before.size:
            pairs = np.unique(
                np.stack((remaining_before, after_ids_opp), axis=1), axis=0)
            if pairs.shape[0] > 1:
                same_before = pairs[1:, 0] == pairs[:-1, 0]
                changed = pairs[1:, 1] != pairs[:-1, 1]
                if np.any(same_before & changed):
                    return False
    return True


def _evaluate_trial(target, fitted, land, cx, cy, a, b, c):
    ellipse = (land, cx, cy, a, b, c)
    ys, xs, q = support(target.shape, ellipse, 1.0)
    if ys.size == 0:
        return None
    interior = (q < 1.0) if land else (q <= 1.0)
    if not interior.any():
        return None
    ys = ys[interior]
    xs = xs[interior]
    desired = land
    current = fitted[ys, xs]
    truth = target[ys, xs]
    changed = current != desired
    if not changed.any():
        return None
    fixes = int(np.count_nonzero(changed & (truth == desired)))
    regressions = int(np.count_nonzero(changed & (truth != desired)))
    if fixes <= 0 or regressions * 10 > fixes:
        return None
    score = fixes - 3 * regressions
    if score <= 0:
        return None
    return ellipse, score


def _process_component(target, fitted, ys, xs, land, min_pixels):
    height, width = target.shape
    area = int(ys.size)
    if area < min_pixels:
        return None
    if area > _MAX_COMPONENT_FRACTION * height * width:
        return None
    isolated = _component_isolated(target, fitted, ys, xs, land)
    model = _component_model(ys, xs, width, height, area, land, isolated)
    if model is None:
        return None
    features, trials = model
    best = None
    best_score = 0
    for cx, cy, a, b, c in trials:
        det = a * c - 0.25 * b * b
        rx = math.sqrt(c / det)
        ry = math.sqrt(a / det)
        if 2.0 * rx >= width or 2.0 * ry >= height:
            continue
        if (2.0 * rx) * (2.0 * ry) > _MAX_SUPPORT_BBOX:
            continue
        candidate = _evaluate_trial(target, fitted, land, cx, cy, a, b, c)
        if candidate is None:
            continue
        ellipse, score = candidate
        if score <= best_score:
            continue
        if not _topology_ok(target, ellipse, land):
            continue
        if not locally_safe(target, fitted, ellipse):
            continue
        best = (ellipse, score)
        best_score = score
    if best is None:
        return None
    ellipse, gain = best
    return {
        "ellipse": ellipse,
        "area": area,
        "isolated": bool(isolated),
        "gain": int(gain),
        "features": features,
    }


def candidates(target, fitted, *, min_pixels=8):
    """Generate stable at-most-one ellipse candidate per error component."""
    target_array = np.asarray(target)
    fitted_array = np.asarray(fitted)
    if target_array.ndim != 2 or fitted_array.ndim != 2:
        raise ValueError("target and fitted must be two-dimensional arrays")
    if target_array.shape != fitted_array.shape:
        raise ValueError("target and fitted must have the same shape")
    if target_array.dtype != np.bool_ or fitted_array.dtype != np.bool_:
        raise ValueError("target and fitted must be boolean arrays")
    if target_array.shape[0] == 0 or target_array.shape[1] == 0:
        raise ValueError("target and fitted must not be empty")
    if isinstance(min_pixels, bool) or not isinstance(
            min_pixels, (int, np.integer)):
        raise ValueError("min_pixels must be a positive integer")
    min_pixels = int(min_pixels)
    if min_pixels < 1:
        raise ValueError("min_pixels must be a positive integer")

    result = []
    missing_land = target_array & ~fitted_array
    if missing_land.any():
        labels, _ = generalize.periodic_labels(missing_land, 8)
        components = _group_error_components(labels)
        del labels
        for ys, xs in components:
            candidate = _process_component(
                target_array, fitted_array, ys, xs, True, min_pixels)
            if candidate is not None:
                result.append(candidate)
    del missing_land

    missing_water = fitted_array & ~target_array
    if missing_water.any():
        labels, _ = generalize.periodic_labels(missing_water, 4)
        components = _group_error_components(labels)
        del labels
        for ys, xs in components:
            candidate = _process_component(
                target_array, fitted_array, ys, xs, False, min_pixels)
            if candidate is not None:
                result.append(candidate)
    return result
