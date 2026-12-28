"""Offline hybrid tent/ellipse coastline model and ranker comparison."""
from __future__ import annotations

import hashlib
import math
import struct

import numpy as np

import coast_rank
import coast_shapes
import fit_earth
import multires
import passages

_COMPOSITION_VERSION = "f-earth-hybrid-tent-ellipse-v1"
_RANKINGS = ("area", "exact", "mlp", "linear")
_SELECTION_BLOCK_PIXELS = 1_000_000


def _validate_ranking(ranking):
    if ranking not in _RANKINGS:
        raise ValueError(
            "ranking must be one of 'area', 'exact', 'mlp', 'linear'")
    return ranking


def _validate_budget(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        raise ValueError(f"{name} must be a non-negative integer")
    value = int(value)
    if value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _validate_base(base, target):
    if not isinstance(base, dict):
        raise ValueError("base must be a model dictionary")
    for key in ("field", "fine_terms", "coarse_terms"):
        if key not in base:
            raise ValueError(f"base is missing {key}")
    base_field = np.asarray(base["field"])
    if base_field.ndim != 2:
        raise ValueError("base field must be two-dimensional")
    height, width = base_field.shape
    if height == 0 or width == 0:
        raise ValueError("base field must not be empty")
    if "width" in base and int(base["width"]) != width:
        raise ValueError("base width does not match field shape")
    if "height" in base and int(base["height"]) != height:
        raise ValueError("base height does not match field shape")
    target_array = np.asarray(target)
    if target_array.ndim != 2 or target_array.shape != base_field.shape:
        raise ValueError("target must be 2-D and match the base field shape")
    if target_array.dtype != np.bool_:
        raise ValueError("target must be boolean")
    fine_terms = list(base["fine_terms"])
    coarse_terms = list(base["coarse_terms"])
    return width, height, base_field, target_array, fine_terms, coarse_terms


def _validate_candidates(candidates, width):
    if candidates is None:
        raise ValueError("candidates must be an iterable of dictionaries")
    try:
        raw = list(candidates)
    except TypeError as exc:
        raise ValueError("candidates must be an iterable of dictionaries") from exc
    normalized = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("each candidate must be a dictionary")
        if "ellipse" not in item:
            raise ValueError("candidate is missing ellipse")
        land, cx, cy, a, b, c, det = coast_shapes._validate_ellipse(
            item["ellipse"])
        ellipse = (bool(land), float(cx % width), float(cy),
                   float(a), float(b), float(c))
        normalized.append((item, ellipse, det))
    return normalized


def _longitude_band(cx, width):
    band = int(math.floor((float(cx) % width) * 4.0 / width))
    return min(3, max(0, band))


def _ranking_meta(candidates, width, requested):
    effective = requested
    fallback = False
    bands = None
    if requested in ("mlp", "linear"):
        bands = np.asarray(
            [_longitude_band(ellipse[1], width)
             for _, ellipse, _ in candidates], dtype=np.int64)
        if np.unique(bands).size < 2:
            effective = "exact"
            fallback = True
    selection_meta = {
        "requested_ranking": requested,
        "effective_ranking": effective,
        "fallback": bool(fallback),
        "fallback_reason": ("fewer_than_2_longitude_groups"
                            if fallback else None),
    }
    return selection_meta, effective, bands


def _rank_candidates(candidates, width, ranking):
    requested = _validate_ranking(ranking)
    entries = candidates
    count = len(entries)
    selection_meta, effective, bands = _ranking_meta(
        entries, width, requested)
    if effective in ("mlp", "linear"):
        features = np.asarray(
            [item["features"] for item, _, _ in entries],
            dtype=np.float64)
        gains = np.asarray(
            [float(item["gain"]) for item, _, _ in entries],
            dtype=np.float64)
        base_scores = coast_rank.crossfit_scores(
            features, gains, bands, method=requested)
    if effective == "area":
        base_scores = np.asarray(
            [float(item["area"]) for item, _, _ in entries],
            dtype=np.float64)
    elif effective == "exact":
        base_scores = np.asarray(
            [float(item["gain"]) for item, _, _ in entries],
            dtype=np.float64)
    isolated = np.asarray(
        [bool(item["isolated"]) for item, _, _ in entries], dtype=bool)
    scores = base_scores * np.where(isolated, 3.0, 1.0)
    order = sorted(range(count), key=lambda index: (-float(scores[index]),
                                                    index))
    return order, selection_meta


def _resolve_passage_budget(residual_budget, passage_budget):
    if passage_budget is None:
        return min(400, residual_budget // 5)
    value = _validate_budget(passage_budget, "passage_budget")
    if value > residual_budget:
        raise ValueError("passage_budget must not exceed residual_terms")
    return value


def _passage_selection_stats(stats, budget, spent_terms):
    stats = stats or {}
    return {
        "budget": int(budget),
        "detected_gaps": int(stats.get("detected_gaps", 0)),
        "eligible_gaps": int(stats.get("eligible_gaps", 0)),
        "connected_paths": int(stats.get("connected_paths", 0)),
        "terms": int(spent_terms),
        "budget_skips": int(stats.get("budget_skips", 0)),
    }


def _accept_candidate(entry, shape, target_array, current_sign, selected,
                      selected_land, selected_water, rejected):
    item, ellipse, det = entry
    land = ellipse[0]
    ys, xs, _ = _support_interior(shape, ellipse, det)
    if ys.size == 0:
        rejected["redundant"] += 1
        return
    opposite = selected_water if land else selected_land
    if _conflicts_with_opposite(shape, ellipse, det, ys, xs, opposite):
        rejected["conflict"] += 1
        return
    current = current_sign[ys, xs]
    truth = target_array[ys, xs]
    changed = current != land
    fixes = int(np.count_nonzero(changed & (truth == land)))
    regressions = int(np.count_nonzero(changed & (truth != land)))
    if (fixes <= 0 or fixes - 3 * regressions <= 0
            or regressions * 10 > fixes):
        rejected["redundant"] += 1
        return
    if not coast_shapes.locally_safe(
            target_array, current_sign, ellipse, margin=64):
        rejected["unsafe"] += 1
        return
    current_sign[ys, xs] = land
    selected.append(ellipse)
    info = (ellipse, land, math.sqrt(ellipse[5] / det),
            math.sqrt(ellipse[3] / det), det)
    (selected_land if land else selected_water).append(info)


def _support_interior(shape, ellipse, det):
    land = ellipse[0]
    ys, xs, q = coast_shapes.support(shape, ellipse, 1.0)
    if ys.size == 0:
        return ys, xs, q
    mask = (q < 1.0) if land else (q <= 1.0)
    return ys[mask], xs[mask], q[mask]


def _conflicts_with_opposite(shape, ellipse, det, ys, xs, selected_opposite):
    if ys.size == 0 or not selected_opposite:
        return False
    height, width = shape
    if not (0 <= ys.min() and ys.max() < height):
        return False
    _, cx, cy, a, b, c = ellipse
    rx = math.sqrt(c / det)
    ry = math.sqrt(a / det)
    for other, other_land, other_rx, other_ry, _ in selected_opposite:
        _, ocx, ocy, oa, ob, oc = other
        if abs(cy - ocy) > ry + other_ry:
            continue
        center_dx = abs(cx - ocx)
        center_dx = min(center_dx, width - center_dx)
        if center_dx > rx + other_rx:
            continue
        dx = xs.astype(np.float64) - ocx
        dx = dx - width * np.floor((dx + width / 2.0) / width)
        dy = ys.astype(np.float64) - ocy
        q = oa * dx * dx + ob * dx * dy + oc * dy * dy
        inside = (q < 1.0) if other_land else (q <= 1.0)
        if inside.any():
            return True
    return False


def _compose_field(base_field, width, height, ellipses):
    field = np.array(base_field, dtype=np.float32, copy=True)
    np.clip(field, -1.0, 1.0, out=field)
    land_ellipses = [ellipse for ellipse in ellipses if ellipse[0]]
    water_ellipses = [ellipse for ellipse in ellipses if not ellipse[0]]
    for ellipse in land_ellipses:
        ys, xs, q = coast_shapes.support((height, width), ellipse, 2.0)
        if ys.size:
            values = (1.0 - q).astype(np.float32)
            field[ys, xs] = np.maximum(field[ys, xs], values)
    for ellipse in water_ellipses:
        ys, xs, q = coast_shapes.support((height, width), ellipse, 2.0)
        if ys.size:
            values = (q - 1.0).astype(np.float32)
            field[ys, xs] = np.minimum(field[ys, xs], values)
    return field


def _sign_error(field, target):
    height, width = target.shape
    block_rows = max(1, _SELECTION_BLOCK_PIXELS // max(width, 1))
    mismatches = 0
    for y0 in range(0, height, block_rows):
        y1 = min(height, y0 + block_rows)
        mismatches += int(np.count_nonzero(
            (field[y0:y1] > 0.0) != target[y0:y1]))
    return float(mismatches) / float(height * width)


def _hybrid_digest(base, width, height, fine_terms, coarse_terms, ellipses):
    digest = hashlib.sha256()
    digest.update(b"f-earth-hybrid-digest\0")
    digest.update(_COMPOSITION_VERSION.encode("utf-8"))
    digest.update(struct.pack("<II", int(width), int(height)))
    provided = base.get("digest")
    if isinstance(provided, str):
        digest.update(provided.encode("utf-8"))
    base_digest = fit_earth.compute_digest(
        width, height, fine_terms, coarse_terms)
    digest.update(base_digest.encode("utf-8"))
    digest.update(struct.pack("<I", len(ellipses)))
    for land, cx, cy, a, b, c in ellipses:
        digest.update(struct.pack(
            "<Bddddd", 1 if land else 0, float(cx), float(cy),
            float(a), float(b), float(c)))
    return digest.hexdigest()


def refine(base, target, candidates, *, residual_terms, ranking="exact",
           passage_budget=None):
    """Select ellipse corrections against a base model without refitting."""
    ranking = _validate_ranking(ranking)
    width, height, base_field, target_array, fine_terms, coarse_terms = \
        _validate_base(base, target)
    budget = _validate_budget(residual_terms, "residual_terms")
    if len(fine_terms) + budget >= 20000:
        raise ValueError("base terms plus residual_terms must be below 20000")
    passage_allowance = _resolve_passage_budget(budget, passage_budget)
    entries = _validate_candidates(candidates, width)
    shape = (height, width)
    selected = []
    selected_land = []
    selected_water = []
    rejected = {"conflict": 0, "redundant": 0, "unsafe": 0}
    passage_stats = _passage_selection_stats({}, 0, 0)
    if budget == 0:
        selection_meta, _, _ = _ranking_meta(entries, width, ranking)
    else:
        current_sign = base_field > 0.0
        order = []
        position = 0
        selection_meta, _, _ = _ranking_meta(entries, width, ranking)

        def ensure_order():
            nonlocal order, selection_meta
            if not order and entries:
                order, selection_meta = _rank_candidates(
                    entries, width, ranking)

        def fill_candidates(limit):
            nonlocal position
            while position < len(order) and len(selected) < limit:
                _accept_candidate(
                    entries[order[position]], shape, target_array,
                    current_sign, selected, selected_land, selected_water,
                    rejected)
                position += 1

        normal_limit = budget - passage_allowance
        if normal_limit > 0:
            ensure_order()
        fill_candidates(normal_limit)
        if passage_allowance > 0:
            passage_ellipses, raw_stats = passages.plan_passages(
                target_array, current_sign, passage_allowance)
            passage_stats = _passage_selection_stats(
                raw_stats, passage_allowance, len(passage_ellipses))
            for ellipse in passage_ellipses:
                land, cx, cy, a, b, c, det = \
                    coast_shapes._validate_ellipse(ellipse)
                if land:
                    raise ValueError("passage ellipses must be water")
                ys, xs, _ = _support_interior(shape, ellipse, det)
                current_sign[ys, xs] = False
                selected.append(ellipse)
                selected_water.append(
                    (ellipse, False, math.sqrt(c / det),
                     math.sqrt(a / det), det))
            if len(selected) < budget:
                ensure_order()
                fill_candidates(budget)
        del current_sign

    field = _compose_field(base_field, width, height, selected)
    sign_error = _sign_error(field, target_array)
    land_count = len(selected_land)
    water_count = len(selected_water)
    ellipses = list(selected)
    digest = _hybrid_digest(
        base, width, height, fine_terms, coarse_terms, ellipses)
    selection = {
        **selection_meta,
        "candidates": len(entries),
        "selected": len(ellipses),
        "land": land_count,
        "water": water_count,
        "selected_land": land_count,
        "selected_water": water_count,
        "counts": {"land": land_count, "water": water_count},
        "budget": budget,
        "passages": passage_stats,
        "rejected": rejected,
    }
    return {
        "width": int(width),
        "height": int(height),
        "count": int(len(fine_terms) + len(ellipses)),
        "digest": digest,
        "fine_terms": list(fine_terms),
        "coarse_terms": list(coarse_terms),
        "field": field,
        "sign_error": float(sign_error),
        "ellipses": ellipses,
        "selection": selection,
    }


def fit_hybrid(sdf, *, fit_width=4096, base_terms=11500,
               residual_terms=2500, iterations=20, ranking="exact",
               passage_budget=None):
    """Fit a strided base model then apply hybrid ellipse refinements."""
    ranking = _validate_ranking(ranking)
    base_budget = _validate_budget(base_terms, "base_terms")
    residual_budget = _validate_budget(residual_terms, "residual_terms")
    if base_budget + residual_budget >= 20000:
        raise ValueError("base_terms plus residual_terms must be below 20000")
    _resolve_passage_budget(residual_budget, passage_budget)
    base = multires.fit_base(
        sdf, fit_width=fit_width, terms=base_budget, iterations=iterations)
    array = np.asarray(sdf)
    target = array > 0
    if residual_budget == 0:
        candidates = []
    else:
        candidates = coast_shapes.candidates(target, base["field"] > 0.0)
    return refine(base, target, candidates, residual_terms=residual_budget,
                  ranking=ranking, passage_budget=passage_budget)
