#!/usr/bin/env python3
"""Compare two vector F-Earth ZIPs on native tile fields at fixed samples."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from check_bounds import vector_version
from check_warp import positions as warp_positions  # noqa: E402
from run_headless_tests import prepare_case, run_factorio  # noqa: E402

PROBE_LUA = HERE / "equivalence.lua"
FIELDS = ("fe_earth_fine", "elevation", "fe_earth_coarse")
PARAM_KEYS = (
    "fe_lon0", "fe_lat0", "fe_scale", "fe_requested_scale",
    "fe_xmin", "fe_xmax", "fe_ymin", "fe_ymax",
    "fe_use_oom", "fe_oom_enabled", "fe_spawn_assist", "fe_canals_on", "fe_fords_on",
)
MIN_SAMPLES, LON0, LAT0 = 8000, 147.33, -42.88


def _params(seed, scale, xmin, xmax, ymin, ymax):
    return {
        "seed": seed, "fe_lon0": LON0, "fe_lat0": LAT0,
        "fe_scale": scale, "fe_requested_scale": scale,
        "fe_xmin": xmin, "fe_xmax": xmax, "fe_ymin": ymin, "fe_ymax": ymax,
        "fe_use_oom": 1.0, "fe_oom_enabled": 1.0,
        "fe_spawn_assist": 1.0, "fe_canals_on": 0.0, "fe_fords_on": 0.0,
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


def run_snapshot(game, root, name, label, package, seed, overrides, points):
    case, config, mods = prepare_case(
        root, f"{name}-{label}", game, package, overrides, PROBE_LUA)
    text = json.dumps(points.tolist(), separators=(",", ":"))
    (mods / "fe-probe_0.1.0" / "points.lua").write_text(
        "return " + text.replace("[", "{").replace("]", "}"), encoding="utf-8")
    save = case / "world.zip"
    run_factorio(game, config, mods, ["--create", str(save),
                                      "--map-gen-seed", str(seed)],
                 f"{name}:{label}")
    if not save.is_file() or save.stat().st_size == 0:
        raise RuntimeError(f"{name}:{label}: --create wrote no save")
    meta, values = read_snapshot(case, len(points))
    if meta.get("fearth_version") != vector_version(package):
        raise ValueError(f"{name}: loaded package version differs from {package.name}")
    return meta, values


def validate_snapshot(meta, values, expected, points, *,
                      min_samples=MIN_SAMPLES, polar=False):
    if not isinstance(meta, dict):
        raise ValueError("probe metadata is missing")
    engine = meta.get("engine_version")
    if not isinstance(engine, str) or not engine:
        raise ValueError("missing observed engine version")
    if meta.get("seed") != expected["seed"]:
        raise ValueError(f"observed seed {meta.get('seed')!r} != "
                         f"{expected['seed']}")
    params = meta.get("params")
    if not isinstance(params, dict):
        raise ValueError("missing observed parameters")
    for key in PARAM_KEYS:
        if key not in params:
            raise ValueError(f"missing observed parameter {key}")
        try:
            actual = float(params[key])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"non-numeric observed parameter {key}") from exc
        if not math.isclose(actual, float(expected[key]),
                            rel_tol=1e-9, abs_tol=1e-9):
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
    bsha = hashlib.sha256(baseline.read_bytes()).hexdigest()
    csha = hashlib.sha256(candidate.read_bytes()).hexdigest()
    cases, engine_version = {}, None
    with tempfile.TemporaryDirectory(prefix="fe-equivalence-") as tmp:
        root = Path(tmp)
        for name, spec in SCENARIOS.items():
            expected, polar = spec["expected"], bool(spec.get("polar", False))
            points = sample_points(expected["fe_scale"], expected, polar=polar)
            bmeta, bvalues = run_snapshot(
                game, root, name, "baseline", baseline, spec["seed"],
                spec["overrides"], points)
            cmeta, cvalues = run_snapshot(
                game, root, name, "candidate", candidate, spec["seed"],
                spec["overrides"], points)
            bengine = validate_snapshot(
                bmeta, bvalues, expected, points, polar=polar)
            cengine = validate_snapshot(
                cmeta, cvalues, expected, points, polar=polar)
            if bengine != cengine or engine_version not in (None, bengine):
                raise ValueError(f"{name}: engine versions differ: "
                                 f"{bengine} != {cengine}")
            for key in PARAM_KEYS:
                if float(bmeta["params"][key]) != float(cmeta["params"][key]):
                    raise ValueError(f"{name}: observed {key} differs")
            result = compare_values(points, bvalues, cvalues)
            engine_version = bengine
            cases[name] = {
                "overrides": dict(spec["overrides"]),
                "seed": spec["seed"], "samples": len(points),
                "params": {key: float(bmeta["params"][key])
                           for key in PARAM_KEYS},
                **result,
            }
    return {
        "baseline": baseline.name, "candidate": candidate.name,
        "baseline_sha256": bsha, "candidate_sha256": csha,
        "engine_version": engine_version, "cases": cases,
    }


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
