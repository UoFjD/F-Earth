"""Player-visible map options in the installed Atlas package."""
import configparser
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from test_atlas_profile import synthetic_canals, synthetic_layers, synthetic_model, synthetic_rivers
import package_mod
import atlas_starts


class RandomLandTest(unittest.TestCase):
    def test_land_jitter_stays_interior_and_avoids_waterways(self):
        # Two synthetic continents with a broad sea, a lake and a meridional river.
        mask = np.ones((128, 256))
        mask[:, 90:150] = -1
        mask[36:50, 24:40] = -1
        water = [{"points": [(90., -70.), (90., 90.)]}]
        windows = atlas_starts.land_windows(mask, water)
        self.assertEqual(windows, atlas_starts.land_windows(mask, water))
        self.assertGreater(len(windows), 100)
        self.assertTrue(any(x < 0 for x, y, r in windows))
        self.assertTrue(any(x > 0 for x, y, r in windows))
        for lon, lat, radius in windows:
            self.assertGreater(radius, 0)
            self.assertGreater(abs(lon - 90), radius)
            self.assertGreaterEqual(lat - radius, -60)
            self.assertLessEqual(lat + radius, 85)
            x0, x1 = [int((lon+offset+180)*256/360) for offset in (-radius, radius)]
            y0, y1 = [int((90-lat-offset)*128/180) for offset in (radius, -radius)]
            self.assertTrue((mask[y0:y1+1, x0:x1+1] > 0).all())


class StartCatalogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as dst:
            package_mod.package_atlas_model(synthetic_model(), synthetic_rivers(), synthetic_canals(),
                                            synthetic_layers(), out_dir=dst)
            with ZipFile(next(Path(dst).glob("*.zip"))) as z:
                cls.files = {p.split("/", 1)[1]: z.read(p) for p in z.namelist()}

    def test_release_is_controlled_by_the_map(self):
        self.assertNotIn("settings.lua", self.files.keys())
        self.assertIn("prototypes/start_menu.lua", self.files.keys())
        self.assertIn("prototypes/generated/starts.lua", self.files.keys())
        for path, data in self.files.items():
            if path.endswith(".lua"):
                self.assertNotIn(b"settings.startup", data, path)

    def test_all_choices_have_names_in_both_languages(self):
        for lang in ("zh-CN", "en"):
            cfg = configparser.ConfigParser(interpolation=None, strict=True)
            text = self.files[f"locale/{lang}/f-earth.cfg"].decode()
            cfg.read_string(text)
            self.assertNotIn(chr(183), text)
            self.assertNotIn("mod-setting-name", cfg)
            self.assertIn("noise-property", cfg)
            self.assertNotIn("fe_01_layout", cfg["noise-property"])
            self.assertEqual(len(cfg["noise-property"]), 13)
            options = cfg["noise-expression"]
            self.assertEqual(len([k for k in options if k.startswith("fe_start_")]), 107)
            self.assertEqual(len([k for k in options if k.startswith("fe_random_")]), 11)
            self.assertNotEqual(options["fe_global_land"], options["fe_global_random"])
            self.assertTrue(options["fe_start_tasmania"])
            scales = [32, 45, 64, 91, 128, 181, 256]
            self.assertEqual(
                [key for key in options if key.startswith("fe_scale_")],
                [f"fe_scale_{scale}" for scale in scales])
            for scale in scales:
                self.assertIn(str(scale), options[f"fe_scale_{scale}"])
            self.assertNotIn("fe_scale_450", options)
            self.assertNotIn("fe_scale_5500", options)
            self.assertNotIn("[tooltip=", text)
            self.assertNotIn("[img=info]", text)
            guidance = {
                "en": ("choose a starting region", "location in that row"),
                "zh-CN": ("先选出生区域", "再到对应行选地点"),
            }[lang]
            for preset in ("f-earth-pacific", "f-earth-atlantic"):
                description = cfg["map-gen-preset-description"][preset]
                self.assertIn(r"\n", description)
                for phrase in guidance:
                    self.assertIn(phrase, description)
            expected_names = {
                "en": {
                    "default": "Default (Switch to F-Earth to generate Earth)",
                    "f-earth-pacific": "F-Earth (Pacific centered)",
                    "f-earth-atlantic": "F-Earth (Atlantic centered)",
                },
                "zh-CN": {
                    "default": "默认预设(切换为F-Earth以生成地球)",
                    "f-earth-pacific": "F-Earth(太平洋中心)",
                    "f-earth-atlantic": "F-Earth(大西洋中心)",
                },
            }[lang]
            self.assertEqual(dict(cfg["map-gen-preset-name"]), expected_names)
            if lang == "zh-CN":
                for name in ("大阪", "温哥华", "东色雷斯", "伊斯坦布尔", "巴拿马地峡", "巴拿马西部", "斐济"):
                    self.assertIn(name, options.values())

    def test_catalog_has_unique_locations_and_unequal_region_sizes(self):
        path = ROOT / "atlas" / "starts.json"
        self.assertTrue(path.exists(), "missing joint coordinate and translation source")
        regions = json.loads(path.read_text())["regions"]
        self.assertEqual([len(r["sites"]) for r in regions], [10, 11, 9, 7, 10, 9, 10, 10, 9, 11, 11])
        sites = [s for r in regions for s in r["sites"]]
        self.assertEqual(len({s["id"] for s in sites}), 107)
        self.assertEqual(len({(s["lon"], s["lat"]) for s in sites}), 107)
        self.assertEqual((sites[0]["id"], sites[0]["lon"], sites[0]["lat"]), ("tasmania", 147.33, -42.88))

    def test_catalog_has_expected_scales_and_default(self):
        data = json.loads((ROOT / "atlas" / "starts.json").read_text())
        self.assertEqual(data["scales"], [32, 45, 64, 91, 128, 181, 256])
        self.assertEqual(data["default_scale"], 128)

    def test_emit_exports_default_scale_for_lua(self):
        data = atlas_starts.catalog(ROOT / "atlas" / "starts.json")
        lua = atlas_starts.emit(data, [])
        self.assertIn("  default_scale = 128,", lua)
        self.assertIn("  scales = {32, 45, 64, 91, 128, 181, 256},", lua)

    def test_well_masks_prefer_land_pads_and_handle_fallback(self):
        # An isolated 5x5 land ring around candidate 0 (12,-4) at scale 1.
        field = np.zeros((180, 360), dtype=np.int8)
        field[84:89, 190:195] = 1
        catalog = {"scales": [1], "regions": [{"id": "a", "sites": [
            {"id": "center", "lon": 0, "lat": 0}]}]}
        masks = atlas_starts.well_masks(field, catalog, [(0, 0, 0.0), (0, 0, 1.0)])
        self.assertEqual(masks, {"sites": [[1]], "land": [[1], [0]]})
        river = [{"points": [(10, 1), (15, 6)]}]
        self.assertEqual(
            atlas_starts.well_masks(field, catalog, [(0, 0, 0.0)], river)["sites"],
            [[0]])
        water = atlas_starts.well_masks(-np.ones((180, 360), dtype=np.int8),
                                        catalog, [(0, 0, 0.0)])
        self.assertEqual(water, {"sites": [[0]], "land": [[0]]})
        land = atlas_starts.well_masks(
            np.ones((180, 360), dtype=np.int8), catalog, [(0, 0, 0.0)])
        self.assertEqual(land, {"sites": [[255]], "land": [[255]]})
        data = {"default_scale": 1, "scales": [1], "regions": [
            {"id": "a", "sites": [{"id": "center", "lon": 0, "lat": 0}]}]}
        lua = atlas_starts.emit(data, [(0, 0, 0.0)],
                                {"sites": [[1]], "land": [[2]]})
        self.assertIn("  well = {", lua)
        self.assertIn("    tiles = {{12,-4},{8,-10},{0,-14},{-6,-13},"
                      "{-10,9},{-4,13},{5,12},{11,6}},", lua)
        self.assertIn("      {1},", lua)
        self.assertIn("      {2},", lua)

    def test_reject_invalid_default_scale(self):
        source = json.loads((ROOT / "atlas" / "starts.json").read_text())
        cases = (
            ("missing", lambda data: data.pop("default_scale")),
            ("outside scale choices", lambda data: data.__setitem__("default_scale", 450)),
            ("float", lambda data: data.__setitem__("default_scale", 128.0)),
            ("boolean", lambda data: data.__setitem__("default_scale", True)),
        )
        for label, mutate in cases:
            with self.subTest(label):
                data = json.loads(json.dumps(source))
                mutate(data)
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / "starts.json"
                    path.write_text(json.dumps(data))
                    with self.assertRaisesRegex(ValueError, "default scale"):
                        atlas_starts.catalog(path)

    def test_reject_invalid_scale_choices(self):
        source = json.loads((ROOT / "atlas" / "starts.json").read_text())
        cases = (
            ("unsorted", [32, 45, 64, 91, 181, 128, 256]),
            ("duplicate", [32, 32, 64, 91, 128, 181, 256]),
            ("out of range", [32, 45, 64, 91, 128, 181, 5501]),
        )
        for label, scales in cases:
            with self.subTest(label):
                data = json.loads(json.dumps(source))
                data["scales"] = scales
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / "starts.json"
                    path.write_text(json.dumps(data))
                    with self.assertRaisesRegex(ValueError, "scale choices"):
                        atlas_starts.catalog(path)

    def test_reject_site_that_would_shift_the_integer_world_bounds(self):
        data = json.loads((ROOT / "atlas" / "starts.json").read_text())
        data["regions"][0]["sites"][0]["lon"] = 147.335
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "starts.json"
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "tasmania"):
                atlas_starts.catalog(path)


if __name__ == "__main__":
    unittest.main()
