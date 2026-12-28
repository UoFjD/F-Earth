#!/usr/bin/env python3
"""Remote boundary regression for the shipped F-Earth vector package."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1] / "tools")]
from run_headless_tests import (  # noqa: E402
    parse_markers, prepare_case, run_factorio)

BOUNDS_PROBE_LUA = HERE / "bounds.lua"
ATLAS_VERSIONS = ("0.3.0", "0.3.1")
ATLAS_FLAGS = {"rivers": "fe_rivers_on", "canals": "fe_canals_on",
               "river-fords": "fe_fords_on", "climate": "fe_climate_on",
               "mountains": "fe_ridges_on", "resources": "fe_ores_on"}
BOUNDARY_MODES = ("out-of-map", "deepwater")
ALLOWED_SETTING_KEYS = frozenset({
    "f-earth-cut-mode", "f-earth-custom-cut-lon", "f-earth-spawn-preset",
    "f-earth-spawn-lat", "f-earth-spawn-lon", "f-earth-scale",
    "f-earth-lat-north", "f-earth-lat-south", "f-earth-boundary-tile",
    "f-earth-spawn-assist",
})

# name, preset, scale, cut mode, extra overrides, expected fixture tuple
_CASE_TABLE = (
    ("tas450", "tasmania", 450.0, "pacific", {},
     (147.33, -42.88, 450.0, 450.0, -79799.0, 82202.0, -57546.0, 7704.0)),
    ("tas5400", "tasmania", 5400.0, "pacific", {},
     (147.33, -42.88, 5400.0, 5400.0, -957582.0, 986418.0, -690552.0, 92448.0)),
    ("lon450", "london", 450.0, "atlantic", {},
     (-0.45, 51.5, 450.0, 450.0, -80798.0, 81203.0, -15075.0, 50175.0)),
    ("pearl1000", "pearl-river", 1000.0, "auto-symmetric", {},
     (113.26, 23.13, 1000.0, 1000.0, -180000.0, 180000.0, -61870.0, 83130.0)),
    ("newyork", "new-york", 450.0, "custom",
     {"custom-cut-lon": 60.0, "lat-south": -90.0},
     (-74.15, 40.75, 450.0, 450.0, -101633.0, 60368.0, -19913.0, 58838.0)),
    ("clamp", "london", 5500.0, "pacific", {},
     (-0.45, 51.5, 990000.0 / 330.45, 5500.0,
      -88530.0, 990000.0, -100364.0, 334045.0)),
    # Directly on the cut. North needs the safety margin, south disables it.
    ("polar-north", "custom", 30.0, "pacific",
     {"spawn-lat": 85.0, "spawn-lon": -30.0, "spawn-assist": True},
     (-30.0, 85.0, 38.4, 30.0, -192, 13632, -192, 5568)),
    ("polar-south", "custom", 30.0, "pacific",
     {"spawn-lat": -85.0, "spawn-lon": -30.0, "spawn-assist": False},
     (-30.0, -85.0, 30.0, 30.0, -15, 10785, -5100, 30)),
    ("sym5500", "tasmania", 5500.0, "auto-symmetric", {},
     (147.33, -42.88, 5500.0, 5500.0, -990000.0, 990000.0, -703340.0, 94160.0)),
)
_EXPECTED_FIELDS = (
    "lon0", "lat0", "scale", "requested_scale",
    "xmin", "xmax", "ymin", "ymax",
)


def _make_cases():
    cases = []
    for name, preset, scale, cut, extra, values in _CASE_TABLE:
        base = {
            "f-earth-spawn-preset": preset,
            "f-earth-scale": scale,
            "f-earth-cut-mode": cut,
        }
        for key, value in extra.items():
            base["f-earth-" + key] = value
        expected = dict(zip(_EXPECTED_FIELDS, values, strict=True))
        expected["spawn_assist"] = int(extra.get("spawn-assist", True))
        for mode in BOUNDARY_MODES:
            overrides = dict(base)
            overrides["f-earth-boundary-tile"] = mode
            full = dict(expected)
            flag = 1.0 if mode == "out-of-map" else 0.0
            full["use_oom"] = full["oom_enabled"] = flag
            cases.append({
                "case": name, "mode": mode, "name": f"{name}_{mode.replace('-', '_')}",
                "overrides": overrides, "expected": full,
            })
    return cases


CASES = _make_cases()
_PROP_MARKERS = (
    ("fe_lon0", "lon0"), ("fe_lat0", "lat0"), ("fe_scale", "scale"),
    ("fe_requested_scale", "requested_scale"), ("fe_xmin", "xmin"),
    ("fe_xmax", "xmax"), ("fe_ymin", "ymin"), ("fe_ymax", "ymax"),
    ("fe_spawn_assist", "spawn_assist"),
    ("fe_use_oom", "use_oom"), ("fe_oom_enabled", "oom_enabled"),
)
_REQUIRED = tuple(key for key, _ in _PROP_MARKERS) + (
    "sample_xmin", "sample_xmax", "sample_ymin", "sample_ymax",
    "points", "inside", "outside", "errors", "error_context",
    "engine_version", "fearth_version", "space_age", "done",
)


def _close(actual, expected):
    return abs(actual - expected) <= max(1e-6, abs(expected) * 1e-9)


def parse_probe_output(output, label="probe"):
    return parse_markers(output, label)


def _number(markers, key, label):
    try:
        return float(markers[key])
    except (KeyError, ValueError, TypeError) as exc:
        raise RuntimeError(f"{label}: bad/missing marker {key}") from exc


def _integer(markers, key, label):
    try:
        return int(markers[key])
    except (KeyError, ValueError, TypeError) as exc:
        raise RuntimeError(f"{label}: bad/missing integer marker {key}") from exc


def vector_version(package):
    """Require an actual supported vector archive and check its loaded version too."""
    with ZipFile(package) as archive:
        meta = json.loads(archive.read(f"{package.stem}/info.json"))
    version = meta["version"]
    if (meta["name"] != "f-earth" or version not in ("0.2.1", "0.2.2", "0.2.3", *ATLAS_VERSIONS)
            or package.stem != f"f-earth_{version}"):
        raise ValueError(f"Expected a supported vector or Atlas archive, got {package.name}")
    return version


def validate_case(case, markers, *, space_age=False, expected_version="0.2.1"):
    if not isinstance(markers, dict):
        raise RuntimeError("probe markers must be a dictionary")
    label = f"{case['case']}:{case['mode']}"
    missing = [key for key in _REQUIRED if key not in markers]
    if missing:
        raise RuntimeError(f"{label}: missing probe evidence {missing}")
    if markers.get("done") != "1":
        raise RuntimeError(f"{label}: incomplete probe")
    errors = _integer(markers, "errors", label)
    if errors:
        raise RuntimeError(
            f"{label}: probe errors={errors} ({markers.get('error_context', '')})")
    points = _integer(markers, "points", label)
    inside = _integer(markers, "inside", label)
    outside = _integer(markers, "outside", label)
    if points != 200 or inside != 96 or outside != 104:
        raise RuntimeError(
            f"{label}: expected exact 96 inside + 104 outside = 200 points, "
            f"got {inside} inside + {outside} outside = {points} points")
    if not markers["engine_version"]:
        raise RuntimeError(f"{label}: missing engine version")
    if markers["fearth_version"] != expected_version:
        raise RuntimeError(
            f"{label}: f-earth version {markers['fearth_version']!r} != {expected_version!r}")
    observed_space_age = _integer(markers, "space_age", label)
    wanted_space_age = 1 if space_age else 0
    if observed_space_age != wanted_space_age:
        raise RuntimeError(
            f"{label}: space-age marker {observed_space_age} != {wanted_space_age}")
    expected = case["expected"]
    expected_bounds = {
        "sample_xmin": int(round(expected["xmin"])),
        "sample_xmax": int(round(expected["xmax"])),
        "sample_ymin": int(round(expected["ymin"])),
        "sample_ymax": int(round(expected["ymax"])),
    }
    observed_bounds = {}
    for key, want in expected_bounds.items():
        got = _integer(markers, key, label)
        if got != want:
            raise RuntimeError(f"{label}: wrong bounds {key}: {got} != {want}")
        observed_bounds[key] = got
    properties = {}
    for marker, field in _PROP_MARKERS:
        got = _number(markers, marker, label)
        want = float(expected[field])
        if not _close(got, want):
            raise RuntimeError(
                f"{label}: saved property {marker}: {got} != {want}")
        properties[marker] = got
    return {
        "case": case["case"],
        "mode": case["mode"],
        "settings": dict(case["overrides"]),
        "observed": {
            "properties": properties,
            "bounds": observed_bounds,
            "counts": {"points": points, "inside": inside, "outside": outside},
            "engine_version": markers["engine_version"],
            "fearth_version": markers["fearth_version"],
            "space_age": bool(observed_space_age),
        },
    }


def enable_space_age(mods):
    path = Path(mods) / "mod-list.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    entries = document.setdefault("mods", [])
    existing = {entry["name"]: entry for entry in entries}
    for name in ("quality", "elevated-rails", "space-age"):
        if name in existing:
            existing[name]["enabled"] = True
        else:
            entries.append({"name": name, "enabled": True})
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")


def _run_case(root, case, game, zip_path, space_age, expected_version):
    directory, config, mods = prepare_case(
        root, case["name"], game, zip_path, case["overrides"], BOUNDS_PROBE_LUA)
    if space_age:
        enable_space_age(mods)
    save = directory / "world.zip"
    run_factorio(game, config, mods, [
        "--create", str(save), "--map-gen-seed", "42",
    ], f"{case['name']}:create")
    if not save.is_file() or save.stat().st_size == 0:
        raise RuntimeError(f"{case['name']}: create wrote no save")
    output = run_factorio(game, config, mods, [
        "--benchmark", str(save), "--benchmark-ticks", "15",
    ], f"{case['name']}:benchmark")
    return validate_case(
        case, parse_probe_output(output, case["name"]), space_age=space_age,
        expected_version=expected_version)


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run_suite(game, zip_path, cases=None, *, space_age=False):
    game, zip_path = Path(game).resolve(), Path(zip_path).resolve()
    if not (game / "bin/x64/factorio").is_file():
        raise FileNotFoundError("Factorio binary not found")
    if not zip_path.is_file():
        raise FileNotFoundError(f"mod zip not found: {zip_path}")
    case_list = list(CASES if cases is None else cases)
    expected_version = vector_version(zip_path)
    results, engine_version = {}, None
    with tempfile.TemporaryDirectory(prefix="f-earth-bounds-") as work:
        for case in case_list:
            evidence = _run_case(Path(work), case, game, zip_path, space_age, expected_version)
            results[f"{case['case']}:{case['mode']}"] = evidence
            engine_version = evidence["observed"]["engine_version"]
    return {
        "zip": zip_path.name,
        "sha256": _sha256(zip_path),
        "engine_version": engine_version,
        "space_age": bool(space_age),
        "cases": results,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", required=True, type=Path, metavar="DIR")
    parser.add_argument("--zip", required=True, type=Path, metavar="FILE")
    parser.add_argument("--output", required=True, type=Path, metavar="JSON")
    parser.add_argument(
        "--space-age", action="store_true", dest="space_age",
        help="enable quality, elevated-rails, and space-age in temporary mod-list")
    args = parser.parse_args(argv)
    try:
        report = run_suite(args.game, args.zip, space_age=args.space_age)
        args.output.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
