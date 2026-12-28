"""Build the four optional crossings against the actual F-Earth coastline."""
from __future__ import annotations

import math
from pathlib import Path

import fiona
import numpy as np
from scipy import ndimage
from shapely.geometry import LineString

import atlas_sources
import build_waterways

# Canal identities select an independent artificial layer. No canal is an input
# to the natural coast simplifier, and no endpoint is hand-placed.
CENTERLINES = {"Suez Canal": "suez", "Panama Canal": "panama"}
PASSAGES = ("kiel", "corinth")
RESOLUTION = 240
CLEARANCE = 0.075  # exceeds peak warp on either axis, plus rounding at 30/deg


def stitch(parts, *, max_gap=0.004):
    """Join a single unbranched passage, including its lake centerlines."""
    if not parts:
        raise ValueError("Missing canal centerline")
    paths = [list(p) for p in parts]
    while len(paths) > 1:
        choices = ((math.dist(a[i], b[j]), n, m, i, j)
                   for n, a in enumerate(paths) for m, b in enumerate(paths)
                   if n < m for i in (0, -1) for j in (0, -1))
        distance, n, m, i, j = min(choices)
        if distance > max_gap:
            raise ValueError(f"Canal centerline gap of {distance:.5g} degrees")
        a, b = paths[n], paths.pop(m)
        if i == 0:
            a.reverse()
        if j == -1:
            b.reverse()
        a.extend(b[1:] if a[-1] == b[0] else b)
    return list(LineString(paths[0]).simplify(0.005).coords)


def courses(data_dir, *, fetch=False):
    centerlines = build_waterways._source_path(
        data_dir, build_waterways._source_entry(), fetch)
    groups = {name: [] for name in (*CENTERLINES.values(), *PASSAGES)}
    with fiona.open("zip://" + str(Path(centerlines).resolve())) as src:
        for rec in src:
            name = CENTERLINES.get(rec.properties["name"])
            if name:
                groups[name].extend(build_waterways._parts(rec.geometry))
    network = atlas_sources.source(data_dir, "maritime", fetch=fetch)
    with fiona.open(network) as src:
        for rec in src.filter(where='"pass" IN (\'kiel\',\'corinth\')'):
            name = rec.properties["pass"]
            if name in PASSAGES:
                groups[name].extend(build_waterways._parts(rec.geometry))
    return {name: stitch(paths) for name, paths in groups.items()}


def land_grid(edges, xs, ys):
    """Reference half-open crossing rule, evaluated on a small local grid."""
    changes = np.zeros((len(ys), len(xs) + 1), dtype=np.int32)
    for x0, y0, x1, y1 in edges:
        if max(x0, x1) <= xs[0] or max(y0, y1) <= ys[0] or min(y0, y1) > ys[-1]:
            continue
        lo, hi = np.searchsorted(ys, sorted((y0, y1)))
        rows = np.arange(lo, hi)
        cross = x0 + (ys[rows] - y0) * ((x1 - x0) / (y1 - y0))
        cols = np.searchsorted(xs, cross)
        sign = 1 if y0 < y1 else -1
        changes[rows, 0] += sign
        changes[rows, cols] -= sign
    return changes[:, :-1].cumsum(axis=1) > 0


def connect(points, edges):
    """Terminate at two different open waters, never an enclosed lake."""
    p = np.asarray(points, dtype=float)
    xs, ys = [np.arange(v.min() - .45, v.max() + .45, 1 / RESOLUTION) for v in p.T]
    land = land_grid(edges, xs, ys)
    labels, _ = ndimage.label(~land)
    open_water = set(np.r_[labels[0], labels[-1], labels[:, 0], labels[:, -1]]) - {0}
    deep = ndimage.distance_transform_edt(~land) >= CLEARANCE * RESOLUTION

    def options(endpoint):
        x, y = endpoint
        d2 = (xs[None, :] - x)**2 + (ys[:, None] - y)**2
        for label in sorted(open_water):
            costs = np.where(deep & (labels == label), d2, np.inf)
            row, col = np.unravel_index(costs.argmin(), costs.shape)
            distance = math.sqrt(costs[row, col])
            if distance > .36:
                continue
            # An exit may leave land once. Reject shortcuts through a lake or
            # across another headland even if the destination would be closer.
            count = max(2, math.ceil(distance * RESOLUTION * 2))
            ix = np.rint(np.linspace((x-xs[0])*RESOLUTION, col, count)).astype(int)
            iy = np.rint(np.linspace((y-ys[0])*RESOLUTION, row, count)).astype(int)
            path = labels[iy, ix]
            if (np.all((path == 0) | (path == label))
                    and np.count_nonzero(np.diff(path > 0)) <= 1):
                yield label, distance, (float(xs[col]), float(ys[row]))

    start, end = list(options(p[0])), list(options(p[-1]))
    pairs = [(a[1] + b[1], a[2], b[2]) for a in start for b in end
             if a[0] != b[0]]
    if not pairs:
        raise ValueError("No two unobstructed sea outlets for canal")
    _, first, last = min(pairs)
    out = list(points)
    if math.dist(first, points[0]) >= 1e-6:
        out.insert(0, first)
    if math.dist(last, points[-1]) >= 1e-6:
        out.append(last)
    return out


def load_canals(data_dir, edges, *, fetch=False):
    return [{"name": name, "points": connect(points, edges)}
            for name, points in courses(data_dir, fetch=fetch).items()]
