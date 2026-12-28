"""Compile native winding using signed intervals at shared endpoint latitudes.

The reference in fast_winding remains available for exact comparisons. This
variant permits a change only inside a very small box around a rounded vertex.
"""
from collections import defaultdict
import math
from typing import NamedTuple

import fast_winding as fw

VERTEX_RADIUS = 2.0 ** -16
# All sampled Earth latitudes plus the maximum coordinate warp.
LATITUDE_LIMIT = 91.0


class _Arm(NamedTuple):
    low: float
    high: float
    up: bool
    start_x: float
    lines: list
    ops: list
    expression: str

    def bounds(self, lo, hi):
        """Enclose the emitted binary32 threshold over an inclusive interval."""
        for i, line in enumerate(self.lines):
            a, b = fw._bounds(line, lo)
            c, d = fw._bounds(line, hi)
            left, right = min(a, c), max(b, d)
            if i == 0:
                lower, upper = left, right
            else:
                op = min if self.ops[i-1] == "min" else max
                lower, upper = op(lower, left), op(upper, right)
        return lower, upper


def _arm(group, ops, up):
    lines = fw._rebased(group)
    return _Arm(group[0].low, group[-1].high, up, group[0 if up else -1].x,
                lines, ops, fw._threshold(lines, ops, True))


def _ordered(left, right, low, high, x, y):
    """Prove left <= right, or contain the disagreement in the vertex box.

    A reversed ordering can change only points right <= u < left. If the
    enclosure cannot certify either condition we keep an explicit y test.
    """
    stack = [(low, high)]
    budget = 130
    while stack:
        lo, hi = stack.pop()
        xmax = left.bounds(lo, hi)[1]
        xmin = right.bounds(lo, hi)[0]
        if not math.isfinite(xmin) or not math.isfinite(xmax):
            return False
        if xmax <= xmin:
            continue
        if (lo >= y - VERTEX_RADIUS and hi <= y + VERTEX_RADIUS and
                xmin >= x - VERTEX_RADIUS and xmax <= x + VERTEX_RADIUS):
            continue
        if lo >= hi or not budget:
            return False
        budget -= 1
        mid = fw._f32((lo + hi) * 0.5)
        if mid == hi:
            mid = fw._prev32(hi)
        stack.extend(((lo, mid), (fw._next32(mid), hi)))
    return True


def _direction(a, b, y):
    # The far-end sample picks a direction to try. Only the two interval
    # proofs can authorize eliminating the latitude test.
    increasing = sum(a.bounds(LATITUDE_LIMIT, LATITUDE_LIMIT)) > sum(
        b.bounds(LATITUDE_LIMIT, LATITUDE_LIMIT))
    left, right = (a, b) if increasing else (b, a)
    if (_ordered(left, right, -LATITUDE_LIMIT, fw._prev32(y), a.start_x, y)
            and _ordered(right, left, y, LATITUDE_LIMIT, a.start_x, y)):
        return 1 if increasing else -1
    return 0


def _signed_sum(terms):
    # Keep neighbouring terms together so their repeated comparisons have
    # short register lifetimes. Each pair stores the sign of its first term.
    while len(terms) > 1:
        combined = []
        for i in range(0, len(terms)-1, 2):
            sign, a = terms[i]
            other, b = terms[i+1]
            op = "+" if sign == other else "-"
            combined.append((sign, f"({a} {op} {b})"))
        if len(terms) % 2:
            combined.append(terms[-1])
        terms = combined
    sign, expr = terms[0]
    return expr if sign > 0 else f"-({expr})"


def _band(arms):
    # Expand each term (H(start)-H(end))*A into its two endpoints, then
    # pair opposite signs at the same latitude. A=(u<a(v)), B=(u<b(v)).
    # If a<=b below y and a>=b above, H(y)*(A-B) is A*(1-B).
    pending = defaultdict(list)
    terms = []
    for arm in arms:
        for y, positive in ((arm.low, arm.up), (arm.high, not arm.up)):
            partners = pending.get((y, not positive))
            if not partners:
                pending[y, positive].append(arm)
                continue
            other = partners.pop()
            a, b = (arm, other) if positive else (other, arm)
            sign = _direction(a, b, y)
            if sign:
                if sign < 0:
                    a, b = b, a
                terms.append((sign, f"(u<{a.expression})*(u>=({b.expression}))"))
            else:
                terms.append((1, f"(v>={fw._fmt(y)})*((u<{a.expression})-(u<{b.expression}))"))
    # Unpaired endpoints can occur on horizontal edges and between bands.
    for (y, positive), remaining in pending.items():
        for arm in remaining:
            terms.append((1 if positive else -1, f"(v>={fw._fmt(y)})*(u<{arm.expression})"))
    return _signed_sum(terms)


def winding_expression(edges):
    arms = (_arm(group, ops, up) for lines, up in fw._runs(edges)
            for group, ops in fw._groups(lines, up))
    return fw._bands(arms, _band)
