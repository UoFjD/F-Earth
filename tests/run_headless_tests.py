#!/usr/bin/env python3
"""Headless Factorio 2.1 release regression for the F-Earth M1 zip."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PROBE_LUA = HERE / "probe.lua"
GAME_BIN = Path("bin/x64/factorio")
EDGE_SIDES = ("left", "right", "top", "bottom")
ORE_MARKERS = ("iron_ore_amount", "copper_ore_amount", "coal_amount",
               "stone_amount")

SCENARIOS = {
    "default_tasmania": {
        "overrides": {},
        "expected": {
            "fe_lon0": 147.33, "fe_lat0": -42.88, "fe_scale": 450.0,
            "fe_xmin": -79799.0, "fe_xmax": 82202.0,
            "fe_ymin": -57546.0, "fe_ymax": 7704.0,
            "fe_use_oom": 1.0, "fe_spawn_assist": 1.0,
            "fe_canals_on": 0.0, "fe_fords_on": 0.0,
            "fe_requested_scale": 450.0, "fe_oom_enabled": 1.0,
        },
    },
    "deep_ocean_deepwater": {
        "overrides": {
            "f-earth-spawn-preset": "custom",
            "f-earth-spawn-lat": -25.0,
            "f-earth-spawn-lon": -135.0,
            "f-earth-boundary-tile": "deepwater",
        },
        "expected": {
            "fe_lon0": -135.0, "fe_lat0": -25.0, "fe_scale": 450.0,
            "fe_xmin": -114750.0, "fe_xmax": 47250.0,
            "fe_ymin": -49500.0, "fe_ymax": 15750.0,
            "fe_use_oom": 0.0, "fe_spawn_assist": 1.0,
            "fe_canals_on": 0.0, "fe_fords_on": 0.0,
            "fe_requested_scale": 450.0, "fe_oom_enabled": 0.0,
        },
    },
    "london_pacific_clamp": {
        "overrides": {
            "f-earth-spawn-preset": "london",
            "f-earth-scale": 5500.0,
            "f-earth-cut-mode": "pacific",
        },
        "expected": {
            "fe_lon0": -0.45, "fe_lat0": 51.50,
            "fe_scale": 990000.0 / 330.45,
            "fe_xmin": -88530.0, "fe_xmax": 990000.0,
            "fe_ymin": -100364.0, "fe_ymax": 334045.0,
            "fe_use_oom": 1.0, "fe_spawn_assist": 1.0,
            "fe_canals_on": 0.0, "fe_fords_on": 0.0,
            "fe_requested_scale": 5500.0, "fe_oom_enabled": 1.0,
        },
    },
}


def _encode_key(key):
    raw = key.encode("utf-8")
    if len(raw) >= 255:
        raise ValueError("mod setting key too long")
    return b"\x00" + bytes([len(raw)]) + raw


def _encode_value(value):
    if isinstance(value, dict):
        out = bytearray(b"\x05\x00")
        out.extend(struct.pack("<I", len(value)))
        for key, item in value.items():
            out.extend(_encode_key(str(key)))
            out.extend(_encode_value(item))
        return bytes(out)
    if isinstance(value, bool):
        raise TypeError("boolean mod settings are not needed by this probe")
    if isinstance(value, int):
        value = float(value)
    if isinstance(value, float):
        return b"\x02\x00" + struct.pack("<d", value)
    if isinstance(value, str):
        return b"\x03\x00" + _encode_key(value)
    raise TypeError(f"unsupported mod setting value {value!r}")


def write_mod_settings(mods_dir, overrides):
    path = Path(mods_dir) / "mod-settings.dat"
    if not overrides:
        if path.exists():
            path.unlink()
        return
    startup = {key: {"value": overrides[key]} for key in sorted(overrides)}
    root = {
        "startup": startup,
        "runtime-global": {},
        "runtime-per-user": {},
    }
    header = struct.pack("<HHHHB", 2, 1, 24, 1, 0)
    path.write_bytes(header + _encode_value(root))


def run_factorio(game, config, mods, arguments, label, timeout=600):
    binary = game / GAME_BIN
    command = [
        str(binary), "-c", str(config), "--mod-directory", str(mods),
        *map(str, arguments),
    ]
    try:
        completed = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{label}: Factorio timed out after {timeout}s") from exc
    if completed.returncode != 0:
        tail = completed.stdout[-1800:]
        raise RuntimeError(
            f"{label}: Factorio exited {completed.returncode}\n{tail}")
    return completed.stdout


def parse_markers(output, label):
    markers = {}
    for line in output.splitlines():
        index = line.find("FE_PROBE ")
        if index < 0:
            continue
        item = line[index + len("FE_PROBE "):].strip()
        if "=" in item:
            key, value = item.split("=", 1)
            markers[key.strip()] = value.strip()
    if markers.get("done") != "1":
        tail = output[-1800:]
        raise RuntimeError(f"{label}: missing FE_PROBE done marker\n{tail}")
    return markers


def _close(actual, expected):
    return abs(actual - expected) <= max(1e-6, abs(expected) * 1e-9)


def validate_markers(name, markers, expected):
    required = set(expected)
    required.update({
        "missing_props", "edge_errors", "core_bad", "water_near",
        "pumped_water", "done", *ORE_MARKERS,
    })
    for side in EDGE_SIDES:
        for direction in ("in", "out"):
            for field in ("tile", "oom", "water"):
                required.add(f"edge_{side}_{direction}_{field}")
    missing = sorted(required - set(markers))
    if missing:
        raise RuntimeError(f"{name}: missing probe markers {missing}")

    if markers["missing_props"] != "0":
        raise RuntimeError(f"{name}: missing frozen properties")
    for key, want in expected.items():
        try:
            got = float(markers[key])
        except ValueError as exc:
            raise RuntimeError(
                f"{name}: non-numeric frozen prop {key}={markers[key]!r}") from exc
        if not _close(got, want):
            raise RuntimeError(
                f"{name}: frozen prop {key}: expected {want}, got {got}")

    if name == "default_tasmania" and markers.get("tasmania_strait_australia") != "LWL":
        raise RuntimeError(f"{name}: expected land, water, land across Bass Strait")
    if markers["edge_errors"] != "0":
        raise RuntimeError(f"{name}: edge check failed: {markers['edge_errors']}")
    if markers["core_bad"] != "0":
        raise RuntimeError(f"{name}: dry core has water: {markers['core_bad']}")
    water_near = int(markers["water_near"])
    if water_near < 50:
        raise RuntimeError(f"{name}: only {water_near} water tiles within 60 tiles")
    pumped_water = float(markers["pumped_water"])
    if not pumped_water > 0:
        raise RuntimeError(f"{name}: no water in offshore pump output pipe")
    ores = {}
    for marker in ORE_MARKERS:
        amount = int(float(markers[marker]))
        if amount <= 0:
            raise RuntimeError(f"{name}: missing starting resource {marker}")
        ores[marker] = amount

    use_oom = expected["fe_use_oom"] > 0.5
    outer_tiles = {}
    for side in EDGE_SIDES:
        inside_oom = markers[f"edge_{side}_in_oom"]
        if inside_oom != "0":
            raise RuntimeError(f"{name}: {side} inside edge is out-of-map")
        outside_prefix = f"edge_{side}_out_"
        tile = markers[outside_prefix + "tile"]
        oom = markers[outside_prefix + "oom"]
        water = markers[outside_prefix + "water"]
        outer_tiles[side] = tile
        if use_oom:
            if oom != "1" or tile != "out-of-map":
                raise RuntimeError(
                    f"{name}: {side} outside not out-of-map: {tile}")
        elif tile != "deepwater" or oom != "0" or water != "1":
            raise RuntimeError(
                f"{name}: {side} outside not deepwater: {tile}")
    return {
        "scale": float(markers["fe_scale"]),
        "requested_scale": float(markers["fe_requested_scale"]),
        "edge_errors": 0,
        "core_bad": 0,
        "water_near": water_near,
        "pumped_water": pumped_water,
        "ores": ores,
        "outer_tiles": outer_tiles,
    }


def prepare_case(root, name, game, zip_path, overrides, probe_script=PROBE_LUA):
    case = root / name
    mods = case / "mods"
    mods.mkdir(parents=True)
    config = case / "config.ini"
    config.write_text(
        f"[path]\nread-data={game / 'data'}\nwrite-data={case}\n",
        encoding="utf-8")
    shutil.copyfile(zip_path, mods / zip_path.name)
    probe = mods / "fe-probe_0.1.0"
    probe.mkdir()
    (probe / "info.json").write_text(json.dumps({
        "name": "fe-probe",
        "version": "0.1.0",
        "title": "F-Earth Headless Probe",
        "author": "F-Earth",
        "factorio_version": "2.1",
        "dependencies": ["base >= 2.1.24", "f-earth >= 0.1.0"],
    }, indent=2), encoding="utf-8")
    shutil.copyfile(probe_script, probe / "control.lua")
    (mods / "mod-list.json").write_text(json.dumps({"mods": [
        {"name": "base", "enabled": True},
        {"name": "f-earth", "enabled": True},
        {"name": "fe-probe", "enabled": True},
    ]}, indent=2), encoding="utf-8")
    write_mod_settings(mods, overrides)
    return case, config, mods


def run_case(root, name, game, zip_path, overrides, expected):
    case, config, mods = prepare_case(root, name, game, zip_path, overrides)
    save = case / "world.zip"
    run_factorio(game, config, mods, [
        "--create", str(save), "--map-gen-seed", "42",
    ], f"{name}:create")
    if not save.is_file() or save.stat().st_size == 0:
        raise RuntimeError(f"{name}: --create did not write {save}")

    preview = case / "preview.png"
    run_factorio(game, config, mods, [
        "--generate-map-preview", str(preview), "--map-preview-size", "512",
        "--map-gen-seed", "42",
    ], f"{name}:preview")
    if not preview.is_file() or preview.stat().st_size == 0:
        raise RuntimeError(f"{name}: missing map preview")
    if preview.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
        raise RuntimeError(f"{name}: map preview is not a PNG")

    output = run_factorio(game, config, mods, [
        "--benchmark", str(save), "--benchmark-ticks", "15",
    ], f"{name}:benchmark")
    markers = parse_markers(output, f"{name}:benchmark")
    evidence = validate_markers(name, markers, expected)
    return config, mods, save, markers, evidence


def run_suite(game, zip_path):
    binary = game / GAME_BIN
    if not binary.is_file():
        raise FileNotFoundError(f"Factorio binary not found: {binary}")
    if not zip_path.is_file():
        raise FileNotFoundError(f"mod zip not found: {zip_path}")
    report = {
        "zip": str(zip_path),
        "sha256": hashlib.sha256(zip_path.read_bytes()).hexdigest(),
        "scenarios": {},
    }
    with tempfile.TemporaryDirectory(prefix="f-earth-headless-") as work:
        root = Path(work)
        for name, scenario in SCENARIOS.items():
            config, mods, save, markers, evidence = run_case(
                root, name, game, zip_path,
                scenario["overrides"], scenario["expected"])
            if name == "default_tasmania":
                write_mod_settings(mods, {
                    "f-earth-boundary-tile": "deepwater",
                    "f-earth-spawn-preset": "london",
                    "f-earth-scale": 1200.0,
                    "f-earth-cut-mode": "atlantic",
                })
                output = run_factorio(game, config, mods, [
                    "--benchmark", str(save), "--benchmark-ticks", "15",
                ], f"{name}:reload-changed-startup")
                changed = parse_markers(
                    output, f"{name}:reload-changed-startup")
                if changed != markers:
                    keys = sorted(set(markers) | set(changed))
                    diffs = [
                        f"{key}: {markers.get(key)!r} -> {changed.get(key)!r}"
                        for key in keys if markers.get(key) != changed.get(key)
                    ]
                    raise RuntimeError(
                        f"{name}: old save changed after startup change: "
                        + "; ".join(diffs[:8]))
                evidence["reload_changed_startup_equal"] = True
            report["scenarios"][name] = evidence
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Run the F-Earth M1 headless Factorio regression tests")
    parser.add_argument("--game", required=True, type=Path,
                        help="Factorio installation directory")
    parser.add_argument("--zip", required=True, type=Path,
                        help="f-earth_0.1.0.zip to test")
    args = parser.parse_args(argv)
    try:
        report = run_suite(args.game.resolve(), args.zip.resolve())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
