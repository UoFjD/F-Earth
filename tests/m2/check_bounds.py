#!/usr/bin/env python3
"""Remote boundary regression for the shipped F-Earth vector package."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1] / "tools")]
from run_headless_tests import prepare_case, run_factorio  # noqa: E402

BOUNDS_PROBE_LUA = HERE / "bounds.lua"
BOUNDARY_MODES = ("out-of-map", "deepwater")
ALLOWED_SETTING_KEYS = frozenset({
    "f-earth-cut-mode",
    "f-earth-custom-cut-lon",
    "f-earth-spawn-preset",
    "f-earth-spawn-lat",
    "f-earth-spawn-lon",
    "f-earth-scale",
    "f-earth-lat-north",
    "f-earth-lat-south",
    "f-earth-boundary-tile",
    "f-earth-spawn-assist",
})


def _make_cases():
    definitions = (
        ("tas450", {
            "f-earth-spawn-preset": "tasmania",
            "f-earth-scale": 450.0,
            "f-earth-cut-mode": "pacific",
        }, {
            "lon0": 147.33, "lat0": -42.88, "scale": 450.0,
            "requested_scale": 450.0,
            "xmin": -79799.0, "xmax": 82202.0,
            "ymin": -57546.0, "ymax": 7704.0,
        }),
        ("tas5400", {
            "f-earth-spawn-preset": "tasmania",
            "f-earth-scale": 5400.0,
            "f-earth-cut-mode": "pacific",
        }, {
            "lon0": 147.33, "lat0": -42.88, "scale": 5400.0,
            "requested_scale": 5400.0,
            "xmin": -957582.0, "xmax": 986418.0,
            "ymin": -690552.0, "ymax": 92448.0,
        }),
        ("lon450", {
            "f-earth-spawn-preset": "london",
            "f-earth-scale": 450.0,
            "f-earth-cut-mode": "atlantic",
        }, {
            "lon0": -0.45, "lat0": 51.5, "scale": 450.0,
            "requested_scale": 450.0,
            "xmin": -80798.0, "xmax": 81203.0,
            "ymin": -15075.0, "ymax": 50175.0,
        }),
        ("pearl1000", {
            "f-earth-spawn-preset": "pearl-river",
            "f-earth-scale": 1000.0,
            "f-earth-cut-mode": "auto-symmetric",
        }, {
            "lon0": 113.26, "lat0": 23.13, "scale": 1000.0,
            "requested_scale": 1000.0,
            "xmin": -180000.0, "xmax": 180000.0,
            "ymin": -61870.0, "ymax": 83130.0,
        }),
        ("newyork", {
            "f-earth-spawn-preset": "new-york",
            "f-earth-scale": 450.0,
            "f-earth-cut-mode": "custom",
            "f-earth-custom-cut-lon": 60.0,
            "f-earth-lat-south": -90.0,
        }, {
            "lon0": -74.15, "lat0": 40.75, "scale": 450.0,
            "requested_scale": 450.0,
            "xmin": -101633.0, "xmax": 60368.0,
            "ymin": -19913.0, "ymax": 58838.0,
        }),
        ("clamp", {
            "f-earth-spawn-preset": "london",
            "f-earth-scale": 5500.0,
            "f-earth-cut-mode": "pacific",
        }, {
            "lon0": -0.45, "lat0": 51.5,
            "scale": 990000.0 / 330.45,
            "requested_scale": 5500.0,
            "xmin": -88530.0, "xmax": 990000.0,
            "ymin": -100364.0, "ymax": 334045.0,
        }),
        ("sym5500", {
            "f-earth-spawn-preset": "tasmania",
            "f-earth-scale": 5500.0,
            "f-earth-cut-mode": "auto-symmetric",
        }, {
            "lon0": 147.33, "lat0": -42.88, "scale": 5500.0,
            "requested_scale": 5500.0,
            "xmin": -990000.0, "xmax": 990000.0,
            "ymin": -703340.0, "ymax": 94160.0,
        }),
    )
    cases = []
    for name, overrides, expected in definitions:
        for mode in BOUNDARY_MODES:
            use_oom = 1.0 if mode == "out-of-map" else 0.0
            full_overrides = dict(overrides)
            full_overrides["f-earth-boundary-tile"] = mode
            full_expected = dict(expected)
            full_expected["use_oom"] = use_oom
            full_expected["oom_enabled"] = use_oom
            cases.append({
                "case": name,
                "mode": mode,
                "name": f"{name}_{mode.replace('-', '_')}",
                "overrides": full_overrides,
                "expected": full_expected,
            })
    return cases


CASES = _make_cases()
_PROP_MARKERS = (
    ("fe_lon0", "lon0"),
    ("fe_lat0", "lat0"),
    ("fe_scale", "scale"),
    ("fe_requested_scale", "requested_scale"),
    ("fe_xmin", "xmin"),
    ("fe_xmax", "xmax"),
    ("fe_ymin", "ymin"),
    ("fe_ymax", "ymax"),
    ("fe_use_oom", "use_oom"),
    ("fe_oom_enabled", "oom_enabled"),
)
_REQUIRED_MARKERS = tuple(key for key, _ in _PROP_MARKERS) + (
    "sample_xmin", "sample_xmax", "sample_ymin", "sample_ymax",
    "endpoint_count", "points", "inside_points", "outside_points",
    "inside_errors", "outside_errors", "property_errors",
    "entity_errors", "unexpected_outside_entities", "chunk_errors",
    "bounds_errors", "missing_props", "errors", "done",
)
_ERROR_MARKERS = (
    "inside_errors", "outside_errors", "property_errors",
    "entity_errors", "unexpected_outside_entities", "chunk_errors",
    "bounds_errors", "missing_props", "errors",
)


def _close(actual, expected):
    return abs(actual - expected) <= max(1e-6, abs(expected) * 1e-9)


def parse_probe_output(output, label="probe"):
    markers = {}
    for line in output.splitlines():
        index = line.find("FE_BOUNDS ")
        if index < 0:
            continue
        item = line[index + len("FE_BOUNDS "):].strip()
        if "=" in item:
            key, value = item.split("=", 1)
            markers[key.strip()] = value.strip()
    return markers


def _marker_float(markers, key, label):
    try:
        return float(markers[key])
    except (KeyError, ValueError, TypeError) as exc:
        raise RuntimeError(
            f"{label}: non-numeric or missing marker {key}") from exc


def _marker_int(markers, key, label):
    try:
        value = int(markers[key])
    except (KeyError, ValueError, TypeError) as exc:
        raise RuntimeError(
            f"{label}: non-integer or missing marker {key}") from exc
    return value


def validate_case(case, markers):
    if not isinstance(markers, dict):
        raise RuntimeError("probe markers must be a dictionary")
    label = f"{case.get('case', '?')}:{case.get('mode', '?')}"
    missing = [key for key in _REQUIRED_MARKERS if key not in markers]
    if missing:
        raise RuntimeError(f"{label}: missing probe evidence {missing}")
    if markers.get("done") != "1":
        raise RuntimeError(f"{label}: incomplete probe (missing done=1)")
    for key in _ERROR_MARKERS:
        value = _marker_int(markers, key, label)
        if value != 0:
            detail = markers.get("first_error", "")
            suffix = f" ({detail})" if detail else ""
            raise RuntimeError(
                f"{label}: probe reported {key}={value}{suffix}")
    points = _marker_int(markers, "points", label)
    if points != 200:
        raise RuntimeError(f"{label}: expected 200 points, got {points}")
    inside_points = _marker_int(markers, "inside_points", label)
    outside_points = _marker_int(markers, "outside_points", label)
    if inside_points + outside_points != points:
        raise RuntimeError(
            f"{label}: incomplete point classification "
            f"{inside_points}+{outside_points}!={points}")
    if _marker_int(markers, "endpoint_count", label) != 8:
        raise RuntimeError(f"{label}: expected 8 boundary endpoints")

    expected = case["expected"]
    expected_bounds = {
        "sample_xmin": int(round(expected["xmin"])),
        "sample_xmax": int(round(expected["xmax"])),
        "sample_ymin": int(round(expected["ymin"])),
        "sample_ymax": int(round(expected["ymax"])),
    }
    for key, want in expected_bounds.items():
        got = _marker_int(markers, key, label)
        if got != want:
            raise RuntimeError(
                f"{label}: wrong bounds {key}: expected {want}, got {got}")
    observed = {}
    for marker, field in _PROP_MARKERS:
        got = _marker_float(markers, marker, label)
        want = float(expected[field])
        if not _close(got, want):
            raise RuntimeError(
                f"{label}: saved property {marker}: expected {want}, got {got}")
        observed[marker] = got
    use_oom = observed["fe_use_oom"]
    oom_enabled = observed["fe_oom_enabled"]
    want_oom = 1.0 if case["mode"] == "out-of-map" else 0.0
    if not (_close(use_oom, want_oom) and _close(oom_enabled, want_oom)):
        raise RuntimeError(
            f"{label}: boundary mode mismatch: fe_use_oom={use_oom}, "
            f"fe_oom_enabled={oom_enabled}, expected {want_oom}")
    observed_bounds = {
        key: _marker_int(markers, key, label)
        for key in ("sample_xmin", "sample_xmax",
                    "sample_ymin", "sample_ymax")
    }
    observed_counts = {
        key: _marker_int(markers, key, label)
        for key in ("points", "inside_points", "outside_points",
                    "inside_errors", "outside_errors", "property_errors",
                    "entity_errors", "unexpected_outside_entities",
                    "chunk_errors", "bounds_errors", "missing_props",
                    "errors")
    }
    return {
        "case": case["case"],
        "mode": case["mode"],
        "overrides": dict(case["overrides"]),
        "observed": {
            "properties": observed,
            "bounds": observed_bounds,
            "counts": observed_counts,
            "entity_examples": markers.get("entity_examples", ""),
        },
    }


def _run_boundary_case(root, case, game, zip_path):
    directory, config, mods = prepare_case(
        root, case["name"], game, zip_path, case["overrides"],
        BOUNDS_PROBE_LUA)
    save = directory / "world.zip"
    run_factorio(game, config, mods, [
        "--create", str(save), "--map-gen-seed", "42",
    ], f"{case['name']}:create")
    if not save.is_file() or save.stat().st_size == 0:
        raise RuntimeError(f"{case['name']}: --create did not write {save}")
    output = run_factorio(game, config, mods, [
        "--benchmark", str(save), "--benchmark-ticks", "15",
    ], f"{case['name']}:benchmark")
    markers = parse_probe_output(output, case["name"])
    return validate_case(case, markers)


def _sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _engine_version(game):
    binary = Path(game) / "bin/x64/factorio"
    try:
        completed = subprocess.run(
            [str(binary), "--version"], stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, errors="replace",
            timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"Factorio\s+(\d+\.\d+\.\d+)", completed.stdout)
    return match.group(1) if match else None


def run_suite(game, zip_path, cases=None):
    game = Path(game).resolve()
    zip_path = Path(zip_path).resolve()
    binary = game / "bin/x64/factorio"
    if not binary.is_file():
        raise FileNotFoundError(f"Factorio binary not found: {binary}")
    if not zip_path.is_file():
        raise FileNotFoundError(f"mod zip not found: {zip_path}")
    case_list = list(CASES if cases is None else cases)
    results = {}
    with tempfile.TemporaryDirectory(prefix="f-earth-bounds-") as work:
        root = Path(work)
        for case in case_list:
            evidence = _run_boundary_case(
                root, case, game, zip_path)
            results[f"{case['case']}:{case['mode']}"] = evidence
    return {
        "zip": str(zip_path),
        "sha256": _sha256_file(zip_path),
        "engine_version": _engine_version(game),
        "cases": results,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", required=True, type=Path, metavar="DIR",
                        help="Factorio installation directory")
    parser.add_argument("--zip", required=True, type=Path, metavar="FILE",
                        help="f-earth_0.2.1.zip vector package to test")
    parser.add_argument("--output", required=True, type=Path, metavar="JSON",
                        help="write JSON boundary report to this path")
    args = parser.parse_args(argv)
    try:
        report = run_suite(args.game, args.zip)
        args.output.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
