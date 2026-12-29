"""Offline location and coverage checks. External references never enter a build."""
import argparse
from collections import defaultdict
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import fiona
import numpy as np
import shapely as sh
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import atlas_deposits as ores
import vector_model

MINE_SHA = "40c733543450341ed65abdcf36a34eb0c79a9979cdd09dc56e3b9e68e570dba6"
OIL_SHA = "1e97a99567c4e03efc01ba8781d4335c7aa9af77e189ee14f6fb6d58a75dd791"


def verify(path, digest):
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected reference archive {path.name}")


def xyz(points):
    x, y = np.deg2rad(np.asarray(points)[:, :2]).T
    return np.column_stack((np.cos(x)*np.cos(y), np.sin(x)*np.cos(y), np.sin(y)))


def overlap(points, groups):
    """Count historical mining facilities with at least one nearby point."""
    tree = cKDTree(xyz(points))
    hits = 0
    for sites in groups.values():
        nearest_chord = tree.query(xyz(sites))[0].min()
        hits += int(2*6371*np.arcsin(nearest_chord/2) <= 25)
    return hits


def mines(path):
    verify(path, MINE_SHA)
    output = defaultdict(set)
    with ZipFile(path) as z:
        for table in ("coal", "minerals", "commodities"):
            with z.open(f"data/{table}.csv") as f:
                for row in csv.DictReader(io.TextIOWrapper(f, "utf-8")):
                    if ores.numeric(row["value_tonnes"]) == 0:
                        continue
                    if table == "coal":
                        key = "coal" if row["type"] == "Coal mined" else None
                    elif table == "minerals":
                        if row["type"] != "Ore mined":
                            continue
                        key = {"O.Fe": "iron", "O.Cu": "copper"}.get(row["material"])
                    else:
                        key = {"Me.U": "uranium", "Me.U3O8": "uranium"}.get(row["commodity"])
                    if key:
                        output[row["facility_id"].split(".")[0]].add(key)
    result = defaultdict(dict)
    with fiona.open(f"zip://{path.resolve()}!data/facilities.gpkg") as features:
        for f in features:
            p = f.properties
            group, suffix = p["facility_id"].split(".")
            if suffix != "00" or not p["facility_type"].startswith("Mine") or not f.geometry.coordinates:
                continue
            for key in output[group]:
                if key == "uranium" or key == p["primary_commodity"].lower():
                    result[key][group] = f.geometry.coordinates
    return result


def petroleum(path, points):
    verify(path, OIL_SHA)
    with fiona.open(f"zip://{path.resolve()}!Petrodata_Onshore_V1.2.shp") as source:
        areas = [sh.geometry.shape(f.geometry) for f in source
                 if f.properties["RESINFO"] in ("oil", "oil and gas")]
    tree = sh.STRtree(areas)
    xy = sh.points(points)
    matches = tree.query(xy, predicate="intersects")
    return dict(polygons=len(areas), selected_inside=len(set(matches[0].tolist())),
                polygons_hit=len(set(matches[1].tolist())))


def source_quantities(data, selected):
    """Separate shares of the reported observations. Never sum across units."""
    result = {}
    for key, field in ores.GEM.items():
        feats = json.loads(ores.source(data, key).read_bytes())["features"]
        winners = {}
        for f in feats:
            for x, y, weight in ores.gem_sites({"features": [f]}, key):
                if weight > winners.get((x, y), (0,))[0]:
                    winners[x, y] = weight, f["properties"]
        rows = [winners[pt][1] for pt in selected[key]]
        raw = [f["properties"] for f in feats]
        stats = result[key] = {"records": len(raw)}
        for col in [field] + (["reserves"] if key == "iron" else []):
            stats[col] = {}
            for label, group in (("raw", raw), ("selected", rows)):
                values = [ores.numeric(str(r.get(col)).replace(",", "")) for r in group]
                stats[col][label] = dict(known_positive=sum(x > 0 for x in values),
                                         sum=round(sum(values), 3))
        if key == "coal":
            fallback = [ores.numeric(r["capacity"]) for r in rows if not ores.numeric(r[field])]
            stats["capacity_fallback"] = dict(count=len(fallback), sum=round(sum(fallback), 3))
    # Deposit tonnage × percentage grade is a historical metal proxy.
    # It can include material already mined. No reserve equivalence is implied.
    copper = []
    for layer in ("copper_porphyry", "copper_sed", "copper_vms"):
        with ores.source(data, layer).open(encoding="latin-1", newline="") as f:
            for r in csv.DictReader(f):
                point = float(r["longitude"]), float(r["latitude"])
                metal = ores.numeric(r["oreton"])*ores.numeric(r["cugrd"])/100
                copper.append((point, metal))
    stats = result["copper"] = {"records": len(copper)}
    for label, rows in (("raw", copper), ("selected", [v for v in copper if v[0] in selected["copper"]])):
        stats[label] = dict(measured=sum(v > 0 for _, v in rows),
                            tonnage_grade_proxy=round(sum(v for _, v in rows), 3))
    return result


def audit(data, mine_file=None, oil_file=None):
    model = vector_model.build_playable_model(data, refine_triangles=True, include_geometries=True)
    land = model["field"]
    coasts = model["coast_references"]
    raw = ores.raw_sites(data)
    selected = {k: ores.select(raw[k], land, n, coasts=coasts) for k, n in ores.LIMITS.items()}
    reference = mines(mine_file) if mine_file else {}
    result = {}
    for key, chosen in selected.items():
        coords = np.array([p[:2] for p in raw[key]])
        x, y = coords.T
        h, w = land.shape
        mask = land[np.minimum(((90-y)*h/180).astype(int), h-1),
                    ((x+180)*w/360).astype(int) % w] > 0
        for geom in coasts:
            mask &= sh.contains_xy(geom, x, y)
        eligible = np.unique(coords[mask], axis=0)
        # The district calculation uses map degrees, not great-circle distance.
        sites = np.array(chosen)
        tree = cKDTree(np.vstack([sites + [offset, 0] for offset in (-360, 0, 360)]))
        distances = tree.query(eligible)[0]
        row = dict(filtered=len(coords), on_land=int(mask.sum()), unique_land=len(eligible),
                   centres=len(chosen), outside_3_5_deg=int((distances >= 3.5).sum()))
        if key in reference:
            groups = reference[key]
            row["reference_facilities"] = len(groups)
            row["within_25_km"] = [overlap(p, groups) for p in (coords, eligible, chosen)]
        if key == "oil" and oil_file:
            row["petrodata"] = petroleum(oil_file, chosen)
        result[key] = row
    return {"locations": result, "observations": source_quantities(data, selected)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--mines", type=Path)
    parser.add_argument("--petroleum", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.data, args.mines, args.petroleum), indent=2))
