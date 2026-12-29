import sys
from pathlib import Path
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "m4"))
from resource_totals import estimates


class TotalsTests(unittest.TestCase):
    def test_paired_ratio_and_sampling_error(self):
        groups = np.array([0, 0, 1, 1])
        weights = np.array([2, 2, 3, 3])
        x = np.array([1, 3, 5, 5])
        # Four blocks in stratum 0, two observed, sample variance 2.
        self.assertEqual(estimates(groups, weights, x), (38, 8**.5))
        self.assertEqual(estimates(groups, weights, x, 2*x), (.5, 0))
        self.assertEqual(estimates(groups, np.ones(4), x), (14, 0))
