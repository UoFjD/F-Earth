import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent / "m4"))
import ablate
import resource_census as census

EXPECTED_BOUNDS = {
    32: (-5675, -4093, 5846, 548),
    45: (-7980, -5755, 8221, 771),
    64: (-11350, -8185, 11691, 1096),
    91: (-16138, -11638, 16623, 1558),
    128: (-22699, -16369, 23382, 2192),
    181: (-32097, -23147, 33064, 3099),
    256: (-45397, -32738, 46764, 4383),
}


class ResourceCensusTests(unittest.TestCase):
    def test_half_open_bounds_and_complete_partition(self):
        catalog = json.loads(
            (Path(__file__).resolve().parents[1] / "atlas" / "starts.json").read_text())
        self.assertEqual(census.SCALES, tuple(catalog["scales"]))
        self.assertEqual(census.SCALES, tuple(EXPECTED_BOUNDS))
        for scale, expected in EXPECTED_BOUNDS.items():
            self.assertEqual(census.bounds(scale), expected)
            windows = census.partition(expected)
            a, b, c, d = expected
            self.assertEqual(sum((x2-x1)*(y2-y1) for x1,y1,x2,y2 in windows),
                             (c-a)*(d-b))
            for x, y in ((a,b), (c-1,d-1), (0,0), (-480,480)):
                self.assertEqual(sum(i<=x<k and j<=y<l for i,j,k,l in windows), 1)

    def test_sampling_keeps_small_edge_windows_and_known_probabilities(self):
        frame = census.partition(census.bounds(128))
        sample = census.sample(frame)
        self.assertEqual(sample, census.sample(frame))
        self.assertEqual(len({tuple(w) for w, _, _ in sample}), len(sample))
        self.assertAlmostEqual(sum(weight for _, _, weight in sample), len(frame))
        self.assertTrue(all(weight > 1 for _, _, weight in sample))
        full = census.partition(census.bounds(32))
        self.assertTrue(all(weight == 1 for _, _, weight in census.sample(full, full=True)))

    def test_cli_modes_scales_and_explicit_full(self):
        base = ["--game", "game", "--zip", "earth.zip", "--output", "out.json"]
        for mode in ("base", "land", "capped", "ordinary", "atlas"):
            for scale in census.SCALES:
                args = census.parse_args([*base, "--mode", mode, "--scale", str(scale)])
                self.assertFalse(args.full)
                self.assertEqual((args.mode, args.scale), (mode, scale))
        self.assertTrue(census.parse_args(
            [*base, "--mode", "ordinary", "--scale", "32", "--full"]).full)
        for bad in (["--mode", "other", "--scale", "32"],
                    ["--mode", "ordinary", "--scale", "30"]):
            with self.subTest(bad=bad), \
                    contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit):
                census.parse_args([*base, *bad])

    def test_main_honors_explicit_full_flag(self):
        base = ["--game", "game", "--zip", "earth.zip", "--output", "out.json",
                "--mode", "ordinary"]
        with mock.patch.object(census, "run") as run:
            census.main([*base, "--scale", "32", "--full"])
            plan = run.call_args.args[-1]
            full = census.partition(census.bounds(32))
            self.assertEqual(len(plan), len(full))
            self.assertTrue(all(weight == 1 for _, _, weight in plan))
            census.main([*base, "--scale", "128"])
            plan = run.call_args.args[-1]
            frame = census.partition(census.bounds(128))
            self.assertLess(len(plan), len(frame))
            self.assertTrue(any(weight > 1 for _, _, weight in plan))

    def test_atlas_settings_are_explicit_for_every_non_base_mode(self):
        self.assertEqual(census.map_settings("base", 128), {})
        for mode in ("land", "capped", "ordinary", "atlas"):
            for scale in census.SCALES:
                settings = census.map_settings(mode, scale)
                self.assertEqual(settings, {"property_expression_names": {
                    "fe_01_layout": "fe_pacific",
                    "elevation": "fe_elevation_earth",
                    "fe_02_scale": f"fe_scale_{scale}",
                }})

    def test_probe_isolation_matches_land_and_ordinary_controls(self):
        self.assertEqual(
            [line for line in ablate.EDITS["resources"].splitlines() if line],
            ['for _,ore in ipairs({"iron-ore","copper-ore","coal","crude-oil","uranium-ore","stone"}) do',
             '  p["default-"..ore.."-patches"]=nil',
             '  p["entity:"..ore..":richness"]=nil',
             'end'])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mods = root / "mods"
            probe = mods / "fe-probe_0.1.0"
            probe.mkdir(parents=True)
            census.isolate(mods, probe, "atlas")
            self.assertEqual(list(probe.iterdir()), [])
            census.isolate(mods, probe, "ordinary")
            text = (probe / "data-final-fixes.lua").read_text()
            self.assertEqual(
                text, 'data.raw["noise-expression"].fe_ore_reach.expression = "0"\n')
            self.assertNotIn("stone", text)
            census.isolate(mods, probe, "capped")
            text = (probe / "data-final-fixes.lua").read_text()
            self.assertIn("fe_distance_adjustment", text)
            self.assertIn("fe_ore_reach", text)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mods = root / "mods"
            probe = mods / "fe-probe_0.1.0"
            probe.mkdir(parents=True)
            census.isolate(mods, probe, "land")
            text = (probe / "data-final-fixes.lua").read_text()
            self.assertIn(ablate.EDITS["resources"], text)
            self.assertNotIn("fe_ore_reach", text)

    def test_resume_rejects_different_header_or_plan(self):
        plan = [((0, 0, 480, 480), 0, 1)]
        result = {"base": "2.1.24", "version": "0.5.1",
                  "rows": [{"tiles": 230400, "land": 100000}]}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            zip_path = root / "f-earth_0.5.1.zip"
            zip_path.write_bytes(b"package")
            output = root / "out.json"
            calls = []
            def fake_observe(game, package, mode, scale, seed, boxes):
                calls.append(boxes)
                return result
            with mock.patch.object(census, "observe", side_effect=fake_observe), \
                    contextlib.redirect_stdout(io.StringIO()):
                census.run(root, zip_path, "ordinary", 32, 42, output, plan)
                self.assertEqual(len(calls), 1)
                census.run(root, zip_path, "ordinary", 32, 42, output, plan)
                self.assertEqual(len(calls), 1)
                with self.assertRaisesRegex(ValueError, "different census"):
                    census.run(root, zip_path, "atlas", 32, 42, output, plan)
                with self.assertRaisesRegex(ValueError, "different sampling plan"):
                    census.run(root, zip_path, "ordinary", 32, 42, output,
                               [((0, 0, 480, 480), 0, 2)])
