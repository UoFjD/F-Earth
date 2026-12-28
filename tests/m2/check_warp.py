"""Check native, sampled coordinate orientation and world-period invariance."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile

import numpy as np
from check_tiles import LON0, LAT0, prepare_case, run_factorio
from check_shoreline import SITES


def positions(scale):
    rng = np.random.default_rng(711395)
    # Near coasts and around the globe. Explicit samples on the longitude wrap.
    sites = np.asarray(list(SITES.values()))
    lon, lat = (sites[rng.integers(len(sites), size=6000)]
                + rng.uniform(-.6, .6, size=(6000, 2))).T
    x = np.rint(((lon - LON0 + 180) % 360 - 180) * scale).astype(int)
    y = np.rint((LAT0 - lat) * scale).astype(int)
    seam = round((180 - LON0) * scale)
    xx = np.r_[x, rng.integers(-179 * scale, 179 * scale, 6000),
               np.tile(np.arange(seam - 3, seam + 4), 50)]
    yy = np.r_[y, rng.integers(-123 * scale, 10 * scale, 6000),
               np.repeat(rng.integers(-123 * scale, 10 * scale, 50), 7)]
    return np.column_stack((xx, yy))


def evaluate(game, package, points, scale, seed):
    with tempfile.TemporaryDirectory(prefix="fe-warp-") as tmp:
        folder, cfg, mods = prepare_case(
            Path(tmp), "sample", game, package,
            {"f-earth-scale": scale, "f-earth-cut-mode": "auto-symmetric"})
        probe = mods / "fe-probe_0.1.0"
        values = json.dumps(points.tolist(), separators=(",", ":"))
        (probe / "points.lua").write_text("return " + values.replace("[", "{").replace("]", "}"))
        (probe / "control.lua").write_text(f"""
local pts = require("points")
script.on_init(function()
  local s = game.surfaces.nauvis
  assert(s.map_gen_settings.seed == {seed})
  assert(tonumber(s.map_gen_settings.property_expression_names.fe_scale) == {scale})
  local fields = {{"fe_bend_fe_lon", "fe_bend_fe_lat", "fe_earth_fine"}}
  local rows = {{}}
  for first = 1, #pts, 1000 do
    local block = {{}}
    for i = first, math.min(first + 999, #pts) do block[#block + 1] = pts[i] end
    rows[#rows + 1] = helpers.table_to_json(s.calculate_tile_properties(fields, block))
  end
  helpers.write_file("values.txt", table.concat(rows, "\\n"), false)
end)
""")
        run_factorio(game, cfg, mods, ["--create", folder / "world.zip",
                                      "--map-gen-seed", seed], "warp")
        path = folder / "script-output" / "values.txt"
        blocks = [json.loads(line) for line in path.read_text().splitlines()]
        return np.column_stack([np.concatenate([b[k] for b in blocks])
                                for k in ("fe_bend_fe_lon", "fe_bend_fe_lat", "fe_earth_fine")])


def orientation(samples, scale):
    # Forward differences using the requested tile and its east/south neighbours.
    delta = (samples[1:3, :, :2] - samples[0, :, :2]) * [scale, -scale]
    period = 360 * scale
    delta[:, :, 0] = (delta[:, :, 0] + period / 2) % period - period / 2
    return delta[0, :, 0] * delta[1, :, 1] - delta[0, :, 1] * delta[1, :, 0]


def measure(game, package, scale, seed):
    points = positions(scale)
    period = 360 * scale
    groups = [points, points + [1, 0], points + [0, 1]]
    if period <= 180000:
        groups.extend([points + [period, 0], points - [period, 0]])
    else:
        # Two extreme sample columns separated by one period, still in engine range.
        edge = np.column_stack((np.full(len(points), -period // 2), points[:, 1]))
        groups.extend([edge, edge + [period, 0]])
    data = evaluate(game, package, np.vstack(groups), scale, seed).reshape(5, len(points), 3)
    if not (np.isfinite(data).all() and np.isin(data[:, :, 2], [-1, 1]).all()):
        raise ValueError("Missing or invalid native field values")
    repeat = data[:1] if period <= 180000 else data[3:4]
    mismatches = int(np.count_nonzero(np.any(data[3:] != repeat, axis=(0, 2))))
    areas = orientation(data, scale)
    return dict(scale=scale, seed=seed, samples=len(points),
                nonpositive=int(np.count_nonzero(areas <= 0)), min_area=round(float(areas.min()), 5),
                wrap_mode="both" if period <= 180000 else "edge", mismatches=mismatches,
                coord_sha256=hashlib.sha256(data[0, :, :2].astype("<f8").tobytes()).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("game", "zip", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    rows = [measure(args.game.resolve(), args.zip.resolve(), s, seed)
            for s in (30, 270, 450, 5500) for seed in (42, 187452619)]
    result = dict(sha256=hashlib.sha256(args.zip.read_bytes()).hexdigest(), samples=rows)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    if any(r["nonpositive"] or r["mismatches"] for r in rows):
        raise SystemExit("Warp regression: inspect the output for failures")


if __name__ == "__main__":
    main()
