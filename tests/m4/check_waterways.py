"""Inspect final Atlas tiles across geographic crossings, independent of the emitter."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

import numpy as np
from scipy import ndimage as ndi

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"m2"))
from ablate import omit
from alien_biomes import check_biomes, enable_biomes
from check_bounds import enable_space_age, is_native_atlas, vector_version
from run_headless_tests import prepare_case, run_factorio

# Geographic windows are observations only. Never pass them into the compiler.
CANALS = {"suez": (31.81, 29.38, 33.05, 31.66),
          "panama": (-80.30, 8.55, -79.18, 9.75),
          "kiel": (8.76, 53.52, 10.59, 54.80),
          "corinth": (22.64, 37.59, 23.40, 38.25)}
RIVERS = {"nile": (33.23, 17.02, 34.40, 18.25),
          "amazon": (-73.90, -4.54, -72.50, -3.40),
          "murray": (140.86, -34.57, 142.08, -33.55),
          "yangtze": (115.08, 29.36, 116.77, 30.33)}


def sample(game, package, scale, seed, sites, *, excluded=(), space_age=False, ab_dir=None,
           targets=None, requested_scale=None, shelf=False):
    expected_version = vector_version(package)
    if not is_native_atlas(expected_version):
        raise ValueError("Waterways require an Atlas package")
    with tempfile.TemporaryDirectory(prefix="fe-atlas-check-") as tmp:
        folder, config, mods = prepare_case(
            Path(tmp), "check", game, package, {}, HERE / "water.lua")
        omit(mods, excluded)
        if ab_dir is not None:
            enable_biomes(mods, ab_dir)
        if space_age:
            enable_space_age(mods)
        sizes, items = {}, []
        for key, (x0, y0, x1, y1) in sites.items():
            x = round(((x0+30) % 360 - 30 - 147.33)*scale)
            y = round((-42.88-y1)*scale)
            width, height = round((x1-x0)*scale), round((y1-y0)*scale)
            sizes[key] = (height, width)
            goals = ""
            if targets:
                coords = ",".join(f"{{{px},{py}}}" for px, py in targets[key])
                goals = ",targets={" + coords + "}"
            flag = ",shelf=true" if shelf else ""
            items.append(f'{{key="{key}",x={x},y={y},w={width},h={height},'
                         f'scale={scale},seed={seed}{goals}{flag}}}')
        (mods/"fe-probe_0.1.0/windows.lua").write_text("return {"+",".join(items)+"}")
        map_gen = folder/"map-gen-settings.json"
        # The 5500 preset can be clipped. Use the effective scale for the
        # window geometry above, but the actual preset name on the new map.
        selection = scale if requested_scale is None else requested_scale
        map_gen.write_text(json.dumps({"property_expression_names": {
            "fe_02_scale": "fe_scale_" + str(int(selection))}}))
        save = folder/"world.zip"
        run_factorio(game, config, mods, [
            "--no-crash-handler", "--create", save, "--map-gen-seed", seed,
            "--map-gen-settings", map_gen], "create")
        run_factorio(game, config, mods,
                     ["--no-crash-handler", "--benchmark", save, "--benchmark-ticks", len(items)+12], "sample")
        results = {}
        for name, (h, w) in sizes.items():
            path = folder/"script-output"/name
            meta = json.loads(path.with_suffix(".json").read_text())
            if meta["version"] != expected_version or (meta["expansion"] != "off") != space_age:
                raise RuntimeError("Unexpected mod set")
            if ab_dir:
                check_biomes(meta)
            raw = np.frombuffer(path.with_suffix(".txt").read_bytes(), np.uint8) - 48
            if len(raw) != w*h or np.any(raw > 5) or w*h == 0:
                raise ValueError(f"Missing or invalid grid for {name}")
            results[name] = (raw.reshape(h, w), meta)
        return results


def connected_sides(before, after, *, land=False):
    # Follow the two largest distinct boundary-reaching bodies into one body.
    # Require a majority overlap on both sides, ignoring fringe smoothing.
    structure = np.ones((3, 3)) if land else None
    labels, _ = ndi.label(before, structure)
    target, _ = ndi.label(after, structure)
    edge = set(np.r_[labels[0], labels[-1], labels[:, 0], labels[:, -1]]) - {0}
    sizes = np.bincount(labels.ravel())
    if len(edge) < 2:
        return False
    a, b = sorted(edge, key=lambda k: (-sizes[k], k))[:2]
    if min(sizes[a], sizes[b]) < .01 * before.size:
        return False
    counts = [np.bincount(target[labels == k], minlength=int(target.max())+1)[1:]
              for k in (a,b)]
    return bool(np.any((counts[0] > sizes[a]*.5) & (counts[1] > sizes[b]*.5)))


def canal_check(off, on):
    # Conservative clearance: a square that can slide through the water while
    # still covering a majority of both original endpoint bodies after erosion.
    opened = connected_sides(off > 0, on > 0)
    clearance = int(opened)
    if opened:
        for width in range(2, 51):
            mask = ndi.minimum_filter(on > 0, size=width, mode="constant", cval=0)
            if not connected_sides(off > 0, mask):
                break
            clearance = width
    return dict(open_water=opened, square_clearance=clearance,
                restored_land=connected_sides(on == 0, off == 0, land=True),
                opened=int(((off == 0) & (on > 0)).sum()),
                shore_corrections=int(((off > 0) & (on == 0)).sum()))


def crossings(land, mask):
    labels, n = ndi.label(mask)
    counts = np.bincount(land.ravel())
    total = 0
    for index in range(1, n+1):
        adjacent = np.unique(land[ndi.binary_dilation(labels == index)])
        if sum(i > 0 and counts[i] >= .01*land.size for i in adjacent) >= 2:
            total += 1
    return total


def ford_check(off, on, dry):
    grid, meta = on
    land, _ = ndi.label(off == 0)
    return dict(**meta, crossings=crossings(land, grid >= 2),
                foot=crossings(land, (grid == 3) | (grid == 5)),
                car=crossings(land, grid >= 4), shallow_tiles=int((grid >= 2).sum()),
                shallow_when_disabled=int((off >= 2).sum()),
                exposed_without_rivers=int(((dry == 0) & (grid > 0)).sum()))


def verify(game, package, *, space_age=False, ab_dir=None, seeds=(42,)):
    result = dict(sha256=hashlib.sha256(package.read_bytes()).hexdigest(),
                  canals=[], rivers=[])
    for seed in seeds:
        for scale in (30, 270, 450):
            on = sample(game, package, scale, seed, CANALS, space_age=space_age,
                        ab_dir=ab_dir)
            off = sample(game, package, scale, seed, CANALS, excluded={"canals"},
                         space_age=space_age, ab_dir=ab_dir)
            for key in CANALS:
                result["canals"].append(dict(site=key, scale=scale, seed=seed,
                                             **canal_check(off[key][0], on[key][0])))
        on = sample(game, package, 450, seed, RIVERS, space_age=space_age, ab_dir=ab_dir)
        off = sample(game, package, 450, seed, RIVERS, excluded={"fords"},
                     space_age=space_age, ab_dir=ab_dir)
        dry = sample(game, package, 450, seed, RIVERS, excluded={"rivers"},
                     space_age=space_age, ab_dir=ab_dir)
        for key in RIVERS:
            result["rivers"].append(dict(site=key, seed=seed, scale=450,
                                         **ford_check(off[key][0], on[key], dry[key][0])))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("game", "zip", "output"):
        parser.add_argument("--"+arg, required=True, type=Path)
    parser.add_argument("--space-age", action="store_true")
    parser.add_argument("--ab-dir", type=Path, metavar="DIR")
    parser.add_argument("--seeds", nargs="+", type=int, default=[42])
    args = parser.parse_args()
    report = verify(args.game.resolve(), args.zip.resolve(),
                    space_age=args.space_age, ab_dir=args.ab_dir,
                    seeds=args.seeds)
    args.output.write_text(json.dumps(report, indent=2)+"\n")
    if any(not (r["open_water"] and r["restored_land"]) for r in report["canals"]):
        raise SystemExit("Canal regression")
    if any(not (r["crossings"] and r["foot"] and r["car"] and r["pump_placeable"]
                and r["exposed_without_rivers"]) or r["shallow_when_disabled"]
           for r in report["rivers"]):
        raise SystemExit("Ford regression")


if __name__ == "__main__":
    main()
