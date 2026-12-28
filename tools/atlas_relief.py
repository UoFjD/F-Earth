"""Compile global Atlas ridge-chain bank fields from 10 arcminute relief."""
from __future__ import annotations

from collections import namedtuple
import math

import numpy as np
import rasterio
from scipy.ndimage import gaussian_filter, map_coordinates

import atlas_sources
import emit_earth
import terra_segments as ts

GRID_SHAPE = (1080, 2160)
GRID_BOUNDS = (-180.0, -90.0, 180.0, 90.0)
PIXELS_PER_DEGREE = 6.0
BLOCK_SIZE = 15
MAX_SEGMENTS = 620
PEAK_HEIGHT = 350.0
PEAK_SALIENCE = 450.0
MIN_PATH_HEIGHT = 220.0
PATH_SAMPLES = 11
NEIGHBOR_LIMIT = 1.83
STRENGTH_STRONG = 0.095
STRENGTH_WEAK = 0.055
WARP_TILES = 6.5
WARP_WAVELENGTH = 40.0
WARP_SEED_X = 4811
WARP_SEED_Y = 4812
# At 30 tiles/degree the cooling reach is at most .28 + 5/30 degrees,
# plus a component-wise displacement of 6.5/30. Both shrink thereafter.
SNOW_MARGIN = 0.68

Peak = namedtuple(
    "Peak", "block_row block_col row col salience height")
Link = namedtuple(
    "Link", "start_peak end_peak score midpoint_latitude")


def _dataset_bounds(dataset, width, height):
    bounds = getattr(dataset, "bounds", None)
    if bounds is not None:
        return tuple(float(value) for value in bounds)
    transform = getattr(dataset, "transform", None)
    if transform is None:
        raise ValueError("relief dataset has no bounds or transform")
    left = float(transform.c)
    top = float(transform.f)
    return (
        left,
        top + height * float(transform.e),
        left + width * float(transform.a),
        top,
    )


def _read_relief(dataset):
    count = getattr(dataset, "count", 1)
    if count != 1:
        raise ValueError("relief dataset must have exactly one band")
    width = getattr(dataset, "width", None)
    height = getattr(dataset, "height", None)
    if width is None or height is None:
        shape = getattr(dataset, "shape", None)
        if shape is not None and len(shape) == 2:
            height, width = int(shape[0]), int(shape[1])
    if (width, height) != (GRID_SHAPE[1], GRID_SHAPE[0]):
        raise ValueError("relief grid must be 1080x2160")
    bounds = _dataset_bounds(dataset, width, height)
    if not np.allclose(bounds, GRID_BOUNDS, rtol=0.0, atol=1e-6):
        raise ValueError("relief grid bounds must be (-180,-90,180,90)")
    transform = getattr(dataset, "transform", None)
    if transform is not None:
        if transform.a <= 0.0 or transform.e >= 0.0:
            raise ValueError("relief grid must be north-first")
        if transform.b != 0.0 or transform.d != 0.0:
            raise ValueError("relief grid must be axis-aligned")

    scales = getattr(dataset, "scales", None)
    offsets = getattr(dataset, "offsets", None)
    scale = 1.0 if scales is None else tuple(
        float(value) for value in scales)
    offset = 0.0 if offsets is None else tuple(
        float(value) for value in offsets)
    if scales is not None:
        if len(scale) != 1 or not math.isfinite(scale[0]) or scale[0] <= 0.0:
            raise ValueError("relief dataset needs one positive finite scale")
        scale = scale[0]
    if offsets is not None:
        if len(offset) != 1 or not math.isfinite(offset[0]):
            raise ValueError("relief dataset needs one finite offset")
        offset = offset[0]

    try:
        raw = dataset.read(1, masked=True)
    except TypeError:
        raw = dataset.read(1)
    array = np.ma.asarray(raw)
    if np.any(np.ma.getmaskarray(array)):
        raise ValueError("relief grid contains missing data")
    values = np.asarray(np.ma.getdata(array), dtype=np.float64)
    if values.shape != (GRID_SHAPE[0], GRID_SHAPE[1]):
        raise ValueError("relief array shape does not match 1080x2160")
    if not np.all(np.isfinite(values)):
        raise ValueError("relief grid contains non-finite values")
    values = values * scale + offset
    if not np.all(np.isfinite(values)):
        raise ValueError("decoded relief contains non-finite values")
    return np.maximum(0.0, values)


def _load_relief(data_dir, *, fetch=False):
    path = atlas_sources.source(data_dir, "relief", fetch=fetch)
    with rasterio.open(path) as dataset:
        return _read_relief(dataset)


def _smooth(z, sigma):
    return gaussian_filter(z, sigma, mode=("nearest", "wrap"))


def _compute_fields(z):
    z = np.asarray(z, dtype=np.float64)
    if z.ndim != 2 or z.size == 0 or not np.all(np.isfinite(z)):
        raise ValueError("relief grid must be a finite 2-D array")
    h = _smooth(z, 1.3)
    mean = _smooth(z, 8.0)
    moment = _smooth(z * z, 8.0)
    sd = np.sqrt(np.maximum(0.0, moment - mean * mean))
    salience = np.maximum(
        0.0,
        0.75 * (h - mean) + 0.12 * np.minimum(2400.0, h) + 0.6 * sd)
    return h, mean, sd, salience


def _find_peaks(h, salience, block_size=BLOCK_SIZE):
    height, width = h.shape
    eligible = (h > PEAK_HEIGHT) & (salience >= PEAK_SALIENCE)
    peaks = []
    for row_start in range(0, height, block_size):
        row_end = min(height, row_start + block_size)
        for col_start in range(0, width, block_size):
            col_end = min(width, col_start + block_size)
            block = eligible[row_start:row_end, col_start:col_end]
            if not np.any(block):
                continue
            rows, cols = np.nonzero(block)
            best = max(
                range(rows.size),
                key=lambda index: (
                    float(salience[row_start + rows[index],
                                   col_start + cols[index]]),
                    float(h[row_start + rows[index],
                            col_start + cols[index]]),
                    -int(rows[index]),
                    -int(cols[index]),
                ))
            row = row_start + int(rows[best])
            col = col_start + int(cols[best])
            peaks.append(Peak(
                row_start // block_size,
                col_start // block_size,
                row,
                col,
                float(salience[row, col]),
                float(h[row, col]),
            ))
    peaks.sort(key=lambda peak: (peak.block_row, peak.block_col))
    return peaks


def _pixel_degrees(row, col):
    return (
        (col + 0.5) / PIXELS_PER_DEGREE - 180.0,
        90.0 - (row + 0.5) / PIXELS_PER_DEGREE,
    )


def _segment_samples(row_start, col_start, row_end, col_end):
    fraction = np.linspace(0.0, 1.0, PATH_SAMPLES)
    rows = np.rint(row_start + fraction * (row_end - row_start)).astype(int)
    cols = np.rint(col_start + fraction * (col_end - col_start)).astype(int)
    return rows, cols


def _link_candidates(peaks, z, h, salience, block_size=BLOCK_SIZE):
    by_block = {
        (peak.block_row, peak.block_col): peak for peak in peaks
    }
    offsets = ((0, 1), (1, -1), (1, 0), (1, 1))
    links = []
    for peak in sorted(peaks, key=lambda item: (
            item.block_row, item.block_col)):
        for d_row, d_col in offsets:
            other = by_block.get((
                peak.block_row + d_row, peak.block_col + d_col))
            if other is None:
                continue
            distance = math.hypot(
                other.row - peak.row, other.col - peak.col)
            if distance > NEIGHBOR_LIMIT * block_size:
                continue
            rows, cols = _segment_samples(
                peak.row, peak.col, other.row, other.col)
            if (np.any(h[rows, cols] < MIN_PATH_HEIGHT)
                    or np.any(z[rows, cols] <= 0.0)):
                continue
            mean_salience = float(np.mean(salience[rows, cols]))
            start_lat = 90.0 - (peak.row + 0.5) / PIXELS_PER_DEGREE
            end_lat = 90.0 - (other.row + 0.5) / PIXELS_PER_DEGREE
            mid_lat = 0.5 * (start_lat + end_lat)
            score = (
                0.5 * mean_salience
                + 0.5 * min(peak.salience, other.salience)
            ) * max(0.0, math.cos(math.radians(mid_lat))) ** 0.8
            links.append(Link(peak, other, float(score), mid_lat))
    return links


def _acute_turn(endpoint, incumbent, candidate):
    old_col = incumbent.col - endpoint.col
    old_row = incumbent.row - endpoint.row
    new_col = candidate.col - endpoint.col
    new_row = candidate.row - endpoint.row
    return old_col * new_col + old_row * new_row > 0.0


def _greedy_select(links, max_segments=MAX_SEGMENTS):
    ordered = sorted(
        links,
        key=lambda link: (
            -link.score,
            link.start_peak.block_row,
            link.start_peak.block_col,
            link.end_peak.block_row,
            link.end_peak.block_col,
        ))
    selected = []
    degrees = {}
    incident = {}
    for link in ordered:
        if len(selected) >= max_segments:
            break
        start_peak, end_peak = link.start_peak, link.end_peak
        if (degrees.get(start_peak, 0) >= 2
                or degrees.get(end_peak, 0) >= 2):
            continue
        start_old = incident.get(start_peak)
        end_old = incident.get(end_peak)
        if start_old is not None and _acute_turn(
                start_peak, start_old, end_peak):
            continue
        if end_old is not None and _acute_turn(
                end_peak, end_old, start_peak):
            continue
        selected.append(link)
        degrees[start_peak] = degrees.get(start_peak, 0) + 1
        degrees[end_peak] = degrees.get(end_peak, 0) + 1
        incident[start_peak] = end_peak
        incident[end_peak] = start_peak
    return selected


def _select_from_fields(z, h, salience, block_size=BLOCK_SIZE,
                        max_segments=MAX_SEGMENTS):
    peaks = _find_peaks(h, salience, block_size)
    links = _link_candidates(
        peaks, z, h, salience, block_size)
    return _greedy_select(links, max_segments)


def _split_strength(links):
    if not links:
        return [], []
    strong_count = max(1, (len(links) + 2) // 3)
    return list(links[:strong_count]), list(links[strong_count:])


def _segment_records(links):
    strong, weak = _split_strength(links)
    coefficients = {}
    for link in strong:
        coefficients[id(link)] = STRENGTH_STRONG
    for link in weak:
        coefficients[id(link)] = STRENGTH_WEAK
    records = []
    for link in links:
        start = _pixel_degrees(
            link.start_peak.row, link.start_peak.col)
        end = _pixel_degrees(link.end_peak.row, link.end_peak.col)
        records.append({
            "start": start,
            "end": end,
            "score": float(link.score),
            "coefficient": coefficients[id(link)],
            "midpoint_latitude": float(link.midpoint_latitude),
        })
    return records


def _extract_links(data_dir, *, fetch=False):
    z = _load_relief(data_dir, fetch=fetch)
    h, _mean, _sd, salience = _compute_fields(z)
    return _select_from_fields(z, h, salience)


def select_segments(data_dir, *, fetch=False):
    """Return selected ridge links in deterministic selection order."""
    return _segment_records(_extract_links(data_dir, fetch=fetch))


def _group_expression(links, coefficient):
    calls = []
    for link in links:
        start = _pixel_degrees(
            link.start_peak.row, link.start_peak.col)
        end = _pixel_degrees(link.end_peak.row, link.end_peak.col)
        call = ts.axis_seg_call(start, end, "river")
        if call is not None:
            calls.append(call)
    if not calls:
        return None
    return (
        f"clamp({coefficient} * fe_scale, 5, 46) - "
        f"sqrt({ts.min_tree(calls)}) * fe_scale")


def needs_snow(start, end, temperature):
    """Conservative climate bounds on a warped segment's entire support."""
    height, width = temperature.shape
    x0, x1 = sorted((start[0], end[0]))
    y0, y1 = sorted((start[1], end[1]))

    def knots(low, high):
        return [low, *range(math.ceil(low), math.floor(high) + 1), high]

    # Bilinear interpolation has extrema at cell corners. Include every
    # grid crossing inside the box, wrap longitude and clamp the poles.
    cols = knots((180+x0-SNOW_MARGIN)*width/360, (180+x1+SNOW_MARGIN)*width/360)
    rows = knots((90-y1-SNOW_MARGIN)*(height-1)/180, (90-y0+SNOW_MARGIN)*(height-1)/180)
    coords = np.meshgrid(np.clip(rows, 0, height-1), cols, indexing="ij")
    values = map_coordinates(temperature, coords, order=1, mode="grid-wrap", output=float)
    # AB temperature -20..150 shifts the air by -5.6..8. Cooling removes
    # at most 12 more. Above 21 the ground stays above the snow boundary
    # (3) with slack. Below -10 the palette already saturates at -20.
    return bool(values.min() <= 21 and values.max() >= -10)


def _bank(name, strong, weak, local_expressions, extra=None):
    terms = [extra] if extra else []
    for group, coefficient in (
            (strong, STRENGTH_STRONG), (weak, STRENGTH_WEAK)):
        term = _group_expression(group, coefficient)
        if term is not None:
            terms.append(term)
    if not terms:
        expression = "-10000000" if name == "fe_snow_bank" else "-1000"
    elif len(terms) == 1:
        expression = terms[0]
    else:
        expression = "max(" + ", ".join(terms) + ")"
    functions = {"axis_seg": ts.AXIS_SEG_FN} if strong or weak else None
    return emit_earth._emit_noise_prototype(name, expression, local_expressions, functions)


def _emit_lua(links, temperature):
    strong, weak = _split_strength(links)
    warp = {
        "X": (
            f"fe_lon + {WARP_TILES} * clamp(basis_noise("
            f"x / {WARP_WAVELENGTH}, y / {WARP_WAVELENGTH}, "
            f"map_seed, {WARP_SEED_X}, 1, 1), -1, 1) / fe_scale"),
        "Y": (
            f"fe_lat + {WARP_TILES} * clamp(basis_noise("
            f"x / {WARP_WAVELENGTH}, y / {WARP_WAVELENGTH}, "
            f"map_seed, {WARP_SEED_Y}, 1, 1), -1, 1) / fe_scale"),
    }
    if temperature is None:
        blocks = [_bank("fe_ridge_bank", strong, weak, warp)]
        snow_count = len(links)
    else:
        # Preserve strength assignment and emit every segment exactly once.
        # Cliffs take the maximum over both sets. Tile only reads the first.
        cold, other = ([], []), ([], [])
        for i, group in enumerate((strong, weak)):
            for link in group:
                a, b = link.start_peak, link.end_peak
                use = needs_snow(_pixel_degrees(a.row, a.col), _pixel_degrees(b.row, b.col),
                                 temperature)
                (cold if use else other)[i].append(link)
        snow_count = sum(map(len, cold))
        xy = {"X": "fe_ridge_x", "Y": "fe_ridge_y"}
        blocks = [emit_earth._emit_noise_prototype(xy[key], expr) for key, expr in warp.items()]
        blocks.append(_bank("fe_snow_bank", *cold, xy))
        blocks.append(_bank("fe_ridge_bank", *other, xy, "fe_snow_bank" if snow_count else None))
    return "data:extend({\n" + "\n".join(blocks) + "\n})\n", snow_count


def compile_relief(data_dir, *, fetch=False, temperature=None):
    """Return standalone fe_ridge_bank Lua and its budget summary."""
    links = _extract_links(data_dir, fetch=fetch)
    lua_text, snow_count = _emit_lua(links, temperature)
    strong, weak = _split_strength(links)
    north = sum(1 for link in links if link.midpoint_latitude >= 0.0)
    south = len(links) - north
    report = {
        "terms": len(links) + 2,
        "segments": len(links),
        "snow_segments": snow_count,
        "strong": len(strong),
        "weak": len(weak),
        "hemispheres": {"north": north, "south": south},
    }
    return lua_text, report
