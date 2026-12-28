from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "m4"))
from check_waterways import canal_check, ford_check
from check_links import observations


class AtlasProbeTests(unittest.TestCase):
    def test_two_seas_and_a_partial_cut(self):
        dry = np.ones((70, 100), dtype=np.uint8)
        dry[:, 40:60] = 0
        wet = dry.copy()
        wet[31:38] = 1
        report = canal_check(dry, wet)
        self.assertTrue(report["open_water"] and report["restored_land"])
        self.assertEqual(report["square_clearance"], 7)
        wet[31:38, 52] = 0
        self.assertFalse(canal_check(dry, wet)["open_water"])
        self.assertFalse(canal_check(dry, dry)["restored_land"])

    def test_ford_requires_a_contiguous_route(self):
        off = np.zeros((40, 60), dtype=np.uint8)
        off[:, 25:32] = 1
        on = off.copy()
        on[10:14, 25:32] = 5
        on[10:14, 28] = 3  # foot traffic only
        result = ford_check(off, (on, {}), np.zeros_like(on))
        self.assertEqual((result["crossings"], result["foot"], result["car"]), (1, 1, 0))
        on[10:14, 28] = 1
        result = ford_check(off, (on, {}), np.zeros_like(on))
        self.assertEqual((result["crossings"], result["foot"], result["car"]), (0, 0, 0))

    def test_find_a_repaired_bend_and_outlet_without_name_matching(self):
        def line(*points):
            return {"points": list(points)}

        raw = [line((0, 0), (1, .12), (2, 0)), line((1, .121), (1, .8))]
        simplified = [line((0, 0), (2, 0)), raw[1]]
        final = [line((0, 0), (1, .12), (2, 0), (2.1, -.1)), raw[1]]
        targets = observations(raw, simplified, final)
        self.assertEqual(sorted(k.split("-")[0] for k in targets), ["join", "mouth"])
        self.assertEqual(observations(raw, raw, raw), {})
