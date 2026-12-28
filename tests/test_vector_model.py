import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from zipfile import ZIP_DEFLATED, ZipFile

import fiona
import numpy as np
import shapely as sh
from shapely.geometry import box, mapping

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import earth_source  # noqa: E402
import vector_model  # noqa: E402


def write_shapefile_zip(zip_path, layer, features):
    zip_path = Path(zip_path)
    with tempfile.TemporaryDirectory() as work:
        shp_path = Path(work) / f"{layer}.shp"
        schema = {"geometry": "Polygon", "properties": {"featurecla": "str"}}
        with fiona.open(shp_path, "w", driver="ESRI Shapefile",
                        schema=schema, crs="EPSG:4326") as dst:
            for featurecla, geometry in features:
                dst.write({
                    "geometry": mapping(geometry),
                    "properties": {"featurecla": featurecla},
                })
        with ZipFile(zip_path, "w", ZIP_DEFLATED) as archive:
            for path in sorted(Path(work).iterdir()):
                archive.write(path, arcname=path.name)


def make_fixture(data_dir, land_geometry=None, lake_geometry=None):
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    if land_geometry is None:
        land_geometry = sh.Polygon([
            (0, 0), (20, 0), (30, 15), (10, 25), (0, 15)])
    if lake_geometry is None:
        lake_geometry = box(8, 8, 14, 14)
    land_zip = data_dir / "ne_50m_land.zip"
    lake_zip = data_dir / "ne_50m_lakes.zip"
    write_shapefile_zip(land_zip, "land", [("Land", land_geometry)])
    write_shapefile_zip(lake_zip, "lakes", [("Lake", lake_geometry)])
    manifest = {
        "dataset": "synthetic 50m fixture",
        "terms_url": "https://example.invalid/terms",
        "layers": {
            "land": {
                "version": "fixture-land",
                "url": "https://example.invalid/ne_50m_land.zip",
                "filename": "ne_50m_land.zip",
                "sha256": earth_source.sha256_file(land_zip),
                "aliases": [],
            },
            "lakes": {
                "version": "fixture-lakes",
                "url": "https://example.invalid/ne_50m_lakes.zip",
                "filename": "ne_50m_lakes.zip",
                "sha256": earth_source.sha256_file(lake_zip),
                "aliases": [],
            },
        },
    }
    manifest_path = data_dir / "sources-50m.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return manifest_path, land_zip, lake_zip


def fake_fit_sdf(mask, *, terms, iterations):
    if mask.dtype != np.uint8:
        raise AssertionError("coarse fit mask must be uint8")
    if (terms, iterations) != (544, 20):
        raise AssertionError("unexpected coarse fit settings")
    return {
        "coarse_terms": [
            (128, 0, 0, 2.0),
            (128, 0, 1, 0.25),
        ],
    }


class VectorModelTests(unittest.TestCase):
    def test_manifest_schema_and_approved_50m_inputs(self):
        manifest = earth_source.load_manifest(vector_model.MANIFEST_PATH)
        self.assertEqual(set(manifest["layers"]), {"land", "lakes"})
        land = manifest["layers"]["land"]
        lakes = manifest["layers"]["lakes"]
        self.assertEqual(land["version"], "4.1.0")
        self.assertEqual(lakes["version"], "5.0.0")
        self.assertEqual(
            land["url"],
            "https://naturalearth.s3.amazonaws.com/50m_physical/ne_50m_land.zip")
        self.assertEqual(
            lakes["url"],
            "https://naturalearth.s3.amazonaws.com/50m_physical/ne_50m_lakes.zip")
        self.assertEqual(
            land["sha256"],
            "0b8e670cf80dce9cbebe2a193bc44ba5602758c22e1fa603980553646d7ff162")
        self.assertEqual(
            lakes["sha256"],
            "f28d42c286d96b57a17aac2cbeb432f8c65532c20063495711fbc64e24666df3")
        self.assertEqual(land["filename"], "ne_50m_land.zip")
        self.assertEqual(lakes["filename"], "ne_50m_lakes.zip")
        self.assertEqual(land["aliases"], [])
        self.assertEqual(lakes["aliases"], [])

    def test_synthetic_vector_model_accounting_and_repeatability(self):
        with tempfile.TemporaryDirectory() as work:
            data_dir = Path(work) / "data"
            manifest_path, land_zip, lake_zip = make_fixture(data_dir)
            land_before = land_zip.read_bytes()
            lake_before = lake_zip.read_bytes()
            with mock.patch.object(
                    vector_model, "MANIFEST_PATH", manifest_path), \
                    mock.patch.object(
                        vector_model.fit_earth, "fit_sdf",
                        side_effect=fake_fit_sdf) as fit_mock, \
                    mock.patch("urllib.request.urlopen",
                               side_effect=AssertionError("network used")):
                first = vector_model.build_vector_model(data_dir)
                second = vector_model.build_vector_model(
                    data_dir, fetch=True)
            self.assertEqual(fit_mock.call_count, 2)
            self.assertEqual(land_zip.read_bytes(), land_before)
            self.assertEqual(lake_zip.read_bytes(), lake_before)
            self.assertEqual(set(first), {
                "width", "height", "count", "vector_edges",
                "coarse_terms", "digest", "sign_error", "field"})
            self.assertEqual((first["width"], first["height"]), (4096, 2048))
            self.assertEqual(first["count"], len(first["vector_edges"]))
            self.assertGreater(first["count"], 0)
            self.assertEqual(first["coarse_terms"],
                             [(128, 0, 0, 2.0), (128, 0, 1, 0.25)])
            self.assertRegex(first["digest"], r"^[0-9a-f]{64}$")
            self.assertEqual(first["field"].dtype, np.float32)
            self.assertEqual(first["field"].shape, (2048, 4096))
            self.assertTrue(np.all(np.abs(first["field"]) == 1.0))
            self.assertGreaterEqual(first["sign_error"], 0.0)
            self.assertLessEqual(first["sign_error"], 1.0)
            self.assertEqual(first["vector_edges"], second["vector_edges"])
            self.assertEqual(first["count"], second["count"])
            self.assertEqual(first["digest"], second["digest"])
            self.assertEqual(first["coarse_terms"], second["coarse_terms"])
            self.assertEqual(first["sign_error"], second["sign_error"])
            np.testing.assert_array_equal(first["field"], second["field"])

    def test_coastal_detail_is_independent_of_raster_changes(self):
        with tempfile.TemporaryDirectory() as work:
            data_dir = Path(work) / "data"
            manifest_path, _, _ = make_fixture(data_dir)
            zeros = np.zeros((2048, 4096), dtype=bool)
            with mock.patch.object(
                    vector_model, "MANIFEST_PATH", manifest_path), \
                    mock.patch.object(
                        vector_model.fit_earth, "fit_sdf",
                        side_effect=fake_fit_sdf):
                baseline = vector_model.build_vector_model(data_dir)
                with mock.patch.object(
                        vector_model, "_rasterize_geometry",
                        return_value=zeros):
                    changed = vector_model.build_vector_model(data_dir)
            self.assertEqual(changed["vector_edges"], baseline["vector_edges"])
            self.assertEqual(changed["count"], baseline["count"])
            self.assertEqual(changed["digest"], baseline["digest"])
            self.assertEqual(changed["sign_error"], 0.0)
            np.testing.assert_array_equal(changed["field"], -np.ones(
                (2048, 4096), dtype=np.float32))

    def test_budget_rejection_happens_before_fitting_or_rasterizing(self):
        with tempfile.TemporaryDirectory() as work:
            data_dir = Path(work) / "data"
            manifest_path, _, _ = make_fixture(data_dir)
            too_many = [(0.0, 0.0, 1.0, 1.0)] * (20000 - 544)
            with mock.patch.object(
                    vector_model, "MANIFEST_PATH", manifest_path), \
                    mock.patch.object(
                        vector_model, "_load_parts",
                        return_value=([], [])), \
                    mock.patch.object(
                        vector_model.vector_coast, "build_geometry",
                        return_value=object()), \
                    mock.patch.object(
                        vector_model.vector_coast, "winding_edges",
                        return_value=too_many), \
                    mock.patch.object(
                        vector_model, "_rasterize_geometry") as raster, \
                    mock.patch.object(
                        vector_model.fit_earth, "fit_sdf") as fit_mock:
                with self.assertRaises(ValueError):
                    vector_model.build_vector_model(data_dir)
                fit_mock.assert_not_called()
                raster.assert_not_called()

    def test_mixed_cache_hash_mismatch_and_fetch_offline_behavior(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            data_dir = root / "data"
            manifest_path, land_zip, lake_zip = make_fixture(data_dir)
            shutil_copies = {
                data_dir / "ne_10m_land.zip": b"stale 10m land",
                data_dir / "ne_10m_lakes.zip": b"stale 10m lakes",
            }
            for path, content in shutil_copies.items():
                path.write_bytes(content)
            with mock.patch.object(
                    vector_model, "MANIFEST_PATH", manifest_path), \
                    mock.patch.object(
                        vector_model.fit_earth, "fit_sdf",
                        side_effect=fake_fit_sdf), \
                    mock.patch("urllib.request.urlopen",
                               side_effect=AssertionError("network used")):
                model = vector_model.build_vector_model(data_dir)
                self.assertGreater(model["count"], 0)

            bad_hash_manifest = json.loads(manifest_path.read_text())
            bad_hash_manifest["layers"]["land"]["sha256"] = "0" * 64
            bad_manifest_path = data_dir / "bad-manifest.json"
            bad_manifest_path.write_text(json.dumps(bad_hash_manifest))
            before = land_zip.read_bytes()
            with mock.patch.object(
                    vector_model, "MANIFEST_PATH", bad_manifest_path), \
                    mock.patch("urllib.request.urlopen",
                               side_effect=AssertionError("network used")):
                with self.assertRaises(earth_source.SourceHashError):
                    vector_model.build_vector_model(data_dir)
            self.assertEqual(land_zip.read_bytes(), before)

            only_10m = root / "only-10m"
            only_10m.mkdir()
            (only_10m / "ne_10m_land.zip").write_bytes(b"10m only")
            (only_10m / "ne_10m_lakes.zip").write_bytes(b"10m only")
            with mock.patch.object(
                    vector_model, "MANIFEST_PATH", manifest_path), \
                    mock.patch("urllib.request.urlopen",
                               side_effect=AssertionError("network used")):
                with self.assertRaises(FileNotFoundError):
                    vector_model.build_vector_model(only_10m)

            only_50m = root / "only-50m"
            only_50m.mkdir()
            (only_50m / "ne_50m_land.zip").write_bytes(b"50m only")
            (only_50m / "ne_50m_lakes.zip").write_bytes(b"50m only")
            ten_manifest = {
                "dataset": "10m fixture",
                "layers": {
                    "land": {
                        "version": "x", "url": "https://example.invalid/l",
                        "filename": "ne_10m_land.zip", "sha256": "1" * 64,
                    },
                    "lakes": {
                        "version": "x", "url": "https://example.invalid/k",
                        "filename": "ne_10m_lakes.zip", "sha256": "2" * 64,
                    },
                },
            }
            ten_path = root / "ten.json"
            ten_path.write_text(json.dumps(ten_manifest))
            with mock.patch.object(
                    earth_source, "MANIFEST_PATH", ten_path), \
                    mock.patch("urllib.request.urlopen",
                               side_effect=AssertionError("network used")):
                with self.assertRaises(FileNotFoundError):
                    earth_source.build_raw_mask(only_50m, 8)


if __name__ == "__main__":
    unittest.main()
