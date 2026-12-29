"""Check volcanic terrain against actual game tiles, including cold and dry controls."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from check_regions import probe

# Labels for observations only. Geographic controls include a
# hot desert, a cold region and deep ocean, all without a volcanic source.
SITES = {"etna": (14.999, 37.748), "mauna-loa": (-155.608, 19.475),
         "asama": (138.523, 36.406), "bardarbunga": (-17.516, 64.633),
         "semeru": (112.922, -8.108), "popocatepetl": (-98.622, 19.023)}
CONTROLS = {"sahara": (15, 22), "greenland": (-42, 74),
            "ocean": (-145, -15), "spawn": (147.33, -42.88)}


def verify(game, package, ab_dir, *, build=None):
    digest = sha256(package.read_bytes()).hexdigest()
    report = dict(sha256=digest, seed=42, scale=256)
    for name, mods in [("base", None), ("ab", ab_dir)]:
        a, b = {}, {}
        options = dict(windows=SITES | CONTROLS, ab_dir=mods)
        full = probe(game, package, tile_masks=a, **options)
        off = probe(game, package, excluded={"volcanoes"}, tile_masks=b, **options)
        result = {}
        for site, tiles in a.items():
            x, y = full["regions"][site], off["regions"][site]
            volcanic = int((tiles == 2).sum())
            if (x["water"] != y["water"] or np.any((tiles == 3) != (b[site] == 3))
                    or x["temperature"] != y["temperature"]
                    or x["elevation"] != y["elevation"] or np.any(b[site] == 2)):
                raise ValueError(f"{site}: water, elevation or air changed, or stray volcanic tiles")
            if site in CONTROLS:
                if volcanic or x["tiles_sha256"] != y["tiles_sha256"]:
                    raise ValueError(f"Unrelated terrain changed at {site}")
            elif mods:
                if tiles[64, 64] != 2 or volcanic >= tiles.size // 2:
                    raise ValueError(f"Missing or oversized vent at {site}")
            elif x["centre_tile"] != "red-desert-2" or x["tiles_sha256"] == y["tiles_sha256"]:
                raise ValueError(f"Missing base crater at {site}")
            result[site] = dict(centre=x["centre_tile"], volcanic=volcanic,
                                frozen=x["frozen"], water=x["water"], air=x["temperature"],
                                resources=[y["all_resources"], x["all_resources"]])
        report[name] = result
        if mods:
            report["versions"] = {k: full[k] for k in ("version", "base", "alien-biomes",
                                                       "alien-biomes-graphics")}
    if build:
        info = json.loads(build.read_text())
        if info["sha256"] != digest:
            raise ValueError("Build report refers to another package")
        data = info["atlas"]["volcanoes"]
        ids = set(data["gvp_ids"])
        with (Path(__file__).resolve().parents[2] / "data-src/volcanoes.csv").open() as f:
            windows = {n: (float(x), float(y)) for n, x, y, _, _ in list(csv.reader(f))[1:]
                       if int(n) in ids}
        if len(windows) != data["centres"] or not windows:
            raise ValueError("Incomplete GVP catalogue")
        masks = {}
        probe(game, package, ab_dir=ab_dir, windows=windows, tile_masks=masks)
        report["centre_misses"] = [n for n, t in masks.items() if t[64, 64] != 2]
        report["volcanic_tiles"] = {n: int((t == 2).sum()) for n, t in masks.items()}
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("game", "zip", "ab-dir", "output"):
        p.add_argument("--"+arg, type=Path, required=True)
    p.add_argument("--build", type=Path, help="Additionally check all centres in this build report")
    args = p.parse_args()
    result = verify(args.game.resolve(), args.zip.resolve(), args.ab_dir, build=args.build)
    args.output.write_text(json.dumps(result, indent=2)+"\n")
    if result.get("centre_misses"):
        raise SystemExit(f"Inspect water and displaced vents: {result['centre_misses']}")
