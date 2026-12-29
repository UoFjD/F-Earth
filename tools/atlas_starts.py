"""Compile the Atlas map controls and sample safe land from the actual fitted map."""
import json
import re

import numpy as np
from rasterio.features import rasterize
from rasterio.transform import from_bounds
from scipy import ndimage


# Eight candidate pump pads around the spawn. They avoid the freeplay wreck
# at (-5, -6) and its western debris trail. East is reserved for fallback.
WELL_TILES = ((12, -4), (8, -10), (0, -14), (-6, -13),
              (-10, 9), (-4, 13), (5, 12), (11, 6))
WELL_FALLBACK = (10, 0)


def well_masks(coast, catalog, windows=(), waterways=()):
    """Check the 5x5 clearing against the fitted coast before any spawn fill.

    For a random land window the clearing sweeps the full range of possible
    origins. River bends and coastline noise may still move the final shore.
    """
    import shapely as sh

    sites = [(s["lon"], s["lat"], 0.0) for r in catalog["regions"] for s in r["sites"]]
    lon, lat, jitter = np.asarray([*sites, *windows], dtype=float).T[:, :, None, None]
    scale = np.asarray(catalog["scales"], dtype=float)[:, None]
    dx, dy = np.asarray(WELL_TILES).T
    x, y = lon + dx / scale, lat - dy / scale
    radius = jitter + 2 / scale
    pads = sh.box(x - radius, y - radius, x + radius, y + radius)
    sh.prepare(coast)
    dry = sh.contains_properly(coast, pads)
    if waterways:
        channels = sh.STRtree([sh.LineString(w["points"]) for w in waterways])
        # Conservative half-width for major rivers, smaller rivers and canals.
        buffer = np.maximum(1.5, 4.5 * 1.12 * (scale / 270) ** 0.75) / scale
        near, _ = channels.query(pads.ravel(), predicate="dwithin",
                                 distance=np.broadcast_to(buffer, pads.shape).ravel())
        dry.flat[near] = False
    masks = np.packbits(dry, axis=-1, bitorder="little")[..., 0].tolist()
    return {"sites": masks[:len(sites)], "land": masks[len(sites):]}


def land_windows(field, waterways, limit=185):
    """Stratify by land area, then give each seed room to move in both axes.

    The chessboard distance bounds a whole square, including its corners.
    Leave a margin for the bent coast and river width. Never use the city
    catalogue, hand-picked coordinates or a second model of the continents.
    """
    h, w = field.shape
    pixel = 360 / w
    lat = 90 - (np.arange(h) + .5) * 180 / h
    land = (field > 0) & ((lat < 85) & (lat > -60))[:, None]
    if waterways:
        lines = ({"type": "LineString", "coordinates": rec["points"]} for rec in waterways)
        water = rasterize(lines, out_shape=(h, w), all_touched=True,
                          transform=from_bounds(-180, -90, 180, 90, w, h))
        land[water != 0] = False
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
