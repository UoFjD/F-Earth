"""Revisit 0.2.1 water alerts on real tiles. Fixtures never enter the compiler."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import tempfile

import numpy as np
from scipy import ndimage

from check_tiles import (HERE, LON0, LAT0, ground_truth, layers, prepare_case,
                         read_mask, run_factorio)
import vector_model

# Frozen on the 16384 x 8192 reference grid. Each record is the window (x,y,w,h)
# from blocked_water and one pair of interior cells of the two common waters.
# Alerts 1 and 2 share endpoints but have different permissible detours.
ALERTS = (
    (4269, 519, 107, 82, (4283, 551), (4345, 570)),
    (4250, 529, 129, 81, (4283, 551), (4345, 570)),
    (7039, 736, 165, 70, (7193, 768), (7074, 787)),
    (9045, 1567, 87, 86, (9069, 1591), (9102, 1609)),
    (8379, 1642, 92, 78, (8398, 1661), (8439, 1697)),
    (9724, 1970, 74, 70, (9749, 1997), (9769, 2002)),
    (3714, 2949, 66, 68, (3749, 2953), (3763, 2990)),
    (6258, 4500, 94, 76, (6322, 4523), (6272, 4545)),
)


def window(alert, scale):
    col, row, width, height, a, b = alert

    def east(c):
        lon = c * 360 / 16384 - 180
        return ((lon + 30) % 360 - 30 - LON0) * scale

    def south(r):
        return (LAT0 - (90 - r * 360 / 16384)) * scale

    left, top = math.ceil(east(col)), math.ceil(south(row))
    right, bottom = math.ceil(east(col + width)), math.ceil(south(row + height))
    # Read whole chunks, but never permit a water path through their padding.
    x, y = left // 32 * 32, top // 32 * 32
    w, h = (right - x + 31) // 32 * 32, (bottom - y + 31) // 32 * 32
    crop = np.s_[top-y:bottom-y, left-x:right-x]
    ends = [(round(east(c + .5)) - left, round(south(r + .5)) - top)
            for c, r in (a, b)]
    return x, y, w, h, crop, ends


def connection(land, ends):
    water, _ = ndimage.label(~land)
    a, b = (water[y, x] for x, y in ends)
    if not a or not b:
        return "land_at_endpoint"
    return "open" if a == b else "separated"


def lost_channels(reference, actual, ends):
    """Count disjoint patches of missing water that each reconnect the endpoints."""
    wet, _ = ndimage.label(~actual)
    start, end = (wet[y, x] for x, y in ends)
    if not start or not end or start == end or connection(reference, ends) != "open":
        return 0
    missing, _ = ndimage.label(actual & ~reference)
    first = np.unique(missing[ndimage.binary_dilation(wet == start)])
    last = np.unique(missing[ndimage.binary_dilation(wet == end)])
    return int(np.count_nonzero(np.intersect1d(first, last)))


def sample(root, game, package, polygons, primary, scale, seed):
    case, cfg, mods = prepare_case(root, f"sample-{scale}-{seed}", game,
                                   package, {"f-earth-scale": scale}, HERE / "tiles.lua")
    windows = {f"p{i}": window(a, scale) for i, a in enumerate(ALERTS, 1)}
    items = [f'{{key="{k}",x={x},y={y},w={w},h={h},scale={scale}}}'
             for k, (x, y, w, h, *_) in windows.items()]
    (mods / "fe-probe_0.1.0/windows.lua").write_text(
        "return {" + ",".join(items) + "}\n")
    save = case / "world.zip"
    run_factorio(game, cfg, mods, ["--create", save, "--map-gen-seed", seed], "create")
    run_factorio(game, cfg, mods, ["--benchmark", save, "--benchmark-ticks",
                                   len(items) + 13], "water alerts")
    results = {}
    for name, (x, y, w, h, crop, ends) in windows.items():
        actual = read_mask(case / "script-output" / f"{name}.txt",
                           width=w, height=h)[crop]
        ref = ground_truth(x, y, *polygons, scale=scale, width=w, height=h)[crop]
        source = ground_truth(x, y, *primary, scale=scale, width=w, height=h)[crop]
        results[name] = dict(reference=connection(ref, ends),
                             original_50m=connection(source, ends),
                             actual=connection(actual, ends), cells=actual.size,
                             lost_channels=lost_channels(ref, actual, ends),
                             mask_sha256=sha256(np.packbits(actual)).hexdigest())
    return dict(scale=scale, seed=seed, windows=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("data", "game", "zip", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    polygons = tuple(layers(args.data))
    primary = vector_model._load_parts(args.data, fetch=False)
    with tempfile.TemporaryDirectory(prefix="fe-alerts-") as tmp:
        reports = [sample(Path(tmp), args.game.resolve(), args.zip.resolve(),
                          polygons, primary, s, seed)
                   for s, seed in [(270, 42), (270, 97), (450, 97)]]
    result = dict(sha256=sha256(args.zip.read_bytes()).hexdigest(), samples=reports)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
