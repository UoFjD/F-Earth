"""Reuse packed coast vertices to colour nearby deep water on Nauvis."""
import cell_winding as cells
import emit_earth


def supplement(index, direct):
    """Store colour hints in spare slots, never setting the winding join bit.

    Every encoded chain ends in a joined vertex. Two consecutive nonzero
    unjoined words in the trailing (odd, even) pairs are unambiguous.
    """
    result = {pos: words.copy() for pos, words in index.items()}
    added = 0
    for pos, edges in direct.items():
        words = result.setdefault(pos, [])
        for x, y, u, v in sorted(edges):
            if len(words) + 2 + (len(words) % 2 == 0) > cells.SLOTS:
                break
            if x == u == cells.LAST:  # Synthetic east wall of a clipped polygon.
                continue
            a = max(1, round(x) + cells.SIDE * round(y))
            b = max(1, round(u) + cells.SIDE * round(v))
            if a == b:
                continue
            if len(words) % 2 == 0:
                words.append(0)
            words.extend([a, b])
            added += 1
    return result, added


def distance_squared(x, y, u, v):
    dx, dy = f"({u}-{x})", f"({v}-{y})"
    px, py = f"(fx-{x})", f"(fy-{y})"
    t = f"clamp(({dx}*{px}+{dy}*{py})/max(0.000001,{dx}*{dx}+{dy}*{dy}),0,1)"
    rx, ry = f"({px}-{dx}*{t})", f"({py}-{dy}*{t})"
    return f"({rx}*{rx}+{ry}*{ry})"


def shelf_expression(slots):
    terms = []
    for i in range(1, slots):
        x, y, u, v = f"qx{i-1}", f"qy{i-1}", f"qx{i}", f"qy{i}"
        ds = distance_squared(x, y, u, v)
        real = f"(word{i}>={cells.JOIN})*(({x}+{u})<{2*cells.LAST})"
        if i % 2 == 0:
            pair = "*".join(f"(word{j}>0)*(word{j}<{cells.JOIN})" for j in (i-1, i))
            real = f"({real}+{pair})"
        terms.append(f"({real}*({ds}<=limit))")
    return emit_earth.balanced_sum(terms) + ">0"


def render(template, program):
    """Limit the expression to columns actually emitted for this model."""
    slots = sum(key.startswith("word") for key in program.fields)
    if template.count("@NEAR@") != 1:
        raise ValueError("Expected one shelf distance expression")
    return template.replace("@NEAR@", shelf_expression(slots))
