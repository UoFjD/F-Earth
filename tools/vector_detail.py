"""Geography-only vector corrections for lakes and restored channel banks."""
from __future__ import annotations

import math
import numbers

import numpy as np
import shapely as sh
from shapely.geometry import (
    GeometryCollection, LineString, MultiPolygon, Polygon,
)
from shapely.geometry.base import BaseGeometry
from shapely.ops import nearest_points

_LON_LIMIT = 180.0
_LAT_LIMIT = 90.0
_SEAM_TOL = 1e-12


def _validate_nonnegative(value, name, *, positive=False):
    if isinstance(value, (bool, np.bool_)) or not isinstance(
            value, numbers.Real):
        raise ValueError(f"{name} must be a finite non-negative number")
    value = float(value)
    if not math.isfinite(value) or value < 0.0 or (
            positive and value == 0.0):
        raise ValueError(f"{name} must be a finite non-negative number")
    return value


def _validate_geometry(geometry, name):
    if not isinstance(geometry, BaseGeometry):
        raise ValueError(f"{name} must be a Shapely geometry")
    if geometry.is_empty:
        return []
    coords = sh.get_coordinates(geometry)
    if coords.size:
        if not np.isfinite(coords).all():
            raise ValueError(f"{name} coordinates must be finite")
        if (np.abs(coords[:, 0]) > _LON_LIMIT).any() or (
                np.abs(coords[:, 1]) > _LAT_LIMIT).any():
            raise ValueError(
                f"{name} coordinates must be in geographic degrees")
    if not sh.is_valid(geometry):
        raise ValueError(f"{name} geometry is invalid")
    parts = []
    if isinstance(geometry, Polygon):
        parts.append(geometry)
    elif isinstance(geometry, (MultiPolygon, GeometryCollection)):
        for child in geometry.geoms:
            parts.extend(_validate_geometry(child, name))
    else:
        raise ValueError(f"{name} must be polygonal")
    return parts


def _collect_polygons(value, name):
    if isinstance(value, BaseGeometry):
        return _validate_geometry(value, name)
    if value is None or isinstance(value, (str, bytes)):
        raise ValueError(f"{name} must be polygonal geometry or an iterable")
    try:
        iterator = iter(value)
    except TypeError as exc:
        raise ValueError(
            f"{name} must be polygonal geometry or an iterable") from exc
    parts = []
    for item in iterator:
        parts.extend(_validate_geometry(item, name))
    return parts


def _validate_positive_int(value, name):
    if isinstance(value, (bool, np.bool_)) or not isinstance(
            value, (int, np.integer)):
        raise ValueError(f"{name} must be a non-negative integer")
    value = int(value)
    if value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def supplement_lakes(base, lakes, *, min_area=0.03):
    """Subtract strictly contained lake parts of at least min_area."""
    min_area = _validate_nonnegative(min_area, "min_area")
    base_parts = _validate_geometry(base, "base")
    if not isinstance(base, BaseGeometry) or (
            not base.is_empty and not base_parts):
        raise ValueError("base must be polygonal geometry")
    lake_parts = _collect_polygons(lakes, "lakes")
    selected = [
        lake for lake in lake_parts
        if lake.area >= min_area and sh.contains_properly(base, lake)
    ]
    if not selected:
        return base, 0
    geometry = sh.difference(base, sh.union_all(selected))
    if not geometry.is_empty:
        _validate_geometry(geometry, "geometry")
    return geometry, len(selected)


def _signed_area(points):
    total = 0.0
    count = len(points)
    for index in range(count):
        x0, y0 = points[index]
        x1, y1 = points[(index + 1) % count]
        total += x0 * y1 - x1 * y0
    return 0.5 * total


def _nonhorizontal_count(points):
    count = 0
    length = len(points)
    for index in range(length):
        if points[index][1] != points[(index + 1) % length][1]:
            count += 1
    return count


def _polygon_from_state(exterior, holes):
    coords = list(exterior) + [exterior[0]]
    return Polygon(coords, holes)


def _project_to_exterior(point, points):
    px, py = point
    count = len(points)
    best = None
    for index in range(count):
        ax, ay = points[index]
        bx, by = points[(index + 1) % count]
        vx, vy = bx - ax, by - ay
        length2 = vx * vx + vy * vy
        if length2 == 0.0:
            t = 0.0
        else:
            t = ((px - ax) * vx + (py - ay) * vy) / length2
            t = min(1.0, max(0.0, t))
        qx = ax + t * vx
        qy = ay + t * vy
        distance = math.hypot(px - qx, py - qy)
        if best is None or distance < best[3]:
            best = (index, qx, qy, distance)
    return best


def _nearest_nonprotected(point, points, protected):
    px, py = point
    best_index = None
    best_distance = math.inf
    for index, (vx, vy) in enumerate(points):
        if protected[index]:
            continue
        distance = math.hypot(px - vx, py - vy)
        if distance < best_distance:
            best_distance = distance
            best_index = index
    return best_index, best_distance


def _is_seam(point):
    return abs(abs(point[0]) - _LON_LIMIT) <= _SEAM_TOL


def _edit_box(points, index, *extra):
    count = len(points)
    included = [
        points[(index - 1) % count], points[index],
        points[(index + 1) % count], *extra,
    ]
    xs = [point[0] for point in included]
    ys = [point[1] for point in included]
    return sh.box(min(xs), min(ys), max(xs), max(ys))


def _plan_bank(point, state):
    segment, _qx, _qy, projection = _project_to_exterior(
        point, state["exterior"])
    if projection <= 0.004:
        return None, None
    if projection > 0.20:
        return None, "too_far"
    points = state["exterior"]
    protected = state["protected"]
    index, vertex_distance = _nearest_nonprotected(point, points, protected)
    threshold = max(0.025, 1.3 * projection)
    new_points = list(points)
    new_protected = list(protected)
    anchor = (float(point[0]), float(point[1]))
    if index is not None and vertex_distance < threshold:
        old = points[index]
        new_points[index] = anchor
        new_protected[index] = True
        extent = _edit_box(new_points, index, old)
    else:
        insert_at = segment + 1
        if insert_at >= len(new_points):
            insert_at = len(new_points)
        new_points.insert(insert_at, anchor)
        new_protected.insert(insert_at, True)
        extent = _edit_box(new_points, insert_at)
    return (new_points, new_protected, extent), None


def _new_collision(old_a, new_a, old_b, new_b):
    if not new_a.intersects(new_b):
        return False
    if not old_a.intersects(old_b):
        return True
    old_area = old_a.intersection(old_b).area
    new_area = new_a.intersection(new_b).area
    return new_area > old_area + 1e-12


def _reject(rejections, reason):
    rejections[reason] = rejections.get(reason, 0) + 1


def _nearby_pairs(parts, max_gap):
    if len(parts) < 2:
        return []
    prepared = sh.get_geometry(parts, 0)
    sh.prepare(prepared)
    margin = max_gap + 1e-10
    bounds = sh.bounds(parts)
    boxes = sh.box(*(
        bounds + [-margin, -margin, margin, margin]).T)
    first, second = sh.STRtree(parts).query(boxes)
    keep = first != second
    first, second = first[keep], second[keep]
    if not len(first):
        return []
    sizes = sh.get_num_coordinates(prepared)
    left = np.where(sizes[first] >= sizes[second], first, second)
    right = np.where(sizes[first] >= sizes[second], second, first)
    near = sh.dwithin(prepared[left], prepared[right], margin)
    first, second = first[near], second[near]
    exact = sh.dwithin(prepared[first], prepared[second], max_gap)
    return sorted({
        (min(int(i), int(j)), max(int(i), int(j)))
        for i, j in zip(first[exact], second[exact])})


def _match_high_to_low(high_parts, low_parts, low_tree):
    matches = []
    for high in high_parts:
        representative = high.representative_point()
        matched = None
        containing = sorted(
            int(index) for index in low_tree.query(representative)
            if low_parts[int(index)].contains(representative))
        if containing:
            matched = containing[0]
        else:
            best_area = 0.0
            for index in sorted(int(value) for value in low_tree.query(high)):
                overlap = high.intersection(low_parts[index]).area
                if overlap > best_area + 1e-15:
                    best_area = overlap
                    matched = index
            if matched is None or best_area < 0.10 * high.area:
                matched = None
        matches.append(matched)
    return matches


def _middle_line(point_a, point_b):
    ax, ay = point_a
    bx, by = point_b
    start = (ax + 0.02 * (bx - ax), ay + 0.02 * (by - ay))
    end = (ax + 0.98 * (bx - ax), ay + 0.98 * (by - ay))
    return LineString([start, end])


def restore_banks(simplified, reference, *, min_area=0.03, max_gap=0.08,
                  max_added=600):
    """Restore reference-facing bank anchors on matched simplified polygons."""
    min_area = _validate_nonnegative(min_area, "min_area")
    max_gap = _validate_nonnegative(max_gap, "max_gap")
    max_added = _validate_positive_int(max_added, "max_added")
    low_parts = _collect_polygons(simplified, "simplified")
    reference_parts = _collect_polygons(reference, "reference")
    rejections = {}
    eligible = 0
    accepted = 0
    modified_indices = set()

    if not low_parts:
        geometry = simplified if isinstance(simplified, BaseGeometry) \
            else GeometryCollection()
        stats = {
            "eligible": 0,
            "eligible_pairs": 0,
            "accepted": 0,
            "accepted_pairs": 0,
            "rejected": 0,
            "rejected_pairs": 0,
            "rejections": {},
            "added_edges": 0,
        }
        return geometry, stats

    states = []
    for polygon in low_parts:
        exterior = [(float(x), float(y))
                    for x, y in list(polygon.exterior.coords)[:-1]]
        holes = [list(ring.coords) for ring in polygon.interiors]
        states.append({
            "poly": polygon,
            "exterior": exterior,
            "protected": [_is_seam(point) for point in exterior],
            "holes": holes,
            "area": polygon.area,
        })
    initial_edges = sum(_nonhorizontal_count(state["exterior"])
                        for state in states)
    edge_delta = 0

    high_ref_indices = [
        index for index, polygon in enumerate(reference_parts)
        if polygon.area >= min_area
    ]
    high_parts = [reference_parts[index] for index in high_ref_indices]
    low_tree = sh.STRtree(low_parts)
    matches = _match_high_to_low(high_parts, low_parts, low_tree)
    low_matched_refs = {}
    for high_index, low_index in enumerate(matches):
        if low_index is not None:
            low_matched_refs.setdefault(low_index, set()).add(
                high_ref_indices[high_index])

    reference_tree = sh.STRtree(reference_parts) \
        if reference_parts else None
    eligible_pairs = []
    if len(high_parts) >= 2:
        # Keep original order and unprepared rims: preparing 1D geometries
        # changes nearest_points tie-breaks on overlapping parallel edges.
        high_rims = [polygon.exterior for polygon in high_parts]
        for first, second in _nearby_pairs(high_parts, max_gap):
            low_first = matches[first]
            low_second = matches[second]
            if low_first is None or low_second is None:
                _reject(rejections, "unmatched")
                continue
            if low_first == low_second:
                _reject(rejections, "same_low")
                continue
            point_first, point_second = nearest_points(
                high_rims[first], high_rims[second])
            pa = (float(point_first.x), float(point_first.y))
            pb = (float(point_second.x), float(point_second.y))
            gap = math.hypot(pa[0] - pb[0], pa[1] - pb[1])
            if gap < 0.0001 or gap > max_gap:
                _reject(rejections, "gap")
                continue
            middle = _middle_line(pa, pb)
            blocked = False
            if reference_tree is not None:
                candidates = reference_tree.query(middle)
                for index in sorted(int(value) for value in candidates):
                    if middle.intersects(reference_parts[index]):
                        blocked = True
                        break
            if blocked:
                _reject(rejections, "blocked")
                continue
            area_first = high_parts[first].area
            area_second = high_parts[second].area
            score = math.sqrt(area_first * area_second) / (gap + 0.02)
            eligible_pairs.append({
                "score": score,
                "first": first,
                "second": second,
                "low_first": low_first,
                "low_second": low_second,
                "point_first": pa,
                "point_second": pb,
            })

    eligible_pairs.sort(
        key=lambda item: (-item["score"], item["first"], item["second"]))
    eligible = len(eligible_pairs)

    for pair in eligible_pairs:
        low_a = pair["low_first"]
        low_b = pair["low_second"]
        plans = {}
        reject_reason = None
        for low_index, point in (
                (low_a, pair["point_first"]),
                (low_b, pair["point_second"])):
            modification, reason = _plan_bank(point, states[low_index])
            if reason is not None:
                reject_reason = reason
                break
            if modification is not None:
                plans[low_index] = modification

        if reject_reason is not None:
            _reject(rejections, reject_reason)
            continue
        if not plans:
            accepted += 1
            continue

        modifications = {}
        for low_index, (new_points, new_protected, extent) in plans.items():
            state = states[low_index]
            old_poly = state["poly"]
            old_sign = _signed_area(state["exterior"])
            new_sign = _signed_area(new_points)
            if old_sign == 0.0 or new_sign == 0.0 or (
                    (old_sign > 0.0) != (new_sign > 0.0)):
                reject_reason = "orientation"
                break
            try:
                new_poly = _polygon_from_state(
                    new_points, state["holes"])
            except Exception:
                reject_reason = "invalid"
                break
            if not sh.is_valid(new_poly) or new_poly.is_empty:
                reject_reason = "invalid"
                break
            ratio = new_poly.area / state["area"]
            if ratio < 0.65 or ratio > 1.8:
                reject_reason = "area"
                break
            delta = (_nonhorizontal_count(new_points)
                     - _nonhorizontal_count(state["exterior"]))
            modifications[low_index] = (
                new_points, new_protected, new_poly, delta, old_poly,
                extent)
        if reject_reason is not None:
            _reject(rejections, reject_reason)
            continue

        pair_delta = sum(item[3] for item in modifications.values())
        if edge_delta + pair_delta > max_added:
            _reject(rejections, "budget")
            continue

        for low_index, (new_points, new_protected, new_poly,
                        _delta, old_poly, extent) in modifications.items():
            nearby = set(modified_indices) | set(modifications)
            nearby.update(int(value) for value in low_tree.query(extent))
            nearby.discard(low_index)
            for other_index in sorted(nearby):
                other_state = states[other_index]
                if other_index in modifications:
                    other_new = modifications[other_index][2]
                    other_old = other_state["poly"]
                else:
                    other_new = other_old = other_state["poly"]
                if _new_collision(
                        old_poly, new_poly, other_old, other_new):
                    reject_reason = "intersecting"
                    break
            if reject_reason is not None:
                break
            if reference_tree is not None:
                excluded = low_matched_refs.get(low_index, set())
                for ref_index in sorted(
                        int(value) for value in reference_tree.query(extent)):
                    if ref_index in excluded:
                        continue
                    reference_poly = reference_parts[ref_index]
                    if _new_collision(
                            old_poly, new_poly, reference_poly,
                            reference_poly):
                        reject_reason = "intersecting"
                        break
            if reject_reason is not None:
                break
        if reject_reason is not None:
            _reject(rejections, reject_reason)
            continue

        for low_index, (new_points, new_protected, new_poly,
                        delta, old_poly, _extent) in modifications.items():
            state = states[low_index]
            state["exterior"] = new_points
            state["protected"] = new_protected
            state["poly"] = new_poly
            state["area"] = new_poly.area
            edge_delta += delta
            modified_indices.add(low_index)
        accepted += 1

    final_parts = [state["poly"] for state in states]
    geometry = final_parts[0] if len(final_parts) == 1 \
        else MultiPolygon(final_parts)
    if not geometry.is_empty and not sh.is_valid(geometry):
        raise ValueError("restored geometry is invalid")
    added_edges = max(0, int(edge_delta))
    rejected_total = int(sum(rejections.values()))
    stats = {
        "eligible": int(eligible),
        "eligible_pairs": int(eligible),
        "accepted": int(accepted),
        "accepted_pairs": int(accepted),
        "rejected": rejected_total,
        "rejected_pairs": rejected_total,
        "rejections": {
            str(reason): int(count)
            for reason, count in sorted(rejections.items())
        },
        "added_edges": added_edges,
    }
    return geometry, stats
