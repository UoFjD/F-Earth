"""Vector-only Natural Earth 1:50m shoreline model stage."""
from __future__ import annotations

import hashlib
import math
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


def _polygon_nonhorizontal(polygon):
    coords = list(polygon.exterior.coords)
    return sum(
        start[1] != end[1] for start, end in zip(coords, coords[1:]))


def _near_seam(polygon):
    minx, _, maxx, _ = polygon.bounds
    return max(abs(minx), abs(maxx)) >= 180.0 - 0.001


def _refine_triangles(source, simplified, *, max_extra=800):
    if (isinstance(max_extra, (bool, np.bool_))
            or not isinstance(max_extra, (int, np.integer))
            or max_extra < 0):
        raise ValueError("max_extra must be a non-negative integer")
    max_extra = int(max_extra)
    source_parts = list(sh.get_parts(source))
    old_parts = list(sh.get_parts(simplified))
    if len(source_parts) != len(old_parts):
        raise ValueError("source and simplified part counts must match")
    old_tree = sh.STRtree(old_parts) if old_parts else None
    result_parts = list(old_parts)
    accepted = []
    replaced = 0
    added = 0
    for index, (original, old) in enumerate(zip(source_parts, old_parts)):
        if (not isinstance(original, sh.Polygon)
                or not isinstance(old, sh.Polygon)
                or original.interiors or old.interiors
                or original.area < _PLAYABLE_MIN_AREA
                or _near_seam(original) or _near_seam(old)):
            continue
        old_coords = list(old.exterior.coords)
        if (len(old_coords) != 4
                or len(set(old_coords[:-1])) != 3):
            continue
        tolerance = min(
            _PLAYABLE_TOLERANCE, 0.14 * math.sqrt(original.area))
        candidate = original.simplify(
            tolerance, preserve_topology=True)
        if (not isinstance(candidate, sh.Polygon) or candidate.is_empty
                or candidate.interiors or not sh.is_valid(candidate)):
            continue
        candidate_coords = list(candidate.exterior.coords)
        if len(set(candidate_coords[:-1])) <= 3:
            continue
        if not (original.symmetric_difference(candidate).area
                < original.symmetric_difference(old).area):
            continue
        delta = (_polygon_nonhorizontal(candidate)
                 - _polygon_nonhorizontal(old))
        if delta <= 0 or added + delta > max_extra:
            continue
        if old_tree is not None and any(
                int(hit) != index for hit in old_tree.query(
                    candidate, predicate="intersects")):
            continue
        cminx, cminy, cmaxx, cmaxy = candidate.bounds
        if any(
                candidate.intersects(other) for other, bounds in accepted
                if not (cmaxx < bounds[0] or bounds[2] < cminx
                        or cmaxy < bounds[1] or bounds[3] < cminy)):
            continue
        result_parts[index] = candidate
        accepted.append((candidate, (cminx, cminy, cmaxx, cmaxy)))
        replaced += 1
        added += delta
    geometry = _assemble(result_parts)
    if (not sh.is_valid(geometry)
            or len(list(sh.get_parts(geometry))) != len(old_parts)):
        raise ValueError("refined geometry is invalid")
    if replaced == 0:
        geometry = simplified
    return geometry, int(replaced), int(added)


def build_playable_model(data_dir, *, fetch=False, refine_triangles=False,
                         include_geometries=False):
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
    warp_reserve = 8 if refine_triangles else 0
    if len(simplified_edges) + COARSE_TERMS + warp_reserve >= 20000:
        raise ValueError(
            "vector nonhorizontal edge count plus coarse terms must be below 20000")
    remaining = 19999 - COARSE_TERMS - len(simplified_edges) - warp_reserve
    refined_triangles = 0
    triangle_added_edges = 0
    if refine_triangles:
        simplified, refined_triangles, triangle_added_edges = \
            _refine_triangles(
                supplemented, simplified, max_extra=min(800, remaining))
        remaining -= triangle_added_edges
        if remaining < 0:
            raise ValueError(
                "vector nonhorizontal edge count plus coarse terms must be below 20000")
    max_added = min(_PLAYABLE_MAX_ADDED, remaining)
    final_geometry, restore_stats = vector_detail.restore_banks(
        simplified, raw10, min_area=_PLAYABLE_MIN_AREA,
        max_gap=_PLAYABLE_MAX_GAP, max_added=max_added)
    final_edges = vector_coast.winding_edges(final_geometry)
    if len(final_edges) + COARSE_TERMS + warp_reserve >= 20000:
        raise ValueError(
            "vector nonhorizontal edge count plus coarse terms must be below 20000")

    result = _finalize_model(raw50, final_geometry, final_edges)
    if include_geometries:
        # Retain immutable geometries for downstream terminal checks. No
        # waterway, canal, or resource enters the shoreline fit.
        result["coast_references"] = (raw10, final_geometry)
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
    if refine_triangles:
        result["detail"]["refined_triangles"] = int(refined_triangles)
        result["detail"]["triangle_added_edges"] = int(triangle_added_edges)
    return result
