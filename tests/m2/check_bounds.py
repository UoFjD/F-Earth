#!/usr/bin/env python3
"""Remote boundary regression for the shipped F-Earth vector package."""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1] / "tools")]
from run_headless_tests import (  # noqa: E402
    parse_markers, prepare_case, run_factorio)

BOUNDS_PROBE_LUA = HERE / "bounds.lua"
ATLAS_VERSION = json.loads(
    (HERE.parents[1] / "atlas" / "info.json").read_text(encoding="utf-8")
)["version"]
_ATLAS_MAJOR, _ATLAS_MINOR, _ATLAS_PATCH = map(int, ATLAS_VERSION.split("."))
FULL_ATLAS_VERSIONS = tuple(
    f"{_ATLAS_MAJOR}.{_ATLAS_MINOR}.{patch}"
    for patch in range(3, _ATLAS_PATCH + 1)
)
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


def native_cases():
    """Independent edge fixtures, including Fiji's safety margin and both clip directions."""
    # Site, layout, requested scale, effective scale, half-open box.
    rows = [
        ("tasmania", "pacific", 450, 450, (-79799, 82202, -57546, 7704)),
        ("tasmania", "atlantic", 450, 450, (-147299, 14702, -57546, 7704)),
        ("fiji", "atlantic", 30, 30, (-10608, 192, -3085, 1266)),
        ("lena_delta", "pacific", 30, 30, (-4693, 6108, -382, 3969)),
        ("tasmania", "pacific", 90, 90, (-15960, 16441, -11510, 1541)),
        ("amazon_river", "pacific", 150, 150, (-49503, 4497, -13167, 8583)),
        ("osaka", "atlantic", 270, 270, (-85207, 11994, -13581, 25569)),
        ("london", "atlantic", 450, 450, (-80798, 81203, -15075, 50175)),
        ("tasmania", "pacific", 600, 600, (-106398, 109602, -76728, 10272)),
        ("tasmania", "pacific", 900, 900, (-159597, 164403, -115092, 15408)),
        ("tasmania", "pacific", 1800, 1800, (-319194, 328806, -230184, 30816)),
        ("sao_paulo", "pacific", 2700, 2700, (-927045, 44955, -293085, 98415)),
        ("london", "pacific", 5500, 990000 / 330.45, (-88530, 990000, -100364, 334045)),
        ("tasmania", "pacific", 5500, 990000 / 182.67, (-961060, 990000, -693060, 92784)),
    ]
    catalog = json.loads((HERE.parents[1] / "atlas/starts.json").read_text())
    sites = {s["id"]: (i, r["id"], s) for i, r in enumerate(catalog["regions"], 4)
             for s in r["sites"]}
    for name, layout, requested, actual, box in rows:
        i, region, site = sites[name]
        choices = {"fe_01_layout": f"fe_{layout}", "fe_02_scale": f"fe_scale_{requested}",
                   "fe_03_region": f"fe_region_{region}", f"fe_{i:02d}_{region}": f"fe_start_{name}"}
        key = f"{name}-{layout}-{requested}"
        values = (site["lon"], site["lat"], actual, requested, *box)
        yield dict(name=key, case=key, mode="out-of-map", options=choices, overrides={},
                   expected=dict(zip(_EXPECTED_FIELDS, values, strict=True), oom_enabled=1))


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


def is_native_atlas(version):
    return isinstance(version, str) and re.fullmatch(r"0\.4\.[0-9]+", version) is not None


def vector_version(package):
    """Require an actual supported vector archive and check its loaded version too."""
    package = Path(package)
    with ZipFile(package) as archive:
        meta = json.loads(archive.read(f"{package.stem}/info.json"))
    version = meta.get("version")
    if (meta.get("name") != "f-earth"
            or (version not in ("0.2.1", "0.2.2", "0.2.3", "0.3.1") and not is_native_atlas(version))
            or package.stem != f"f-earth_{version}"):
        raise ValueError(f"Expected a supported vector or Atlas archive, got {package.name}")
    return version


def validate_case(case, markers, *, space_age=False, expected_version="0.2.1"):
    if not isinstance(markers, dict):
        raise RuntimeError("probe markers must be a dictionary")
    label = f"{case['case']}:{case['mode']}"
    native = "options" in case
    retired = {"fe_spawn_assist", "fe_use_oom"} if native else set()
    missing = [key for key in _REQUIRED if key not in markers and key not in retired]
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
        if marker in retired:
            continue
        got = _number(markers, marker, label)
        want = float(expected[field])
        # Calculated noise constants are float32. Tile boundaries above stay exact.
        close = math.isclose(got, want, abs_tol=2e-5, rel_tol=2e-7) if native else _close(got, want)
        if not close:
            raise RuntimeError(
                f"{label}: saved property {marker}: {got} != {want}")
        properties[marker] = got
    return {
        "case": case["case"],
        "mode": case["mode"],
        "settings": dict(case.get("options", case["overrides"])),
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
    args = []
    if "options" in case:
        options = directory / "native.json"
        options.write_text(json.dumps({"property_expression_names":case["options"]}))
        args = ["--map-gen-settings", options]
    run_factorio(game, config, mods, [
        "--create", str(save), "--map-gen-seed", "42", *args,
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
    expected_version = vector_version(zip_path)
    if cases is None:
        cases = native_cases() if is_native_atlas(expected_version) else CASES
    case_list = list(cases)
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
