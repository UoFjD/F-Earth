"""Fast balanced winding compiler for native vector shorelines."""
from __future__ import annotations

from collections import defaultdict, namedtuple
import math
import struct

import numpy as np

import emit_earth
import vector_coast

_F32 = struct.Struct("f")
_Line = namedtuple("_Line", "x y slope low high")
_Span = namedtuple("_Span", "low high up test")
_MAX_GROUP = 16
# All four warp amplitudes together move latitude by at most 0.0366 degrees.
# Extend each bin by more than this to cover rounding at the saved map edges.
_LATITUDE_MARGIN = 0.1


def _f32(value):
    try:
        return _F32.unpack(_F32.pack(value))[0]
    except OverflowError:
        return math.copysign(math.inf, value)


def _norm(value, places):
    # Quantize only after matching the 0.2.2 export's decimal precision.
    rounded = _f32(float(f"{value:.{places}f}"))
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
    # Two binary32 operands multiply exactly in binary64. Include both separate
    # instructions and a fused multiply-add, enclosing a possible double rounding.
    product = _f32(y - line.y) * line.slope
    split = _f32(line.x + _f32(product))
    total = line.x + product
    return (min(split, _f32(math.nextafter(total, -math.inf))),
            max(split, _f32(math.nextafter(total, math.inf))))


def _prove_le(left, right, low, high, splits=64):
    """Certify left <= right over an inclusive binary32 interval."""
    if low > high:
        return True

    def limits(y):
        return _bounds(left, y)[1], _bounds(right, y)[0]

    stack = [(low, high, limits(low), limits(high))]
    while stack:
        lo, hi, (a0, b0), (a1, b1) = stack.pop()
        # Both rounded affine functions are monotone. Disjoint endpoint
        # ranges prove the order throughout, even for opposite slopes.
        if not all(map(math.isfinite, (a0, b0, a1, b1))):
            return False
        if max(a0, a1) <= min(b0, b1):
            continue
        if a0 > b0 or a1 > b1 or splits <= 0:
            return False
        splits -= 1
        mid = _f32((lo + hi) * 0.5)
        if mid == hi:
            mid = _prev32(hi)
        after = _next32(mid)
        # A singleton half is an already checked endpoint.
        if lo < mid:
            stack.append((lo, mid, (a0, b0), limits(mid)))
        if after < hi:
            stack.append((after, hi, limits(after), (a1, b1)))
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


# At 5500 tiles/degree even the largest allowed change to a longitude
# comparison is below 0.168 tile. Latitude gates and slopes are unchanged.
MAX_CROSSING_SHIFT = 2.0 ** -15


def _roundoff(size):
    """Half an ulp at the largest magnitude of a binary32 operation."""
    if size == 0:
        return 0.0
    return max(2.0 ** -150, 2.0 ** (math.frexp(math.nextafter(size, math.inf))[1] - 25))


def _error(line, low, high):
    """Absolute error of x + (v-y)*s, including separate or fused mul-add."""
    x, y, s = line.x, line.y, line.slope
    d = max(abs(low - y), abs(high - y))
    # Sterbenz's lemma gives exact subtraction for this entire interval.
    exact = not y or (low * y >= 0 and high * y >= 0
                      and min(abs(low), abs(high)) * 2 >= abs(y)
                      and max(abs(low), abs(high)) <= 2 * abs(y))
    subtraction = 0.0 if exact else _roundoff(d)
    product = subtraction * abs(s) + _roundoff((d + subtraction) * abs(s))
    value = max(abs(x + (v - y) * s) for v in (low, high))
    return product + _roundoff(value + product)


def _rebase(line, low, high):
    """Prefer a folded intercept, then shared dyadic latitude origins."""
    before = _error(line, low, high)
    for step in (256, 16, 4, 1, 0.25):
        y = round(line.y / step) * step
        if y == line.y:
            break
        offset = (y - line.y) * line.slope
        x = _f32(line.x + offset)
        if not math.isfinite(x):
            continue
        candidate = line._replace(x=x, y=y)
        # The real lines are parallel. Add the constant intercept error to
        # both evaluations' error bounds. Leave slack for double arithmetic.
        drift = abs(math.fsum((x, -line.x, -offset)))
        if before + drift + _error(candidate, low, high) < MAX_CROSSING_SHIFT - 1e-12:
            return candidate
    return line


def _threshold(group, ops, rebase):
    def emit(line):
        if rebase and not line.y:
            return f"{_fmt(line.x)}+v*{_fmt(line.slope)}"
        return _line_expr(line)

    expression = emit(group[0])
    for op, line in zip(ops, group[1:]):
        expression = f"{op}({expression},{emit(line)})"
    return expression


def _rebased(group):
    # Min/max is non-expansive if each line is bounded on the entire
    # group's interval, including extrapolation beyond its own segment.
    return [_rebase(line, group[0].low, group[-1].high) for line in group]


def _groups(lines, up):
    # Work from south to north without reversing any line's arithmetic.
    ordered = lines if up else lines[::-1]
    group, ops = [ordered[0]], []
    for line in ordered[1:]:
        op = (_append_op(group, line, ordered[-1].high)
              if len(group) < _MAX_GROUP else None)
        if op is None:
            yield group, ops
            group, ops = [line], []
        else:
            ops.append(op)
            group.append(line)
    yield group, ops


def _process_run(lines, up, rebase=False):
    for group, ops in _groups(lines, up):
        expr = _threshold(_rebased(group) if rebase else group, ops, rebase)
        yield _Span(group[0].low, group[-1].high, up, f"u<{expr}")


def _pair_terms(spans):
    """Share a latitude gate between two crossings of opposite sign."""
    result, pending = [], defaultdict(list)
    for span in spans:
        low, high, up, test = span
        opposite = pending.get((low, high, not up))
        if opposite and low != high:
            index = opposite.pop()
            other = result[index].test
            pos, neg = (test, other) if up else (other, test)
            result[index] = _Span(low, high, True, f"({pos})-({neg})")
        else:
            pending[low, high, up].append(len(result))
            result.append(span)
    return result


def _term(span):
    start, end = (span.low, span.high) if span.up else (span.high, span.low)
    return f"((v>={_fmt(start)})-(v>={_fmt(end)}))*({span.test})"


def _bands(spans, compile_band):
    bins = defaultdict(list)
    for span in spans:
        bins[math.floor(span.low / 30)].append(span)
    parts = []
    for key in sorted(bins):
        # A segment can extend into a neighboring bin. Use true extents and
        # only saved, map-wide constants so the engine can fold the condition.
        grouped = bins[key]
        low = min(t.low for t in grouped) - _LATITUDE_MARGIN
        high = max(t.high for t in grouped) + _LATITUDE_MARGIN
        body = compile_band(grouped)
        parts.append(
            f"if((fe_lat0 - fe_ymin / fe_scale >= {_fmt(_norm(low, 11))}) * "
            f"(fe_lat0 - fe_ymax / fe_scale <= {_fmt(_norm(high, 11))}), "
            f"{body}, 0)")
    return emit_earth.balanced_sum(parts)


def winding_expression(edges, *, rebase=False):
    """Compile validated edges into a signed, latitude-binned expression."""
    spans = (span for lines, up in _runs(edges) for span in _process_run(lines, up, rebase))
    return _bands(_pair_terms(spans), lambda group: emit_earth.balanced_sum(_term(t) for t in group))
