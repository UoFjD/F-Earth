"""Compare native and two hybrid coasts. Never install the trial mods in a game."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

import numpy as np
import shapely as sh

from check_shores import compare_masks, SITES
from check_winding import fast_winding, vector_coast, vector_model, winding
from coast_delta import delta_index, lua_index, outer_coast
from compare_maps import (ATLAS, HERE, enable_biomes, geo, identity, measurements,
                          prepare_case, programs, validate)

BENCHMARK = HERE.parent / "m2/benchmark.lua"
ROUTES = {"mixed": None, "shore": list(SITES.values())}


def execute(case, label, command):
    try:
        return geo.execute(case, label, command)
    except subprocess.CalledProcessError as error:
        raise RuntimeError((case/(label+".log")).read_text()[-1800:]) from error


def models(root, source, data, candidate):
    if identity(source) != ("f-earth", "0.4.3") or identity(candidate) != ("f-earth", "0.4.4"):
        raise ValueError("Expected Atlas 0.4.3 and the 0.4.4 vertex build")
    model = vector_model.build_playable_model(data, refine_triangles=True, include_geometries=True)
    land = model["coast_references"][1]
    original = winding(source)
    if original != fast_winding.winding_expression(model["vector_edges"], rebase=True):
        raise ValueError("Atlas ZIP and input geometry differ")
    archives = {"full": (source, None), "vertices": (candidate, None)}
    stats = {}
    for key, base in (("general", sh.simplify(land, 0.35, preserve_topology=True)),
                      ("outer", outer_coast(land, 0.35))):
        edges = vector_coast.winding_edges(base)
        expression = fast_winding.winding_expression(edges, rebase=True)
        out = root / key / source.name
        out.parent.mkdir()
        with ZipFile(source) as src, ZipFile(out, "w", compression=ZIP_DEFLATED) as dst:
            for name in src.namelist():
                payload = src.read(name)
                if name.endswith("/prototypes/generated/earth.lua"):
                    payload = payload.replace(original.encode(), expression.encode())
                dst.writestr(name, payload)
        if winding(out) != expression:
            raise ValueError("Coast replacement failed")
        patches, cells = delta_index(land, base)
        stats[key] = dict(edges=len(edges), polygons=len(base.geoms), cells=len(cells),
                          patches=len(patches), delta_deg2=land.symmetric_difference(base).area)
        archives[key] = (out, None)
        archives[key+"_fix"] = (out, lua_index(patches, cells))
    return archives, stats


def stage(root, label, package, delta, sites, ab_dir):
    case, _, mods = prepare_case(root, label, geo.ROOT/"factorio", package, {}, BENCHMARK)
    enable_biomes(mods, ab_dir)
    probe = mods/"fe-probe_0.1.0"
    if delta:
        (probe/"delta.lua").write_text(delta)
    # Instrument only the temporary copy. Time generation before any map dump.
    script = BENCHMARK.read_text()
    if sites:
        points = json.dumps(sites).replace("[", "{").replace("]", "}")
        script, n = re.subn(r"local sites = .*?}}", "local sites = "+points, script, flags=re.S)
        if n != 1:
            raise ValueError("Missing route")
    for mark, hook in [('log("GEO_START")', "reset()"),
                       ("verify_requests(s, true, bounds)", "report(s, sites)")]:
        if script.count(mark) != 1:
            raise ValueError("Missing timer hook")
        script = script.replace(mark, hook+"\n    "+mark)
    (probe/"mode.lua").write_text("return {capture=false}\n")
    prefix = "local index = " + ('require("delta")' if delta else "nil")
    (probe/"control.lua").write_text(prefix+"\n"+(HERE/"coast_trial.lua").read_text()+"\n"+script)
    settings = case/"settings.json"
    settings.write_text(json.dumps({"property_expression_names": ATLAS}))
    execute(case, "create", ["--verbose", "--create", str(case/"start.zip"),
                             "--map-gen-settings", str(settings), "--map-gen-seed", "42"])
    return dict(sha256=sha256(package.read_bytes()).hexdigest(), version=identity(package)[1],
                programs=programs((case/"create.log").read_text()), runs=[])


def run(case, record, runs, *, capture=False):
    if capture:
        (case/"mods/fe-probe_0.1.0/mode.lua").write_text("return {capture=true}\n")
    execute(case, "series", ["--benchmark", str(case/"start.zip"),
                             "--benchmark-ticks", "20", "--benchmark-runs", str(runs)])
    log = (case/"series.log").read_text()
    meta, samples = measurements(log, runs)
    validate(meta, "fe", record["version"], True, 42)
    if record.setdefault("map", meta) != meta:
        raise ValueError("Map settings changed")
    stats = [json.loads(s) for s in re.findall(r"BAND (.+)", log)]
    if len(stats) != runs or any(s != record.setdefault("changes", stats[0]) for s in stats):
        raise ValueError("Inconsistent delta counts")
    if stats[0]["chunks"] != (648 if "_fix-" in case.name else 0):
        raise ValueError("Missing or unexpected chunk corrections")
    if not capture:
        record["runs"].extend(samples)


def read(folder, part):
    folder = folder/"script-output"
    rows = (folder/f"area{part}.txt").read_text().splitlines()
    grid = np.asarray([line.split(",") for line in rows])
    if grid.shape != (288, 288):
        raise ValueError("Truncated capture")
    entities = (folder/f"entity{part}.txt").read_text().splitlines()
    return np.char.startswith(grid, "1"), grid, set(entities)


def compare(before, after):
    summary, items = Counter(), []
    for n in range(1, 9):
        a, tiles, old = read(before, n)
        b, other, new = read(after, n)
        diff = compare_masks(a, b)
        row = dict(tiles=a.size, wet=diff["changed"], dry_to_wet=int((b & ~a).sum()),
                   wet_to_dry=int((a & ~b).sum()), off=diff["away_from_coast"],
                   topo=int(bool(diff["connectivity"])), terrain=int((tiles != other).sum()),
                   extra=len(new-old), lost=len(old-new))
        for label, entries in [("extra", new-old), ("lost", old-new)]:
            row.update(Counter(label+"_"+e.split(",")[0] for e in entries))
        summary.update(row)
        items.append(dict(row, routes=diff["connectivity"]))
    return dict(summary=summary, items=items)


def experiment(root, args):
    packages, stats = models(root, args.baseline, args.data, args.candidate)
    results = {}
    for route, sites in ROUTES.items():
        for name, (package, delta) in packages.items():
            key = name+"-"+route
            print("Preparing", key, flush=True)
            results[key] = stage(root, key, package, delta, sites, args.ab_dir)
    # No extra warm-up. The two unrepaired approximations are controls for
    # the map comparison only. Alternate launch order to reduce clock bias.
    order = [k for k in results if not k.startswith(("general-", "outer-"))]
    for sequence in (order, reversed(order)):
        for key in sequence:
            run(root/key, results[key], args.runs)
            print(key, [s["chunks_s"] for s in results[key]["runs"]], flush=True)
    for key, record in results.items():
        if record["runs"]:
            record["median_chunks_s"] = round(median(s["chunks_s"] for s in record["runs"]), 2)
        run(root/key, record, 1, capture=True)
        base = "full-"+key.split("-")[1]
        if key != base:
            record["map_difference"] = compare(root/base, root/key)
    return dict(models=stats, order=order, reverse_second=True, results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("baseline", "candidate", "data", "ab-dir", "output"):
        parser.add_argument("--"+option, type=Path, required=True)
    parser.add_argument("--runs", type=int, default=2)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    with tempfile.TemporaryDirectory(prefix="fe-coast-") as tmp:
        result = experiment(Path(tmp), args)
    args.output.write_text(json.dumps(result, indent=2)+"\n")
