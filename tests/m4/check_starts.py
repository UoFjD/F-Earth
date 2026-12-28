"""Exercise actual map options, seed variation, exchange data and save reload."""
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
    position(default, 1)
    assert default["fe_scale"] == 450 and default["fe_01_layout"] == 0
    for mode in ("pacific", "atlantic"):
        info = case(mode, preset=f"f-earth-{mode}")
        assert info["fe_01_layout"] == int(mode == "atlantic")
        position(info, 1)
    selected = dict(fe_01_layout="fe_atlantic", fe_02_scale="fe_scale_270",
                    fe_03_region="fe_region_east_asia", fe_05_east_asia="fe_start_osaka")
    for name, extra, seed in [("active", {}, 42), ("inactive", {"fe_04_oceania":"fe_start_fiji"}, 42),
                              ("new-seed", {}, 43)]:
        info = case(name, choices={**selected, **extra}, seed=seed, reload=name=="active")
        position(info, 18)
        assert info["fe_scale"] == 270 and info["fe_01_layout"] == 1
    for mode, choices in [
            ("all", dict(fe_03_region="fe_global_random")),
            ("region", dict(fe_03_region="fe_region_south_asia", fe_07_south_asia="fe_random_south_asia")),
            ("land", dict(fe_03_region="fe_global_land"))]:
        samples = [case(f"{mode}-{seed}", choices=choices, seed=seed, reload=seed==42)
                   for seed in (42, 43, 65578, 4294967295)]
        assert len({(s["fe_lon0"],s["fe_lat0"]) for s in samples}) > 1, mode
        assert samples[0]["fe_lon0"] != samples[2]["fe_lon0"], "seed high word ignored"
        for info in samples:
            index = info["fe_start_index"]
            if mode == "land":
                assert index == 0 and -60 <= info["fe_lat0"] <= 85 and -180 <= info["fe_lon0"] <= 180
            else:
                assert 1 <= index <= len(all_sites)
                if mode == "region":
                    assert 31 <= index <= 37, "selected a site outside South Asia"
                position(info, index)
    report = dict(sha256=hashlib.sha256(package.read_bytes()).hexdigest(), results=results)
    if exhaustive:
        # Bypass only the catalogue in the test map. This midpoint is open
        # ocean before spawn protection, even at the smallest playable scales.
        report["open_ocean"] = {}
        for seed in (1, 2, 3, 4, 5, 42):
            info = observe(game, package, expansion=expansion, seed=seed, choices={
                "fe_lon0": "-135", "fe_lat0": "-25", "fe_02_scale": "fe_scale_150"})
            assert (info["fe_lon0"], info["fe_lat0"], info["fe_scale"]) == (-135, -25, 150)
            assert info["natural"] < 0 and min(info["ores"].values()) > 0
            report["open_ocean"][str(seed)] = info
        for i, region in enumerate(regions, 4):
            for site in region["sites"]:
                choices = {"fe_03_region":"fe_region_"+region["id"],
                           f"fe_{i:02d}_{region['id']}":"fe_start_"+site["id"]}
                position(case(site["id"], choices=choices), all_sites.index(site)+1)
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
