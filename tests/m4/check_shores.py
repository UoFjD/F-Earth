"""Compare Atlas water masks and local connectivity at the existing coast windows."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi

from check_waterways import sample
from check_shoreline import SITES
from check_tiles import geometry


def compare_masks(before, after):
    if before.shape != after.shape or not before.size:
        raise ValueError("Different or empty window")
    changed = before != after
    # Distance to a pre-existing coast in either direction. Reject a new
    # inland pool or isolated ocean island, even when it is just one tile.
    fringe = ndi.maximum_filter(before, 3) != ndi.minimum_filter(before, 3)
    a, b = geometry(~before), geometry(~after)
    # Report the effect of fringe changes without relaxing the strict alarm
    # below. A shifted shoreline need not add an island or an inland pool.
    def features(wet, land):
        labels, count = ndi.label(wet)
        edges = set(np.r_[labels[0], labels[-1], labels[:, 0], labels[:, -1]]) - {0}
        return dict(islands=land["islands"], tiny_islands=land["tiny"],
                    enclosed_water=count-len(edges), buildable_32=land["sites32"])

    distance = ndi.distance_transform_cdt(~fringe, metric="chessboard")
    farthest = int(distance[changed].max(initial=0)) if fringe.any() else None
    return dict(tiles=int(changed.size), changed=int(changed.sum()),
                away_from_coast=int((changed & ~fringe).sum()),
                max_steps_from_fringe=farthest,
                before=features(before, a), after=features(after, b),
                connectivity=[key for key in ("water_ew", "water_ns", "islands")
                              if a[key] != b[key]],
                before_sha256=sha256(before.tobytes()).hexdigest(),
                after_sha256=sha256(after.tobytes()).hexdigest())


def compare(game, baseline, candidate, ab_dir=None):
    report = dict(baseline=sha256(baseline.read_bytes()).hexdigest(),
                  candidate=sha256(candidate.read_bytes()).hexdigest(), cases=[])
    for scale, seed, ab in [(270, 42, None), (450, 963, ab_dir)]:
        windows = {k: (lon-256/scale, lat-160/scale, lon+256/scale, lat+160/scale)
                   for k, (lon, lat) in SITES.items()}
        a, b = [sample(game, z, scale, seed, windows, ab_dir=ab) for z in (baseline, candidate)]
        observed = {k: compare_masks(a[k][0] > 0, b[k][0] > 0) for k in windows}
        report["cases"].append(dict(scale=scale, seed=seed, ab=bool(ab), windows=observed))
    return report


def check_vertices(game, baseline, candidate, scan):
    """Generate the actual shoreline surrounding every observed field change."""
    report = dict(baseline=sha256(baseline.read_bytes()).hexdigest(),
                  candidate=sha256(candidate.read_bytes()).hexdigest(), cases=[])
    if any(scan[key] != report[key] for key in ("baseline", "candidate")):
        raise ValueError("Vertex scan belongs to other archives")
    for name, case in scan["cases"].items():
        if not case["positions"]:
            continue
        prefix, _, option = name.rpartition("_")
        if prefix != "tasmania_pacific":
            raise ValueError("Unsupported projection")
        scale, seed = case["scale"], case["seed"]
        sites = {f"corner{i}": p for i, p in enumerate(case["positions"])}
        windows = {k: (147.33+(x-64)/scale, -42.88-(y+64)/scale,
                       147.33+(x+64)/scale, -42.88-(y-64)/scale) for k, (x, y) in sites.items()}
        a, b = [sample(game, z, scale, seed, windows, requested_scale=int(option))
                for z in (baseline, candidate)]
        observed = {}
        for key, pos in sites.items():
            before, after = a[key][0] > 0, b[key][0] > 0
            observed[key] = dict(compare_masks(before, after), position=pos,
                                 before_water=bool(before[64, 64]), after_water=bool(after[64, 64]))
        report["cases"].append(dict(scale=scale, seed=seed, ab=False, windows=observed))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("game", "baseline", "candidate", "output"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--ab-dir", type=Path)
    parser.add_argument("--vertices", type=Path, help="Only revisit changes from check_vertex_tiles.py")
    args = parser.parse_args()
    paths = args.game.resolve(), args.baseline.resolve(), args.candidate.resolve()
    if args.vertices:
        if args.ab_dir:
            parser.error("Vertex scans use Base only")
        report = check_vertices(*paths, json.loads(args.vertices.read_text()))
    else:
        report = compare(*paths, args.ab_dir)
    args.output.write_text(json.dumps(report, indent=2)+"\n")
    if any(w["connectivity"] or w["away_from_coast"]
           for case in report["cases"] for w in case["windows"].values()):
        raise SystemExit("Inspect changed inland tiles or differences in water routes or island counts")
