"""Deterministic Lua emitter for the F-Earth multiresolution tent model."""
from __future__ import annotations

import math
import numbers


def _number(value):
    if not math.isfinite(value):
        raise ValueError("model coefficients must be finite")
    if value == 0.0:
        return "0"
    text = format(float(value), ".12g")
    return "0" if text == "-0" else text


def _lua_string(value):
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') \
        .replace("\n", "\\n").replace("\r", "\\r") + '"'


def balanced_sum(items):
    items = [item for item in items if item]
    if not items:
        return "0"
    while len(items) > 1:
        combined = []
        for index in range(0, len(items), 2):
            if index + 1 < len(items):
                combined.append(f"({items[index]} + {items[index + 1]})")
            else:
                combined.append(items[index])
        items = combined
    return items[0]


def build_expression(width, terms, u_input, v_input):
    """Build one noise expression plus shared tent-factor locals."""
    row_groups = {}
    for step, row, col, value in terms:
        if value == 0.0:
            continue
        row_groups.setdefault((int(step), int(row)), []).append(
            (int(col), float(value)))

    factors = {}
    factor_order = {}

    def horizontal_factor(step, col):
        key = f"u{step}_{col}"
        if key not in factors:
            pos = col * step
            if col == 0:
                text = (f"max(0, 1 - min({u_input}, {width} - {u_input}) "
                        f"/ {step})")
            else:
                text = (f"max(0, 1 - abs({u_input} - {pos}) / {step})")
            factors[key] = text
            factor_order[key] = (0, step, col)
        return key

    def vertical_factor(step, row):
        key = f"v{step}_{row}"
        if key not in factors:
            pos = row * step
            factors[key] = (f"max(0, 1 - abs({v_input} - {pos}) / {step})")
            factor_order[key] = (1, step, row)
        return key

    row_expressions = []
    for (step, row) in sorted(row_groups):
        vkey = vertical_factor(step, row)
        inner_terms = []
        for col, value in sorted(row_groups[(step, row)]):
            ukey = horizontal_factor(step, col)
            inner_terms.append(f"({_number(value)}) * {ukey}")
        row_expressions.append(f"{vkey} * {balanced_sum(inner_terms)}")

    locals_table = {}
    for key in sorted(factors, key=lambda name: factor_order[name]):
        locals_table[key] = factors[key]
    return {
        "expression": balanced_sum(row_expressions),
        "local_expressions": locals_table,
    }



def _balanced_operator(items, name):
    reduced = list(items)
    if not reduced:
        raise ValueError("balanced reduction needs at least one item")
    while len(reduced) > 1:
        combined = []
        for index in range(0, len(reduced), 2):
            if index + 1 < len(reduced):
                combined.append(f"{name}({reduced[index]}, {reduced[index + 1]})")
            else:
                combined.append(reduced[index])
        reduced = combined
    return reduced[0]


def _operand(value):
    return f"({_number(value)})"


def _validate_ellipse_for_lua(ellipse, width, height):
    try:
        land, cx, cy, a, b, c = ellipse
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "ellipse must be (land, cx, cy, a, b, c)") from exc
    if not isinstance(land, bool):
        raise ValueError("ellipse land flag must be boolean")
    values = []
    for name, value in (("cx", cx), ("cy", cy), ("a", a), ("b", b),
                        ("c", c)):
        if isinstance(value, bool) or not isinstance(
                value, (int, float, numbers.Real)):
            raise ValueError(f"ellipse {name} must be finite numeric")
        value = float(value)
        if not math.isfinite(value):
            raise ValueError(f"ellipse {name} must be finite numeric")
        values.append(value)
    cx, cy, a, b, c = values
    if not (0.0 <= cx < width and 0.0 <= cy < height):
        raise ValueError("ellipse center must be inside the image bounds")
    if a <= 0.0 or c <= 0.0:
        raise ValueError("ellipse quadratic must be positive definite")
    det = a * c - 0.25 * b * b
    if not math.isfinite(det) or det <= 0.0:
        raise ValueError("ellipse quadratic must be positive definite")
    return land, cx, cy, a, b, c, det


def _hybrid_fine_expression(width, height, base_fine, fine_terms,
                            count, ellipses):
    if isinstance(count, bool) or not isinstance(count, numbers.Integral):
        raise ValueError("count must be an integer")
    if isinstance(width, bool) or isinstance(height, bool):
        raise ValueError("width and height must be positive integers")
    width_int = int(width)
    height_int = int(height)
    if width_int <= 0 or height_int <= 0:
        raise ValueError("width and height must be positive integers")
    if width_int != width or height_int != height:
        raise ValueError("width and height must be integers")
    try:
        ellipse_list = list(ellipses)
    except TypeError as exc:
        raise ValueError("ellipses must be an iterable") from exc
    total = len(fine_terms) + len(ellipse_list)
    if int(count) != total:
        raise ValueError("count must equal fine terms plus ellipses")
    if total >= 20000:
        raise ValueError("term plus ellipse count must be below 20000")

    local_expressions = dict(base_fine["local_expressions"])
    land_terms = []
    water_terms = []
    for index, ellipse in enumerate(ellipse_list):
        land, cx, cy, a, b, c, det = _validate_ellipse_for_lua(
            ellipse, width_int, height_int)
        dx_key = f"e{index}_dx"
        dy_key = f"e{index}_dy"
        dy_expr = f"(fe_v - {_operand(cy)})"
        dx_raw = f"(fe_u - {_operand(cx)})"
        radius_x = math.sqrt(2.0 * c / det)
        touches_seam = (cx - radius_x <= 0.0
                        or cx + radius_x >= width_int)
        if touches_seam:
            width_text = str(width_int)
            dx_expr = (f"({dx_raw} - {width_text} * floor("
                       f"{dx_raw} / {width_text} + 0.5))")
        else:
            dx_expr = dx_raw
        local_expressions[dx_key] = dx_expr
        local_expressions[dy_key] = dy_expr
        q_expr = (f"{dx_key} * ({_operand(a)} * {dx_key} + "
                  f"{_operand(b)} * {dy_key}) + "
                  f"{_operand(c)} * {dy_key} * {dy_key}")
        if land:
            land_terms.append(f"(1 - ({q_expr}))")
        else:
            water_terms.append(f"({q_expr} - 1)")

    expression = f"clamp({base_fine['expression']}, -1, 1)"
    if land_terms:
        land_reduction = _balanced_operator(land_terms, "max")
        expression = f"max({expression}, {land_reduction})"
    if water_terms:
        water_reduction = _balanced_operator(water_terms, "min")
        expression = f"min({expression}, {water_reduction})"
    return {"expression": expression, "local_expressions": local_expressions}


def _emit_part(name, part):
    lines = [
        f"  {name} = {{",
        f'    expression = {_lua_string(part["expression"])},',
        "    local_expressions = {",
    ]
    for key, value in part["local_expressions"].items():
        lines.append(f"      {key} = {_lua_string(value)},")
    lines.extend([
        "    },",
        "  },",
    ])
    return "\n".join(lines)


def _validate_vector_inputs(width, height, count, coarse_terms,
                            vector_edges):
    if isinstance(width, bool) or isinstance(height, bool):
        raise ValueError("width and height must be positive integers")
    if not isinstance(width, numbers.Integral) or not isinstance(
            height, numbers.Integral):
        raise ValueError("width and height must be positive integers")
    width_int = int(width)
    height_int = int(height)
    if width_int <= 0 or height_int <= 0:
        raise ValueError("width and height must be positive integers")
    if isinstance(count, bool) or not isinstance(count, numbers.Integral):
        raise ValueError("count must be an integer")
    count_int = int(count)
    if count_int < 0:
        raise ValueError("count must be a non-negative integer")
    try:
        edge_list = list(vector_edges)
    except TypeError as exc:
        raise ValueError("vector_edges must be an iterable") from exc
    if count_int != len(edge_list):
        raise ValueError("count must equal the number of vector edges")
    try:
        coarse_list = list(coarse_terms)
    except TypeError as exc:
        raise ValueError("coarse_terms must be an iterable") from exc
    if len(edge_list) + len(coarse_list) >= 20000:
        raise ValueError(
            "vector edge plus coarse term count must be below 20000")
    return width_int, height_int, count_int, coarse_list, edge_list


_VECTOR_BEND_STAGES = (
    ("0.63 / vg", "0.021 / vg"),
    ("0.165 / vg", "0.011 / vg"),
    ("0.05 / vg", "0.0036 / vg"),
    ("min(0.019, 7 / fe_scale)", "min(0.001, 0.43 / fe_scale)"),
)
_VECTOR_BEND_NAMES = (
    ("fe_bend_u1", "fe_bend_v1"),
    ("fe_bend_u2", "fe_bend_v2"),
    ("fe_bend_u3", "fe_bend_v3"),
    ("fe_bend_fe_lon", "fe_bend_fe_lat"),
)


def _vector_bend_prototype(name, axis, u_input, v_input, wave, amp, seed,
                           local_expressions):
    expression = (
        f"{axis} + vfade * (({amp}) * clamp(basis_noise("
        f"{u_input} / ({wave}), {v_input} / ({wave}), "
        f"map_seed, {seed}, 1, 1), -1, 1))")
    return _emit_noise_prototype(name, expression, local_expressions)


def _emit_noise_prototype(name, expression, local_expressions=None, local_functions=None):
    lines = [
        "  {",
        '    type = "noise-expression",',
        f"    name = {_lua_string(name)},",
        f"    expression = {_lua_string(expression)},",
    ]
    if local_expressions is not None:
        lines.append("    local_expressions = {")
        for key, value in local_expressions.items():
            lines.append(f"      {key} = {_lua_string(value)},")
        lines.append("    },")
    if local_functions:
        lines.append("    local_functions = {")
        for key, value in local_functions.items():
            lines.append(f"      {key} = {value},")
        lines.append("    },")
    lines.append("  },")
    return "\n".join(lines)


def emit_vector_lua(width, height, count, digest, coarse_terms,
                    vector_edges, *, bent=False, optimized=False, rebase=False,
                    vertices=False, cell_program=None):
    if vertices and cell_program is not None:
        raise ValueError("cannot combine vertices and cells winding")
    if vertices and not (rebase and optimized and bent):
        raise ValueError(
            "vertices winding requires rebase=True, optimized=True and bent=True")
    if cell_program is not None and not (rebase and optimized and bent):
        raise ValueError(
            "cells winding requires rebase=True, optimized=True and bent=True")
    if rebase and not optimized:
        raise ValueError("shared latitude origins require the optimized winding compiler")
    if optimized and not bent:
        raise ValueError("optimized vector export requires bent=True")
    width_int, height_int, count_int, coarse_list, edge_list = \
        _validate_vector_inputs(width, height, count, coarse_terms,
                                vector_edges)
    if optimized and len(edge_list) + len(coarse_list) + 8 >= 20000:
        raise ValueError(
            "vector edge plus coarse term and warp call count must be below 20000")
    vector_locals = {
        "vector_period": "360 * fe_scale",
        "vector_x": (
            "floor(x) - vector_period * "
            "floor(floor(x) / vector_period + 0.5)"),
        "vector_lon_raw": "fe_lon0 + vector_x / fe_scale",
    }
    cell_locals = None
    if optimized:
        if vertices:
            import vertex_winding
            winding = vertex_winding.winding_expression(edge_list)
        elif cell_program is not None:
            from cell_winding import CellProgram
            if not isinstance(cell_program, CellProgram):
                raise ValueError("invalid cells winding program")
            cell_locals, winding = cell_program.fields, cell_program.winding
        else:
            import fast_winding
            winding = fast_winding.winding_expression(edge_list, rebase=rebase)
    else:
        import vector_coast
        winding = vector_coast.winding_expression(edge_list)
    prefix = []
    if bent:
        bend_locals = {
            **vector_locals,
            "vu": (
                "vector_lon_raw - 360 * floor((vector_lon_raw + 180) / 360)"),
            "vv": "fe_lat0 - floor(y) / fe_scale",
            "vfade": (
                "clamp(min(180 - abs(vu), 90 - abs(vv)) / 0.5, 0, 1)"),
            "vg": "max(1, fe_scale / 900)",
        }
        prefix = ["data:extend({"]
        previous_u, previous_v = "vu", "vv"
        for index, ((wave, amp), (lon_name, lat_name)) in enumerate(
                zip(_VECTOR_BEND_STAGES, _VECTOR_BEND_NAMES)):
            prefix.append(_vector_bend_prototype(
                lon_name, previous_u, previous_u, previous_v,
                wave, amp, 8821 + 2 * index, bend_locals))
            prefix.append(_vector_bend_prototype(
                lat_name, previous_v, previous_u, previous_v,
                wave, amp, 8822 + 2 * index, bend_locals))
            previous_u, previous_v = lon_name, lat_name
        if cell_program is not None and cell_program.columns:
            # Long lookup tables in the fine field's shared scope are slow to
            # load. Each independent prototype uses only candidate coordinates.
            for name, table in cell_program.columns.items():
                prefix.append(_emit_noise_prototype(name, table, {"ck": cell_locals["ck"]}))
        prefix.append("})")
        lon_alias, lat_alias = (("u", "v") if optimized
                                else ("fe_lon", "fe_lat"))
        fine_locals = {
            lon_alias: "fe_bend_fe_lon",
            lat_alias: "fe_bend_fe_lat",
            "vector_winding": winding,
        }
        if cell_locals is not None:
            for key, value in cell_locals.items():
                if key not in fine_locals:
                    fine_locals[key] = value
    else:
        # fe_lon intentionally shadows the global only in this vector scope.
        fine_locals = {
            **vector_locals,
            "fe_lon": (
                "vector_lon_raw - 360 * floor((vector_lon_raw + 180) / 360)"),
            "vector_winding": winding,
        }
    fine = {
        "expression": "2 * (vector_winding > 0) - 1",
        "local_expressions": fine_locals,
    }
    coarse = build_expression(width_int, coarse_list, "fe_u0", "fe_v0")
    lines = prefix + [
        "return {",
        f"  width = {width_int},",
        f"  height = {height_int},",
        f"  count = {count_int},",
        f"  digest = {_lua_string(digest)},",
        _emit_part("fine", fine),
        _emit_part("coarse", coarse),
        "}",
        "",
    ]
    return "\n".join(lines)


def write_vector_lua(path, width, height, count, digest, coarse_terms,
                     vector_edges, *, bent=False, optimized=False, rebase=False,
                     vertices=False, cell_program=None):
    kwargs = {"cell_program": cell_program} if cell_program is not None else {}
    text = emit_vector_lua(
        width, height, count, digest, coarse_terms, vector_edges,
        bent=bent, optimized=optimized, rebase=rebase, vertices=vertices,
        **kwargs)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return text


def emit_lua(width, height, count, digest, fine_terms, coarse_terms,
             *, ellipses=None, vector_edges=None):
    if vector_edges is not None:
        if ellipses is not None:
            raise ValueError("cannot combine vector_edges and ellipses")
        return emit_vector_lua(
            width, height, count, digest, coarse_terms, vector_edges)
    fine = build_expression(width, fine_terms, "fe_u", "fe_v")
    if ellipses is not None:
        fine = _hybrid_fine_expression(
            width, height, fine, fine_terms, count, ellipses)
    coarse = build_expression(width, coarse_terms, "fe_u0", "fe_v0")
    lines = [
        "return {",
        f"  width = {int(width)},",
        f"  height = {int(height)},",
        f"  count = {int(count)},",
        f"  digest = {_lua_string(digest)},",
        _emit_part("fine", fine),
        _emit_part("coarse", coarse),
        "}",
        "",
    ]
    return "\n".join(lines)


def write_lua(path, width, height, count, digest, fine_terms, coarse_terms,
              *, ellipses=None, vector_edges=None):
    text = emit_lua(width, height, count, digest, fine_terms, coarse_terms,
                    ellipses=ellipses, vector_edges=vector_edges)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return text
