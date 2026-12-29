"""Observe climate, relief and native resource controls on fixed geographic windows."""
import argparse
from hashlib import sha256
import json
import math
from numbers import Real
from pathlib import Path
import re
import sys
import tempfile

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "m2"))
from check_bounds import FULL_ATLAS_VERSIONS, enable_space_age, vector_version
from ablate import omit
from resource_census import isolate
from alien_biomes import VERSIONS, check_biomes, enable_biomes
from run_headless_tests import prepare_case, run_factorio

CLIMATE = {"amazon": (-60.0, -2.0), "sahara": (15.0, 22.0), "siberia": (100, 65),
           "borneo": (115, .5), "outback": (120, -24), "congo": (22, -1)}
BIOMES = {"greenland": (-42, 74), "pacific": (-145, -15)}
# A regression sample of compiled resource centres. Never an input to the build.
DEPOSITS = {
    "iron-ore": [(-50.186944, -6.086089), (118.995833, -22.993056), (59.497748, 58.7625)],
    "coal": [(-105.283333, 43.566667), (117.599032, .823979), (27.566687, -23.657141)],
    "copper-ore": [(-70.4625, -34.088611), (106.866667, 43), (26.300833, -10.6)],
    "crude-oil": [(47.3528, 30.5913), (-101.9933, 32.2119), (111.6952, -7.1864)],
    "uranium-ore": [(-118.116589, 47.874792), (27.666667, -26.416667), (139.983, -20.7833)],
}
# Nearby native patches from a 25-tile scan with enrichment disabled,
# Tasmania, Pacific, 256 tiles/degree and seed 42.
DISTRICTS = {"iron-ore": (-49.716875, -5.774531), "coal": (-104.521562, 44.170781),
             "copper-ore": (-71.26375, -34.165156), "crude-oil": (-101.525469, 33.698125),
             "uranium-ore": (-118.720781, 47.795781)}
RIDGES = {"himalaya": (87.4167, 28), "alps": (8.9167, 46.3333),
          "andes": (-70, -31.75), "australian-alps": (147.9167, -36.5833),
          "rockies": (-114, 49.1667), "ethiopia": (37, 5.9167)}
WINDOW_LABEL = re.compile(r"[A-Za-z0-9_-]+\Z")
WATER_TILES = frozenset({
    "water", "deepwater", "water-shallow", "water-mud", "fe-coastal-water"})


def _validate_windows(windows):
    if not isinstance(windows, dict) or not windows:
        raise ValueError("windows must be a non-empty dict")
    regions = []
    for label, point in windows.items():
        if not isinstance(label, str) or not WINDOW_LABEL.fullmatch(label):
            raise ValueError(f"unsafe window label: {label!r}")
        if not isinstance(point, (tuple, list)) or len(point) != 2:
            raise ValueError(f"invalid coordinates for {label}")
        lon, lat = point
        if (isinstance(lon, bool) or isinstance(lat, bool)
                or not isinstance(lon, Real) or not isinstance(lat, Real)
                or not math.isfinite(lon) or not math.isfinite(lat)
                or not -180 <= lon <= 180 or not -90 <= lat <= 90):
            raise ValueError(f"invalid coordinates for {label}")
        regions.append((label, float(lon), float(lat), None))
    return regions


def _read_tile_mask(path, size):
    rows = path.read_text(encoding="utf-8").splitlines()
    if len(rows) != size:
        raise ValueError(f"expected {size} mask rows, got {len(rows)}")
    mask = np.zeros((size, size), dtype=np.uint8)
    for row_index, row in enumerate(rows):
        tiles = row.split(",")
        if len(tiles) != size:
            raise ValueError(
                f"expected {size} mask columns in row {row_index}, got {len(tiles)}")
        for column, name in enumerate(tiles):
            if not name or not name.strip():
                raise ValueError(f"empty tile name at {row_index},{column}")
            if name == "out-of-map":
                raise ValueError(f"out-of-map tile at {row_index},{column}")
            if name.startswith("frozen-"):
                mask[row_index, column] = 1
            elif name.startswith("volcanic-"):
                mask[row_index, column] = 2
            elif name in WATER_TILES:
                mask[row_index, column] = 3
    return mask


def probe(game, package, *, excluded=(), scale=256, seed=42, space_age=False,
          controls=None, ab_dir=None, windows=None, tile_masks=None):
    if float(scale) != int(scale) or int(scale) not in (
            32, 45, 64, 91, 128, 181, 256):
        raise ValueError("Unsupported map-gen scale")
    if tile_masks is not None and (
            not isinstance(tile_masks, dict) or tile_masks):
        raise ValueError("tile_masks must be an empty dict")
    if windows is not None:
        regions = _validate_windows(windows)
    else:
        regions = [(key, lon, lat, None) for key, (lon, lat) in (CLIMATE | RIDGES).items()]
        if ab_dir:
            regions.extend((k, x, y, None) for k, (x, y) in BIOMES.items())
        for ore, coords in DEPOSITS.items():
            regions.extend((f"{ore}-{i}", x, y, ore) for i, (x, y) in enumerate(coords))
        regions.extend(("district-"+ore, x, y, ore) for ore, (x, y) in DISTRICTS.items())
    sites = []
    for key, lon, lat, resource in regions:
        x, y = round(((lon+30) % 360 - 30 - 147.33)*scale), round((-42.88-lat)*scale)
        kind = f',resource="{resource}"' if resource else ""
        sites.append(f'{{key="{key}",x={x},y={y}{kind}}}')
    with tempfile.TemporaryDirectory(prefix="fe-atlas-regions-") as tmp:
        folder, config, mods = prepare_case(
            Path(tmp), "regions", game, package, {}, HERE / "regions.lua")
        if space_age:
            enable_space_age(mods)
        if ab_dir:
            enable_biomes(mods, ab_dir)
        if excluded == {"resources"}:
            isolate(mods, mods / "fe-probe_0.1.0", "ordinary")
        elif excluded == {"cores"}:
            # A larger core can reach a district window. Measure the
            # surrounding enrichment alone on the same native patches.
            (mods / "fe-probe_0.1.0/data-final-fixes.lua").write_text("""
for _, id in ipairs({"iron", "copper", "coal", "oil", "uranium"}) do
  data.raw["noise-expression"]["fe_ore_"..id.."_patches"].local_expressions.core = "0"
end
""")
        else:
            omit(mods, excluded)
        text = ("return {regions={" + ",".join(sites) + f"}},seed={seed},scale={scale}}}\n")
        (mods / "fe-probe_0.1.0/regions_input.lua").write_text(text)
        map_gen = {"property_expression_names": {
            "fe_01_layout": "fe_pacific", "elevation": "fe_elevation_earth",
            "fe_02_scale": str(int(scale))}}
        if controls:
            map_gen["autoplace_controls"] = controls
        gen = folder / "map-gen-settings.json"
        gen.write_text(json.dumps(map_gen))
        arguments = ["--no-crash-handler", "--create", folder / "world.zip",
                     "--map-gen-seed", seed, "--map-gen-settings", gen]
        log = run_factorio(game, config, mods, (["--verbose"] if ab_dir else []) + arguments, "regions")
        out = folder / "script-output"
        report = json.loads((out / "regions.json").read_text())
        if ab_dir:
            from bench_models import programs
            check_biomes(report)
            report["operations"] = {k: v["operations"] for k, v in programs(log).items()}
        if (report["version"] != vector_version(package)
                or (report["expansion"] != "off") != space_age):
            raise RuntimeError("Unexpected mod set")
        for name, *rest in regions:
            for key in ("ore", "tiles"):
                path = out / key / (name + ".txt")
                report["regions"][name][key + "_sha256"] = sha256(path.read_bytes()).hexdigest()
        if tile_masks is not None:
            masks = {
                name: _read_tile_mask(out / "tiles" / (name + ".txt"),
                                      90 if resource else 128)
                for name, _, _, resource in regions
            }
            tile_masks.update(masks)
        return report


def check(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def verify(game, package, space_age=False, ab_dir=None):
    check(vector_version(package) in FULL_ATLAS_VERSIONS, "Expected an Atlas package")

    def read(**options):
        return probe(game, package, space_age=space_age, ab_dir=ab_dir, **options)

    current = read()
    on = current["regions"]
    report = dict(base=current["base"], expansion=current["expansion"],
                  atlas=sha256(package.read_bytes()).hexdigest(), scale=256,
                  windows=len(on), climate={}, ridges={}, cores={}, districts={})
    if ab_dir:
        report.update({k: current[k] for k in (*VERSIONS, "operations")})
        # A palm reading the fine sea mask makes Entity nearly as large as Tile.
        check(current["operations"]["Entity"] < current["operations"]["Tile"] / 2,
              "Fine coast leaked into the entity program")
    for seed, obs in ((42, on), (963, read(seed=963)["regions"])):
        check(obs["amazon"]["moisture"] > obs["sahara"]["moisture"] + .45,
              "Missing dry/wet gradient")
        check(obs["siberia"]["temperature"] + 10 < obs["borneo"]["temperature"],
              "Missing cold/warm gradient")
        check(obs["amazon"]["grass"] > obs["sahara"]["grass"]
              and obs["sahara"]["sand"] + obs["sahara"]["desert"] > 8192,
              "Missing grass/desert contrast")
        check(sum(obs[k]["living"] for k in ("amazon", "borneo", "congo")) >
              sum(obs[k]["living"] for k in ("sahara", "outback")), "Missing tree response")
        report["climate"][seed] = {
            k: {f: round(obs[k][f], 4) for f in
                ("temperature", "moisture", "aux", "grass", "sand", "desert", "living", "trees")}
            for k in CLIMATE}
        if ab_dir:
            for k, tile in (("greenland", "frozen"), ("pacific", "deepwater"),
                            ("himalaya", "frozen"), ("amazon", "green")):
                n = obs[k][tile]
                check(n > (0 if k == "himalaya" else 8192), f"Missing {tile} at {k}")
                report["climate"][seed].setdefault(k, {})[tile] = n
        for k in RIDGES:
            check(obs[k]["fe_ridge_bank"] > 0 and obs[k]["cliffs"] > 0, "No ridge at " + k)
            check(not obs[k]["pass_blocks"], "Cliff in reserved crossing at " + k)
        report["ridges"][seed] = {k: obs[k]["cliffs"] for k in RIDGES}

    ordinary = read(excluded={"resources"})["regions"]
    districts = read(excluded={"cores"})["regions"]
    for ore, sites in DEPOSITS.items():
        report["cores"][ore] = []
        for i in range(len(sites)):
            name = f"{ore}-{i}"
            a, b = on[name], ordinary[name]
            check(a["amount"] > b["amount"] and a["count"] > 0, "Missing ore at " + name)
            check(a["tiles_sha256"] == b["tiles_sha256"], "Resource hook changed terrain")
            report["cores"][ore].append([a["count"], a["amount"], b["count"], b["amount"]])
        a, b = districts["district-"+ore], ordinary["district-"+ore]
        check(a["amount"] > b["amount"] > 0, "Missing enrichment of ordinary " + ore)
        check(a["amount"] <= b["amount"] * 1.35 + a["count"], "Unexpected enrichment of " + ore)
        report["districts"][ore] = dict(on=a["amount"], off=b["amount"], ratio=round(
            a["amount"]/b["amount"], 5))
    for field in ("size", "frequency"):
        controls = {k: dict(size=1, frequency=1, richness=1) for k in (*DEPOSITS, "stone")}
        for values in controls.values():
            values[field] = 0
        controls["nauvis_cliff"] = dict(size=0, frequency=0, richness=0)
        gated = read(controls=controls)["regions"]
        for k, v in gated.items():
            check(not v["all_resources"] and not v["cliffs"], f"Disabled {field} leaked at {k}")
            check(isinstance(v["cliff_elevation"], (float, int)), "Non-finite cliff field")
        report["zero_"+field] = len(gated)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("game", "zip", "output"):
        parser.add_argument("--"+arg, type=Path, required=True)
    parser.add_argument("--space-age", action="store_true")
    parser.add_argument("--ab-dir", type=Path, metavar="DIR")
    args = parser.parse_args()
    report = verify(args.game.resolve(), args.zip.resolve(), args.space_age, args.ab_dir)
    args.output.write_text(json.dumps(report, indent=2)+"\n")
