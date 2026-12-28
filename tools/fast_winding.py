"""Fast balanced winding compiler for native vector shorelines."""
from __future__ import annotations

from collections import namedtuple
import math
import struct

import numpy as np

import emit_earth
import vector_coast

_F32 = struct.Struct("f")
_Line = namedtuple("_Line", "x y slope low high")
_MAX_GROUP = 16


def _f32(value):
    try:
        return _F32.unpack(_F32.pack(value))[0]
    except (OverflowError, struct.error):
        return math.copysign(math.inf, value) if value else 0.0


def _norm(value, places):
    if not math.isfinite(value):
        raise ValueError("normalized literal must be finite")
    try:
        rounded = _f32(float(f"{0.0 if value == 0.0 else value:.{places}f}"))
    except (OverflowError, ValueError) as exc:
        raise ValueError("normalized literal must be finite") from exc
    if not math.isfinite(rounded):
        raise ValueError("normalized literal must be finite")
    return rounded


def _fmt(value):
    if not math.isfinite(value):
        raise ValueError("normalized literal must be finite")
    text = np.format_float_positional(np.float32(value), unique=True, trim="-")
    if text == "-0":
        text = "0"
    return f"({text})" if text.startswith("-") else text


def _next32(value):
    return float(np.nextafter(
        np.float32(value), np.float32(np.inf), dtype=np.float32))


def _prev32(value):
    return float(np.nextafter(
        np.float32(value), np.float32(-np.inf), dtype=np.float32))


def _make_line(x0, y0, y1, slope):
    x, y, y1n = _norm(x0, 11), _norm(y0, 11), _norm(y1, 11)
    low, high = (y, y1n) if y <= y1n else (y1n, y)
    return _Line(x, y, _norm(slope, 12), low, high)


def _runs(edges):
    current, end, direction = [], None, None
    for x0, y0, x1, y1, slope in vector_coast._iter_winding_edges(edges):
        line, up = _make_line(x0, y0, y1, slope), y1 > y0
        if current and end == (x0, y0) and direction == up:
            current.append(line)
        else:
            if current:
                yield current, direction
            current, direction = [line], up
        end = (x1, y1)
    if current:
        yield current, direction


def _bounds(line, y):
    product = _f32(y - line.y) * line.slope
    split = _f32(line.x + _f32(product))
    total = line.x + product
    fused = _f32(total)
    down = _f32(math.nextafter(total, -math.inf))
    up = _f32(math.nextafter(total, math.inf))
    return min(split, fused, down), max(split, fused, up)


def _prove_le(left, right, low, high, splits=64):
    """Prove rounded left<=right on f32 [low,high]; reject unsafe/uncertain.

    Both split and fused bounds are checked at both endpoints; endpoint
    failure rejects immediately, otherwise intervals split until separated or
    the conservative 64-split budget is exhausted (fallback: do not merge).
    """
    if low > high:
        return True
    fa, fb = _bounds(left, low), _bounds(right, low)
    if fa[1] > fb[0]:
        return False
    if low == high:
        return True
    ga, gb = _bounds(left, high), _bounds(right, high)
    if ga[1] > gb[0]:
        return False
    stack, used = [(low, high, fa, fb, ga, gb)], 0
    while stack:
        first, last, fa, fb, ga, gb = stack.pop()
        if max(fa[1], ga[1]) <= min(fb[0], gb[0]):
            continue
        if first >= last or used >= splits:
            return False
        middle = _f32(0.5 * (first + last))
        if middle >= last:
            middle = _prev32(last)
        if middle < first:
            middle = first
        if middle >= last:
            return False
        if middle == first:
            ma, mb = fa, fb
        else:
            ma, mb = _bounds(left, middle), _bounds(right, middle)
            if ma[1] > mb[0]:
                return False
        after = _next32(middle)
        if after == last:
            aa, ab = ga, gb
        else:
            aa, ab = _bounds(left, after), _bounds(right, after)
            if aa[1] > ab[0]:
                return False
        used += 1
        stack.append((after, last, aa, ab, ga, gb))
        stack.append((first, middle, fa, fb, ma, mb))
    return True


def _append_op(group, line, run_high):
    """Return max/min merge op if left-associated E stays exact, else None.

    Induction: E follows each earlier line L on L's [low,high) interval and
    equals the last line p on the remaining tail. Appending q needs q<=L
    (or >= for min) on every L interval and p<=q (or p>=q) on q's remaining
    tail, so the checks suffice even across mixed max/min turns.
    """
    prev = group[-1]
    if (prev.slope == line.slope or prev.low == prev.high
            or line.low == line.high or prev.high != line.low):
        return None
    increasing = line.slope > prev.slope
    for earlier in group:
        low, high = earlier.low, _prev32(earlier.high)
        if increasing:
            if not _prove_le(line, earlier, low, high):
                return None
        elif not _prove_le(earlier, line, low, high):
            return None
    low, high, operation = line.low, _prev32(run_high), (
        "max" if increasing else "min")
    if increasing:
        return operation if _prove_le(prev, line, low, high) else None
    return operation if _prove_le(line, prev, low, high) else None


def _line_expr(line):
    return f"{_fmt(line.x)}+(v-{_fmt(line.y)})*{_fmt(line.slope)}"


def _make_term(group, up, expression):
    low, high = group[0].low, group[-1].high
    test = f"u<{expression}"
    if up:
        gate, sign = f"((v>={_fmt(low)})-(v>={_fmt(high)}))", 1
    else:
        gate, sign = f"((v>={_fmt(high)})-(v>={_fmt(low)}))", -1
    return {"expr": f"{gate}*({test})", "lo": low, "hi": high,
            "sign": sign, "test": test}


def _process_run(lines, up):
    ordered = lines if up else list(reversed(lines))
    run_high = ordered[-1].high
    terms, group, expression = [], [], ""
    for line in ordered:
        if not group:
            group, expression = [line], _line_expr(line)
            continue
        operation = (None if len(group) >= _MAX_GROUP
                     else _append_op(group, line, run_high))
        if operation is None:
            terms.append(_make_term(group, up, expression))
            group, expression = [line], _line_expr(line)
        else:
            expression = f"{operation}({expression},{_line_expr(line)})"
            group.append(line)
    if group:
        terms.append(_make_term(group, up, expression))
    return terms


def _pair_terms(terms):
    result, pending = [], {}
    for term in terms:
        key = (term["lo"], term["hi"])
        if key[0] == key[1]:
            result.append(term)
            continue
        opposite = pending.get(key, {}).get(-term["sign"])
        if opposite:
            index = opposite.pop()
            other = result[index]
            pos, neg = ((term, other) if term["sign"] > 0
                        else (other, term))
            gate = f"((v>={_fmt(key[0])})-(v>={_fmt(key[1])}))"
            result[index] = {
                "expr": f"{gate}*(({pos['test']})-({neg['test']}))",
                "lo": key[0], "hi": key[1], "sign": 0, "test": None}
        else:
            result.append(term)
            pending.setdefault(key, {}).setdefault(
                term["sign"], []).append(len(result) - 1)
    return result


def winding_expression(edges):
    """Compile validated edges into a signed, latitude-binned expression."""
    terms = []
    for lines, up in _runs(edges):
        terms.extend(_process_run(lines, up))
    terms = _pair_terms(terms)
    if not terms:
        return "0"
    bins = {}
    for term in terms:
        bins.setdefault(math.floor(term["lo"] / 30.0), []).append(term)
    parts = []
    for key in sorted(bins):
        grouped = bins[key]
        low = min(term["lo"] for term in grouped) - 0.1
        high = max(term["hi"] for term in grouped) + 0.1
        body = emit_earth.balanced_sum([term["expr"] for term in grouped])
        parts.append(
            f"if((fe_lat0 - fe_ymin / fe_scale >= {_fmt(_norm(low, 11))}) * "
            f"(fe_lat0 - fe_ymax / fe_scale <= {_fmt(_norm(high, 11))}), "
            f"{body}, 0)")
    return emit_earth.balanced_sum(parts)
