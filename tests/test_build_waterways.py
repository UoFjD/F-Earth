import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from zipfile import ZIP_DEFLATED, ZipFile

import fiona
from shapely.geometry import LineString, MultiLineString, Point, mapping

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import build_waterways  # noqa: E402
import earth_source  # noqa: E402


def write_river_zip(zip_path, features):
    zip_path = Path(zip_path)
    with tempfile.TemporaryDirectory() as work:
        shp_path = Path(work) / "rivers.shp"
        schema = {
            "geometry": "Unknown",
            "properties": {
                "featurecla": "str", "scalerank": "int",
                "name": "str", "name_en": "str",
            },
        }
        with fiona.open(shp_path, "w", driver="ESRI Shapefile",
                        schema=schema, crs="EPSG:4326") as dst:
            for props, geometry in features:
                dst.write({"geometry": mapping(geometry), "properties": props})
        with ZipFile(zip_path, "w", ZIP_DEFLATED) as archive:
            for path in sorted(Path(work).iterdir()):
                archive.write(path, arcname=path.name)


def river(cls, name, rank, geometry, name_en=None):
    return ({
        "featurecla": cls, "scalerank": rank, "name": name,
        "name_en": name if name_en is None else name_en,
    }, geometry)


def make_fixture(root, features):
    root = Path(root)
    data_dir = root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    zip_path = data_dir / "ne_10m_rivers_lake_centerlines.zip"
    write_river_zip(zip_path, features)
    manifest = {
        "dataset": "fixture",
        "layers": {
            build_waterways.LAYER: {
                "version": "5.0.0",
                "url": "https://example.invalid/rivers.zip",
                "filename": zip_path.name,
                "sha256": earth_source.sha256_file(zip_path),
            },
        },
    }
    manifest_path = root / "sources-waterways.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return data_dir, manifest_path, zip_path


def simple_features():
    return [
        river("River", "Straight", 1,
              LineString([(0, 0), (1, 0.05), (2, 0)])),
        river("Canal", "ClassCanal", 0,
              LineString([(30, 30), (31, 31)])),
        river("River", "Gharraf Canal", 2,
              LineString([(40, 40), (41, 41)])),
        river("River", "Named", 2, LineString([(50, 50), (51, 51)]),
              name_en="Hidden Canal"),
        river("River", "HighRank", 5, LineString([(60, 60), (61, 61)])),
        river("River", "Reverse", 4,
              LineString([(3, 3), (2.5, 2.5), (2, 2)])),
        river("River", "Multi", 3, MultiLineString([
            [(10, 0), (11, 0.1), (12, 0)],
            [(20, 20), (21, 20.1), (22, 20)],
        ])),
        river("Lake Centerline", "Straight", 1,
              LineString([(5, 5), (6, 5.05), (7, 5)])),
        river("Lake Centerline", "Santee", 1,
              LineString([(70, 70), (71, 71)])),
        river("River", "Straight", 2, LineString([(8, 8), (9, 8)])),
    ]


class BuildWaterwaysTests(unittest.TestCase):
    def test_manifest_metadata(self):
        manifest = earth_source.load_manifest(build_waterways.MANIFEST_PATH)
        self.assertEqual(set(manifest["layers"]),
                         {"rivers_lake_centerlines"})
        entry = manifest["layers"]["rivers_lake_centerlines"]
        self.assertEqual(entry["version"], "5.0.0")
        self.assertEqual(
            entry["url"],
            "https://naturalearth.s3.amazonaws.com/10m_physical/"
            "ne_10m_rivers_lake_centerlines.zip")
        self.assertEqual(
            entry["sha256"],
            "ded71b01870855ccfe19b51f2ec14c9bb48fae23c0e9f3c11974d426433b5c38")

    def test_filters_multipart_direction_and_source_order(self):
        with tempfile.TemporaryDirectory() as work:
            data_dir, manifest, _ = make_fixture(
                Path(work), simple_features())
            with mock.patch.object(
                    build_waterways, "MANIFEST_PATH", manifest), \
                    mock.patch("urllib.request.urlopen",
                               side_effect=AssertionError("network used")):
                first = build_waterways.load_rivers(data_dir)
                second = build_waterways.load_rivers(data_dir)
        self.assertEqual(first, second)
        self.assertEqual(
            [(item["name"], item["rank"], item["points"]) for item in first],
            [
                ("Straight", 1, [(0.0, 0.0), (2.0, 0.0)]),
                ("Reverse", 4, [(3.0, 3.0), (2.0, 2.0)]),
                ("Multi", 3, [(10.0, 0.0), (12.0, 0.0)]),
                ("Multi", 3, [(20.0, 20.0), (22.0, 20.0)]),
                ("Straight", 1, [(5.0, 5.0), (7.0, 5.0)]),
                ("Straight", 2, [(8.0, 8.0), (9.0, 8.0)]),
            ])
        self.assertNotIn("Santee", [item["name"] for item in first])
        with tempfile.TemporaryDirectory() as work:
            data_dir, manifest, _ = make_fixture(
                Path(work), simple_features())
            with mock.patch.object(
                    build_waterways, "MANIFEST_PATH", manifest):
                raw = build_waterways.load_rivers(data_dir, tolerance=0.0)
        self.assertEqual(raw[0]["points"],
                         [(0.0, 0.0), (1.0, 0.05), (2.0, 0.0)])

    def test_confluence_split_preserves_junctions_and_direction(self):
        junction_b = (1.0, 0.0)
        junction_p = (2.0, 0.05)
        features = [
            river("River", "Main", 1, LineString([
                (0, 0), junction_b, junction_p, (3, 0)])),
            river("River", "Trib", 2, LineString([
                junction_p, (2, -1), (2.1, -2)])),
            river("River", "Trib2", 2, LineString([
                junction_b, (1, 1)])),
        ]
        with tempfile.TemporaryDirectory() as work:
            data_dir, manifest, _ = make_fixture(Path(work), features)
            with mock.patch.object(
                    build_waterways, "MANIFEST_PATH", manifest):
                result = build_waterways.load_rivers(data_dir)
        main = [item for item in result if item["name"] == "Main"]
        self.assertEqual(len(main), 3)
        main_endpoints = set()
        for item in main:
            points = item["points"]
            main_endpoints.update((points[0], points[-1]))
        self.assertIn(junction_b, main_endpoints)
        self.assertIn(junction_p, main_endpoints)
        self.assertNotIn(((0.0, 0.0), (3.0, 0.0)),
                         [(item["points"][0], item["points"][-1])
                          for item in main])
        trib = next(item for item in result if item["name"] == "Trib")
        trib2 = next(item for item in result if item["name"] == "Trib2")
        self.assertEqual(trib["points"][0], junction_p)
        self.assertEqual(trib["points"][-1], (2.1, -2.0))
        self.assertEqual(trib2["points"][0], junction_b)
        self.assertEqual(trib2["points"][-1], (1.0, 1.0))
        self.assertTrue(main[0]["points"][0] == (0.0, 0.0))

    def test_hairpin_degenerate_simplification_preserves_source(self):
        with tempfile.TemporaryDirectory() as work:
            data_dir, manifest, _ = make_fixture(Path(work), [
                river("River", "Hairpin", 1,
                      LineString([(0, 0), (1, 0), (0, 0)])),
            ])
            with mock.patch.object(
                    build_waterways, "MANIFEST_PATH", manifest):
                result = build_waterways.load_rivers(data_dir)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["name"], "Hairpin")
        self.assertEqual(result[0]["points"],
                         [(0.0, 0.0), (1.0, 0.0), (0.0, 0.0)])

    def test_lake_centerline_explicit_rank_filter_and_missing_rank(self):
        features = [
            river("River", "Label", 2,
                  LineString([(0, 0), (1, 1)])),
            river("Lake Centerline", "Label", 5,
                  LineString([(2, 2), (3, 3)])),
            river("Lake Centerline", "Label", 6,
                  LineString([(4, 4), (5, 5)])),
            river("Lake Centerline", "Label", 4,
                  LineString([(6, 6), (7, 7)])),
            river("Lake Centerline", "Label", None,
                  LineString([(8, 8), (9, 9)])),
        ]
        with tempfile.TemporaryDirectory() as work:
            data_dir, manifest, _ = make_fixture(Path(work), features)
            with mock.patch.object(
                    build_waterways, "MANIFEST_PATH", manifest):
                result = build_waterways.load_rivers(data_dir)
        self.assertEqual(
            [(item["name"], item["rank"]) for item in result],
            [("Label", 2), ("Label", 4), ("Label", 2)])
        self.assertEqual(
            [item["points"] for item in result],
            [[(0.0, 0.0), (1.0, 1.0)], [(6.0, 6.0), (7.0, 7.0)],
             [(8.0, 8.0), (9.0, 9.0)]])

    def test_invalid_inputs_and_empty_selection(self):
        with self.assertRaises(ValueError):
            build_waterways._validated_points([(0, 0), (0, 0)])
        with self.assertRaises(ValueError):
            build_waterways._validated_points([(0, 0), (181, 0)])
        with self.assertRaises(ValueError):
            build_waterways._validated_points([(179, 0), (-179, 0)])
        with self.assertRaises(ValueError):
            build_waterways._validated_points([(0, float("nan")), (1, 0)])
        with self.assertRaises(ValueError):
            build_waterways._validated_points([(0, 0)])
        with self.assertRaises(ValueError):
            build_waterways._parts(mapping(Point(0, 0)))
        with self.assertRaises(ValueError):
            build_waterways._rank(True)
        with self.assertRaises(ValueError):
            build_waterways._rank("not-a-rank")

        with tempfile.TemporaryDirectory() as work:
            data_dir, manifest, _ = make_fixture(Path(work), [
                river("River", "OnlyCanal", 1,
                      LineString([(0, 0), (1, 1)]), name_en="A Canal"),
                river("Lake Centerline", "Orphan", 1,
                      LineString([(2, 2), (3, 3)])),
            ])
            with mock.patch.object(
                    build_waterways, "MANIFEST_PATH", manifest):
                with self.assertRaises(ValueError):
                    build_waterways.load_rivers(data_dir)
                for bad in (-0.1, float("nan"), float("inf"), True, "0.1"):
                    with self.assertRaises(ValueError):
                        build_waterways.load_rivers(
                            data_dir, tolerance=bad)

    def test_hash_mismatch_and_fetch_logic(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            data_dir, manifest, zip_path = make_fixture(root, [
                river("River", "Good", 1,
                      LineString([(0, 0), (1, 1)])),
            ])
            good_bytes = zip_path.read_bytes()
            corrupt = b"not a valid zip and wrong hash"
            zip_path.write_bytes(corrupt)
            with mock.patch.object(
                    build_waterways, "MANIFEST_PATH", manifest), \
                    mock.patch("urllib.request.urlopen",
                               side_effect=AssertionError("network used")):
                for fetch in (False, True):
                    with self.assertRaises(earth_source.SourceHashError):
                        build_waterways.load_rivers(data_dir, fetch=fetch)
            self.assertEqual(zip_path.read_bytes(), corrupt)

            empty = root / "empty"
            empty.mkdir()
            with mock.patch.object(
                    build_waterways, "MANIFEST_PATH", manifest), \
                    mock.patch("urllib.request.urlopen",
                               side_effect=AssertionError("network used")):
                with self.assertRaises(FileNotFoundError):
                    build_waterways.load_rivers(empty)
            self.assertEqual(list(empty.iterdir()), [])

            fill = root / "fill"
            fill.mkdir()
            with mock.patch.object(
                    build_waterways, "MANIFEST_PATH", manifest), \
                    mock.patch("urllib.request.urlopen",
                               return_value=io.BytesIO(good_bytes)) as urlopen:
                fetched = build_waterways.load_rivers(fill, fetch=True)
            self.assertEqual(fetched[0]["name"], "Good")
            self.assertEqual(urlopen.call_count, 1)
            self.assertIsNotNone(urlopen.call_args.kwargs.get("timeout"))
            target = fill / "ne_10m_rivers_lake_centerlines.zip"
            self.assertEqual(target.read_bytes(), good_bytes)
            with mock.patch.object(
                    build_waterways, "MANIFEST_PATH", manifest), \
                    mock.patch("urllib.request.urlopen",
                               side_effect=AssertionError("network used")):
                self.assertEqual(
                    build_waterways.load_rivers(fill, fetch=True), fetched)

            bad = root / "bad"
            bad.mkdir()
            with mock.patch.object(
                    build_waterways, "MANIFEST_PATH", manifest), \
                    mock.patch("urllib.request.urlopen",
                               return_value=io.BytesIO(b"bad download")):
                with self.assertRaises(earth_source.SourceHashError):
                    build_waterways.load_rivers(bad, fetch=True)
            self.assertEqual(list(bad.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
