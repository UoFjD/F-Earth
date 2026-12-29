import tempfile
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "m2"))
import check_bounds  # noqa: E402
import check_world  # noqa: E402


def reload_markers(version="0.5.1", active="1", oom="1"):
    markers = {
        "loaded_version": version,
        "atlas_active": active,
        "oom_enabled": oom,
        "resources": "3",
        "old_chunks": "4",
        "new_chunks": "2",
        "adjacent_old_new_edges": "1",
    }
    markers.update({key: str(value) for key, value in check_world.NATIVE_DEFAULT.items()})
    return markers


class NativeWorldHarnessTests(unittest.TestCase):
    def test_native_preset_expectations_target_the_new_defaults(self):
        self.assertEqual(
            set(check_world.PRESETS),
            {"default", "rich-resources", "rail-world", "death-world",
             "marathon", "death-world-marathon", "island", "ribbon-world", "lakes"})
        self.assertEqual(check_world.ATLAS_PRESETS,
                         ("f-earth-pacific", "f-earth-atlantic"))
        self.assertEqual(check_world.NATIVE_DEFAULT, {
            "fe_01_layout": 0.0, "fe_scale": 128.0,
            "fe_lon0": 147.33, "fe_lat0": -42.88,
            "fe_xmin": -22699.0, "fe_xmax": 23382.0,
            "fe_ymin": -16369.0, "fe_ymax": 2192.0})
        self.assertEqual(check_world.NATIVE_ATLANTIC, dict(
            check_world.NATIVE_DEFAULT, fe_01_layout=1.0,
            fe_xmin=-41899.0, fe_xmax=4182.0))
        self.assertEqual(check_world.NATIVE_DISABLED, dict(
            check_world.NATIVE_DEFAULT, fe_01_layout=-1.0))
        for preset in check_world.PRESETS:
            self.assertEqual(check_world.expected_active(preset), 0)
            self.assertEqual(check_world.expected_native_fields(preset),
                             check_world.NATIVE_DISABLED)
        self.assertEqual(check_world.expected_elevation("island"),
                         "elevation_island")
        self.assertEqual(check_world.expected_elevation("lakes"),
                         "elevation_lakes")
        self.assertEqual(check_world.expected_elevation("ribbon-world"),
                         "elevation_lakes")
        self.assertEqual(check_world.expected_elevation("default"), "default")
        self.assertEqual(check_world.expected_active("f-earth-pacific"), 1)
        self.assertEqual(check_world.expected_active("f-earth-atlantic"), 1)
        self.assertEqual(check_world.expected_elevation("f-earth-pacific"),
                         "fe_elevation_earth")
        self.assertEqual(check_world.expected_elevation("f-earth-atlantic"),
                         "fe_elevation_earth")
        self.assertEqual(check_world.expected_native_fields("f-earth-pacific"),
                         check_world.NATIVE_DEFAULT)
        self.assertEqual(check_world.expected_native_fields("f-earth-atlantic"),
                         check_world.NATIVE_ATLANTIC)

    def test_custom_active_map_passes_both_elevation_and_layout(self):
        settings = check_world.CUSTOM_SETTINGS["property_expression_names"]
        self.assertEqual(settings["elevation"], "fe_elevation_earth")
        self.assertEqual(settings["fe_01_layout"], "fe_atlantic")
        self.assertEqual(settings["fe_02_scale"], "fe_scale_181")
        self.assertEqual(settings["fe_03_region"], "fe_region_east_asia")
        self.assertEqual(settings["fe_05_east_asia"], "fe_start_osaka")
        expected = {
            "fe_01_layout": 1.0, "fe_scale": 181.0,
            "fe_lon0": 135.58, "fe_lat0": 34.7,
            "fe_xmin": -57120.0, "fe_xmax": 8041.0,
            "fe_ymin": -9105.0, "fe_ymax": 17141.0}
        self.assertEqual(check_world.OSAKA, expected)
        self.assertLessEqual(expected["fe_xmin"], -192)
        self.assertGreaterEqual(expected["fe_xmax"], 192)
        self.assertLessEqual(expected["fe_ymin"], -192)
        self.assertGreaterEqual(expected["fe_ymax"], 192)

    def test_check_native_fields_rejects_missing_invalid_and_wrong_values(self):
        info = {key: str(value)
                for key, value in check_world.NATIVE_DEFAULT.items()}
        check_world.check_native_fields(info, check_world.NATIVE_DEFAULT, "case")
        missing = dict(info)
        del missing["fe_scale"]
        with self.assertRaisesRegex(RuntimeError, "missing world field fe_scale"):
            check_world.check_native_fields(
                missing, check_world.NATIVE_DEFAULT, "case")
        bad = dict(info, fe_xmax="not-a-number")
        with self.assertRaisesRegex(RuntimeError, "non-numeric fe_xmax"):
            check_world.check_native_fields(
                bad, check_world.NATIVE_DEFAULT, "case")
        wrong = dict(info, fe_01_layout="1")
        with self.assertRaisesRegex(RuntimeError, "incorrect fe_01_layout"):
            check_world.check_native_fields(
                wrong, check_world.NATIVE_DEFAULT, "case")

    def test_snapshot_checks_active_flags_and_consumes_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            save = Path(temp) / "earth.zip"
            save.write_bytes(b"save")
            output = Path(temp) / "script-output"
            output.mkdir()
            (output / "terrain.txt").write_text("tiles\n")
            (output / "resources.txt").write_text("ores\n")
            markers = reload_markers()
            with mock.patch.object(check_world, "run_factorio",
                                   return_value="log") as run, \
                    mock.patch.object(check_world, "parse_markers",
                                      return_value=dict(markers)):
                result = check_world.snapshot(
                    Path("game"), Path("cfg"), Path("mods"), save, None, "0.5.1")
            run.assert_called_once()
            self.assertEqual(result["resources"], 3)
            self.assertEqual(result["old_chunks"], 4)
            self.assertEqual(result["new_chunks"], 2)
            self.assertIn("terrain_sha256", result)
            self.assertIn("resources_sha256", result)
            self.assertFalse((output / "terrain.txt").exists())
            self.assertFalse((output / "resources.txt").exists())

        with self.assertRaisesRegex(RuntimeError, "Native Atlas package required"):
            check_world.snapshot(
                Path("game"), Path("cfg"), Path("mods"), Path("save.zip"),
                None, "0.2.3")

        with self.assertRaisesRegex(RuntimeError, "evaluated atlas flags"):
            with tempfile.TemporaryDirectory() as temp:
                save = Path(temp) / "earth.zip"
                save.write_bytes(b"save")
                output = Path(temp) / "script-output"
                output.mkdir()
                (output / "terrain.txt").write_text("tiles\n")
                (output / "resources.txt").write_text("ores\n")
                with mock.patch.object(check_world, "run_factorio",
                                       return_value="log"), \
                        mock.patch.object(
                            check_world, "parse_markers",
                            return_value=reload_markers("0.5.1", "0", "0")):
                    check_world.snapshot(
                        Path("game"), Path("cfg"), Path("mods"), save, None, "0.5.1")

    def test_bounds_validation_requires_active_native_flag(self):
        row = next(check_bounds.native_cases())
        markers = {
            "fe_lon0": str(row["expected"]["lon0"]),
            "fe_lat0": str(row["expected"]["lat0"]),
            "fe_scale": str(row["expected"]["scale"]),
            "fe_requested_scale": str(row["expected"]["requested_scale"]),
            "fe_xmin": str(row["expected"]["xmin"]),
            "fe_xmax": str(row["expected"]["xmax"]),
            "fe_ymin": str(row["expected"]["ymin"]),
            "fe_ymax": str(row["expected"]["ymax"]),
            "fe_oom_enabled": str(row["expected"]["oom_enabled"]),
            "fe_atlas_active": "1",
            "sample_xmin": str(int(round(row["expected"]["xmin"]))),
            "sample_xmax": str(int(round(row["expected"]["xmax"]))),
            "sample_ymin": str(int(round(row["expected"]["ymin"]))),
            "sample_ymax": str(int(round(row["expected"]["ymax"]))),
            "points": "200", "inside": "96", "outside": "104",
            "errors": "0", "error_context": "",
            "engine_version": "2.1.24", "fearth_version": "0.5.1",
            "space_age": "0", "done": "1",
        }
        check_bounds.validate_case(row, markers, expected_version="0.5.1")
        markers["fe_atlas_active"] = "0"
        with self.assertRaisesRegex(RuntimeError, "fe_atlas_active"):
            check_bounds.validate_case(row, markers, expected_version="0.5.1")


if __name__ == "__main__":
    unittest.main()
