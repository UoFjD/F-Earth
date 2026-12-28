"""Measure near-straight coast runs in eight fixed remote windows, 450 tiles/degree."""
import argparse
import hashlib
import json
import shutil
from pathlib import Path
import tempfile

import numpy as np
from rasterio.features import shapes
from scipy import ndimage

from check_tiles import HERE, LON0, LAT0, prepare_case, run_factorio, read_mask

SCALE, WIDTH, HEIGHT = 450, 768, 480
# Only used by the evaluator after compilation. These windows cover a range
# of shapes and include known problem cases. They are not a blind test set.
SITES = {"jp": (135.02, 34.63), "bc": (-125.22, 49.52), "it": (15.87, 43.63),
         "gl": (-23.75, 73.04), "bass": (146.2, -40.81), "id": (120.2, -8.6),
         "cook": (174.38, -41.17), "carib": (-62.1, 16.3)}


def departures(land):
    """Greatest perpendicular deviation from each 96-step shoreline chord."""
    rows, cols = land.shape
    for geom, _ in shapes(land.astype("uint8"), mask=land, connectivity=4):
        for ring in geom["coordinates"]:
            vertices = np.asarray(ring, dtype=np.int32)
            delta = np.diff(vertices, axis=0)
            lengths = np.abs(delta).sum(axis=1)
            if lengths.sum() < 128:
                continue
            # Polygonization collapses straight runs. Restore one point per tile edge.
            index = np.repeat(np.arange(len(lengths)), lengths)
            steps = np.arange(len(index)) - (lengths.cumsum() - lengths)[index]
            points = vertices[index] + np.sign(delta[index]) * steps[:, None]
            inside = ((points[:, 0] > 0) & (points[:, 0] < cols)
                      & (points[:, 1] > 0) & (points[:, 1] < rows))
            # Remove any chord touching an artificial crop boundary.
            keep = ndimage.minimum_filter1d(inside, size=97, mode="wrap")
            if not keep.any():
                continue
            a = np.roll(points, 48, axis=0)[keep]
            d = np.roll(points, -48, axis=0)[keep] - a
            maxima = np.zeros(len(a))
            for k in range(-47, 48):
                r = np.roll(points, k, axis=0)[keep] - a
                maxima = np.maximum(maxima, abs(r[:, 0] * d[:, 1] - r[:, 1] * d[:, 0]))
            length = np.hypot(d[:, 0], d[:, 1])
            yield maxima[length > 0] / length[length > 0]


def counts(mask):
    values = list(departures(mask))
    distances = np.concatenate(values) if values else np.empty(0)
    return {"samples": len(distances), "within3": int(np.sum(distances <= 3)),
            "within5": int(np.sum(distances <= 5))}


def measure(game, package, seed, short_only=False):
    with tempfile.TemporaryDirectory(prefix="fe-shape-") as tmp:
        case, cfg, mods = prepare_case(Path(tmp), "remote", game, package,
                                       {"f-earth-scale": SCALE}, HERE / "tiles.lua")
        if short_only:
            shutil.copyfile(HERE / "short_coast.lua", mods / "fe-probe_0.1.0/data.lua")
        windows = []
        for key, (lon, lat) in SITES.items():
            x = round((((lon + 30) % 360 - 30 - LON0) * SCALE - WIDTH / 2) / 32) * 32
            y = round(((LAT0 - lat) * SCALE - HEIGHT / 2) / 32) * 32
            windows.append(f'{{key="{key}",x={x},y={y},w={WIDTH},h={HEIGHT},scale={SCALE},seed={seed}}}')
        (mods / "fe-probe_0.1.0/windows.lua").write_text(
            "return {" + ",".join(windows) + "}\n")
        save = case / "world.zip"
        run_factorio(game, cfg, mods, ["--create", save, "--map-gen-seed", seed], "create")
        run_factorio(game, cfg, mods, ["--benchmark", save, "--benchmark-ticks",
                                      len(windows) + 13], "shoreline")
        return {key: read_mask(case / "script-output" / f"{key}.txt",
                               width=WIDTH, height=HEIGHT) for key in SITES}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("game", "zip", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--maps", type=Path, help="Optional 1:1 water/land arrays")
    parser.add_argument("--short-only", action="store_true",
                        help="0.2.1 only: superimpose a temporary short-wavelength warp")
    args = parser.parse_args()
    masks = measure(args.game.resolve(), args.zip.resolve(), args.seed, args.short_only)
    sites = {key: counts(mask) for key, mask in masks.items()}
    total = {k: sum(row[k] for row in sites.values()) for k in ("samples", "within3", "within5")}
    if not total["samples"]:
        raise RuntimeError("No usable coastlines")
    report = dict(sha256=hashlib.sha256(args.zip.read_bytes()).hexdigest(), seed=args.seed,
                  short_only=args.short_only, scale=SCALE, width=WIDTH, height=HEIGHT, sites=sites, total=total)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    if args.maps:
        np.savez_compressed(args.maps, **masks)


if __name__ == "__main__":
    main()
