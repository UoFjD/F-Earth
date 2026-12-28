"""Periodic connected components and conservative tiny-island generalization."""
from __future__ import annotations

import numpy as np
from scipy import ndimage


_BLOCK_PIXELS = 2_000_000
_NEAR_BLOCK_ROWS = 128


def _validate_mask(mask):
    land = np.asarray(mask, dtype=bool)
    if land.ndim != 2:
        raise ValueError("mask must be a two-dimensional array")
    height, width = land.shape
    if height == 0 or width == 0:
        raise ValueError("mask must not be empty")
    return land


def _label_block_rows(width):
    return max(1, _BLOCK_PIXELS // max(width, 1))


def _label_areas(labels, count):
    height, width = labels.shape
    areas = np.zeros(count + 1, dtype=np.int64)
    block_rows = _label_block_rows(width)
    for y0 in range(0, height, block_rows):
        y1 = min(height, y0 + block_rows)
        values = labels[y0:y1].reshape(-1)
        areas += np.bincount(values, minlength=count + 1)
    return areas


def periodic_labels(mask, connectivity):
    """Label land components with horizontal wrap and compact row-major IDs."""
    land = _validate_mask(mask)
    if isinstance(connectivity, bool) or not isinstance(
            connectivity, (int, np.integer)):
        raise ValueError("connectivity must be 4 or 8")
    connectivity = int(connectivity)
    if connectivity not in (4, 8):
        raise ValueError("connectivity must be 4 or 8")
    if not land.any():
        return np.zeros(land.shape, dtype=np.int32), 0

    if connectivity == 4:
        structure = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=bool)
    else:
        structure = np.ones((3, 3), dtype=bool)
    labels, count = ndimage.label(land, structure=structure)
    if labels.dtype != np.int32:
        labels = labels.astype(np.int32)
    count = int(count)
    height, width = land.shape
    if width <= 1 or count <= 1:
        return labels, count

    left = labels[:, 0]
    right = labels[:, -1]
    pairs = []

    def collect_pairs(a, b):
        valid = (a > 0) & (b > 0) & (a != b)
        if valid.any():
            pairs.append((a[valid], b[valid]))

    collect_pairs(left, right)
    if connectivity == 8 and height > 1:
        collect_pairs(left[:-1], right[1:])
        collect_pairs(left[1:], right[:-1])
    if not pairs:
        return labels, count

    parent = np.arange(count + 1, dtype=np.int32)

    def find(value):
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    merged = False
    for first, second in pairs:
        for a, b in zip(first.tolist(), second.tolist()):
            root_a = find(a)
            root_b = find(b)
            if root_a != root_b:
                if root_a < root_b:
                    parent[root_b] = root_a
                else:
                    parent[root_a] = root_b
                merged = True
    if not merged:
        return labels, count

    while True:
        jumped = parent[parent]
        if np.array_equal(jumped, parent):
            break
        parent = jumped
    unique_roots, inverse = np.unique(parent[1:], return_inverse=True)
    mapping = np.zeros(count + 1, dtype=np.int32)
    mapping[1:] = inverse.astype(np.int32) + 1
    final_count = int(unique_roots.size)
    block_rows = _label_block_rows(width)
    for y0 in range(0, height, block_rows):
        y1 = min(height, y0 + block_rows)
        labels[y0:y1] = mapping[labels[y0:y1]]
    return labels, final_count


def _near_tiny_components(labels, stable_lut, tiny_lut, radius):
    height, width = labels.shape
    columns = np.arange(-radius, width + radius, dtype=np.intp) % width
    near = set()
    radius2 = 2 * radius
    window_span = radius2 + 1
    for y0 in range(0, height, _NEAR_BLOCK_ROWS):
        y1 = min(height, y0 + _NEAR_BLOCK_ROWS)
        rows = y1 - y0
        pad_rows = rows + radius2
        pad_cols = width + radius2
        padded = np.zeros((pad_rows, pad_cols), dtype=bool)
        top = max(0, y0 - radius)
        bottom = min(height, y1 + radius)
        if top < bottom:
            padded_labels = labels[top:bottom][:, columns]
            offset = top - (y0 - radius)
            padded[offset:offset + (bottom - top), :] = stable_lut[padded_labels]
        prefix = np.zeros((pad_rows + 1, pad_cols + 1), dtype=np.int32)
        np.cumsum(padded, axis=1, dtype=np.int32, out=prefix[1:, 1:])
        np.cumsum(prefix[1:, 1:], axis=0, dtype=np.int32,
                  out=prefix[1:, 1:])
        window = (
            prefix[window_span:window_span + rows,
                   window_span:window_span + width]
            - prefix[0:rows, window_span:window_span + width]
            - prefix[window_span:window_span + rows, 0:width]
            + prefix[0:rows, 0:width]
        )
        target_labels = labels[y0:y1]
        hits = (window > 0) & tiny_lut[target_labels]
        if hits.any():
            ids = np.unique(target_labels[hits])
            near.update(int(value) for value in ids)
    return near


def _adjacent_water_counts(labels, water_labels, candidate_lut, water_count):
    height, width = labels.shape
    stride = int(water_count) + 1
    waters_by_land = {}
    block_rows = _label_block_rows(width)
    for y0 in range(0, height, block_rows):
        y1 = min(height, y0 + block_rows)
        label_block = labels[y0:y1]
        candidate_mask = candidate_lut[label_block]
        if not candidate_mask.any():
            continue
        local_y, xs = np.nonzero(candidate_mask)
        global_y = local_y + y0
        land_ids = label_block[local_y, xs]
        land_parts = []
        water_parts = []
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            neighbor_y = global_y + dy
            valid = (neighbor_y >= 0) & (neighbor_y < height)
            if not valid.any():
                continue
            neighbor_x = (xs[valid] + dx) % width
            water_ids = water_labels[neighbor_y[valid], neighbor_x]
            keep = water_ids > 0
            if keep.any():
                land_parts.append(land_ids[valid][keep])
                water_parts.append(water_ids[keep])
        if not land_parts:
            continue
        land_ids = np.concatenate(land_parts)
        water_ids = np.concatenate(water_parts)
        keys = land_ids.astype(np.int64) * stride + water_ids.astype(np.int64)
        for key in np.unique(keys).tolist():
            land_id, water_id = divmod(key, stride)
            current = waters_by_land.get(land_id)
            if current is None:
                waters_by_land[land_id] = {water_id}
            elif len(current) < 2 and water_id not in current:
                current.add(water_id)
    return waters_by_land


def generalize(mask, *, min_land_pixels=5, near_radius=8):
    """Conservatively remove tiny near-stable land components."""
    land = _validate_mask(mask)
    if isinstance(min_land_pixels, bool) or not isinstance(
            min_land_pixels, (int, np.integer)):
        raise ValueError("min_land_pixels must be a positive integer")
    min_land_pixels = int(min_land_pixels)
    if min_land_pixels < 1:
        raise ValueError("min_land_pixels must be a positive integer")
    if isinstance(near_radius, bool) or not isinstance(
            near_radius, (int, np.integer)):
        raise ValueError("near_radius must be a non-negative integer")
    near_radius = int(near_radius)
    if near_radius < 0:
        raise ValueError("near_radius must be a non-negative integer")

    labels, raw_count = periodic_labels(land, 8)
    areas = _label_areas(labels, raw_count)
    ids = np.arange(1, raw_count + 1, dtype=np.int32)
    component_areas = areas[1:]
    tiny_ids = ids[(component_areas > 0) & (component_areas < min_land_pixels)]
    stable_ids = ids[component_areas >= min_land_pixels]

    def base_stats():
        return {
            "raw_land_components": int(raw_count),
            "stable_components": int(stable_ids.size),
            "tiny_components": int(tiny_ids.size),
            "near_stable_tiny_components": 0,
            "protected_enclosing_components": 0,
            "removed_components": 0,
            "removed_pixels": 0,
            "removed_component_ids": [],
            "min_land_pixels": int(min_land_pixels),
            "near_radius": int(near_radius),
        }

    if tiny_ids.size == 0 or stable_ids.size == 0:
        stats = base_stats()
        return land.copy(), stats

    stable_lut = np.zeros(raw_count + 1, dtype=bool)
    stable_lut[stable_ids] = True
    tiny_lut = np.zeros(raw_count + 1, dtype=bool)
    tiny_lut[tiny_ids] = True
    near_ids = _near_tiny_components(labels, stable_lut, tiny_lut, near_radius)
    if not near_ids:
        stats = base_stats()
        return land.copy(), stats

    candidate_lut = np.zeros(raw_count + 1, dtype=bool)
    candidate_lut[list(near_ids)] = True
    water_labels, water_count = periodic_labels(~land, 4)
    waters_by_land = _adjacent_water_counts(
        labels, water_labels, candidate_lut, water_count)
    del water_labels

    protected = 0
    removed_ids = []
    for component_id in sorted(near_ids):
        if len(waters_by_land.get(component_id, ())) >= 2:
            protected += 1
        else:
            removed_ids.append(component_id)

    target = land.copy()
    if removed_ids:
        remove_lut = np.zeros(raw_count + 1, dtype=bool)
        remove_lut[removed_ids] = True
        height, width = labels.shape
        block_rows = _label_block_rows(width)
        for y0 in range(0, height, block_rows):
            y1 = min(height, y0 + block_rows)
            block_labels = labels[y0:y1]
            target_block = target[y0:y1]
            target_block[remove_lut[block_labels]] = False
    removed_pixels = int(areas[removed_ids].sum()) if removed_ids else 0
    stats = base_stats()
    stats.update({
        "near_stable_tiny_components": int(len(near_ids)),
        "protected_enclosing_components": int(protected),
        "removed_components": int(len(removed_ids)),
        "removed_pixels": removed_pixels,
        "removed_component_ids": [int(value) for value in removed_ids],
    })
    return target, stats
