# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Jake Mismas, Terra Nauvis v1.3.0, tools/build_waterways.py
# F-Earth, 2026-12-28: extracted the segment emitter for the global degree frame.
# Extracted from upstream commit b701cf97cd4a4ba1c851fb4c0d35bd097edf8cef. See data-src/NOTICE-atlas.md.
# F-Earth, 2026-12-28: F-Earth addition for natural rivers and ridges:
# axis_seg_call/AXIS_SEG_FN use a bounded-slope tangent/normal frame. The
# original seg_call/SEG_FN below remain unchanged and serve artificial canals.


MIN_ARGS = 64


def _np():
    import numpy as np
    return np


def f32(v):
    np = _np()
    return f"{float(np.float32(v)):.9g}"


def g9(v):
    return f"{float(v):.9g}"


def min_tree(items, k=MIN_ARGS):
    items = list(items)
    if not items:
        raise ValueError("min_tree of nothing")
    while len(items) > 1:
        items = [items[i] if len(items[i:i + k]) == 1 else "min(" + ", ".join(items[i:i + k]) + ")"
                 for i in range(0, len(items), k)]
    return items[0]


FRAMES = {"river": ("X", "Y"), "passage": ("XP", "YP")}


def seg_call(a, b, frame):
    """One segment's seg() in a frame's coordinates, or None for a zero-length segment."""
    (x0, y0), (x1, y1) = a, b
    ux, uy = x1 - x0, y1 - y0
    L2 = ux * ux + uy * uy
    if L2 < 1e-12:
        return None
    X, Y = FRAMES[frame]
    return f"seg({X}, {Y}, {g9(x0)}, {g9(y0)}, {g9(ux)}, {g9(uy)}, {f32(ux / L2)}, {f32(uy / L2)})"


def axis_seg_call(a, b, frame):
    """Bounded-slope tangent-frame squared-distance segment call."""
    (x0, y0), (x1, y1) = a, b
    dx, dy = x1 - x0, y1 - y0
    L2 = dx * dx + dy * dy
    if L2 < 1e-12:
        return None
    X, Y = FRAMES[frame]
    ax, ay = x0, y0
    if abs(dx) < abs(dy):
        X, Y = Y, X
        ax, ay = ay, ax
        dx, dy = dy, dx
    m = dy / dx
    limit = dx + dy * m
    lo = min(0.0, limit)
    hi = max(0.0, limit)
    fac = 1.0 / (1.0 + m * m)
    return (f"axis_seg({X}, {Y}, {g9(ax)}, {g9(ay)}, {g9(m)}, "
            f"{g9(lo)}, {g9(hi)}, {g9(fac)})")


def seg_calls(P, frame):
    calls = [seg_call(a, b, frame) for a, b in zip(P[:-1], P[1:])]
    return [c for c in calls if c]


SEG_FN = ('{parameters = {"px", "py", "ax", "ay", "ux", "uy", "a", "b"}, expression = "ex * ex + ey * ey",\n'
          '  local_expressions = {dx = "px - ax", dy = "py - ay", t = "clamp(dx * a + dy * b, 0, 1)",\n'
          '                       ex = "dx - t * ux", ey = "dy - t * uy"}}')

# Exact Euclidean squared distance: (along^2 + off^2) / (1 + m^2), where
# along is the clamped tangent residual and off is the normal residual.
AXIS_SEG_FN = ('{parameters = {"px", "py", "ax", "ay", "m", "lo", "hi", "fac"}, expression = "(along * along + off * off) * fac",\n'
               '  local_expressions = {dx = "px - ax", dy = "py - ay", p = "dx + m * dy", along = "p - clamp(p, lo, hi)", off = "dy - m * dx"}}')
