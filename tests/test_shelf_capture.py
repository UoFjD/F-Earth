import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "m4"))
import check_regions
import check_shelf
import check_shoreline
import check_waterways


class ShelfCaptureTests(unittest.TestCase):
    def test_standalone_command_imports_its_dependencies(self):
        subprocess.run([sys.executable, "-B", str(HERE / "m4/check_shelf.py"), "--help"],
                       check=True, stdout=subprocess.DEVNULL)

    def test_sample_sets_shelf_flag_only_when_requested(self):
        captured = []

        def fake_prepare(root, name, game, package, overrides, script):
            folder = Path(root) / name
            probe = folder / "mods" / "fe-probe_0.1.0"
            probe.mkdir(parents=True)
            return folder, folder / "config.ini", folder / "mods"

        def fake_run(game, config, mods, arguments, label):
            if label == "create":
                return ""
            text = (mods / "fe-probe_0.1.0" / "windows.lua").read_text()
            captured.append(text)
            output = Path(config).parent / "script-output"
            output.mkdir(exist_ok=True)
            for key, w, h in re.findall(
                    r'key="([^"]+)"[^}]*?w=(\d+),h=(\d+)', text):
                (output / f"{key}.txt").write_bytes(b"0" * int(w) * int(h))
                (output / f"{key}.json").write_text(json.dumps({
                    "version": "0.4.7", "expansion": "off"}))
            return ""

        sites = {"site": (-256.0 / 450.0, -160.0 / 450.0,
                          256.0 / 450.0, 160.0 / 450.0)}
        with mock.patch.object(check_waterways, "vector_version",
                               return_value="0.4.7"), \
                mock.patch.object(check_waterways, "prepare_case",
                                  side_effect=fake_prepare), \
                mock.patch.object(check_waterways, "run_factorio",
                                  side_effect=fake_run):
            legacy = check_waterways.sample(
                "game", "pkg.zip", 450, 42, sites)
            shelf = check_waterways.sample(
                "game", "pkg.zip", 450, 42, sites, shelf=True)
        self.assertNotIn("shelf", captured[0])
        self.assertIn(",shelf=true", captured[1])
        self.assertEqual(legacy["site"][0].shape, (320, 512))
        self.assertEqual(shelf["site"][0].shape, (320, 512))

    def test_regions_mask_accepts_coastal_water_variant(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "mask.txt"
            path.write_text("fe-coastal-water")
            mask = check_regions._read_tile_mask(path, 1)
        self.assertEqual(int(mask[0, 0]), 3)

    def test_shelf_compare_uses_required_windows_and_fails_after_report(self):
        shape = (320, 512)
        baseline = np.zeros(shape, dtype=np.int8)
        baseline[:, 200:] = 1
        candidate = baseline.copy()
        candidate[:, 300:400] = 2
        calls = []

        def fake_sample(game, package, scale, seed, sites, *, shelf=False,
                        ab_dir=None, **kwargs):
            calls.append((Path(package).name, scale, seed, ab_dir, shelf, sites))
            grid = baseline if Path(package).name == "baseline.zip" else candidate
            return {key: (grid.copy(), {}) for key in sites}

        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            base = root / "baseline.zip"
            cand = root / "candidate.zip"
            ab_dir = root / "ab"
            base.write_bytes(b"base")
            cand.write_bytes(b"candidate")
            with mock.patch.object(check_shelf, "sample", side_effect=fake_sample):
                report = check_shelf.compare(
                    Path("game"), base, cand, ab_dir)
            self.assertEqual(report["baseline"],
                             hashlib.sha256(b"base").hexdigest())
            self.assertEqual(report["candidate"],
                             hashlib.sha256(b"candidate").hexdigest())
            self.assertEqual([(c["scale"], c["seed"], c["ab"])
                              for c in report["cases"]],
                             [(450, 42, False), (270, 963, True)])
            self.assertEqual(len(calls), 4)
            self.assertTrue(all(call[4] for call in calls))
            for _, scale, _, _, _, sites in calls:
                self.assertEqual(set(sites), set(check_shoreline.SITES))
                for site, (x0, y0, x1, y1) in sites.items():
                    lon, lat = check_shoreline.SITES[site]
                    self.assertAlmostEqual((x1 - x0) * scale, 512)
                    self.assertAlmostEqual((y1 - y0) * scale, 320)
                    self.assertAlmostEqual((x0 + x1) / 2, lon)
                    self.assertAlmostEqual((y0 + y1) / 2, lat)
            for case in report["cases"]:
                self.assertEqual(set(case["windows"]), set(check_shoreline.SITES))
                self.assertTrue(all(not result["land_changed"]
                                    and not result["ford_changed"]
                                    for result in case["windows"].values()))
            output = root / "report.json"
            with mock.patch.object(check_shelf, "sample", side_effect=fake_sample):
                check_shelf.main([
                    "--game", str(root), "--baseline", str(base),
                    "--candidate", str(cand), "--ab-dir", str(ab_dir),
                    "--output", str(output)])
            self.assertEqual(json.loads(output.read_text()), report)

            changed = candidate.copy()
            changed[20, 20] = 1
            changed[30, 300] = 3

            def changed_sample(game, package, scale, seed, sites, **kwargs):
                grid = baseline if Path(package).name == "baseline.zip" else changed
                return {key: (grid.copy(), {}) for key in sites}

            failed = root / "failed.json"
            with mock.patch.object(check_shelf, "sample", side_effect=changed_sample):
                with self.assertRaises(SystemExit) as caught:
                    check_shelf.main([
                        "--game", str(root), "--baseline", str(base),
                        "--candidate", str(cand), "--ab-dir", str(ab_dir),
                        "--output", str(failed)])
            self.assertNotEqual(caught.exception.code, 0)
            data = json.loads(failed.read_text())
            self.assertTrue(any(result["land_changed"] or result["ford_changed"]
                                for case in data["cases"]
                                for result in case["windows"].values()))


if __name__ == "__main__":
    unittest.main()
