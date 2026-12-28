"""Measure compiled program changes using omissions in a temporary QA mod."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "m2")]
from ablate import omit
from bench_models import programs
from check_bounds import ATLAS_VERSION, vector_version
from run_headless_tests import parse_markers, prepare_case, run_factorio

AFFECTS = {
    "rivers": {"Tile"}, "canals": {"Tile"}, "fords": {"Tile"},
    "mountains": {"Cliff"}, "resources": {"Entity"},
    "climate": {"Tile", "Entity"},
}
SETTINGS = {"boundary-tile", "cut-mode", "custom-cut-lon", "lat-north", "lat-south",
            "scale", "spawn-assist", "spawn-lat", "spawn-lon", "spawn-preset"}


def measure(folder, game, package, remove=None):
    name = remove or "full"
    case, config, mods = prepare_case(folder, name, game, package, {}, HERE / "cost.lua")
    if remove:
        omit(mods, {remove})
    output = run_factorio(game, config, mods, [
        "--no-crash-handler", "--verbose", "--create", case / "world.zip", "--map-gen-seed", 42], name)
    info = parse_markers(output, name)
    if info["version"] != ATLAS_VERSION or info["seed"] != "42" or float(info["scale"]) != 450:
        raise RuntimeError(f"{name}: unexpected map parameters")
    if set(info["settings"].split(",")) != SETTINGS or info["booleans"] != "spawn-assist":
        raise RuntimeError(f"{name}: unexpected startup controls")
    return info, programs(output)


def compare(full, without):
    delta = {}
    errors = []
    for key, expected in AFFECTS.items():
        delta[key] = {program: full[program]["operations"] - without[key][program]["operations"]
                      for program in ("Tile", "Entity", "Cliff")}
        changed = {p for p, value in delta[key].items() if value}
        if changed != expected:
            errors.append(f"{key}: changed {sorted(changed)}, expected {sorted(expected)}")
    return delta, errors


def verify(game, package):
    if vector_version(package) != ATLAS_VERSION:
        raise ValueError("Expected the complete world package")
    digest = sha256(package.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="fe-profiles-") as tmp:
        root = Path(tmp)
        info, full = measure(root, game, package)
        without = {}
        for key in AFFECTS:
            observed, without[key] = measure(root, game, package, key)
            if observed != info:
                raise RuntimeError("The test probe changed map controls")
    if sha256(package.read_bytes()).hexdigest() != digest:
        raise RuntimeError("Package changed during the experiment")
    delta, errors = compare(full, without)
    return dict(sha256=digest, parameters=info, full=full, operations_delta=delta,
                without=without, errors=errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("game","zip","output"):
        parser.add_argument("--"+key, required=True, type=Path)
    args = parser.parse_args()
    report = verify(args.game.resolve(), args.zip.resolve())
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True)+"\n")
    if report["errors"]:
        raise SystemExit(report["errors"])
