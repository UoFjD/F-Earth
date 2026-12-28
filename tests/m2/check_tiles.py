"""Measure final tile masks from a packaged F-Earth build in isolated game data."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

import numpy as np
from scipy import ndimage as ndi
from rasterio.features import rasterize
from rasterio.transform import from_origin

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1] / "tools")]
from run_headless_tests import prepare_case, run_factorio
import earth_source as source

SCALE = 270
WIDTH, HEIGHT = 1088, 736
LON0, LAT0 = 147.33, -42.88


def coordinates(lon, lat):
    longitude = lon if lon >= -30 else lon + 360
    x = round(((longitude - LON0) * SCALE - WIDTH / 2) / 32) * 32
    y = round(((LAT0 - lat) * SCALE - HEIGHT / 2) / 32) * 32
    return x, y


def geometry(mask):
    # Area of fully enclosed islands, continuous water passages and usable sites.
    labels, count = ndi.label(mask, structure=np.ones((3, 3), bool))
    edges = np.unique(np.concatenate((labels[[0, -1]].ravel(),
                                      labels[:, [0, -1]].ravel())))
    sizes = np.bincount(labels.ravel(), minlength=count + 1)
    sizes[edges] = 0
    sizes[0] = 0
    water, _ = ndi.label(~mask)
    east_west = bool((set(water[:, 0]) & set(water[:, -1])) - {0})
    north_south = bool((set(water[0]) & set(water[-1])) - {0})
    centers = ndi.minimum_filter(mask, size=32, mode="constant", cval=0)
    center_ids, _ = ndi.label(centers)
    counts = np.bincount(center_ids.ravel(), minlength=2)
    return dict(largest_sites32=int(max(counts[1:])),
                islands=int((sizes > 0).sum()),
                tiny=int(((sizes > 0) & (sizes <= 8)).sum()),
                sites32=int(centers.sum()), water_ew=east_west, water_ns=north_south)


def layers(path):
    for name in ("land", "lakes"):
        layer = source.load_manifest()["layers"][name]
        archive = source.find_source(path, name, layer)
        yield source.load_polygons(source.verify_source(archive, name, layer), name)


def ground_truth(x, y, land, lakes, *, scale=SCALE, width=WIDTH, height=HEIGHT):
    lon = ((LON0 + (x - .5) / scale + 180) % 360) - 180
    lat = LAT0 - (y - .5) / scale
    transform = from_origin(lon, lat, 1 / scale, 1 / scale)

    def burn(polys):
        return rasterize(((p, 1) for p in polys), out_shape=(height, width),
                         transform=transform, dtype="uint8").astype(bool)

    return burn(land) & ~burn(lakes)


def read_mask(path, *, width=WIDTH, height=HEIGHT):
    result = np.zeros((height, width), dtype=bool)
    lines = path.read_text().splitlines()
    if len(lines) != height:
        raise ValueError("Incomplete sample")
    for row, line in enumerate(lines):
        if line:
            endpoints = list(map(int, line.split(",")))
            if any(x < 0 or x > width for x in endpoints) or any(
                    x >= y for x, y in zip(endpoints, endpoints[1:])):
                raise ValueError("Invalid run endpoints")
            for a, b in zip(endpoints[::2], endpoints[1::2], strict=True):
                result[row, a:b] = True
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("game", "data", "zip", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--maps", type=Path, help="Optional raw 1:1 mask archive")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    regions = json.loads((HERE / "regions.json").read_text())
    windows = {name: coordinates(lon, lat) for name, lon, lat, *_ in regions}
    records = {}
    maps = {}
    polygons = tuple(layers(args.data))
    with tempfile.TemporaryDirectory(prefix="fe-tiles-") as tmp:
        game = args.game.resolve()
        folder, cfg, mods = prepare_case(Path(tmp), "remote", game, args.zip.resolve(),
                                          {"f-earth-scale": SCALE}, HERE / "tiles.lua")
        items = [f'{{key="{name}",x={x},y={y},w={WIDTH},h={HEIGHT},seed={args.seed}}}'
                 for name, (x, y) in windows.items()]
        (mods / "fe-probe_0.1.0/windows.lua").write_text(
            "return {" + ",".join(items) + "}\n", encoding="utf-8")
        save = folder / "map.zip"
        run_factorio(game, cfg, mods, ["--create", save, "--map-gen-seed", args.seed], "create")
        run_factorio(game, cfg, mods, ["--benchmark", save, "--benchmark-ticks",
                                       len(regions) + 12], "sample")
        for name, (x, y) in windows.items():
            actual = read_mask(folder / "script-output" / (name + ".txt"))
            ref = ground_truth(x, y, *polygons)
            records[name] = dict(x=x, y=y, width=WIDTH, height=HEIGHT,
                                 errors=int(np.count_nonzero(actual != ref)),
                                 reference=geometry(ref), actual=geometry(actual))
            maps[name] = actual
            maps[name + "_ref"] = ref
    args.output.write_text(json.dumps(records, indent=2, sort_keys=True) + "\n")
    if args.maps:
        np.savez_compressed(args.maps, **maps)


if __name__ == "__main__":
    main()
