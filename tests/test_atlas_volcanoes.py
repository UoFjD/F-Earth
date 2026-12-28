"""Volcano selection uses a verified dataset and playable geography only."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import shapely as sh

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import atlas_volcanoes as vents


class VolcanoTests(unittest.TestCase):
    def test_verified_snapshot_and_geographic_budget(self):
        records = vents.read_catalog()
        self.assertEqual(len(records), 1206)
        self.assertEqual(len(set(r.number for r in records)), len(records))
        lua, summary = vents.compile_volcanoes(sh.box(-180, -90, 180, 90))
        self.assertEqual(summary["centres"], 80)
        self.assertEqual(summary["terms"], summary["centres"] + lua.count("basis_noise("))
        self.assertIn('name = "fe_volcano"', lua)
        self.assertIn("elevation > 0", lua)
        self.assertIn("fe_spawn_dist", lua)
        self.assertNotIn("fe_ridge_bank", lua)
        self.assertNotIn("fe_ore_", lua)
        with patch.object(vents, "DIGEST", "0" * 64), self.assertRaises(ValueError):
            vents.read_catalog()

    def test_water_submarine_and_undated_are_not_geothermal_sources(self):
        land = sh.box(-90, -80, 90, 80)
        data = [vents.Vent(1, 85, 0, 100, 1950), vents.Vent(2, -130, 0, 1200, 2022),
                vents.Vent(3, 1, 2, -200, 1800), vents.Vent(4, 10, 15, 800, None),
                vents.Vent(5, 2, 45, 270, 1400), vents.Vent(6, -55, -70, 1000, 2026),
                vents.Vent(7, 89.99, 10, 900, 2026)]
        self.assertEqual(vents.select(data, land), [data[0]])
        with self.assertRaises(ValueError):
            vents.select(data[1:], land)

    def test_separation_is_periodic_and_does_not_depend_on_input_order(self):
        land = sh.box(-180, -90, 180, 90)
        records = [vents.Vent(1, 179.9, 10, 1200, 2018),
                   vents.Vent(2, -179.9, 10, 1200, 2015),
                   vents.Vent(3, 0, 40, 900, 1714)]
        selected = vents.select(records, land)
        self.assertEqual(selected, vents.select(records[::-1], land))
        self.assertEqual({r.number for r in selected}, {1, 3})
        self.assertIn("360 - abs", vents.emit(selected))
        self.assertNotIn("360 - abs", vents.emit([records[-1]]))
