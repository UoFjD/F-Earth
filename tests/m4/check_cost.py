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
from alien_biomes import check_biomes, enable_biomes
from bench_models import programs
from check_bounds import FULL_ATLAS_VERSIONS, vector_version
from run_headless_tests import parse_markers, prepare_case, run_factorio

AFFECTS = {
    "coast": {"Tile"},
    "volcanoes": {"Tile"},
    "rivers": {"Tile"}, "canals": {"Tile"}, "fords": {"Tile"},
    "mountains": {"Cliff"}, "resources": {"Entity"},
    "climate": {"Tile", "Entity"},
}


def effects(*, biomes):
    return AFFECTS | {"snow": {"Tile"}} if biomes else AFFECTS


def measure(folder, game, package, remove=None, *, ab_dir=None):
    name = remove or "full"
    case, config, mods = prepare_case(folder, name, game, package, {}, HERE / "cost.lua")
    if ab_dir:
        enable_biomes(mods, ab_dir)
    if remove:
        omit(mods, {remove})
    output = run_factorio(game, config, mods, [
        "--no-crash-handler", "--verbose", "--preset", "f-earth-pacific", "--create", case / "world.zip", "--map-gen-seed", 42], name)
    info = parse_markers(output, name)
    if ab_dir:
        check_biomes(info)
    elif "alien-biomes" in info:
        raise RuntimeError("Unexpected Alien Biomes dependency")
    if (info["version"] != vector_version(package) or info["seed"] != "42"
            or abs(float(info["scale"]) - 128) > 1e-5):
        raise RuntimeError(f"{name}: unexpected map parameters")
    if info.get("settings", "") != "" or info.get("booleans", "") != "":
        raise RuntimeError(f"{name}: unexpected startup controls")
    return info, programs(output)


def compare(full, without, *, biomes=False):
    delta = {}
    errors = []
    for key, expected in effects(biomes=biomes).items():
        delta[key] = {program: full[program]["operations"] - without[key][program]["operations"]
                      for program in ("Tile", "Entity", "Cliff")}
        changed = {p for p, value in delta[key].items() if value}
        if changed != expected:
            errors.append(f"{key}: changed {sorted(changed)}, expected {sorted(expected)}")
    return delta, errors


def verify(game, package, *, ab_dir=None):
    if vector_version(package) not in FULL_ATLAS_VERSIONS:
        raise ValueError("Expected the complete world package")
    digest = sha256(package.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="fe-profiles-") as tmp:
        root = Path(tmp)
        info, full = measure(root, game, package, ab_dir=ab_dir)
        without = {}
        for key in effects(biomes=bool(ab_dir)):
            observed, without[key] = measure(root, game, package, key, ab_dir=ab_dir)
            if observed != info:
                raise RuntimeError("The test probe changed map controls")
    if sha256(package.read_bytes()).hexdigest() != digest:
        raise RuntimeError("Package changed during the experiment")
    delta, errors = compare(full, without, biomes=bool(ab_dir))
    return dict(sha256=digest, parameters=info, full=full, operations_delta=delta,
                without=without, errors=errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("game","zip","output"):
        parser.add_argument("--"+key, required=True, type=Path)
    parser.add_argument("--ab-dir", type=Path)
    args = parser.parse_args()
    report = verify(args.game.resolve(), args.zip.resolve(), ab_dir=args.ab_dir)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True)+"\n")
    if report["errors"]:
        raise SystemExit(report["errors"])
