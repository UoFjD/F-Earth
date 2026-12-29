import json
import sys
import tempfile
from pathlib import Path
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "m4"))
from resource_totals import COLUMNS, estimates, summarize
from resource_census import bounds, partition, sample


class TotalsTests(unittest.TestCase):
    def test_compare_same_earth_with_and_without_deposits(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            plan = sample(partition(bounds(32)), full=True)
            for key, quantity in (("land", 80), ("capped", 60), ("ordinary", 40), ("final", 79)):
                rows = [dict(dict.fromkeys(COLUMNS, quantity), land=400, tiles=500, box=box,
                             weight=weight, group=group) for box, group, weight in plan]
                record = dict(rows=rows, mode="atlas" if key == "final" else key,
                              scale=32, seed=3436522328, base="2.1.25",
                              zip_sha256="fixture", bounds=bounds(32))
                path = folder / f"32-{key}.json"
                path.write_text(json.dumps(record))
            totals = summarize(folder, 32, full=True)["relative_to_capped"]["iron-ore"]
            self.assertEqual(totals["ordinary"], [0.66667, 0])
            self.assertEqual(totals["geographic"], [0.65, 0])
            self.assertEqual(totals["combined"], [1.31667, 0])
            for change in (dict(seed=1), dict(zip_sha256="other"), dict(base="2.1.24")):
                path.write_text(json.dumps(record | change))
                with self.assertRaisesRegex(ValueError, "Unpaired"):
                    summarize(folder, 32, full=True)

    def test_paired_ratio_and_sampling_error(self):
        groups = np.array([0, 0, 1, 1])
        weights = np.array([2, 2, 3, 3])
        x = np.array([1, 3, 5, 5])
        # Four blocks in stratum 0, two observed, sample variance 2.
        self.assertEqual(estimates(groups, weights, x), (38, 8**.5))
        self.assertEqual(estimates(groups, weights, x, 2*x), (.5, 0))
        self.assertEqual(estimates(groups, np.ones(4), x), (14, 0))
