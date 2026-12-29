import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "m4"))
import check_starts  # noqa: E402


class StartHarnessTests(unittest.TestCase):
    def test_scale_set_and_active_choices_match_the_catalog(self):
        catalog = json.loads((ROOT / "atlas" / "starts.json").read_text())
        self.assertEqual(tuple(catalog["scales"]), check_starts.SCALES)
        self.assertEqual(check_starts.SCALES, (32, 45, 64, 91, 128, 181, 256))
        self.assertEqual(catalog["default_scale"], 128)
        self.assertEqual(check_starts.active_choices(), {
            "fe_01_layout": "fe_pacific",
            "elevation": "fe_elevation_earth",
        })
        self.assertEqual(check_starts.active_choices(
            fe_01_layout="fe_atlantic", fe_02_scale="fe_scale_181"), {
            "fe_01_layout": "fe_atlantic",
            "elevation": "fe_elevation_earth",
            "fe_02_scale": "fe_scale_181",
        })

    def test_lua_probes_cover_atlas_activation_and_regressions(self):
        world = (ROOT / "tests" / "m2" / "world.lua").read_text()
        starts = (ROOT / "tests" / "m4" / "starts.lua").read_text()
        bounds = (ROOT / "tests" / "m2" / "bounds.lua").read_text()
        for text in (world, starts, bounds):
            self.assertNotIn("fe_earth_exempt", text)
            self.assertNotIn("fe_base_elevation", text)
            self.assertNotIn("fe_base_lake_mask", text)
            self.assertIn("fe_atlas_active", text)
            self.assertIn("fe_oom_enabled", text)
            self.assertIn("fe_atlas_nauvis", text)
        for text in (world, starts):
            self.assertIn("fe_01_layout", text)
            self.assertIn("elevation", text)
            self.assertIn("fe_atlas_active", text)
            self.assertIn("fe_oom_enabled", text)
        self.assertIn('"elevation"', world)
        self.assertIn('assert(p.elevation == "fe_elevation_earth"', world)
        self.assertIn("p.starting_resources_lake_mask == nil", world)
        self.assertIn("elevation_island", world)
        self.assertIn("moisture_basic", world)
        self.assertIn("m.property_expression_names.fe_atlas_active", starts)
        self.assertIn('k == "elevation"', starts)
        self.assertIn("s.get_tile(44,12).prototype.fluid", starts)
        self.assertIn("x*x+y*y <= 32*32", starts)
        for ore in ("iron-ore", "copper-ore", "coal", "stone"):
            self.assertIn(ore, starts)
        self.assertIn("fe_atlas_active", bounds)


if __name__ == "__main__":
    unittest.main()
