"""Checks for the two ways an engine comparison can silently lose coverage."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "m2"))
import bench_models
import check_winding as winding


class WindingProbeTests(unittest.TestCase):
    def test_round_trip_at_the_equator_and_high_magnitudes(self):
        edges = [(0.002, -0.0005, 1.25, 1.0), (178.0, 73.25, 179.0, 75.0)]
        corners, interior = winding.samples(edges)
        self.assertEqual((len(corners), len(interior)), (36, 18))
        points = np.vstack((corners, interior))
        seen = np.zeros(len(points), dtype=int)
        for indices, encoded, scale in winding.batches(points):
            seen[indices] += 1
            decoded = np.trunc(encoded * 256) / 256 / scale
            np.testing.assert_array_equal(decoded, points[indices])
        np.testing.assert_array_equal(seen, np.ones(len(points)))

    def test_probes_reject_rounding_and_count_signed_differences(self):
        edges = [(10.0, 50.0, 11.0, 51.0)]
        args = (None, None, winding.vector_coast.winding_expression(edges), "x", edges)

        def fake(_game, _package, _ref, _candidate, encoded, scale):
            values = np.arange(len(encoded)) % 2
            rows = np.column_stack((encoded / scale, values, values))
            rows[1, 3] = 2  # Still land, but the winding number changed.
            return rows

        with patch.object(winding, "probe", side_effect=fake):
            report = winding.compare(*args)
            self.assertEqual(report["mismatches"], 1)
            self.assertEqual(report["first"]["counts"], [1.0, 2.0])
        with patch.object(winding, "probe", return_value=np.zeros((27, 4))):
            with self.assertRaisesRegex(ValueError, "coordinates"):
                winding.compare(*args)

    def test_compiler_report_cannot_be_partial_or_ambiguous(self):
        lines = [f"{name} noise program processed 91 expressions (36 unique) "
                 "and has 35 operations and 8 registers; estimated complexity: 52."
                 for name in ("Tile", "Cliff", "Entity")]
        self.assertEqual(bench_models.programs("\n".join(lines))["Tile"]["operations"], 35)
        for bad in (lines[:-1], lines + lines[:1], ["no log"]):
            with self.assertRaises(ValueError):
                bench_models.programs("\n".join(bad))


if __name__ == "__main__":
    unittest.main()
