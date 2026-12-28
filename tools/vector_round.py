"""Optional offline local-chamfer rounding for lon-lat polygon geometry."""
from __future__ import annotations

import math
import numbers

import numpy as np
import shapely as sh
from shapely.geometry import LineString, MultiPolygon, Polygon, box
from shapely.geometry.base import BaseGeometry

_QUERY_RADIUS = 0.28
_MAX_D = 0.07
_MIN_D = 0.012
_SEAM_EPS = 1e-9
_MIN_TURN = 35.0
_MAX_TURN = 155.0
_MIN_AREA_RATIO = 0.85
_MAX_AREA_RATIO = 1.15


class _Node:
    __slots__ = ("x", "y", "prev", "next", "alive")

    def __init__(self, x, y):
        self.x = float(x)
        self.y = float(y)
        self.prev = None
        self.next = None
        self.alive = True


class _Ring:
    __slots__ = ("head", "count", "signed_area", "original_area",
                 "original_sign", "segment_start")

    def __init__(self, head, count, signed_area):
        self.head = head
        self.count = count
        self.signed_area = signed_area
        self.original_area = abs(signed_area)
        self.original_sign = (1 if signed_area > 0.0
                              else -1 if signed_area < 0.0 else 0)
        self.segment_start = 0


class _Candidate:
    __slots__ = ("score", "ring_index", "index", "node", "ring", "clearance")

    def __init__(self, score, ring_index, index, node, ring, clearance):
        self.score = score
        self.ring_index = ring_index
        self.index = index
        self.node = node
        self.ring = ring
        self.clearance = clearance


def _cross(ax, ay, bx, by):
    return ax * by - bx * ay


def _ring_area(points):
    total = 0.0
    count = len(points)
    for index in range(count):
        x0, y0 = points[index]
        x1, y1 = points[(index + 1) % count]
        total += x0 * y1 - x1 * y0
    return 0.5 * total


def _point_segment_distance(px, py, x0, y0, x1, y1):
    vx, vy = x1 - x0, y1 - y0
    length2 = vx * vx + vy * vy
    if length2 == 0.0:
        return math.hypot(px - x0, py - y0)
    t = ((px - x0) * vx + (py - y0) * vy) / length2
    t = min(1.0, max(0.0, t))
    return math.hypot(px - (x0 + t * vx), py - (y0 + t * vy))


def _validate_protected(protected):
    if protected is None:
        raise ValueError("protected must be an iterable of (x, y) pairs")
    try:
        iterator = iter(protected)
    except TypeError as exc:
        raise ValueError(
            "protected must be an iterable of (x, y) pairs") from exc
    points = set()
    for item in iterator:
        try:
            x, y = item
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "protected entries must be (x, y) pairs") from exc
        for value in (x, y):
            if (isinstance(value, (bool, np.bool_))
                    or not isinstance(value, numbers.Real)
                    or not math.isfinite(float(value))):
                raise ValueError(
                    "protected coordinates must be finite numbers")
        points.add((float(x), float(y)))
    return points


def _polygon_parts(geometry):
    if not isinstance(geometry, BaseGeometry):
        raise ValueError("geometry must be a Shapely Polygon or MultiPolygon")
    if geometry.geom_type not in ("Polygon", "MultiPolygon"):
        raise ValueError("geometry must be a Shapely Polygon or MultiPolygon")
    if geometry.is_empty:
        return []
    if sh.has_z(geometry):
        raise ValueError("geometry must be two-dimensional lon-lat")
    coords = sh.get_coordinates(geometry)
    if not np.isfinite(coords).all():
        raise ValueError("geometry coordinates must be finite")
    if (np.abs(coords[:, 0]) > 180.0 + _SEAM_EPS).any() or (
            np.abs(coords[:, 1]) > 90.0 + _SEAM_EPS).any():
        raise ValueError("geometry coordinates must be longitude/latitude")
    try:
        valid = sh.is_valid(geometry)
    except Exception as exc:
        raise ValueError("geometry must be valid") from exc
    if not valid:
        raise ValueError("geometry must be valid")
    if geometry.geom_type == "Polygon":
        return [geometry]
    return list(geometry.geoms)


def _make_ring(linear_ring):
    coords = list(linear_ring.coords)
    points = [(float(x), float(y)) for x, y in coords[:-1]]
    nodes = [_Node(x, y) for x, y in points]
    count = len(nodes)
    for index, node in enumerate(nodes):
        node.prev = nodes[(index - 1) % count]
        node.next = nodes[(index + 1) % count]
    return _Ring(nodes[0], count, _ring_area(points))


def _ring_coords(ring):
    coords = []
    node = ring.head
    for _ in range(ring.count):
        coords.append((node.x, node.y))
        node = node.next
    return coords


def _nonhorizontal_ring(ring):
    total = 0
    node = ring.head
    for _ in range(ring.count):
        if node.y != node.next.y:
            total += 1
        node = node.next
    return total


def _nonhorizontal_total(parts):
    total = 0
    for part in parts:
        total += _nonhorizontal_ring(part["exterior"])
        for hole in part["holes"]:
            total += _nonhorizontal_ring(hole)
    return total


def _build_geometry(parts, is_multi):
    polygons = []
    for part in parts:
        exterior = _ring_coords(part["exterior"])
        holes = [_ring_coords(hole) for hole in part["holes"]]
        polygons.append(Polygon(exterior, holes))
    return MultiPolygon(polygons) if is_multi else polygons[0]


def _fixed_vertex(x, y):
    return (abs(abs(x) - 180.0) <= _SEAM_EPS
            or abs(abs(y) - 90.0) <= _SEAM_EPS)


def _collect_candidates(parts, protected):
    rings = []
    segments = []
    lines = []
    for part in parts:
        for ring in [part["exterior"], *part["holes"]]:
            ring.segment_start = len(segments)
            node = ring.head
            for _ in range(ring.count):
                following = node.next
                segments.append((node.x, node.y, following.x, following.y))
                lines.append(LineString(
                    [(node.x, node.y), (following.x, following.y)]))
                node = following
            rings.append(ring)
    tree = sh.STRtree(lines) if lines else None
    candidates = []
    for ring_index, ring in enumerate(rings):
        if ring.count <= 4:
            continue
        offset = ring.segment_start
        node = ring.head
        for index in range(ring.count):
            current = node
            node = node.next
            bx, by = current.x, current.y
            if ((bx, by) in protected or _fixed_vertex(bx, by)):
                continue
            ax, ay = current.prev.x, current.prev.y
            cx, cy = current.next.x, current.next.y
            in_x, in_y = bx - ax, by - ay
            out_x, out_y = cx - bx, cy - by
            in_len = math.hypot(in_x, in_y)
            out_len = math.hypot(out_x, out_y)
            if in_len == 0.0 or out_len == 0.0:
                continue
            dot = (in_x * out_x + in_y * out_y) / (in_len * out_len)
            turn = math.acos(min(1.0, max(-1.0, dot)))
            degrees = math.degrees(turn)
            if degrees < _MIN_TURN or degrees > _MAX_TURN:
                continue
            d_upper = min(0.22 * min(in_len, out_len), _MAX_D)
            if d_upper < _MIN_D:
                continue
            clearance = _QUERY_RADIUS
            own = {offset + index, offset + (index - 1) % ring.count}
            if tree is not None:
                query = box(bx - _QUERY_RADIUS, by - _QUERY_RADIUS,
                            bx + _QUERY_RADIUS, by + _QUERY_RADIUS)
                for segment_index in tree.query(query):
                    segment_index = int(segment_index)
                    if segment_index in own:
                        continue
                    sx0, sy0, sx1, sy1 = segments[segment_index]
                    distance = _point_segment_distance(
                        bx, by, sx0, sy0, sx1, sy1)
                    if distance < clearance:
                        clearance = distance
            d = min(d_upper, 0.25 * clearance)
            if d < _MIN_D:
                continue
            candidates.append(_Candidate(
                d * math.sin(turn / 2.0), ring_index, index,
                current, ring, clearance))
    candidates.sort(
        key=lambda item: (-item.score, item.ring_index, item.index))
    return candidates


def _geometry_preserves_topology(new_geometry, geometry_type, parts):
    if new_geometry.is_empty or new_geometry.geom_type != geometry_type:
        return False
    if not sh.is_valid(new_geometry):
        return False
    polygons = (list(new_geometry.geoms)
                if geometry_type == "MultiPolygon" else [new_geometry])
    if len(polygons) != len(parts):
        return False
    return all(
        len(polygon.interiors) == len(part["holes"])
        for polygon, part in zip(polygons, parts))


def round_corners(geometry, *, max_extra=1200, protected=()):
    """Deterministically chamfer conspicuous corners within an edge budget."""
    if (isinstance(max_extra, (bool, np.bool_))
            or not isinstance(max_extra, (int, np.integer))
            or int(max_extra) < 0):
        raise ValueError("max_extra must be a non-negative integer")
    max_extra = int(max_extra)
    protected_points = _validate_protected(protected)
    polygons = _polygon_parts(geometry)
    if not polygons or max_extra == 0:
        return geometry, {"rounded": 0, "added_edges": 0}
    geometry_type = geometry.geom_type
    is_multi = geometry_type == "MultiPolygon"
    parts = []
    for polygon in polygons:
        parts.append({
            "exterior": _make_ring(polygon.exterior),
            "holes": [_make_ring(hole) for hole in polygon.interiors],
        })
    initial_nonhorizontal = _nonhorizontal_total(parts)
    added_so_far = 0
    rounded = 0
    current_geometry = geometry
    for candidate in _collect_candidates(parts, protected_points):
        node = candidate.node
        if not node.alive:
            continue
        ring = candidate.ring
        previous = node.prev
        following = node.next
        ax, ay = previous.x, previous.y
        bx, by = node.x, node.y
        cx, cy = following.x, following.y
        in_len = math.hypot(ax - bx, ay - by)
        out_len = math.hypot(cx - bx, cy - by)
        if in_len == 0.0 or out_len == 0.0:
            continue
        d = min(0.22 * min(in_len, out_len), _MAX_D,
                0.25 * candidate.clearance)
        if d < _MIN_D:
            continue
        p1 = (bx + d * (ax - bx) / in_len, by + d * (ay - by) / in_len)
        p2 = (bx + d * (cx - bx) / out_len, by + d * (cy - by) / out_len)
        old_edges = int(ay != by) + int(by != cy)
        new_edges = (int(ay != p1[1]) + int(p1[1] != p2[1])
                     + int(p2[1] != cy))
        delta = new_edges - old_edges
        if added_so_far + delta > max_extra:
            continue
        old_cross = (_cross(ax, ay, bx, by)
                     + _cross(bx, by, cx, cy))
        new_cross = (_cross(ax, ay, p1[0], p1[1])
                     + _cross(p1[0], p1[1], p2[0], p2[1])
                     + _cross(p2[0], p2[1], cx, cy))
        new_signed_area = ring.signed_area + 0.5 * (new_cross - old_cross)
        new_sign = (1 if new_signed_area > 0.0
                    else -1 if new_signed_area < 0.0 else 0)
        if new_sign != ring.original_sign:
            continue
        if ring.original_area > 0.0:
            ratio = abs(new_signed_area) / ring.original_area
            if ratio < _MIN_AREA_RATIO or ratio > _MAX_AREA_RATIO:
                continue

        p1_node = _Node(*p1)
        p2_node = _Node(*p2)
        old_head = ring.head
        previous.next = p1_node
        p1_node.prev = previous
        p1_node.next = p2_node
        p2_node.prev = p1_node
        p2_node.next = following
        following.prev = p2_node
        node.alive = False
        if old_head is node:
            ring.head = p1_node
        ring.count += 1
        try:
            new_geometry = _build_geometry(parts, is_multi)
            accepted = _geometry_preserves_topology(
                new_geometry, geometry_type, parts)
        except Exception:
            accepted = False
            new_geometry = None
        if not accepted:
            previous.next = node
            node.prev = previous
            node.next = following
            following.prev = node
            node.alive = True
            ring.head = old_head
            ring.count -= 1
            continue
        ring.signed_area = new_signed_area
        added_so_far += delta
        rounded += 1
        current_geometry = new_geometry
    final_nonhorizontal = _nonhorizontal_total(parts)
    return current_geometry, {
        "rounded": int(rounded),
        "added_edges": int(final_nonhorizontal - initial_nonhorizontal),
    }
