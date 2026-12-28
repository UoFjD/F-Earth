from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent/"m4"))
from check_early_exit import ROUTES, row_index, samples


class ThermalProbeTests(unittest.TestCase):
    def test_bounds_contain_warped_flanks_and_preserve_overlaps(self):
        # Place a horizontal ridge at the origin of the London test map.
        edge = dict(start=(-.45, 51.5), end=(.55, 51.5), coefficient=.095)
        rows = row_index([edge, edge])
        self.assertEqual((min(rows), max(rows)), (-4, 3))
        for intervals in rows.values():
            self.assertEqual(intervals, [-4, 11, 1, -4, 11, 2])
        self.assertEqual(row_index([]), {})

    def test_require_complete_batches_and_consistent_counts(self):
        log = '1.0 Script: THERMAL_START\n'
        for i in range(sum(map(len, ROUTES.values()))):
            log += str(i+2)+'.0 Script: THERMAL_BATCH {"hits":3,"total":163,"cooled":5}\n'
        self.assertEqual(samples(log)[0][0]["elapsed"], 1.)
        for invalid in (log.rsplit("\n", 2)[0], log.replace('"hits":3', '"hits":200'),
                        log.split("\n",1)[1], ""):
            with self.assertRaises(ValueError):
                samples(invalid)
