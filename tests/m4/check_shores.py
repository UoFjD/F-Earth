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
    return dict(tiles=int(changed.size), changed=int(changed.sum()),
                away_from_coast=int((changed & ~fringe).sum()),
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("game", "baseline", "candidate", "output"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--ab-dir", type=Path)
    args = parser.parse_args()
    report = compare(args.game.resolve(), args.baseline.resolve(), args.candidate.resolve(), args.ab_dir)
    args.output.write_text(json.dumps(report, indent=2)+"\n")
    if any(w["connectivity"] or w["away_from_coast"]
           for case in report["cases"] for w in case["windows"].values()):
        raise SystemExit("Inspect changed inland tiles or differences in water routes or island counts")
