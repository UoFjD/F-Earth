"""Vector-only Natural Earth 1:50m shoreline model stage."""
from __future__ import annotations

import hashlib
from pathlib import Path
import struct

import numpy as np
import shapely as sh

import earth_source
import fit_earth
import vector_coast
import vector_detail

MANIFEST_PATH = (
    Path(__file__).resolve().parents[1] / "data-src" / "sources-50m.json")
_DEFAULT_10M_MANIFEST = earth_source.MANIFEST_PATH
MANIFEST_10M_PATH = _DEFAULT_10M_MANIFEST
WIDTH = 4096
HEIGHT = 2048
COARSE_TERMS = 544
ITERATIONS = 20
_DIGEST_VERSION = "f-earth-vector-model-v1"
_PLAYABLE_MIN_AREA = 0.03
_PLAYABLE_NEAR_DISTANCE = 0.50
_PLAYABLE_TOLERANCE = 0.15
_PLAYABLE_MAX_GAP = 0.08
_PLAYABLE_MAX_ADDED = 600


def _load_parts(data_dir, fetch, manifest_path=None):
    if manifest_path is None:
        manifest_path = MANIFEST_PATH
    manifest = earth_source.load_manifest(manifest_path)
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


def _ten_meter_manifest():
    if MANIFEST_10M_PATH != _DEFAULT_10M_MANIFEST:
        return MANIFEST_10M_PATH
    return earth_source.MANIFEST_PATH


def _geometry_parts(geometry):
    if geometry.is_empty:
        return []
    if isinstance(geometry, sh.Polygon):
        return [geometry]
    parts = []
    for child in geometry.geoms:
        parts.extend(_geometry_parts(child))
    return parts


def _assemble(parts):
    if not parts:
        return sh.GeometryCollection()
    if len(parts) == 1:
        return parts[0]
    return sh.MultiPolygon(parts)


def _drop_small_islands(geometry):
    parts = _geometry_parts(geometry)
    large = [part for part in parts if part.area >= _PLAYABLE_MIN_AREA]
    large_tree = sh.STRtree(large) if large else None
    kept = []
    removed = 0
    for part in parts:
        if part.area >= _PLAYABLE_MIN_AREA or part.interiors:
            kept.append(part)
            continue
        coords = sh.get_coordinates(part)
        touches_seam = bool(np.any(
            np.abs(np.abs(coords[:, 0]) - 180.0) <= 1e-9))
        if touches_seam:
            kept.append(part)
            continue
        nearby = False
        if large_tree is not None and len(large_tree) > 0:
            nearby = len(large_tree.query(
                part, predicate="dwithin",
                distance=_PLAYABLE_NEAR_DISTANCE)) > 0
        if nearby:
            removed += 1
        else:
            kept.append(part)
    return _assemble(kept), removed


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


def _finalize_model(original_geometry, final_geometry, edges):
    original_mask = _rasterize_geometry(original_geometry)
    final_mask = _rasterize_geometry(final_geometry)
    fit = fit_earth.fit_sdf(
        original_mask.astype(np.uint8), terms=COARSE_TERMS,
        iterations=ITERATIONS)
    coarse_terms = fit["coarse_terms"]
    field = np.ones((HEIGHT, WIDTH), dtype=np.float32)
    field[~final_mask] = -1.0
    sign_error = float(np.mean(final_mask != original_mask))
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
    return _finalize_model(original, simplified, edges)


def _detail_stat(stats, *keys):
    for key in keys:
        if key in stats:
            return stats[key]
    return 0


def build_playable_model(data_dir, *, fetch=False):
    """Build the game-oriented generalized vector coastline model."""
    land50, lakes50 = _load_parts(data_dir, fetch)
    land10, lakes10 = _load_parts(
        data_dir, fetch, manifest_path=_ten_meter_manifest())
    raw50 = vector_coast.build_geometry(land50, lakes50, tolerance=0.0)
    raw10 = vector_coast.build_geometry(land10, lakes10, tolerance=0.0)

    filtered, removed_islands = _drop_small_islands(raw50)
    supplemented, added_lakes = vector_detail.supplement_lakes(
        filtered, lakes10, min_area=_PLAYABLE_MIN_AREA)
    simplified = sh.simplify(
        supplemented, _PLAYABLE_TOLERANCE, preserve_topology=True)
    simplified_edges = vector_coast.winding_edges(simplified)
    if len(simplified_edges) + COARSE_TERMS >= 20000:
        raise ValueError(
            "vector nonhorizontal edge count plus coarse terms must be below 20000")
    remaining = 19999 - COARSE_TERMS - len(simplified_edges)
    max_added = min(_PLAYABLE_MAX_ADDED, remaining)
    final_geometry, restore_stats = vector_detail.restore_banks(
        simplified, raw10, min_area=_PLAYABLE_MIN_AREA,
        max_gap=_PLAYABLE_MAX_GAP, max_added=max_added)
    final_edges = vector_coast.winding_edges(final_geometry)
    if len(final_edges) + COARSE_TERMS >= 20000:
        raise ValueError(
            "vector nonhorizontal edge count plus coarse terms must be below 20000")

    result = _finalize_model(raw50, final_geometry, final_edges)
    rejections = _detail_stat(restore_stats, "rejections")
    if not isinstance(rejections, dict):
        rejections = {"total": int(rejections)} if rejections else {}
    result["detail"] = {
        "removed_islands": int(removed_islands),
        "added_lakes": int(added_lakes),
        "eligible_pairs": int(_detail_stat(
            restore_stats, "eligible_pairs", "eligible")),
        "accepted_pairs": int(_detail_stat(
            restore_stats, "accepted_pairs", "accepted")),
        "added_edges": int(_detail_stat(restore_stats, "added_edges")),
        "rejections": {
            str(reason): int(count)
            for reason, count in sorted(rejections.items())
        },
    }
    return result
