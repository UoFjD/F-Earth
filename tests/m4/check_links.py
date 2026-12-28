"""Test channel continuity on the actual water tiles at inferred joins and outlets."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
import shapely as sh
from scipy import ndimage as ndi

from check_waterways import sample

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"tools"))
import atlas_canals
import atlas_water
import build_waterways
import vector_model


def point_on(line, station):
    return tuple(line.interpolate(min(line.length, max(0., station))).coords[0])


def observations(raw, compact, rivers):
    # Independent all-pairs distances on the original detailed geometry.
    # No compiler decision records or named test exceptions are consulted.
    lines = [np.array([sh.LineString(r["points"]) for r in group])
             for group in (raw, compact, rivers)]
    ends = [(i, j, r["points"][j]) for i, r in enumerate(raw) for j in (0, -1)]
    counts = Counter(p for i, j, p in ends)
    ends = [(i, j, p) for i, j, p in ends if counts[p] == 1]
    pts = sh.points([p for i, j, p in ends])
    dist = sh.distance(pts[:, None], lines[0][None, :])
    dist[np.arange(len(pts)), [i for i, j, p in ends]] = np.inf
    near = dist.argmin(axis=1)
    broken = (dist.min(axis=1) <= .005) & (sh.distance(pts, lines[1][near]) > .006)
    targets = {}
    for pos, (i, j, point) in enumerate(ends):
        source = lines[2][i]
        if broken[pos]:
            main = lines[2][near[pos]]
            at = main.project(pts[pos])
            own = .055 if j == 0 else source.length-.055
            points = [point_on(source, own), point, point_on(main, at-.055), point_on(main, at+.055)]
            targets[f"join-{pos}"] = points
        if point != rivers[i]["points"][j]:
            path = rivers[i]["points"][::1 if j == 0 else -1]
            at = source.project(pts[pos])
            inland = at+.055 if j == 0 else at-.055
            targets[f"mouth-{pos}"] = [point_on(source, inland), *path[:path.index(point)+1]]
    return targets


def check(game, package, targets, scale, seed):
    windows = {}
    for key, coords in targets.items():
        x, y = zip(*coords)
        windows[key] = (min(x)-.09, min(y)-.09, max(x)+.09, max(y)+.09)
    data = sample(game, package, scale, seed, windows, targets=targets)
    total = dict(join=0, mouth=0)
    failed = {}
    max_error = 0.
    for key, (grid, info) in data.items():
        labels, _ = ndi.label(grid > 0)
        near = info["near"]
        if len(near) != len(targets[key]):
            raise RuntimeError("Incomplete probe at "+key)
        groups = {int(labels[r["y"], r["x"]]) if min(r["x"], r["y"]) >= 0 else 0 for r in near}
        error = max(r["error"] for r in near)
        max_error = max(max_error, error)
        total[key.split("-")[0]] += 1
        if error > 2.5 or len(groups) != 1 or 0 in groups:
            failed[key] = dict(points=targets[key], groups=sorted(groups), max_error=error)
    return dict(scale=scale, seed=seed, tested=total, failures=failed,
                max_distance_tiles=round(max_error, 4))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("game", "zip", "data", "output"):
        parser.add_argument("--"+name, required=True, type=Path)
    args = parser.parse_args()
    model = vector_model.build_playable_model(
        args.data, refine_triangles=True, include_geometries=True)
    raw = build_waterways.load_rivers(args.data, tolerance=0)
    compact = build_waterways.load_rivers(args.data)
    rivers, summary = build_waterways.build_network(args.data, model["coast_references"])
    canals = atlas_canals.load_canals(args.data, model["vector_edges"])
    with ZipFile(args.zip) as z:
        lua = z.read(args.zip.stem + "/prototypes/generated/water.lua")
        if atlas_water.emit_waterways(rivers, canals).encode() != lua:
            raise RuntimeError("Test water network does not match packaged program")
    targets = observations(raw, compact, rivers)
    expected = summary["junctions"]["broken_before"] + summary["outlets"]["added"]
    if not targets or len(targets) != expected:
        raise RuntimeError("Incomplete observation coverage")
    report = dict(sha256=sha256(args.zip.read_bytes()).hexdigest(), **summary, samples=[])
    for scale, seed in ((450, 42), (270, 963)):
        report["samples"].append(check(args.game.resolve(), args.zip.resolve(), targets, scale, seed))
        args.output.write_text(json.dumps(report, indent=2)+"\n")
    if any(sample["failures"] for sample in report["samples"]):
        raise SystemExit("Disconnected hydrographic observations")


if __name__ == "__main__":
    main()
