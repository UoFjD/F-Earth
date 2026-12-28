"""Interleave packaged F-Earth models on the existing eight-region workload."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "m0")]
import geo
from run_headless_tests import prepare_case


def launch(case, suffix, *, verbose=False):
    save, image = case / f"{suffix}.zip", case / f"{suffix}.png"
    result = geo.execute(case, "create", [
        *(["--verbose"] if verbose else []), "--create", str(save), "--map-gen-seed", "42"])
    if not save.is_file() or not save.stat().st_size:
        raise RuntimeError("Missing save")
    if verbose:
        return programs((case / "create.log").read_text())
    result.update(geo.execute(case, "preview", [
        "--generate-map-preview", str(image), "--map-preview-size",
        "512", "--map-preview-offset", "1742,-4059", "--map-gen-seed", "42"]))
    if not image.is_file() or not image.stat().st_size:
        raise RuntimeError("Missing preview")
    result["preview_sha256"] = hashlib.sha256(image.read_bytes()).hexdigest()
    return result


def programs(log):
    fields = ("processed", "unique", "operations", "registers", "estimated_complexity")
    matches = re.findall(
        r"(Cliff|Entity|Tile) noise program processed (\d+) expressions "
        r"\((\d+) unique\) and has (\d+) operations and (\d+) registers; "
        r"estimated complexity: (\d+)", log)
    if sorted(m[0] for m in matches) != ["Cliff", "Entity", "Tile"]:
        raise ValueError("Expected one compiler report per noise program")
    return {name: dict(zip(fields, map(int, values))) for name, *values in matches}


def stage(folder, package, full_latitude=False):
    settings = {"f-earth-lat-north": 90.0, "f-earth-lat-south": -90.0} if full_latitude else {}
    case, _, _ = prepare_case(folder, "map", geo.ROOT / "factorio", package,
                              settings, HERE / "benchmark.lua")
    record = {"label": package.parent.name, "archive": package.name, "trials": [],
              "settings": settings,
              "sha256": hashlib.sha256(package.read_bytes()).hexdigest()}
    record.update(launch(case, "state"))
    return case, record


def run(packages, *, full_latitude=False, details=False):
    with tempfile.TemporaryDirectory(prefix="fe-models-") as tmp:
        cases = [stage(Path(tmp) / str(i), package.resolve(), full_latitude)
                 for i, package in enumerate(packages)]
        # Rotate the first model of each round and discard the warmup.
        rounds = max(2, math.ceil(6 / len(cases))) * len(cases)
        for round_id in range(1 + rounds):
            for i in range(len(cases)):
                directory, record = cases[(round_id + i) % len(cases)]
                measurement = geo.execute(directory, "bench", [
                    "--benchmark", str(directory / "state.zip"), "--benchmark-ticks", "20"])
                bounds = "-59796,21204" if full_latitude else "-57546,7704"
                if f"GEO_BOUNDS {bounds}\n" not in (directory / "bench.log").read_text():
                    raise ValueError(f"Benchmark did not load expected latitude bounds {bounds}")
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
        if details:
            # Keep extra process launches and verbose output out of the timed batches.
            for r in range(rounds):
                for i in range(len(cases)):
                    case, record = cases[(i + r) % len(cases)]
                    result = launch(case, f"repeat-{r}")
                    if result.pop("preview_sha256") != record["preview_sha256"]:
                        raise ValueError("Preview changed on repeated generation")
                    record.setdefault("launches", []).append(result)
            for case, record in cases:
                record["programs"] = launch(case, "compiler", verbose=True)
                for key in ("create_s", "preview_s", "init_s"):
                    record["median_" + key] = statistics.median(
                        sample[key] for sample in record["launches"])
        return [record for _, record in cases]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packages", type=Path, nargs="+")
    parser.add_argument("--full-latitude", action="store_true",
                        help="include both poles at 450 tiles per degree")
    parser.add_argument("--details", action="store_true",
                        help="repeat launches and read the native --verbose compiler report")
    args = parser.parse_args()
    print(json.dumps(run(args.packages, full_latitude=args.full_latitude,
                         details=args.details), indent=2))
