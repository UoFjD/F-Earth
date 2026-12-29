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
# Number of full deposits and typical core radius on the smallest map.
# Other sites still affect ordinary patches in the surrounding district.
PRIMARY = {"iron": (16, 32), "copper": (16, 31), "coal": (16, 30),
           "oil": (16, 24), "uranium": (6, 26)}
SCALES = tuple(json.loads((WIKIDATA.parents[1] / "atlas/starts.json").read_text())["scales"])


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


def deposit_tiers(sites, scores, count):
    """First playable scale at which each fixed site supports a full patch.

    Rank by source strength within this commodity. Nearby sites compete for
    the same railway catchment. Keep earlier picks as the world grows.
    """
    x, y = np.asarray(sites).T
    value = np.array([scores[p] for p in sites])
    # Ties retain the spatial order from select(), including ungraded mines.
    rank = np.searchsorted(np.sort(value), value, side="right") / len(sites)
    separation = np.full(len(sites), np.inf)
    levels = np.zeros(len(sites), dtype=int)
    for scale in SCALES:
        target = min(len(sites), round(count * (scale / SCALES[0])**2))
        for _ in range(target - np.count_nonzero(levels)):
            priority = rank * np.minimum(1., separation * (scale / 800)**2)
            i = int(np.argmax(np.where(levels, -1., priority)))
            levels[i] = scale
            dx = np.abs(x - x[i])
            separation = np.minimum(separation, np.minimum(dx, 360 - dx)**2 + (y - y[i])**2)
    return levels.tolist()


def _deposit_fields(key, sites, records):
    count, radius = PRIMARY[key]
    scores = {}
    for x, y, score in records:
        scores[x, y] = max(score, scores.get((x, y), 0.))
    tiers = deposit_tiers(sites, scores, count)
    groups = {}
    for (x, y), tier in zip(sites, tiers, strict=True):
        groups.setdefault(tier, []).append(f"{_offset(x)}^2 + (fe_lat - ({y:.7f}))^2")
    # Once every source is active, grow the footprint with map area.
    prefix = "fe_ore_" + key
    growth = math.sqrt(count / len(sites)) / SCALES[0]
    yield (f'  {{type="noise-expression",name="{prefix}_radius",'
           f'expression="{radius} * max(1, fe_scale * {growth:.10g})"}},')
    terms = []
    for tier, calls in sorted(groups.items()):
        dist = min_tree(calls)
        if tier > SCALES[0]:
            # Clamp just the inner core for minor sites. The maximum size
            # multiplier is 2 and the bounded edge warp is less than 0.5.
            floor = f"if(fe_scale < {tier}, (3 * {prefix}_radius / fe_scale)^2, 0)"
            dist = f"max({dist}, {floor})"
        terms.append(dist)
    yield (f'  {{type="noise-expression",name="{prefix}_distance",'
           f'expression="fe_scale * sqrt({min_tree(terms)})"}},')


def compile_deposits(data_dir, field, *, coasts=(), fetch=False):
    by_resource = raw_sites(data_dir, fetch=fetch)
    out = ["data:extend({"]
    report = {}
    for key, limit in LIMITS.items():
        sites = select(by_resource[key], field, limit, coasts=coasts)
        out.extend(_deposit_fields(key, sites, by_resource[key]))
        report[key] = dict(source_sites=len(by_resource[key]), centres=len(sites),
                           north=sum(y >= 0 for x, y in sites),
                           south=sum(y < 0 for x, y in sites))
    out.append("})")
    return "\n".join(out) + "\n", report
