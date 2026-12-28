"""Route stranded river inlets narrowly through original water around bends."""
from collections import deque
import math

import numpy as np
from scipy.ndimage import distance_transform_edt
import shapely as sh

STEP = 1.0 / 350.0
HALF_EXTENT = 0.72
CLEARANCE = 0.008
SOURCE_LIMIT = 0.008
MAX_LENGTH = 1.4
MAX_SEGMENTS = 16
EPS = 1e-9


def _visible(a, b, reference, allow_initial):
    if a == b:
        return True
    line = sh.LineString([a, b])
    if not allow_initial:
        return not line.intersects(reference)
    cut = line.intersection(reference)
    if cut.is_empty:
        return True
    if cut.geom_type == "Point":
        return cut.distance(sh.Point(a)) <= EPS
    return (cut.geom_type == "LineString"
            and cut.distance(sh.Point(a)) <= EPS
            and cut.length <= SOURCE_LIMIT + EPS)


def _clear(point, reference, coast):
    target = sh.Point(point)
    if sh.intersects(reference, target) or sh.intersects(coast, target):
        return False
    return (target.distance(reference) >= CLEARANCE + 1e-12
            and target.distance(coast) >= CLEARANCE + 1e-12)


def _initial_land(line, land, start, max_length=None):
    cut = line.intersection(land)
    if cut.is_empty:
        return False
    start_point = sh.Point(start)
    if cut.geom_type == "Point":
        return cut.distance(start_point) <= EPS
    return (cut.geom_type == "LineString"
            and cut.distance(start_point) <= EPS
            and (max_length is None or cut.length <= max_length + EPS))


def route_inlet(point, reference, coast):
    """Return certified outward lon/lat route, or [] if no safe path exists."""
    try:
        x, y = float(point[0]), float(point[1])
    except (TypeError, ValueError, IndexError):
        return []
    if (not math.isfinite(x) or not math.isfinite(y) or abs(x) > 180.0
            or abs(y) > 90.0 or abs(x) + HALF_EXTENT > 180.0
            or abs(y) + HALF_EXTENT > 90.0):
        return []
    start = (x, y)
    start_point = sh.Point(start)
    if not sh.intersects(coast, start_point):
        return []
    in_reference = sh.intersects(reference, start_point)
    if in_reference and start_point.distance(
            reference.boundary) > SOURCE_LIMIT + EPS:
        return []

    if start_point.distance(coast.boundary) > HALF_EXTENT * math.sqrt(2):
        return []
    # Narrow channels sometimes fall between samples. Recheck only misses at
    # double resolution. Both passes certify the resulting vector paths.
    for step in (STEP, STEP/2):
        route = _search(start, reference, coast, in_reference, step)
        if route:
            return route
    return []


def _search(start, reference, coast, in_reference, step):
    x, y = start
    half = int(round(HALF_EXTENT / step))
    offsets = np.arange(-half, half + 1) * step
    xs, ys = x + offsets, y + offsets
    grid_x, grid_y = np.meshgrid(xs, ys)
    ref_wet = ~sh.intersects_xy(reference, grid_x, grid_y)
    coast_wet = ~sh.intersects_xy(coast, grid_x, grid_y)
    shared = ref_wet & coast_wet
    depth = distance_transform_edt(
        np.pad(shared, 1, constant_values=False))[1:-1, 1:-1] * step
    targets = shared & (depth >= CLEARANCE)
    guard = int(math.ceil(CLEARANCE / step)) + 1
    if targets.shape[0] <= 2 * guard:
        return []
    targets[:guard, :] = targets[-guard:, :] = False
    targets[:, :guard] = targets[:, -guard:] = False

    n, center = len(xs), half
    sources, search = [], int(math.ceil(SOURCE_LIMIT / step))
    for d_row in range(-search, search + 1):
        for d_col in range(-search, search + 1):
            row, col = center + d_row, center + d_col
            if (0 <= row < n and 0 <= col < n and ref_wet[row, col]
                    and math.hypot(d_row * step, d_col * step)
                    <= SOURCE_LIMIT + EPS
                    and _visible(start, (float(xs[col]), float(ys[row])),
                                 reference, in_reference)):
                sources.append((math.hypot(d_row * step, d_col * step),
                                row, col))
    if not sources:
        return []
    sources.sort()

    wet, target_mask = ref_wet.ravel(), targets.ravel()
    distance_map = np.full(n * n, -1, dtype=np.int32)
    parent = np.full(n * n, -1, dtype=np.int32)
    queue = deque()
    for _, row, col in sources:
        index = row * n + col
        if distance_map[index] < 0:
            distance_map[index], parent[index] = 0, -2
            queue.append(index)
    best, best_index = None, -1
    max_layers = int(MAX_LENGTH / step) + 2
    while queue:
        index = queue.popleft()
        layer = int(distance_map[index])
        if layer > max_layers or (best is not None and layer > best[0]):
            break
        row, col = divmod(index, n)
        if target_mask[index]:
            candidate = (float(xs[col]), float(ys[row]))
            if _clear(candidate, reference, coast):
                key = (layer, -float(depth[row, col]), row, col)
                if best is None or key < best:
                    best, best_index = key, index
        if (best is not None and layer >= best[0]) or layer >= max_layers:
            continue
        for near_row, near_col in ((row - 1, col), (row + 1, col),
                                   (row, col - 1), (row, col + 1)):
            if 0 <= near_row < n and 0 <= near_col < n:
                neighbor = near_row * n + near_col
                if wet[neighbor] and distance_map[neighbor] < 0:
                    distance_map[neighbor], parent[neighbor] = layer + 1, index
                    queue.append(neighbor)
    if best_index < 0:
        return []

    path_indices, current = [], best_index
    while current != -2:
        if current < 0:
            return []
        path_indices.append(current)
        current = int(parent[current])
    path_indices.reverse()
    vertices = [start]
    for index in path_indices:
        row, col = divmod(index, n)
        candidate = (float(xs[col]), float(ys[row]))
        if candidate != vertices[-1]:
            vertices.append(candidate)
    if len(vertices) < 2:
        return []

    taut, current = [vertices[0]], 0
    while current < len(vertices) - 1:
        allow = current == 0 and in_reference
        next_index = next((index for index in range(
            len(vertices) - 1, current, -1)
            if _visible(vertices[current], vertices[index], reference, allow)),
            None)
        if next_index is None:
            return []
        taut.append(vertices[next_index])
        current = next_index

    added = taut[1:]
    if (not added or len(added) > MAX_SEGMENTS
            or any(added[i] == added[i - 1] for i in range(1, len(added)))):
        return []
    line = sh.LineString(taut)
    if (not line.is_simple or line.length > MAX_LENGTH + EPS
            or not _clear(added[-1], reference, coast)):
        return []
    if in_reference:
        if not _initial_land(line, reference, start, SOURCE_LIMIT):
            return []
    elif line.intersects(reference):
        return []
    if not _initial_land(line, coast, start):
        return []
    return [(float(lon), float(lat)) for lon, lat in added]
