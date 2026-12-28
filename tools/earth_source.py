"""Deterministic Natural Earth land mask and signed-distance source stage (M1).

Offline unless --fetch is explicitly passed on the command line.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import tempfile
import urllib.request

import fiona
import numpy as np
from rasterio.features import rasterize
from rasterio.transform import from_bounds
from scipy.ndimage import distance_transform_edt
import shapely as sh

MANIFEST_PATH = Path(__file__).resolve().parents[1] / "data-src" / "sources.json"
REQUIRED_LAYERS = ("land", "lakes")
DOWNLOAD_TIMEOUT = 60
DEFAULT_BLOCK_ROWS = 128


class SourceError(RuntimeError):
    pass


class SourceHashError(SourceError, ValueError):
    pass


def load_manifest(path=None):
    path = Path(path) if path is not None else MANIFEST_PATH
    with path.open(encoding="utf-8") as handle:
        manifest = json.load(handle)
    if "layers" not in manifest:
        raise SourceError("manifest is missing the layers table")
    return manifest


def _manifest_layers(manifest=None):
    if manifest is None:
        manifest = load_manifest()
    layers = manifest.get("layers", {})
    for name in REQUIRED_LAYERS:
        entry = layers.get(name)
        if not isinstance(entry, dict):
            raise SourceError(f"manifest is missing required layer {name!r}")
        if not entry.get("url") or not entry.get("sha256"):
            raise SourceError(f"manifest layer {name!r} needs url and sha256")
    return layers


def sha256_file(path):
    digest = sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _candidate_filenames(layer, entry):
    names = []
    for key in ("filename", "file"):
        value = entry.get(key)
        if value and value not in names:
            names.append(value)
    if "aliases" in entry:
        aliases = entry["aliases"]
        if not isinstance(aliases, (list, tuple)) or not all(
                isinstance(name, str) for name in aliases):
            raise SourceError(
                f"manifest layer {layer!r} aliases must be a list of filenames")
        fallback = aliases
    else:
        fallback = (f"ne_10m_{layer}.zip", f"{layer}.zip")
    for name in fallback:
        if name and name not in names:
            names.append(name)
    return names


def find_source(data_dir, layer, entry):
    root = Path(data_dir)
    for name in _candidate_filenames(layer, entry):
        candidate = root / name
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        f"missing Natural Earth {layer} archive in {root}; run with --fetch"
    )


def verify_source(path, layer, entry):
    actual = sha256_file(path)
    expected = str(entry["sha256"]).lower()
    if actual.lower() != expected:
        raise SourceHashError(
            f"{layer} archive {path} sha256 mismatch: expected {expected}, got {actual}"
        )
    return Path(path)


def _polygon_parts(geometry):
    if geometry is None or geometry.is_empty:
        return []
    if not geometry.is_valid:
        geometry = sh.make_valid(geometry)
    if geometry.is_empty:
        return []
    if geometry.geom_type == "Polygon":
        return [geometry]
    if hasattr(geometry, "geoms"):
        parts = []
        for part in geometry.geoms:
            parts.extend(_polygon_parts(part))
        return parts
    return []


def load_polygons(zip_path, layer):
    """Read polygon parts (with holes) from a zipped shapefile."""
    polygons = []
    uri = "zip://" + str(Path(zip_path).resolve())
    with fiona.open(uri) as source:
        for feature in source:
            properties = feature["properties"]
            kind = None
            if properties is not None:
                if hasattr(properties, "get"):
                    kind = properties.get("featurecla")
                elif "featurecla" in properties:
                    kind = properties["featurecla"]
            if kind == "Null island":
                continue
            geometry = feature["geometry"]
            if geometry is None:
                continue
            shape = sh.geometry.shape(geometry)
            polygons.extend(_polygon_parts(shape))
    return polygons


def _rasterize_polygons(polygons, width):
    height = width // 2
    if not polygons:
        return np.zeros((height, width), dtype=bool)
    transform = from_bounds(-180.0, -90.0, 180.0, 90.0, width, height)
    grid = rasterize(
        ((polygon, 1) for polygon in polygons),
        out_shape=(height, width),
        transform=transform,
        fill=0,
        all_touched=False,
        dtype="uint8",
    )
    return grid.astype(bool)


def clean_land(mask):
    """Remove only isolated single-pixel land specks.

    Land connectivity uses 8-neighbour adjacency, periodic across the
    longitude seam and non-periodic across the poles. Water is never changed.
    """
    land = np.array(mask, dtype=bool, copy=True)
    if land.ndim != 2:
        raise ValueError("mask must be a two-dimensional array")
    height, width = land.shape
    if height == 0 or width == 0 or not land.any() or land.all():
        return land

    has_neighbour = np.zeros_like(land, dtype=bool)
    for dy in (-1, 0, 1):
        if dy != 0 and height == 1:
            continue
        if dy < 0:
            dst_rows = slice(1, height)
            src_rows = slice(0, height - 1)
        elif dy > 0:
            dst_rows = slice(0, height - 1)
            src_rows = slice(1, height)
        else:
            dst_rows = slice(None)
            src_rows = slice(None)
        block = land[src_rows]
        for dx in (-1, 0, 1):
            if dy == 0 and dx == 0:
                continue
            if dx != 0 and width == 1:
                continue
            shifted = block if dx == 0 else np.roll(block, -dx, axis=1)
            has_neighbour[dst_rows] |= shifted

    land[land & ~has_neighbour] = False
    return land


def signed_distance(mask, radius=8, *, block_rows=None):
    """Clipped signed Euclidean distance in pixels, positive on land.

    Longitude is periodic; latitude is not. Values are exact for distances up
    to radius and clamped to [-radius, +radius]. Rows are evaluated in bounded
    windows with horizontal and vertical radius halos.
    """
    land = np.asarray(mask, dtype=bool)
    if land.ndim != 2:
        raise ValueError("mask must be a two-dimensional array")
    height, width = land.shape
    if height == 0 or width == 0:
        raise ValueError("mask must not be empty")
    if isinstance(radius, bool) or not isinstance(radius, (int, np.integer)):
        raise ValueError("radius must be a positive integer")
    radius = int(radius)
    if radius <= 0:
        raise ValueError("radius must be a positive integer")
    if block_rows is None:
        block_rows = DEFAULT_BLOCK_ROWS
    if isinstance(block_rows, bool) or not isinstance(
            block_rows, (int, np.integer)):
        raise ValueError("block_rows must be a positive integer")
    block_rows = int(block_rows)
    if block_rows <= 0:
        raise ValueError("block_rows must be a positive integer")

    if land.all():
        return np.full((height, width), float(radius), dtype=np.float32)
    if not land.any():
        return np.full((height, width), -float(radius), dtype=np.float32)

    columns = np.arange(-radius, width + radius, dtype=np.intp) % width
    output = np.empty((height, width), dtype=np.float32)
    for y0 in range(0, height, block_rows):
        y1 = min(height, y0 + block_rows)
        r0 = max(0, y0 - radius)
        r1 = min(height, y1 + radius)
        block = land[r0:r1]
        if block.all():
            output[y0:y1, :] = float(radius)
            continue
        if not block.any():
            output[y0:y1, :] = -float(radius)
            continue

        padded = block[:, columns]
        target_rows = slice(y0 - r0, y1 - r0)
        target_cols = slice(radius, radius + width)
        d_land_full = distance_transform_edt(padded)
        d_land = d_land_full[target_rows, target_cols].astype(np.float32)
        del d_land_full
        d_water_full = distance_transform_edt(~padded)
        d_water = d_water_full[target_rows, target_cols].astype(np.float32)
        del d_water_full
        signed = np.where(land[y0:y1], d_land, -d_water)
        np.clip(signed, -radius, radius, out=signed)
        output[y0:y1] = signed.astype(np.float32, copy=False)
    return output


def _validate_width(width):
    if isinstance(width, bool) or not isinstance(width, (int, np.integer)):
        raise ValueError("width must be a power of two")
    width = int(width)
    if width < 2 or (width & (width - 1)) != 0:
        raise ValueError("width must be a power of two")
    return width


def build_raw_mask(data_dir, width=4096):
    """Build the raw land-minus-lakes mask before isolated-speck cleaning."""
    width = _validate_width(width)
    layers = _manifest_layers()
    land_path = verify_source(find_source(data_dir, "land", layers["land"]),
                              "land", layers["land"])
    lakes_path = verify_source(find_source(data_dir, "lakes", layers["lakes"]),
                               "lakes", layers["lakes"])

    land_polygons = load_polygons(land_path, "land")
    lake_polygons = load_polygons(lakes_path, "lakes")
    land = _rasterize_polygons(land_polygons, width)
    lakes = _rasterize_polygons(lake_polygons, width)
    return land & ~lakes


def build_mask(data_dir, width=4096):
    """Build the cleaned bool land mask from approved land and lakes archives."""
    return clean_land(build_raw_mask(data_dir, width))


def fetch_missing_layers(data_dir, manifest=None):
    """Download only missing required archives, verifying sha256 first."""
    layers = _manifest_layers(manifest)
    root = Path(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    results = {}
    for layer in REQUIRED_LAYERS:
        entry = layers[layer]
        existing = None
        for name in _candidate_filenames(layer, entry):
            candidate = root / name
            if candidate.is_file():
                existing = candidate
                break
        if existing is not None:
            verify_source(existing, layer, entry)
            results[layer] = str(existing)
            continue

        target = root / entry.get("filename", f"ne_10m_{layer}.zip")
        if target.exists():
            verify_source(target, layer, entry)
            results[layer] = str(target)
            continue
        descriptor, temp_name = tempfile.mkstemp(
            prefix=f".{target.name}.", suffix=".part", dir=str(root))
        temp_path = Path(temp_name)
        try:
            with os.fdopen(descriptor, "wb") as output:
                with urllib.request.urlopen(
                        entry["url"], timeout=DOWNLOAD_TIMEOUT) as response:
                    shutil.copyfileobj(response, output)
            verify_source(temp_path, layer, entry)
            try:
                os.link(temp_path, target)
            except FileExistsError:
                verify_source(target, layer, entry)
        finally:
            try:
                temp_path.unlink()
            except FileNotFoundError:
                pass
        results[layer] = str(target)
    return results


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Build the deterministic F-Earth M1 land mask SDF")
    parser.add_argument("--data", required=True, type=Path,
                        help="directory containing the approved Natural Earth zips")
    parser.add_argument("--width", type=int, default=4096,
                        help="equirectangular mask width (power of two)")
    parser.add_argument("--out", type=Path,
                        help="output .npy path for the float32 SDF")
    parser.add_argument("--fetch", action="store_true",
                        help="download missing required layers with sha256 verification")
    return parser.parse_args(argv)


def main(argv=None):
    args = _parse_args(argv)
    if args.fetch:
        fetch_missing_layers(args.data)
    if args.out is None:
        if not args.fetch:
            raise SystemExit("--out is required unless --fetch is used")
        return 0
    mask = build_mask(args.data, args.width)
    sdf = signed_distance(mask)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("wb") as handle:
        np.save(handle, sdf)
    report = {
        "width": int(mask.shape[1]),
        "height": int(mask.shape[0]),
        "coverage": float(mask.mean()),
        "sha256": sha256_file(args.out),
        "out": str(args.out),
    }
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
