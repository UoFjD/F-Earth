"""Reconnect terminal rivers to verified source water lost during coastline reduction."""
from collections import Counter

import numpy as np
import shapely as sh

from atlas_inlets import route_inlet

# Rivers and shores share a warp, so a short overlap is enough. A ray must
# leave the original shore within .008 degrees and never re-enter it.
STEP = .004
RAYS = 64
SEARCH = 64
OVERLAP = 2
ANGLES = np.arange(RAYS) * (2 * np.pi / RAYS)
DIRECTIONS = np.column_stack((np.cos(ANGLES), np.sin(ANGLES)))


def _outlet(point, reference, coast):
    radii = STEP * np.arange(1, SEARCH + OVERLAP + 1)
    samples = point + DIRECTIONS[:, None, :] * radii[:, None]
    x, y = samples.transpose(2, 0, 1)
    raw_land = sh.contains_xy(reference, x, y)
    if raw_land[:, :2].all():
        return None  # A source in the interior must never become an outlet.
    land = sh.contains_xy(coast, x, y)
    crossings = np.where(land, len(radii), np.arange(len(radii))).min(axis=1)
    for idx in np.argsort(crossings, kind="stable"):
        first = crossings[idx]
        if first >= SEARCH:
            break
        end = first + OVERLAP
        if raw_land[idx, 1:end+1].any() or land[idx, first:end+1].any():
            continue
        dest = tuple(map(float, samples[idx, end]))
        if not (-180 <= dest[0] <= 180 and -90 <= dest[1] <= 90):
            continue
        # Check the entire vector, including thin islands between ray samples.
        if sh.intersects(reference, sh.LineString([samples[idx, 1], dest])):
            continue
        cut = sh.intersection(coast, sh.LineString([point, dest]))
        if cut.geom_type == "LineString" and not cut.is_empty:
            return dest
    return False  # Nearby original water, but no safe route in the reduced map.


def reconnect(rivers, detailed, reference, coast):
    """Extend only singly incident ends, never across a headland or junction."""
    if len(rivers) != len(detailed):
        raise ValueError("River sets must be aligned")
    lines = [sh.LineString(r["points"]) for r in detailed]
    tree = sh.STRtree(lines)
    ends = Counter(r["points"][j] for r in detailed for j in (0, -1))
    sh.prepare(reference)
    sh.prepare(coast)
    report = dict(added=0, routed=0, routed_segments=0, unresolved=0)
    result = []
    for river, source in zip(rivers, detailed):
        points = list(river["points"])
        for index in (0, -1):
            pt = points[index]
            if pt != source["points"][index]:
                raise ValueError("A river terminal moved during simplification")
            if ends[pt] != 1 or not sh.contains_xy(coast, *pt):
                continue
            if len(tree.query(sh.Point(pt), predicate="dwithin", distance=.01)) > 1:
                continue
            outlet = _outlet(pt, reference, coast)
            if outlet is None:
                continue
            if outlet:
                points.insert(0 if index == 0 else len(points), outlet)
            else:
                # Clip only the independent reference used by the offline
                # search. The extra margin keeps local edges out of reach.
                x, y = pt
                bounds = (x-1, y-1, x+1, y+1)
                local = sh.clip_by_rect(reference, *bounds)
                if not local.is_valid:
                    local = reference.intersection(sh.box(*bounds))
                route = route_inlet(pt, local, coast)
                if not route:
                    report["unresolved"] += 1
                    continue
                if index == 0:
                    points[:0] = reversed(route)
                else:
                    points.extend(route)
                report["routed"] += 1
                report["routed_segments"] += len(route)
            report["added"] += 1
        result.append(dict(river, points=points))
    return result, report
