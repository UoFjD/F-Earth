"""Check vector preset routing, planet isolation and same-save regeneration."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from check_bounds import enable_space_age, is_native_atlas, vector_version
from run_headless_tests import (SCENARIOS, parse_markers, prepare_case,
                                run_factorio, write_mod_settings)

PRESETS = ("default", "rich-resources", "rail-world", "death-world", "marathon",
           "death-world-marathon", "island", "ribbon-world", "lakes")
ATLAS_PRESETS = ("f-earth-pacific", "f-earth-atlantic")
EXEMPT = {"island": "elevation_island", "lakes": "elevation_lakes",
          "ribbon-world": "elevation_lakes"}
PLANETS = ("vulcanus", "fulgora", "gleba", "aquilo")
CONTROL = {"spawn-preset": "tasmania", "scale": 450,
           "cut-mode": "pacific", "boundary-tile": "out-of-map"}
CHANGED = {"spawn-preset": "london", "scale": 1200,
           "cut-mode": "atlantic", "boundary-tile": "deepwater"}
NATIVE_TOL = 2e-5
NATIVE_FIELDS = ("fe_01_layout", "fe_scale", "fe_lon0", "fe_lat0",
                 "fe_xmin", "fe_xmax", "fe_ymin", "fe_ymax")
NATIVE_DEFAULT = {"fe_01_layout": 0.0, "fe_scale": 450.0,
                  "fe_lon0": 147.33, "fe_lat0": -42.88,
                  "fe_xmin": -79799.0, "fe_xmax": 82202.0,
                  "fe_ymin": -57546.0, "fe_ymax": 7704.0}
NATIVE_ATLANTIC = dict(NATIVE_DEFAULT, fe_01_layout=1.0,
                       fe_xmin=-147299.0, fe_xmax=14702.0)
CUSTOM_SETTINGS = {
    "property_expression_names": {
        "fe_01_layout": "fe_atlantic",
        "fe_02_scale": "fe_scale_270",
        "fe_03_region": "fe_region_east_asia",
        "fe_05_east_asia": "fe_start_osaka",
    }
}
OSAKA = {"fe_01_layout": 1.0, "fe_scale": 270.0,
         "fe_lon0": 135.58, "fe_lat0": 34.7}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def other_planets(folder):
    hashes = {}
    for planet in PLANETS:
        path = folder / "script-output" / f"{planet}.txt"
        hashes[planet] = digest(path)
        path.unlink()
    return hashes


def check_native_fields(info, expected, label):
    for name, want in expected.items():
        if name not in info:
            raise RuntimeError(f"{label}: missing world field {name}")
        try:
            got = float(info[name])
        except (TypeError, ValueError) as exc:
            raise RuntimeError(f"{label}: non-numeric {name}") from exc
        if not abs(got - want) <= NATIVE_TOL:
            raise RuntimeError(f"{label}: incorrect {name}: {got} != {want}")


def snapshot(game, cfg, mods, save, settings, version, expected_fields=None):
    if is_native_atlas(version):
        expected_fields = expected_fields or NATIVE_DEFAULT
    else:
        write_mod_settings(mods, {"f-earth-" + k: v for k, v in settings.items()})
    output = run_factorio(game, cfg, mods, [
        "--benchmark", save, "--benchmark-ticks", 15], "reload")
    evidence = parse_markers(output, "reload")
    if evidence.pop("loaded_version") != version:
        raise RuntimeError(f"Reload did not use F-Earth {version}")
    if is_native_atlas(version):
        check_native_fields(evidence, expected_fields, "reload")
    else:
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
    expression_atlas = is_native_atlas(expected)
    case, cfg, mods = prepare_case(root, "remote", game, package, {},
                                   Path(__file__).with_name("world.lua"))
    if space_age:
        enable_space_age(mods)
    result = dict(sha256=digest(package), package=expected, seed=42, presets={})
    options = mods / "fe-probe_0.1.0/world_options.lua"
    options.write_text("return {strip=false}")

    def compare_planets(label, args):
        # Changing Nauvis also changes which chunks were generated before the
        # other planets. Control for that by varying only the inherited names.
        actual = other_planets(case)
        options.write_text("return {strip=true}")
        try:
            run_factorio(game, cfg, mods, ["--create", case / "variant.zip",
                                          "--map-gen-seed", 42, *args], label)
        finally:
            options.write_text("return {strip=false}")
        control = other_planets(case)
        for planet in PLANETS:
            if actual[planet] != control[planet]:
                raise RuntimeError(f"{label}: native choices affected {planet}")
        result.setdefault("other_planet_sha256", {})[label] = actual
    presets = PRESETS + ATLAS_PRESETS if expression_atlas else PRESETS
    for preset in presets:
        output = run_factorio(game, cfg, mods, [
            "--create", case / f"{preset}.zip", "--map-gen-seed", 42,
            "--preset", preset], preset)
        info = parse_markers(output, preset)
        if info["package"] != expected or (info["expansion"] != "off") != space_age:
            raise RuntimeError(f"{preset}: wrong mod set")
        if info["elevation"] != EXEMPT.get(preset, "fe_elevation_earth"):
            raise RuntimeError(f"{preset}: incorrect elevation {info['elevation']}")
        if expression_atlas:
            expected_fields = (NATIVE_ATLANTIC if preset == "f-earth-atlantic"
                               else NATIVE_DEFAULT)
            check_native_fields(info, expected_fields, preset)
            result.setdefault("native", {})[preset] = {
                name: float(info[name]) for name in NATIVE_FIELDS}
        result["presets"][preset] = info["elevation"]
        result["engine"] = info["engine"]
        result["expansion"] = info["expansion"]
        if space_age and preset not in EXEMPT:
            result["other_surfaces"] = {p: info[p] for p in PLANETS}
            if expression_atlas and preset in ATLAS_PRESETS:
                compare_planets(preset, ["--preset", preset])

    save = case / "default.zip"
    original = digest(save)
    if expression_atlas:
        control = snapshot(game, cfg, mods, save, None, expected)
        if digest(save) != original:
            raise RuntimeError("Control reload modified the source save")
        gen = case / "osaka-map-gen.json"
        gen.write_text(json.dumps(CUSTOM_SETTINGS))
        output = run_factorio(game, cfg, mods, [
            "--create", case / "f-earth-osaka.zip", "--map-gen-seed", 42,
            "--map-gen-settings", gen], "osaka")
        info = parse_markers(output, "osaka")
        if info.get("package") != expected or (info.get("expansion") != "off") != space_age:
            raise RuntimeError("osaka: wrong mod set")
        check_native_fields(info, OSAKA, "osaka")
        if space_age:
            compare_planets("osaka", ["--map-gen-settings", gen])
        if digest(save) != original:
            raise RuntimeError("Custom map creation modified the source save")
        again = snapshot(game, cfg, mods, save, None, expected)
        if digest(save) != original or again != control:
            diff = sorted(k for k in control.keys() | again.keys()
                          if control.get(k) != again.get(k))
            raise RuntimeError(f"Save or generated data changed: {diff}")
        result.update(
            control={"fe_01_layout": 0.0, "fe_scale": 450.0,
                     "fe_lon0": 147.33, "fe_lat0": -42.88},
            changed={"fe_01_layout": 1.0, "fe_scale": 270.0,
                     "fe_lon0": 135.58, "fe_lat0": 34.7},
            custom={"settings": CUSTOM_SETTINGS["property_expression_names"],
                    "values": {name: float(info[name]) for name in NATIVE_FIELDS}},
            identical=True, snapshot=control)
    else:
        control = snapshot(game, cfg, mods, save, CONTROL, expected)
        if digest(save) != original:
            raise RuntimeError("Control run modified the source save")
        changed = snapshot(game, cfg, mods, save, CHANGED, expected)
        if digest(save) != original or changed != control:
            diff = sorted(k for k in control.keys() | changed.keys()
                          if control.get(k) != changed.get(k))
            raise RuntimeError(f"Save or generated data changed: {diff}")
        result.update(control=CONTROL, changed=CHANGED, identical=True,
                      snapshot=control)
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
