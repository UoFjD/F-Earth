"""Restore near-confluence vertices lost when compacting river lines."""
from __future__ import annotations

import math

import numpy as np
from shapely import STRtree
from shapely.geometry import LineString, Point

SUPPORT_DISTANCE = 0.005
BROKEN_DISTANCE = 0.006


def _points(item, label):
    if not isinstance(item, dict) or "points" not in item:
        raise ValueError(f"{label} entries need a points list")
    try:
        raw = list(item["points"])
    except TypeError as exc:
        raise ValueError(f"{label} points must be iterable") from exc
    if len(raw) < 2:
        raise ValueError(f"{label} lines need at least two points")
    points = []
    for vertex in raw:
        try:
            lon, lat = float(vertex[0]), float(vertex[1])
        except (TypeError, ValueError, IndexError) as exc:
            raise ValueError(f"{label} points must be lon/lat pairs") from exc
        if not math.isfinite(lon) or not math.isfinite(lat):
            raise ValueError(f"{label} points must be finite")
        points.append((lon, lat))
    return points


def _validate(compact, detailed):
    try:
        compact_items = list(compact)
        detail_items = list(detailed)
    except TypeError as exc:
        raise ValueError("compact and detailed lines must be iterable") from exc
    if len(compact_items) != len(detail_items):
        raise ValueError("compact and detailed line counts differ")
    compact_points = []
    detail_points = []
    for index, (compact_item, detail_item) in enumerate(
            zip(compact_items, detail_items)):
        compact_pts = _points(compact_item, "compact")
        detail_pts = _points(detail_item, "detailed")
        if (compact_pts[0] != detail_pts[0]
                or compact_pts[-1] != detail_pts[-1]):
            raise ValueError(f"line {index} endpoints do not align")
        for key in ("name", "rank"):
            if (key in compact_item and key in detail_item
                    and compact_item[key] != detail_item[key]):
                raise ValueError(f"line {index} {key} does not align")
        compact_points.append(compact_pts)
        detail_points.append(detail_pts)
    return compact_items, compact_points, detail_points


def _matched_stations(detail_points, compact_points, detail_line):
    coords = np.asarray(detail_points, dtype=np.float64)
    deltas = np.diff(coords, axis=0)
    lengths = np.hypot(deltas[:, 0], deltas[:, 1])
    cumulative = np.concatenate(([0.0], np.cumsum(lengths)))
    stations = []
    search_from = 0
    for point in compact_points:
        found = None
        for index in range(search_from, len(detail_points)):
            if detail_points[index] == point:
                found = index
                break
        if found is None:
            station = float(detail_line.project(Point(point)))
        else:
            station = float(cumulative[found])
            search_from = found + 1
        stations.append(station)
    return stations


def _supported_joins(detail_points, detail_lines, compact_lines):
    occurrences = {}
    for points in detail_points:
        for point in (points[0], points[-1]):
            occurrences[point] = occurrences.get(point, 0) + 1
    tree = STRtree(detail_lines)
    joins = []
    for line_index, points in enumerate(detail_points):
        for coordinate in (points[0], points[-1]):
            if occurrences[coordinate] != 1:
                continue
            point = Point(coordinate)
            best_distance = None
            best_line = None
            # STRtree traversal order is unspecified. Preserve source order for ties.
            possible = tree.query(point, predicate="dwithin", distance=SUPPORT_DISTANCE)
            for other_index in sorted(possible):
                if other_index == line_index:
                    continue
                distance = point.distance(detail_lines[other_index])
                if (best_distance is None
                        or distance < best_distance - 1e-12):
                    best_distance = distance
                    best_line = other_index
            if best_distance is None or best_distance > SUPPORT_DISTANCE:
                continue
            gap = point.distance(compact_lines[best_line])
            joins.append({
                "point": point,
                "target": best_line,
                "gap": gap,
            })
    return joins


def _breaks(joins, line_cache):
    return sum(
        1 for join in joins
        if join["point"].distance(line_cache[join["target"]])
        > BROKEN_DISTANCE)


def repair_confluences(compact, detailed, *, max_extra=64):
    """Insert detailed-line projections into compact lines for broken joins."""
    if (isinstance(max_extra, (bool, np.bool_))
            or not isinstance(max_extra, (int, np.integer))
            or int(max_extra) < 0):
        raise ValueError("max_extra must be a non-negative integer")
    max_extra = int(max_extra)
    compact_items, compact_points, detail_points = _validate(
        compact, detailed)
    detail_lines = [LineString(points) for points in detail_points]
    compact_lines = [LineString(points) for points in compact_points]
    joins = _supported_joins(detail_points, detail_lines, compact_lines)
    broken_indices = [
        index for index, join in enumerate(joins)
        if join["gap"] > BROKEN_DISTANCE
    ]
    broken_before = len(broken_indices)
    current_broken = broken_before
    working_points = [list(points) for points in compact_points]
    stations = {}
    line_cache = list(compact_lines)
    added = 0
    for index in sorted(
            broken_indices, key=lambda item: (-joins[item]["gap"], item)):
        if added >= max_extra or current_broken == 0:
            break
        join = joins[index]
        target = join["target"]
        if join["point"].distance(line_cache[target]) <= BROKEN_DISTANCE:
            continue
        detail_line = detail_lines[target]
        station = float(detail_line.project(join["point"]))
        projected = detail_line.interpolate(station)
        point = (float(projected.x), float(projected.y))
        if not all(math.isfinite(value) for value in point):
            continue
        if target not in stations:
            stations[target] = _matched_stations(
                detail_points[target], working_points[target], detail_line)
        target_stations = stations[target]
        target_points = working_points[target]
        position = int(np.searchsorted(
            target_stations, station, side="left"))
        if position <= 0 or position >= len(target_points):
            continue
        previous = target_points[position - 1]
        following = target_points[position]
        if point == previous or point == following:
            continue
        if (abs(point[0] - previous[0]) > 180.0
                or abs(following[0] - point[0]) > 180.0):
            continue
        target_points.insert(position, point)
        target_stations.insert(position, station)
        old_line = line_cache[target]
        line_cache[target] = LineString(target_points)
        new_broken = _breaks(joins, line_cache)
        if new_broken >= current_broken:
            target_points.pop(position)
            target_stations.pop(position)
            line_cache[target] = old_line
            continue
        added += 1
        current_broken = new_broken
    repaired = []
    for item, points in zip(compact_items, working_points):
        copy = dict(item)
        copy["points"] = list(points)
        repaired.append(copy)
    stats = {
        "supported": len(joins),
        "broken_before": broken_before,
        "broken_after": current_broken,
        "added": added,
    }
    return repaired, stats
