"""Select globally distributed resource bonuses from independent site records.

These inputs report activity and known deposits, not exhaustive reserves.
A missing record never suppresses ordinary patches. No coal or metal production
number is directly comparable with a crude-oil field's reported output.
"""
from __future__ import annotations

import csv
from hashlib import sha256
import json
import math
from pathlib import Path

import numpy as np
import shapely

from atlas_sources import source
from terra_segments import min_tree

WIKIDATA = Path(__file__).resolve().parents[1] / "data-src/uranium.json"
WIKIDATA_SHA = "fb8be126eea0617ae2018b61303009ccb031545da84047abb829d13e0525160b"
# Reviewed source IDs, scoped to the pinned tables. Never insert replacement
# coordinates. See docs/research/resources.md for the corroborating evidence.
EXCLUSIONS = json.loads(WIKIDATA.with_name("deposit-exclusions.json").read_bytes())
GEM = {"iron": "capacity", "coal": "prod-coal", "oil": "prod-oil"}
LIMITS = {"iron": 125, "copper": 135, "coal": 125, "oil": 135, "uranium": 80}


def numeric(value):
    try:
        x = float(value)
    except (ValueError, TypeError):
        return 0.
    return x if math.isfinite(x) and x > 0 else 0.


def site(x, y, weight):
    x, y = float(x), float(y)
    if not (-180 <= x <= 180 and -90 <= y <= 90):
        raise ValueError("Invalid geographic site")
    return x, y, float(weight)


def gem_sites(data, key):
    for feature in data["features"]:
        p = feature["properties"]
        if p["status"] != "operating" or p["location-accuracy"] == "country-level only":
            continue
        if p.get("project-id") in EXCLUSIONS[key]:
            continue
        value = p.get(GEM[key])
        weight = numeric(value)
        if key == "coal" and (value is None or not str(value).strip()):
            weight = numeric(p.get("capacity"))
        if weight and p.get("Latitude") not in (None, "") and p.get("Longitude") not in (None, ""):
            yield site(p["Longitude"], p["Latitude"], weight)


def raw_sites(data_dir, *, fetch=False):
    result = {}
    for key in GEM:
        path = source(data_dir, key, fetch=fetch)
        result[key] = list(gem_sites(json.loads(path.read_bytes()), key))
    copper = []
    for kind in ("porphyry", "sed", "vms"):
        layer = f"copper_{kind}"
        path = source(data_dir, layer, fetch=fetch)
        with path.open(encoding="latin-1", newline="") as f:
            for row in csv.DictReader(f):
                if row["rec_id"] in EXCLUSIONS.get(layer, {}):
                    continue
                grade = numeric(row["cugrd"])
                # Volcanogenic massive sulfides can be principally zinc or lead.
                if kind != "vms" or grade:
                    copper.append(site(row["longitude"], row["latitude"],
                                       max(1, numeric(row["oreton"]) * grade)))
    result["copper"] = copper
    blob = WIKIDATA.read_bytes()
    if sha256(blob).hexdigest() != WIKIDATA_SHA:
        raise ValueError("Unexpected uranium mine snapshot")
    result["uranium"] = [site(x, y, 1) for _, x, y in json.loads(blob)["mines"]]
    return result


def select(sites, land, limit, *, coasts=()):
    """Weight geographic spread more than size after retaining the strongest site."""
    h, w = land.shape
    best = {}
    for x, y, score in sites:
        col = int((x + 180) / 360 * w) % w
        row = min(int((90 - y) / 180 * h), h-1)
        if land[row, col] > 0:
            best[x, y] = max(score, best.get((x, y), 0))
    # The 4096-column mask alone can accept sites just offshore. Check both
    # the 1:10m reference and the simplified game geometry before sampling.
    if coasts and best:
        xy = list(best)
        x, y = np.asarray(xy).T
        onshore = np.logical_and.reduce([shapely.contains_xy(g, x, y) for g in coasts])
        best = {p: best[p] for p, keep in zip(xy, onshore) if keep}
    if not best:
        raise ValueError("No land sites for this resource")
    ranked = sorted(best, key=lambda xy: (-best[xy], xy))
    lon, lat = np.deg2rad(ranked).T
    unit = np.column_stack((np.cos(lat)*np.cos(lon), np.cos(lat)*np.sin(lon), np.sin(lat)))
    weights = np.log1p([best[xy] for xy in ranked])
    weights = .25 + .75 * weights / weights[0]
    separation = np.full(len(best), 4.)
    chosen = []
    for _ in range(min(limit, len(best))):
        eligible = separation >= (2 * math.sin(math.radians(.55) / 2))**2
        if not eligible.any():
            break
        i = int(np.argmax(np.where(eligible, separation * weights, -1)))
        chosen.append(ranked[i])
        separation = np.minimum(separation, np.sum((unit-unit[i])**2, axis=1))
    return chosen


def _offset(x):
    # In resources.lua even the largest district reaches at most
    # max(3.5, 160 / 30) degrees. A centre farther than 5.5 degrees from
    # the seam cannot contribute through its periodic image at any scale.
    dx = f"(fe_lon - ({x:.7f}))"
    if abs(x) < 174.5:
        return dx
    return f"min(abs{dx}, 360 - abs{dx})"


def compile_deposits(data_dir, field, *, coasts=(), fetch=False):
    by_resource = raw_sites(data_dir, fetch=fetch)
    out = ["data:extend({"]
    report = {}
    for key, limit in LIMITS.items():
        sites = select(by_resource[key], field, limit, coasts=coasts)
        calls = []
        for x, y in sites:
            calls.append(f"{_offset(x)}^2 + (fe_lat - ({y:.7f}))^2")
        out.append('  {type="noise-expression",name="fe_ore_' + key +
                   '_distance",expression="fe_scale * sqrt(' + min_tree(calls) + ')"},')
        report[key] = dict(source_sites=len(by_resource[key]), centres=len(sites),
                           north=sum(y >= 0 for x, y in sites),
                           south=sum(y < 0 for x, y in sites))
    out.append("})")
    return "\n".join(out) + "\n", report
