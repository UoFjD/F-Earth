"""Build two disposable coarse coastlines and index their signed differences."""
from collections import defaultdict
from math import floor

import numpy as np
import shapely as sh


def outer_coast(land, tolerance):
    """Close small concavities, never remove land. Protect holes and other rings."""
    rings, owners = sh.get_rings(sh.get_parts(sh.orient_polygons(land)), return_index=True)
    arrays = [sh.get_coordinates(ring)[:-1] for ring in rings]
    for _ in range(12):
        sizes = np.array(list(map(len, arrays)))
        xy = np.concatenate(arrays)
        prev = np.arange(len(xy)) - 1
        after = prev + 2
        ends = sizes.cumsum()
        starts = ends - sizes
        prev[starts], after[ends-1] = ends-1, starts
        left, right = xy[prev]-xy, xy[after]-xy
        area2 = left[:, 0]*right[:, 1] - left[:, 1]*right[:, 0]
        # Protect the date line, triangles, and convex corners.
        candidates = np.flatnonzero((area2 > 1e-12) & (np.abs(xy[:, 0]) < 179.9)
                                    & (np.repeat(sizes, sizes) > 3))
        chords = sh.linestrings(np.stack((xy[prev[candidates]], xy[after[candidates]]), axis=1))
        p = candidates[sh.distance(chords, sh.points(xy[candidates])) < tolerance]
        if not len(p):
            break
        triangles = sh.polygons(np.stack((xy[prev[p]], xy[p], xy[after[p]]), axis=1))
        segments = sh.STRtree(sh.linestrings(np.stack((xy, xy[after]), axis=1)))
        i, j = segments.query(triangles, predicate="intersects")
        adjacent = ((j == prev[p[i]]) | (j == p[i])
                    | (j == prev[prev[p[i]]]) | (j == after[p[i]]))
        ok = np.ones(len(p), bool)
        ok[i[~adjacent]] = False
        internal, _ = sh.STRtree(sh.points(xy)).query(triangles, predicate="contains")
        ok[internal] = False
        nearby = sh.STRtree(triangles)
        removed = np.zeros(len(xy), bool)
        for idx in np.argsort(area2[p], kind="stable"):
            if ok[idx]:
                removed[p[idx]] = True
                ok[nearby.query(triangles[idx], predicate="intersects")] = False
        if not removed.any():
            break
        arrays = [xy[i:j][~removed[i:j]] for i, j in zip(starts, ends)]
    result = sh.MultiPolygon(sh.polygons([sh.LinearRing(a) for a in arrays], indices=owners))
    if not result.is_valid or land.difference(result).area >= 1e-10:
        raise ValueError("Invalid one-sided coastline")
    return result


def delta_index(target, coarse):
    """At 4 cells/degree, 4096 separates rows even for negative longitudes."""
    patches, cells = [], defaultdict(list)
    for sign, delta in ((1, target.difference(coarse)), (-1, coarse.difference(target))):
        for poly in sh.get_parts(delta):
            if poly.area < 1e-14:
                continue
            x0, y0, x1, y1 = poly.bounds
            info = [sign, x0, y0, x1, y1]
            for ring in (poly.exterior, *poly.interiors):
                coords = list(ring.coords)
                for (a, b), (c, d) in zip(coords, coords[1:]):
                    if b != d:
                        info.extend([min(b, d), max(b, d), a, b, (c-a)/(d-b)])
            patches.append(info)
            for j in range(floor(y0*4), floor(y1*4)+1):
                for i in range(floor(x0*4), floor(x1*4)+1):
                    cells[j*4096+i].append(len(patches))
    return patches, cells


def lua_index(patches, cells):
    # Bound the constant table of each Lua function.
    def blocks(lines):
        for i in range(0, len(lines), 160):
            yield "(function()\n" + "\n".join(lines[i:i+160]) + "\nend)();"

    polys = [f"p[{i}]={{" + ",".join(format(v, ".13g") for v in patch) + "}"
             for i, patch in enumerate(patches, 1)]
    refs = [f"b[{i}]={{" + ",".join(f"p[{v}]" for v in cells[i]) + "}" for i in sorted(cells)]
    return "\n".join(["local p,b={},{}", *blocks(polys), *blocks(refs), "return b\n"])
