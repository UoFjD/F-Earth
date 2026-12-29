"""Paired fresh-process startup timing for two packaged Atlas builds."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import median
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "m2"))
from compare_maps import ATLAS, VERSIONS, enable_biomes, geo, identity, prepare_case

LABELS = ("candidate", "previous", "previous_ab", "candidate_ab")
TIMINGS = ("init_s", "core_checksum_s", "prototype_s", "map_compile_s",
           "create_s", "create_kib", "goodbye_s")
PATTERNS = {
    "header": r"^[ \t]*([0-9]+(?:\.[0-9]+)?)[ \t]+.*?;\s*Factorio\s+(\S+)\s+\(build",
    "mod": r"^[ \t]*[0-9]+(?:\.[0-9]+)?[ \t]+Loading mod f-earth\s+(\S+)\s+\(data\.lua\)",
    "core": r"^[ \t]*([0-9]+(?:\.[0-9]+)?)[ \t]+Checksum for core:\s*\d+\s*$",
    "prototype": r"^[ \t]*([0-9]+(?:\.[0-9]+)?)[ \t]+Prototype list checksum:\s*\d+\s*$",
    "init": r"^[ \t]*([0-9]+(?:\.[0-9]+)?)[ \t]+Factorio initialised\s*$",
    "compile": r"^[ \t]*([0-9]+(?:\.[0-9]+)?)[ \t]+.*?MapGenSettings compilation took\s+([0-9]+(?:\.[0-9]+)?)\s+seconds\.\s*$",
    "goodbye": r"^[ \t]*([0-9]+(?:\.[0-9]+)?)[ \t]+Goodbye\s*$",
}


def _single(text, key):
    matches = re.findall(PATTERNS[key], text, re.MULTILINE)
    if len(matches) != 1:
        raise ValueError(f"Expected one {key} milestone, got {len(matches)}")
    return matches[0]


def _seconds(value, label, positive=False):
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {label}") from exc
    if not math.isfinite(number) or number < 0 or (positive and number == 0):
        raise ValueError(f"Invalid {label}")
    return number


def parse_log(log, expected_version, *, ab=False):
    header_time, engine = _single(log, "header")
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", engine):
        raise ValueError("Invalid engine version")
    if _single(log, "mod") != str(expected_version):
        raise ValueError("Unexpected loaded f-earth version")
    # The graphics-only dependency has no data.lua. Read both versions from
    # the active mod list that Alien Biomes prints on startup.
    versions = dict(re.findall(r'\["(alien-biomes(?:-graphics)?)"\]\s*=\s*"([^"]+)"', log))
    if versions != (VERSIONS if ab else {}) or ("Loading mod alien-biomes " in log) != ab:
        raise ValueError("Unexpected Alien Biomes versions or load state")
    core_time = _seconds(_single(log, "core"), "core checksum time")
    prototype_time = _seconds(_single(log, "prototype"), "prototype checksum time")
    init_time = _seconds(_single(log, "init"), "initialisation time")
    compile_time_text, duration = _single(log, "compile")
    compile_time = _seconds(compile_time_text, "map compilation time")
    duration = _seconds(duration, "map compilation duration", positive=True)
    goodbye_time = _seconds(_single(log, "goodbye"), "goodbye time")
    milestones = [
        _seconds(header_time, "header time"), core_time, prototype_time,
        init_time, compile_time, goodbye_time,
    ]
    if any(later < earlier for earlier, later in zip(milestones, milestones[1:])):
        raise ValueError("Nonchronological startup milestones")
    return {
        "engine_version": engine,
        "init_s": init_time,
        "core_checksum_s": core_time,
        "prototype_s": round(prototype_time - core_time, 3),
        "map_compile_s": duration,
        "goodbye_s": goodbye_time,
    }


def run_once(root, name, label, package, ab_dir, seed, expected_version):
    folder, _, mods = prepare_case(
        Path(root), name, geo.ROOT / "factorio", package, {},
        HERE.parent / "m2/benchmark.lua")
    if label.endswith("_ab"):
        enable_biomes(mods, ab_dir)
    settings = folder / "map.json"
    settings.write_text(json.dumps({"property_expression_names": ATLAS}))
    launch = geo.execute(folder, "create", [
        "--verbose", "--create", str(folder / "world.zip"),
        "--map-gen-settings", str(settings), "--map-gen-seed", str(seed)])
    save = folder / "world.zip"
    if not save.is_file() or save.stat().st_size == 0:
        raise RuntimeError(f"{label}: missing world.zip")
    parsed = parse_log((folder / "create.log").read_text(), expected_version,
                       ab=label.endswith("_ab"))
    record = {key: parsed[key] for key in
              ("init_s", "core_checksum_s", "prototype_s",
               "map_compile_s", "goodbye_s")}
    record.update(create_s=launch["create_s"], create_kib=launch["create_kib"])
    return record, parsed["engine_version"]


def benchmark(previous, candidate, ab_dir, runs=4, seed=42):
    if isinstance(runs, bool) or not isinstance(runs, int) or runs < 1:
        raise ValueError("runs must be a positive integer")
    previous, candidate = Path(previous), Path(candidate)
    packages, versions, archives = {}, {}, {}
    for label, package in (("previous", previous), ("candidate", candidate)):
        name, version = identity(package)
        if name != "f-earth":
            raise ValueError(f"Unexpected archive {package.name}")
        packages[label] = package
        versions[label] = version
        archives[label] = {
            "archive": package.name,
            "version": version,
            "sha256": hashlib.sha256(package.read_bytes()).hexdigest(),
        }
    results = {label: {"runs": []} for label in LABELS}
    engine_versions, order = set(), []
    with tempfile.TemporaryDirectory(prefix="fe-startup-") as temp:
        root = Path(temp)
        for run in range(runs):
            labels = LABELS if run % 2 == 0 else tuple(reversed(LABELS))
            for label in labels:
                base = label[:-3] if label.endswith("_ab") else label
                record, engine = run_once(
                    root, f"{run}-{label}", label, packages[base],
                    ab_dir, seed, versions[base])
                engine_versions.add(engine)
                results[label]["runs"].append(record)
                order.append(label)
    if len(engine_versions) != 1:
        raise ValueError("Inconsistent engine versions")
    for result in results.values():
        result["medians"] = {
            key: median(item[key] for item in result["runs"])
            for key in TIMINGS
        }
    return {
        **archives,
        "runs": runs,
        "seed": seed,
        "order": order,
        "engine_version": next(iter(engine_versions)),
        "ab_versions": VERSIONS,
        "results": results,
    }


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("previous", "zip", "ab-dir", "output"):
        parser.add_argument("--" + arg, required=True, type=Path)
    parser.add_argument("--runs", type=int, default=4)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be positive")
    return args


def main(argv=None):
    args = parse_args(argv)
    report = benchmark(args.previous, args.zip, args.ab_dir,
                       runs=args.runs, seed=args.seed)
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
