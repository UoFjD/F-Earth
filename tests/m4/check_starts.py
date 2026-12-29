"""Exercise native Atlas options, seed variation, exchange data and save reload."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "m2"))
from check_bounds import enable_space_age, vector_version
from run_headless_tests import prepare_case, run_factorio

SCALES = (32, 45, 64, 91, 128, 181, 256)


def active_choices(**overrides):
    choices = {"fe_01_layout": "fe_pacific", "elevation": "fe_elevation_earth"}
    choices.update(overrides)
    return choices


def starter_ores(game, package, *, seeds=(6, 42), expansion=False):
    """Isolate starter amounts, keeping the candidate draw fixed within each comparison."""
    with tempfile.TemporaryDirectory(prefix="fe-ore-check-") as tmp:
        work, cfg, mods = prepare_case(Path(tmp), "map", game, package, {}, HERE / "starter_ores.lua")
        if expansion:
            enable_space_age(mods)
        probe = mods / "fe-probe_0.1.0"
        (probe / "seeds.lua").write_text("return {" + ",".join(map(str, seeds)) + "}")
        # Unscale only sampling and density for the reference. The candidate
        # exclusion, lake mask, controls, seed and stone multiplier stay fixed.
        (probe / "data-final-fixes.lua").write_text("""
data:extend({{type="noise-expression", name="fe_test_ratio", expression="fe_start_ratio"}})
local ore = data.raw["noise-function"].fe_starter_patches
ore.expression = "starting_patches"
for _, key in ipairs({"starting_patches", "fe_blobs"}) do
  ore.local_expressions[key] = ore.local_expressions[key]:gsub("fe_start_ratio", "fe_test_ratio")
end
""")
        output = run_factorio(game, cfg, mods, ["--no-crash-handler", "--create", work / "ores.zip",
                              "--preset", "f-earth-pacific"], "starting resources")
        rows = [json.loads(line.split("FE_ORES ", 1)[1]) for line in output.splitlines() if "FE_ORES " in line]
        assert len(rows) == 3 * len(seeds)
        return rows


def starter_oil(game, package, *, expansion=False):
    """Run the focused starter crude-oil regression on every scale, seed and site."""
    with tempfile.TemporaryDirectory(prefix="fe-oil-check-") as tmp:
        work, cfg, mods = prepare_case(Path(tmp), "map", game, package, {}, HERE / "starter_oil.lua")
        if expansion:
            enable_space_age(mods)
        output = run_factorio(game, cfg, mods, [
            "--no-crash-handler", "--create", work / "oil.zip",
            "--map-gen-seed", "42", "--preset", "f-earth-pacific"], "starter oil")
        for line in output.splitlines():
            if "FE_OIL " in line:
                result = json.loads(line.split("FE_OIL ", 1)[1])
                assert result["active_cases"] == 64, result
                assert result["oil"] == {"x": 10.5, "y": 0.5, "amount": 450000}, result
                assert result["stress"] == "seed6-scale32-size6-crash-pump", result
                assert result["controls"] == {
                    "default": {"count": 1, "amount": 450000},
                    "richness2": {"count": 1, "amount": 900000},
                    "richness0": {"count": 0, "amount": 0},
                    "frequency0": {"count": 0, "amount": 0},
                    "size0": {"count": 0, "amount": 0},
                }, result
                return result
        raise RuntimeError("missing FE_OIL summary\n" + output[-1800:])


def observe(game, package, *, choices=None, seed=42, preset=None, expansion=False, reload=False):
    with tempfile.TemporaryDirectory(prefix="fe-starts-") as tmp:
        work, cfg, mods = prepare_case(Path(tmp), "map", game, package, {}, HERE / "starts.lua")
        if expansion:
            enable_space_age(mods)
        args = []
        if preset:
            args.extend(["--preset", preset])
        if choices:
            path = work / "map.json"
            path.write_text(json.dumps({"property_expression_names": choices}))
            args.extend(["--map-gen-settings", path])

        def run(argv):
            log = run_factorio(game, cfg, mods, ["--no-crash-handler", *argv], "starts")
            marker = next(line.split("FE_START ", 1)[1] for line in log.splitlines() if "FE_START " in line)
            return json.loads(marker)

        save = work / "test.zip"
        info = run(["--create", save, "--map-gen-seed", seed, *args])
        assert info["mod"] == vector_version(package) and info["seed"] == seed
        assert (info["expansion"] != "off") == expansion
        assert info["fe_scale"] in SCALES, info
        for k, v in (choices or {}).items():
            assert info["choices"][k] == v, (k, v, info)
        if reload:
            assert info == run(["--benchmark", save, "--benchmark-ticks", 10]), "reload diverged"
        return info


def verify(game, package, expansion=False, exhaustive=False):
    catalog = json.loads((HERE.parents[1] / "atlas/starts.json").read_text())
    regions = catalog["regions"]
    all_sites = [site for r in regions for site in r["sites"]]
    results = {}

    def case(key, **kwargs):
        result = observe(game, package, expansion=expansion, **kwargs)
        results[key] = result
        return result

    def position(info, index):
        assert info["fe_start_index"] == index, info
        for axis in ("lon", "lat"):
            assert math.isclose(info[f"fe_{axis}0"], all_sites[index-1][axis], abs_tol=2e-5), info

    default = case("default")
    assert default["fe_01_layout"] == -1 and default["fe_scale"] == 128
    assert default["fe_atlas_active"] == 0 and default["fe_oom_enabled"] == 0
    for mode in ("pacific", "atlantic"):
        info = case(mode, preset=f"f-earth-{mode}")
        assert info["fe_scale"] == 128
        assert info["fe_01_layout"] == int(mode == "atlantic")
        assert info["choices"]["fe_01_layout"] == f"fe_{mode}"
        assert info["choices"]["fe_02_scale"] == "fe_scale_128"
        assert info["choices"]["elevation"] == "fe_elevation_earth"
        assert info["fe_atlas_active"] == 1 and info["fe_oom_enabled"] == 1
        assert info["oil"] == 450000
        position(info, 1)
    selected = active_choices(
        fe_01_layout="fe_atlantic", fe_02_scale="fe_scale_181",
        fe_03_region="fe_region_east_asia", fe_05_east_asia="fe_start_osaka")
    for name, extra, seed in [("active", {}, 42), ("inactive", {"fe_04_oceania":"fe_start_fiji"}, 42),
                              ("new-seed", {}, 43)]:
        info = case(name, choices={**selected, **extra}, seed=seed, reload=name=="active")
        position(info, 18)
        assert info["fe_scale"] == 181 and info["fe_01_layout"] == 1
        assert info["fe_atlas_active"] == 1 and info["fe_oom_enabled"] == 1
        assert info["oil"] == 450000
    for mode, choices in [
            ("all", active_choices(fe_03_region="fe_global_random")),
            ("region", active_choices(fe_03_region="fe_region_south_asia", fe_07_south_asia="fe_random_south_asia")),
            ("land", active_choices(fe_03_region="fe_global_land"))]:
        samples = [case(f"{mode}-{seed}", choices=choices, seed=seed, reload=seed==42)
                   for seed in (42, 43, 65578, 4294967295)]
        assert len({(s["fe_lon0"],s["fe_lat0"]) for s in samples}) > 1, mode
        assert samples[0]["fe_lon0"] != samples[2]["fe_lon0"], "seed high word ignored"
        for info in samples:
            assert info["fe_scale"] == 128 and info["fe_01_layout"] == 0
            assert info["fe_atlas_active"] == 1 and info["fe_oom_enabled"] == 1
            assert info["oil"] == 450000
            index = info["fe_start_index"]
            if mode == "land":
                assert index == 0 and -60 <= info["fe_lat0"] <= 85 and -180 <= info["fe_lon0"] <= 180
            else:
                assert 1 <= index <= len(all_sites)
                if mode == "region":
                    assert 31 <= index <= 37, "selected a site outside South Asia"
                position(info, index)
    report = dict(sha256=hashlib.sha256(package.read_bytes()).hexdigest(), results=results)
    report["starter_ores"] = starter_ores(game, package, expansion=expansion)
    report["starter_oil"] = starter_oil(game, package, expansion=expansion)
    if exhaustive:
        # Bypass only the catalogue in the test map. This midpoint is open
        # ocean before spawn protection, even at the smallest playable scale.
        report["open_ocean"] = {}
        for seed in (1, 2, 3, 4, 5, 42):
            info = observe(game, package, expansion=expansion, seed=seed, choices=active_choices(
                fe_02_scale="fe_scale_128", fe_lon0="-135", fe_lat0="-25"))
            assert (info["fe_lon0"], info["fe_lat0"], info["fe_scale"]) == (-135, -25, 128)
            assert info["fe_atlas_active"] == 1 and info["fe_oom_enabled"] == 1
            assert info["oil"] == 450000
            assert info["natural"] < 0 and min(info["ores"].values()) > 0
            report["open_ocean"][str(seed)] = info
        for i, region in enumerate(regions, 4):
            for site in region["sites"]:
                position(case(site["id"], choices=active_choices(**{
                    "fe_03_region": "fe_region_" + region["id"],
                    f"fe_{i:02d}_{region['id']}": "fe_start_" + site["id"]})),
                    all_sites.index(site) + 1)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("game", "zip", "output"):
        parser.add_argument("--"+flag, type=Path, required=True)
    parser.add_argument("--space-age", action="store_true")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    report = verify(args.game.resolve(), args.zip.resolve(), args.space_age, args.all)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True)+"\n")
    print(len(report["results"]), "native map settings cases passed")
