import json
import math
from pathlib import Path
import sys
import unittest

from shapely.geometry import (
    GeometryCollection, LineString, MultiPolygon, Point, Polygon, box)
import shapely as sh

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import vector_coast  # noqa: E402
import vector_round  # noqa: E402


def winding_count(geometry):
    return len(vector_coast.winding_edges(geometry))


def ring_area(ring):
    coords = list(ring.coords)[:-1]
    return sum(
        coords[i][0] * coords[(i + 1) % len(coords)][1]
        - coords[(i + 1) % len(coords)][0] * coords[i][1]
        for i in range(len(coords))) / 2.0


def corner_score(points, target):
    index = points.index(target)
    a = points[(index - 1) % len(points)]
    b = target
    c = points[(index + 1) % len(points)]
    in_x, in_y = b[0] - a[0], b[1] - a[1]
    out_x, out_y = c[0] - b[0], c[1] - b[1]
    in_len = math.hypot(in_x, in_y)
    out_len = math.hypot(out_x, out_y)
    dot = (in_x * out_x + in_y * out_y) / (in_len * out_len)
    turn = math.acos(min(1.0, max(-1.0, dot)))
    d = min(0.22 * min(in_len, out_len), 0.07, 0.25 * 0.28)
    return d * math.sin(turn / 2.0)


def on_segment(point, start, end):
    px, py = point
    ax, ay = start
    bx, by = end
    cross = (px - ax) * (by - ay) - (py - ay) * (bx - ax)
    return (abs(cross) <= 1e-9
            and min(ax, bx) - 1e-9 <= px <= max(ax, bx) + 1e-9
            and min(ay, by) - 1e-9 <= py <= max(ay, by) + 1e-9)


class VectorRoundTests(unittest.TestCase):
    def test_convex_concave_chamfer_winding_and_budget(self):
        convex = [(2.0, 0.0), (4.0, 0.0), (4.0, 1.5), (3.0, 3.0),
                  (0.5, 3.0), (0.0, 1.5)]
        geom = Polygon(convex)
        out, stats = vector_round.round_corners(geom, max_extra=20)
        self.assertTrue(out.is_valid)
        self.assertEqual(out.geom_type, "Polygon")
        self.assertGreater(stats["rounded"], 0)
        self.assertGreater(stats["added_edges"], 0)
        self.assertLessEqual(stats["added_edges"], 20)
        self.assertEqual(stats["added_edges"],
                         winding_count(out) - winding_count(geom))
        self.assertEqual(len(out.exterior.coords),
                         len(geom.exterior.coords) + stats["rounded"])
        self.assertEqual(math.copysign(1.0, ring_area(out.exterior)),
                         math.copysign(1.0, ring_area(geom.exterior)))
        self.assertLess(out.area, geom.area)
        self.assertEqual(set(stats), {"rounded", "added_edges"})
        json.dumps(stats)

        concave = [(0, 0), (3, 0), (3, 3), (2, 3), (2, 1), (1, 1),
                   (1, 3), (0, 3)]
        geom_c = Polygon(concave)
        out_c, stats_c = vector_round.round_corners(geom_c, max_extra=20)
        self.assertTrue(out_c.is_valid)
        self.assertGreater(stats_c["rounded"], 0)
        self.assertLessEqual(stats_c["added_edges"], 20)
        self.assertEqual(stats_c["added_edges"],
                         winding_count(out_c) - winding_count(geom_c))
        self.assertNotIn((2.0, 1.0), list(out_c.exterior.coords)[:-1])
        self.assertEqual(math.copysign(1.0, ring_area(out_c.exterior)),
                         math.copysign(1.0, ring_area(geom_c.exterior)))

    def test_single_chamfer_uses_equal_distance_on_both_edges(self):
        points = [(0.0, 0.0), (2.0, 0.0), (2.0, 1.2), (1.0, 2.2),
                  (0.0, 1.2)]
        target = (2.0, 1.2)
        protected = [point for point in points if point != target]
        geom = Polygon(points)
        out, stats = vector_round.round_corners(
            geom, max_extra=10, protected=protected)
        self.assertEqual(stats, {"rounded": 1, "added_edges": 1})
        coords = list(out.exterior.coords)[:-1]
        added = [point for point in coords if point not in set(points)]
        self.assertEqual(len(added), 2)
        self.assertNotIn(target, coords)
        for point in added:
            self.assertTrue(on_segment(point, target, (2.0, 0.0))
                            or on_segment(point, target, (1.0, 2.2)))
        distances = sorted(math.dist(point, target) for point in added)
        self.assertAlmostEqual(distances[0], 0.07, places=12)
        self.assertAlmostEqual(distances[1], distances[0], places=12)

    def test_narrow_islands_and_hole_clearance_avoid_collision(self):
        left = [(0.0, 0.0), (1.5, 0.0), (2.0, 1.0), (1.5, 2.0), (0.0, 2.0)]
        for gap, expect_rounded in ((0.03, 0), (0.06, 1)):
            right = [(4.0, 0.0), (2.5 + gap, 0.0), (2.0 + gap, 1.0),
                     (2.5 + gap, 2.0), (4.0, 2.0)]
            geom = MultiPolygon([Polygon(left), Polygon(right)])
            left_tip = (2.0, 1.0)
            right_tip = (2.0 + gap, 1.0)
            protected = set(left + right) - {left_tip}
            out, stats = vector_round.round_corners(
                geom, max_extra=20, protected=protected)
            self.assertTrue(out.is_valid)
            self.assertEqual(out.geom_type, "MultiPolygon")
            self.assertEqual(len(out.geoms), 2)
            self.assertEqual(stats["rounded"], expect_rounded)
            if expect_rounded == 0:
                self.assertIn(left_tip, list(out.geoms[0].exterior.coords))
                self.assertIn(right_tip, list(out.geoms[1].exterior.coords))
                self.assertEqual(out.area, geom.area)
            else:
                self.assertNotIn(left_tip, list(out.geoms[0].exterior.coords))
                self.assertIn(right_tip, list(out.geoms[1].exterior.coords))
                added = [point for point in list(out.geoms[0].exterior.coords)
                         if point not in set(left)]
                self.assertEqual(len(added), 2)
                for point in added:
                    self.assertAlmostEqual(
                        math.dist(point, left_tip), 0.25 * gap, places=12)
                self.assertGreaterEqual(
                    out.geoms[0].distance(out.geoms[1]),
                    geom.geoms[0].distance(geom.geoms[1]) - 1e-12)

        outer = [(0, 0), (4, 0), (4, 3), (2, 3.1), (0, 3)]
        hole = [(0.03, 1), (0.03, 2), (0.5, 2.5), (1, 2), (1, 1)]
        rim = Polygon(outer, [hole])
        target = (0.03, 1)
        protected = set(outer + hole) - {target}
        out, stats = vector_round.round_corners(
            rim, max_extra=20, protected=protected)
        self.assertTrue(out.is_valid)
        self.assertEqual(stats, {"rounded": 0, "added_edges": 0})
        self.assertEqual(len(out.interiors), 1)
        self.assertIn(target, list(out.interiors[0].coords))
        self.assertEqual(out.area, rim.area)

    def test_multi_island_hole_topology_and_orientation(self):
        exterior = [(0, 0), (4, 0), (4, 4), (2, 4.5), (0, 4)]
        hole = [(1, 1), (3, 1), (3.5, 2), (2.5, 3), (1, 2)]
        hole_clockwise = list(reversed(hole))
        island = [(5, 0), (7, 0), (7, 3), (6, 3.5), (5, 2.5)]
        first = Polygon(exterior, [hole_clockwise])
        second = Polygon(island)
        geom = MultiPolygon([first, second])
        out, stats = vector_round.round_corners(geom, max_extra=100)
        self.assertTrue(out.is_valid)
        self.assertEqual(out.geom_type, "MultiPolygon")
        self.assertEqual(len(out.geoms), 2)
        self.assertEqual(len(out.geoms[0].interiors), 1)
        self.assertEqual(len(out.geoms[1].interiors), 0)
        self.assertGreater(stats["rounded"], 0)
        self.assertEqual(stats["added_edges"],
                         winding_count(out) - winding_count(geom))
        self.assertGreater(len(out.geoms[0].interiors[0].coords),
                         len(first.interiors[0].coords))
        self.assertEqual(math.copysign(1.0, ring_area(out.geoms[0].exterior)),
                         math.copysign(1.0, ring_area(first.exterior)))
        self.assertEqual(
            math.copysign(1.0, ring_area(out.geoms[0].interiors[0])),
            math.copysign(1.0, ring_area(first.interiors[0])))
        self.assertEqual(math.copysign(1.0, ring_area(out.geoms[1].exterior)),
                         math.copysign(1.0, ring_area(second.exterior)))
        self.assertLess(abs(out.area - geom.area) / geom.area, 0.05)

    def test_protected_seam_and_pole_vertices_are_preserved(self):
        points = [(0.0, 0.0), (2.0, 0.0), (2.0, 1.5), (1.0, 2.5),
                  (0.0, 1.5)]
        protected = (2.0, 0.0)
        geom = Polygon(points)
        out, stats = vector_round.round_corners(
            geom, max_extra=10, protected=[protected])
        self.assertGreater(stats["rounded"], 0)
        self.assertIn(protected, list(out.exterior.coords))
        self.assertEqual(len(out.exterior.coords),
                         len(geom.exterior.coords) + stats["rounded"])

        for sign in (1.0, -1.0):
            seam_points = [
                (sign * 180.0, 10.0), (sign * 179.0, 10.0),
                (sign * 178.5, 12.0), (sign * 179.0, 14.0),
                (sign * 179.5, 15.0), (sign * 180.0, 15.0)]
            seam = Polygon(seam_points)
            seam_out, seam_stats = vector_round.round_corners(
                seam, max_extra=10)
            self.assertTrue(seam_out.is_valid)
            self.assertGreater(seam_stats["rounded"], 0)
            for point in ((sign * 180.0, 10.0), (sign * 180.0, 15.0)):
                self.assertIn(point, list(seam_out.exterior.coords))

        for sign in (1.0, -1.0):
            pole_points = [
                (0.0, sign * 90.0), (-1.0, sign * 88.0),
                (-0.5, sign * 86.0), (0.5, sign * 86.0),
                (1.0, sign * 88.0)]
            pole = Polygon(pole_points)
            pole_out, pole_stats = vector_round.round_corners(
                pole, max_extra=10)
            self.assertTrue(pole_out.is_valid)
            self.assertGreater(pole_stats["rounded"], 0)
            self.assertIn((0.0, sign * 90.0), list(pole_out.exterior.coords))

    def test_turn_thresholds_tiny_rings_and_min_distance(self):
        shallow_points = [(0, 0), (2, 0), (4, 0.9), (4, 3), (0, 3)]
        shallow = Polygon(shallow_points)
        out, stats = vector_round.round_corners(
            shallow, max_extra=20,
            protected=set(shallow_points) - {(2, 0)})
        self.assertEqual(stats, {"rounded": 0, "added_edges": 0})
        self.assertEqual(out.area, shallow.area)

        sharp_points = [(0, 0), (2, 0), (0, 0.5), (0, 2), (-1, 1)]
        sharp = Polygon(sharp_points)
        out, stats = vector_round.round_corners(
            sharp, max_extra=20,
            protected=set(sharp_points) - {(2, 0)})
        self.assertEqual(stats, {"rounded": 0, "added_edges": 0})
        self.assertEqual(out.area, sharp.area)

        square = box(0, 0, 10, 10)
        out, stats = vector_round.round_corners(square, max_extra=100)
        self.assertEqual(stats, {"rounded": 0, "added_edges": 0})
        self.assertTrue(out.equals(square))

        tiny = Polygon([(0, 0), (0.04, 0), (0.08, 0.03),
                        (0.06, 0.08), (0.01, 0.06)])
        out, stats = vector_round.round_corners(tiny, max_extra=20)
        self.assertEqual(stats, {"rounded": 0, "added_edges": 0})
        self.assertEqual(out.area, tiny.area)

    def test_score_order_delta_zero_budget_and_determinism(self):
        points = [(2.0, 0.0), (4.0, 0.0), (4.0, 1.5), (3.0, 3.0),
                  (0.5, 3.0), (0.0, 1.5)]
        geom = Polygon(points)
        protected = [point for point in points
                     if point not in ((2.0, 0.0), (3.0, 3.0))]
        self.assertGreater(corner_score(points, (3.0, 3.0)),
                           corner_score(points, (2.0, 0.0)))
        out, stats = vector_round.round_corners(
            geom, max_extra=1, protected=protected)
        self.assertEqual(stats, {"rounded": 1, "added_edges": 1})
        coords = list(out.exterior.coords)[:-1]
        self.assertIn((2.0, 0.0), coords)
        self.assertNotIn((3.0, 3.0), coords)

        wedge_points = [(0, 2), (1, 0), (2, 2), (2, 3), (0, 3)]
        wedge = Polygon(wedge_points)
        protected = set(wedge_points) - {(1, 0)}
        out, stats = vector_round.round_corners(
            wedge, max_extra=1, protected=protected)
        self.assertEqual(stats, {"rounded": 1, "added_edges": 0})
        self.assertEqual(winding_count(out), winding_count(wedge))
        self.assertTrue(out.is_valid)
        added = [point for point in list(out.exterior.coords)[:-1]
                 if point not in set(wedge_points)]
        self.assertEqual(len(added), 2)
        self.assertEqual(added[0][1], added[1][1])

        same, stats = vector_round.round_corners(geom, max_extra=0)
        self.assertIs(same, geom)
        self.assertEqual(stats, {"rounded": 0, "added_edges": 0})
        wkt = sh.to_wkt(geom)
        first = vector_round.round_corners(geom, max_extra=10)
        second = vector_round.round_corners(geom, max_extra=10)
        self.assertEqual(first[1], second[1])
        self.assertTrue(first[0].equals(second[0]))
        self.assertEqual(sh.to_wkt(geom), wkt)
        self.assertLessEqual(first[1]["added_edges"], 10)
        self.assertEqual(first[1]["added_edges"],
                         winding_count(first[0]) - winding_count(geom))

    def test_invalid_inputs_and_options_raise_value_error(self):
        valid = Polygon([(0, 0), (2, 0), (2, 1.5), (1, 2.5), (0, 1.5)])
        for bad_geometry in (
                Point(0, 0), LineString([(0, 0), (1, 1)]),
                GeometryCollection([Point(0, 0)]),
                Polygon([(0, 0), (2, 2), (0, 2), (2, 0)]),
                Polygon([(200, 0), (201, 0), (201, 1), (200, 1), (200, 0.5)]),
                Polygon([(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]),
                None):
            with self.subTest(geometry=bad_geometry):
                with self.assertRaises(ValueError):
                    vector_round.round_corners(bad_geometry)
        for bad_budget in (-1, 1.5, True, None, "3"):
            with self.subTest(budget=bad_budget):
                with self.assertRaises(ValueError):
                    vector_round.round_corners(valid, max_extra=bad_budget)
        for bad_protected in (
                None, 5, [(math.nan, 0.0)], [(0.0, math.inf)],
                [(True, 0.0)], [(0.0,)], [(0.0, 0.0, 0.0)], ["ab"]):
            with self.subTest(protected=bad_protected):
                with self.assertRaises(ValueError):
                    vector_round.round_corners(
                        valid, protected=bad_protected)


if __name__ == "__main__":
    unittest.main()
