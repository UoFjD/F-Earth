"""Compare final Alien Biomes snow, water and volcanic masks between two Atlas ZIPs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from check_regions import RIDGES, probe

QA_WINDOWS = {
    "greenland": (-42, 74),
    "sahara": (15, 22),
    "pamir": (73.3, 38.5),
    "patagonia": (-73.2, -49.4),
    "himalaya-foothills": (86.6, 27.65),
    "caucasus": (43.2, 42.8),
    "siberia": (100, 65),
    "alaska": (-151, 63),
}
WINDOWS = {**RIDGES, **QA_WINDOWS}
FROZEN, VOLCANIC, WATER = 1, 2, 3


def compare_masks(baseline, candidate):
    baseline, candidate = np.asarray(baseline), np.asarray(candidate)
    if baseline.shape != candidate.shape:
        raise ValueError("baseline and candidate masks differ in shape")
    baseline_frozen, candidate_frozen = baseline == FROZEN, candidate == FROZEN
    baseline_count = int(np.count_nonzero(baseline_frozen))
    candidate_count = int(np.count_nonzero(candidate_frozen))
    intersection = int(np.count_nonzero(baseline_frozen & candidate_frozen))
    union = int(np.count_nonzero(baseline_frozen | candidate_frozen))
    return {
        "baseline_frozen": baseline_count,
        "candidate_frozen": candidate_count,
        "false_negatives": int(np.count_nonzero(baseline_frozen & ~candidate_frozen)),
        "false_positives": int(np.count_nonzero(~baseline_frozen & candidate_frozen)),
        "intersection_over_union": None if not union else intersection / union,
        "water_xor": int(np.count_nonzero((baseline == WATER) ^ (candidate == WATER))),
        "volcanic_xor": int(np.count_nonzero((baseline == VOLCANIC) ^ (candidate == VOLCANIC))),
    }


def mixed_snow_land(mask):
    mask = np.asarray(mask)
    frozen = mask == FROZEN
    non_frozen_land = (mask == 0) | (mask == VOLCANIC)
    return bool(frozen.any() and non_frozen_land.any())


def require_matching_versions(baseline_report, candidate_report):
    for key in ("base", "alien-biomes", "alien-biomes-graphics"):
        baseline, candidate = baseline_report.get(key), candidate_report.get(key)
        if not baseline or baseline != candidate:
            raise RuntimeError(f"Mismatched {key} versions: {baseline!r} != {candidate!r}")


def verify(game, baseline, candidate, ab_dir, *, scale=270, seeds=(42, 963)):
    baseline, candidate = Path(baseline), Path(candidate)
    baseline_sha = sha256(baseline.read_bytes()).hexdigest()
    candidate_sha = sha256(candidate.read_bytes()).hexdigest()
    cases, failures, versions = {}, [], None
    for seed in seeds:
        baseline_masks, candidate_masks = {}, {}
        baseline_report = probe(
            game, baseline, windows=WINDOWS, tile_masks=baseline_masks,
            ab_dir=ab_dir, scale=scale, seed=seed)
        candidate_report = probe(
            game, candidate, windows=WINDOWS, tile_masks=candidate_masks,
            ab_dir=ab_dir, scale=scale, seed=seed)
        require_matching_versions(baseline_report, candidate_report)
        if versions is None:
            versions = {
                "game": baseline_report["base"],
                "expansion": baseline_report["expansion"],
                "baseline": baseline_report["version"],
                "candidate": candidate_report["version"],
                "alien-biomes": baseline_report["alien-biomes"],
                "alien-biomes-graphics": baseline_report["alien-biomes-graphics"],
            }
        seed_cases, mixed = {}, False
        for site in WINDOWS:
            metrics = compare_masks(baseline_masks[site], candidate_masks[site])
            seed_cases[site] = metrics
            mixed = mixed or mixed_snow_land(baseline_masks[site])
            if (metrics["false_negatives"] or metrics["false_positives"]
                    or metrics["water_xor"] or metrics["volcanic_xor"]):
                failures.append(f"seed {seed} {site}: mask difference")
        if not mixed:
            failures.append(f"seed {seed}: baseline has no mixed snow/land window")
        cases[str(seed)] = seed_cases
    return {
        "baseline": baseline.name,
        "candidate": candidate.name,
        "baseline_sha256": baseline_sha,
        "candidate_sha256": candidate_sha,
        "versions": versions,
        "scale": scale,
        "seeds": list(seeds),
        "cases": cases,
        "failures": failures,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("game", "baseline", "candidate", "ab-dir", "output"):
        parser.add_argument("--" + arg, required=True, type=Path)
    parser.add_argument("--scale", type=int, default=270)
    parser.add_argument("--seeds", nargs="+", type=int, default=[42, 963])
    args = parser.parse_args(argv)
    report = verify(args.game.resolve(), args.baseline.resolve(),
                    args.candidate.resolve(), args.ab_dir.resolve(),
                    scale=args.scale, seeds=args.seeds)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    if report["failures"]:
        raise SystemExit("Snow mask comparison failed: inspect the report")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
