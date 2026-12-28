"""Compile global Atlas climate fields from NCEP/NCAR monthly normals."""
from __future__ import annotations

from collections import Counter
import warnings

import numpy as np
import rasterio
from rasterio.errors import NotGeoreferencedWarning

import atlas_sources
import emit_earth

MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
SECONDS_PER_DAY = 86400.0
TEMPERATURE_GRID = (36, 19)
MOISTURE_GRID = (48, 25)
MAX_TERMS = 1884


def _read_raw(dataset, label):
    try:
        raw = dataset.read(masked=True)
    except TypeError:
        raw = dataset.read()
    array = np.ma.asarray(raw)
    if np.any(np.ma.getmaskarray(array)):
        raise ValueError(f"{label} contains missing data")
    return np.asarray(np.ma.getdata(array), dtype=np.float64)


def _apply_scales(values, scales, offsets, label):
    if scales is None and offsets is None:
        return values
    bands = values.shape[0]
    scale = (np.ones(bands, dtype=np.float64) if scales is None
             else np.asarray(scales, dtype=np.float64).reshape(-1))
    offset = (np.zeros(bands, dtype=np.float64) if offsets is None
              else np.asarray(offsets, dtype=np.float64).reshape(-1))
    if scale.size != bands or offset.size != bands:
        raise ValueError(f"{label} scale/offset count does not match bands")
    if not np.all(np.isfinite(scale)) or not np.all(np.isfinite(offset)):
        raise ValueError(f"{label} has non-finite scale/offset")
    shape = (bands,) + (1,) * (values.ndim - 1)
    return values * scale.reshape(shape) + offset.reshape(shape)


def _open_dataset(path, variable):
    return rasterio.open(f'NETCDF:"{path}":{variable}')


def _read_variable(path, variable, label):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with _open_dataset(path, variable) as dataset:
            values = _read_raw(dataset, label)
            scales = getattr(dataset, "scales", None)
            offsets = getattr(dataset, "offsets", None)
    if values.ndim != 3:
        raise ValueError(f"{label} must be a 12-band 2-D grid")
    if values.shape[0] != 12:
        raise ValueError(f"{label} must have 12 monthly bands")
    if values.shape[1] < 2 or values.shape[2] < 2:
        raise ValueError(f"{label} grid must have at least two axes")
    values = _apply_scales(values, scales, offsets, label)
    if not np.all(np.isfinite(values)):
        raise ValueError(f"{label} contains non-finite values")
    return values


def _read_axis(path, variable, label):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with _open_dataset(path, variable) as dataset:
            values = _read_raw(dataset, label)
            scales = getattr(dataset, "scales", None)
            offsets = getattr(dataset, "offsets", None)
    values = _apply_scales(values, scales, offsets, label).reshape(-1)
    if not np.all(np.isfinite(values)):
        raise ValueError(f"{label} contains non-finite values")
    return values


def _validate_axis(values, name, low, high):
    values = np.asarray(values, dtype=np.float64)
    if values.ndim != 1 or values.size < 2:
        raise ValueError(f"{name} axis needs at least two coordinates")
    if not np.all(np.isfinite(values)):
        raise ValueError(f"{name} axis contains non-finite coordinates")
    if np.any(values < low) or np.any(values > high):
        raise ValueError(f"{name} axis is outside [{low}, {high}]")
    diffs = np.diff(values)
    if np.any(diffs == 0.0):
        raise ValueError(f"{name} axis contains duplicate coordinates")
    if np.any(diffs > 0.0) and np.any(diffs < 0.0):
        raise ValueError(f"{name} axis must be strictly monotonic")
    if name == "longitude":
        if not np.all(diffs > 0.0):
            raise ValueError("longitude axis must be strictly increasing")
        if values[-1] - values[0] >= 360.0:
            raise ValueError("longitude axis must span less than 360 degrees")
    return values


def _agree_axis(first, second, name):
    if (first.shape != second.shape
            or not np.allclose(first, second, rtol=0.0, atol=1e-6)):
        raise ValueError(
            f"temperature and precipitation {name} axes do not agree")


def _annual_fields(temperature_k, precipitation_rate):
    temperature = np.asarray(temperature_k, dtype=np.float64)
    precipitation = np.asarray(precipitation_rate, dtype=np.float64)
    if (temperature.shape != precipitation.shape
            or temperature.ndim != 3 or temperature.shape[0] != 12):
        raise ValueError("climate inputs must both be 12 x lat x lon grids")
    if (not np.all(np.isfinite(temperature))
            or not np.all(np.isfinite(precipitation))):
        raise ValueError("climate inputs must be finite")
    days = np.asarray(MONTH_DAYS, dtype=np.float64)
    mean_celsius = (
        np.tensordot(days / days.sum(), temperature, axes=(0, 0))
        - 273.15)
    annual_mm = np.tensordot(
        days * SECONDS_PER_DAY, precipitation, axes=(0, 0))
    return mean_celsius, annual_mm


def _gameplay_fields(mean_celsius, annual_mm):
    mean_celsius = np.asarray(mean_celsius, dtype=np.float64)
    annual_mm = np.asarray(annual_mm, dtype=np.float64)
    if (mean_celsius.shape != annual_mm.shape
            or mean_celsius.ndim != 2
            or not np.all(np.isfinite(mean_celsius))
            or not np.all(np.isfinite(annual_mm))):
        raise ValueError("annual climate inputs must be finite 2-D grids")
    temperature = np.clip(4.0 + 0.82 * mean_celsius, -20.0, 45.0)
    denominator = np.clip(650.0 + 22.0 * mean_celsius, 420.0, 1320.0)
    moisture = np.clip(
        0.025 + 0.93 * (annual_mm - 60.0) / denominator, 0.025, 0.98)
    return temperature, moisture


def _resample(field, lat, lon, width, height):
    values = np.asarray(field, dtype=np.float64)
    lat = _validate_axis(lat, "latitude", -90.0, 90.0)
    lon = _validate_axis(lon, "longitude", -360.0, 360.0)
    if isinstance(width, bool) or isinstance(height, bool):
        raise ValueError("output grid dimensions must be positive integers")
    if not isinstance(width, (int, np.integer)) or not isinstance(
            height, (int, np.integer)):
        raise ValueError("output grid dimensions must be positive integers")
    width, height = int(width), int(height)
    if width < 1 or height < 2:
        raise ValueError("output grid needs width >= 1 and height >= 2")
    if values.ndim != 2 or values.shape != (lat.size, lon.size):
        raise ValueError("field shape does not match latitude/longitude axes")
    if not np.all(np.isfinite(values)):
        raise ValueError("field contains non-finite values")

    if lat[0] < lat[-1]:
        sorted_lat, sorted_values = lat, values
    elif lat[0] > lat[-1]:
        sorted_lat, sorted_values = lat[::-1], values[::-1, :]
    else:
        raise ValueError("latitude axis must be strictly monotonic")

    target_lon = (
        -180.0 + np.arange(width, dtype=np.float64) * (360.0 / width))
    base = lon[0]
    source_x = lon - base
    target_x = np.mod(target_lon - base, 360.0)
    extended_x = np.concatenate((source_x, np.array([360.0])))
    extended_values = np.concatenate(
        (sorted_values, sorted_values[:, :1]), axis=1)
    index = np.searchsorted(extended_x, target_x, side="right") - 1
    index = np.clip(index, 0, source_x.size - 1)
    x0 = extended_x[index]
    x1 = extended_x[index + 1]
    weight_x = (target_x - x0) / (x1 - x0)
    lon_values = (
        extended_values[:, index] * (1.0 - weight_x)
        + extended_values[:, index + 1] * weight_x)

    target_lat = (
        90.0 - np.arange(height, dtype=np.float64) * (180.0 / (height - 1)))
    row = np.searchsorted(sorted_lat, target_lat, side="right") - 1
    row = np.clip(row, 0, sorted_lat.size - 2)
    lat0 = sorted_lat[row]
    lat1 = sorted_lat[row + 1]
    weight_y = np.clip(
        (target_lat - lat0) / (lat1 - lat0), 0.0, 1.0)
    return (
        lon_values[row, :] * (1.0 - weight_y[:, None])
        + lon_values[row + 1, :] * weight_y[:, None])


def _grid_terms(values):
    values = np.asarray(values, dtype=np.float64)
    if values.ndim != 2 or values.size == 0:
        raise ValueError("grid values must be a non-empty 2-D array")
    if not np.all(np.isfinite(values)):
        raise ValueError("grid values must be finite")
    height, width = values.shape
    terms = []
    for row in range(height):
        for col in range(width):
            value = round(float(values[row, col]), 6)
            if value == 0.0:
                value = 0.0
            terms.append((1, row, col, value))
    return terms


def _emit_grid(name, width, height, values):
    if values.shape != (height, width):
        raise ValueError("grid values do not match output dimensions")
    # The four active bilinear basis weights sum to one, including at the
    # longitude seam. Subtract a repeated level once, then omit zero residuals.
    terms = _grid_terms(values)
    counts = Counter(v for _, _, _, v in terms)
    mode, frequency = counts.most_common(1)[0]
    baseline = mode if frequency > counts[0] + 1 else 0.
    terms = [(step, row, col, round(value - baseline, 6))
             for step, row, col, value in terms if value != baseline]
    u_expression = f"(fe_lon + 180) * {width} / 360"
    v_expression = f"clamp((90 - fe_lat) * {height - 1} / 180, 0, {height - 1})"
    part = emit_earth.build_expression(width, terms, "U", "V")
    local_expressions = {
        "U": u_expression,
        "V": v_expression,
        **part["local_expressions"],
    }
    expr = part["expression"]
    if baseline:
        expr = f"({baseline}) + ({expr})"
    block = emit_earth._emit_noise_prototype(name, expr, local_expressions)
    return block, len(terms) + int(bool(baseline))


def load_grids(data_dir, *, fetch=False):
    """Build the same temperature grid for terrain and offline ridge selection."""
    temperature_path = atlas_sources.source(
        data_dir, "temperature", fetch=fetch)
    precipitation_path = atlas_sources.source(
        data_dir, "precipitation", fetch=fetch)

    temp_lat = _validate_axis(
        _read_axis(temperature_path, "lat", "temperature latitude"),
        "latitude", -90.0, 90.0)
    temp_lon = _validate_axis(
        _read_axis(temperature_path, "lon", "temperature longitude"),
        "longitude", -360.0, 360.0)
    precip_lat = _validate_axis(
        _read_axis(precipitation_path, "lat", "precipitation latitude"),
        "latitude", -90.0, 90.0)
    precip_lon = _validate_axis(
        _read_axis(precipitation_path, "lon", "precipitation longitude"),
        "longitude", -360.0, 360.0)
    _agree_axis(temp_lat, precip_lat, "latitude")
    _agree_axis(temp_lon, precip_lon, "longitude")

    temperature_k = _read_variable(
        temperature_path, "air", "temperature")
    precipitation = _read_variable(
        precipitation_path, "prate", "precipitation")
    expected = (temp_lat.size, temp_lon.size)
    if temperature_k.shape[1:] != expected:
        raise ValueError("temperature grid does not match coordinate axes")
    if precipitation.shape[1:] != expected:
        raise ValueError("precipitation grid does not match coordinate axes")

    mean_celsius, annual_mm = _annual_fields(
        temperature_k, precipitation)
    temperature, moisture = _gameplay_fields(mean_celsius, annual_mm)

    temp_width, temp_height = TEMPERATURE_GRID
    moist_width, moist_height = MOISTURE_GRID
    temp_grid = _resample(
        temperature, temp_lat, temp_lon, temp_width, temp_height)
    moist_grid = _resample(
        moisture, temp_lat, temp_lon, moist_width, moist_height)
    return temp_grid, moist_grid


def emit_grids(temp_grid, moist_grid):
    temp_width, temp_height = TEMPERATURE_GRID
    moist_width, moist_height = MOISTURE_GRID
    temp_block, temp_terms = _emit_grid(
        "fe_climate_temperature", temp_width, temp_height, temp_grid)
    moist_block, moist_terms = _emit_grid(
        "fe_climate_moisture", moist_width, moist_height, moist_grid)
    total_terms = temp_terms + moist_terms
    if total_terms > MAX_TERMS:
        raise ValueError("climate terms exceed the Atlas budget")
    lua_text = "data:extend({\n" + "\n".join(
        (temp_block, moist_block)) + "\n})\n"
    report = {
        "terms": total_terms,
        "temperature": {
            "width": temp_width,
            "height": temp_height,
            "terms": temp_terms,
        },
        "moisture": {
            "width": moist_width,
            "height": moist_height,
            "terms": moist_terms,
        },
    }
    return lua_text, report


def compile_climate(data_dir, *, fetch=False):
    """Return standalone Atlas climate Lua and its term-count report."""
    return emit_grids(*load_grids(data_dir, fetch=fetch))
