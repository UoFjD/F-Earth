"""Vector-only Natural Earth 1:50m shoreline model stage."""
from __future__ import annotations

import hashlib
from pathlib import Path
import struct

import numpy as np

import earth_source
import fit_earth
import vector_coast

MANIFEST_PATH = (
    Path(__file__).resolve().parents[1] / "data-src" / "sources-50m.json")
WIDTH = 4096
HEIGHT = 2048
COARSE_TERMS = 544
ITERATIONS = 20
_DIGEST_VERSION = "f-earth-vector-model-v1"


def _load_parts(data_dir, fetch):
    manifest = earth_source.load_manifest(MANIFEST_PATH)
    layers = earth_source._manifest_layers(manifest)
    if fetch:
        earth_source.fetch_missing_layers(data_dir, manifest=manifest)
    land_path = earth_source.verify_source(
        earth_source.find_source(data_dir, "land", layers["land"]),
        "land", layers["land"])
    lakes_path = earth_source.verify_source(
        earth_source.find_source(data_dir, "lakes", layers["lakes"]),
        "lakes", layers["lakes"])
    return (
        earth_source.load_polygons(land_path, "land"),
        earth_source.load_polygons(lakes_path, "lakes"),
    )


def _rasterize_geometry(geometry):
    return earth_source._rasterize_polygons(
        earth_source._polygon_parts(geometry), WIDTH)


def _vector_digest(width, height, edges, coarse_terms):
    digest = hashlib.sha256()
    digest.update(_DIGEST_VERSION.encode("utf-8"))
    digest.update(struct.pack("<II", int(width), int(height)))
    digest.update(struct.pack("<I", len(edges)))
    for x0, y0, x1, y1 in edges:
        digest.update(struct.pack(
            "<dddd", float(x0), float(y0), float(x1), float(y1)))
    digest.update(struct.pack("<I", len(coarse_terms)))
    for step, row, col, value in coarse_terms:
        digest.update(struct.pack(
            "<IIId", int(step), int(row), int(col), float(value)))
    return digest.hexdigest()


def build_vector_model(data_dir, *, fetch=False, tolerance=0.11):
    """Build a coastline model from verified Natural Earth 1:50m polygons."""
    land_polygons, lake_polygons = _load_parts(data_dir, fetch)
    simplified = vector_coast.build_geometry(
        land_polygons, lake_polygons, tolerance=tolerance)
    edges = vector_coast.winding_edges(simplified)
    if len(edges) + COARSE_TERMS >= 20000:
        raise ValueError(
            "vector nonhorizontal edge count plus coarse terms must be below 20000")

    if tolerance == 0.0:
        original = simplified
    else:
        original = vector_coast.build_geometry(
            land_polygons, lake_polygons, tolerance=0.0)
    original_mask = _rasterize_geometry(original)
    simplified_mask = _rasterize_geometry(simplified)

    fit = fit_earth.fit_sdf(
        original_mask.astype(np.uint8), terms=COARSE_TERMS,
        iterations=ITERATIONS)
    coarse_terms = fit["coarse_terms"]
    field = np.ones((HEIGHT, WIDTH), dtype=np.float32)
    field[~simplified_mask] = -1.0
    sign_error = float(np.mean(simplified_mask != original_mask))
    digest = _vector_digest(WIDTH, HEIGHT, edges, coarse_terms)
    return {
        "width": WIDTH,
        "height": HEIGHT,
        "count": int(len(edges)),
        "vector_edges": edges,
        "coarse_terms": coarse_terms,
        "digest": digest,
        "sign_error": sign_error,
        "field": field,
    }
