"""Fast balanced winding compiler for native vector shorelines."""
from __future__ import annotations

from collections import namedtuple
import math

import numpy as np

import emit_earth
import vector_coast

_Line = namedtuple("_Line", "x y slope low high")


def _f32(value):
    with np.errstate(over="ignore", invalid="ignore"):
        return float(np.float32(value))


def _norm(value, places):
    text = f"{0.0 if value == 0.0 else value:.{places}f}"
    with np.errstate(over="ignore", invalid="ignore"):
        rounded = np.float32(text)
    if not bool(np.isfinite(rounded)):
        raise ValueError("normalized literal must be finite")
    return float(rounded)


def _fmt(value):
    rounded = np.float32(value)
    if not bool(np.isfinite(rounded)):
        raise ValueError("normalized literal must be finite")
    text = np.format_float_positional(rounded, unique=True, trim="-")
    if text == "-0":
        text = "0"
    return f"({text})" if text.startswith("-") else text


def _next32(value):
    return float(np.nextafter(np.float32(value), np.float32(np.inf),
                              dtype=np.float32))


def _prev32(value):
    return float(np.nextafter(np.float32(value), np.float32(-np.inf),
                              dtype=np.float32))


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


def _eval_line(line, y):
    product = _f32(y - line.y) * line.slope
    return (_f32(line.x + _f32(product)), _f32(line.x + product))


def _separated(left, right, low, high):
    a = _eval_line(left, low) + _eval_line(left, high)
    b = _eval_line(right, low) + _eval_line(right, high)
    return max(a) <= min(b)


def _prove_le(left, right, low, high, splits=64):
    """Prove rounded left<=right on f32 [low,high], or reject conservatively.

    Rounded lines are monotone, so endpoint values bound each interval; both
    evaluation orders are considered. Ambiguous intervals bisect until the
    64-split budget is exhausted, then the merge is refused.
    """
    if low > high:
        return True
    stack, used = [(low, high)], 0
    while stack:
        first, last = stack.pop()
        if _separated(left, right, first, last):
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
        used += 1
        after = _next32(middle)
        if after <= last:
            stack.append((after, last))
        stack.append((first, middle))
    return True


def _join_ok(left, right, join, direction, run_low, run_high):
    before, after = _prev32(join), _prev32(run_high)
    if direction > 0:
        return (_prove_le(right, left, run_low, before)
                and _prove_le(left, right, join, after))
    return (_prove_le(left, right, run_low, before)
            and _prove_le(right, left, join, after))


def _line_expr(line):
    return f"{_fmt(line.x)}+(v-{_fmt(line.y)})*{_fmt(line.slope)}"


def _group_test(lines, direction):
    expressions = [_line_expr(line) for line in lines]
    if len(expressions) == 1:
        return f"u<{expressions[0]}"
    operator = "max" if direction > 0 else "min"
    while len(expressions) > 1:
        expressions = [
            f"{operator}({expressions[i]},{expressions[i + 1]})"
            if i + 1 < len(expressions) else expressions[i]
            for i in range(0, len(expressions), 2)]
    return f"u<{expressions[0]}"


def _make_term(group, up, direction):
    low = min(line.low for line in group)
    high = max(line.high for line in group)
    test = _group_test(group, direction)
    if up:
        gate, sign = f"((v>={_fmt(low)})-(v>={_fmt(high)}))", 1
    else:
        gate, sign = f"((v>={_fmt(high)})-(v>={_fmt(low)}))", -1
    return {"expr": f"{gate}*({test})", "lo": low, "hi": high,
            "sign": sign, "test": test}


def _process_run(lines, up):
    ordered = lines if up else list(reversed(lines))
    segments, current = [], []
    for line in ordered:
        if line.low == line.high:
            if current:
                segments.append(current)
                current = []
            segments.append([line])
        else:
            current.append(line)
    if current:
        segments.append(current)

    terms = []
    for segment in segments:
        if len(segment) == 1 and segment[0].low == segment[0].high:
            terms.append(_make_term(segment, up, 0))
            continue
        run_low, run_high = segment[0].low, segment[-1].high
        group, direction = [], 0

        def flush():
            nonlocal group, direction
            if group:
                terms.append(_make_term(group, up, direction))
            group, direction = [], 0

        for line in segment:
            if not group:
                group, direction = [line], 0
                continue
            previous = group[-1]
            if len(group) >= 64 or line.slope == previous.slope:
                flush()
                group = [line]
                continue
            next_direction = 1 if line.slope > previous.slope else -1
            if ((direction and direction != next_direction)
                    or previous.high != line.low
                    or not _join_ok(previous, line, previous.high,
                                    next_direction, run_low, run_high)):
                flush()
                group = [line]
                continue
            group.append(line)
            direction = next_direction
        flush()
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
        body = emit_earth.balanced_sum(
            [term["expr"] for term in grouped])
        parts.append(
            f"if((fe_lat0 - fe_ymin / fe_scale >= {_fmt(_norm(low, 11))}) * "
            f"(fe_lat0 - fe_ymax / fe_scale <= {_fmt(_norm(high, 11))}), "
            f"{body}, 0)")
    return emit_earth.balanced_sum(parts)
