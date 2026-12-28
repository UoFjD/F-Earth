from pathlib import Path
import sys
import unittest

import shapely as sh

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import atlas_inlets  # noqa: E402


class InletRouteTests(unittest.TestCase):
    def assert_route_valid(self, point, reference, coast, route):
        self.assertIsInstance(route, list)
        self.assertLessEqual(len(route), 16)
        self.assertTrue(route, "expected a certified route")
        for value in route:
            self.assertEqual(len(value), 2)
            self.assertTrue(all(isinstance(item, float) for item in value))
        self.assertTrue(all(route[i] != route[i - 1]
                            for i in range(1, len(route))))
        line = sh.LineString([point] + route)
        self.assertTrue(line.is_simple)
        self.assertLessEqual(line.length, 1.4 + 1e-9)
        endpoint = sh.Point(route[-1])
        self.assertFalse(reference.intersects(endpoint))
        self.assertFalse(coast.intersects(endpoint))
        self.assertGreaterEqual(endpoint.distance(reference), 0.008 - 1e-9)
        self.assertGreaterEqual(endpoint.distance(coast), 0.008 - 1e-9)
        start = sh.Point(point)
        if reference.intersects(start):
            cut = line.intersection(reference)
            self.assertIn(cut.geom_type, ("LineString", "Point"))
            self.assertLessEqual(cut.distance(start), 1e-9)
            if cut.geom_type == "LineString":
                self.assertLessEqual(cut.length, 0.008 + 1e-9)
        else:
            self.assertFalse(line.intersects(reference))
        coast_cut = line.intersection(coast)
        self.assertIn(coast_cut.geom_type, ("LineString", "Point"))
        self.assertLessEqual(coast_cut.distance(start), 1e-9)

    def test_open_ocean_clearance_determinism_and_prepared_inputs(self):
        reference = sh.box(-1, -1, 0, 1)
        coast = sh.box(-1, -1, 0.1, 1)
        point = (0.004, 0.0)
        reference_before = reference.wkb
        coast_before = coast.wkb
        route = atlas_inlets.route_inlet(point, reference, coast)
        self.assert_route_valid(point, reference, coast, route)
        self.assertGreater(route[-1][0], point[0])
        self.assertEqual(
            route, atlas_inlets.route_inlet(point, reference, coast))
        self.assertEqual(reference.wkb, reference_before)
        self.assertEqual(coast.wkb, coast_before)
        self.assertEqual(atlas_inlets.route_inlet(
            (0.2, 0.0), reference, coast), [])
        prepared_reference = sh.box(-1, -1, 0, 1)
        prepared_coast = sh.box(-1, -1, 0.1, 1)
        sh.prepare(prepared_reference)
        sh.prepare(prepared_coast)
        self.assertEqual(
            route,
            atlas_inlets.route_inlet(
                point, prepared_reference, prepared_coast))

    def test_valid_obstructed_elbow_routes_around_bend(self):
        coast = sh.box(-1, -1, 1, 0.3)
        corridor = sh.union(
            sh.box(-0.2, -0.05, 0.20, 0.05),
            sh.box(0.10, -0.05, 0.20, 0.5))
        reference = coast.difference(corridor)
        point = (0.0, 0.0)
        self.assertTrue(coast.intersects(sh.Point(point)))
        self.assertFalse(reference.intersects(sh.Point(point)))
        self.assertTrue(sh.LineString([point, (0.1029, 0.3086)]).intersects(
            reference))
        route = atlas_inlets.route_inlet(point, reference, coast)
        self.assert_route_valid(point, reference, coast, route)
        self.assertGreaterEqual(len(route), 2)
        self.assertTrue(any(item[1] <= 0.05 + 1e-9 for item in route))
        self.assertGreater(route[-1][1], 0.3)

    def test_isolated_inner_lake_and_unreachable_thin_strip(self):
        reference = sh.box(-1, -1, 1, 1).difference(
            sh.box(-0.1, -0.1, 0.1, 0.1))
        coast = sh.box(-1, -1, 1, 1)
        self.assertEqual(
            atlas_inlets.route_inlet((0.0, 0.0), reference, coast), [])

        # A thin land barrier lies between grid columns, so grid samples alone
        # would miss it; certified straight segments must still reject.
        reference = sh.box(0.05, -1, 0.0505, 1)
        coast = sh.box(-1, -1, 0.04, 1)
        self.assertLess(0.0505 - 0.05, atlas_inlets.STEP)
        self.assertEqual(
            atlas_inlets.route_inlet((0.0, 0.0), reference, coast), [])
        possible = sh.Point(0.07, 0.0)
        self.assertGreaterEqual(possible.distance(reference), 0.008)
        self.assertGreaterEqual(possible.distance(coast), 0.008)

    def test_tiny_original_land_exit_and_deep_rejection(self):
        reference = sh.box(-1, -1, 0.02, 1)
        coast = sh.box(-1, -1, 0.05, 1)
        point = (0.015, 0.0)
        route = atlas_inlets.route_inlet(point, reference, coast)
        self.assert_route_valid(point, reference, coast, route)
        self.assertTrue(sh.LineString([point] + route).intersects(reference))
        self.assertEqual(
            atlas_inlets.route_inlet((0.0, 0.0), reference, coast), [])
        # The tiny initial exit is the only allowed original-land crossing.
        blocked = reference.union(sh.box(0.04, -1, 0.0405, 1))
        self.assertEqual(
            atlas_inlets.route_inlet(point, blocked, coast), [])

    def test_dateline_and_invalid_inputs_fail_closed(self):
        reference = sh.box(179.5, -1, 180, 1)
        coast = sh.box(179.8, -1, 180, 1)
        self.assertEqual(
            atlas_inlets.route_inlet((179.9, 0.0), reference, coast), [])
        self.assertEqual(
            atlas_inlets.route_inlet((float("nan"), 0.0), reference, coast),
            [])
        self.assertEqual(
            atlas_inlets.route_inlet((0.0, 0.0), reference, coast), [])
        self.assertEqual(
            atlas_inlets.route_inlet((181.0, 0.0), reference, coast), [])


if __name__ == "__main__":
    unittest.main()
