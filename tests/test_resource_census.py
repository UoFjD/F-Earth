import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent / "m4"))
import resource_census as census


class ResourceCensusTests(unittest.TestCase):
    def test_half_open_bounds_and_complete_partition(self):
        for scale, expected in [(30, (-5320, -3837, 5481, 514)),
                                (450, (-79799, -57546, 82202, 7704))]:
            self.assertEqual(census.bounds(scale), expected)
            windows = census.partition(expected)
            a, b, c, d = expected
            self.assertEqual(sum((x2-x1)*(y2-y1) for x1,y1,x2,y2 in windows),
                             (c-a)*(d-b))
            for x, y in ((a,b), (c-1,d-1), (0,0), (-480,480)):
                self.assertEqual(sum(i<=x<k and j<=y<l for i,j,k,l in windows), 1)

    def test_sampling_keeps_small_edge_windows_and_known_probabilities(self):
        frame = census.partition(census.bounds(450))
        sample = census.sample(frame)
        self.assertEqual(sample, census.sample(frame))
        self.assertEqual(len({tuple(w) for w, _, _ in sample}), len(sample))
        self.assertAlmostEqual(sum(weight for _, _, weight in sample), len(frame))
        self.assertTrue(all(weight > 1 for _, _, weight in sample))
        full = census.partition(census.bounds(30))
        self.assertTrue(all(weight == 1 for _, _, weight in census.sample(full, full=True)))
