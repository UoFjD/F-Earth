"""Interleave packaged F-Earth models on the existing eight-region workload."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import statistics
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "m0")]
import geo
from run_headless_tests import prepare_case


def stage(folder, package):
    case, _, _ = prepare_case(folder, "map", geo.ROOT / "factorio", package,
                              {}, HERE / "benchmark.lua")
    record = {"label": package.parent.name, "trials": [],
              "sha256": hashlib.sha256(package.read_bytes()).hexdigest()}
    record.update(geo.execute(case, "create", [
        "--create", str(case / "state.zip"), "--map-gen-seed", "42"]))
    record.update(geo.execute(case, "preview", [
        "--generate-map-preview", str(case / "preview.png"), "--map-preview-size",
        "512", "--map-preview-offset", "1742,-4059", "--map-gen-seed", "42"]))
    return case, record


def run(packages):
    with tempfile.TemporaryDirectory(prefix="fe-models-") as tmp:
        cases = [stage(Path(tmp) / str(i), package.resolve())
                 for i, package in enumerate(packages)]
        # Rotate the first model of each round and discard the warmup.
        rounds = max(2, math.ceil(6 / len(cases))) * len(cases)
        for round_id in range(1 + rounds):
            for i in range(len(cases)):
                directory, record = cases[(round_id + i) % len(cases)]
                measurement = geo.execute(directory, "bench", [
                    "--benchmark", str(directory / "state.zip"), "--benchmark-ticks", "20"])
                record["trials"].append(measurement)
            print("Completed round", round_id, [record["trials"][-1]["chunks"]
                  for _, record in cases], file=sys.stderr, flush=True)
        # Factorio may generate additional fringe chunks. The in-game probe
        # checks the same 8 * 9 * 9 requested chunks for every single run.
        for _, record in cases:
            steady = record["trials"][1:]
            record["requested"] = 8 * 9 * 9
            record["median_batch_time_s"] = statistics.median(
                sum(t["batch_s"]) for t in steady)
            if min(t["chunks"] for t in record["trials"]) < record["requested"]:
                raise ValueError("Fewer chunks than the verified requested set")
            record["median_rate"] = statistics.median(t["chunks_s"] for t in steady)
            record["median_KiB"] = statistics.median(t["bench_kib"] for t in steady)
        return [record for _, record in cases]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packages", type=Path, nargs="+")
    args = parser.parse_args()
    print(json.dumps(run(args.packages), indent=2))
