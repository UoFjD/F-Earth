"""Probe the two archived winding programs at individual binary32 boundaries."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile

import numpy as np
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1] / "tools")]
from check_bounds import is_native_atlas, vector_version
from run_headless_tests import prepare_case, run_factorio
import fast_winding
import vector_coast
import vector_model


def winding(package):
    with ZipFile(package) as archive:
        lua = archive.read(f"{package.stem}/prototypes/generated/earth.lua").decode()
    prefix = "vector_winding = "
    (line,) = (line.strip() for line in lua.splitlines() if line.strip().startswith(prefix))
    return json.loads(line[len(prefix):].removesuffix(","))


def neighbors(x):
    return np.column_stack((np.nextafter(x, np.float32(-np.inf)), x,
                            np.nextafter(x, np.float32(np.inf))))


def samples(edges):
    # Match the *reference* export, including decimal rounding before conversion.
    coords = np.array([[float(f"{v:.11f}") for v in e] for e in edges], dtype="f")
    vertices = np.unique(coords.reshape(-1, 2), axis=0)
    xx, yy = map(neighbors, vertices.T)
    corners = np.column_stack((np.repeat(xx, 3, axis=1).ravel(),
                               np.tile(yy, (1, 3)).ravel()))
    x0, y0, _, y1 = coords.T
    slope = np.array([float(f"{(b-a)/(d-c):.12f}") for a, c, b, d in edges], dtype="f")
    rng = np.random.default_rng(99841)
    interior = []
    for _ in range(3):
        y = y0 + (y1 - y0) * rng.random(len(edges)).astype("f")
        x = x0 + (y - y0) * slope
        interior.append(np.column_stack((neighbors(x).ravel(), np.repeat(y, 3))))
    return corners, np.concatenate(interior)


def batches(points):
    # MapPosition has 8 fractional bits. Shift each axis by a power of two,
    # using a separate scale near zero. Check the recovered coordinates in-game.
    _, exponents = np.frexp(points)
    shifts = 15 + 7 * ((np.maximum(0, 1 - exponents) + 6) // 7)
    for pair in np.unique(shifts, axis=0):
        indices = np.flatnonzero((shifts == pair).all(axis=1))
        scale = [2 ** int(i) for i in pair]
        encoded = points[indices].astype(float) * scale
        if np.abs(encoded).max() >= 2**23 or (encoded * 256 % 1).any():
            raise ValueError("Coordinates do not fit fixed point")
        yield indices, encoded, scale


def archive_family(baseline_package=None, candidate_package=None):
    packages = [Path(path) for path in (baseline_package, candidate_package)
                if path is not None]
    if not packages:
        return False
    families = [is_native_atlas(vector_version(path)) for path in packages]
    if any(native != families[0] for native in families):
        raise ValueError("Cannot compare mixed legacy and Atlas archives")
    return families[0]


def probe(game, package, reference, candidate, points, scale, atlas=False):
    with tempfile.TemporaryDirectory(prefix="fe-winding-") as tmp:
        overrides = {} if atlas else {
            "f-earth-lat-north": 90.0, "f-earth-lat-south": -90.0}
        folder, cfg, mods = prepare_case(
            Path(tmp), "test", game, package, overrides)
        qa = mods / "fe-probe_0.1.0"
        if atlas:
            locals_a = locals_b = (
                'local_expressions={u="qa_x",v="qa_y",fe_lat0="0",'
                'fe_ymin="-90",fe_ymax="90",fe_scale="1"}')
        else:
            locals_a = 'local_expressions={fe_lon="qa_x",fe_lat="qa_y"}'
            locals_b = 'local_expressions={u="qa_x",v="qa_y"}'
        # One native evaluation of each real winding expression, bypassing only
        # the coordinate warp. Raw signed counts expose even same-sign errors.
        script = """
data:extend({
  {type="noise-expression",name="qa_x",expression="x / %d"},
  {type="noise-expression",name="qa_y",expression="y / %d"},
  {type="noise-expression",name="qa_a",expression=%s,
   %s},
  {type="noise-expression",name="qa_b",expression=%s,
   %s}
})
""" % (*scale, json.dumps(reference), locals_a, json.dumps(candidate), locals_b)
        if atlas:
            # The indexed compiler keeps its lookup columns local to the
            # actual candidate's fine field. Preserve all of those helpers,
            # replacing only the coordinates and global bounds above.
            script += """
local p = data.raw["noise-expression"]
local locals = p.qa_b.local_expressions
-- These are synthetic geographic points, not positions on the actual
-- projected surface. Keep the unwrapped longitude in their own frame.
locals.fe_lon_raw = "qa_x"
for key, value in pairs(p.fe_earth_fine.local_expressions) do
  if key ~= "vector_winding" and locals[key] == nil then locals[key] = value end
end
"""
        (qa / "data-final-fixes.lua").write_text(script)
        values = json.dumps(points.tolist(), separators=(",", ":"))
        (qa / "points.lua").write_text("return " + values.replace("[", "{").replace("]", "}"))
        (qa / "control.lua").write_text(r"""
local p = require("points")
script.on_init(function()
  local s = game.surfaces.nauvis
  local rows = {}
  for i = 1, #p, 1000 do
    local block = {}
    for j = i, math.min(i+999, #p) do block[#block+1] = p[j] end
    rows[#rows+1] = helpers.table_to_json(s.calculate_tile_properties(
      {"qa_x", "qa_y", "qa_a", "qa_b"}, block))
  end
  helpers.write_file("rows.txt", table.concat(rows, "\n"))
end)
""")
        run_factorio(game, cfg, mods, ["--create", folder / "world.zip",
                                      "--map-gen-seed", 42], "winding")
        path = folder / "script-output" / "rows.txt"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        return np.column_stack([np.concatenate([r[k] for r in rows])
                                for k in ("qa_x", "qa_y", "qa_a", "qa_b")])


def mismatch_stats(edges, points, corner_count, results):
    bad = np.flatnonzero(results[:, 0] != results[:, 1])
    vertex_mismatches = int(np.count_nonzero(bad < corner_count))
    land_mismatches = int(np.count_nonzero(
        (results[:, 0] > 0) != (results[:, 1] > 0)))
    max_offset = 0.0
    if len(bad):
        vertices = np.asarray(
            [(float(edge[0]), float(edge[1])) for edge in edges]
            + [(float(edge[2]), float(edge[3])) for edge in edges],
            dtype=np.float64).reshape(-1, 2)
        if len(vertices):
            wrapped = np.vstack((vertices + [-360.0, 0.0], vertices,
                                 vertices + [360.0, 0.0]))
            sampled = np.asarray(points, dtype=np.float32).astype(np.float64)[bad]
            distances, _ = cKDTree(wrapped).query(sampled, p=np.inf)
            max_offset = float(distances.max())
    return {
        "mismatches": int(len(bad)),
        "vertex_mismatches": vertex_mismatches,
        "edge_mismatches": int(len(bad) - vertex_mismatches),
        "land_mismatches": land_mismatches,
        "max_vertex_offset_deg": max_offset,
    }, bad


def compare(game, package, reference, candidate, edges, *, baseline_package=None):
    atlas = archive_family(baseline_package, package)
    canonical = (fast_winding.winding_expression(edges, rebase=True)
                 if atlas else vector_coast.winding_expression(edges))
    if canonical != reference:
        raise ValueError("Reference ZIP does not match the rebuilt shoreline")
    corners, interior = samples(edges)
    points = np.vstack((corners, interior))
    results = np.full((len(points), 2), np.nan)
    for indices, encoded, scale in batches(points):
        kwargs = {"atlas": True} if atlas else {}
        row = probe(game, package, reference, candidate, encoded, scale, **kwargs)
        if not np.array_equal(row[:, :2].astype("f"), points[indices]):
            raise ValueError("Engine coordinates lost precision or samples")
        results[indices] = row[:, 2:]
    if not np.isfinite(results).all() or np.unique(results[:, 0]).size < 2:
        raise ValueError("Missing or degenerate winding samples")
    stats, bad = mismatch_stats(edges, points, len(corners), results)
    return dict(edges=len(edges), vertex_samples=len(corners),
                edge_samples=len(interior), **stats,
                first=None if not len(bad) else dict(xy=points[bad[0]].tolist(),
                                                     counts=results[bad[0]].tolist()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("data", "game", "baseline", "candidate", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    edges = vector_model.build_playable_model(args.data, refine_triangles=True)["vector_edges"]
    result = compare(args.game.resolve(), args.candidate.resolve(),
                     winding(args.baseline), winding(args.candidate), edges,
                     baseline_package=args.baseline.resolve())
    result.update(baseline_sha256=sha256(args.baseline.read_bytes()).hexdigest(),
                  candidate_sha256=sha256(args.candidate.read_bytes()).hexdigest())
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    if result["mismatches"]:
        raise SystemExit("Winding differs, inspect the report")


if __name__ == "__main__":
    main()
