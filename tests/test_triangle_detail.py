import math
from pathlib import Path
import sys
import unittest
from unittest import mock

import shapely as sh
from shapely.geometry import MultiPolygon, Polygon, box

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import vector_coast  # noqa: E402
import vector_model  # noqa: E402


def bump_source(dx=0.0, dy=0.0, scale=1.0):
    points = [(0, 0), (0.5, -0.14), (1, 0), (0.5, 1)]
    return Polygon([
        (dx + scale * x, dy + scale * y) for x, y in points])


def positive_pair():
    source = bump_source()
    old = sh.simplify(source, 0.15, preserve_topology=True)
    assert len(old.exterior.coords) == 4
    tolerance = min(0.15, 0.14 * math.sqrt(source.area))
    candidate = source.simplify(tolerance, preserve_topology=True)
    return source, old, candidate


class TriangleDetailTests(unittest.TestCase):
    def test_positive_refinement_preserves_part_order_and_topology(self):
        source, old, candidate = positive_pair()
        self.assertGreater(len(candidate.exterior.coords), 4)
        far = box(10, 0, 11, 1)
        geometry, replaced, added = vector_model._refine_triangles(
            MultiPolygon([source, far]), MultiPolygon([old, far]))
        self.assertEqual((replaced, added), (1, 2))
        self.assertTrue(sh.is_valid(geometry))
        parts = list(sh.get_parts(geometry))
        self.assertEqual(len(parts), 2)
        self.assertTrue(parts[0].equals(candidate))
        self.assertTrue(parts[1].equals(far))
        self.assertLess(
            source.symmetric_difference(parts[0]).area,
            source.symmetric_difference(old).area)
        self.assertEqual(
            len(vector_coast.winding_edges(geometry))
            - len(vector_coast.winding_edges(MultiPolygon([old, far]))),
            added)

    def test_budget_limits_refinement_and_zero_keeps_old(self):
        source, old, candidate = positive_pair()
        for budget, expected_replaced in ((0, 0), (1, 0), (2, 1)):
            with self.subTest(budget=budget):
                geometry, replaced, added = \
                    vector_model._refine_triangles(
                        source, old, max_extra=budget)
                self.assertEqual(replaced, expected_replaced)
                self.assertEqual(added, 2 if expected_replaced else 0)
                if expected_replaced:
                    self.assertTrue(geometry.equals(candidate))
                else:
                    self.assertIs(geometry, old)

        second_source = bump_source(dx=10)
        second_old = sh.simplify(
            second_source, 0.15, preserve_topology=True)
        source_pair = MultiPolygon([source, second_source])
        old_pair = MultiPolygon([old, second_old])
        geometry, replaced, added = vector_model._refine_triangles(
            source_pair, old_pair, max_extra=2)
        self.assertEqual((replaced, added), (1, 2))
        parts = list(sh.get_parts(geometry))
        self.assertTrue(parts[0].equals(candidate))
        self.assertTrue(parts[1].equals(second_old))

        for bad_budget in (-1, 1.5, True):
            with self.subTest(bad_budget=bad_budget):
                with self.assertRaises(ValueError):
                    vector_model._refine_triangles(
                        source, old, max_extra=bad_budget)

    def test_holes_seam_tiny_and_shape_skips(self):
        source, old, _candidate = positive_pair()
        hole = [(0.35, 0.2), (0.65, 0.2), (0.5, 0.4)]
        cases = [
            ("source_hole", Polygon(
                [(0, 0), (1, 0), (1, 1), (0, 1)], [hole]),
             Polygon([(0, 0), (1, 0), (0.5, 1)])),
            ("old_hole", source, Polygon(
                [(0, 0), (1, 0), (0.5, 1)], [hole])),
            ("seam_positive", bump_source(dx=179), sh.simplify(
                bump_source(dx=179), 0.15, preserve_topology=True)),
            ("seam_negative", bump_source(dx=-180), sh.simplify(
                bump_source(dx=-180), 0.15, preserve_topology=True)),
            ("tiny", bump_source(scale=0.2), sh.simplify(
                bump_source(scale=0.2), 0.15, preserve_topology=True)),
            ("not_triangle", source, box(0, 0, 1, 1)),
        ]
        for name, case_source, case_old in cases:
            with self.subTest(case=name):
                geometry, replaced, added = \
                    vector_model._refine_triangles(case_source, case_old)
                self.assertEqual((replaced, added), (0, 0))
                self.assertTrue(geometry.equals(case_old))

    def test_collisions_with_old_parts_and_prior_replacements(self):
        source, old, _candidate = positive_pair()
        blocker = box(0.4, -0.13, 0.6, -0.02)
        far = box(10, 0, 11, 1)
        geometry, replaced, added = vector_model._refine_triangles(
            MultiPolygon([source, far]), MultiPolygon([old, blocker]))
        self.assertEqual((replaced, added), (0, 0))
        self.assertTrue(geometry.equals(MultiPolygon([old, blocker])))

        second_source = Polygon([
            (0, -0.2), (0.5, -0.06), (1, -0.2), (0.5, -1.2)])
        second_old = sh.simplify(
            second_source, 0.15, preserve_topology=True)
        geometry, replaced, added = vector_model._refine_triangles(
            MultiPolygon([source, second_source]),
            MultiPolygon([old, second_old]), max_extra=100)
        # The first accepted bump overlaps the second candidate, so only the
        # first replacement survives even though both are individually valid.
        self.assertEqual((replaced, added), (1, 2))
        parts = list(sh.get_parts(geometry))
        self.assertTrue(parts[1].equals(second_old))

    def test_mismatched_part_counts_raise(self):
        source, old, _candidate = positive_pair()
        with self.assertRaises(ValueError):
            vector_model._refine_triangles(
                MultiPolygon([source, box(10, 0, 11, 1)]), old)

    def test_playable_model_refine_flag_and_detail_fields(self):
        source, old, candidate = positive_pair()
        restore_calls = []
        refine_calls = []

        def fake_restore(simplified, reference, **kwargs):
            restore_calls.append((simplified, kwargs))
            return simplified, {
                "eligible_pairs": 0, "accepted_pairs": 0,
                "added_edges": 0, "rejections": {}}

        def fake_finalize(original, final, edges):
            return {"vector_edges": edges, "count": len(edges)}

        with mock.patch.object(
                vector_model, "_load_parts", return_value=([], [])), \
                mock.patch.object(
                    vector_model.vector_coast, "build_geometry",
                    return_value=Polygon()), \
                mock.patch.object(
                    vector_model, "_drop_small_islands",
                    return_value=(source, 0)), \
                mock.patch.object(
                    vector_model.vector_detail, "supplement_lakes",
                    return_value=(source, 0)), \
                mock.patch.object(
                    vector_model.vector_detail, "restore_banks",
                    side_effect=fake_restore), \
                mock.patch.object(
                    vector_model, "_finalize_model",
                    side_effect=fake_finalize):
            default = vector_model.build_playable_model(Path("unused"))
            refined = vector_model.build_playable_model(
                Path("unused"), refine_triangles=True)
        self.assertNotIn("refined_triangles", default["detail"])
        self.assertNotIn("triangle_added_edges", default["detail"])
        self.assertEqual(refined["detail"]["refined_triangles"], 1)
        self.assertEqual(refined["detail"]["triangle_added_edges"], 2)
        self.assertTrue(restore_calls[0][0].equals(old))
        self.assertTrue(restore_calls[1][0].equals(candidate))

    def test_build_playable_budget_reservation_and_guard(self):
        source, old, _candidate = positive_pair()
        many = [(0, 0, 1, 1)] * 19000
        seen = []
        restore_budgets = []

        def fake_refine(body, simplified, *, max_extra=800):
            seen.append(max_extra)
            return simplified, 0, 0

        def fake_restore(simplified, reference, **kwargs):
            restore_budgets.append(kwargs["max_added"])
            return simplified, {
                "eligible_pairs": 0, "accepted_pairs": 0,
                "added_edges": 0, "rejections": {}}

        with mock.patch.object(
                vector_model, "_load_parts", return_value=([], [])), \
                mock.patch.object(
                    vector_model.vector_coast, "build_geometry",
                    return_value=Polygon()), \
                mock.patch.object(
                    vector_model, "_drop_small_islands",
                    return_value=(source, 0)), \
                mock.patch.object(
                    vector_model.vector_detail, "supplement_lakes",
                    return_value=(source, 0)), \
                mock.patch.object(
                    vector_model.vector_coast, "winding_edges",
                    side_effect=[many, [(0, 0, 0, 1)]]), \
                mock.patch.object(
                    vector_model, "_refine_triangles",
                    side_effect=fake_refine) as refine_mock, \
                mock.patch.object(
                    vector_model.vector_detail, "restore_banks",
                    side_effect=fake_restore), \
                mock.patch.object(
                    vector_model, "_finalize_model",
                    return_value={"vector_edges": [], "count": 0}):
            vector_model.build_playable_model(
                Path("unused"), refine_triangles=True)
        self.assertEqual(seen, [447])
        self.assertEqual(restore_budgets, [447])
        refine_mock.assert_called_once()

        guarded = [(0, 0, 1, 1)] * 19448
        with mock.patch.object(
                vector_model, "_load_parts", return_value=([], [])), \
                mock.patch.object(
                    vector_model.vector_coast, "build_geometry",
                    return_value=Polygon()), \
                mock.patch.object(
                    vector_model, "_drop_small_islands",
                    return_value=(source, 0)), \
                mock.patch.object(
                    vector_model.vector_detail, "supplement_lakes",
                    return_value=(source, 0)), \
                mock.patch.object(
                    vector_model.vector_coast, "winding_edges",
                    return_value=guarded), \
                mock.patch.object(
                    vector_model, "_refine_triangles") as refine_guard, \
                mock.patch.object(
                    vector_model.vector_detail, "restore_banks") as restore:
            with self.assertRaises(ValueError):
                vector_model.build_playable_model(
                    Path("unused"), refine_triangles=True)
        refine_guard.assert_not_called()
        restore.assert_not_called()


if __name__ == "__main__":
    unittest.main()
