"""Offline source audit, independent of the mod and engine. See docs/research."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import fiona
import numpy as np
from rasterio.features import rasterize
from rasterio.transform import from_bounds
from scipy.ndimage import label, distance_transform_edt
import shapely as sh


def load(root, name, metadata):
    path = root / (name + ".zip")
    with ZipFile(path) as archive:
        version = archive.read(next(n for n in archive.namelist() if "VERSION" in n)).decode().strip()
    parts, classes = [], Counter()
    with fiona.open("zip://" + str(path.resolve())) as src:
        for f in src:
            kind = f.properties["featurecla"] or "unclassified"
            classes[kind] += 1
            if kind == "Null island":
                continue
            parts.extend(sh.get_parts(sh.geometry.shape(f.geometry)))
    metadata[name] = dict(version=version, sha256=sha256(path.read_bytes()).hexdigest(),
                          records=classes, parts=len(parts), invalid=int((~sh.is_valid(parts)).sum()))
    if metadata[name]["invalid"]:
        fixed = []
        for g in parts:
            if g.is_valid:
                fixed.append(g)
            else:
                for piece in sh.get_parts(sh.make_valid(g)):
                    fixed.extend(q for q in sh.get_parts(piece) if q.geom_type == "Polygon")
        metadata[name]["after_repair"] = len(fixed)
        return fixed
    return parts


def passage(mask, bounds, vertical):
    w = mask.shape[1]
    west, south, east, north = bounds
    x0, x1 = round((west+180)*w/360), round((east+180)*w/360)
    top, bottom = round((90-north)*w/360), round((90-south)*w/360)
    water = ~mask[top:bottom, x0:x1]
    ids, _ = label(water if vertical else water.T)
    return bool((set(ids[0]) & set(ids[-1])) - {0})


def audit(w, layers, presets):
    dims = (w//2, w)
    def burn(parts):
        grid = rasterize(((g,i) for i,g in enumerate(parts,1)), out_shape=dims,
                         transform=from_bounds(-180,-90,180,90,*dims[::-1]),dtype="uint16")
        counts = np.bincount(grid.ravel(), minlength=len(parts)+1)[1:]
        return grid > 0, dict(visible=int((counts>0).sum()),
                                             single=int((counts==1).sum()))
    out = {}
    mask, out["land"] = burn(layers["land"])
    minor, out["minor"] = burn(layers["minor_islands"])
    out["minor_pixels"] = int(minor.sum())
    out["minor_increment"] = int((minor & ~mask).sum())
    mask |= minor
    del minor
    lake, out["lake"] = burn(layers["lakes"])
    out["lake_removed_pixels"] = int((mask & lake).sum())
    mask &= ~lake
    del lake
    out["seam_land_pairs"] = int((mask[:,0] & mask[:,-1]).sum())
    out["seam_transitions"] = int((mask[:,0] ^ mask[:,-1]).sum())
    out["land_fraction"] = float(mask.mean())
    out["passages"] = {
        "Bosphorus":passage(mask,(28.92,40.94,29.24,41.29),True),
        "Gibraltar":passage(mask,(-5.95,35.76,-5.13,36.23),False),
        "Bass":passage(mask,(144,-40.8,148,-38.9),False),
        "Dover":passage(mask,(1.13,50.85,1.92,51.20),True)}
    # Independent preset diagnostics, never used to alter the land mask.
    y,x = np.mgrid[-3:4,-3:4]
    out["preset_exceptions"] = {}
    for name, lon, lat in presets:
        r, c = int((90-float(lat))*w/360), int((180+float(lon))*w/360)
        if not mask[r+y,c+x][x*x+y*y<=9].all():
            out["preset_exceptions"][name] = "edge" if mask[r,c] else "water"
    if w == 16384:
        out["nearby_candidates"] = {}
        for name, lon, lat in presets:
            if name not in out["preset_exceptions"]:
                continue
            point = sh.Point(float(lon), float(lat))
            r, c = int((90-point.y)*w/360), int((180+point.x)*w/360)
            distance = distance_transform_edt(mask[r-64:r+65,c-64:c+65])
            candidates = {}
            for radius in (3, 6):
                rr, cc = np.where(distance[12:-12,12:-12] > radius)
                xx = (cc+c-52+0.5)*360/w-180
                yy = 90-(rr+r-52+0.5)*360/w
                if len(xx):
                    best = np.argmin((xx-point.x)**2+(yy-point.y)**2)
                    candidates[radius] = [round(float(xx[best]),6),round(float(yy[best]),6)]
            out["nearby_candidates"][name] = dict(
                vector_land=any(g.contains(point) for g in layers["land"])
                            and not any(g.contains(point) for g in layers["lakes"]),
                grid_centers=candidates)
        for region, bounds in {"Bass":(144,-40.8,148,-38.9),
                               "Bosphorus":(28.92,40.94,29.24,41.29)}.items():
            a,b,c,d = bounds
            for factor in (4,16):
                cols,rows = round((c-a)*w*factor/360),round((d-b)*w*factor/360)
                area = sh.box(*bounds)
                subset = [g for g in layers["land"] if g.intersects(area)]
                grid = rasterize(subset, out_shape=(rows,cols),
                                 transform=from_bounds(*bounds,cols,rows))
                ids,_ = label((grid==0) if region=="Bosphorus" else (grid==0).T)
                out[f"{region}_{factor}x"] = bool((set(ids[0]) & set(ids[-1])) - {0})
    return out


if __name__ == "__main__":
    sources = {}
    layers = {k:load(Path(sys.argv[1]),k,sources) for k in
              ("land","minor_islands","lakes","rivers_lake_centerlines")}
    spec = Path(__file__).resolve().parents[1]/"docs/ryugi/specs/2026-12-27-f-earth-design.md"
    presets = re.findall(r"^\| `([\w-]+)` \| [^|]+\| [^|]+\| `([\d.-]+)` \| `([\d.-]+)`",spec.read_text(),re.M)
    assert len(presets)==14
    land, minor = layers["land"], layers["minor_islands"]
    tree = sh.STRtree(land)
    overlap = tree.query(sh.point_on_surface(minor), predicate="intersects")
    print(json.dumps(dict(sources=sources, minor_points_on_land=len(set(overlap[0])),
                          grids={w:audit(w,layers,presets) for w in (4096,8192,16384)}),indent=2))
