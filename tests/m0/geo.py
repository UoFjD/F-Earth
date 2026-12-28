"""Serial Factorio benchmark for multilevel Natural Earth fits."""
import argparse
from collections import defaultdict, Counter
import json
from pathlib import Path
import re
import subprocess
import time

import numpy as np
from run import ROOT, HERE, balanced, make_mod


def emit(terms, n, path, isolate=True):
    if not 1 <= n <= len(terms):
        raise ValueError("Requested term count outside fitted range")
    factors, rows = {}, defaultdict(list)

    def tent(axis, pos, h):
        key = f"f{axis}{pos}_{h}"
        if key not in factors:
            dist = f"abs({axis} - {pos})"
            if axis == "u" and pos == 0:
                dist = "min(u,8192-u)"
            factors[key] = f"max(0, 1 - {dist} / {h})"
        return key

    for x, y, step, c in terms[:n]:
        h = int(step)
        rows[tent("v", int(y), h)].append(f"({c:.9g}) * {tent('u', int(x), h)}")
    expr = balanced([f"{key} * {balanced(values)}" for key, values in rows.items()])
    local = ',\n'.join(f'{k}="{v}"' for k, v in factors.items())
    path.write_text(f"""
data:extend({{{{
  type="noise-expression", name="fe_geo",
  local_expressions={{
    u="((327.33 + x / 450) * 8192 / 360) % 8192",
    v="(132.88 + y / 450) * 8192 / 360",
    {local}
  }},
  expression="clamp(({expr}) * 3, -10, 10)"
}}}})
local props = data.raw.planet.nauvis.map_gen_settings.property_expression_names
props.elevation = "fe_geo"
"""+ ('props.starting_resources_lake_mask = "1"\n' if isolate else ''))
    return dict(terms=n, factors=len(factors), rows=len(rows), lua_bytes=path.stat().st_size,
                levels=dict(Counter(map(int, terms[:n, 2]))))


def execute(work, label, args):
    logfile = work / (label + ".log")
    rss = work / (label + ".rss")
    cmd = ["/usr/bin/time", "-f", "%M", "-o", str(rss),
           str(ROOT / "factorio/bin/x64/factorio"), "-c", str(work / "config.ini"),
           "--mod-directory", str(work / "mods"), *args]
    start = time.monotonic()
    with logfile.open("w") as f:
        subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, check=True, timeout=180)
    elapsed = time.monotonic() - start
    log = logfile.read_text()
    if "GEO" in log and label == "bench":
        marks = list(map(float, re.findall(r"(?m)^\s*([\d.]+).*GEO_(?:START|BATCH)", log)))
        if len(marks) != 9:
            raise ValueError("missing batches")
        chunks = int(re.search(r"GEO_COUNT (\d+)", log)[1])
        return dict(batch_s=np.diff(marks).round(3).tolist(), chunks=chunks,
                    chunks_s=round(chunks/(marks[-1]-marks[0]), 1),
                    bench_kib=int(rss.read_text()))
    if label == "bench":
        raise ValueError("missing benchmark logs")
    result = {label+"_s":round(elapsed,3), label+"_kib":int(rss.read_text())}
    if label == "create":
        result["init_s"] = float(re.search(r"([\d.]+) Factorio initialised",log)[1])
    return result


def trial(terms, mode, work, ab, result):
    mod = work / "mods/fe-probe"
    make_mod(mod, "base")
    (mod/"control.lua").write_bytes((HERE/"geo.lua").read_bytes())
    (work/"config.ini").write_text(f"[path]\nread-data={ROOT}/factorio/data\nwrite-data={work}\n")
    if mode == "alien":
        for name in ["alien-biomes_0.8.1.zip","alien-biomes-graphics_0.8.0.zip"]:
            (mod.parent/name).symlink_to((ab/name).resolve(strict=True))
    elif mode != "base":
        result.update(emit(terms, int(mode.lstrip("er")), mod/"data.lua", not mode.startswith("e")))
        if mode.startswith("r"):
            # Retain the prototype itself, but leave the planet completely vanilla.
            path = mod / "data.lua"
            path.write_text(path.read_text().split("local props =")[0])
            result["lua_bytes"] = path.stat().st_size
    save = str(work/"world.zip")
    result.update(execute(work,"create",["--create",save,"--map-gen-seed","42"]))
    if mode == "alien" and "Loading mod alien-biomes 0.8.1" not in (work/"create.log").read_text():
        raise ValueError("Alien Biomes not loaded")
    result.update(execute(work,"bench",["--benchmark",save,"--benchmark-ticks","20"]))
    result.update(execute(work,"preview",["--generate-map-preview",str(work/"preview.png"),
                  "--map-preview-size","512","--map-preview-offset","1742,-4059","--map-gen-seed","42"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("data",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("modes",nargs="+")
    parser.add_argument("--resume", action="store_true", help="reuse completed samples with the same inputs")
    parser.add_argument("--round", type=int, help="run only this zero-based round")
    parser.add_argument("--runs",type=int,default=1)
    parser.add_argument("--ab",type=Path,default=Path.home()/".local/opt/factorio-space-age-2.1/mods")
    args = parser.parse_args()
    if args.runs < 1 or any(not re.fullmatch(r"base|alien|[er]?[1-9][0-9]*", m) for m in args.modes):
        parser.error("Specify positive repetitions and base, alien, N, eN, or rN modes")
    terms = np.load(args.data / "terms.npy", mmap_mode="r")
    out = args.out.resolve()
    out.mkdir(exist_ok=args.resume)
    done = set()
    if args.resume and (out/"metrics.jsonl").is_file():
        for line in (out/"metrics.jsonl").read_text().splitlines():
            item = json.loads(line)
            done.add((item["run"],item["mode"]))
    modes = args.modes
    with (out/"metrics.jsonl").open("a") as f:
        for run in range(args.runs):
            for mode in modes:
                if (run, mode) in done or args.round is not None and args.round != run:
                    continue
                work = out / f"{run}-{mode}"
                if work.exists():
                    work.rename(work.with_suffix(f".partial-{time.time_ns()}"))
                result = dict(mode=mode, run=run)
                try:
                    trial(terms,mode,work,args.ab,result)
                except (subprocess.SubprocessError, ValueError) as exc:
                    result["failure"] = str(exc)
                print(json.dumps(result),file=f,flush=True)
                print(result,flush=True)
            modes.append(modes.pop(0))
