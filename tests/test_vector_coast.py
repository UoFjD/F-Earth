from pathlib import Path
import sys
import unittest
from unittest import mock

import numpy as np
from shapely.geometry import LineString, Point, Polygon, box

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import emit_earth  # noqa: E402
import vector_coast  # noqa: E402


def winding_at(edges, x, y):
    total = 0.0
    for x0, y0, x1, y1 in edges:
        if y0 == y1:
            continue
        slope = (x1 - x0) / (y1 - y0)
        total += ((y >= y0) - (y >= y1)) * (
            x < x0 + (y - y0) * slope)
    return total


class VectorCoastTests(unittest.TestCase):
    def test_build_geometry_union_lakes_and_simplification_once(self):
        outer = Point(0.0, 0.0).buffer(5.0, quad_segs=16)
        lake = Point(0.0, 0.0).buffer(1.0, quad_segs=12)
        raw_vertices = len(vector_coast.sh.get_coordinates(outer))
        with mock.patch.object(
                vector_coast.sh, "simplify",
                wraps=vector_coast.sh.simplify) as simplify_mock:
            unsimplified = vector_coast.build_geometry(
                [outer], [lake], tolerance=0.0)
        simplify_mock.assert_not_called()
        self.assertTrue(unsimplified.is_valid)
        self.assertEqual(
            len(vector_coast.sh.get_coordinates(unsimplified)),
            len(vector_coast.sh.get_coordinates(
                vector_coast.sh.difference(
                    vector_coast.sh.union_all([outer]),
                    vector_coast.sh.union_all([lake])))))
        with mock.patch.object(
                vector_coast.sh, "simplify",
                wraps=vector_coast.sh.simplify) as simplify_mock:
            simplified = vector_coast.build_geometry(
                [outer], [lake], tolerance=0.25)
        simplify_mock.assert_called_once()
        self.assertEqual(simplify_mock.call_args.kwargs.get(
            "preserve_topology"), True)
        self.assertEqual(simplify_mock.call_args.args[1], 0.25)
        self.assertTrue(simplified.is_valid)
        self.assertLess(
            len(vector_coast.sh.get_coordinates(simplified)), raw_vertices)
        edges = vector_coast.winding_edges(simplified)
        self.assertGreater(winding_at(edges, 4.0, 0.0), 0.0)
        self.assertEqual(winding_at(edges, 0.0, 0.0), 0.0)

    def test_orientation_reversed_shared_edges_and_competing_land(self):
        ccw = Polygon([(0, 0), (2, 0), (2, 2), (0, 2)])
        cw = Polygon([(0, 0), (0, 2), (2, 2), (2, 0)])
        ccw_edges = vector_coast.winding_edges(
            vector_coast.build_geometry([ccw], [], tolerance=0.0))
        cw_edges = vector_coast.winding_edges(
            vector_coast.build_geometry([cw], [], tolerance=0.0))
        self.assertEqual(ccw_edges, cw_edges)
        self.assertEqual(len(ccw_edges), 2)
        self.assertEqual(winding_at(ccw_edges, 1.0, 1.0), 1.0)
        self.assertEqual(winding_at(cw_edges, -1.0, 1.0), 0.0)

        shared = vector_coast.build_geometry(
            [box(0, 0, 1, 1), box(1, 0, 2, 1)], [], tolerance=0.0)
        self.assertTrue(shared.is_valid)
        shared_edges = vector_coast.winding_edges(shared)
        self.assertEqual(len(shared_edges), 2)
        for x in (0.5, 1.0, 1.5):
            self.assertEqual(winding_at(shared_edges, x, 0.5), 1.0)

        overlap = vector_coast.build_geometry(
            [box(0, 0, 2, 2), box(1, 1, 3, 3)], [], tolerance=0.0)
        self.assertTrue(overlap.is_valid)
        overlap_edges = vector_coast.winding_edges(overlap)
        self.assertEqual(winding_at(overlap_edges, 1.5, 1.5), 1.0)
        self.assertEqual(winding_at(overlap_edges, 2.5, 2.5), 1.0)
        self.assertEqual(winding_at(overlap_edges, -1.0, 0.0), 0.0)

    def test_lakes_nested_islands_and_signed_containment(self):
        lake_ring = Polygon(
            [(2, 2), (8, 2), (8, 8), (2, 8)],
            [[(4, 4), (4, 6), (6, 6), (6, 4)]])
        geometry = vector_coast.build_geometry(
            [box(0, 0, 10, 10), box(4, 4, 6, 6)],
            [lake_ring], tolerance=0.0)
        self.assertTrue(geometry.is_valid)
        edges = vector_coast.winding_edges(geometry)
        self.assertEqual(winding_at(edges, 1.0, 1.0), 1.0)
        self.assertEqual(winding_at(edges, 3.0, 3.0), 0.0)
        self.assertEqual(winding_at(edges, 5.0, 5.0), 1.0)
        self.assertEqual(winding_at(edges, -1.0, 5.0), 0.0)
        # A hole's directed ring contributes negative winding.
        oriented = vector_coast.sh.orient_polygons(geometry)
        polygons = list(oriented.geoms) if hasattr(oriented, "geoms") \
            else [oriented]
        with_hole = max(polygons, key=lambda item: item.area)
        hole_coords = list(with_hole.interiors[0].coords)
        signed = sum(
            hole_coords[i][0] * hole_coords[i + 1][1]
            - hole_coords[i + 1][0] * hole_coords[i][1]
            for i in range(len(hole_coords) - 1))
        self.assertLess(signed, 0.0)

    def test_seam_splits_half_open_vertices_and_narrow_strait(self):
        seam_geometry = vector_coast.build_geometry(
            [Polygon([(178, 0), (180, 0), (180, 10), (178, 10)]),
             Polygon([(-180, 0), (-178, 0), (-178, 10), (-180, 10)])],
            [], tolerance=0.0)
        self.assertTrue(seam_geometry.is_valid)
        self.assertEqual(len(list(seam_geometry.geoms)), 2)
        seam_edges = vector_coast.winding_edges(seam_geometry)
        for x0, _, x1, _ in seam_edges:
            self.assertFalse(x0 < 0.0 < x1 or x1 < 0.0 < x0)
            self.assertLessEqual(abs(x1 - x0), 2.0)
        self.assertGreater(winding_at(seam_edges, 179.0, 5.0), 0.0)
        self.assertGreater(winding_at(seam_edges, -179.0, 5.0), 0.0)
        self.assertEqual(winding_at(seam_edges, 0.0, 5.0), 0.0)

        rectangle = vector_coast.build_geometry(
            [box(0, 0, 2, 2)], [], tolerance=0.0)
        rect_edges = vector_coast.winding_edges(rectangle)
        self.assertEqual(winding_at(rect_edges, 1.0, 0.0), 1.0)
        self.assertEqual(winding_at(rect_edges, 1.0, 2.0), 0.0)
        self.assertEqual(winding_at(rect_edges, 1.0, 1.0), 1.0)

        strait = vector_coast.build_geometry(
            [box(-10, -5, -5e-7, 5), box(5e-7, -5, 10, 5)],
            [], tolerance=0.0)
        self.assertTrue(strait.is_valid)
        self.assertEqual(len(list(strait.geoms)), 2)
        strait_edges = vector_coast.winding_edges(strait)
        self.assertEqual(winding_at(strait_edges, 0.0, 0.0), 0.0)
        self.assertGreater(winding_at(strait_edges, -1.0, 0.0), 0.0)
        self.assertGreater(winding_at(strait_edges, 1.0, 0.0), 0.0)

    def test_winding_expression_exact_summands_and_empty(self):
        self.assertEqual(vector_coast.winding_expression([]), "0")
        positive = (
            "(((fe_lat >= 0.00000000000) - "
            "(fe_lat >= 1.00000000000)) * "
            "(fe_lon < (0.00000000000) + "
            "(fe_lat - (0.00000000000)) * (2.000000000000)))")
        self.assertEqual(
            vector_coast.winding_expression([(0.0, 0.0, 2.0, 1.0)]),
            positive)
        negative = (
            "(((fe_lat >= (-2.00000000000)) - "
            "(fe_lat >= 1.00000000000)) * "
            "(fe_lon < (-1.00000000000) + "
            "(fe_lat - (-2.00000000000)) * (1.333333333333)))")
        self.assertEqual(
            vector_coast.winding_expression([(-1.0, -2.0, 3.0, 1.0)]),
            negative)
        combined = vector_coast.winding_expression([
            (0.0, 0.0, 2.0, 1.0), (-1.0, -2.0, 3.0, 1.0)])
        self.assertEqual(
            combined, emit_earth.balanced_sum([positive, negative]))
        vertical = vector_coast.winding_expression([(1.0, 0.0, 1.0, 2.0)])
        self.assertIn("(fe_lon < (1.00000000000)", vertical)
        self.assertIn("(0.000000000000)", vertical)

    def test_malformed_inputs_and_empty_geometry(self):
        empty = vector_coast.build_geometry([], [])
        self.assertTrue(empty.is_empty)
        self.assertEqual(vector_coast.winding_edges(empty), [])
        self.assertEqual(vector_coast.winding_expression([]), "0")

        invalid_polygon = Polygon([(0, 0), (1, 1), (1, 0), (0, 1)])
        for land, lakes, tolerance in (
            (None, [], 0.11),
            ("bad", [], 0.11),
            ([Point(0, 0)], [], 0.11),
            ([LineString([(0, 0), (1, 1)])], [], 0.11),
            ([invalid_polygon], [], 0.11),
            ([box(181, 0, 182, 1)], [], 0.11),
            ([box(0, 91, 1, 92)], [], 0.11),
            ([box(0, 0, 1, 1)], None, 0.11),
            ([], [Point(0, 0)], 0.11),
            ([box(0, 0, 1, 1)], [], -0.1),
            ([box(0, 0, 1, 1)], [], float("nan")),
            ([box(0, 0, 1, 1)], [], float("inf")),
            ([box(0, 0, 1, 1)], [], True),
            ([box(0, 0, 1, 1)], [], "0.1"),
            ([box(0, 0, 1, 1)], [], 361.0),
        ):
            with self.subTest(land=land, tolerance=tolerance):
                with self.assertRaises(ValueError):
                    vector_coast.build_geometry(
                        land, lakes, tolerance=tolerance)

        for geometry in (None, "bad", Point(0, 0), LineString([(0, 0), (1, 1)]),
                         invalid_polygon, box(181, 0, 182, 1)):
            with self.subTest(geometry=geometry):
                with self.assertRaises(ValueError):
                    vector_coast.winding_edges(geometry)

        for bad_edges in (
            None, "bad", 3, [()], [(0.0, 0.0, 1.0)],
            [("a", 0.0, 1.0, 1.0)], [(True, 0.0, 1.0, 1.0)],
            [(0.0, float("nan"), 1.0, 1.0)],
            [(0.0, 0.0, float("inf"), 1.0)],
            [(0.0, 0.0, 181.0, 1.0)],
            [(0.0, 0.0, 1.0, 91.0)],
            [(0.0, 0.0, 1.0, 0.0)],
            [(0.0, 0.0, 0.0, 0.0)],
            [(0.0, 0.0, 1.0, 1e-320)],
        ):
            with self.subTest(edges=bad_edges):
                with self.assertRaises(ValueError):
                    vector_coast.winding_expression(bad_edges)


if __name__ == "__main__":
    unittest.main()
