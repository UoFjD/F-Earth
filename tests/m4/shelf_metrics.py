"""Compare shelf-water quality between aligned tile-class arrays."""
import numbers

import numpy as np
from scipy import ndimage as ndi

CODES = (0, 1, 2, 3)


def _array(value, name):
    array = np.asarray(value)
    if array.ndim != 2 or not np.issubdtype(array.dtype, np.integer):
        raise ValueError(f"{name} must be a 2D integer array")
    if not np.isin(array, CODES).all():
        raise ValueError(f"{name} contains invalid tile codes")
    return array


def _percentiles(distances, mask):
    if not mask.any():
        return None, None, None
    values = distances[mask]
    if not np.isfinite(values).all():
        return None, None, None
    p10, p50, p90 = np.percentile(values, [10, 50, 90])
    return float(p10), float(p50), float(p90)


def compare(before, after, *, margin=12):
    before = _array(before, "before")
    after = _array(after, "after")
    if before.shape != after.shape:
        raise ValueError("before and after shapes differ")
    if (isinstance(margin, (bool, np.bool_))
            or not isinstance(margin, numbers.Integral) or margin < 11):
        raise ValueError("margin must be an integer of at least 11")
    margin = int(margin)
    height, width = before.shape
    if height <= 2 * margin or width <= 2 * margin:
        raise ValueError("margin leaves no usable interior")
    land_before = before == 0
    land_after = after == 0
    land_changed = int(np.count_nonzero(land_before != land_after))
    ford_changed = int(np.count_nonzero((before == 3) != (after == 3)))
    if land_before.any():
        distance = ndi.distance_transform_edt(~land_before)
    else:
        distance = np.full(before.shape, np.inf, dtype=np.float64)
    inner = (slice(margin, -margin), slice(margin, -margin))
    dist = distance[inner]
    original_water = ((before == 1) | (before == 2))[inner]
    after_inner = after[inner]
    near = original_water & (dist <= 5)
    far = original_water & (dist > 10)
    ordinary = after == 1
    deep = after == 2
    adjacent_deep = np.zeros_like(ordinary)
    adjacent_deep[1:, :] |= deep[:-1, :]
    adjacent_deep[:-1, :] |= deep[1:, :]
    adjacent_deep[:, 1:] |= deep[:, :-1]
    adjacent_deep[:, :-1] |= deep[:, 1:]
    interface = (ordinary & adjacent_deep)[inner]
    p10, p50, p90 = _percentiles(dist, interface)
    return {
        "land_changed": land_changed,
        "ford_changed": ford_changed,
        "near_water": int(np.count_nonzero(near)),
        "near_deep": int(np.count_nonzero(near & (after_inner == 2))),
        "far_water": int(np.count_nonzero(far)),
        "far_plain": int(np.count_nonzero(far & (after_inner == 1))),
        "interface_count": int(np.count_nonzero(interface)),
        "interface_in_band": int(np.count_nonzero(
            interface & (dist >= 5) & (dist <= 10))),
        "interface_p10": p10,
        "interface_p50": p50,
        "interface_p90": p90,
    }
