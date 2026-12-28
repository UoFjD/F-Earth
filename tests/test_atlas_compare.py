"""Keep reloads, warmups and optional mod state visible in comparisons."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "m4"))
import compare_maps as bench
from check_shores import compare_masks


def trial(duration=4, count=1851):
    marks = ["  10.000 Script: GEO_START"]
    for i in range(1, 9):
        marks.append(f"  {10 + i*duration/8:.3f} Script: GEO_BATCH {i}")
    marks.append(f"  15.100 Script: GEO_COUNT {count}")
    marks.append('  15.101 Script: MAPCHECK {"fe":"0.4.2","base":"2.1.24","seed":42,"scale":270}')
    return "\n".join(marks) + "\n"


class ComparisonTests(unittest.TestCase):
    def test_changed_coast_is_separate_from_inland_pools_and_islands(self):
        original = np.zeros((40, 40), dtype=bool)
        original[:, :20] = True
        self.assertEqual(compare_masks(original, original)["changed"], 0)
        changed = original.copy()
        changed[20, 20] = True
        fringe = compare_masks(original, changed)
        self.assertEqual((fringe["changed"], fringe["away_from_coast"]), (1, 0))
        self.assertEqual(fringe["connectivity"], [])
        changed[10, 10] = False
        changed[30, 30] = True
        inland = compare_masks(original, changed)
        self.assertEqual(inland["away_from_coast"], 2)
        self.assertIn("islands", inland["connectivity"])
        with self.assertRaises(ValueError):
            compare_masks(original, original[:-1])

    def test_terra_manifest_uses_unversioned_directory(self):
        with tempfile.TemporaryDirectory() as work:
            package = Path(work) / "terra-nauvis_1.3.0.zip"
            with ZipFile(package, "w") as archive:
                archive.writestr("terra-nauvis/info.json", json.dumps(
                    dict(name="terra-nauvis", version="1.3.0")))
            self.assertEqual(bench.identity(package), ("terra-nauvis", "1.3.0"))

    def test_rates_use_generated_counts_and_only_marked_intervals(self):
        log = trial(8) + trial(4) + trial(2, 1852)
        meta, samples = bench.measurements(log, 3)
        self.assertEqual(meta["seed"], 42)
        self.assertEqual([s["chunks_s"] for s in samples], [231.375, 462.75, 926.0])
        self.assertEqual(samples[1]["batch_s"], [0.5] * 8)

    def test_partial_or_mixed_runs_fail(self):
        for log in (trial(), trial()+trial(count=647), trial()+trial().replace("42,", "43,"),
                    trial()+trial().replace("BATCH 1", "BATCH 2")):
            with self.assertRaises(ValueError):
                bench.measurements(log, 2)

    def test_reported_mod_set_must_match_host_request(self):
        meta, _ = bench.measurements(trial(), 1)
        bench.validate(meta, "fe", "0.4.2", False, 42)
        for args in (("fe", "0.4.1", False, 42), ("fe", "0.4.2", True, 42),
                     ("terra", "1.3.0", False, 42), ("fe", "0.4.2", False, 43)):
            with self.assertRaises(ValueError):
                bench.validate(meta, *args)
