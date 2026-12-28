"""Observe climate, relief and native resource controls on fixed geographic windows."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "m2"))
from check_bounds import ATLAS_VERSION, enable_space_age, vector_version
from ablate import omit
from run_headless_tests import prepare_case, run_factorio

CLIMATE = {"amazon": (-60.0, -2.0), "sahara": (15.0, 22.0), "siberia": (100, 65),
           "borneo": (115, .5), "outback": (120, -24), "congo": (22, -1)}
# A regression sample of compiled resource centres. Never an input to the build.
DEPOSITS = {
    "iron-ore": [(-50.186944, -6.086089), (118.995833, -22.993056), (59.497748, 58.7625)],
    "coal": [(-78.4, 40.834722), (117.599032, .823979), (27.566687, -23.657141)],
    "copper-ore": [(-70.4625, -34.088611), (106.866667, 43), (26.300833, -10.6)],
    "crude-oil": [(47.3528, 30.5913), (-101.9933, 32.2119), (111.6952, -7.1864)],
    "uranium-ore": [(-118.116589, 47.874792), (27.666667, -26.416667), (139.983, -20.7833)],
}
# Nearby ordinary patches, chosen from a regular 25-tile scan with seed 42.
DISTRICTS = {"iron-ore": (-50.09592, -5.53185), "coal": (-79.04779, 39.44593),
             "copper-ore": (-70.74036, -34.55037), "crude-oil": (46.70408, 28.64592),
             "uranium-ore": (-117.00703, 46.67185)}
RIDGES = {"himalaya": (87.4167, 28), "alps": (8.9167, 46.3333),
          "andes": (-70, -31.75), "australian-alps": (147.9167, -36.5833),
          "rockies": (-114, 49.1667), "ethiopia": (37, 5.9167)}


def probe(game, package, *, excluded=(), scale=270, seed=42, space_age=False, controls=None):
    if float(scale) != int(scale) or int(scale) not in (
            30, 90, 150, 270, 450, 600, 900, 1800, 2700, 5500):
        raise ValueError("Unsupported map-gen scale")
    regions = [(key, lon, lat, None) for key, (lon, lat) in (CLIMATE | RIDGES).items()]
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
        omit(mods, excluded)
        text = ("return {regions={" + ",".join(sites) + f"}},seed={seed},scale={scale}}}\n")
        (mods / "fe-probe_0.1.0/regions_input.lua").write_text(text)
        map_gen = {"property_expression_names": {
            "fe_02_scale": "fe_scale_" + str(int(scale))}}
        if controls:
            map_gen["autoplace_controls"] = controls
        gen = folder / "map-gen-settings.json"
        gen.write_text(json.dumps(map_gen))
        arguments = ["--no-crash-handler", "--create", folder / "world.zip",
                     "--map-gen-seed", seed, "--map-gen-settings", gen]
        run_factorio(game, config, mods, arguments, "regions")
        out = folder / "script-output"
        report = json.loads((out / "regions.json").read_text())
        if (report["version"] != vector_version(package)
                or (report["expansion"] != "off") != space_age):
            raise RuntimeError("Unexpected mod set")
        for name, *rest in regions:
            for key in ("ore", "tiles"):
                path = out / key / (name + ".txt")
                report["regions"][name][key + "_sha256"] = sha256(path.read_bytes()).hexdigest()
        return report


def check(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def verify(game, package, space_age=False):
    check(vector_version(package) == ATLAS_VERSION, "Expected an Atlas package")

    def read(**options):
        return probe(game, package, space_age=space_age, **options)

    current = read()
    on = current["regions"]
    report = dict(base=current["base"], expansion=current["expansion"],
                  atlas=sha256(package.read_bytes()).hexdigest(), scale=270,
                  windows=len(on), climate={}, ridges={}, cores={}, districts={})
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
        for k in RIDGES:
            check(obs[k]["fe_ridge_bank"] > 0 and obs[k]["cliffs"] > 0, "No ridge at " + k)
            check(not obs[k]["pass_blocks"], "Cliff in reserved crossing at " + k)
        report["ridges"][seed] = {k: obs[k]["cliffs"] for k in RIDGES}

    ordinary = read(excluded={"resources"})["regions"]
    for ore, sites in DEPOSITS.items():
        report["cores"][ore] = []
        for i in range(len(sites)):
            name = f"{ore}-{i}"
            a, b = on[name], ordinary[name]
            check(a["amount"] > b["amount"] and a["count"] > 0, "Missing ore at " + name)
            check(a["tiles_sha256"] == b["tiles_sha256"], "Resource hook changed terrain")
            report["cores"][ore].append([a["count"], a["amount"], b["count"], b["amount"]])
        a, b = on["district-"+ore], ordinary["district-"+ore]
        check(a["amount"] > b["amount"] > 0, "Missing enrichment of ordinary " + ore)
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
    args = parser.parse_args()
    report = verify(args.game.resolve(), args.zip.resolve(), args.space_age)
    args.output.write_text(json.dumps(report, indent=2)+"\n")
