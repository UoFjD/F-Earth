"""Measure generated resource entities for the seven Atlas scales."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import random
import sys
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ablate import omit
from run_headless_tests import prepare_case, run_factorio

CATALOG = HERE.parents[1] / "atlas" / "starts.json"
SCALES = tuple(json.loads(CATALOG.read_text(encoding="utf-8"))["scales"])
MODES = ("base", "land", "capped", "ordinary", "atlas")
ORDINARY_ISOLATION = 'data.raw["noise-expression"].fe_ore_reach.expression = "0"\n'
FULL_YIELD = 'data.raw["noise-expression"].fe_mining_yield.expression = "fe_distance_adjustment"\n'
SIDE = 15 * 32
COLS, ROWS = 24, 10


def bounds(scale):
    """Integer hundredths keep the same floor/ceil as the fixed site in Atlas."""
    return (-17733*scale//100, -12788*scale//100,
            (18267*scale+99)//100, (1712*scale+99)//100)


def map_settings(mode, scale):
    if mode == "base":
        return {}
    return {"property_expression_names": {
        "fe_01_layout": "fe_pacific",
        "elevation": "fe_elevation_earth",
        "fe_02_scale": f"fe_scale_{scale}",
    }}


def isolate(mods, probe, mode):
    if mode == "land":
        omit(mods, ["resources"])
    elif mode in ("capped", "ordinary"):
        (probe / "data-final-fixes.lua").write_text(
            ORDINARY_ISOLATION + (FULL_YIELD if mode == "capped" else ""), encoding="utf-8")


def partition(frame):
    a, b, c, d = frame
    return [(max(a, x), max(b, y), min(c, x+SIDE), min(d, y+SIDE))
            for y in range(b//SIDE*SIDE, d, SIDE)
            for x in range(a//SIDE*SIDE, c, SIDE)]


def sample(windows, full=False):
    """Draw four blocks per spatial stratum without replacement. Include clipped blocks."""
    if full:
        return [(w, 0, 1) for w in windows]
    xs = sorted({w[0] for w in windows})
    ys = sorted({w[1] for w in windows})
    cols = {x: i*COLS//len(xs) for i, x in enumerate(xs)}
    rows = {y: i*ROWS//len(ys) for i, y in enumerate(ys)}
    groups = defaultdict(list)
    for w in windows:
        groups[rows[w[1]]*COLS + cols[w[0]]].append(w)
    rng = random.Random(20261229)
    return [(w, group, len(v)/min(len(v), 4)) for group, v in groups.items()
            for w in rng.sample(v, min(len(v), 4))]


def lua_list(values):
    return "{" + ",".join(map(str, values)) + "}"


def observe(game, package, mode, scale, seed, boxes):
    with tempfile.TemporaryDirectory(prefix="fe-resource-census-") as home:
        case, config, mods = prepare_case(
            Path(home), "census", game, package, {}, HERE / "resource_census.lua")
        probe = mods / "fe-probe_0.1.0"
        settings = map_settings(mode, scale)
        if mode == "base":
            (mods / package.name).unlink()
            meta = json.loads((probe / "info.json").read_bytes())
            meta["dependencies"] = meta["dependencies"][:1]
            (probe / "info.json").write_text(json.dumps(meta))
            mod_list = {"mods": [{"name": n, "enabled": True} for n in ("base", "fe-probe")]}
            (mods / "mod-list.json").write_text(json.dumps(mod_list))
        else:
            isolate(mods, probe, mode)
        expected = (*bounds(scale), scale, 0, 147.33, -42.88, 1)
        (probe / "census_input.lua").write_text(
            f"return {{seed={seed},expected={lua_list(expected)},"
            f"boxes={lua_list(map(lua_list, boxes))}}}\n")
        gen = case / "map-gen-settings.json"
        gen.write_text(json.dumps(settings))
        run_factorio(game, config, mods, [
            "--no-crash-handler", "--create", case / "world.zip", "--map-gen-seed", seed,
            "--map-gen-settings", gen], "census")
        result = json.loads((case / "script-output/census.json").read_bytes())
        with ZipFile(package) as z:
            version = json.loads(z.read(package.stem + "/info.json"))["version"]
        if result.get("version") != (None if mode == "base" else version):
            raise ValueError("wrong mod set")
        for (a, b, c, d), row in zip(boxes, result["rows"], strict=True):
            if row["tiles"] != (c-a)*(d-b) or not 0 <= row["land"] <= row["tiles"]:
                raise ValueError("bad tile count")
        return result


def run(game, package, mode, scale, seed, output, plan):
    header = dict(mode=mode, scale=scale, seed=seed, bounds=list(bounds(scale)),
                  zip_sha256=sha256(package.read_bytes()).hexdigest() if mode != "base" else None)
    rows = []
    if output.is_file():
        old = json.loads(output.read_bytes())
        if any(old[key] != value for key, value in header.items()):
            raise ValueError("cannot resume a different census")
        rows = old["rows"]
        if len(rows) > len(plan) or any(
                r["box"] != list(w) or r["group"] != g or r["weight"] != p
                for r, (w, g, p) in zip(rows, plan)):
            raise ValueError("different sampling plan")
        header["base"] = old["base"]
    for start in range(len(rows), len(plan), 72):
        batch = plan[start:start+72]
        result = observe(game, package, mode, scale, seed, [w for w, _, _ in batch])
        if header.setdefault("base", result["base"]) != result["base"]:
            raise ValueError("different engine")
        rows.extend(dict(box=w, group=g, weight=p, **r)
                    for (w, g, p), r in zip(batch, result["rows"], strict=True))
        tmp = output.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(**header, rows=rows), separators=(",", ":"))+"\n")
        tmp.replace(output)
        print(mode, scale, len(rows), "/", len(plan), flush=True)


def parse_args(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--game", type=Path, required=True)
    cli.add_argument("--zip", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--mode", choices=MODES, required=True)
    cli.add_argument("--scale", type=int, choices=SCALES, required=True)
    cli.add_argument("--seed", type=int, default=42)
    cli.add_argument("--full", action="store_true",
                     help="enumerate every block instead of sampling")
    return cli.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    plan = sample(partition(bounds(args.scale)), full=args.full)
    run(args.game.resolve(), args.zip.resolve(), args.mode, args.scale, args.seed,
        args.output, plan)


if __name__ == "__main__":
    main()
