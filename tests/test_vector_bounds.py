import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "m2"))
import check_bounds  # noqa: E402


def markers_for(case, space_age=0):
    e = case["expected"]
    return {
        "fe_lon0": str(e["lon0"]), "fe_lat0": str(e["lat0"]),
        "fe_scale": str(e["scale"]),
        "fe_requested_scale": str(e["requested_scale"]),
        "fe_xmin": str(e["xmin"]), "fe_xmax": str(e["xmax"]),
        "fe_ymin": str(e["ymin"]), "fe_ymax": str(e["ymax"]),
        "fe_spawn_assist": str(e["spawn_assist"]),
        "fe_use_oom": str(e["use_oom"]),
        "fe_oom_enabled": str(e["oom_enabled"]),
        "sample_xmin": str(int(e["xmin"])),
        "sample_xmax": str(int(e["xmax"])),
        "sample_ymin": str(int(e["ymin"])),
        "sample_ymax": str(int(e["ymax"])),
        "points": "200", "inside": "96", "outside": "104",
        "errors": "0", "error_context": "",
        "engine_version": "2.1.24", "fearth_version": "0.2.1",
        "space_age": str(space_age), "done": "1",
    }


def native_markers_for(case, space_age=0):
    e = case["expected"]
    return {
        "fe_lon0": str(e["lon0"]), "fe_lat0": str(e["lat0"]),
        "fe_scale": str(e["scale"]),
        "fe_requested_scale": str(e["requested_scale"]),
        "fe_xmin": str(e["xmin"]), "fe_xmax": str(e["xmax"]),
        "fe_ymin": str(e["ymin"]), "fe_ymax": str(e["ymax"]),
        "fe_oom_enabled": str(e["oom_enabled"]),
        "fe_atlas_active": "1",
        "sample_xmin": str(int(round(e["xmin"]))),
        "sample_xmax": str(int(round(e["xmax"]))),
        "sample_ymin": str(int(round(e["ymin"]))),
        "sample_ymax": str(int(round(e["ymax"]))),
        "points": "200", "inside": "96", "outside": "104",
        "errors": "0", "error_context": "",
        "engine_version": "2.1.24", "fearth_version": "0.5.1",
        "space_age": str(space_age), "done": "1",
    }


def case_named(name, mode):
    return next(item for item in check_bounds.CASES
                if item["case"] == name and item["mode"] == mode)


class VectorBoundsTests(unittest.TestCase):
    def test_case_settings_and_fixtures(self):
        required = {"tas128", "tas256", "lon45", "pearl181",
                    "newyork64", "sao91", "polar-north", "polar-south"}
        pairs = {(item["case"], item["mode"]) for item in check_bounds.CASES}
        self.assertEqual(
            pairs, {(name, mode) for name in required
                    for mode in check_bounds.BOUNDARY_MODES})
        for case in check_bounds.CASES:
            self.assertLessEqual(
                set(case["overrides"]), set(check_bounds.ALLOWED_SETTING_KEYS))
            self.assertEqual(case["overrides"]["f-earth-boundary-tile"],
                             case["mode"])
            flag = 1.0 if case["mode"] == "out-of-map" else 0.0
            self.assertEqual(case["expected"]["use_oom"], flag)
            self.assertEqual(case["expected"]["oom_enabled"], flag)
            self.assertLessEqual(case["expected"]["xmin"], -192)
            self.assertGreaterEqual(case["expected"]["xmax"], 192)
            self.assertLessEqual(case["expected"]["ymin"], -192)
            self.assertGreaterEqual(case["expected"]["ymax"], 192)
        newyork = case_named("newyork64", "deepwater")
        self.assertEqual(newyork["overrides"]["f-earth-cut-mode"], "custom")
        self.assertEqual(newyork["overrides"]["f-earth-custom-cut-lon"], 60.0)
        self.assertEqual(newyork["overrides"]["f-earth-lat-south"], -90.0)
        pearl = case_named("pearl181", "out-of-map")
        self.assertEqual(pearl["overrides"]["f-earth-cut-mode"], "auto-symmetric")
        self.assertEqual(pearl["expected"]["scale"], 181.0)
        for name in ("polar-south", "polar-north"):
            case = case_named(name, "deepwater")
            self.assertIs(case["overrides"]["f-earth-spawn-assist"], True)
            self.assertEqual(case["expected"]["scale"], 38.4)
            self.assertEqual(case["expected"]["spawn_assist"], 1)
        self.assertEqual(case_named("polar-south", "deepwater")["expected"]["ymax"], 192.0)

    def test_native_cases_cover_new_scales_and_keep_clearance(self):
        rows = list(check_bounds.native_cases())
        self.assertEqual(len(rows), 15)
        self.assertEqual(
            {row["expected"]["requested_scale"] for row in rows},
            {32, 45, 64, 91, 128, 181, 256})
        self.assertEqual(
            {(row["options"]["fe_01_layout"], row["options"]["elevation"]) for row in rows},
            {("fe_pacific", "fe_elevation_earth"),
             ("fe_atlantic", "fe_elevation_earth")})
        for row in rows:
            self.assertEqual(row["expected"]["oom_enabled"], 1)
            self.assertEqual(row["options"]["fe_02_scale"],
                             f"fe_scale_{row['expected']['requested_scale']}")
            region = row["options"]["fe_03_region"].removeprefix("fe_region_")
            selector = [key for key in row["options"]
                        if key.startswith("fe_") and key[3:5].isdigit()
                        and key not in ("fe_01_layout", "fe_02_scale", "fe_03_region")]
            self.assertEqual(len(selector), 1)
            self.assertEqual(selector[0][6:], region)
            self.assertTrue(row["options"][selector[0]].startswith("fe_start_"))
            expected = row["expected"]
            self.assertLessEqual(expected["xmin"], -192)
            self.assertGreaterEqual(expected["xmax"], 192)
            self.assertLessEqual(expected["ymin"], -192)
            self.assertGreaterEqual(expected["ymax"], 192)
            markers = native_markers_for(row)
            evidence = check_bounds.validate_case(
                row, markers, expected_version="0.5.1")
            self.assertEqual(evidence["case"], row["case"])
            self.assertEqual(evidence["settings"], row["options"])

    def test_validate_accepts_and_parses_probe_markers(self):
        case = case_named("tas128", "out-of-map")
        markers = markers_for(case)
        output = "\n".join(
            ["noise", "FE_PROBE ignored=1"]
            + [f"FE_PROBE {key}={value}" for key, value in markers.items()])
        parsed = check_bounds.parse_probe_output(output)
        evidence = check_bounds.validate_case(case, parsed)
        self.assertEqual(evidence["case"], "tas128")
        self.assertEqual(evidence["mode"], "out-of-map")
        self.assertEqual(evidence["observed"]["counts"],
                         {"points": 200, "inside": 96, "outside": 104})
        self.assertEqual(evidence["observed"]["engine_version"], "2.1.24")
        self.assertFalse(evidence["observed"]["space_age"])
        json.dumps(evidence, sort_keys=True)
        space = markers_for(case, 1)
        self.assertTrue(check_bounds.validate_case(
            case, space, space_age=True)["observed"]["space_age"])

    def test_invalid_bounds_properties_splits_and_versions(self):
        case = case_named("pearl181", "deepwater")
        base = markers_for(case)
        bad = [
            ("sample_xmax", str(int(base["sample_xmax"]) + 1), "wrong bounds"),
            ("fe_scale", "1001", "saved property fe_scale"),
            ("fe_use_oom", "1", "saved property fe_use_oom"),
            ("fe_spawn_assist", "0", "saved property fe_spawn_assist"),
            ("fe_oom_enabled", "1", "saved property fe_oom_enabled"),
            ("inside", "200", "exact 96 inside"),
            ("inside", "-1", "exact 96 inside"),
            ("outside", "103", "exact 96 inside"),
            ("points", "199", "exact 96 inside"),
            ("errors", "2", "probe errors=2"),
            ("fearth_version", "0.2.0", "f-earth version"),
            ("space_age", "1", "space-age marker"),
            ("engine_version", "", "missing engine version"),
        ]
        for key, value, message in bad:
            mutated = dict(base)
            mutated[key] = value
            with self.subTest(key=key, value=value):
                with self.assertRaisesRegex(RuntimeError, message):
                    check_bounds.validate_case(case, mutated)

    def test_total_count_alone_cannot_prove_exterior_coverage(self):
        case = case_named("tas128", "out-of-map")
        for inner in (200, -1, 95):
            markers = dict(markers_for(case), inside=str(inner), outside=str(200 - inner))
            with self.assertRaisesRegex(RuntimeError, "exact 96 inside"):
                check_bounds.validate_case(case, markers)

    def test_missing_incomplete_evidence_and_space_age_marker(self):
        case = case_named("lon45", "out-of-map")
        base = markers_for(case)
        for key in ("done", "sample_ymin", "inside", "errors",
                    "error_context", "engine_version", "space_age"):
            mutated = dict(base)
            del mutated[key]
            with self.subTest(missing=key):
                with self.assertRaisesRegex(
                        RuntimeError, "missing probe evidence"):
                    check_bounds.validate_case(case, mutated)
        for key, value, message in (
            ("done", "0", "incomplete probe"),
            ("error_context", "outside_tile@1,2=land",
             "outside_tile@1,2=land"),
        ):
            mutated = dict(base)
            mutated[key] = value
            if key == "done":
                with self.assertRaisesRegex(RuntimeError, message):
                    check_bounds.validate_case(case, mutated)
            else:
                mutated["errors"] = "1"
                with self.assertRaisesRegex(RuntimeError, message):
                    check_bounds.validate_case(case, mutated)
        with self.assertRaisesRegex(RuntimeError, "missing FE_PROBE done"):
            check_bounds.parse_probe_output(
                "\n".join(f"FE_PROBE {k}={v}" for k, v in base.items()
                          if k != "done"))

    def test_archive_version_must_match_the_loaded_vector_mod(self):
        with tempfile.TemporaryDirectory() as temp:
            for version in ("0.1.0", "0.2.0", "0.2.1", "0.2.2", "0.2.3", "0.3.0", "0.3.1", "0.3.9", "0.4.0", "0.4.1", "0.4.2", "0.4.3", "0.5.0", "0.5.1"):
                path = Path(temp) / f"f-earth_{version}.zip"
                with ZipFile(path, "w") as z:
                    z.writestr(f"{path.stem}/info.json", json.dumps(
                        {"name": "f-earth", "version": version}))
                if version in ("0.1.0", "0.2.0", "0.3.0", "0.3.9"):
                    with self.assertRaises(ValueError):
                        check_bounds.vector_version(path)
                else:
                    self.assertEqual(check_bounds.vector_version(path), version)
        case = check_bounds.CASES[0]
        markers = markers_for(case)
        with self.assertRaisesRegex(RuntimeError, "f-earth version"):
            check_bounds.validate_case(case, markers, expected_version="0.2.2")
        markers["fearth_version"] = "0.2.2"
        check_bounds.validate_case(case, markers, expected_version="0.2.2")

    def test_space_age_mod_list_enablement(self):
        with tempfile.TemporaryDirectory() as work:
            mods = Path(work)
            (mods / "mod-list.json").write_text(json.dumps({"mods": [
                {"name": "base", "enabled": True},
                {"name": "space-age", "enabled": False},
            ]}), encoding="utf-8")
            check_bounds.enable_space_age(mods)
            document = json.loads((mods / "mod-list.json").read_text())
            flags = {item["name"]: item["enabled"]
                     for item in document["mods"]}
            for name in ("quality", "elevated-rails", "space-age"):
                self.assertIs(flags[name], True)
            self.assertEqual(flags["base"], True)


if __name__ == "__main__":
    unittest.main()
