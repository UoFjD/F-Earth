"""QA-only native compiler cost matrix for coast 0.2.3 and Atlas 0.3.0."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "m2")]
from bench_models import programs  # noqa: E402
from check_regions import SWITCHES  # noqa: E402
from run_headless_tests import prepare_case, run_factorio  # noqa: E402

PROGRAM_NAMES = ("Cliff", "Entity", "Tile")
ATLAS_VERSION = "0.3.0"
COAST_VERSION = "0.2.3"
SEED = 42
SCALE = 450
COAST_SCENARIO = "coast-0.2.3"
BASELINE_SCENARIO = "atlas-off"
COAST_FLAGS = {"fe_canals_on": "0", "fe_fords_on": "0"}
CASES = (
    (COAST_SCENARIO, "coast", None),
    (BASELINE_SCENARIO, "atlas", ()),
    ("rivers", "atlas", ("rivers",)),
    ("canals", "atlas", ("canals",)),
    ("rivers-with-fords", "atlas", ("rivers", "river-fords")),
    ("fords", "atlas", ("river-fords",)),
    ("climate", "atlas", ("climate",)),
    ("mountains", "atlas", ("mountains",)),
    ("resources", "atlas", ("resources",)),
    ("combined-water", "atlas", ("rivers", "canals", "river-fords")),
    ("all-on", "atlas", tuple(SWITCHES)),
)
BOUNDARIES = {
    BASELINE_SCENARIO: {"allowed": frozenset(), "required": frozenset()},
    "rivers": {"allowed": frozenset({"Tile"}), "required": frozenset({"Tile"})},
    "canals": {"allowed": frozenset({"Tile"}), "required": frozenset({"Tile"})},
    "rivers-with-fords": {
        "allowed": frozenset({"Tile"}), "required": frozenset({"Tile"})},
    "fords": {"allowed": frozenset(), "required": frozenset()},
    "climate": {
        "allowed": frozenset({"Tile", "Entity"}),
        "required": frozenset(), "any": frozenset({"Tile", "Entity"})},
    "mountains": {
        "allowed": frozenset({"Cliff"}), "required": frozenset({"Cliff"})},
    "resources": {
        "allowed": frozenset({"Entity"}), "required": frozenset({"Entity"})},
    "combined-water": {
        "allowed": frozenset({"Tile"}), "required": frozenset({"Tile"})},
    "all-on": {
        "allowed": frozenset(PROGRAM_NAMES),
        "required": frozenset(PROGRAM_NAMES)},
}


def _expected_flags(enabled):
    if enabled is None:
        return dict(COAST_FLAGS)
    flags = {"fe_atlas_on": "1"}
    for name, prop in SWITCHES.items():
        flags[prop] = "1" if name in enabled else "0"
    return flags


def _settings(enabled):
    settings = {"f-earth-scale": float(SCALE)}
    if enabled is not None:
        for name in SWITCHES:
            settings["f-earth-" + name] = name in enabled
    return settings


def _probe_script(name, version, flags):
    expected = (
        '{{case="{}",version="{}",seed={},scale={},flags={{{}}}}}'.format(
            name, version, SEED, float(SCALE),
            ",".join(f'{key}="{value}"' for key, value in sorted(flags.items()))))
    return f'''local expected = {expected}
local function emit(key, value)
  log("FE_COST " .. key .. "=" .. tostring(value))
end

script.on_init(function()
  local version = script.active_mods["f-earth"]
  local base = script.active_mods.base
  local mgs = game.surfaces.nauvis.map_gen_settings
  local props = mgs.property_expression_names or {{}}
  assert(version == expected.version, "f-earth version " .. tostring(version))
  assert(type(base) == "string" and base:match("^2%.1%."), "base " .. tostring(base))
  assert(mgs.seed == expected.seed, "seed " .. tostring(mgs.seed))
  assert(tonumber(props.fe_scale) == expected.scale, "fe_scale " .. tostring(props.fe_scale))
  for key, value in pairs(expected.flags) do
    assert(props[key] == value, key .. "=" .. tostring(props[key]))
  end
  emit("case", expected.case)
  emit("version", version)
  emit("base", base)
  emit("seed", mgs.seed)
  emit("scale", props.fe_scale)
  for key, _ in pairs(expected.flags) do
    emit("flag_" .. key, props[key])
  end
  emit("done", 1)
end)
'''


def _parse_markers(output):
    markers = {}
    for line in output.splitlines():
        position = line.find("FE_COST ")
        if position < 0:
            continue
        item = line[position + len("FE_COST "):].strip()
        if "=" in item:
            key, value = item.split("=", 1)
            markers[key.strip()] = value.strip()
    if markers.get("done") != "1":
        raise RuntimeError("cost probe did not complete")
    return markers


def _verify_markers(markers, name, version, flags):
    if markers.get("case") != name or markers.get("version") != version:
        raise RuntimeError(f"{name}: probe version/case mismatch")
    base = markers.get("base", "")
    if not re.fullmatch(r"2\.1\.\d+", base):
        raise RuntimeError(f"{name}: invalid observed base version {base!r}")
    if markers.get("seed") != str(SEED):
        raise RuntimeError(f"{name}: wrong observed seed {markers.get('seed')!r}")
    try:
        scale = float(markers.get("scale", "nan"))
    except ValueError as exc:
        raise RuntimeError(f"{name}: non-numeric observed scale") from exc
    if abs(scale - SCALE) > 1e-9:
        raise RuntimeError(f"{name}: wrong observed scale {scale}")
    for key, value in flags.items():
        if markers.get("flag_" + key) != value:
            raise RuntimeError(
                f"{name}: wrong saved flag {key}={markers.get('flag_' + key)!r}")
    return base


def _programs_valid(value, label):
    if not isinstance(value, dict) or set(value) != set(PROGRAM_NAMES):
        raise ValueError(f"{label}: expected Cliff, Entity and Tile programs")
    fields = set(value[PROGRAM_NAMES[0]])
    if not fields:
        raise ValueError(f"{label}: empty compiler program fields")
    for name in PROGRAM_NAMES:
        entry = value[name]
        if not isinstance(entry, dict) or set(entry) != fields:
            raise ValueError(f"{label}: inconsistent {name} compiler fields")
        for field, number in entry.items():
            if (isinstance(number, bool)
                    or not isinstance(number, (int, float))):
                raise ValueError(f"{label}: non-numeric {name}.{field}")
    return value


def _package_identity(path, version):
    path = Path(path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"mod zip not found: {path}")
    digest = sha256(path.read_bytes()).hexdigest()
    with ZipFile(path) as archive:
        names = [
            name for name in archive.namelist()
            if name == "info.json"
            or (name.count("/") == 1 and name.endswith("/info.json"))]
        if len(names) != 1:
            raise ValueError(f"ambiguous package metadata in {path}")
        info = json.loads(archive.read(names[0]).decode("utf-8"))
    if info.get("name") != "f-earth" or info.get("version") != version:
        raise ValueError(
            f"{path.name}: expected f-earth {version}, got {info.get('version')}")
    return {"path": str(path), "sha256": digest, "version": version}


def _run_scenario(root, spec, game, packages, identities):
    name, package_kind, enabled = spec
    package = packages[package_kind]
    version = identities[package_kind]["version"]
    flags = _expected_flags(enabled)
    settings = _settings(enabled)
    probe_path = root / f"{name}.probe.lua"
    probe_path.write_text(
        _probe_script(name, version, flags), encoding="utf-8")
    case, config, mods = prepare_case(
        root, name, game, package, settings, probe_path)
    save = case / "world.zip"
    output = run_factorio(game, config, mods, [
        "--verbose", "--create", str(save), "--map-gen-seed", str(SEED),
    ], f"{name}:cost")
    markers = _parse_markers(output)
    base = _verify_markers(markers, name, version, flags)
    parsed = _programs_valid(programs(output), name)
    return {
        "package": package_kind,
        "version": version,
        "base": base,
        "enabled": sorted(enabled) if enabled is not None else [],
        "settings": settings,
        "flags": {key: markers["flag_" + key] for key in flags},
        "programs": parsed,
    }


def collect(game, atlas_zip, coast_zip):
    game = Path(game).resolve()
    atlas_zip = Path(atlas_zip).resolve()
    coast_zip = Path(coast_zip).resolve()
    identities = {
        "atlas": _package_identity(atlas_zip, ATLAS_VERSION),
        "coast": _package_identity(coast_zip, COAST_VERSION),
    }
    packages = {"atlas": atlas_zip, "coast": coast_zip}
    scenarios = {}
    with tempfile.TemporaryDirectory(prefix="fe-atlas-cost-") as tmp:
        root = Path(tmp)
        for spec in CASES:
            name = spec[0]
            scenarios[name] = _run_scenario(
                root, spec, game, packages, identities)
    for kind, package in packages.items():
        if sha256(package.read_bytes()).hexdigest() != identities[kind]["sha256"]:
            raise RuntimeError(f"input package changed: {package}")
    baseline = scenarios[BASELINE_SCENARIO]["programs"]
    fields = sorted(baseline[PROGRAM_NAMES[0]])
    for scenario in scenarios.values():
        scenario["deltas"] = {
            program: {
                field: scenario["programs"][program][field]
                - baseline[program][field]
                for field in fields
            }
            for program in PROGRAM_NAMES
        }
    return {
        "inputs": identities,
        "seed": SEED,
        "scale": float(SCALE),
        "base": scenarios[BASELINE_SCENARIO]["base"],
        "scenarios": scenarios,
    }


def _changed(first, second):
    return {
        program for program in PROGRAM_NAMES
        if first[program] != second[program]
    }


def validate_report(report):
    errors = []
    scenarios = report.get("scenarios") if isinstance(report, dict) else None
    if not isinstance(scenarios, dict):
        return ["missing scenarios table"]
    required_names = (COAST_SCENARIO, *BOUNDARIES)
    for name in required_names:
        if name not in scenarios:
            errors.append(f"missing scenario {name}")
    valid = {}
    for name, scenario in scenarios.items():
        if not isinstance(scenario, dict):
            errors.append(f"{name}: missing scenario record")
            continue
        try:
            valid[name] = _programs_valid(
                scenario.get("programs"), name)
        except ValueError as exc:
            errors.append(str(exc))
    if BASELINE_SCENARIO not in valid:
        return errors
    baseline = valid[BASELINE_SCENARIO]
    for name, rules in BOUNDARIES.items():
        if name not in valid:
            continue
        affected = _changed(valid[name], baseline)
        forbidden = sorted(affected - rules["allowed"])
        if forbidden:
            if name == "fords":
                errors.append(f"fords alone is not inert: changed {forbidden}")
            else:
                errors.append(f"{name}: cross-program leakage {forbidden}")
        missing = sorted(rules["required"] - affected)
        if missing:
            errors.append(f"{name}: zero delta for active roles {missing}")
        any_required = rules.get("any")
        if any_required and not (affected & any_required):
            errors.append(
                f"{name}: zero delta in active roles {sorted(any_required)}")
    if "rivers" in valid and "rivers-with-fords" in valid:
        difference = _changed(valid["rivers-with-fords"], valid["rivers"])
        leakage = sorted(difference - {"Tile"})
        if leakage:
            errors.append(
                f"rivers-with-fords: fords leaked into {leakage}")
        if "Tile" not in difference:
            errors.append(
                "rivers-with-fords: fords made zero Tile delta relative to rivers")
    bases = {
        scenario.get("base") for scenario in scenarios.values()
        if isinstance(scenario, dict) and scenario.get("base")
    }
    if len(bases) > 1:
        errors.append(f"inconsistent base versions {sorted(bases)}")
    return errors


def verify(game, atlas_zip, coast_zip):
    report = collect(game, atlas_zip, coast_zip)
    errors = validate_report(report)
    report["errors"] = errors
    report["ok"] = not errors
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for argument, metavar in (("game", "DIR"), ("zip", "ATLAS_0.3.0.zip"),
                              ("coast", "COAST_0.2.3.zip"), ("output", "FILE")):
        parser.add_argument("--" + argument, type=Path, required=True,
                            metavar=metavar)
    args = parser.parse_args(argv)
    report = verify(args.game.resolve(), args.zip.resolve(),
                    args.coast.resolve())
    args.output.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if report.get("errors"):
        raise SystemExit("Atlas cost boundary mismatch: inspect the report")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
