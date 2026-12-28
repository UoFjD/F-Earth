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
from shapely.geometry import Polygon, box, mapping

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import earth_source  # noqa: E402
import vector_coast  # noqa: E402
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


def make_dual_fixture(data_dir, land50_parts, lake50_parts,
                      land10_parts, lake10_parts):
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    files = {
        ("land", "50"): (data_dir / "ne_50m_land.zip", "land", land50_parts),
        ("lakes", "50"): (data_dir / "ne_50m_lakes.zip", "lakes", lake50_parts),
        ("land", "10"): (data_dir / "ne_10m_land.zip", "land", land10_parts),
        ("lakes", "10"): (data_dir / "ne_10m_lakes.zip", "lakes", lake10_parts),
    }
    hashes = {}
    for key, (path, layer, features) in files.items():
        write_shapefile_zip(path, layer, features)
        hashes[key] = earth_source.sha256_file(path)
    manifests = {}
    for scale in ("50", "10"):
        manifest = {
            "dataset": f"synthetic {scale}m fixture",
            "terms_url": "https://example.invalid/terms",
            "layers": {
                layer: {
                    "version": f"fixture-{scale}-{layer}",
                    "url": f"https://example.invalid/ne_{scale}m_{layer}.zip",
                    "filename": f"ne_{scale}m_{layer}.zip",
                    "sha256": hashes[(layer, scale)],
                    "aliases": [],
                }
                for layer in ("land", "lakes")
            },
        }
        path = data_dir / f"sources-{scale}m.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        manifests[scale] = path
    return manifests["50"], manifests["10"]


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


    def test_playable_model_protects_islands_both_inputs_and_determinism(self):
        big = box(0, 0, 2, 2)
        lake50 = box(0.5, 0.5, 1.0, 1.0)
        small_drop = box(2.05, 0.0, 2.15, 0.1)
        remote = box(10, 10, 10.1, 10.1)
        holed = Polygon(
            [(2.05, 1.0), (2.19, 1.0), (2.19, 1.15), (2.05, 1.15)],
            [[(2.1, 1.05), (2.1, 1.07), (2.12, 1.07), (2.12, 1.05)]])
        seam_big = box(178.5, 0, 179.5, 2)
        seam_small = box(179.9, 0, 180, 0.2)
        land50 = [("Land", geom) for geom in
                  (big, small_drop, remote, holed, seam_big, seam_small)]
        lakes50 = [("Lake", lake50)]
        land10 = [("Land", big), ("Land", remote)]
        lakes10 = [
            ("Lake", box(1.2, 1.2, 1.4, 1.4)),
            ("Lake", box(1.9, 1.9, 2.1, 2.1)),
        ]
        with tempfile.TemporaryDirectory() as work:
            data_dir = Path(work) / "data"
            manifest50, manifest10 = make_dual_fixture(
                data_dir, land50, lakes50, land10, lakes10)
            raw50 = vector_coast.build_geometry(
                [geom for _, geom in land50],
                [geom for _, geom in lakes50], tolerance=0.0)
            filtered, removed = vector_model._drop_small_islands(raw50)
            self.assertEqual(removed, 1)
            filtered_bounds = [part.bounds for part in
                               vector_model._geometry_parts(filtered)]
            self.assertEqual(len(filtered_bounds), 5)
            self.assertTrue(any(part.interiors for part in
                                vector_model._geometry_parts(filtered)))
            self.assertTrue(any(bounds[2] == 180.0
                                for bounds in filtered_bounds))
            before_bytes = {
                path.name: path.read_bytes()
                for path in data_dir.glob("ne_*m_*.zip")
            }
            with mock.patch.object(
                    vector_model, "MANIFEST_PATH", manifest50), \
                    mock.patch.object(
                        vector_model, "MANIFEST_10M_PATH", manifest10), \
                    mock.patch.object(
                        vector_model.fit_earth, "fit_sdf",
                        side_effect=fake_fit_sdf), \
                    mock.patch("urllib.request.urlopen",
                               side_effect=AssertionError("network used")):
                first = vector_model.build_playable_model(data_dir)
                second = vector_model.build_playable_model(
                    data_dir, fetch=True)
            self.assertEqual(
                {path.name: path.read_bytes()
                 for path in data_dir.glob("ne_*m_*.zip")},
                before_bytes)
            self.assertEqual(set(first), {
                "width", "height", "count", "vector_edges",
                "coarse_terms", "digest", "sign_error", "field", "detail"})
            self.assertEqual(set(first["detail"]), {
                "removed_islands", "added_lakes", "eligible_pairs",
                "accepted_pairs", "added_edges", "rejections"})
            self.assertEqual(first["detail"]["removed_islands"], 1)
            self.assertEqual(first["detail"]["added_lakes"], 1)
            self.assertGreaterEqual(
                first["detail"]["accepted_pairs"], 0)
            self.assertEqual(first["detail"], second["detail"])
            self.assertEqual(first["digest"], second["digest"])
            self.assertEqual(first["vector_edges"], second["vector_edges"])
            np.testing.assert_array_equal(first["field"], second["field"])
            json.dumps(first["detail"], sort_keys=True)
            edge_xs = {coord for x0, _, x1, _ in first["vector_edges"]
                       for coord in (x0, x1)}
            self.assertTrue(any(abs(value - 10.0) < 0.2 or
                                abs(value - 10.1) < 0.2
                                for value in edge_xs))
            self.assertTrue(any(abs(abs(value) - 180.0) < 1e-9
                                for value in edge_xs))

    def test_playable_model_restores_banks_and_shares_legacy_finalization(self):
        low_main = box(-0.5, 0.3, 0.32, 0.7)
        low_island = box(0.57, 0.3, 0.9, 0.7)
        high_main = box(-0.5, 0.3, 0.42, 0.7)
        high_island = box(0.47, 0.3, 0.9, 0.7)
        with tempfile.TemporaryDirectory() as work:
            data_dir = Path(work) / "data"
            manifest50, manifest10 = make_dual_fixture(
                data_dir,
                [("Land", low_main), ("Land", low_island)],
                [("Lake", box(5, 5, 5.1, 5.1))],
                [("Land", high_main), ("Land", high_island)],
                [("Lake", box(5, 5, 5.1, 5.1))])
            with mock.patch.object(
                    vector_model, "MANIFEST_PATH", manifest50), \
                    mock.patch.object(
                        vector_model, "MANIFEST_10M_PATH", manifest10), \
                    mock.patch.object(
                        vector_model.fit_earth, "fit_sdf",
                        side_effect=fake_fit_sdf), \
                    mock.patch("urllib.request.urlopen",
                               side_effect=AssertionError("network used")):
                legacy = vector_model.build_vector_model(data_dir)
                playable = vector_model.build_playable_model(data_dir)
            self.assertEqual(set(legacy), {
                "width", "height", "count", "vector_edges",
                "coarse_terms", "digest", "sign_error", "field"})
            self.assertGreaterEqual(
                playable["detail"]["eligible_pairs"], 1)
            self.assertGreaterEqual(
                playable["detail"]["accepted_pairs"], 1)
            self.assertEqual(set(playable["detail"]), {
                "removed_islands", "added_lakes", "eligible_pairs",
                "accepted_pairs", "added_edges", "rejections"})
            self.assertEqual(playable["width"], 4096)
            self.assertEqual(playable["height"], 2048)
            # Legacy output remains deterministic and unchanged in schema.
            again = None
            with mock.patch.object(
                    vector_model, "MANIFEST_PATH", manifest50), \
                    mock.patch.object(
                        vector_model.fit_earth, "fit_sdf",
                        side_effect=fake_fit_sdf):
                again = vector_model.build_vector_model(data_dir)
            self.assertEqual(legacy["digest"], again["digest"])
            self.assertEqual(legacy["vector_edges"], again["vector_edges"])
            np.testing.assert_array_equal(legacy["field"], again["field"])

    def test_playable_caps_and_budget_validation(self):
        low_main = box(-0.5, 0.3, 0.32, 0.7)
        low_island = box(0.57, 0.3, 0.9, 0.7)
        high_main = box(-0.5, 0.3, 0.42, 0.7)
        high_island = box(0.47, 0.3, 0.9, 0.7)
        with tempfile.TemporaryDirectory() as work:
            data_dir = Path(work) / "data"
            manifest50, manifest10 = make_dual_fixture(
                data_dir,
                [("Land", low_main), ("Land", low_island)],
                [("Lake", box(5, 5, 5.1, 5.1))],
                [("Land", high_main), ("Land", high_island)],
                [("Lake", box(5, 5, 5.1, 5.1))])
            with mock.patch.object(
                    vector_model, "MANIFEST_PATH", manifest50), \
                    mock.patch.object(
                        vector_model, "MANIFEST_10M_PATH", manifest10), \
                    mock.patch.object(
                        vector_model.fit_earth, "fit_sdf",
                        side_effect=fake_fit_sdf), \
                    mock.patch.object(
                        vector_model.vector_detail, "restore_banks",
                        wraps=vector_model.vector_detail.restore_banks
                    ) as restore_mock:
                vector_model.build_playable_model(data_dir)
            call = restore_mock.call_args
            self.assertEqual(call.kwargs["min_area"], 0.03)
            self.assertEqual(call.kwargs["max_gap"], 0.08)
            self.assertLessEqual(call.kwargs["max_added"], 600)
            self.assertEqual(call.kwargs["max_added"], 600)

            many = [(0.0, 0.0, 1.0, 1.0)] * 19000
            with mock.patch.object(
                    vector_model, "MANIFEST_PATH", manifest50), \
                    mock.patch.object(
                        vector_model, "MANIFEST_10M_PATH", manifest10), \
                    mock.patch.object(
                        vector_model.fit_earth, "fit_sdf",
                        side_effect=fake_fit_sdf), \
                    mock.patch.object(
                        vector_model.vector_coast, "winding_edges",
                        side_effect=[many, [(0.0, 0.0, 0.0, 1.0)]]) as                     edges_mock, \
                    mock.patch.object(
                        vector_model.vector_detail, "restore_banks",
                        return_value=(low_main, {
                            "eligible_pairs": 0, "accepted_pairs": 0,
                            "added_edges": 0, "rejections": {}})
                    ) as restore_budget:
                result = vector_model.build_playable_model(data_dir)
            self.assertEqual(
                restore_budget.call_args.kwargs["max_added"], 455)
            self.assertEqual(result["count"], 1)
            self.assertEqual(edges_mock.call_count, 2)

            too_many = [(0.0, 0.0, 1.0, 1.0)] * 19456
            with mock.patch.object(
                    vector_model, "MANIFEST_PATH", manifest50), \
                    mock.patch.object(
                        vector_model, "MANIFEST_10M_PATH", manifest10), \
                    mock.patch.object(
                        vector_model.vector_coast, "winding_edges",
                        return_value=too_many), \
                    mock.patch.object(
                        vector_model.vector_detail, "restore_banks") as                     restore_not_called:
                with self.assertRaises(ValueError):
                    vector_model.build_playable_model(data_dir)
                restore_not_called.assert_not_called()

if __name__ == "__main__":
    unittest.main()
