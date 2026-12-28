"""Direct-vector shoreline geometry and winding expression compiler."""
from __future__ import annotations

import math
import numbers

import numpy as np
import shapely as sh
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

import emit_earth

_LON_LIMIT = 180.0
_LAT_LIMIT = 90.0
_TOLERANCE_LIMIT = 360.0


def _validate_tolerance(tolerance):
    if isinstance(tolerance, (bool, np.bool_)) or not isinstance(
            tolerance, numbers.Real):
        raise ValueError("tolerance must be a finite non-negative number")
    value = float(tolerance)
    if (not math.isfinite(value) or value < 0.0
            or value > _TOLERANCE_LIMIT):
        raise ValueError("tolerance must be a finite non-negative number")
    return value


def _validate_coords(geometry, name="geometry"):
    coords = sh.get_coordinates(geometry)
    if coords.size == 0:
        return
    if not np.isfinite(coords).all():
        raise ValueError(f"{name} coordinates must be finite")
    if (np.abs(coords[:, 0]) > _LON_LIMIT).any() or (
            np.abs(coords[:, 1]) > _LAT_LIMIT).any():
        raise ValueError(f"{name} coordinates must be in geographic degrees")


def _polygon_parts(geometry, name):
    if not isinstance(geometry, BaseGeometry):
        raise ValueError(f"{name} must contain Shapely geometries")
    if geometry.is_empty:
        return []
    if isinstance(geometry, Polygon):
        return [geometry]
    if isinstance(geometry, (MultiPolygon, GeometryCollection)):
        parts = []
        for child in geometry.geoms:
            parts.extend(_polygon_parts(child, name))
        return parts
    raise ValueError(f"{name} must contain only polygonal geometry")


def _collect_polygons(values, name):
    if values is None or isinstance(values, (str, bytes)):
        raise ValueError(f"{name} must be an iterable of polygon parts")
    try:
        iterator = iter(values)
    except TypeError as exc:
        raise ValueError(
            f"{name} must be an iterable of polygon parts") from exc
    polygons = []
    for part in iterator:
        if not isinstance(part, BaseGeometry):
            raise ValueError(f"{name} must contain Shapely geometries")
        if part.is_empty:
            continue
        _validate_coords(part, name)
        if not sh.is_valid(part):
            raise ValueError(f"{name} contains invalid geometry")
        pieces = _polygon_parts(part, name)
        for piece in pieces:
            if not piece.is_empty:
                polygons.append(piece)
    return polygons


def build_geometry(land, lakes, *, tolerance=0.11):
    """Union land, subtract lakes, then simplify once with topology preserved."""
    tolerance = _validate_tolerance(tolerance)
    land_parts = _collect_polygons(land, "land")
    lake_parts = _collect_polygons(lakes, "lakes")
    geometry = sh.difference(
        sh.union_all(land_parts), sh.union_all(lake_parts))
    if tolerance > 0.0:
        geometry = sh.simplify(
            geometry, tolerance, preserve_topology=True)
    if not geometry.is_empty:
        _validate_coords(geometry, "geometry")
        if not sh.is_valid(geometry):
            raise ValueError("geometry is invalid")
    return geometry


def winding_edges(geometry):
    """Return directed non-horizontal edges of oriented polygon rings."""
    if not isinstance(geometry, BaseGeometry):
        raise ValueError("geometry must be a Shapely geometry")
    if geometry.is_empty:
        return []
    _validate_coords(geometry, "geometry")
    if not sh.is_valid(geometry):
        raise ValueError("geometry is invalid")
    oriented = sh.orient_polygons(geometry)
    polygons = _polygon_parts(oriented, "geometry")
    edges = []
    for polygon in polygons:
        rings = [polygon.exterior, *polygon.interiors]
        for ring in rings:
            coords = list(ring.coords)
            for start, end in zip(coords, coords[1:]):
                x0, y0 = float(start[0]), float(start[1])
                x1, y1 = float(end[0]), float(end[1])
                if y0 == y1:
                    continue
                edges.append((x0, y0, x1, y1))
    return edges


def _edge_coordinate(value, name):
    if isinstance(value, (bool, np.bool_)) or not isinstance(
            value, numbers.Real):
        raise ValueError(f"{name} must be a finite real coordinate")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite real coordinate")
    return value


def _format_number(value, places, *, parenthesized=False):
    if value == 0.0:
        value = 0.0
    text = f"{value:.{places}f}"
    if parenthesized or text.startswith("-"):
        return f"({text})"
    return text


def _iter_winding_edges(edges):
    if edges is None or isinstance(edges, (str, bytes)):
        raise ValueError("edges must be an iterable of four-tuples")
    try:
        edge_list = list(edges)
    except TypeError as exc:
        raise ValueError(
            "edges must be an iterable of four-tuples") from exc
    validated = []
    for edge in edge_list:
        if isinstance(edge, (str, bytes)):
            raise ValueError("each edge must contain four coordinates")
        try:
            values = list(edge)
        except TypeError as exc:
            raise ValueError(
                "each edge must contain four coordinates") from exc
        if len(values) != 4:
            raise ValueError("each edge must contain four coordinates")
        x0 = _edge_coordinate(values[0], "x0")
        y0 = _edge_coordinate(values[1], "y0")
        x1 = _edge_coordinate(values[2], "x1")
        y1 = _edge_coordinate(values[3], "y1")
        if (abs(x0) > _LON_LIMIT or abs(x1) > _LON_LIMIT
                or abs(y0) > _LAT_LIMIT or abs(y1) > _LAT_LIMIT):
            raise ValueError("edge coordinates must be in geographic degrees")
        if y0 == y1:
            raise ValueError("horizontal or degenerate edge is invalid")
        try:
            slope = (x1 - x0) / (y1 - y0)
        except OverflowError as exc:
            raise ValueError("edge slope must be finite") from exc
        if not math.isfinite(slope):
            raise ValueError("edge slope must be finite")
        validated.append((x0, y0, x1, y1, slope))
    return iter(validated)


def winding_expression(edges):
    """Compile edges into one balanced-sum Factorio winding expression."""
    terms = []
    for x0, y0, x1, y1, slope in _iter_winding_edges(edges):
        y0_bound = _format_number(y0, 11)
        y1_bound = _format_number(y1, 11)
        x0_operand = _format_number(x0, 11, parenthesized=True)
        y0_operand = _format_number(y0, 11, parenthesized=True)
        slope_operand = _format_number(slope, 12, parenthesized=True)
        terms.append(
            f"(((fe_lat >= {y0_bound}) - (fe_lat >= {y1_bound})) * "
            f"(fe_lon < {x0_operand} + "
            f"(fe_lat - {y0_operand}) * {slope_operand}))"
        )
    return emit_earth.balanced_sum(terms)
