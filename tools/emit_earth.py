"""Deterministic Lua emitter for the F-Earth multiresolution tent model."""
from __future__ import annotations

import math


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


def emit_lua(width, height, count, digest, fine_terms, coarse_terms):
    fine = build_expression(width, fine_terms, "fe_u", "fe_v")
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


def write_lua(path, width, height, count, digest, fine_terms, coarse_terms):
    text = emit_lua(width, height, count, digest, fine_terms, coarse_terms)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return text
