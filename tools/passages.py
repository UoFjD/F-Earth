"""Offline automatic restoration of blocked natural water passages."""
from __future__ import annotations

from collections import deque
import math

import numpy as np
from scipy import ndimage
from scipy.ndimage import distance_transform_edt

import coast_shapes
import generalize

_LABEL4 = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=bool)
_LABEL8 = np.ones((3, 3), dtype=bool)
_MAX_LOCAL_BOX = 1_000_000


def _label_local(mask, connectivity, full_width):
    if full_width:
        labels, _ = generalize.periodic_labels(mask, connectivity)
        return labels
    structure = _LABEL4 if connectivity == 4 else _LABEL8
    labels, _ = ndimage.label(mask, structure=structure)
    return labels


def _group_components(labels):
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


def _gap_window(ys, xs, height, width, margin):
    if width > 1 and xs.min() == 0 and xs.max() == width - 1:
        unique_cols = np.unique(xs)
        if unique_cols.size == width:
            unwrapped = xs.astype(np.int64)
        else:
            extended = np.concatenate((unique_cols, [unique_cols[0] + width]))
            cut = int(np.argmax(np.diff(extended)))
            start = int(unique_cols[(cut + 1) % unique_cols.size])
            unwrapped = start + (xs.astype(np.int64) - start) % width
    else:
        unwrapped = xs.astype(np.int64)
    x_min = int(unwrapped.min())
    x_max = int(unwrapped.max())
    y_min = int(ys.min())
    y_max = int(ys.max())
    row0 = max(0, y_min - margin)
    row1 = min(height - 1, y_max + margin)
    if row1 < row0:
        return None
    if (x_max - x_min + 1) + 2 * margin >= width:
        full_width = True
        columns = np.arange(width, dtype=np.intp)
        col_start = 0
    else:
        full_width = False
        col_start = x_min - margin
        col_end = x_max + margin
        columns = (np.arange(col_start, col_end + 1, dtype=np.int64)
                   % width).astype(np.intp)
    rows = row1 - row0 + 1
    cols = columns.size
    if rows <= 0 or cols <= 0 or rows * cols > _MAX_LOCAL_BOX:
        return None
    return row0, row1, columns, full_width, unwrapped, col_start, rows, cols


def _shortest_gap_path(gap_patch, full_width, starts, targets, clearance):
    if not starts or not targets:
        return None
    nrows, ncols = gap_patch.shape
    flat_clearance = np.asarray(clearance, dtype=np.float64).reshape(-1)
    ordered_starts = sorted(
        (int(value) for value in starts),
        key=lambda value: (-flat_clearance[value], value))
    target_set = set(int(value) for value in targets)
    parent = {}
    queue = deque()
    for start in ordered_starts:
        parent[start] = -1
        queue.append(start)
    found = None
    while queue:
        current = queue.popleft()
        if current in target_set:
            found = current
            break
        row, col = divmod(current, ncols)
        neighbors = []
        for dy, dx in ((-1, 0), (0, -1), (1, 0), (0, 1)):
            nr = row + dy
            if nr < 0 or nr >= nrows:
                continue
            if dx:
                nc = (col + dx) % ncols if full_width else col + dx
                if nc < 0 or nc >= ncols:
                    continue
            else:
                nc = col
            if not gap_patch[nr, nc]:
                continue
            nxt = nr * ncols + nc
            if nxt in parent or nxt in neighbors:
                continue
            neighbors.append(nxt)
        neighbors.sort(key=lambda value: (-flat_clearance[value], value))
        for nxt in neighbors:
            parent[nxt] = current
            queue.append(nxt)
    if found is None:
        return None
    path = []
    current = found
    while current != -1:
        path.append(current)
        current = parent[current]
    path.reverse()
    return path


def _encode_path(path, columns, row0, ncols, edt, target, width, height):
    path_cells = [divmod(int(index), ncols) for index in path]
    covered = np.zeros(len(path_cells), dtype=bool)
    chain = []
    index = 0
    while index < len(path_cells):
        while index < len(path_cells) and covered[index]:
            index += 1
        if index >= len(path_cells):
            break
        row, col = path_cells[index]
        dist_value = float(edt[row, col])
        radius = (8.0 if not math.isfinite(dist_value)
                  else min(8.0, 0.95 * dist_value))
        if radius <= 0.0:
            radius = 0.95
        cx = float(columns[col])
        cy = float(row0 + row)
        chosen = None
        for factor in (1.0, 0.75, 0.5, 0.25):
            candidate_radius = max(0.25, radius * factor)
            a = 1.0 / (candidate_radius * candidate_radius)
            candidate = (False, cx, cy, float(a), 0.0, float(a))
            ys, xs, _ = coast_shapes.support(
                (height, width), candidate, 1.0)
            if ys.size and not np.any(target[ys, xs]):
                chosen = candidate
                break
        if chosen is None:
            candidate_radius = 0.25
            a = 1.0 / (candidate_radius * candidate_radius)
            candidate = (False, cx, cy, float(a), 0.0, float(a))
            ys, xs, _ = coast_shapes.support(
                (height, width), candidate, 1.0)
            if ys.size == 0 or np.any(target[ys, xs]):
                return None
            chosen = candidate
        chain.append(chosen)
        a = chosen[3]
        for later in range(index, len(path_cells)):
            if covered[later]:
                continue
            other_row, other_col = path_cells[later]
            px = float(columns[other_col])
            py = float(row0 + other_row)
            dx = px - cx
            dx -= width * math.floor((dx + width / 2.0) / width)
            dy = py - cy
            if a * dx * dx + a * dy * dy <= 1.0:
                covered[later] = True
        covered[index] = True
        index += 1
    return chain


def _mark_covered(covered, chain, y0, height, width, full_width, col_start,
                  nrows, ncols):
    for ellipse in chain:
        ys, xs, _ = coast_shapes.support(
            (height, width), ellipse, 1.0)
        local_r = ys - y0
        if full_width:
            local_c = xs.astype(np.intp)
        else:
            local_c = (xs.astype(np.intp) - col_start) % width
        valid = ((local_r >= 0) & (local_r < nrows)
                 & (local_c >= 0) & (local_c < ncols))
        covered[local_r[valid], local_c[valid]] = True


def _unsupported_land(fitted_patch, target_patch, y0, y1, height, width,
                      full_width, nrows, ncols, covered):
    post_land = fitted_patch & ~covered
    land_labels = _label_local(post_land, 8, full_width)
    supported = set(np.unique(
        land_labels[post_land & target_patch]).tolist())
    artificial = np.zeros((nrows, ncols), dtype=bool)
    if y0 > 0:
        artificial[0, :] = True
    if y1 < height - 1:
        artificial[-1, :] = True
    if not full_width:
        artificial[:, 0] = True
        artificial[:, -1] = True
    extended = set(np.unique(
        land_labels[post_land & artificial]).tolist())
    blocked = np.zeros((nrows, ncols), dtype=bool)
    for component in np.unique(land_labels[post_land]).tolist():
        if component == 0 or component in supported or component in extended:
            continue
        blocked |= land_labels == component
    return blocked


def _reconnects(fitted_patch, full_width, covered, portal_a, portal_b,
                ncols):
    post_water = ~(fitted_patch & ~covered)
    water_labels = _label_local(post_water, 4, full_width)
    ra, ca = divmod(portal_a, ncols)
    rb, cb = divmod(portal_b, ncols)
    label_a = int(water_labels[ra, ca])
    label_b = int(water_labels[rb, cb])
    return label_a > 0 and label_a == label_b


def plan_passages(target, fitted, budget, min_area=128, margin=32):
    """Plan water ellipse connectors for blocked natural passages."""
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
    if isinstance(budget, (bool, np.bool_)) or not isinstance(
            budget, (int, np.integer)):
        raise ValueError("budget must be a non-negative integer")
    budget = int(budget)
    if budget < 0:
        raise ValueError("budget must be a non-negative integer")
    if isinstance(min_area, (bool, np.bool_)) or not isinstance(
            min_area, (int, np.integer)) or int(min_area) < 1:
        raise ValueError("min_area must be a positive integer")
    min_area = int(min_area)
    if isinstance(margin, (bool, np.bool_)) or not isinstance(
            margin, (int, np.integer)) or int(margin) < 0:
        raise ValueError("margin must be a non-negative integer")
    margin = int(margin)

    ellipses = []
    budget_skips = 0
    connected_paths = 0
    missing_water = fitted_array & ~target_array
    if not missing_water.any():
        return ellipses, {
            "detected_gaps": 0,
            "connected_paths": 0,
            "terms": 0,
            "budget_skips": 0,
        }
    labels, gap_count = generalize.periodic_labels(missing_water, 4)
    components = _group_components(labels)
    del labels

    for gap_ys, gap_xs in components:
        window = _gap_window(gap_ys, gap_xs, height, width, margin)
        if window is None:
            continue
        (row0, row1, columns, full_width, unwrapped, col_start,
         nrows, ncols) = window
        target_patch = target_array[row0:row1 + 1][:, columns]
        fitted_patch = fitted_array[row0:row1 + 1][:, columns]
        gap_patch = np.zeros((nrows, ncols), dtype=bool)
        local_y = gap_ys - row0
        if full_width:
            local_x = gap_xs.astype(np.intp) % width
        else:
            local_x = (unwrapped - col_start).astype(np.intp)
        if (local_y.min() < 0 or local_y.max() >= nrows
                or local_x.min() < 0 or local_x.max() >= ncols):
            continue
        gap_patch[local_y, local_x] = True

        water_fit = ~fitted_patch
        water_labels = _label_local(water_fit, 4, full_width)
        areas = np.bincount(water_labels.ravel())
        gap_r, gap_c = np.nonzero(gap_patch)
        portals = {}
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            ny = gap_r + dy
            nx = gap_c + dx
            valid = (ny >= 0) & (ny < nrows)
            if full_width:
                nx = nx % ncols
            else:
                valid &= (nx >= 0) & (nx < ncols)
            if not valid.any():
                continue
            nyv = ny[valid]
            nxv = nx[valid]
            portal = water_fit[nyv, nxv] & (~target_patch[nyv, nxv])
            if not portal.any():
                continue
            labels_here = water_labels[nyv[portal], nxv[portal]]
            gap_rows = gap_r[valid][portal]
            gap_cols = gap_c[valid][portal]
            portal_rows = nyv[portal]
            portal_cols = nxv[portal]
            for label, gr, gc, pr, pc in zip(
                    labels_here.tolist(), gap_rows.tolist(),
                    gap_cols.tolist(), portal_rows.tolist(),
                    portal_cols.tolist()):
                entry = portals.setdefault(
                    int(label), {"gap": set(), "cells": set()})
                entry["gap"].add(int(gr) * ncols + int(gc))
                entry["cells"].add(int(pr) * ncols + int(pc))
        if len(portals) < 2:
            continue
        anchor_index = min(
            range(gap_ys.size),
            key=lambda index: (int(gap_ys[index]), int(unwrapped[index])))
        anchor_x = float(unwrapped[anchor_index] % width)
        anchor_y = float(gap_ys[anchor_index])

        def side_key(label):
            contacts = []
            for index in portals[label]["cells"]:
                row, col = divmod(int(index), ncols)
                dx = float(columns[col]) - anchor_x
                dx -= width * math.floor((dx + width / 2.0) / width)
                contacts.append((float(row0 + row) - anchor_y, dx))
            return min(contacts)

        sides = sorted(
            ((int(areas[label]), label) for label in portals
             if int(areas[label]) >= min_area),
            key=lambda item: (-item[0], side_key(item[1]), item[1]))
        if len(sides) < 2:
            continue
        side_a = sides[0][1]
        side_b = sides[1][1]
        if side_a == side_b:
            continue
        target_water = ~target_patch
        if np.any(target_patch):
            if full_width:
                tiled = np.concatenate(
                    (target_patch, target_patch, target_patch), axis=1)
                edt = distance_transform_edt(~tiled)[:, width:2 * width]
            else:
                edt = distance_transform_edt(target_water)
        else:
            edt = np.full(target_patch.shape, np.inf, dtype=np.float64)
        path = _shortest_gap_path(
            gap_patch, full_width, portals[side_a]["gap"],
            portals[side_b]["gap"], edt)
        if path is None:
            continue
        chain = _encode_path(
            path, columns, row0, ncols, edt, target_array, width, height)
        if chain is None:
            continue
        covered = np.zeros((nrows, ncols), dtype=bool)
        _mark_covered(covered, chain, row0, height, width, full_width,
                      col_start, nrows, ncols)
        for _ in range(32):
            blocked = _unsupported_land(
                fitted_patch, target_patch, row0, row1, height, width,
                full_width, nrows, ncols, covered)
            if not blocked.any():
                break
            cells = np.flatnonzero(blocked.ravel()).tolist()
            extra = _encode_path(
                cells, columns, row0, ncols, edt, target_array, width, height)
            if not extra:
                chain = None
                break
            chain.extend(extra)
            _mark_covered(covered, extra, row0, height, width, full_width,
                          col_start, nrows, ncols)
        else:
            chain = None
        if chain is None:
            continue
        portal_a = min(portals[side_a]["cells"])
        portal_b = min(portals[side_b]["cells"])
        if not _reconnects(fitted_patch, full_width, covered,
                           portal_a, portal_b, ncols):
            continue
        if len(ellipses) + len(chain) > budget:
            budget_skips += 1
            continue
        ellipses.extend(chain)
        connected_paths += 1

    return ellipses, {
        "detected_gaps": int(gap_count),
        "connected_paths": int(connected_paths),
        "terms": int(len(ellipses)),
        "budget_skips": int(budget_skips),
    }
