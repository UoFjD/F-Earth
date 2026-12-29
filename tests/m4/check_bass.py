"""Count wet tiles along one meridian in the actual Pacific Tasmania terrain."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import label

from check_waterways import sample


def measure(game, package):
    west, south, east, north = 145.95, -41.4, 146.75, -38.5
    route = []
    for scale in (32, 64, 128, 256):
        x0 = round((west-147.33)*scale)
        y0 = round((-42.88-north)*scale)
        x = round((146.35-147.33)*scale)
        areas = {"bass": (west, south, east, north)}
        mask, meta = sample(game, package, scale, 42, areas, shelf=True)["bass"]
        components, _ = label(mask == 0)

        def shore(edge):
            ids = components[edge]
            return np.bincount(ids[ids > 0]).argmax()

        top, bottom = shore(0), shore(-1)
        if top == bottom:
            raise ValueError("Connected shores in observation window")
        column = components[:, x-x0]
        a = int(np.where(column == top)[0].max())
        b = int(np.where(column == bottom)[0].min())
        if b <= a:
            raise ValueError("Shore order reversed")
        section = mask[a+1:b, x-x0]
        route.append(dict(tiles_per_degree=scale, x=x, south_y=y0+b, north_y=y0+a,
                          wet_tiles=int((section != 0).sum()), total_between_shores=len(section),
                          distances={k: int((section == i).sum()) for i, k in enumerate(
                              ("land", "coastal_or_water", "deepwater", "ford"))}))
    return dict(version=meta["version"], seed=42, base=meta["base"], layout="Pacific",
                start="Tasmania", ab=False, longitude=146.35, route=route)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--game", required=True, type=Path)
    cli.add_argument("--zip", required=True, type=Path)
    args = cli.parse_args()
    print(json.dumps(measure(args.game.resolve(), args.zip.resolve()), indent=2))
