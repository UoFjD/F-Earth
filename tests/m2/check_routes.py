"""Test-only local crossing checks. No coordinates or routes are mod inputs."""
import argparse
from collections import deque
import json
from pathlib import Path
import tempfile

import fiona
import numpy as np
from scipy import ndimage as ndi
import shapely as sh

from check_tiles import (coordinates, read_mask, HERE, HEIGHT, LAT0, LON0,
                         SCALE, WIDTH, prepare_case, run_factorio)
import earth_source


def grid(center):
    x, y = coordinates(*center)
    return np.meshgrid(LON0 + (x + np.arange(WIDTH)) / SCALE,
                       LAT0 - (y + np.arange(HEIGHT)) / SCALE)


def connected(labels, a, b):
    return bool((set(labels[a]) & set(labels[b])) - {0})


def rectangle(lon, lat, cx, cy, radius):
    return (abs(lon - cx) < radius) & (abs(lat - cy) < radius)


def minimum_fill(dry, start, end):
    """Minimum water cells on a cardinal path, allowing turns at no cost."""
    queue = deque(zip(*np.nonzero(start & dry)))
    distance = np.full(dry.shape, dry.size)
    distance[start & dry] = 0
    while queue:
        y, x = queue.popleft()
        if end[y, x] and dry[y, x]:
            return int(distance[y, x])
        for i, j in ((y, x-1), (y, x+1), (y-1, x), (y+1, x)):
            if 0 <= i < len(dry) and 0 <= j < dry.shape[1]:
                new = distance[y, x] + int(not dry[i, j])
                if new < distance[i, j]:
                    distance[i, j] = new
                    if dry[i, j]:
                        queue.appendleft((i, j))
                    else:
                        queue.append((i, j))
    return None


def akashi(mask):
    regions = json.loads((HERE / "regions.json").read_text())
    center = next((x, y) for name, x, y, *_ in regions if name == "japan")
    lon, lat = grid(center)
    # Both sides of the neck must exist. A vanished island is not a success.
    rows = (lat[:, 0] > 34.48) & (lat[:, 0] < 34.73)
    cols = (lon[0] > 134.89) & (lon[0] < 135.15)
    dry, lon, lat = (a[rows][:, cols] for a in (mask, lon, lat))
    west = rectangle(lon, lat, 134.93, 34.60, .021)
    east = rectangle(lon, lat, 135.11, 34.57, .021)
    south = rectangle(lon, lat, 134.96, 34.52, .02)
    north = rectangle(lon, lat, 135.02, 34.69, .021)
    land, _ = ndi.label(dry, structure=np.ones((3, 3), bool))
    water, _ = ndi.label(~dry)
    banks = bool(dry[south].any() and dry[north].any())
    return dict(both_banks=banks, land_link=connected(land, south, north),
                water_link=connected(water, east, west),
                minimum_fill=minimum_fill(dry, south, north))


SUEZ = (32.45, 30.60)
RIVER_HASH = "ded71b01870855ccfe19b51f2ec14c9bb48fae23c0e9f3c11974d426433b5c38"


def suez(mask):
    lon, lat = grid(SUEZ)
    rows = (lat[:, 0] > 29.70) & (lat[:, 0] < 31.50)
    cols = (lon[0] > 31.90) & (lon[0] < 32.95)
    dry, lon, lat = (a[rows][:, cols] for a in (mask, lon, lat))
    north = rectangle(lon, lat, 32.35, 31.41, .045)
    south = rectangle(lon, lat, 32.65, 29.78, .07)
    west = rectangle(lon, lat, 32.04, 30.70, .04)
    east = rectangle(lon, lat, 32.75, 30.65, .04)
    land, _ = ndi.label(dry, structure=np.ones((3, 3), bool))
    water, _ = ndi.label(~dry)
    return dict(land_link=connected(land, west, east),
                water_link=connected(water, north, south),
                both_seas=bool((~dry[north]).any() and (~dry[south]).any()))


def line_segments(path):
    earth_source.verify_source(path, "centerlines", {"sha256": RIVER_HASH})
    lines, classes = [], set()
    with fiona.open("zip://" + str(path.resolve())) as data:
        for row in data:
            if row.properties.get("name") == "Suez Canal":
                classes.add(row.properties.get("featurecla"))
                lines.extend(sh.get_parts(sh.geometry.shape(row.geometry)))
    if len(classes) != 2:
        raise ValueError("Incomplete Suez Canal input")
    segments = []
    for line in lines:
        coords = list(line.coords)
        segments.extend(zip(coords, coords[1:]))
    return segments


def snapped(segments, terrain):
    # Diagnostic only. Extend endpoints to sea components touching the outer
    # sample boundary. This never changes model fitting or any installable zip.
    lon, lat = grid(SUEZ)
    water, _ = ndi.label(~terrain)
    outside = np.unique(np.r_[water[:, 0], water[:, -1], water[0], water[-1]])
    wet = np.isin(water, outside[outside > 0])
    interior = ndi.minimum_filter(wet, size=9, mode="constant", cval=0)
    sx, sy = lon[interior], lat[interior]
    coords = [point for segment in segments for point in segment]
    additions = []
    if not len(sx):
        raise ValueError("No water connected to window boundary")
    for op in (min, max):
        a, b = op(coords, key=lambda point: point[1])
        distance = np.hypot(sx - a, sy - b)
        nearest = distance.argmin()
        if distance[nearest] > .3:
            raise ValueError("No nearby sea outlet")
        additions.append(((a, b), (float(sx[nearest]), float(sy[nearest]))))
    return additions


def probe_only(segments):
    # Temporary data-stage probe uses capsule distance to continuous
    # segments. Constant four-tile radius is for this isolated comparison.
    expressions, terms = [], []
    for i, ((x0, y0), (x1, y1)) in enumerate(segments):
        dx, dy = x1 - x0, y1 - y0
        ex = f"(fe_lon - {x0:.12f})"
        ey = f"(fe_lat - {y0:.12f})"
        u = f"pv{i}"
        factor = (f"clamp(({ex} * ({dx:.12f}) + {ey} * ({dy:.12f}))"
                  f" / {dx * dx + dy * dy:.16f}, 0, 1)")
        expressions.append(f'e.local_expressions.{u} = "{factor}"')
        a = f"({ex} - {u} * ({dx:.12f}))"
        b = f"({ey} - {u} * ({dy:.12f}))"
        terms.append(f"({a} * {a} + {b} * {b})")
    while len(terms) > 1:
        terms = [f"min({terms[i]}, {terms[i+1]})" if i+1 < len(terms) else terms[i]
                 for i in range(0, len(terms), 2)]
    return '\n'.join([
        'local e = data.raw["noise-expression"].fe_natural_elevation',
        'e.local_expressions = e.local_expressions or {}',
        *expressions,
        f'e.expression = "min(" .. e.expression .. ", if({terms[0]} * fe_scale * fe_scale < 16, -4, 2.5))"',
    ])


def sample(game, package, segments=()):
    with tempfile.TemporaryDirectory(prefix="fe-canal-") as tmp:
        folder, cfg, mods = prepare_case(Path(tmp), "canal", game, package,
                                         {"f-earth-scale": SCALE}, HERE / "tiles.lua")
        probe = mods / "fe-probe_0.1.0"
        x, y = coordinates(*SUEZ)
        definition = f'{{key="suez",x={x},y={y},w={WIDTH},h={HEIGHT}}}'
        (probe / "windows.lua").write_text("return {" + definition + "}\n")
        if segments:
            (probe / "data.lua").write_text(probe_only(segments) + "\n")
        save = folder / "state.zip"
        run_factorio(game, cfg, mods, ["--create", save, "--map-gen-seed", 42], "create")
        run_factorio(game, cfg, mods, ["--benchmark", save, "--benchmark-ticks", 13], "suez")
        return read_mask(folder / "script-output/suez.txt")


def run_suez(game, package, path, save_maps=None):
    natural = sample(game, package)
    route = line_segments(path)
    exits = snapped(route, natural)
    raw = sample(game, package, route)
    extended = sample(game, package, route + exits)
    if save_maps is not None:
        np.savez_compressed(save_maps, natural=natural, centerline=raw, connected=extended)
    result = dict(natural=suez(natural), centerline=suez(raw), connected=suez(extended),
                  segments=len(route), extra_segments=len(exits),
                  extension_tiles=[round(sh.LineString(pair).length * SCALE, 1) for pair in exits])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maps", type=Path, required=True, help="From check_tiles.py --maps")
    parser.add_argument("--game", type=Path)
    parser.add_argument("--zip", type=Path)
    parser.add_argument("--rivers", type=Path, help="Optional 10m centerlines for the Suez probe")
    parser.add_argument("--canal-maps", type=Path, help="Optional archive of three test masks")
    args = parser.parse_args()
    if args.canal_maps and not args.rivers:
        parser.error("--canal-maps requires --rivers")
    with np.load(args.maps) as data:
        result = dict(akashi=dict(reference=akashi(data["japan_ref"]),
                                  actual=akashi(data["japan"])))
    if args.rivers:
        if not args.game or not args.zip:
            parser.error("--rivers requires --game and --zip")
        result["suez_probe"] = run_suez(args.game.resolve(), args.zip.resolve(),
                                        args.rivers, args.canal_maps)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
