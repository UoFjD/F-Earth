"""Compare experimental shoreline shelf tile grids between two Atlas archives."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "m2"))
from check_shoreline import SITES
from check_waterways import sample
import shelf_metrics


def compare(game, baseline, candidate, ab_dir):
    baseline, candidate = Path(baseline), Path(candidate)
    report = {
        "baseline": sha256(baseline.read_bytes()).hexdigest(),
        "candidate": sha256(candidate.read_bytes()).hexdigest(),
        "cases": [],
    }
    for scale, seed, ab in ((256, 42, None), (128, 963, ab_dir)):
        windows = {
            key: (lon - 256 / scale, lat - 160 / scale,
                  lon + 256 / scale, lat + 160 / scale)
            for key, (lon, lat) in SITES.items()
        }
        before = sample(game, baseline, scale, seed, windows,
                        ab_dir=ab, shelf=True)
        after = sample(game, candidate, scale, seed, windows,
                       ab_dir=ab, shelf=True)
        observed = {
            key: shelf_metrics.compare(before[key][0], after[key][0])
            for key in windows
        }
        report["cases"].append({
            "scale": scale, "seed": seed, "ab": bool(ab), "windows": observed,
        })
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("game", "baseline", "candidate", "ab-dir", "output"):
        parser.add_argument("--" + arg, required=True, type=Path)
    args = parser.parse_args(argv)
    report = compare(args.game.resolve(), args.baseline.resolve(),
                     args.candidate.resolve(), args.ab_dir.resolve())
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    if any(result["land_changed"] or result["ford_changed"]
           for case in report["cases"]
           for result in case["windows"].values()):
        raise SystemExit("Land or ford tiles changed")


if __name__ == "__main__":
    main()
