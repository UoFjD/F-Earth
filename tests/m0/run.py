"""Isolated Factorio 2.1 synthetic coast benchmark. No user saves or mods."""
import argparse
import json
import math
import random
from pathlib import Path
import re
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
COARSE = "8192 - x + abs(y % 128 - 64) * 0.5 - 16"
FINE = COARSE + " + abs(y % 32 - 16) - 8"


def balanced(parts):
    if len(parts) == 1:
        return parts[0]
    mid = len(parts) // 2
    return f"({balanced(parts[:mid])} + {balanced(parts[mid:])})"


def tent_field(n):
    """Repeated row/column factors, single scale. Synthetic load, not a fit."""
    side = math.isqrt(n - 1) + 1
    local = []
    for j in range(side):
        for axis, offset in (("x", 8192), ("y", 1280)):
            center = offset + 16 * (j - side // 2)
            local.append(f'{axis}{j}="max(0, 1 - abs(({axis} - {center}) / 16))"')
    rng = random.Random(42)
    rows = []
    for j in range(side):
        terms = [f"{rng.uniform(0.2, 3):.6f} * x{k}"
                 for k in range(min(side, n - j * side))]
        if terms:
            rows.append(f"y{j} * {balanced(terms)}")
    return balanced(rows), ",\n".join(local)


def make_mod(directory, mode):
    directory.mkdir(parents=True)
    (directory / "info.json").write_text(json.dumps(dict(
        name="fe-probe", version="0.1.0", title="F-Earth M0",
        author="F-Earth", factorio_version="2.1")))
    (directory / "control.lua").write_bytes((HERE / "control.lua").read_bytes())
    (directory / "mode.lua").write_text(f'return "{mode}"\n')
    if mode == "base":
        return
    expression = FINE if mode == "native" else COARSE
    if mode == "centered":
        expression = FINE.replace("x", "(x + 0.5)").replace("y", "(y + 0.5)")
    local = ""
    if mode.startswith("tent"):
        field, local = tent_field(int(mode[4:]))
        expression = f"{FINE} + {field}"
    (directory / "data.lua").write_text(f"""
data:extend({{{{
  type="noise-expression", name="fe_probe_coast",
  local_expressions={{{local}}},
  expression="clamp(({expression}) * 4, -10, 10)"
}}}})
local properties = data.raw.planet.nauvis.map_gen_settings.property_expression_names
properties.elevation = "fe_probe_coast"
""")


def measure(game, work, mode, preview):
    work.mkdir()
    binary = game / "bin/x64/factorio"
    config = work / "config.ini"
    config.write_text(f"[path]\nread-data={game}/data\nwrite-data={work}\n")
    mods = work / "mods"
    make_mod(mods / "fe-probe", mode)
    args = [str(binary), "-c", str(config), "--mod-directory", str(mods),
            "--map-gen-seed", "42"]
    if preview:
        args += ["--generate-map-preview", str(work / "preview.png"),
                 "--map-preview-size", "512", "--map-preview-offset", "8192,512"]
    else:
        args += ["--create", str(work / "world.zip")]
    start = time.monotonic()
    proc = subprocess.run(["/usr/bin/time", "-f", "%M", "-o", str(work / "rss"), *args],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=180)
    elapsed = time.monotonic() - start
    log = proc.stdout
    (work / "run.log").write_text(log)
    if proc.returncode:
        raise RuntimeError(log[-1500:])
    result = dict(mode=mode, preview=preview, wall_s=round(elapsed, 3),
                  peak_kib=int((work / "rss").read_text()))
    if preview:
        assert (work / "preview.png").stat().st_size > 0
        return result
    result["create_s"] = result.pop("wall_s")
    result["create_kib"] = result.pop("peak_kib")
    args = args[:5] + ["--benchmark", str(work / "world.zip"), "--benchmark-ticks", "20"]
    proc = subprocess.run(["/usr/bin/time", "-f", "%M", "-o", str(work / "rss"), *args],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=180)
    log = proc.stdout
    (work / "benchmark.log").write_text(log)
    if proc.returncode:
        raise RuntimeError(log[-1500:])
    result["peak_kib"] = int((work / "rss").read_text())
    marks = [float(x) for x in re.findall(r"(?m)^\s*([\d.]+).*FE_(?:BEGIN|BATCH)", log)]
    if len(marks) != 5:
        raise RuntimeError(log[-1200:])
    result["batch_s"] = [round(b-a, 3) for a,b in zip(marks, marks[1:])]
    result["chunks"] = int(re.search(r"FE_END chunks=(\d+)", log)[1])
    result["chunks_s"] = round(result["chunks"] / (marks[-1]-marks[0]), 1)
    if mode != "base":
        result["coast_calls"] = int(re.search(r"FE_CALLS (\d+)", log)[1])
        if mode == "hybrid" and not result["coast_calls"]:
            raise RuntimeError("No coast callbacks")
        check = re.search(r"FE_CHECK errors=(\d+) total=(\d+)", log)
        result["errors"], result["tiles"] = map(int, check.groups())
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--game", type=Path, default=ROOT / "factorio")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--centered", action="store_true")
    parser.add_argument("--terms", nargs="+", type=int)
    args = parser.parse_args()
    if args.runs < 1 or (args.terms and min(args.terms) < 1):
        parser.error("runs and term counts must be positive")
    out = Path(tempfile.mkdtemp(prefix="fe-m0-"))
    print(out, flush=True)
    modes = ["base", "coarse", "native", "hybrid"]
    if args.centered:
        modes = ["centered"]
    if args.terms:
        modes = [f"tent{n}" for n in args.terms]
    with (out / "metrics.jsonl").open("w") as metrics:
        for i in range(args.runs):
            for mode in modes:
                result = measure(args.game.resolve(), out / f"{i}-{mode}", mode, args.preview)
                print(result, flush=True)
                print(json.dumps(result), file=metrics, flush=True)
            modes.append(modes.pop(0))
