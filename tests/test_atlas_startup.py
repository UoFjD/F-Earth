import contextlib
import io
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent / "m4"))
import check_startup as startup

LOG = """\
   0.000 2026-12-29 13:20:21; Factorio 2.1.24 (build 87808, linux64, full)
   0.000 Loading mod f-earth 0.4.5 (data.lua)
   0.171 Checksum for core: 3668028660
   3.596 Prototype list checksum: 1792761311
   3.611 Factorio initialised
   3.687 Verbose CompiledMapGenSettings.cpp:324: MapGenSettings compilation took 0.075767 seconds.
   4.434 Goodbye
"""


class StartupParserTests(unittest.TestCase):
    def test_parses_unique_chronological_milestones(self):
        parsed = startup.parse_log(LOG, "0.4.5")
        self.assertEqual(parsed["engine_version"], "2.1.24")
        self.assertEqual(parsed["core_checksum_s"], 0.171)
        self.assertAlmostEqual(parsed["prototype_s"], 3.425)
        self.assertEqual(parsed["init_s"], 3.611)
        self.assertEqual(parsed["map_compile_s"], 0.075767)
        self.assertEqual(parsed["goodbye_s"], 4.434)

    def test_rejects_missing_duplicate_or_inconsistent_logs(self):
        core = "   0.171 Checksum for core: 3668028660\n"
        proto = "   3.596 Prototype list checksum: 1792761311\n"
        bad = [
            LOG.replace(proto, ""),
            LOG.replace(core, core + core),
            LOG.replace("3.596 Prototype", "0.100 Prototype"),
            LOG.replace("4.434 Goodbye", "3.500 Goodbye"),
            LOG.replace("Factorio 2.1.24", "not-a-version"),
            LOG.replace("Factorio 2.1.24", "Factorio bad-version"),
        ]
        for text in bad:
            with self.subTest(text=text[:80]):
                with self.assertRaises(ValueError):
                    startup.parse_log(text, "0.4.5")
        with self.assertRaisesRegex(ValueError, "version"):
            startup.parse_log(LOG, "0.4.4")

    def test_checks_the_loaded_biome_mods_in_each_fresh_process(self):
        enabled = LOG.replace("   0.171", """   0.090 Loading mod alien-biomes 0.8.1 (data.lua)
  ["alien-biomes"] = "0.8.1",
  ["alien-biomes-graphics"] = "0.8.0",
   0.171""")
        startup.parse_log(enabled, "0.4.5", ab=True)
        for text, ab in [(enabled, False), (LOG, True),
                         (enabled.replace("0.8.0", "0.7.0"), True)]:
            with self.assertRaisesRegex(ValueError, "Alien Biomes"):
                startup.parse_log(text, "0.4.5", ab=ab)

    def test_cli_defaults_and_positive_runs(self):
        args = startup.parse_args([
            "--previous", "previous.zip", "--zip", "candidate.zip",
            "--ab-dir", "mods", "--output", "out.json"])
        self.assertEqual((args.runs, args.seed), (4, 42))
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                startup.parse_args([
                    "--previous", "previous.zip", "--zip", "candidate.zip",
                    "--ab-dir", "mods", "--output", "out.json", "--runs", "0"])
        self.assertNotEqual(caught.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
