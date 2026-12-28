"""Check vector preset routing, planet isolation and same-save regeneration."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from check_bounds import enable_space_age, vector_version
from run_headless_tests import (SCENARIOS, parse_markers, prepare_case,
                                run_factorio, write_mod_settings)

PRESETS = ("default", "rich-resources", "rail-world", "death-world", "marathon",
           "death-world-marathon", "island", "ribbon-world", "lakes")
EXEMPT = {"island": "elevation_island", "lakes": "elevation_lakes",
          "ribbon-world": "elevation_lakes"}
PLANETS = ("vulcanus", "fulgora", "gleba", "aquilo")
CONTROL = {"spawn-preset": "tasmania", "scale": 450,
           "cut-mode": "pacific", "boundary-tile": "out-of-map"}
CHANGED = {"spawn-preset": "london", "scale": 1200,
           "cut-mode": "atlantic", "boundary-tile": "deepwater"}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def snapshot(game, cfg, mods, save, settings, version):
    write_mod_settings(mods, {"f-earth-" + k: v for k, v in settings.items()})
    output = run_factorio(game, cfg, mods, [
        "--benchmark", save, "--benchmark-ticks", 15], "reload")
    evidence = parse_markers(output, "reload")
    if evidence.pop("loaded_version") != version:
        raise RuntimeError(f"Reload did not use F-Earth {version}")
    for key, value in settings.items():
        if evidence.pop("startup_" + key) != str(value).lower():
            raise RuntimeError(f"Startup override not active: {key}")
    # Reuse only the numeric world parameters, never the M1 geography probe.
    for name, want in SCENARIOS["default_tasmania"]["expected"].items():
        if not abs(float(evidence[name]) - want) < 1e-7:
            raise RuntimeError(f"Incorrect saved {name}: {evidence[name]}")
    for key in ("resources", "old_chunks", "new_chunks", "adjacent_old_new_edges"):
        evidence[key] = int(evidence[key])
        if evidence[key] <= 0:
            raise RuntimeError(f"No coverage for {key}")
    for key in ("terrain", "resources"):
        path = save.parent / "script-output" / f"{key}.txt"
        if not path.stat().st_size:
            raise RuntimeError(f"Empty {key} snapshot")
        evidence[key + "_sha256"] = digest(path)
        path.unlink()  # A subsequent load must produce its own output.
    return evidence


def verify(root, game, package, space_age):
    expected = vector_version(package)
    case, cfg, mods = prepare_case(root, "remote", game, package, {},
                                   Path(__file__).with_name("world.lua"))
    if space_age:
        enable_space_age(mods)
    result = dict(sha256=digest(package), package=expected, seed=42, presets={})
    for preset in PRESETS:
        output = run_factorio(game, cfg, mods, [
            "--create", case / f"{preset}.zip", "--map-gen-seed", 42,
            "--preset", preset], preset)
        info = parse_markers(output, preset)
        if info["package"] != expected or (info["expansion"] != "off") != space_age:
            raise RuntimeError(f"{preset}: wrong mod set")
        if info["elevation"] != EXEMPT.get(preset, "fe_elevation_earth"):
            raise RuntimeError(f"{preset}: incorrect elevation {info['elevation']}")
        result["presets"][preset] = info["elevation"]
        result["engine"] = info["engine"]
        result["expansion"] = info["expansion"]
        if space_age and preset not in EXEMPT:
            result["other_surfaces"] = {p: info[p] for p in PLANETS}

    save = case / "default.zip"
    original = digest(save)
    control = snapshot(game, cfg, mods, save, CONTROL, expected)
    if digest(save) != original:
        raise RuntimeError("Control run modified the source save")
    changed = snapshot(game, cfg, mods, save, CHANGED, expected)
    if digest(save) != original or changed != control:
        diff = sorted(k for k in control.keys() | changed.keys()
                      if control.get(k) != changed.get(k))
        raise RuntimeError(f"Save or generated data changed: {diff}")
    result.update(control=CONTROL, changed=CHANGED, identical=True, snapshot=control)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("game", "zip", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--space-age", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="fe-world-") as tmp:
        report = verify(Path(tmp), args.game.resolve(), args.zip.resolve(), args.space_age)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
