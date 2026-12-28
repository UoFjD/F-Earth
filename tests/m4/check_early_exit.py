"""Cost of deferring a ridge query. Does not reproduce or modify AB tiles."""
from collections import defaultdict
from hashlib import sha256
import argparse
import json
import math
from pathlib import Path
import re
from statistics import median
import sys
import tempfile
from zipfile import ZipFile

from compare_maps import ATLAS, HERE, enable_biomes, geo, prepare_case, programs
sys.path.insert(0, str(HERE.parents[1] / "tools"))
import atlas_climate
import atlas_relief as relief

# First the standard eight-region route, then an intentionally mountainous one.
ROUTES = {
    "mixed": [(151.2,-33.86),(139.76,35.68),(106.83,-6.1),(-82.37,23.12),
              (135,-25),(-150,-20),(130.4,33.6),(18.9,69.7)],
    "mountains": [(87.4167,28),(8.9167,46.3333),(-70,-31.75),(147.9167,-36.5833),
                  (-114,49.1667),(-73.2,-49.4),(43.2,42.8),(-151,63)],
}


def row_index(links):
    """Conservative chunk spans for Atlantic London at 270 tiles per degree."""
    rows = defaultdict(list)
    for i, item in enumerate(links, start=1):
        x, y = zip(item["start"], item["end"])
        reach = .28 + (relief.WARP_TILES + min(46, max(5, item["coefficient"]*270)))/270
        # Include one extra tile of rounding slack in both axes.
        lo = math.floor(((min(x)-reach+.45)*270-1)/32)
        hi = math.floor(((max(x)+reach+.45)*270+1)/32)
        top = math.floor(((51.5-max(y)-reach)*270-1)/32)
        bottom = math.floor(((51.5-min(y)+reach)*270+1)/32)
        for cy in range(top, bottom+1):
            rows[cy].append((lo, hi, i))
    return {cy: [n for interval in sorted(row) for n in interval]
            for cy, row in sorted(rows.items())}


def stage(root, package, ab_dir, links, mode):
    case, _, mods = prepare_case(root, mode, geo.ROOT/"factorio", package, {}, HERE/"early_exit.lua")
    enable_biomes(mods, ab_dir)
    probe = mods/"fe-probe_0.1.0"
    if mode != "native":
        # Keep the full ridge expression available for on-demand queries, but
        # remove its dependency from Tile. Never install this QA mod for play.
        (probe/"data-final-fixes.lua").write_text(
            'data.raw["noise-expression"].fe_ab_ground_heat.expression="fe_ab_heat"\n')
    lines = ['return {mode="'+mode+'",sites={']
    lines.extend(f"{{{x},{y}}}," for route in ROUTES.values() for x, y in route)
    lines.append("},segments={")
    for seg in links:
        x, y = seg["start"]
        dx, dy = seg["end"][0]-x, seg["end"][1]-y
        inverse = 1/(dx*dx+dy*dy)
        lines.append(f"{{{x},{y},{dx},{dy},{inverse},{seg['coefficient']}}},")
    rows = row_index(links)
    lines.append("},rows={")
    lines.extend(f"[{key}]={{"+",".join(map(str,row))+"}," for key,row in rows.items())
    (probe/"thermal_input.lua").write_text("\n".join(lines)+"}}\n")
    path = case/"map.json"
    path.write_text(json.dumps({"property_expression_names":ATLAS}))
    geo.execute(case, "create", ["--verbose","--create",str(case/"world.zip"),
                                  "--map-gen-settings",str(path),"--map-gen-seed","42"])
    return case, programs((case/"create.log").read_text())


def samples(log):
    runs = []
    for stamp, marker in re.findall(r"(?m)^\s*([\d.]+).*?THERMAL_(START|BATCH .+)",log):
        if marker == "START":
            runs.append([])
        else:
            rec = json.loads(marker[6:])
            if (not runs or rec["total"] < 81 or not 0 <= rec["hits"] <= rec["total"]
                    or not 0 <= rec["cooled"] <= 1024 * rec["hits"] or float(stamp) <= last):
                raise ValueError("Invalid generated chunk counters")
            runs[-1].append(dict(rec, elapsed=round(float(stamp)-last,3)))
        last = float(stamp)
    if not runs or any(len(r)!=sum(map(len, ROUTES.values())) for r in runs):
        raise ValueError("Missing thermal batches")
    return runs


def verify(package, data, ab_dir, runs):
    temperature, _ = atlas_climate.load_grids(data)
    rendered, info = relief.compile_relief(data, temperature=temperature)
    with ZipFile(package) as archive:
        if archive.read(package.stem+"/prototypes/generated/relief.lua") != rendered.encode():
            raise ValueError("Snow source and package disagree")
    links = [s for s in relief.select_segments(data) if
             relief.needs_snow(s["start"], s["end"], temperature)]
    if len(links) != info["snow_segments"]:
        raise ValueError("Mismatched source")
    report = dict(sha256=sha256(package.read_bytes()).hexdigest(), scale=270, seed=42,
                  routes=ROUTES, snow_segments=len(links), modes={})
    with tempfile.TemporaryDirectory(prefix="fe-early-") as work:
        cases = {}
        for mode in ("native", "deferred", "indexed"):
            cases[mode], costs = stage(Path(work), package, ab_dir, links, mode)
            report["modes"][mode] = dict(programs=costs, trials=[])
        for mode in [*cases, *reversed(cases)]:
            case = cases[mode]
            try:
                geo.execute(case,"series",["--benchmark",str(case/"world.zip"),
                            "--benchmark-ticks","28","--benchmark-runs",str(runs+1)])
            except Exception:
                print((case/"series.log").read_text()[-1800:], file=sys.stderr)
                raise
            values = samples((case/"series.log").read_text())
            if len(values) != runs+1:
                raise ValueError("Incomplete benchmark")
            report["modes"][mode]["trials"].extend(values[1:])
    return summarize(report)


def summarize(report):
    for mode, results in report["modes"].items():
        index = 0
        for name, route in ROUTES.items():
            chunks = [r[index:index+len(route)] for r in results["trials"]]
            elapsed = [sum(v["elapsed"] for v in batch) for batch in chunks]
            counts = {tuple(sum(v[k] for v in batch) for k in ("total","hits","cooled"))
                      for batch in chunks}
            if len(counts) != 1:
                raise ValueError("Non-repeatable chunk counts")
            total, hits, cooled = counts.pop()
            # on_chunk_generated counts finished chunks only. The engine may
            # partially generate neighbours, so use wall time for this test.
            results[name] = dict(events=total, candidates=hits, outside=total-hits,
                                 cooling_tiles=cooled if mode!="native" else None,
                                 median_s=round(median(elapsed),4))
            index += len(route)
    for name in ROUTES:
        for field in ("events", "candidates"):
            if len({m[name][field] for m in report["modes"].values()}) != 1:
                raise ValueError("Chunk coverage differs between experiments")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("zip","data","ab-dir","output"):
        parser.add_argument("--"+arg, required=True, type=Path)
    parser.add_argument("--runs", type=int, default=1)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("need at least one run")
    result = verify(args.zip.resolve(), args.data, args.ab_dir, args.runs)
    args.output.write_text(json.dumps(result, indent=2)+"\n")
