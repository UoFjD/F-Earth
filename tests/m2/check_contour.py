"""Compare Atlas shoreline signs globally and along original segment normals."""
import argparse
from hashlib import sha256
import json
import math
import numbers
from pathlib import Path
import sys

import numpy as np
import shapely as sh
from shapely.strtree import STRtree

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tools")]
import check_winding
import vector_model

RANDOM_COUNT = 30000
RANDOM_SEED = 20261229
MAX_VIOLATIONS = 10


def validate_limit(limit):
    if (isinstance(limit, (bool, np.bool_)) or not isinstance(limit, numbers.Real)
            or not math.isfinite(float(limit)) or float(limit) <= 0):
        raise ValueError("limit must be a finite positive number")
    return float(limit)


def wrap_longitude(lon):
    return (lon + 180.0) % 360.0 - 180.0


def sample_sets(edges, limit, random_count=RANDOM_COUNT):
    limit = validate_limit(limit)
    rng = np.random.default_rng(RANDOM_SEED)
    random = np.column_stack((
        rng.uniform(-180.0, 180.0, random_count),
        rng.uniform(-90.0, 90.0, random_count),
    )).astype(np.float32).reshape(-1, 2)
    sampled = {name: [] for name in (
        "center", "normal_half_plus", "normal_half_minus",
        "normal_double_plus", "normal_double_minus")}
    offsets = (
        ("center", 0.0),
        ("normal_half_plus", limit * 0.5),
        ("normal_half_minus", -limit * 0.5),
        ("normal_double_plus", limit * 2.0),
        ("normal_double_minus", -limit * 2.0),
    )
    for x0, y0, x1, y1 in edges:
        x0, y0, x1, y1 = map(float, (x0, y0, x1, y1))
        if not all(map(math.isfinite, (x0, y0, x1, y1))):
            raise ValueError("degenerate segment coordinates")
        if y0 == y1:
            continue
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        if not length or not math.isfinite(length):
            raise ValueError("degenerate segment length")
        nx, ny = -dy / length, dx / length
        mx, my = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        for name, offset in offsets:
            lon = wrap_longitude(mx + nx * offset)
            lat = min(90.0, max(-90.0, my + ny * offset))
            sampled[name].append((lon, lat))
    sets = {"random": random}
    for name, points in sampled.items():
        sets[name] = np.asarray(points, dtype=np.float32).reshape(-1, 2)
    return sets


def boundary_segments(geometry):
    segments = []
    for part in sh.get_parts(geometry):
        if isinstance(part, sh.Polygon):
            rings = (part.exterior, *part.interiors)
        elif isinstance(part, sh.LineString):
            rings = (part,)
        else:
            continue
        for ring in rings:
            coords = list(ring.coords)
            for start, end in zip(coords, coords[1:]):
                if start == end:
                    continue
                segments.append((
                    float(start[0]), float(start[1]),
                    float(end[0]), float(end[1])))
    if not segments:
        raise ValueError("degenerate geometry: no boundary segments")
    return segments


def nearest_distances(points, segments):
    points = np.asarray(points, dtype=np.float64)
    if (points.ndim != 2 or points.shape[1] != 2
            or not np.isfinite(points).all()):
        raise ValueError("degenerate sample points")
    if not len(points):
        return np.empty(0, dtype=np.float64)
    if not segments:
        raise ValueError("no boundary segments")
    lines = []
    for segment in segments:
        x0, y0, x1, y1 = map(float, segment)
        if not all(map(math.isfinite, (x0, y0, x1, y1))):
            raise ValueError("degenerate boundary segment")
        if x0 == x1 and y0 == y1:
            continue
        for shift in (-360.0, 0.0, 360.0):
            lines.append(sh.LineString((
                (x0 + shift, y0), (x1 + shift, y1))))
    if not lines:
        raise ValueError("degenerate boundary segments")
    tree = STRtree(lines)
    indices, distances = tree.query_nearest(
        sh.points(points), return_distance=True, all_matches=False)
    if len(distances) != len(points):
        raise ValueError("Missing boundary distances")
    ordered = np.empty(len(points))
    ordered[indices[0]] = distances
    return ordered


def assess(points, results, segments, limit):
    limit = validate_limit(limit)
    points = np.asarray(points, dtype=np.float32)
    results = np.asarray(results, dtype=np.float64)
    if (points.ndim != 2 or points.shape[1] != 2 or not len(points)
            or results.shape != (len(points), 2)
            or not np.isfinite(points).all() or not np.isfinite(results).all()):
        raise ValueError("degenerate sample or result data")
    if not segments:
        raise ValueError("no boundary segments")
    differing = (results[:, 0] > 0) != (results[:, 1] > 0)
    bad = np.flatnonzero(differing)
    distances = (nearest_distances(points[bad], segments)
                 if len(bad) else np.empty(0, dtype=np.float64))
    above = distances > limit
    violations = []
    for index, distance in zip(bad[above][:MAX_VIOLATIONS],
                               distances[above][:MAX_VIOLATIONS]):
        violations.append({
            "x": float(points[index, 0]),
            "y": float(points[index, 1]),
            "baseline": float(results[index, 0]),
            "candidate": float(results[index, 1]),
            "distance_deg": float(distance),
        })
    return {
        "differing_signs": int(len(bad)),
        "max_distance_deg": float(distances.max()) if len(distances) else 0.0,
        "count_above_limit": int(np.count_nonzero(above)),
        "first_violations": violations,
    }


def compare(game, baseline, candidate, data, limit):
    limit = validate_limit(limit)
    baseline, candidate = Path(baseline), Path(candidate)
    if not check_winding.archive_family(baseline, candidate):
        raise ValueError("Expected two native Atlas archives")
    model = vector_model.build_playable_model(
        data, refine_triangles=True, include_geometries=True)
    edges = model["vector_edges"]
    references = model.get("coast_references")
    if not edges or not references or len(references) != 2:
        raise ValueError("degenerate source geometry")
    segments = boundary_segments(references[1])
    sets = sample_sets(edges, limit)
    if not len(sets["center"]):
        raise ValueError("degenerate source geometry: no nonhorizontal segments")
    names = list(sets)
    offsets = {}
    position = 0
    for name in names:
        size = len(sets[name])
        offsets[name] = (position, position + size)
        position += size
    points = np.vstack([sets[name] for name in names]).astype(np.float32)
    if not len(points) or not np.isfinite(points).all():
        raise ValueError("degenerate sample coordinates")
    reference, proposed = check_winding.winding(baseline), check_winding.winding(candidate)
    results = np.full((len(points), 2), np.nan, dtype=np.float64)
    for indices, encoded, scale in check_winding.batches(points):
        # Keep each property query spatially local as it would be during
        # chunk generation. Store results back in the original sample order.
        order = np.lexsort((encoded[:, 0], encoded[:, 1]))
        indices, encoded = indices[order], encoded[order]
        row = check_winding.probe(
            game, candidate, reference, proposed, encoded, scale, atlas=True)
        if (row.shape != (len(indices), 4)
                or not np.array_equal(row[:, :2].astype("f"), points[indices])):
            raise ValueError("Engine coordinates lost precision or samples")
        results[indices] = row[:, 2:]
    if not np.isfinite(results).all() or any(np.unique(r > 0).size < 2 for r in results.T):
        raise ValueError("Missing or degenerate winding samples")
    summary = assess(points, results, segments, limit)
    differing_by_set = {}
    for name in names:
        start, end = offsets[name]
        differing_by_set[name] = int(np.count_nonzero(
            (results[start:end, 0] > 0) != (results[start:end, 1] > 0)))
    return {
        "baseline": baseline.name,
        "candidate": candidate.name,
        "baseline_sha256": sha256(baseline.read_bytes()).hexdigest(),
        "candidate_sha256": sha256(candidate.read_bytes()).hexdigest(),
        "limit_deg": limit,
        "sample_counts": {name: len(sets[name]) for name in names},
        "differing_signs_by_set": differing_by_set,
        **summary,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("baseline", "candidate", "game", "data", "output"):
        parser.add_argument("--" + arg, required=True, type=Path)
    parser.add_argument("--limit", required=True, type=float)
    args = parser.parse_args(argv)
    report = compare(args.game.resolve(), args.baseline.resolve(),
                     args.candidate.resolve(), args.data, args.limit)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    if report["count_above_limit"]:
        raise SystemExit("Contour sign differences exceed limit: inspect the report")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
