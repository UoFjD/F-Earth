"""Compile directed shoreline crossings into native, spatially addressed columns."""
from collections import defaultdict
from dataclasses import dataclass
from math import ceil, floor

import numpy as np
import shapely as sh

from emit_earth import balanced_sum
from fast_winding import _fmt

# A word has two 10-bit coordinates and a "join to previous vertex" flag.
# Leave three bits of binary32 significand for the engine's cone arithmetic.
WIDTH = 1
SLOTS = 17
SIDE = 1024
LAST = SIDE - 1
JOIN = SIDE * SIDE


@dataclass(frozen=True)
class CellProgram:
    fields: dict[str, str]
    winding: str
    stats: dict
    columns: dict[str, str] | None = None


def _split(coords):
    """Insert grid crossings before rounding. Shared cell sides then agree."""
    vertices = []
    for (x, y), (u, v) in zip(coords, coords[1:]):
        events = [(0, x, y)]
        for i in range(floor(min(x, u)/WIDTH)+1, ceil(max(x, u)/WIDTH)):
            t = (i*WIDTH-x)/(u-x)
            events.append((t, i*WIDTH, y+(v-y)*t))
        for j in range(floor(min(y, v)/WIDTH)+1, ceil(max(y, v)/WIDTH)):
            t = (j*WIDTH-y)/(v-y)
            events.append((t, x+(u-x)*t, j*WIDTH))
        for _, a, b in sorted(events):
            if not vertices or (a, b) != vertices[-1]:
                vertices.append((a, b))
    return np.asarray(vertices)


def _prepare(geometry):
    if (not isinstance(geometry, (sh.Polygon, sh.MultiPolygon))
            or geometry.is_empty or not geometry.is_valid):
        raise ValueError("Expected nonempty valid land polygons")
    west, south, east, north = geometry.bounds
    if west < -180 or east > 180 or south < -90 or north > 90:
        raise ValueError("Expected geographic coordinates")
    parts = sh.get_parts(sh.orient_polygons(geometry))
    rings, owners = sh.get_rings(parts, return_index=True)
    arrays = [_split(list(ring.coords)) for ring in rings]
    points = np.concatenate(arrays) * (LAST / WIDTH)
    ends = np.cumsum(list(map(len, arrays)))
    starts = np.r_[0, ends[:-1]]
    following = np.arange(1, len(points)+1)
    following[ends-1] = starts

    # Protect gaps within one grid step, including the opposite segment.
    # Validate the assembled polygons afterwards to catch any remaining
    # intersections, lost holes or reversed rings.
    lines = sh.linestrings(np.stack([points, points[following]], axis=1))
    near, edge = sh.STRtree(lines).query(sh.points(points), predicate="dwithin", distance=1)
    other = (near != edge) & (near != following[edge])
    keep = np.unique(np.r_[near[other], edge[other], following[edge[other]]])
    rounded = np.rint(points)
    rounded[keep] = points[keep]
    outlines = [sh.LinearRing(rounded[i:j]) for i, j in zip(starts, ends)]
    land = sh.MultiPolygon(sh.polygons(outlines, indices=owners))
    if (not land.is_valid or len(land.geoms) != len(parts)
            or np.any(sh.is_ccw(outlines) != sh.is_ccw(rings))):
        raise ValueError("Cell quantization invalidated shoreline topology")
    return land, len(keep)


def _polygons(piece):
    if isinstance(piece, sh.Polygon):
        yield piece
    elif isinstance(piece, (sh.MultiPolygon, sh.GeometryCollection)):
        for part in piece.geoms:
            yield from _polygons(part)


def _pieces(land):
    # Grid coordinates have exact integer cell boundaries. Ignore horizontal
    # edges and the west wall, which cannot intersect a ray aimed east.
    polygons = sh.get_parts(land)
    x = np.arange(-180 // WIDTH, 180 // WIDTH)
    y = np.arange(-90 // WIDTH, 90 // WIDTH)
    xx, yy = np.meshgrid(x, y)
    x, y = xx.ravel(), yy.ravel()
    left, bottom = x*LAST, y*LAST
    boxes = sh.box(left, bottom, left+LAST, bottom+LAST)
    i, j = sh.STRtree(polygons).query(boxes, predicate="intersects")
    order = np.lexsort((j, i))
    i, j = i[order], j[order]
    pieces = sh.orient_polygons(sh.intersection(boxes[i], polygons[j]))
    result = defaultdict(list)
    for cell, piece in zip(i, pieces):
        x0, y0 = int(left[cell]), int(bottom[cell])
        pos = int(x[cell]), int(y[cell])
        for poly in _polygons(piece):
            for ring in (poly.exterior, *poly.interiors):
                coords = list(ring.coords)
                for (a, b), (c, d) in zip(coords, coords[1:]):
                    if b != d and not (a == c == x0):
                        result[pos].append((a-x0, b-y0, c-x0, d-y0))
    return result


def _pack(edges, slots):
    """Send full precision edges and dense tails to the direct evaluator."""
    remaining, direct = [], []
    for edge in edges:
        if all(0 <= x <= LAST and x == int(x) for x in edge):
            remaining.append(tuple(map(int, edge)))
        else:
            direct.append(edge)
    words = []
    while remaining:
        chain = [remaining.pop()]
        while remaining:
            for i, edge in enumerate(remaining):
                if chain[-1][2:] == edge[:2]:
                    chain.append(remaining.pop(i))
                    break
                if chain[0][:2] == edge[2:]:
                    chain.insert(0, remaining.pop(i))
                    break
            else:
                break
        if len(words)+2 > slots:
            direct.extend(chain)
            continue
        words.append(chain[0][0] + SIDE*chain[0][1])
        for edge in chain:
            if len(words) == slots:
                direct.append(edge)
            else:
                words.append(JOIN + edge[2] + SIDE*edge[3])
    return words, direct


def cell_data(geometry, *, shelf=False):
    land, protected = _prepare(geometry)
    index, direct = {}, {}
    clipped = _pieces(land)
    for pos, edges in clipped.items():
        words, tail = _pack(edges, SLOTS)
        if words:
            index[pos] = words
        if tail:
            direct[pos] = tail
    reconstructed = sh.transform(land, lambda xy: xy * (WIDTH / LAST))
    stats = dict(width_deg=WIDTH, slots=SLOTS, intervals=LAST,
                 polygons=len(land.geoms), rings=len(sh.get_rings(sh.get_parts(land))),
                 occupied=len(clipped), protected_vertices=protected,
                 clipped_edges=sum(map(len, clipped.values())),
                 indexed_words=sum(map(len, index.values())),
                 direct_edges=sum(map(len, direct.values())),
                 symmetric_difference_deg2=geometry.symmetric_difference(reconstructed).area)
    if shelf:
        import atlas_shelf
        index, hints = atlas_shelf.supplement(index, direct)
        stats["shelf_pairs"] = hints
        stats["winding_words"] = stats["indexed_words"]
        stats["indexed_words"] = sum(map(len, index.values()))
    return index, direct, stats


def _key(pos):
    x, y = pos
    return x + 180 + 360*(y+90)


def _column(items):
    """Use a balanced range tree for long runs, weighted equality for sparse cells."""
    changes = [(None, 0)]
    previous = -1
    items = sorted(items)
    for key, value in items:
        if key > previous+1 and changes[-1][1]:
            changes.append((previous+1, 0))
        if value != changes[-1][1]:
            changes.append((key, value))
        previous = key
    if changes[-1][1]:
        changes.append((previous+1, 0))

    def tree(start, stop):
        if stop == start+1:
            return str(changes[start][1])
        mid = (start+stop)//2
        return f"if(ck<{changes[mid][0]},{tree(start, mid)},{tree(mid, stop)})"

    dense = tree(0, len(changes))
    sparse = balanced_sum(f"(ck=={key})*{value}" for key, value in items)
    return sparse if len(sparse) < len(dense)*1.35 else dense


def _read(code, slot):
    # At region_size=1 the sole candidate is at integer coordinates. Query
    # its centre. At radius one, neighbours contribute zero. The engine
    # divides the quantity by approximately 1.0472. Reserve zero for blanks.
    # One world turn moves the query by (360,-1). Its x + 360*y key is
    # unchanged, but a chunk spanning the date line visits adjacent columns
    # instead of covering the entire longitude range.
    turn = "floor((fe_lon_raw-cx+180)/360)"
    return (f"floor(spot_noise{{x=cx+180+360*{turn},y=cy+90-{turn},seed0=1234,seed1={752+slot},"
            "candidate_point_count=1,region_size=1,suggested_minimum_candidate_point_spacing=1,"
            "basement_value=0,maximum_spot_basement_radius=1,density_expression=1e8,"
            f"spot_radius_expression=1,spot_quantity_expression=(1+({code}))*1.0472,"
            "spot_favorability_expression=1,hard_region_target_quantity=0}+0.5)-1")


def _direct(edges):
    terms = []
    for a, b, c, d in edges:
        slope = (c-a)/(d-b)
        # Keep the anchor on nearly horizontal lines to avoid cancellation.
        if abs(slope) < 32:
            line = f"{_fmt(a-b*slope)}+fy*{_fmt(slope)}"
        else:
            line = f"{_fmt(a)}+(fy-{_fmt(b)})*{_fmt(slope)}"
        terms.append(f"((fy>={_fmt(b)})-(fy>={_fmt(d)}))*(fx<{line})")
    return balanced_sum(terms)


def compile_cells(geometry, *, inline=False, shelf=False):
    """Build independent table prototypes, or inline the 0.4.5 reference."""
    index, direct, stats = cell_data(geometry, shelf=shelf)
    columns = None if inline else {}
    fields = {"cx": f"floor(u/{WIDTH})", "cy": f"floor(v/{WIDTH})",
              "ck": "x+360*y", "cid": "cx+180+360*(cy+90)",
              "fx": f"(u-cx*{WIDTH})*{LAST/WIDTH}", "fy": f"(v-cy*{WIDTH})*{LAST/WIDTH}"}
    terms = []
    for i in range(max(map(len, index.values()), default=0)):
        items = [(_key(pos), words[i]) for pos, words in index.items() if i < len(words) and words[i]]
        key, a, b = f"word{i}", f"qx{i}", f"qy{i}"
        if items:
            code = _column(items)
            if columns is not None:
                name = f"fe_cell_column_{i}"
                columns[name] = code
                code = name
            fields[key] = _read(code, i)
        else:
            fields[key] = "0"
        fields[a] = f"{key}-floor({key}/{SIDE})*{SIDE}"
        fields[b] = f"floor({key}/{SIDE})-({key}>={JOIN})*{SIDE}"
        if i:
            # A missing word, a chain start or a horizontal edge gives s=0.
            # Multiplying by s before the comparison keeps the east ray strict
            # for both directions and avoids division by a zero height.
            s = f"side{i}"
            fields[s] = f"({key}>={JOIN})*((fy>={y})-(fy>={b}))"
            terms.append(f"{s}*({s}*((fy-{y})*({a}-{x})-(fx-{x})*({b}-{y}))>0)")
        x, y = a, b
    for pos, edges in sorted(direct.items()):
        terms.append(f"(cid=={_key(pos)})*({_direct(edges)})")
    return CellProgram(fields, balanced_sum(terms), stats, columns)
