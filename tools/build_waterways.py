"""Offline Natural Earth river vector input for the atlas stage."""
from __future__ import annotations

import math
import numbers
from pathlib import Path

import fiona
import numpy as np
import shapely as sh
from shapely.geometry import LineString, shape

import earth_source

MANIFEST_PATH = (
    Path(__file__).resolve().parents[1] / "data-src" / "sources-waterways.json")
LAYER = "rivers_lake_centerlines"
MAX_RANK = 4


def _text(props, key):
    if props is None:
        return ""
    value = props.get(key) if hasattr(props, "get") else None
    return "" if value is None else str(value).strip()


def _class_info(props):
    cls = _text(props, "featurecla")
    low = cls.casefold()
    if low not in ("river", "lake centerline"):
        return None
    name, name_en = _text(props, "name"), _text(props, "name_en")
    if any("canal" in value.casefold() for value in (low, name, name_en)):
        return None
    return ("river" if low == "river" else "lake", name or name_en, name_en)


def _rank(value):
    if isinstance(value, (bool, np.bool_)) or value is None:
        raise ValueError("river scalerank must be an integer")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("river scalerank must be an integer") from exc
    if not math.isfinite(number) or not number.is_integer():
        raise ValueError("river scalerank must be an integer")
    return int(number)


def _validated_points(points):
    result = []
    for point in points:
        x, y = float(point[0]), float(point[1])
        if (not math.isfinite(x) or not math.isfinite(y)
                or abs(x) > 180.0 or abs(y) > 90.0):
            raise ValueError("river coordinates must be finite lon/lat")
        if result:
            px, py = result[-1]
            if x == px and y == py:
                raise ValueError("river has a zero-length edge")
            if abs(x - px) > 180.0:
                raise ValueError("river edge jumps over 180 degrees")
        result.append((x, y))
    if len(result) < 2:
        raise ValueError("river line must contain at least two points")
    return result


def _parts(geometry):
    if geometry is None:
        raise ValueError("river feature has no geometry")
    geom = shape(geometry)
    if geom.is_empty:
        raise ValueError("river feature has empty geometry")
    if geom.geom_type == "LineString":
        raw = [geom]
    elif geom.geom_type == "MultiLineString":
        raw = list(geom.geoms)
    else:
        raise ValueError("river geometry must be LineString or MultiLineString")
    if not raw:
        raise ValueError("river feature has no line parts")
    return [_validated_points(part.coords) for part in raw]


def _simplify_piece(coords, tolerance):
    if not tolerance:
        return coords
    line = sh.simplify(
        LineString(coords), tolerance, preserve_topology=False)
    reduced = [(float(point[0]), float(point[1])) for point in line.coords]
    collapsed = (
        len(reduced) < 2
        or any(a == b for a, b in zip(reduced, reduced[1:])))
    if coords[0] == coords[-1] and len(coords) >= 3 and collapsed:
        return coords
    return _validated_points(reduced)


def _source_entry():
    manifest = earth_source.load_manifest(MANIFEST_PATH)
    layers = manifest.get("layers")
    entry = layers.get(LAYER) if isinstance(layers, dict) else None
    if (not isinstance(entry, dict) or not entry.get("url")
            or not entry.get("sha256")):
        raise earth_source.SourceError(
            f"manifest is missing required layer {LAYER!r}")
    return entry


def _source_path(data_dir, entry, fetch):
    if fetch:
        return earth_source.fetch_layer(data_dir, LAYER, entry)
    path = earth_source.find_source(data_dir, LAYER, entry)
    return earth_source.verify_source(path, LAYER, entry)


def load_rivers(data_dir, *, fetch=False, tolerance=0.15):
    """Return compact directed river polylines in deterministic source order."""
    if (isinstance(tolerance, (bool, np.bool_))
            or not isinstance(tolerance, numbers.Real)):
        raise ValueError("tolerance must be a finite non-negative number")
    tolerance = float(tolerance)
    if not math.isfinite(tolerance) or tolerance < 0.0:
        raise ValueError("tolerance must be a finite non-negative number")

    path = _source_path(data_dir, _source_entry(), fetch)
    features = []
    with fiona.open("zip://" + str(Path(path).resolve())) as source:
        for feature in source:
            features.append((feature["properties"], feature["geometry"]))

    selected = {}
    for props, _geometry in features:
        info = _class_info(props)
        if info is not None and info[0] == "river":
            rank = _rank(props.get("scalerank"))
            if rank <= MAX_RANK and info[1]:
                selected.setdefault(info[1].casefold(), rank)

    raw_parts = []
    for props, geometry in features:
        info = _class_info(props)
        if info is None:
            continue
        kind, name, _name_en = info
        key = name.casefold()
        if kind == "river":
            rank = _rank(props.get("scalerank"))
            if rank > MAX_RANK:
                continue
        else:
            if not key or key not in selected:
                continue
            raw_rank = props.get("scalerank")
            if raw_rank is None or str(raw_rank).strip() == "":
                rank = selected[key]
            else:
                rank = _rank(raw_rank)
                if rank > MAX_RANK:
                    continue
        for coords in _parts(geometry):
            raw_parts.append((name, rank, coords))
    if not raw_parts:
        raise ValueError("no river features matched")

    endpoints, occurrences = set(), {}
    for _name, _rank_value, coords in raw_parts:
        endpoints.update((coords[0], coords[-1]))
        for point in set(coords):
            occurrences[point] = occurrences.get(point, 0) + 1
    junctions = endpoints | {
        point for point, count in occurrences.items() if count > 1}

    result = []
    for name, rank, coords in raw_parts:
        start, pieces = 0, []
        for index in range(1, len(coords) - 1):
            if coords[index] in junctions:
                pieces.append(coords[start:index + 1])
                start = index
        pieces.append(coords[start:])
        for piece in pieces:
            points = _simplify_piece(piece, tolerance)
            if points[0] != piece[0] or points[-1] != piece[-1]:
                raise ValueError("simplification moved a river endpoint")
            result.append({"name": name, "rank": rank, "points": points})
    if not result:
        raise ValueError("no river polylines produced")
    return result


def build_network(data_dir, coast_references, *, fetch=False, tolerance=0.15):
    """Preserve raw junctions, then extend verified mouths to the playable shore."""
    from atlas_junctions import repair_confluences
    from atlas_outlets import reconnect

    raw = load_rivers(data_dir, fetch=fetch, tolerance=0)
    compact = [dict(r, points=_simplify_piece(r["points"], tolerance)) for r in raw]
    rivers, joins = repair_confluences(compact, raw)
    rivers, outlets = reconnect(rivers, raw, *coast_references)
    return rivers, {"junctions": joins, "outlets": outlets,
                    "source_labels": len({r["name"] for r in raw if r["name"]})}
