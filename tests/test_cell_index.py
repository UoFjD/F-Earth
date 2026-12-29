import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

REPO = Path(__file__).resolve().parents[1]
ATLAS_VERSION = json.loads(
    (REPO / "atlas" / "info.json").read_text(encoding="utf-8"))["version"]
sys.path.insert(0, str(Path(__file__).resolve().parent / "m4"))
import check_cell_index as index_check
import check_bounds


class CellIndexTests(unittest.TestCase):
    def test_expected_words_cover_grid_with_zero_fill(self):
        expected, xs, ys = index_check.expected_words(
            {(0, 0): [11, 12], (-1, 0): [5]})
        self.assertEqual((len(xs), len(ys)), (360, 180))
        self.assertEqual(expected.shape, (180, 360, 2))
        self.assertEqual(int(expected.sum()), 28)
        y, x = ys.index(0), xs.index(0)
        self.assertEqual(expected[y, x].tolist(), [11, 12])
        self.assertEqual(expected[y, xs.index(-1)].tolist(), [5, 0])
        self.assertEqual(expected[ys.index(1), x].tolist(), [0, 0])

    def test_parse_rows_round_trip_and_reject_partial_or_invalid(self):
        xs, ys, slots = [-1, 0], [3, 4], 2
        rows = [
            {"y": 3, "values": [[1, 2], [3, 4]]},
            {"y": 4, "values": [[0, 0], [5, 6]]},
        ]
        text = "\n".join(json.dumps(row) for row in rows)
        actual = index_check.parse_rows(text, xs, ys, slots)
        expected = np.array([
            [[1, 3], [2, 4]],
            [[0, 5], [0, 6]],
        ], dtype=np.int64)
        np.testing.assert_array_equal(actual, expected)
        malformed = [
            json.dumps(rows[0]),
            "\n".join([json.dumps(rows[0]), json.dumps(rows[0])]),
            json.dumps({"y": 3, "values": [[1, 2]]}),
            json.dumps({"y": 3, "values": [[1], [3, 4]]}),
            json.dumps({"y": 3, "values": [[1, 1.5], [3, 4]]}),
            "not json",
        ]
        for bad in malformed:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    index_check.parse_rows(bad, xs, ys, slots)

    def test_compare_words_reports_first_differences(self):
        expected = np.array([[[1, 0]], [[2, 2]]], dtype=np.int64)
        actual = expected.copy()
        actual[1, 0, 1] = 7
        actual[0, 0, 0] = 9
        count, first = index_check.compare_words(
            expected, actual, xs=[4], ys=[5, 6])
        self.assertEqual(count, 2)
        self.assertEqual(first, [
            {"x": 4, "y": 5, "slot": 0, "expected": 1, "actual": 9},
            {"x": 4, "y": 6, "slot": 1, "expected": 2, "actual": 7},
        ])

    def test_shelf_cell_data_routing_and_registered_versions(self):
        self.assertEqual(check_bounds.ATLAS_VERSION, ATLAS_VERSION)
        self.assertIn(ATLAS_VERSION, check_bounds.FULL_ATLAS_VERSIONS)
        for patch in range(3, 10):
            self.assertIn(f"0.4.{patch}", check_bounds.FULL_ATLAS_VERSIONS)
        with tempfile.TemporaryDirectory() as work:
            for version, shelf in (("0.4.3", False), ("0.4.6", False),
                                   ("0.4.7", True), ("0.4.8", True),
                                   ("0.4.9", True), (ATLAS_VERSION, True),
                                   ("0.4.11", True), ("0.5.0", True), ("0.2.2", False),
                                   ("0.3.1", False)):
                package = Path(work) / f"f-earth_{version}.zip"
                package.write_bytes(b"archive")
                with mock.patch.object(index_check, "vector_version",
                                       return_value=version), \
                        mock.patch.object(index_check.vector_model,
                                          "build_playable_model",
                                          return_value={
                                              "coast_references": (None, "geometry")}), \
                        mock.patch.object(index_check.cell_winding, "cell_data",
                                          return_value=({(0, 0): [1]}, {}, {})) as called, \
                        mock.patch.object(index_check, "run_probe",
                                          side_effect=StopIteration):
                    with self.assertRaises(StopIteration):
                        index_check.verify(Path("game"), Path("data"), package)
                if shelf:
                    called.assert_called_once_with("geometry", shelf=True)
                else:
                    called.assert_called_once_with("geometry")

    def test_verify_with_fake_probe_and_main_failure_report(self):
        index = {(0, 0): [123]}
        expected, xs, ys = index_check.expected_words(index)
        slots = expected.shape[2]
        captured = {}
        with tempfile.TemporaryDirectory() as work:
            package = Path(work) / "f-earth_0.4.5.zip"
            package.write_bytes(b"archive")

            def fake_prepare(root, name, game, pkg, overrides, script):
                captured["control"] = Path(script).read_text()
                folder = Path(root) / name
                probe = folder / "mods" / "fe-probe_0.1.0"
                probe.mkdir(parents=True)
                return folder, folder / "config.ini", folder / "mods"

            def fake_run(game, config, mods, arguments, label):
                captured["final"] = (
                    mods / "fe-probe_0.1.0" / "data-final-fixes.lua").read_text()
                output = Path(config).parent / "script-output"
                output.mkdir()
                (output / index_check.META_FILE).write_text(json.dumps({
                    "base": "2.1.24", "version": "0.4.5", "expansion": "off"}))
                rows = [
                    json.dumps({"y": int(y), "values": [
                        expected[yi, :, slot].tolist() for slot in range(slots)
                    ]}) for yi, y in enumerate(ys)
                ]
                (output / index_check.ROWS_FILE).write_text("\n".join(rows))
                return ""

            with mock.patch.object(index_check, "vector_version", return_value="0.4.5"), \
                    mock.patch.object(index_check.vector_model, "build_playable_model",
                                      return_value={"coast_references": (None, "geom")}), \
                    mock.patch.object(index_check.cell_winding, "cell_data",
                                      return_value=(index, {}, {"indexed_words": 1})), \
                    mock.patch.object(index_check, "prepare_case", side_effect=fake_prepare), \
                    mock.patch.object(index_check, "run_factorio", side_effect=fake_run):
                report = index_check.verify(Path("game"), Path("data"), package)
            self.assertIn('name="qa_key"..i', captured["final"])
            self.assertIn("local_expressions={cx='x',cy='y',ck=t.ck}", captured["final"])
            self.assertNotIn("cx+180", captured["final"])
            self.assertIn("calculate_tile_properties", captured["control"])
            self.assertEqual(report["slots"], 1)
            self.assertEqual(report["cells"], 64800)
            self.assertEqual(report["words"], 64800)
            self.assertEqual(report["versions"]["f-earth"], "0.4.5")
            self.assertEqual(report["mismatches"], 0)
            self.assertEqual(report["first_differences"], [])
            self.assertEqual(report["sha256"],
                             index_check.sha256(package.read_bytes()).hexdigest())
            report["mismatches"] = 1
            output = Path(work) / "report.json"
            args = ["--game", "g", "--data", "d", "--zip", "z",
                    "--output", str(output)]
            with mock.patch.object(index_check, "verify", return_value=report):
                with self.assertRaises(SystemExit) as caught:
                    index_check.main(args)
            self.assertNotEqual(caught.exception.code, 0)
            self.assertEqual(json.loads(output.read_text()), report)


if __name__ == "__main__":
    unittest.main()
