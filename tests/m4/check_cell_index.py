"""Verify every packed native cell word for the atlas-cells profile."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
import tempfile

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(HERE), str(HERE.parent), str(HERE.parent / "m2"),
    str(HERE.parents[1] / "tools"),
]
from check_bounds import is_native_atlas, vector_version
from run_headless_tests import prepare_case, run_factorio
import cell_winding
import vector_model

META_FILE = "cell_meta.json"
ROWS_FILE = "cell_rows.jsonl"
MAX_FIRST = 10


def expected_words(index, width=cell_winding.WIDTH):
    xs = list(range(-180 // width, 180 // width))
    ys = list(range(-90 // width, 90 // width))
    slots = max((len(words) for words in index.values()), default=0)
    if not xs or not ys or not slots:
        raise ValueError("no indexed cell words")
    if slots > cell_winding.SLOTS:
        raise ValueError("too many word slots")
    expected = np.zeros((len(ys), len(xs), slots), dtype=np.int64)
    x0, y0 = xs[0], ys[0]
    for (x, y), words in index.items():
        if not (xs[0] <= x <= xs[-1] and ys[0] <= y <= ys[-1]):
            raise ValueError("cell coordinate outside grid")
        if len(words) > slots:
            raise ValueError("invalid word slot count")
        expected[y - y0, x - x0, :len(words)] = words
    return expected, xs, ys


def _integer(value, label):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or not float(value).is_integer()):
        raise ValueError(f"invalid {label}")
    return int(value)


def parse_rows(text, xs, ys, slots):
    lines = text.splitlines()
    if len(lines) != len(ys):
        raise ValueError(f"expected {len(ys)} rows, got {len(lines)}")
    actual = np.empty((len(ys), len(xs), slots), dtype=np.int64)
    seen = set()
    for line in lines:
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError("invalid JSON row") from exc
        if not isinstance(row, dict) or set(row) != {"y", "values"}:
            raise ValueError("invalid row object")
        y = _integer(row["y"], "row coordinate")
        if y not in ys or y in seen:
            raise ValueError("invalid or duplicate row coordinate")
        seen.add(y)
        values = row["values"]
        if not isinstance(values, list) or len(values) != slots:
            raise ValueError("invalid slot count")
        yi = y - ys[0]
        for slot, column in enumerate(values):
            if not isinstance(column, list) or len(column) != len(xs):
                raise ValueError("invalid column length")
            for xi, value in enumerate(column):
                actual[yi, xi, slot] = _integer(value, "word value")
    if len(seen) != len(ys):
        raise ValueError("partial rows")
    return actual


def compare_words(expected, actual, xs, ys, limit=MAX_FIRST):
    if expected.shape != actual.shape:
        raise ValueError("word shape mismatch")
    indices = np.argwhere(expected != actual)
    first = [
        {
            "x": int(xs[xi]),
            "y": int(ys[yi]),
            "slot": int(slot),
            "expected": int(expected[yi, xi, slot]),
            "actual": int(actual[yi, xi, slot]),
        }
        for yi, xi, slot in indices[:limit]
    ]
    return int(len(indices)), first


def probe_scripts(slots, xs, ys):
    final_fixes = """local t=data.raw['noise-expression'].fe_earth_fine.local_expressions
assert(t and t.ck, "missing atlas-cells locals")
local out={}
for i=0,%d do
  assert(t['word'..i] ~= nil, "missing word"..i)
  out[#out+1]={type="noise-expression",name="qa_key"..i,
    expression=t['word'..i],
    local_expressions={cx='x',cy='y',ck=t.ck}}
end
data:extend(out)
""" % (slots - 1)
    control = """local fields={}
for i=0,%(last)d do fields[#fields+1]="qa_key"..i end
script.on_init(function()
  local s=game.surfaces.nauvis
  helpers.write_file("%(meta)s",helpers.table_to_json({
    base=script.active_mods.base,
    version=script.active_mods["f-earth"],
    expansion=script.active_mods["space-age"] or "off"}),false)
  local rows={}
  for y=%(y0)d,%(y1)d do
    local points={}
    for x=%(x0)d,%(x1)d do points[#points+1]={x,y} end
    local values=s.calculate_tile_properties(fields,points)
    local row={}
    for i=1,#fields do
      local column=values[fields[i]]
      assert(column and #column==#points,"partial "..fields[i])
      row[i]=column
    end
    rows[#rows+1]=helpers.table_to_json({y=y,values=row})
  end
  helpers.write_file("%(rows)s",table.concat(rows,"\\n"),false)
end)
""" % {"last": slots - 1, "meta": META_FILE, "rows": ROWS_FILE,
       "x0": xs[0], "x1": xs[-1], "y0": ys[0], "y1": ys[-1]}
    return final_fixes, control


def run_probe(game, package, slots, xs, ys):
    final_fixes, control = probe_scripts(slots, xs, ys)
    with tempfile.TemporaryDirectory(prefix="fe-cell-index-") as tmp:
        root = Path(tmp)
        script = root / "probe.lua"
        script.write_text(control)
        folder, config, mods = prepare_case(
            root, "cells", game, package, {}, script)
        (mods / "fe-probe_0.1.0" / "data-final-fixes.lua").write_text(
            final_fixes)
        run_factorio(game, config, mods, [
            "--create", str(folder / "world.zip"), "--map-gen-seed", "42",
        ], "cells")
        output = folder / "script-output"
        return (json.loads((output / META_FILE).read_text()),
                (output / ROWS_FILE).read_text())


def uses_shelf_cells(version):
    return is_native_atlas(version) and tuple(map(int, version.split("."))) >= (0, 4, 7)


def verify(game, data, package):
    game, package = Path(game).resolve(), Path(package).resolve()
    archive_version = vector_version(package)
    geometry = vector_model.build_playable_model(
        data, refine_triangles=True, include_geometries=True
    )["coast_references"][1]
    if uses_shelf_cells(archive_version):
        index, _direct, stats = cell_winding.cell_data(geometry, shelf=True)
    else:
        index, _direct, stats = cell_winding.cell_data(geometry)
    expected, xs, ys = expected_words(index)
    slots = expected.shape[2]
    meta, rows = run_probe(game, package, slots, xs, ys)
    if (not isinstance(meta, dict) or not meta.get("base")
            or not meta.get("version")):
        raise ValueError("missing probe versions")
    if meta["version"] != archive_version:
        raise ValueError("loaded f-earth version differs from archive")
    actual = parse_rows(rows, xs, ys, slots)
    mismatches, first = compare_words(expected, actual, xs, ys)
    return {
        "sha256": sha256(package.read_bytes()).hexdigest(),
        "versions": {
            "base": meta["base"],
            "f-earth": meta["version"],
            "expansion": meta.get("expansion", "off"),
        },
        "slots": slots,
        "cells": len(xs) * len(ys),
        "words": int(expected.size),
        "occupied_cells": len(index),
        "indexed_words": int(stats.get("indexed_words", 0)),
        "mismatches": mismatches,
        "first_differences": first,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("game", "data", "zip", "output"):
        parser.add_argument("--" + arg, required=True, type=Path)
    args = parser.parse_args(argv)
    report = verify(args.game, args.data, args.zip)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    if report["mismatches"]:
        raise SystemExit("Cell words differ: inspect the report")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
