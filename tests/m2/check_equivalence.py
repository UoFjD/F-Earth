#!/usr/bin/env python3
"""Compare two vector F-Earth ZIPs on native tile fields at fixed samples."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import tempfile
from zipfile import ZipFile

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from check_bounds import native_cases
from check_warp import positions as warp_positions  # noqa: E402
from run_headless_tests import prepare_case, run_factorio  # noqa: E402

PROBE_LUA = HERE / "equivalence.lua"
FIELDS = ("fe_earth_fine", "elevation", "fe_earth_coarse")
PARAM_KEYS = (
    "fe_lon0", "fe_lat0", "fe_scale", "fe_requested_scale",
    "fe_xmin", "fe_xmax", "fe_ymin", "fe_ymax",
    "fe_use_oom", "fe_oom_enabled", "fe_spawn_assist",
)
MIN_SAMPLES, LON0, LAT0 = 8000, 147.33, -42.88
LEGACY_VERSIONS = ("0.2.1", "0.2.2", "0.2.3", "0.3.1")
NATIVE_VERSION = re.compile(r"0\.4\.\d+\Z")
NATIVE_PARAM_KEYS = tuple(
    key for key in PARAM_KEYS if key not in ("fe_use_oom", "fe_spawn_assist"))
BOUND_KEYS = ("fe_xmin", "fe_xmax", "fe_ymin", "fe_ymax")
NATIVE_FIXTURES = {
    row["expected"]["requested_scale"]: row["expected"]
    for row in native_cases() if row["name"].startswith("tasmania-pacific-")
}


def package_version(package):
    package = Path(package)
    with ZipFile(package) as archive:
        meta = json.loads(archive.read(f"{package.stem}/info.json"))
    version = meta.get("version")
    if (meta.get("name") != "f-earth" or not isinstance(version, str)
            or package.stem != f"f-earth_{version}"
            or (version not in LEGACY_VERSIONS
                and NATIVE_VERSION.fullmatch(version) is None)):
        raise ValueError(f"Expected a supported F-Earth archive, got {package.name}")
    return version


def is_native_atlas(version):
    return NATIVE_VERSION.fullmatch(version) is not None


def _params(seed, scale, xmin, xmax, ymin, ymax):
    return {
        "seed": seed, "fe_lon0": LON0, "fe_lat0": LAT0,
        "fe_scale": scale, "fe_requested_scale": scale,
        "fe_xmin": xmin, "fe_xmax": xmax, "fe_ymin": ymin, "fe_ymax": ymax,
        "fe_use_oom": 1.0, "fe_oom_enabled": 1.0,
        "fe_spawn_assist": 1.0,
    }


def _native_params(requested, scale, xmin, xmax, ymin, ymax):
    return {
        "seed": 42,
        "fe_lon0": LON0, "fe_lat0": LAT0,
        "fe_scale": float(scale), "fe_requested_scale": float(requested),
        "fe_xmin": float(xmin), "fe_xmax": float(xmax),
        "fe_ymin": float(ymin), "fe_ymax": float(ymax),
        "fe_oom_enabled": 1.0,
    }


def _native_scenario(scale):
    fixture = NATIVE_FIXTURES.get(float(scale))
    if fixture is not None:
        actual = float(fixture["scale"])
        bounds = tuple(int(fixture[key])
                       for key in ("xmin", "xmax", "ymin", "ymax"))
    else:
        actual, bounds = {
            30: (30.0, (-5320, 5481, -3837, 514)),
            270: (270.0, (-47880, 49321, -34528, 4623)),
        }[scale]
    return {
        "seed": 42,
        "options": {
            "fe_01_layout": "fe_pacific",
            "fe_02_scale": f"fe_scale_{scale}",
            "fe_03_region": "fe_region_oceania",
            "fe_04_oceania": "fe_start_tasmania",
        },
        "expected": _native_params(scale, actual, *bounds),
    }


SCENARIOS = {
    "default_450": {
        "seed": 42, "overrides": {},
        "expected": _params(42, 450.0, -79799, 82202, -57546, 7704)},
    "cropped_north": {
        "seed": 42, "overrides": {"f-earth-lat-north": 55.0},
        "expected": _params(42, 450.0, -79799, 82202, -44046, 7704)},
    "auto_30": {
        "seed": 42,
        "overrides": {"f-earth-scale": 30.0,
                      "f-earth-cut-mode": "auto-symmetric"},
        "expected": _params(42, 30.0, -5400, 5400, -3837, 514)},
    "auto_5500": {
        "seed": 187452619,
        "overrides": {"f-earth-scale": 5500.0,
                      "f-earth-cut-mode": "auto-symmetric"},
        "expected": _params(
            187452619, 5500.0, -990000, 990000, -703340, 94160)},
    "fractional_270_5": {
        "seed": 42,
        "overrides": {"f-earth-scale": 270.5,
                      "f-earth-cut-mode": "auto-symmetric"},
        "expected": _params(42, 270.5, -48690, 48690, -34592, 4631)},
    "polar_full": {
        "seed": 187452619, "polar": True,
        "overrides": {"f-earth-scale": 450.0,
                      "f-earth-cut-mode": "auto-symmetric",
                      "f-earth-lat-north": 90.0,
                      "f-earth-lat-south": -90.0},
        "expected": _params(
            187452619, 450.0, -81000, 81000, -59796, 21204)},
}


NATIVE_SCENARIOS = {
    f"tasmania_pacific_{scale}": _native_scenario(scale)
    for scale in (30, 270, 450, 5500)
}


def sample_points(scale, expected, *, polar=False):
    xmin, xmax = int(expected["fe_xmin"]), int(expected["fe_xmax"])
    ymin, ymax = int(expected["fe_ymin"]), int(expected["fe_ymax"])
    points = np.asarray(warp_positions(scale), dtype=np.int64)
    cols = np.unique(np.rint(np.linspace(xmin, xmax - 1, 17)).astype(np.int64))
    rows = [y for y in (ymin, ymin + 1, ymin + 2,
                        ymax - 3, ymax - 2, ymax - 1) if ymin <= y < ymax]
    extra = [(int(x), int(y)) for y in rows for x in cols]
    side = np.unique(np.rint(np.linspace(ymin, ymax - 1, 17)).astype(np.int64))
    extra.extend((x, int(y)) for x in (xmin, xmin + 1, xmax - 2, xmax - 1)
                 for y in side if xmin <= x < xmax)
    if polar:
        lons, lats = np.meshgrid(
            np.arange(-180.0, 180.0, 2.0), np.linspace(-85.0, -66.0, 20))
        gx = np.rint((((lons - LON0 + 180.0) % 360.0) - 180.0)
                     * scale).astype(np.int64)
        gy = np.rint((LAT0 - lats) * scale).astype(np.int64)
        extra.extend(zip(gx.ravel().tolist(), gy.ravel().tolist()))
    all_points = np.vstack([points, np.asarray(extra, dtype=np.int64)])
    mask = ((all_points[:, 0] >= xmin) & (all_points[:, 0] < xmax)
            & (all_points[:, 1] >= ymin) & (all_points[:, 1] < ymax))
    unique = np.unique(all_points[mask], axis=0)
    if len(unique) < MIN_SAMPLES:
        raise ValueError(f"only {len(unique)} samples inside box")
    return unique


def read_snapshot(folder, n_points):
    output = Path(folder) / "script-output"
    meta_path, values_path = output / "meta.json", output / "values.txt"
    if not meta_path.is_file() or not values_path.is_file():
        raise ValueError(f"incomplete probe output in {output}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in
            values_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        raise ValueError("probe produced no sample rows")
    columns = []
    for field in FIELDS:
        if any(not isinstance(row.get(field), list) for row in rows):
            raise ValueError(f"probe output is missing field {field}")
        columns.append(np.asarray([v for row in rows for v in row[field]],
                                  dtype=np.float64))
    values = np.column_stack(columns)
    if values.shape != (n_points, len(FIELDS)):
        raise ValueError(
            f"incomplete samples: expected {n_points}x{len(FIELDS)}, "
            f"got {values.shape[0]}x{values.shape[1]}")
    return meta, values


def run_snapshot(game, root, name, label, package, seed, overrides, points,
                 options=None):
    version = package_version(package)
    case, config, mods = prepare_case(
        root, f"{name}-{label}", game, package, overrides, PROBE_LUA)
    text = json.dumps(points.tolist(), separators=(",", ":"))
    (mods / "fe-probe_0.1.0" / "points.lua").write_text(
        "return " + text.replace("[", "{").replace("]", "}"), encoding="utf-8")
    save = case / "world.zip"
    arguments = ["--create", str(save), "--map-gen-seed", str(seed)]
    if options is not None:
        settings = case / "map-gen-settings.json"
        settings.write_text(json.dumps({"property_expression_names": options}))
        arguments.extend(["--map-gen-settings", str(settings)])
    run_factorio(game, config, mods, arguments, f"{name}:{label}")
    if not save.is_file() or save.stat().st_size == 0:
        raise RuntimeError(f"{name}:{label}: --create wrote no save")
    meta, values = read_snapshot(case, len(points))
    if meta.get("fearth_version") != version:
        raise ValueError(f"{name}: loaded package version differs from {package.name}")
    return meta, values


def validate_snapshot(meta, values, expected, points, *,
                      min_samples=MIN_SAMPLES, polar=False, native=False,
                      expected_version=None):
    if not isinstance(meta, dict):
        raise ValueError("probe metadata is missing")
    engine = meta.get("engine_version")
    if not isinstance(engine, str) or not engine:
        raise ValueError("missing observed engine version")
    if (expected_version is not None
            and meta.get("fearth_version") != expected_version):
        raise ValueError(
            f"loaded package version {meta.get('fearth_version')!r} "
            f"!= {expected_version}")
    if "native" in meta and bool(meta["native"]) != bool(native):
        raise ValueError("observed probe mode differs from archive mode")
    if meta.get("seed") != expected["seed"]:
        raise ValueError(f"observed seed {meta.get('seed')!r} != "
                         f"{expected['seed']}")
    params = meta.get("params")
    if not isinstance(params, dict):
        raise ValueError("missing observed parameters")
    param_keys = NATIVE_PARAM_KEYS if native else PARAM_KEYS
    tolerance = {
        "rel_tol": 2e-7 if native else 1e-9,
        "abs_tol": 2e-5 if native else 1e-9,
    }
    for key in param_keys:
        if key not in params:
            raise ValueError(f"missing observed parameter {key}")
        try:
            actual = float(params[key])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"non-numeric observed parameter {key}") from exc
        want = float(expected[key])
        if native and key in BOUND_KEYS:
            close = actual == want
        else:
            close = math.isclose(actual, want, **tolerance)
        if not close:
            raise ValueError(f"observed {key}={actual} != {expected[key]}")
    if list(meta.get("fields", [])) != list(FIELDS):
        raise ValueError(f"unexpected observed fields {meta.get('fields')!r}")
    if len(points) == 0 or len(points) < min_samples:
        raise ValueError(f"too few samples: {len(points)} < {min_samples}")
    if meta.get("samples") != len(points):
        raise ValueError(f"observed sample count {meta.get('samples')!r} "
                         f"!= {len(points)}")
    values = np.asarray(values, dtype=np.float64)
    if values.shape != (len(points), len(FIELDS)):
        raise ValueError(f"incomplete values shape {values.shape}")
    if not np.isfinite(values).all():
        raise ValueError("samples contain missing or non-finite values")
    fine = values[:, 0]
    if not np.isin(fine, (-1.0, 1.0)).all():
        raise ValueError("fe_earth_fine must be -1 or 1")
    if not (np.any(fine > 0.0) and np.any(fine < 0.0)):
        raise ValueError("samples lack both land and water")
    if polar:
        lat = LAT0 - np.asarray(points, dtype=np.float64)[:, 1] / float(
            expected["fe_scale"])
        polar_fine = fine[(lat >= -85.1) & (lat <= -65.9)]
        if not (np.any(polar_fine > 0.0) and np.any(polar_fine < 0.0)):
            raise ValueError("polar samples lack both Antarctic land and water")
    return engine


def compare_values(points, baseline, candidate):
    if baseline.shape != candidate.shape or baseline.shape[0] != len(points):
        raise ValueError("baseline and candidate value shapes differ")
    diff = baseline != candidate
    rows = np.flatnonzero(diff.any(axis=1))
    first = None
    if len(rows):
        index, field = int(rows[0]), int(np.flatnonzero(diff[rows[0]])[0])
        x, y = int(points[index, 0]), int(points[index, 1])
        first = {"x": x, "y": y, "position": [x, y], "field": FIELDS[field],
                 "baseline": float(baseline[index, field]),
                 "candidate": float(candidate[index, field])}
    return {"mismatches": int(len(rows)),
            "element_mismatches": int(np.count_nonzero(diff)),
            "first_mismatch": first}


def run_suite(game, baseline_zip, candidate_zip):
    game, baseline, candidate = (Path(game).resolve(),
                                 Path(baseline_zip).resolve(),
                                 Path(candidate_zip).resolve())
    if not (game / "bin" / "x64" / "factorio").is_file():
        raise FileNotFoundError("Factorio binary not found")
    for path in (baseline, candidate):
        if not path.is_file():
            raise FileNotFoundError(f"mod zip not found: {path}")
    bversion, cversion = package_version(baseline), package_version(candidate)
    bnative, cnative = is_native_atlas(bversion), is_native_atlas(cversion)
    if bnative != cnative:
        raise ValueError(
            "baseline and candidate must both be native Atlas 0.4.x or legacy")
    scenarios = NATIVE_SCENARIOS if bnative else SCENARIOS
    param_keys = NATIVE_PARAM_KEYS if bnative else PARAM_KEYS
    bsha = hashlib.sha256(baseline.read_bytes()).hexdigest()
    csha = hashlib.sha256(candidate.read_bytes()).hexdigest()
    cases, engine_version = {}, None
    with tempfile.TemporaryDirectory(prefix="fe-equivalence-") as tmp:
        root = Path(tmp)
        for name, spec in scenarios.items():
            expected, polar = spec["expected"], bool(spec.get("polar", False))
            options = spec.get("options")
            overrides = spec.get("overrides", {})
            points = sample_points(expected["fe_scale"], expected, polar=polar)
            bmeta, bvalues = run_snapshot(
                game, root, name, "baseline", baseline, spec["seed"],
                overrides, points, options=options)
            cmeta, cvalues = run_snapshot(
                game, root, name, "candidate", candidate, spec["seed"],
                overrides, points, options=options)
            bengine = validate_snapshot(
                bmeta, bvalues, expected, points, polar=polar, native=bnative,
                expected_version=bversion)
            cengine = validate_snapshot(
                cmeta, cvalues, expected, points, polar=polar, native=bnative,
                expected_version=cversion)
            if bengine != cengine or engine_version not in (None, bengine):
                raise ValueError(f"{name}: engine versions differ: "
                                 f"{bengine} != {cengine}")
            for key in param_keys:
                if float(bmeta["params"][key]) != float(cmeta["params"][key]):
                    raise ValueError(f"{name}: observed {key} differs")
            result = compare_values(points, bvalues, cvalues)
            engine_version = bengine
            case = {
                "overrides": dict(overrides),
                "seed": spec["seed"], "samples": len(points),
                "params": {key: float(bmeta["params"][key])
                           for key in param_keys},
                **result,
            }
            if options is not None:
                case["options"] = dict(options)
            cases[name] = case
    report = {
        "baseline": baseline.name, "candidate": candidate.name,
        "baseline_sha256": bsha, "candidate_sha256": csha,
        "engine_version": engine_version, "cases": cases,
    }
    if bnative:
        report.update(baseline_version=bversion, candidate_version=cversion)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", required=True, type=Path, metavar="DIR")
    parser.add_argument("--baseline", required=True, type=Path, metavar="ZIP")
    parser.add_argument("--candidate", required=True, type=Path, metavar="ZIP")
    parser.add_argument("--output", required=True, type=Path, metavar="FILE")
    args = parser.parse_args(argv)
    report = run_suite(args.game, args.baseline, args.candidate)
    args.output.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if any(case["mismatches"] for case in report["cases"].values()):
        raise SystemExit("Equivalence mismatch: inspect the report")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
