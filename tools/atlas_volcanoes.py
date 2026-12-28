"""Select recent land volcanoes from the Smithsonian GVP Holocene catalogue."""
from __future__ import annotations

import csv
from hashlib import sha256
import math
from pathlib import Path
from typing import NamedTuple

import numpy as np
import shapely as sh

from emit_earth import _emit_noise_prototype
from terra_segments import min_tree

CATALOG = Path(__file__).resolve().parents[1] / "data-src/volcanoes.csv"
DIGEST = "e48d1c22a71dfc43743a7398ce53790e21807ffee84823e431328100a7379e1c"
MAX_VENTS = 80
YEAR = 2026  # Epoch of the pinned snapshot, independent of build time.
# The coast warp reaches 0.0366 degrees on either axis. Allow a half-tile
# at 270 tiles/degree in addition to its diagonal displacement.
SHORE_MARGIN = 0.055


class Vent(NamedTuple):
    number: int
    lon: float
    lat: float
    height: int | None
    year: int | None


def read_catalog():
    blob = CATALOG.read_bytes()
    if sha256(blob).hexdigest() != DIGEST:
        raise ValueError("Unexpected GVP volcano snapshot")
    rows = csv.reader(blob.decode("utf-8").splitlines())
    next(rows)
    return [Vent(int(n), float(x), float(y), int(h) if h else None, int(t) if t else None)
            for n, x, y, h, t in rows]


def select(records, land):
    coast = land.boundary
    candidates = sorted(v for v in records if (v.height or 0) > 0 and (v.year or 0) >= 1500
                        and v.lat >= -60 and sh.contains_xy(land, v.lon, v.lat)
                        and not sh.dwithin(coast, sh.Point(v.lon, v.lat), SHORE_MARGIN))
    if not candidates:
        raise ValueError("No recent volcano on playable land")
    lon, lat = np.radians([(v.lon, v.lat) for v in candidates]).T
    unit = np.column_stack((np.cos(lat)*np.cos(lon), np.cos(lat)*np.sin(lon), np.sin(lat)))
    # Prefer recent activity and relief. Saturate the spacing reward at 3°
    # so isolated old cones cannot displace whole active volcanic belts.
    weight = np.array([1 / (1 + (YEAR-v.year)/50) + .4 * min(v.height/3000, 1)
                       for v in candidates])
    minimum = 2 * math.sin(math.radians(.55) / 2)
    cap = 2 * math.sin(math.radians(3) / 2)
    gap = np.full(len(unit), cap)
    chosen = []
    while len(chosen) < MAX_VENTS and np.any(gap >= minimum):
        i = int(np.argmax(np.where(gap >= minimum, weight * np.sqrt(gap), -1)))
        chosen.append(candidates[i])
        gap = np.minimum(gap, np.linalg.norm(unit - unit[i], axis=1))
    return chosen


def emit(vents):
    distances = []
    for v in vents:
        dx = f"(fe_lon - ({v.lon}))"
        # Radius <= 5/30 * 1.48 degrees. Only near-seam sites need wrapping.
        if abs(v.lon) >= 179.75:
            dx = f"min(abs{dx}, 360 - abs{dx})"
        distances.append(f"{dx}^2 + (fe_lat - ({v.lat}))^2")
    local = {
        "r": "clamp(0.11 * fe_scale, 5, 60)",
        "d": "fe_scale * sqrt(" + min_tree(distances) + ")",
        "flank": "clamp(basis_noise(x / r, y / r, map_seed, 7121, 1, 1), -1, 1)",
        "rim": "clamp(basis_noise(x * 3 / r, y * 3 / r, map_seed, 7122, 1, 1), -1, 1)",
    }
    # Use the same terrain gate for AB heat and the fallback ash tiles. This
    # field must stay out of climate, entity, elevation and cliff expressions.
    strength = ("(fe_spawn_dist > 185) * (elevation > 0) * "
                "max(0, 1 - d / (r * (1 + 0.31 * flank + 0.17 * rim)))")
    block = _emit_noise_prototype("fe_volcano", strength, local)
    return "data:extend({\n" + block + "\n})\n"


def compile_volcanoes(land):
    records = read_catalog()
    selected = select(records, land)
    return emit(selected), dict(terms=len(selected)+2, centres=len(selected),
                                source_sites=len(records), gvp_ids=[v.number for v in selected])
