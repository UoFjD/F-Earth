import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "m2"))
import check_bounds  # noqa: E402


def markers_for(case):
    expected = case["expected"]
    markers = {
        "fe_lon0": str(expected["lon0"]),
        "fe_lat0": str(expected["lat0"]),
        "fe_scale": str(expected["scale"]),
        "fe_requested_scale": str(expected["requested_scale"]),
        "fe_xmin": str(expected["xmin"]),
        "fe_xmax": str(expected["xmax"]),
        "fe_ymin": str(expected["ymin"]),
        "fe_ymax": str(expected["ymax"]),
        "fe_use_oom": str(expected["use_oom"]),
        "fe_oom_enabled": str(expected["oom_enabled"]),
        "sample_xmin": str(int(round(expected["xmin"]))),
        "sample_xmax": str(int(round(expected["xmax"]))),
        "sample_ymin": str(int(round(expected["ymin"]))),
        "sample_ymax": str(int(round(expected["ymax"]))),
        "endpoint_count": "8",
        "points": "200",
        "inside_points": "96",
        "outside_points": "104",
        "inside_errors": "0",
        "outside_errors": "0",
        "property_errors": "0",
        "entity_errors": "0",
        "unexpected_outside_entities": "0",
        "chunk_errors": "0",
        "bounds_errors": "0",
        "missing_props": "0",
        "errors": "0",
        "entity_examples": "",
        "done": "1",
    }
    return markers


class VectorBoundsTests(unittest.TestCase):
    def test_case_settings_cover_modes_and_expected_fixtures(self):
        cases = check_bounds.CASES
        by_key = {(case["case"], case["mode"]): case for case in cases}
        required = ("tas450", "tas5400", "lon450", "pearl1000",
                    "newyork", "clamp", "sym5500")
        self.assertEqual(len(by_key), len(required) * 2)
        for name in required:
            for mode in check_bounds.BOUNDARY_MODES:
                case = by_key[(name, mode)]
                self.assertEqual(
                    case["overrides"]["f-earth-boundary-tile"], mode)
                self.assertTrue(
                    set(case["overrides"]) <= check_bounds.ALLOWED_SETTING_KEYS)
                self.assertEqual(
                    case["expected"]["use_oom"],
                    1.0 if mode == "out-of-map" else 0.0)
                self.assertEqual(
                    case["expected"]["oom_enabled"],
                    case["expected"]["use_oom"])
        clamp = by_key[("clamp", "out-of-map")]
        self.assertEqual(clamp["overrides"]["f-earth-spawn-preset"], "london")
        self.assertEqual(clamp["overrides"]["f-earth-scale"], 5500.0)
        self.assertEqual(clamp["expected"]["lon0"], -0.45)
        self.assertAlmostEqual(
            clamp["expected"]["scale"], 990000.0 / 330.45)
        self.assertEqual(clamp["expected"]["xmin"], -88530.0)
        self.assertEqual(clamp["expected"]["xmax"], 990000.0)
        newyork = by_key[("newyork", "deepwater")]
        self.assertEqual(newyork["overrides"]["f-earth-cut-mode"], "custom")
        self.assertEqual(
            newyork["overrides"]["f-earth-custom-cut-lon"], 60.0)
        self.assertEqual(newyork["overrides"]["f-earth-lat-south"], -90.0)
        sym = by_key[("sym5500", "out-of-map")]
        self.assertEqual(sym["overrides"]["f-earth-cut-mode"], "auto-symmetric")
        self.assertEqual(sym["expected"]["scale"], 5500.0)
        self.assertEqual(sym["expected"]["xmin"], -990000.0)
        self.assertEqual(sym["expected"]["xmax"], 990000.0)

    def test_parse_and_validate_synthetic_probe(self):
        case = next(item for item in check_bounds.CASES
                    if item["case"] == "tas450"
                    and item["mode"] == "out-of-map")
        markers = markers_for(case)
        text = "\n".join(
            ["noise"]
            + [f"FE_BOUNDS {key}={value}"
               for key, value in markers.items()])
        parsed = check_bounds.parse_probe_output(text)
        evidence = check_bounds.validate_case(case, parsed)
        self.assertEqual(evidence["case"], "tas450")
        self.assertEqual(evidence["mode"], "out-of-map")
        self.assertEqual(evidence["observed"]["counts"]["points"], 200)
        self.assertEqual(
            evidence["observed"]["properties"]["fe_xmin"], -79799.0)
        json.dumps(evidence, sort_keys=True)

    def test_wrong_bounds_and_saved_properties_are_rejected(self):
        case = next(item for item in check_bounds.CASES
                    if item["case"] == "pearl1000"
                    and item["mode"] == "deepwater")
        markers = markers_for(case)
        bad_sample = dict(markers)
        bad_sample["sample_xmin"] = str(int(float(bad_sample["sample_xmin"])) + 1)
        with self.assertRaisesRegex(RuntimeError, "wrong bounds"):
            check_bounds.validate_case(case, bad_sample)
        bad_prop = dict(markers)
        bad_prop["fe_scale"] = "1001"
        with self.assertRaisesRegex(RuntimeError, "saved property fe_scale"):
            check_bounds.validate_case(case, bad_prop)
        bad_x = dict(markers)
        bad_x["fe_xmax"] = "1"
        with self.assertRaisesRegex(RuntimeError, "saved property fe_xmax"):
            check_bounds.validate_case(case, bad_x)

    def test_missing_and_incomplete_evidence_is_rejected(self):
        case = check_bounds.CASES[0]
        markers = markers_for(case)
        for key in ("done", "sample_ymax", "outside_errors", "errors"):
            mutated = dict(markers)
            del mutated[key]
            with self.subTest(missing=key):
                with self.assertRaisesRegex(
                        RuntimeError, "missing probe evidence"):
                    check_bounds.validate_case(case, mutated)
        incomplete = dict(markers)
        incomplete["done"] = "0"
        with self.assertRaisesRegex(RuntimeError, "incomplete probe"):
            check_bounds.validate_case(case, incomplete)
        short = dict(markers)
        short["points"] = "199"
        with self.assertRaisesRegex(RuntimeError, "expected 200 points"):
            check_bounds.validate_case(case, short)
        inconsistent = dict(markers)
        inconsistent["inside_points"] = "95"
        inconsistent["outside_points"] = "104"
        with self.assertRaisesRegex(RuntimeError, "incomplete point"):
            check_bounds.validate_case(case, inconsistent)

    def test_mode_and_outer_errors_are_rejected(self):
        case = next(item for item in check_bounds.CASES
                    if item["case"] == "lon450"
                    and item["mode"] == "out-of-map")
        markers = markers_for(case)
        for key, message in (
            ("outside_errors", "outside_errors"),
            ("inside_errors", "inside_errors"),
            ("property_errors", "property_errors"),
            ("entity_errors", "entity_errors"),
            ("unexpected_outside_entities", "unexpected_outside_entities"),
            ("chunk_errors", "chunk_errors"),
            ("missing_props", "missing_props"),
            ("errors", "errors"),
        ):
            mutated = dict(markers)
            mutated[key] = "1"
            with self.subTest(error=key):
                with self.assertRaisesRegex(RuntimeError, message):
                    check_bounds.validate_case(case, mutated)
        mode_wrong = dict(markers)
        mode_wrong["fe_use_oom"] = "0"
        mode_wrong["fe_oom_enabled"] = "0"
        with self.assertRaisesRegex(RuntimeError, "saved property fe_use_oom"):
            check_bounds.validate_case(case, mode_wrong)
        oom_wrong = dict(markers)
        oom_wrong["fe_oom_enabled"] = "0"
        with self.assertRaisesRegex(
                RuntimeError, "saved property fe_oom_enabled"):
            check_bounds.validate_case(case, oom_wrong)

    def test_run_suite_wiring_and_cli_output(self):
        case = check_bounds.CASES[0]
        markers = markers_for(case)
        seen = []

        def fake_prepare(root, name, game, zip_path, overrides, probe):
            directory = Path(root) / name
            directory.mkdir(parents=True)
            self.assertEqual(Path(probe), check_bounds.BOUNDS_PROBE_LUA)
            self.assertEqual(overrides["f-earth-boundary-tile"],
                             case["mode"])
            return directory, directory / "config.ini", directory / "mods"

        def fake_run(game, config, mods, arguments, label, timeout=600):
            seen.append((list(arguments), label))
            if arguments[0] == "--create":
                save = Path(arguments[1])
                self.assertEqual(arguments[2:], ["--map-gen-seed", "42"])
                save.write_bytes(b"synthetic save")
                return ""
            self.assertEqual(arguments[0], "--benchmark")
            self.assertEqual(arguments[2:], ["--benchmark-ticks", "15"])
            return "\n".join(
                f"FE_BOUNDS {key}={value}"
                for key, value in markers.items())

        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            game = root / "game"
            (game / "bin" / "x64").mkdir(parents=True)
            (game / "bin" / "x64" / "factorio").write_bytes(b"stub")
            zip_path = root / "f-earth_0.2.1.zip"
            zip_path.write_bytes(b"vector zip bytes")
            with mock.patch.object(
                    check_bounds, "prepare_case", side_effect=fake_prepare), \
                    mock.patch.object(
                        check_bounds, "run_factorio", side_effect=fake_run), \
                    mock.patch.object(
                        check_bounds, "_engine_version", return_value="2.1.24"):
                report = check_bounds.run_suite(
                    game, zip_path, cases=[case])
            self.assertEqual(report["engine_version"], "2.1.24")
            self.assertEqual(
                report["sha256"],
                check_bounds._sha256_file(zip_path))
            key = f"{case['case']}:{case['mode']}"
            self.assertIn(key, report["cases"])
            self.assertEqual(report["cases"][key]["case"], case["case"])
            self.assertEqual(len(seen), 2)
            output = root / "bounds.json"
            with mock.patch.object(
                    check_bounds, "run_suite", return_value=report):
                status = check_bounds.main([
                    "--game", str(game), "--zip", str(zip_path),
                    "--output", str(output),
                ])
            self.assertEqual(status, 0)
            self.assertEqual(json.loads(output.read_text()), report)
            stderr = io.StringIO()
            with mock.patch.object(
                    check_bounds, "run_suite",
                    side_effect=RuntimeError("synthetic failure")), \
                    contextlib.redirect_stderr(stderr):
                status = check_bounds.main([
                    "--game", str(game), "--zip", str(zip_path),
                    "--output", str(output),
                ])
            self.assertEqual(status, 1)
            self.assertIn("synthetic failure", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
