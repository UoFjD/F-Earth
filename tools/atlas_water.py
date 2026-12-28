"""Native Atlas waterway, canal, and ford noise-expression generator."""
from __future__ import annotations

import math
import numbers

import terra_segments as ts

RIVER_GROUPS = (
    ("main", "h"), ("main", "v"), ("minor", "h"), ("minor", "v"),
)
SEG_LOCALS = {"X": "fe_bend_fe_lon", "Y": "fe_bend_fe_lat"}
CANAL_LOCALS = {"XP": "fe_lon", "YP": "fe_lat"}
FORD_LOCALS = {
    "tx": "(fe_lon + 180) * fe_scale",
    "ty": "(90 - fe_lat) * fe_scale",
    "fx": "abs(tx - 216 * floor(tx / 216 + 0.5)) < 3",
    "fy": "abs(ty - 216 * floor(ty / 216 + 0.5)) < 3",
}


def _lua_string(value):
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') \
        .replace("\n", "\\n").replace("\r", "\\r") + '"'


def _points(value):
    try:
        raw = list(value)
    except TypeError as exc:
        raise ValueError("waterway points must be an iterable") from exc
    if len(raw) < 2:
        raise ValueError("waterway must have at least two points")
    coords = []
    for point in raw:
        try:
            x, y = float(point[0]), float(point[1])
        except (TypeError, ValueError, IndexError) as exc:
            raise ValueError("waterway points must be lon/lat pairs") from exc
        if (not math.isfinite(x) or not math.isfinite(y)
                or abs(x) > 180.0 or abs(y) > 90.0):
            raise ValueError("waterway coordinates must be finite lon/lat")
        coords.append((x, y))
    for (x0, y0), (x1, y1) in zip(coords, coords[1:]):
        if x0 == x1 and y0 == y1:
            raise ValueError("waterway has a degenerate segment")
        if abs(x1 - x0) > 180.0:
            raise ValueError("waterway segment jumps over 180 degrees")
    return coords


def _items(value, label):
    try:
        iterator = iter(value)
    except TypeError as exc:
        raise ValueError(f"{label} must be an iterable") from exc
    for item in iterator:
        if not isinstance(item, dict) or "points" not in item:
            raise ValueError(f"{label} entries must be dicts with points")
        yield item


def _rank(value):
    if (isinstance(value, (bool,)) or not isinstance(value, numbers.Integral)
            or not 1 <= int(value) <= 4):
        raise ValueError("river rank must be an integer from 1 to 4")
    return int(value)


def _prototype(name, expression, *, locals_=None, functions=None):
    lines = [
        "  {",
        '    type = "noise-expression",',
        f"    name = {_lua_string(name)},",
        f"    expression = {_lua_string(expression)},",
    ]
    if locals_:
        lines.append("    local_expressions = {")
        for key, value in locals_.items():
            lines.append(f"      {key} = {_lua_string(value)},")
        lines.append("    },")
    if functions:
        lines.append("    local_functions = {")
        for key, value in functions.items():
            lines.append(f"      {key} = {value},")
        lines.append("    },")
    lines.append("  },")
    return "\n".join(lines)


def emit_waterways(rivers, canals):
    """Emit standalone Lua noise-expression prototypes for Atlas water."""
    groups = {key: [] for key in RIVER_GROUPS}
    for item in _items(rivers, "rivers"):
        rank = _rank(item.get("rank"))
        group = "main" if rank <= 2 else "minor"
        coords = _points(item.get("points"))
        for start, end in zip(coords, coords[1:]):
            dx, dy = end[0] - start[0], end[1] - start[1]
            axis = "h" if abs(dx) >= abs(dy) else "v"
            call = ts.seg_call(start, end, "river")
            if call is not None:
                groups[(group, axis)].append(call)

    canal_calls = []
    for item in _items(canals, "canals"):
        coords = _points(item.get("points"))
        for start, end in zip(coords, coords[1:]):
            call = ts.seg_call(start, end, "passage")
            if call is not None:
                canal_calls.append(call)

    has_rivers = any(groups.values())
    has_canals = bool(canal_calls)
    prototypes = []

    if has_rivers or has_canals:
        prototypes.append(("fe_water_scale", "(fe_scale / 270) ^ 0.75"))
    if has_rivers:
        prototypes.extend([
            ("fe_river_var",
             "1 + 0.12 * clamp(basis_noise(fe_bend_fe_lon * fe_scale / 32, "
             "fe_bend_fe_lat * fe_scale / 32, map_seed, 7127, 1, 1), "
             "-1, 1)"),
            ("fe_river_main_width",
             "clamp(4.5 * fe_water_scale * fe_river_var, 1.5, 24)"),
            ("fe_river_minor_width",
             "clamp(2.75 * fe_water_scale * fe_river_var, 1.5, 24)"),
        ])
        for group, axis in RIVER_GROUPS:
            calls = groups[(group, axis)]
            if calls:
                prototypes.append((
                    f"fe_river_{group}_{axis}", ts.min_tree(calls),
                    SEG_LOCALS, {"seg": ts.SEG_FN}))

    def signed(axis):
        terms = []
        for group, group_axis in RIVER_GROUPS:
            if group_axis != axis or not groups[(group, axis)]:
                continue
            terms.append(
                f"sqrt(fe_river_{group}_{axis}) * fe_scale - "
                f"fe_river_{group}_width")
        return ts.min_tree(terms) if terms else "100"

    prototypes.append(("fe_river_x", signed("h")))
    prototypes.append(("fe_river_y", signed("v")))
    if has_rivers:
        prototypes.append((
            "fe_river_cut",
            "if(fe_rivers_on > 0.5, max(-2.8, min(fe_river_x, fe_river_y)), "
            "100)"))
    else:
        prototypes.append(("fe_river_cut", "100"))

    if has_canals:
        prototypes.append((
            "fe_canal_dist", ts.min_tree(canal_calls),
            CANAL_LOCALS, {"seg": ts.SEG_FN}))
        prototypes.append((
            "fe_canal_cut",
            "if(fe_canals_on > 0.5, max(-2.8, sqrt(fe_canal_dist) * "
            "fe_scale - clamp(4.0 * fe_water_scale, 1.5, 24)), 100)"))
    else:
        prototypes.append(("fe_canal_cut", "100"))

    prototypes.append((
        "fe_water_cut",
        "min(fe_river_cut, fe_canal_cut)"
        if has_rivers or has_canals else "100"))
    if has_rivers:
        prototypes.append((
            "fe_ford_mask",
            "if((fe_rivers_on > 0.5) * (fe_fords_on > 0.5) * "
            "(min(fe_river_x, fe_river_y) < 0) * (fe_canal_cut >= 0), "
            "if(fe_river_x <= fe_river_y, fx, fy), 0)",
            FORD_LOCALS))
    else:
        prototypes.append(("fe_ford_mask", "0"))

    blocks = []
    for entry in prototypes:
        name, expression = entry[0], entry[1]
        locals_ = entry[2] if len(entry) > 2 else None
        functions = entry[3] if len(entry) > 3 else None
        blocks.append(_prototype(
            name, expression, locals_=locals_, functions=functions))
    return "data:extend({\n" + "\n".join(blocks) + "\n})\n"
