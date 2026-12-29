"""Spatial packing must preserve directed edges, including sub-cell holes."""
from pathlib import Path
import math
import re
import sys
import unittest

import shapely as sh

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import cell_winding as cells
import emit_earth


class CellWindingTests(unittest.TestCase):
    def test_named_columns_recover_the_inline_program_without_changing_queries(self):
        # Inlining a table at the read site makes the game process the large
        # expression in the scope of the entire winding program at startup.
        land = sh.MultiPolygon([sh.box(1, 1, 3, 3), sh.box(5.5, 6, 6.5, 6.5)])
        program = cells.compile_cells(land)
        lua = emit_earth.emit_vector_lua(
            32, 16, 1, "digest", [(4, 0, 0, 1.0)], [(0, 0, 1, 1)],
            bent=True, optimized=True, rebase=True, cell_program=program)
        self.assertNotIn("ck==", lua.split("return {", 1)[1])
        self.assertTrue(program.columns)
        original = cells.compile_cells(land, inline=True)
        self.assertFalse(original.columns)
        self.assertEqual(program.winding, original.winding)
        self.assertEqual(program.stats, original.stats)
        recovered = dict(program.fields)
        for name, table in program.columns.items():
            reads = [f for f, expr in recovered.items() if f"({name})" in expr]
            self.assertEqual(len(reads), 1)
            field = reads[0]
            self.assertIn("spot_quantity_expression=", recovered[field])
            recovered[field] = recovered[field].replace(name, table)
        self.assertEqual(recovered, original.fields)

        # Each lookup must resolve to a real prototype with its own candidate
        # key, even when the main expression has a different coordinate frame.
        for name, table in program.columns.items():
            self.assertEqual(lua.count(f'name = "{name}"'), 1)
            proto = lua.split(f'name = "{name}"', 1)[1].split("  },", 1)[0]
            self.assertIn(f'expression = "{table}"', proto)
            self.assertIn('ck = "x+360*y"', proto)
            self.assertNotIn(table, lua.split("return {", 1)[1])
        self.assertEqual(len(re.findall(r"spot_noise\{", lua)), len(program.columns))

    def test_cells_join_around_a_lake_without_a_false_bank_at_the_seam(self):
        land = sh.Polygon([(-1.5, -.8), (1.5, -.8), (1.5, .8), (-1.5, .8)],
                          holes=[[(-.4, -.3), (-.4, .3), (.4, .3), (.4, -.3)]])
        index, direct, _ = cells.cell_data(land)
        for u in (-1.6, -1, -.5, -.001, 0, .001, .5, 1, 1.6):
            for v in (-.7, -.1, 0, .1, .7):
                pos = math.floor(u), math.floor(v)
                x, y = (u-pos[0])*cells.LAST, (v-pos[1])*cells.LAST
                edges = self.decode(index.get(pos, [])) + direct.get(pos, [])
                total = sum(((y >= b) - (y >= d)) * (x < a+(y-b)*(c-a)/(d-b))
                            for a, b, c, d in edges)
                self.assertEqual(total > 0, land.contains(sh.Point(u, v)), (u, v))

    def test_dense_and_sparse_tables_agree_with_blank_and_maximum_words(self):
        for row in ([(0, 1), (500, 2**21-1)], [(x, 1023) for x in range(90, 115)]):
            expr = cells._column(row).replace("if(", "choose(")
            for ck in (-1, 0, 1, 89, 90, 106, 114, 115, 499, 500, 501):
                value = eval(expr, {"__builtins__": {}},
                             {"ck": ck, "choose": lambda p, a, b: a if p else b})
                self.assertEqual(value, dict(row).get(ck, 0))

    def test_queries_stay_local_across_both_sides_of_the_dateline(self):
        address = cells._read("1", 0).split("spot_noise{", 1)[1].split(",seed0=", 1)[0]
        xexpr, yexpr = [part.split("=", 1)[1] for part in address.split(",")]
        for direction in (-1, 1):
            prior = None
            for raw in range(-370, 371):
                lon = direction*raw
                cx = (lon+180) % 360 - 180
                env = dict(cx=cx, cy=-15, fe_lon_raw=lon+.25, floor=math.floor)
                x, y = [eval(expr, {"__builtins__": {}}, env) for expr in (xexpr, yexpr)]
                self.assertEqual(x + 360*y, cells._key((cx, -15)))
                if prior:
                    self.assertEqual(x-prior[0], direction)
                    self.assertLessEqual(abs(y-prior[1]), 1)
                prior = x, y

    def test_grid_preserves_nearby_banks_and_hole_orientation(self):
        land = sh.Polygon([(-2, -2), (2, -2), (2, 2), (-2, 2)],
                          holes=[[(-1, -.0001), (1, -.0001), (1, .0001), (-1, .0001)]])
        snapped, protected = cells._prepare(land)
        self.assertTrue(snapped.is_valid)
        self.assertGreater(protected, 0)
        self.assertFalse(snapped.contains(sh.Point(0, 0)))
        self.assertTrue(snapped.contains(sh.Point(0, .5)))
        self.assertEqual(len(snapped.geoms[0].interiors), 1)

    def test_independent_chains_never_invent_a_connection(self):
        edges = [(1, 1, 3, 5), (100, 0, 100, 1023), (3, 5, 4, 6)]
        words, direct = cells._pack(edges, 32)
        self.assertFalse(direct)
        self.assertEqual(len(words), 5)
        self.assertEqual(sum(bool(w & (1 << 20)) for w in words), 3)
        self.assertCountEqual(self.decode(words), edges)
        self.assertTrue(all(0 <= w < (1 << 21) for w in words))

    def test_unpacked_tail_and_close_edges_are_not_lost(self):
        edges = [(0, 0, 3, 5), (3, 5, 3, 7), (3, 7, 1, 1),
                 (.1, .2, .3, .4), (1023, 0, 1023, 1023)]
        for slots in (1, 2, 3, 5, 28):
            words, direct = cells._pack(edges, slots)
            self.assertLessEqual(len(words), slots)
            self.assertCountEqual(self.decode(words) + direct, edges)

    @staticmethod
    def decode(words):
        previous, edges = None, []
        for word in words:
            point = (word % 1024, (word // 1024) % 1024)
            if word >= 1 << 20:
                if previous is None:
                    raise AssertionError("Missing start point")
                edges.append((*previous, *point))
            previous = point
        return edges

    def test_negative_cells_and_distant_empty_cells_are_distinct(self):
        land = sh.MultiPolygon([sh.box(-3, -3, -1, -1), sh.box(1, 1, 3, 3)])
        index, direct, stats = cells.cell_data(land)
        self.assertTrue(index)
        self.assertTrue(any(x < 0 and y < 0 for x, y in index))
        self.assertNotIn((12, 13), index)
        self.assertFalse(direct)
        self.assertEqual(stats["polygons"], 2)
        program = cells.compile_cells(land)
        self.assertEqual(stats, program.stats)
        self.assertTrue(program.winding)
        self.assertIn("spot_noise", program.fields["word0"])
        self.assertNotIn("u", program.fields)

    def test_bad_polygon_never_emits_a_partial_program(self):
        for shape in (sh.Polygon(), sh.Polygon([(0, 0), (1, 1), (0, 1), (1, 0)])):
            with self.assertRaises(ValueError):
                cells.compile_cells(shape)
