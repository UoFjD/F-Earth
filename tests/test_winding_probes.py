"""Checks for the two ways an engine comparison can silently lose coverage."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "m2"))
import bench_models
import check_winding as winding


def archive(directory, version):
    path = Path(directory) / f"f-earth_{version}.zip"
    with ZipFile(path, "w") as handle:
        handle.writestr(f"f-earth_{version}/info.json", json.dumps(
            {"name": "f-earth", "version": version}))
    return path


class WindingProbeTests(unittest.TestCase):
    def test_round_trip_at_the_equator_and_high_magnitudes(self):
        edges = [(0.002, -0.0005, 1.25, 1.0), (178.0, 73.25, 179.0, 75.0)]
        corners, interior = winding.samples(edges)
        self.assertEqual((len(corners), len(interior)), (36, 18))
        points = np.vstack((corners, interior))
        seen = np.zeros(len(points), dtype=int)
        for indices, encoded, scale in winding.batches(points):
            seen[indices] += 1
            decoded = np.trunc(encoded * 256) / 256 / scale
            np.testing.assert_array_equal(decoded, points[indices])
        np.testing.assert_array_equal(seen, np.ones(len(points)))

    def test_probes_reject_rounding_and_count_signed_differences(self):
        edges = [(10.0, 50.0, 11.0, 51.0)]
        args = (None, None, winding.vector_coast.winding_expression(edges), "x", edges)

        def fake(_game, _package, _ref, _candidate, encoded, scale):
            values = np.arange(len(encoded)) % 2
            rows = np.column_stack((encoded / scale, values, values))
            rows[1, 3] = 2  # Still land, but the winding number changed.
            return rows

        with patch.object(winding, "probe", side_effect=fake):
            report = winding.compare(*args)
            self.assertEqual(report["mismatches"], 1)
            self.assertEqual(report["vertex_mismatches"], 1)
            self.assertEqual(report["edge_mismatches"], 0)
            self.assertEqual(report["land_mismatches"], 0)
            self.assertGreaterEqual(report["max_vertex_offset_deg"], 0.0)
            self.assertEqual(report["first"]["counts"], [1.0, 2.0])
        with patch.object(winding, "probe", return_value=np.zeros((27, 4))):
            with self.assertRaisesRegex(ValueError, "coordinates"):
                winding.compare(*args)

    def test_mismatch_stats_classify_groups_land_and_offsets(self):
        edges = [(0.0, 0.0, 10.0, 10.0)]
        points = np.array([[0.0, 0.0], [10.25, 10.5], [0.001, 0.002]],
                          dtype=np.float32)
        results = np.array([[1.0, 2.0], [1.0, -1.0], [0.0, 1.0]])
        stats, bad = winding.mismatch_stats(edges, points, 1, results)
        self.assertEqual(bad.tolist(), [0, 1, 2])
        self.assertEqual(stats, {
            "mismatches": 3,
            "vertex_mismatches": 1,
            "edge_mismatches": 2,
            "land_mismatches": 2,
            "max_vertex_offset_deg": 0.5,
        })
        equal = np.array([[1.0, 1.0], [-1.0, -1.0]])
        stats, bad = winding.mismatch_stats(edges, points[:2], 1, equal)
        self.assertEqual(len(bad), 0)
        self.assertEqual(stats, {
            "mismatches": 0,
            "vertex_mismatches": 0,
            "edge_mismatches": 0,
            "land_mismatches": 0,
            "max_vertex_offset_deg": 0.0,
        })

    def test_mismatch_vertex_distance_wraps_at_the_dateline(self):
        edges = [(-180.0, 0.0, -179.0, 1.0)]
        seam = float(np.float32(179.999))
        points = np.array([[seam, 0.0]], dtype=np.float32)
        stats, bad = winding.mismatch_stats(
            edges, points, 1, np.array([[1.0, -1.0]]))
        self.assertEqual(bad.tolist(), [0])
        self.assertEqual(stats["land_mismatches"], 1)
        self.assertAlmostEqual(stats["max_vertex_offset_deg"], 180.0 - seam,
                               places=7)

    def test_atlas_compare_uses_rebased_reference_and_atlas_probe(self):
        edges = [(51.625, 21.25, 52.125, 22.25),
                 (52.125, 22.25, 53.125, 23.25)]
        canonical = winding.fast_winding.winding_expression(edges, rebase=True)
        self.assertNotEqual(canonical, winding.fast_winding.winding_expression(
            edges, rebase=False))
        with tempfile.TemporaryDirectory() as work:
            base = archive(work, "0.4.1")
            candidate = archive(work, "0.4.2")
            seen = []

            def fake(_game, _package, _ref, _candidate, encoded, scale,
                     atlas=False):
                seen.append(atlas)
                values = np.arange(len(encoded)) % 2
                return np.column_stack((encoded / scale, values, values))

            with patch.object(winding, "probe", side_effect=fake):
                report = winding.compare(
                    None, candidate, canonical, canonical, edges,
                    baseline_package=base)
            self.assertEqual(report["mismatches"], 0)
            self.assertEqual(report["max_vertex_offset_deg"], 0.0)
            self.assertTrue(seen and all(seen))

    def test_atlas_rejects_noncanonical_baseline_and_mixed_families(self):
        edges = [(51.625, 21.25, 52.125, 22.25),
                 (52.125, 22.25, 53.125, 23.25)]
        canonical = winding.fast_winding.winding_expression(edges, rebase=True)
        standard = winding.fast_winding.winding_expression(edges, rebase=False)
        with tempfile.TemporaryDirectory() as work:
            base = archive(work, "0.4.1")
            candidate = archive(work, "0.4.2")
            legacy = archive(work, "0.2.2")
            with patch.object(winding, "probe") as probe:
                with self.assertRaisesRegex(ValueError, "Reference ZIP"):
                    winding.compare(
                        None, candidate, standard, canonical, edges,
                        baseline_package=base)
                with self.assertRaisesRegex(ValueError, "mixed"):
                    winding.compare(
                        None, candidate, canonical, canonical, edges,
                        baseline_package=legacy)
                probe.assert_not_called()

    def test_atlas_probe_overrides_guards_without_startup_settings(self):
        captured = {}

        def fake_prepare(root, name, game, package, overrides):
            captured["overrides"] = overrides
            folder = Path(root) / name
            qa = folder / "mods" / "fe-probe_0.1.0"
            qa.mkdir(parents=True)
            return folder, folder / "config.ini", folder / "mods"

        def fake_run(game, config, mods, args, label):
            captured["text"] = (
                mods / "fe-probe_0.1.0" / "data-final-fixes.lua").read_text()
            output = Path(config).parent / "script-output"
            output.mkdir()
            (output / "rows.txt").write_text(json.dumps({
                "qa_x": [1.0], "qa_y": [2.0],
                "qa_a": [0.0], "qa_b": [0.0],
            }) + "\n")
            return ""

        with patch.object(winding, "prepare_case", side_effect=fake_prepare), \
                patch.object(winding, "run_factorio", side_effect=fake_run):
            rows = winding.probe(
                None, "package.zip", "REF", "CAND",
                np.array([[1.0, 2.0]]), [1, 1], atlas=True)
        self.assertEqual(captured["overrides"], {})
        text = captured["text"]
        for needle in ('u="qa_x"', 'v="qa_y"', 'fe_lat0="0"',
                       'fe_ymin="-90"', 'fe_ymax="90"', 'fe_scale="1"'):
            self.assertEqual(text.count(needle), 2)
        # No legacy fe_lon alias. The independent unwrapped coordinate
        # used by the cell index must follow the synthetic query as well.
        self.assertNotRegex(text, r"\bfe_lon\b")
        self.assertIn('locals.fe_lon_raw = "qa_x"', text)
        np.testing.assert_array_equal(rows, [[1.0, 2.0, 0.0, 0.0]])

    def test_compiler_report_cannot_be_partial_or_ambiguous(self):
        lines = [f"{name} noise program processed 91 expressions (36 unique) "
                 "and has 35 operations and 8 registers; estimated complexity: 52."
                 for name in ("Tile", "Cliff", "Entity")]
        self.assertEqual(bench_models.programs("\n".join(lines))["Tile"]["operations"], 35)
        for bad in (lines[:-1], lines + lines[:1], ["no log"]):
            with self.assertRaises(ValueError):
                bench_models.programs("\n".join(bad))


if __name__ == "__main__":
    unittest.main()
