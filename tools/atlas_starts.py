"""Compile the Atlas map controls and sample safe land from the actual fitted map."""
import json
import re

import numpy as np
from rasterio.features import rasterize
from rasterio.transform import from_bounds
from scipy import ndimage


# Eight candidate pump pads around the spawn. They avoid the freeplay wreck
# at (-5, -6) and its western trail; the last value is the sole fallback.
WELL_TILES = ((12, -4), (8, -10), (0, -14), (-6, -13),
              (-10, 9), (-4, 13), (5, 12), (11, 6))
WELL_FALLBACK = (10, 0)


def _land_mask(field, waterways=(), *, latitude_limits=False):
    field = np.asarray(field)
    h, w = field.shape
    land = field > 0
    if latitude_limits:
        lat = 90 - (np.arange(h) + .5) * 180 / h
        land = land & ((lat < 85) & (lat > -60))[:, None]
    if waterways:
        lines = ({"type": "LineString", "coordinates": rec["points"]}
                 for rec in waterways)
        water = rasterize(lines, out_shape=(h, w), all_touched=True,
                          transform=from_bounds(-180, -90, 180, 90, w, h))
        land = land & (water == 0)
    return land


def _rect_land(land, lon_min, lon_max, lat_min, lat_max):
    """True when every model pixel touched by the lon/lat rectangle is land."""
    h, w = land.shape
    if lat_min < -90 or lat_max > 90 or lon_max < lon_min or lat_max < lat_min:
        return False
    row0 = max(0, int(np.floor((90 - lat_max) / 180 * h)))
    row1 = min(h - 1, int(np.ceil((90 - lat_min) / 180 * h)) - 1)
    if row0 > row1:
        return False
    if lon_max - lon_min >= 360:
        return bool(land[row0:row1 + 1].all())
    col0 = int(np.floor((lon_min + 180) / 360 * w))
    col1 = int(np.ceil((lon_max + 180) / 360 * w)) - 1
    if col1 < col0:
        return False
    if col1 - col0 + 1 >= w:
        return bool(land[row0:row1 + 1].all())
    cols = np.mod(np.arange(col0, col1 + 1), w)
    return bool(land[row0:row1 + 1][:, cols].all())


def _pad_rect(lon, lat, scale, dx, dy, jitter=0.0):
    return (lon - jitter + (dx - 2) / scale,
            lon + jitter + (dx + 3) / scale,
            lat - jitter - (dy + 3) / scale,
            lat + jitter - (dy - 2) / scale)


def well_masks(field, catalog, windows=(), waterways=()):
    """Return 8-bit all-land pad masks for fixed sites and surveyed land windows."""
    land = _land_mask(field, waterways)
    scales = catalog["scales"]
    def masks_at(lon, lat, jitter):
        result = []
        for scale in scales:
            mask = 0
            for bit, (dx, dy) in enumerate(WELL_TILES):
                if _rect_land(land, *_pad_rect(lon, lat, scale, dx, dy, jitter)):
                    mask |= 1 << bit
            result.append(mask)
        return result
    sites = [masks_at(site["lon"], site["lat"], 0.0)
             for region in catalog["regions"] for site in region["sites"]]
    land_rows = [masks_at(lon, lat, radius) for lon, lat, radius in windows]
    return {"sites": sites, "land": land_rows}


def land_windows(field, waterways, limit=185):
    """Stratify by land area, then give each seed room to move in both axes.

    The chessboard distance bounds a whole square, including its corners.
    Leave a margin for the bent coast and river width. Never use the city
    catalogue, hand-picked coordinates or a second model of the continents.
    """
    h, w = field.shape
    pixel = 360 / w
    lat = 90 - (np.arange(h) + .5) * 180 / h
    land = _land_mask(field, waterways, latitude_limits=True)
    distance = ndimage.distance_transform_cdt(np.pad(land, 1), metric="chessboard")[1:-1, 1:-1]
    margin = 3 if w >= 128 else 1
    eligible = distance >= margin
    counts = eligible.sum(axis=1)
    n = min(limit, int(counts.sum()))
    if not n:
        raise ValueError("No land suitable for random starts")
    # Quantiles of the spherical area of each row, with a golden-ratio
    # sequence along the parallel. Deterministic and independent of Python RNG.
    cumulative = (counts * np.cos(np.radians(lat))).cumsum()
    rows = np.searchsorted(cumulative, (np.arange(n) + .5) * cumulative[-1] / n)
    result = []
    for i, y in enumerate(rows):
        cols = np.flatnonzero(eligible[y])
        x = cols[int(((.5 + i * .6180339887498949) % 1) * len(cols))]
        radius = min((distance[y, x] - margin + .25) * pixel, 4., 85 - lat[y], lat[y] + 60)
        result.append(tuple(round(float(t), 6) for t in ((x+.5)*pixel-180, lat[y], radius)))
    return result


def catalog(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    regions = data.get("regions")
    if not isinstance(regions, list) or not regions:
        raise ValueError("Invalid regions or scale choices")
    seen = set()
    for region in regions:
        if not region["sites"]:
            raise ValueError("Empty start region")
        for record in (region, *region["sites"]):
            key = record["id"]
            if key in seen or not re.fullmatch(r"[a-z][a-z0-9_]*", key):
                raise ValueError(f"Duplicate or invalid start id: {key}")
            seen.add(key)
            for lang in ("en", "zh"):
                if not record[lang].strip() or len(record[lang].splitlines()) != 1:
                    raise ValueError(f"Invalid {lang} label for {key}")
        for site in region["sites"]:
            if (not -180 <= site["lon"] < 180 or not -85 <= site["lat"] <= 85 or
                    any(round(site[key], 2) != site[key] for key in ("lon", "lat"))):
                raise ValueError(f"Invalid start coordinates: {site['id']}")
    scales = data.get("scales")
    default_scale = data.get("default_scale")
    if (not isinstance(scales, list) or not scales or
            any(type(s) is not int or not 32 <= s <= 256 for s in scales) or
            any(a >= b for a, b in zip(scales, scales[1:]))):
        raise ValueError("Invalid regions or scale choices")
    if type(default_scale) is not int or default_scale not in scales:
        raise ValueError("Invalid default scale")
    return data


def emit(data, windows, wells=None):
    # IDs are checked above. Only include game data in the Lua module.
    lines = ["return {", f"  default_scale = {data['default_scale']},",
             "  scales = {" + ", ".join(map(str, data["scales"])) + "},",
             "  regions = {"]
    for region in data["regions"]:
        lines.append('    {id = "%s", sites = {' % region["id"])
        for s in region["sites"]:
            lines.append('      {id = "%s", lon = %s, lat = %s},' % (s["id"], s["lon"], s["lat"]))
        lines.append("    }},")
    lines.extend(["  },", "  land = {"])
    lines.extend(f"    {{{x}, {y}, {r}}}," for x, y, r in windows)
    lines.append("  },")
    if wells is not None:
        lines.extend([
            "  well = {",
            "    tiles = {" + ",".join("{%d,%d}" % tile for tile in WELL_TILES) + "},",
            "    fallback = {%d,%d}," % WELL_FALLBACK,
            "    sites = {",
        ])
        lines.extend("      {" + ",".join(map(str, row)) + "},"
                     for row in wells["sites"])
        lines.extend(["    },", "    land = {"])
        lines.extend("      {" + ",".join(map(str, row)) + "},"
                     for row in wells["land"])
        lines.extend(["    },", "  },"])
    return "\n".join([*lines, "}", ""])

def localise(data, templates, locale):
    """The menu labels are locale keys, not prototype localised_name values."""
    lang = "zh" if locale == "zh-CN" else "en"
    labels = []
    for i, r in enumerate(data["regions"], 4):
        labels.append(f"fe_{i:02d}_{r['id']}={r[lang]}")
    options = []
    for r in data["regions"]:
        options.append(f"fe_region_{r['id']}={r[lang]}")
        # Each native selector sizes itself to its longest entry. Keep the
        # random choice identical in every region, including short lists.
        random = "随机地点（当前区域）" if lang == "zh" else "Random location in this region"
        options.append(f"fe_random_{r['id']}={random}")
        for s in r["sites"]:
            options.append(f"fe_start_{s['id']}={s[lang]}")
    for scale in data["scales"]:
        unit = "格 / 度" if lang == "zh" else "tiles per degree"
        default = "（默认值）" if lang == "zh" else " (default)"
        label = f"{scale} {unit}" + (default if scale == data["default_scale"] else "")
        options.append(f"fe_scale_{scale}={label}")
    template = (templates / (locale + ".cfg")).read_text(encoding="utf-8")
    return template.replace("{regions}", "\n".join(labels)).replace("{options}", "\n".join(options))
