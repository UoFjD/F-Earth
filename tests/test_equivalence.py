import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from zipfile import ZipFile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "m2"))
import check_equivalence as eq  # noqa: E402


def meta_for(expected, samples=4):
    return {
        "engine_version": "2.1.24", "fearth_version": "0.2.2",
        "seed": expected["seed"],
        "params": {key: expected[key] for key in eq.PARAM_KEYS},
        "samples": samples, "fields": list(eq.FIELDS),
    }


def native_meta_for(expected, version="0.4.1", samples=4):
    return {
        "engine_version": "2.1.24", "fearth_version": version,
        "native": True, "seed": expected["seed"],
        "params": {key: expected[key] for key in eq.NATIVE_PARAM_KEYS},
        "samples": samples, "fields": list(eq.FIELDS),
    }


def values_for(count=4):
    fine = np.tile([1.0, -1.0], count // 2 + 1)[:count]
    return np.column_stack([
        fine, np.arange(count) * 0.5 - 1.0, np.arange(count) * -0.25 + 2.0,
    ])


def points_for(count=4):
    return np.column_stack([
        np.arange(count, dtype=np.int64), np.zeros(count, dtype=np.int64),
    ])


class EquivalenceTests(unittest.TestCase):
    def test_scenarios_bounds_and_sample_coverage(self):
        default = eq.SCENARIOS["default_450"]["expected"]
        self.assertEqual(default["fe_scale"], 450.0)
        self.assertEqual(
            [int(default[key]) for key in
             ("fe_xmin", "fe_xmax", "fe_ymin", "fe_ymax")],
            [-79799, 82202, -57546, 7704])
        self.assertEqual(
            eq.SCENARIOS["auto_30"]["expected"]["fe_scale"], 30.0)
        self.assertEqual(
            eq.SCENARIOS["auto_5500"]["expected"]["fe_scale"], 5500.0)
        self.assertEqual(
            eq.SCENARIOS["fractional_270_5"]["expected"]["fe_scale"], 270.5)
        polar = eq.SCENARIOS["polar_full"]
        self.assertEqual(polar["overrides"]["f-earth-lat-south"], -90.0)
        self.assertEqual(polar["overrides"]["f-earth-lat-north"], 90.0)

        for name, spec in eq.SCENARIOS.items():
            with self.subTest(case=name):
                self.assertIn(spec["seed"], (42, 187452619))
                expected = spec["expected"]
                scale = expected["fe_scale"]
                points = eq.sample_points(
                    scale, expected, polar=spec.get("polar", False))
                self.assertGreaterEqual(len(points), eq.MIN_SAMPLES)
                self.assertEqual(len(np.unique(points, axis=0)), len(points))
                xmin, xmax = int(expected["fe_xmin"]), int(expected["fe_xmax"])
                ymin, ymax = int(expected["fe_ymin"]), int(expected["fe_ymax"])
                self.assertTrue(np.all((points[:, 0] >= xmin)
                                       & (points[:, 0] < xmax)))
                self.assertTrue(np.all((points[:, 1] >= ymin)
                                       & (points[:, 1] < ymax)))
                self.assertTrue(np.any(points[:, 1] == ymin))
                self.assertTrue(np.any(points[:, 1] == ymax - 1))
                seam = int(round((180.0 - eq.LON0) * scale))
                columns = np.arange(seam - 3, seam + 4)
                self.assertTrue(np.isin(columns, points[:, 0]).all())
                if spec.get("polar"):
                    lat = eq.LAT0 - points[:, 1] / scale
                    self.assertTrue(np.any((lat >= -85.1) & (lat <= -84.9)))
                    self.assertTrue(np.any((lat >= -66.1) & (lat <= -65.9)))
                    band = (lat >= -85.1) & (lat <= -65.9)
                    self.assertGreater(np.unique(points[band, 0]).size, 100)

    def test_native_scenarios_use_map_controls_and_real_bounds(self):
        expected = {
            32: (32.0, -5675, 5846, -4093, 548),
            64: (64.0, -11350, 11691, -8185, 1096),
            128: (128.0, -22699, 23382, -16369, 2192),
            256: (256.0, -45397, 46764, -32738, 4383),
        }
        self.assertEqual(set(eq.NATIVE_SCENARIOS), {
            f"tasmania_pacific_{scale}" for scale in expected})
        for scale, (actual, xmin, xmax, ymin, ymax) in expected.items():
            spec = eq.NATIVE_SCENARIOS[f"tasmania_pacific_{scale}"]
            self.assertNotIn("overrides", spec)
            self.assertEqual(spec["seed"], 42)
            self.assertEqual(spec["options"], {
                "elevation": "fe_elevation_earth",
                "fe_01_layout": "fe_pacific",
                "fe_02_scale": f"fe_scale_{scale}",
                "fe_03_region": "fe_region_oceania",
                "fe_04_oceania": "fe_start_tasmania",
            })
            fields = spec["expected"]
            self.assertEqual(fields["fe_scale"], actual)
            self.assertEqual(fields["fe_requested_scale"], float(scale))
            self.assertEqual(
                [int(fields[key]) for key in
                 ("fe_xmin", "fe_xmax", "fe_ymin", "fe_ymax")],
                [xmin, xmax, ymin, ymax])
            self.assertEqual(set(fields), {"seed", *eq.NATIVE_PARAM_KEYS})
            points = eq.sample_points(actual, fields)
            self.assertGreaterEqual(len(points), eq.MIN_SAMPLES)
            self.assertTrue(np.all((points[:, 0] >= xmin)
                                   & (points[:, 0] < xmax)))
            self.assertTrue(np.all((points[:, 1] >= ymin)
                                   & (points[:, 1] < ymax)))

    def test_native_version_tolerance_and_snapshot_validation(self):
        with tempfile.TemporaryDirectory() as work:
            for version, ok in (("0.4.1", True), ("0.4.2", True),
                                ("0.2.3", True), ("0.4.0", True),
                                ("0.3.1", True), ("0.4", False),
                                ("0.5.0", True), ("0.6.0", False), ("0.4.x", False)):
                path = Path(work) / f"f-earth_{version}.zip"
                with ZipFile(path, "w") as archive:
                    archive.writestr(f"{path.stem}/info.json", json.dumps(
                        {"name": "f-earth", "version": version}))
                if ok:
                    self.assertEqual(eq.package_version(path), version)
                    self.assertEqual(eq.is_native_atlas(version),
                                     version.startswith(("0.4.", "0.5.")))
                else:
                    with self.assertRaises(ValueError):
                        eq.package_version(path)
            game = Path(work) / "game"
            (game / "bin/x64").mkdir(parents=True)
            (game / "bin/x64/factorio").write_text("")
            legacy = Path(work) / "f-earth_0.2.3.zip"
            native = Path(work) / "f-earth_0.4.2.zip"
            with self.assertRaisesRegex(ValueError, "both be native Atlas"):
                eq.run_suite(game, legacy, native)
        spec = eq.NATIVE_SCENARIOS["tasmania_pacific_256"]
        expected = dict(spec["expected"],
                        fe_lon0=147.33000183105, fe_scale=256.0)
        points = points_for()
        values = values_for()
        meta = native_meta_for(expected, "0.4.2")
        self.assertEqual(eq.validate_snapshot(
            meta, values, expected, points, min_samples=1, native=True,
            expected_version="0.4.2"), "2.1.24")
        same = copy.deepcopy(meta)
        same["fearth_version"] = "0.4.1"
        with self.assertRaisesRegex(ValueError, "loaded package version"):
            eq.validate_snapshot(
                same, values, expected, points, min_samples=1, native=True,
                expected_version="0.4.2")
        wrong = copy.deepcopy(expected)
        wrong["fe_xmin"] -= 1
        with self.assertRaisesRegex(ValueError, "observed fe_xmin"):
            eq.validate_snapshot(
                meta, values, wrong, points, min_samples=1, native=True)
        stale = copy.deepcopy(meta)
        stale["params"]["fe_lon0"] = 0.0
        with self.assertRaisesRegex(ValueError, "observed fe_lon0"):
            eq.validate_snapshot(
                stale, values, expected, points, min_samples=1, native=True)
        mixed = copy.deepcopy(meta)
        mixed["native"] = False
        with self.assertRaisesRegex(ValueError, "probe mode"):
            eq.validate_snapshot(
                mixed, values, expected, points, min_samples=1, native=True)

    def test_native_snapshot_uses_map_gen_settings(self):
        spec = eq.NATIVE_SCENARIOS["tasmania_pacific_128"]
        expected = spec["expected"]
        meta = native_meta_for(expected)
        points = points_for()
        values = values_for()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "root"
            case = Path(work) / "case"
            mods = case / "mods"
            probe = mods / "fe-probe_0.1.0"
            probe.mkdir(parents=True)
            package = Path(work) / "f-earth_0.4.1.zip"
            with ZipFile(package, "w") as archive:
                archive.writestr("f-earth_0.4.1/info.json", json.dumps(
                    {"name": "f-earth", "version": "0.4.1"}))
            created = []
            def fake_create(*args):
                created.append(args)
                (case / "world.zip").write_bytes(b"save")
            with mock.patch.object(eq, "prepare_case",
                                   return_value=(case, Path("cfg.ini"), mods)) as prep, \
                 mock.patch.object(eq, "run_factorio",
                                   side_effect=fake_create), \
                 mock.patch.object(eq, "read_snapshot",
                                   return_value=(meta, values)):
                observed_meta, observed_values = eq.run_snapshot(
                    Path("game"), root, "case", "baseline", package, 42, {},
                    points, options=spec["options"])
            self.assertEqual(observed_meta, meta)
            np.testing.assert_array_equal(observed_values, values)
            self.assertEqual(prep.call_args.args[4], {})
            args = created[0][3]
            index = args.index("--map-gen-settings")
            settings = json.loads(Path(args[index + 1]).read_text())
            self.assertEqual(settings, {
                "property_expression_names": spec["options"]})
            self.assertFalse((mods / "mod-settings.dat").exists())

    def test_detector_rejects_empty_missing_or_ignored_settings(self):
        expected = eq.SCENARIOS["default_450"]["expected"]
        points = points_for()
        values = values_for()
        meta = meta_for(expected)
        self.assertEqual(eq.validate_snapshot(
            meta, values, expected, points, min_samples=1), "2.1.24")

        bad_meta = []
        missing = copy.deepcopy(meta)
        del missing["params"]["fe_scale"]
        bad_meta.append((missing, "missing observed parameter"))
        ignored = copy.deepcopy(meta)
        ignored["params"]["fe_scale"] = 450.0
        ignored["params"]["fe_requested_scale"] = 270.5
        ignored["params"]["fe_lon0"] = 0.0
        bad_meta.append((ignored, "observed fe_lon0"))
        seed = copy.deepcopy(meta)
        seed["seed"] = 43
        bad_meta.append((seed, "seed"))
        engine = copy.deepcopy(meta)
        engine["engine_version"] = ""
        bad_meta.append((engine, "engine version"))
        fields = copy.deepcopy(meta)
        fields["fields"] = ["fe_earth_fine"]
        bad_meta.append((fields, "fields"))
        count = copy.deepcopy(meta)
        count["samples"] = 3
        bad_meta.append((count, "sample count"))
        for bad, message in bad_meta:
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError, message):
                    eq.validate_snapshot(
                        bad, values, expected, points, min_samples=1)

        with self.assertRaises(ValueError):
            eq.validate_snapshot(
                meta, values, expected, points[:0], min_samples=0)
        with self.assertRaisesRegex(ValueError, "non-finite"):
            bad_values = values.copy()
            bad_values[0, 1] = np.nan
            eq.validate_snapshot(
                meta, bad_values, expected, points, min_samples=1)
        with self.assertRaisesRegex(ValueError, "land and water"):
            land_only = values.copy()
            land_only[:, 0] = 1.0
            eq.validate_snapshot(
                meta, land_only, expected, points, min_samples=1)

        polar = eq.SCENARIOS["polar_full"]
        polar_expected = polar["expected"]
        scale = polar_expected["fe_scale"]
        lats = [-85.0, -75.0, -66.0, -60.0]
        polar_points = np.column_stack([
            np.zeros(4, dtype=np.int64),
            np.rint((eq.LAT0 - np.asarray(lats)) * scale).astype(np.int64)])
        polar_values = values_for()
        polar_values[:, 0] = [1.0, -1.0, 1.0, -1.0]
        polar_meta = meta_for(polar_expected)
        eq.validate_snapshot(
            polar_meta, polar_values, polar_expected, polar_points,
            min_samples=1, polar=True)
        polar_values[:, 0] = [1.0, 1.0, 1.0, -1.0]
        with self.assertRaisesRegex(ValueError, "Antarctic land and water"):
            eq.validate_snapshot(
                polar_meta, polar_values, polar_expected, polar_points,
                min_samples=1, polar=True)

    def test_snapshot_reader_rejects_empty_or_incomplete_fixture(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            output = folder / "script-output"
            output.mkdir()
            (output / "meta.json").write_text(json.dumps({"seed": 42}))
            rows = [
                {field: [index, index + 0.5] for field in eq.FIELDS}
                for index in (0, 2)]
            (output / "values.txt").write_text(
                "\n".join(json.dumps(row) for row in rows))
            meta, values = eq.read_snapshot(folder, 4)
            self.assertEqual(meta, {"seed": 42})
            self.assertEqual(values.shape, (4, 3))
            self.assertEqual(values[2, 1], 2.0)
            (output / "values.txt").write_text("")
            with self.assertRaisesRegex(ValueError, "no sample rows"):
                eq.read_snapshot(folder, 4)
            (output / "values.txt").write_text(json.dumps(
                {"fe_earth_fine": [1.0, -1.0]}))
            with self.assertRaisesRegex(ValueError, "missing field"):
                eq.read_snapshot(folder, 2)

    def test_compare_values_reports_count_and_first_mismatch(self):
        points = np.array([[5, 6], [7, 8], [9, 10]], dtype=np.int64)
        baseline = np.array([
            [1.0, -10.0, 0.5],
            [-1.0, -9.0, 0.75],
            [1.0, -8.0, 1.0],
        ])
        same = eq.compare_values(points, baseline, baseline.copy())
        self.assertEqual(same, {
            "mismatches": 0, "element_mismatches": 0,
            "first_mismatch": None})
        candidate = baseline.copy()
        candidate[1, 2] = 0.8
        candidate[2, 0] = -1.0
        result = eq.compare_values(points, baseline, candidate)
        self.assertEqual(result["mismatches"], 2)
        self.assertEqual(result["element_mismatches"], 2)
        self.assertEqual(result["first_mismatch"], {
            "x": 7, "y": 8, "position": [7, 8],
            "field": "fe_earth_coarse",
            "baseline": 0.75, "candidate": 0.8})

    def test_main_writes_report_and_nonzero_exit_on_mismatch(self):
        report = {
            "engine_version": "2.1.24",
            "cases": {"case": {"mismatches": 1, "first_mismatch": {}}},
        }
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "report.json"
            args = [
                "--game", str(Path(work) / "game"),
                "--baseline", str(Path(work) / "base.zip"),
                "--candidate", str(Path(work) / "cand.zip"),
                "--output", str(out),
            ]
            with mock.patch.object(eq, "run_suite", return_value=report):
                with self.assertRaises(SystemExit) as caught:
                    eq.main(args)
            self.assertNotEqual(caught.exception.code, 0)
            self.assertEqual(json.loads(out.read_text()), report)
            report["cases"]["case"]["mismatches"] = 0
            with mock.patch.object(eq, "run_suite", return_value=report):
                self.assertEqual(eq.main(args), 0)


if __name__ == "__main__":
    unittest.main()
