from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent/"m4"))
import ablate
import check_cost
import package_mod


class AtlasCostTests(unittest.TestCase):
    def test_full_world_checks_accept_the_shipped_indexed_build(self):
        for version in package_mod.ATLAS_VERSIONS.values():
            self.assertIn(version, check_cost.FULL_ATLAS_VERSIONS)
        self.assertNotIn("0.4.0", check_cost.FULL_ATLAS_VERSIONS)

    def test_terrain_costs_do_not_leak_to_entities_with_biomes(self):
        self.assertEqual(check_cost.AFFECTS["coast"], {"Tile"})
        self.assertEqual(check_cost.AFFECTS["volcanoes"], {"Tile"})
        self.assertNotIn("snow", check_cost.AFFECTS)
        programs = check_cost.effects(biomes=True)
        self.assertEqual(programs["snow"], {"Tile"})
        self.assertEqual(programs["mountains"], {"Cliff"})
        self.assertEqual(set(ablate.EDITS), set(programs))
        self.assertIn("fe_ab_ground_heat", ablate.EDITS["snow"])
        self.assertIn("fe_earth_coarse", ablate.EDITS["coast"])

    def test_each_feature_stays_in_its_own_program(self):
        full = {key: {"operations": 100} for key in ("Tile","Entity","Cliff")}
        refs = {k: {p: {"operations": 99 if p in programs else 100} for p in full}
                for k, programs in check_cost.AFFECTS.items()}
        delta, errors = check_cost.compare(full, refs)
        self.assertFalse(errors)
        self.assertEqual(delta["resources"], {"Entity": 1, "Tile": 0, "Cliff": 0})
        refs["climate"]["Entity"]["operations"] = 100
        refs["rivers"]["Cliff"]["operations"] = 99
        self.assertEqual(len(check_cost.compare(full, refs)[1]), 2)

    def test_controls_are_in_the_disposable_probe_only(self):
        self.assertEqual(set(ablate.EDITS), set(check_cost.AFFECTS) | {"snow"})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            probe = root / "fe-probe_0.1.0"
            probe.mkdir()
            ablate.omit(root, ())
            self.assertFalse(list(probe.iterdir()))
            ablate.omit(root, {"rivers"})
            text = (probe/"data-final-fixes.lua").read_text()
            self.assertIn(ablate.EDITS["rivers"], text)
            self.assertIn(ablate.EDITS["fords"], text)
            self.assertNotIn(ablate.EDITS["climate"], text)
            with self.assertRaises(FileExistsError):
                ablate.omit(root, {"canals"})
