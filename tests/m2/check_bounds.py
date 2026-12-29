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
_FAMILY, _PATCH = ATLAS_VERSION.rsplit(".", 1)
FULL_ATLAS_VERSIONS = (
    *(f"0.4.{patch}" for patch in range(3, 10)),
    *(f"{_FAMILY}.{patch}" for patch in range(int(_PATCH) + 1)),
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
    ("tas128", "tasmania", 128.0, "pacific", {},
     (147.33, -42.88, 128.0, 128.0, -22699.0, 23382.0, -16369.0, 2192.0)),
    ("tas256", "tasmania", 256.0, "pacific", {},
     (147.33, -42.88, 256.0, 256.0, -45397.0, 46764.0, -32738.0, 4383.0)),
    ("lon45", "london", 45.0, "atlantic", {},
     (-0.45, 51.5, 45.0, 45.0, -8080.0, 8121.0, -1508.0, 5018.0)),
    ("pearl181", "pearl-river", 181.0, "auto-symmetric", {},
     (113.26, 23.13, 181.0, 181.0, -32580.0, 32580.0, -11199.0, 15047.0)),
    ("newyork64", "new-york", 64.0, "custom",
     {"custom-cut-lon": 60.0, "lat-south": -90.0},
     (-74.15, 40.75, 64.0, 64.0, -14455.0, 8586.0, -2832.0, 8368.0)),
    ("sao91", "sao-paulo", 91.0, "pacific", {},
     (-46.65, -23.55, 91.0, 91.0, -31245.0, 1516.0, -9879.0, 3317.0)),
    # Directly on the cut. Both polar fixtures keep the 192-tile clearance.
    ("polar-north", "custom", 32.0, "pacific",
     {"spawn-lat": 85.0, "spawn-lon": -30.0, "spawn-assist": True},
     (-30.0, 85.0, 38.4, 32.0, -192.0, 13632.0, -192.0, 5568.0)),
    ("polar-south", "custom", 32.0, "pacific",
     {"spawn-lat": -85.0, "spawn-lon": -30.0, "spawn-assist": True},
     (-30.0, -85.0, 38.4, 32.0, -192.0, 13632.0, -6528.0, 192.0)),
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
        ("tasmania", "pacific", 32, 32, (-5675, 5846, -4093, 548)),
        ("tasmania", "pacific", 128, 128, (-22699, 23382, -16369, 2192)),
        ("tasmania", "atlantic", 128, 128, (-41899, 4182, -16369, 2192)),
        ("fiji", "atlantic", 32, 32, (-11328, 192, -3290, 1351)),
        ("lena_delta", "pacific", 32, 32, (-5006, 6515, -407, 4234)),
        ("tasmania", "pacific", 45, 45, (-7980, 8221, -5755, 771)),
        ("tasmania", "pacific", 64, 64, (-11350, 11691, -8185, 1096)),
        ("tasmania", "pacific", 91, 91, (-16138, 16623, -11638, 1558)),
        ("amazon_river", "pacific", 128, 128, (-42243, 3838, -11236, 7325)),
        ("osaka", "atlantic", 181, 181, (-57120, 8041, -9105, 17141)),
        ("london", "atlantic", 256, 256, (-45965, 46196, -8576, 28544)),
        ("sao_paulo", "pacific", 256, 256, (-87898, 4263, -27789, 9332)),
        ("tasmania", "pacific", 181, 181, (-32097, 33064, -23147, 3099)),
        ("london", "pacific", 256, 256, (-7565, 84596, -8576, 28544)),
        ("tasmania", "pacific", 256, 256, (-45397, 46764, -32738, 4383)),
    ]
    catalog = json.loads((HERE.parents[1] / "atlas/starts.json").read_text())
    sites = {s["id"]: (i, r["id"], s) for i, r in enumerate(catalog["regions"], 4)
             for s in r["sites"]}
    for name, layout, requested, actual, box in rows:
        i, region, site = sites[name]
        choices = {"elevation": "fe_elevation_earth",
                   "fe_01_layout": f"fe_{layout}", "fe_02_scale": f"fe_scale_{requested}",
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
    return isinstance(version, str) and re.fullmatch(r"0\.[45]\.[0-9]+", version) is not None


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
    if native and _integer(markers, "fe_atlas_active", label) != 1:
        raise RuntimeError(f"{label}: evaluated fe_atlas_active is not 1")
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
