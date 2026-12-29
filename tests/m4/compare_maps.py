"""Compare packaged maps on the same eight locations, with and without Alien Biomes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from statistics import median
import sys
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "m2"))
from alien_biomes import enable_biomes, VERSIONS
from bench_models import geo, programs, prepare_case

ATLAS = {"fe_01_layout": "fe_atlantic", "elevation": "fe_elevation_earth",
         "fe_02_scale": "fe_scale_270", "fe_03_region": "fe_region_nw_europe",
         "fe_09_nw_europe": "fe_start_london"}
TERRA = {"terra-nauvis-spawn-city-atlantic": "london", "terra-nauvis-scale": "4"}
REQUESTED = 8 * 9 * 9


def measurements(log, runs):
    """Time only force-generation batches, never load, probe setup or result checks."""
    metadata = [json.loads(s) for s in re.findall(r"MAPCHECK (.+)", log)]
    counts = list(map(int, re.findall(r"GEO_COUNT (\d+)", log)))
    marks = re.findall(r"(?m)^\s*([\d.]+).*?GEO_(START|BATCH \d+)", log)
    if (len(metadata) != runs or len(counts) != runs or len(marks) != 9 * runs
            or any(m != metadata[0] for m in metadata)):
        raise ValueError("Partial or inconsistent reloads")
    samples = []
    for i, n in enumerate(counts):
        times, names = zip(*marks[9*i:9*i+9])
        if list(names) != ["START", *(f"BATCH {b}" for b in range(1, 9))] or n < REQUESTED:
            raise ValueError("Invalid batch sequence or incomplete generation")
        seconds = [round(float(b)-float(a), 3) for a, b in zip(times, times[1:])]
        if min(seconds) <= 0:
            raise ValueError("Nonpositive elapsed time")
        samples.append(dict(batch_s=seconds, chunks=n, chunks_s=round(n/sum(seconds), 3)))
    return metadata[0], samples


def validate(meta, kind, version, ab, seed, scale=270):
    expected = {kind: version, "scale": scale, "seed": seed,
                "ab": VERSIONS["alien-biomes"] if ab else None,
                "gfx": VERSIONS["alien-biomes-graphics"] if ab else None}
    if (not meta.get("base") or meta.get("fe" if kind == "terra" else "terra")
            or any(meta.get(k) != v for k, v in expected.items())):
        raise ValueError(f"Unexpected map or mod versions: {meta}")


def identity(package):
    # Terra's release uses terra-nauvis/ inside a versioned file name.
    with ZipFile(package) as archive:
        (manifest,) = [p for p in archive.namelist() if p.count("/") == 1 and p.endswith("/info.json")]
        info = json.loads(archive.read(manifest))
    return info["name"], info["version"]


def stage(root, label, package, ab_dir, seed, scale):
    name, version = identity(package)
    terra = label.startswith("terra")
    if name != ("terra-nauvis" if terra else "f-earth") or (terra and version != "1.3.0"):
        raise ValueError(f"Unexpected comparison archive {package.name}")
    folder, _, mods = prepare_case(root, label, geo.ROOT / "factorio", package,
                                    TERRA if terra else {}, HERE.parent / "m2/benchmark.lua")
    if terra:
        # Only the temporary probe and mod list change. Use the unmodified release.
        for file in (mods / "mod-list.json", mods / "fe-probe_0.1.0/info.json"):
            file.write_text(file.read_text().replace("f-earth", name))
        route = ["--preset", "terra-nauvis-atlantic"]
    else:
        path = folder / "map.json"
        # A numeric override lets two releases use the same scale even when
        # the old release has no matching menu item.
        choices = dict(ATLAS, fe_02_scale=str(scale))
        path.write_text(json.dumps({"property_expression_names": choices}))
        route = ["--map-gen-settings", str(path)]
    if ab_dir:
        enable_biomes(mods, ab_dir)
    route += ["--map-gen-seed", str(seed)]
    launch = geo.execute(folder, "create", [
        "--verbose", "--create", str(folder/"world.zip"), *route])
    log = (folder/"create.log").read_text()
    if terra and "Exact coastlines on for this save (atlantic, scale 4)" not in log:
        raise RuntimeError("Terra coastline correction not active")
    launch.update(geo.execute(folder, "preview", [
        "--generate-map-preview", str(folder/"map.png"), "--map-preview-size", "512", *route]))
    preview = (folder/"preview.log").read_text()
    render = float(re.search(r"Map preview generation time: ([\d.]+) seconds", preview)[1])
    return dict(archive=package.name, sha256=hashlib.sha256(package.read_bytes()).hexdigest(),
                version=version, kind="terra" if terra else "fe", ab=bool(ab_dir),
                launch=launch, render_s=render, programs=programs(log), runs=[])


def variants_for(args):
    variants = {"candidate": args.zip}
    if args.terra is not None:
        variants["terra"] = args.terra
    if args.previous is not None:
        variants["previous"] = args.previous
    return variants


def summarize(rec):
    measured = [s for run in rec["runs"] for s in run["measured"]]
    rates = [s["chunks_s"] for s in measured]
    totals = [sum(s["batch_s"]) for s in measured]
    rec.update(median_chunks_s=round(median(rates), 2),
               median_batch_total_s=round(median(totals), 3),
               requested_chunks_s=round(median(
                   REQUESTED / total for total in totals), 2),
               median_peak_mib=round(median(
                   run["peak_kib"] for run in rec["runs"])/1024, 2))
    return rec


def benchmark(root, args):
    variants = variants_for(args)
    scale = 45 * int(TERRA["terra-nauvis-scale"]) if args.terra else 128
    data = {}
    for ab in (False, True):
        for key in (reversed(variants) if ab else variants):
            label = key + ("_ab" if ab else "")
            print("Loading", label, flush=True)
            data[label] = stage(root, label, variants[key], args.ab_dir if ab else None, args.seed, scale)
    for order in (list(data), list(reversed(data))):
        for key in order:
            folder, rec = root / key, data[key]
            measure = geo.execute(folder, "series", [
                "--benchmark", str(folder/"world.zip"), "--benchmark-ticks", "20",
                "--benchmark-runs", str(args.runs + 1)])
            meta, samples = measurements((folder/"series.log").read_text(), args.runs + 1)
            validate(meta, rec["kind"], rec["version"], rec["ab"], args.seed, scale)
            if rec.setdefault("map", meta) != meta:
                raise RuntimeError("Map parameters changed during comparison")
            rec["runs"].append(dict(peak_kib=measure["series_kib"], warmup=samples[0],
                                    measured=samples[1:]))
            print(key, [s["chunks_s"] for s in samples[1:]], flush=True)
    if len({r["map"]["base"] for r in data.values()}) != 1:
        raise ValueError("Engine version changed")
    for rec in data.values():
        summarize(rec)
    return dict(requested=REQUESTED, runs_per_order=args.runs,
                order=list(data), reverse_second=True, results=data)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("zip", "ab-dir", "output"):
        parser.add_argument("--"+arg, required=True, type=Path)
    parser.add_argument("--terra", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be positive")
    return args


if __name__ == "__main__":
    args = parse_args()
    with tempfile.TemporaryDirectory(prefix="fe-compare-") as tmp:
        report = benchmark(Path(tmp), args)
    args.output.write_text(json.dumps(report, indent=2)+"\n")
