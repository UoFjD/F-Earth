import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "m4"))
import check_cost as cost  # noqa: E402
import check_regions  # noqa: E402

FIELDS = ("processed", "unique", "operations", "registers",
          "estimated_complexity")


def make_zip(path, version, name="f-earth"):
    with ZipFile(path, "w") as archive:
        archive.writestr(
            f"{name}_{version}/info.json",
            json.dumps({"name": name, "version": version}, indent=2) + "\n")
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def base_programs():
    return {
        "Cliff": {"processed": 10, "unique": 8, "operations": 100,
                  "registers": 5, "estimated_complexity": 200},
        "Entity": {"processed": 20, "unique": 16, "operations": 200,
                   "registers": 7, "estimated_complexity": 400},
        "Tile": {"processed": 30, "unique": 24, "operations": 300,
                 "registers": 9, "estimated_complexity": 600},
    }


def changed(programs, program, *, amount=1, field="operations"):
    result = copy.deepcopy(programs)
    result[program][field] += amount
    return result


def valid_scenarios():
    base = base_programs()
    scenarios = {
        "coast-0.2.3": {
            "programs": changed(changed(changed(base, "Cliff", amount=1),
                                        "Entity", amount=2),
                                "Tile", amount=3),
            "base": "2.1.24",
        },
        "atlas-off": {"programs": base, "base": "2.1.24"},
        "rivers": {"programs": changed(base, "Tile", amount=5),
                   "base": "2.1.24"},
        "canals": {"programs": changed(base, "Tile", amount=7),
                   "base": "2.1.24"},
        "rivers-with-fords": {
            "programs": changed(base, "Tile", amount=11),
            "base": "2.1.24"},
        "fords": {"programs": copy.deepcopy(base), "base": "2.1.24"},
        "climate": {
            "programs": changed(changed(base, "Tile", amount=2),
                                "Entity", amount=3),
            "base": "2.1.24"},
        "mountains": {"programs": changed(base, "Cliff", amount=4),
                      "base": "2.1.24"},
        "resources": {"programs": changed(base, "Entity", amount=6),
                      "base": "2.1.24"},
        "combined-water": {"programs": changed(base, "Tile", amount=13),
                           "base": "2.1.24"},
        "all-on": {
            "programs": changed(changed(changed(base, "Cliff", amount=4),
                                        "Entity", amount=6),
                                "Tile", amount=13),
            "base": "2.1.24"},
    }
    return scenarios


def marker_log(name, version, flags, *, base="2.1.24", seed=42,
               scale="450", done=True):
    lines = [
        f"FE_COST case={name}",
        f"FE_COST version={version}",
        f"FE_COST base={base}",
        f"FE_COST seed={seed}",
        f"FE_COST scale={scale}",
    ]
    for key, value in flags.items():
        lines.append(f"FE_COST flag_{key}={value}")
    if done:
        lines.append("FE_COST done=1")
    return "\n".join(lines) + "\n"


def compiler_log(programs):
    lines = []
    for name in cost.PROGRAM_NAMES:
        row = programs[name]
        lines.append(
            f"{name} noise program processed {row['processed']} expressions "
            f"({row['unique']} unique) and has {row['operations']} operations "
            f"and {row['registers']} registers; estimated complexity: "
            f"{row['estimated_complexity']}.")
    return "\n".join(lines) + "\n"


class AtlasCostTests(unittest.TestCase):
    def test_valid_and_invalid_boundary_matrix(self):
        report = {"scenarios": valid_scenarios()}
        self.assertEqual(cost.validate_report(report), [])

        def errors_after(mutate):
            scenarios = copy.deepcopy(report["scenarios"])
            mutate(scenarios)
            result = cost.validate_report({"scenarios": scenarios})
            self.assertTrue(result, "invalid matrix accepted")
            return result

        mutate_missing_program = lambda s: s["rivers"]["programs"].pop("Cliff")
        self.assertTrue(any("Cliff" in e for e in errors_after(
            mutate_missing_program)))
        self.assertTrue(any("missing scenario resources" in e for e in
                            errors_after(lambda s: s.pop("resources"))))
        self.assertTrue(any("missing scenario coast-0.2.3" in e for e in
                            errors_after(lambda s: s.pop("coast-0.2.3"))))

        leakage = errors_after(lambda s: s["rivers"]["programs"].update(
            Entity=changed(base_programs(), "Entity", amount=2)["Entity"]))
        self.assertTrue(any("rivers" in e and "leakage" in e for e in leakage))
        zero = errors_after(lambda s: s["canals"].update(
            programs=base_programs()))
        self.assertTrue(any("canals" in e and "zero delta" in e for e in zero))
        self.assertTrue(any("canals" in e and "leakage" in e
                            for e in errors_after(
                                lambda s: s["canals"]["programs"].update(
                                    Cliff=changed(base_programs(), "Cliff",
                                                  amount=1)["Cliff"]))))
        fords = errors_after(lambda s: s["fords"]["programs"].update(
            Tile=changed(base_programs(), "Tile", amount=2)["Tile"]))
        self.assertTrue(any("fords alone is not inert" in e for e in fords))
        fords_missing = errors_after(lambda s: s["rivers-with-fords"].update(
            programs=copy.deepcopy(s["rivers"]["programs"])))
        self.assertTrue(any("fords made zero Tile delta" in e
                            for e in fords_missing))
        self.assertTrue(any("fords leaked" in e for e in errors_after(
            lambda s: s["rivers-with-fords"]["programs"].update(
                Entity=changed(base_programs(), "Entity", amount=4)["Entity"]))))
        climate_leak = errors_after(lambda s: s["climate"]["programs"].update(
            Cliff=changed(base_programs(), "Cliff", amount=1)["Cliff"]))
        self.assertTrue(any("climate" in e and "leakage" in e
                            for e in climate_leak))
        climate_zero = errors_after(lambda s: s["climate"].update(
            programs=base_programs()))
        self.assertTrue(any("climate" in e and "zero delta" in e
                            for e in climate_zero))
        self.assertTrue(any("mountains" in e and "leakage" in e
                            for e in errors_after(
                                lambda s: s["mountains"]["programs"].update(
                                    Tile=changed(base_programs(), "Tile",
                                                 amount=1)["Tile"]))))
        self.assertTrue(any("mountains" in e and "zero delta" in e
                            for e in errors_after(lambda s: s["mountains"].update(
                                programs=base_programs()))))
        self.assertTrue(any("resources" in e and "leakage" in e
                            for e in errors_after(
                                lambda s: s["resources"]["programs"].update(
                                    Cliff=changed(base_programs(), "Cliff",
                                                  amount=1)["Cliff"]))))
        self.assertTrue(any("resources" in e and "zero delta" in e
                            for e in errors_after(lambda s: s["resources"].update(
                                programs=base_programs()))))
        self.assertTrue(any("combined-water" in e and "leakage" in e
                            for e in errors_after(
                                lambda s: s["combined-water"]["programs"].update(
                                    Entity=changed(base_programs(), "Entity",
                                                   amount=1)["Entity"]))))
        self.assertTrue(any("combined-water" in e and "zero delta" in e
                            for e in errors_after(
                                lambda s: s["combined-water"].update(
                                    programs=base_programs()))))
        self.assertTrue(any("all-on" in e and "zero delta" in e
                            for e in errors_after(lambda s: s["all-on"].update(
                                programs=changed(changed(
                                    base_programs(), "Cliff", amount=1),
                                    "Tile", amount=1)))))
        self.assertTrue(any("inconsistent base versions" in e for e in
                            errors_after(lambda s: s["rivers"].update(
                                base="2.1.25"))))
        self.assertEqual(cost.validate_report({}),
                         ["missing scenarios table"])

    def test_probe_script_markers_and_program_validation(self):
        self.assertIs(cost.SWITCHES, check_regions.SWITCHES)
        flags = cost._expected_flags(("rivers", "river-fords"))
        script = cost._probe_script("rivers-with-fords", "0.3.0", flags)
        self.assertIn("script.on_init(function()", script)
        self.assertNotIn("script.on_event", script)
        self.assertNotIn("on_configuration_changed", script)
        self.assertNotIn("FE_PROBE", script)
        for needle in ('script.active_mods["f-earth"]',
                       "script.active_mods.base", "mgs.seed",
                       "props.fe_scale", "expected.flags",
                       'fe_rivers_on="1"', 'fe_canals_on="0"',
                       'fe_atlas_on="1"', "FE_COST"):
            self.assertIn(needle, script)

        log = marker_log("rivers", "0.3.0", flags)
        markers = cost._parse_markers(log)
        self.assertEqual(
            cost._verify_markers(markers, "rivers", "0.3.0", flags),
            "2.1.24")
        with self.assertRaisesRegex(RuntimeError, "did not complete"):
            cost._parse_markers(marker_log("rivers", "0.3.0", flags,
                                           done=False))
        bad_cases = (
            (marker_log("other", "0.3.0", flags), "version/case"),
            (marker_log("rivers", "0.2.3", flags), "version/case"),
            (marker_log("rivers", "0.3.0", flags, base="1.1.0"), "base"),
            (marker_log("rivers", "0.3.0", flags, seed=7), "seed"),
            (marker_log("rivers", "0.3.0", flags, scale="270"), "scale"),
            (marker_log("rivers", "0.3.0", flags, scale="nan"), "scale"),
            (marker_log("rivers", "0.3.0", {**flags,
                                            "fe_rivers_on": "0"}), "flag"),
        )
        for bad, message in bad_cases:
            with self.assertRaisesRegex(RuntimeError, message):
                cost._verify_markers(
                    cost._parse_markers(bad), "rivers", "0.3.0", flags)

        valid = compiler_log(base_programs())
        parsed = cost._programs_valid(
            sys.modules["bench_models"].programs(valid), "fixture")
        self.assertEqual(set(parsed), set(cost.PROGRAM_NAMES))
        with self.assertRaisesRegex(ValueError, "expected Cliff"):
            cost._programs_valid({"Tile": {"operations": 1}}, "fixture")
        bad = base_programs()
        bad["Tile"]["operations"] = "many"
        with self.assertRaisesRegex(ValueError, "non-numeric"):
            cost._programs_valid(bad, "fixture")
        bad = base_programs()
        bad["Tile"].pop("registers")
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            cost._programs_valid(bad, "fixture")

    def test_collect_isolated_wiring_and_sha_identity(self):
        scenarios = valid_scenarios()
        meta = {name: (kind, enabled)
                for name, kind, enabled in cost.CASES}
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            atlas_zip = root / "atlas-input.zip"
            coast_zip = root / "coast-input.zip"
            atlas_sha = make_zip(atlas_zip, "0.3.0")
            coast_sha = make_zip(coast_zip, "0.2.3")
            atlas_bytes = atlas_zip.read_bytes()
            coast_bytes = coast_zip.read_bytes()
            seen_roots = []
            calls = []

            def fake_prepare(case_root, name, game, package, settings, probe):
                seen_roots.append(Path(case_root))
                probe_text = Path(probe).read_text()
                self.assertIn("script.on_init(function()", probe_text)
                self.assertIn("FE_COST", probe_text)
                self.assertEqual(Path(package).is_absolute(), True)
                calls.append((name, game, package, settings))
                case = Path(case_root) / name
                mods = case / "mods"
                mods.mkdir(parents=True)
                config = case / "config.ini"
                return case, config, mods

            def fake_run(game, config, mods, arguments, label):
                case_name = Path(config).parent.name
                kind, enabled = meta[case_name]
                version = "0.3.0" if kind == "atlas" else "0.2.3"
                flags = cost._expected_flags(enabled)
                self.assertEqual(arguments, [
                    "--verbose", "--create",
                    str(Path(config).parent / "world.zip"),
                    "--map-gen-seed", "42"])
                self.assertIn(case_name, label)
                return (marker_log(case_name, version, flags)
                        + compiler_log(scenarios[case_name]["programs"]))

            with mock.patch.object(cost, "prepare_case",
                                   side_effect=fake_prepare), \
                    mock.patch.object(cost, "run_factorio",
                                      side_effect=fake_run):
                report = cost.collect(Path(work) / "game",
                                      atlas_zip, coast_zip)
            self.assertEqual(len(calls), len(cost.CASES))
            self.assertEqual(len(seen_roots), len(cost.CASES))
            for root_seen in seen_roots:
                self.assertFalse(root_seen.exists())
                self.assertEqual(root_seen.is_absolute(), True)
            self.assertEqual(atlas_zip.read_bytes(), atlas_bytes)
            self.assertEqual(coast_zip.read_bytes(), coast_bytes)
            self.assertEqual(report["inputs"]["atlas"]["path"],
                             atlas_zip.name)
            self.assertEqual(report["inputs"]["atlas"]["sha256"], atlas_sha)
            self.assertEqual(report["inputs"]["atlas"]["version"], "0.3.0")
            self.assertEqual(report["inputs"]["coast"]["path"],
                             coast_zip.name)
            self.assertEqual(report["inputs"]["coast"]["sha256"], coast_sha)
            self.assertEqual(report["inputs"]["coast"]["version"], "0.2.3")
            self.assertEqual(report["seed"], 42)
            self.assertEqual(report["scale"], 450.0)
            self.assertEqual(report["base"], "2.1.24")
            self.assertEqual(set(report["scenarios"]), set(scenarios))
            for name, scenario in report["scenarios"].items():
                self.assertEqual(scenario["programs"],
                                 scenarios[name]["programs"])
                self.assertEqual(set(scenario["deltas"]),
                                 set(cost.PROGRAM_NAMES))
                self.assertEqual(report["scenarios"][name]["base"],
                                 "2.1.24")
                for program in cost.PROGRAM_NAMES:
                    self.assertEqual(
                        set(scenario["deltas"][program]), set(FIELDS))
                self.assertNotIn("timing", scenario)
            off = report["scenarios"]["atlas-off"]
            self.assertTrue(all(value == 0 for program in off["deltas"].values()
                                for value in program.values()))
            self.assertEqual(
                report["scenarios"]["rivers"]["deltas"]["Tile"]["operations"],
                5)
            self.assertEqual(
                report["scenarios"]["rivers"]["deltas"]["Entity"]["operations"],
                0)
            coast_call = next(item for item in calls
                              if item[0] == "coast-0.2.3")
            self.assertEqual(coast_call[3], {"f-earth-scale": 450.0})
            off_call = next(item for item in calls if item[0] == "atlas-off")
            for name in cost.SWITCHES:
                self.assertIs(off_call[3]["f-earth-" + name], False)
            rivers_call = next(item for item in calls if item[0] == "rivers")
            self.assertIs(rivers_call[3]["f-earth-rivers"], True)
            self.assertIs(rivers_call[3]["f-earth-canals"], False)
            combined = next(item for item in calls
                            if item[0] == "combined-water")
            for name in ("rivers", "canals", "river-fords"):
                self.assertIs(combined[3]["f-earth-" + name], True)
            self.assertEqual(cost.validate_report(report), [])
            with mock.patch.object(cost, "collect", return_value=report):
                verified = cost.verify(Path(work) / "game",
                                       atlas_zip, coast_zip)
            self.assertEqual(verified["errors"], [])
            self.assertIs(verified["ok"], True)

    def test_unverified_launch_missing_program_and_bad_inputs_fail(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            atlas_zip = root / "atlas.zip"
            coast_zip = root / "coast.zip"
            make_zip(atlas_zip, "0.3.0")
            make_zip(coast_zip, "0.2.3")
            self.assertEqual(cost._package_identity(atlas_zip, "0.3.0")["version"],
                             "0.3.0")
            with self.assertRaisesRegex(ValueError, "expected f-earth 0.2.3"):
                cost._package_identity(atlas_zip, "0.2.3")
            with self.assertRaises(FileNotFoundError):
                cost._package_identity(root / "missing.zip", "0.3.0")
            bad_meta = root / "bad.zip"
            with ZipFile(bad_meta, "w") as archive:
                archive.writestr("info.json", "{}")
            with self.assertRaisesRegex(ValueError, "expected f-earth"):
                cost._package_identity(bad_meta, "0.3.0")

            def fake_prepare(case_root, name, game, package, settings, probe):
                case = Path(case_root) / name
                mods = case / "mods"
                mods.mkdir(parents=True)
                return case, case / "config.ini", mods

            def run_with(output_factory):
                def fake_run(game, config, mods, arguments, label):
                    name = Path(config).parent.name
                    spec = next(item for item in cost.CASES
                                if item[0] == name)
                    version = ("0.2.3" if spec[1] == "coast" else "0.3.0")
                    flags = cost._expected_flags(spec[2])
                    return output_factory(name, version, flags, spec)
                return fake_run

            # Missing probe completion marker must not report a scenario.
            with mock.patch.object(cost, "prepare_case",
                                   side_effect=fake_prepare), \
                    mock.patch.object(cost, "run_factorio",
                                      side_effect=run_with(
                                          lambda name, v, f, s:
                                          marker_log(name, v, f, done=False))):
                with self.assertRaisesRegex(RuntimeError, "did not complete"):
                    cost.collect(root / "game", atlas_zip, coast_zip)

            # A missing compiler program must fail rather than be silently read.
            def missing_program_output(name, version, flags, spec):
                progs = valid_scenarios()[name]["programs"]
                lines = marker_log(name, version, flags)
                for program in ("Entity", "Tile"):
                    row = progs[program]
                    lines += (
                        f"{program} noise program processed {row['processed']} "
                        f"expressions ({row['unique']} unique) and has "
                        f"{row['operations']} operations and "
                        f"{row['registers']} registers; estimated complexity: "
                        f"{row['estimated_complexity']}.\n")
                return lines

            with mock.patch.object(cost, "prepare_case",
                                   side_effect=fake_prepare), \
                    mock.patch.object(cost, "run_factorio",
                                      side_effect=run_with(
                                          missing_program_output)):
                with self.assertRaises(ValueError):
                    cost.collect(root / "game", atlas_zip, coast_zip)

    def test_cli_writes_report_and_exits_nonzero_on_mismatch(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            output = root / "cost.json"
            args = [
                "--game", str(root / "game"),
                "--zip", str(root / "atlas.zip"),
                "--coast", str(root / "coast.zip"),
                "--output", str(output),
            ]
            report = {"inputs": {}, "scenarios": {}, "errors": [], "ok": True}
            with mock.patch.object(cost, "verify",
                                   return_value=copy.deepcopy(report)) as verify:
                self.assertEqual(cost.main(args), 0)
            verify.assert_called_once_with(
                (root / "game").resolve(), (root / "atlas.zip").resolve(),
                (root / "coast.zip").resolve())
            self.assertEqual(json.loads(output.read_text()), report)

            bad = dict(report, errors=["rivers: cross-program leakage"],
                       ok=False)
            with mock.patch.object(cost, "verify",
                                   return_value=copy.deepcopy(bad)):
                with self.assertRaises(SystemExit) as caught:
                    cost.main(args)
            self.assertNotEqual(caught.exception.code, 0)
            self.assertEqual(json.loads(output.read_text()), bad)



if __name__ == "__main__":
    unittest.main()
