import contextlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock
from zipfile import ZIP_DEFLATED, ZipFile

import fiona
import numpy as np
import shapely as sh
from scipy.ndimage import distance_transform_edt
from shapely.geometry import box, mapping

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import earth_source  # noqa: E402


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


def tiled_signed_reference(mask, radius):
    land = np.asarray(mask, dtype=bool)
    height, width = land.shape
    if land.all():
        return np.full((height, width), float(radius), dtype=np.float32)
    if not land.any():
        return np.full((height, width), -float(radius), dtype=np.float32)
    copies = max(1, (radius + width - 1) // width)
    tiled = np.tile(land, (1, 2 * copies + 1))
    offset = copies * width
    d_land = distance_transform_edt(tiled)[:, offset:offset + width]
    d_water = distance_transform_edt(~tiled)[:, offset:offset + width]
    signed = np.where(land, d_land.astype(np.float32),
                      -d_water.astype(np.float32))
    np.clip(signed, -radius, radius, out=signed)
    return signed.astype(np.float32)


class EarthSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.data_dir = Path(cls.tmp.name)
        land_features = [
            ("Land", box(-180, 0, 0, 90)),
            ("Null island", box(-30, -30, 30, 30)),
            (None, box(90, -90, 180, 0)),
            ("Land", box(10, -80, 35, -55)),
        ]
        lake = sh.geometry.polygon.orient(sh.Polygon(
            [(-180, 0), (0, 0), (0, 90), (-180, 90), (-180, 0)],
            [[(-170, 10), (-145, 10), (-145, 80), (-170, 80), (-170, 10)]],
        ), 1.0)
        lake_features = [("Lake", lake)]

        land_zip = cls.data_dir / "ne_10m_land.zip"
        lake_zip = cls.data_dir / "ne_10m_lakes.zip"
        write_shapefile_zip(land_zip, "land", land_features)
        write_shapefile_zip(lake_zip, "lakes", lake_features)

        manifest = {
            "dataset": "fixture",
            "layers": {
                "land": {
                    "version": "fixture",
                    "url": "https://example.invalid/ne_10m_land.zip",
                    "filename": "ne_10m_land.zip",
                    "sha256": earth_source.sha256_file(land_zip),
                },
                "lakes": {
                    "version": "fixture",
                    "url": "https://example.invalid/ne_10m_lakes.zip",
                    "filename": "ne_10m_lakes.zip",
                    "sha256": earth_source.sha256_file(lake_zip),
                },
            },
        }
        cls.manifest_path = cls.data_dir / "sources.json"
        cls.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        cls.expected_fixture = np.zeros((4, 8), dtype=bool)
        cls.expected_fixture[0:2, 0] = True
        cls.expected_fixture[2:4, 6:8] = True

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def patched_manifest(self):
        return mock.patch.object(earth_source, "MANIFEST_PATH", self.manifest_path)

    def test_clean_land_all_water_and_all_land(self):
        water = np.zeros((4, 8), dtype=bool)
        np.testing.assert_array_equal(earth_source.clean_land(water), water)
        self.assertEqual(earth_source.clean_land(water).dtype, np.bool_)

        land = np.ones((4, 8), dtype=bool)
        np.testing.assert_array_equal(earth_source.clean_land(land), land)

    def test_clean_land_groups_seam_and_poles(self):
        mask = np.zeros((5, 8), dtype=bool)
        isolated = [(2, 4), (0, 5), (4, 4)]
        groups = [
            (0, 0), (0, 7),          # cross-seam horizontal pair
            (1, 1), (1, 2),          # horizontal pair
            (3, 1), (4, 2),          # diagonal pair
            (3, 6), (4, 6),          # vertical pair at the south pole
        ]
        for row, col in isolated + groups:
            mask[row, col] = True
        original = mask.copy()
        cleaned = earth_source.clean_land(mask)
        expected = np.zeros_like(mask)
        for row, col in groups:
            expected[row, col] = True
        np.testing.assert_array_equal(cleaned, expected)
        np.testing.assert_array_equal(mask, original)
        for row, col in isolated:
            self.assertFalse(cleaned[row, col])

    def test_clean_land_never_removes_one_pixel_water(self):
        mask = np.ones((4, 8), dtype=bool)
        mask[2, 3] = False
        cleaned = earth_source.clean_land(mask)
        self.assertFalse(cleaned[2, 3])
        expected = mask.copy()
        np.testing.assert_array_equal(cleaned, expected)

    def test_signed_distance_all_land_and_all_water(self):
        land = earth_source.signed_distance(np.ones((3, 5), dtype=bool), 3)
        self.assertEqual(land.dtype, np.float32)
        np.testing.assert_array_equal(land, np.full((3, 5), 3.0, dtype=np.float32))

        water = earth_source.signed_distance(np.zeros((3, 5), dtype=bool), 3)
        self.assertEqual(water.dtype, np.float32)
        np.testing.assert_array_equal(water, np.full((3, 5), -3.0, dtype=np.float32))

    def test_signed_distance_wraps_longitude_and_clips(self):
        mask = np.zeros((2, 8), dtype=bool)
        mask[:, 0] = True
        sdf = earth_source.signed_distance(mask, radius=2)
        expected_row = np.array([1, -1, -2, -2, -2, -2, -2, -1], dtype=np.float32)
        np.testing.assert_array_equal(sdf[0], expected_row)
        np.testing.assert_array_equal(sdf[1], expected_row)

    def test_signed_distance_does_not_wrap_latitude(self):
        mask = np.zeros((4, 8), dtype=bool)
        mask[0, 0] = True
        sdf = earth_source.signed_distance(mask, radius=8)
        self.assertEqual(sdf[0, 0], 1.0)
        self.assertEqual(sdf[1, 0], -1.0)
        self.assertEqual(sdf[0, 7], -1.0)
        self.assertAlmostEqual(float(sdf[0, 6]), -2.0)
        self.assertAlmostEqual(float(sdf[3, 0]), -3.0)
        self.assertAlmostEqual(float(sdf[3, 7]), -np.sqrt(10.0), places=5)

    def test_invalid_polygon_is_repaired(self):
        bowtie = sh.Polygon([(0, 0), (2, 2), (0, 2), (2, 0), (0, 0)])
        self.assertFalse(bowtie.is_valid)
        parts = earth_source._polygon_parts(bowtie)
        self.assertTrue(parts)
        self.assertTrue(all(part.is_valid and part.geom_type == "Polygon"
                            for part in parts))
        self.assertAlmostEqual(sum(part.area for part in parts), 2.0)

    def test_signed_distance_matches_tiled_reference_across_blocks(self):
        rng = np.random.default_rng(20261228)
        cases = [
            (rng.random((17, 13)) < 0.35, 8),
            (rng.random((11, 7)) < 0.25, 5),
            (rng.random((9, 3)) < 0.4, 8),
            (rng.random((5, 2)) < 0.5, 8),
            (rng.random((1, 7)) < 0.4, 8),
            (rng.random((2, 1)) < 0.5, 5),
        ]
        for mask, radius in cases:
            original = mask.copy()
            reference = tiled_signed_reference(mask, radius)
            for block_rows in (1, 2, 3, 5, mask.shape[0] + 4):
                result = earth_source.signed_distance(
                    mask, radius, block_rows=block_rows)
                self.assertEqual(result.shape, mask.shape)
                self.assertEqual(result.dtype, np.float32)
                np.testing.assert_array_equal(mask, original)
                np.testing.assert_array_equal(result, reference)

    def test_signed_distance_homogeneous_blocks_have_no_phantom_exterior(self):
        mask = np.zeros((21, 5), dtype=bool)
        mask[10, 2] = True
        reference = tiled_signed_reference(mask, 3)
        result = earth_source.signed_distance(mask, 3, block_rows=1)
        np.testing.assert_array_equal(result, reference)
        np.testing.assert_array_equal(result[:8], -3.0)
        np.testing.assert_array_equal(result[-8:], -3.0)

        land = np.ones((21, 5), dtype=bool)
        land[10, 2] = False
        reference = tiled_signed_reference(land, 3)
        result = earth_source.signed_distance(land, 3, block_rows=1)
        np.testing.assert_array_equal(result, reference)
        np.testing.assert_array_equal(result[:8], 3.0)
        np.testing.assert_array_equal(result[-8:], 3.0)

    def test_signed_distance_validates_parameters(self):
        mask = np.zeros((3, 5), dtype=bool)
        mask[0, 0] = True
        for bad_mask in (np.zeros(5, dtype=bool), np.zeros((0, 5), dtype=bool),
                         np.zeros((3, 0), dtype=bool),
                         np.zeros((2, 2, 2), dtype=bool)):
            with self.assertRaises(ValueError):
                earth_source.signed_distance(bad_mask)
        for bad_radius in (0, -2, 1.5, True, "2"):
            with self.assertRaises(ValueError):
                earth_source.signed_distance(mask, bad_radius)
        for bad_rows in (0, -1, 1.5, True, "2"):
            with self.assertRaises(ValueError):
                earth_source.signed_distance(mask, 2, block_rows=bad_rows)
        positional = earth_source.signed_distance(mask, np.int64(2))
        keyword = earth_source.signed_distance(
            mask, np.int64(2), block_rows=np.int64(2))
        np.testing.assert_array_equal(positional, keyword)

    def test_build_raw_mask_is_before_speck_cleaning(self):
        with self.patched_manifest():
            raw = earth_source.build_raw_mask(self.data_dir, 8)
            cleaned = earth_source.build_mask(self.data_dir, 8)
        expected_raw = self.expected_fixture.copy()
        expected_raw[3, 4] = True
        self.assertEqual(raw.dtype, np.bool_)
        self.assertEqual(raw.shape, (4, 8))
        np.testing.assert_array_equal(raw, expected_raw)
        self.assertTrue(raw[3, 4])
        self.assertFalse(cleaned[3, 4])
        np.testing.assert_array_equal(cleaned, earth_source.clean_land(raw))
        with self.patched_manifest():
            np.testing.assert_array_equal(
                earth_source.build_raw_mask(self.data_dir, 8), raw)
        for width in (0, 1, 3, 12, -4, True):
            with self.assertRaises(ValueError):
                earth_source.build_raw_mask(self.data_dir, width)

    def test_build_mask_deterministic_fixture(self):
        with self.patched_manifest():
            first = earth_source.build_mask(self.data_dir, 8)
            second = earth_source.build_mask(self.data_dir, 8)
        self.assertEqual(first.dtype, np.bool_)
        self.assertEqual(first.shape, (4, 8))
        np.testing.assert_array_equal(first, self.expected_fixture)
        np.testing.assert_array_equal(first, second)

        # The docs workflow uses short archive names; accept those too.
        with tempfile.TemporaryDirectory() as work:
            for layer in ("land", "lakes"):
                shutil.copy(self.data_dir / f"ne_10m_{layer}.zip",
                            Path(work) / f"{layer}.zip")
            with self.patched_manifest():
                alias = earth_source.build_mask(work, 8)
        np.testing.assert_array_equal(alias, self.expected_fixture)

    def test_build_mask_rejects_non_power_of_two_width(self):
        for width in (0, 1, 3, 12, -4):
            with self.assertRaises(ValueError):
                earth_source.build_mask(self.data_dir, width)

    def test_hash_mismatch_is_rejected_without_overwrite(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            for layer in ("land", "lakes"):
                shutil.copy(self.data_dir / f"ne_10m_{layer}.zip",
                            root / f"ne_10m_{layer}.zip")
            corrupt = root / "ne_10m_land.zip"
            with corrupt.open("ab") as handle:
                handle.write(b"corrupt")
            before = corrupt.read_bytes()
            with self.patched_manifest():
                with self.assertRaises(earth_source.SourceHashError):
                    earth_source.build_mask(root, 8)
                with mock.patch("urllib.request.urlopen",
                                side_effect=AssertionError("network used")):
                    with self.assertRaises(earth_source.SourceHashError):
                        earth_source.fetch_missing_layers(root)
            self.assertEqual(corrupt.read_bytes(), before)
            self.assertFalse((root / "ne_10m_land.zip.part").exists())

    def test_fetch_downloads_missing_with_sha_verification(self):
        land_bytes = (self.data_dir / "ne_10m_land.zip").read_bytes()
        lake_bytes = (self.data_dir / "ne_10m_lakes.zip").read_bytes()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "fresh"
            responses = [io.BytesIO(land_bytes), io.BytesIO(lake_bytes)]
            with self.patched_manifest(), \
                    mock.patch("urllib.request.urlopen",
                               side_effect=responses) as urlopen:
                fetched = earth_source.fetch_missing_layers(root)
                self.assertEqual(urlopen.call_count, 2)
                for call in urlopen.call_args_list:
                    self.assertIsNotNone(call.kwargs.get("timeout"))
            self.assertEqual(Path(fetched["land"]).read_bytes(), land_bytes)
            self.assertEqual(Path(fetched["lakes"]).read_bytes(), lake_bytes)
            with self.patched_manifest(), \
                    mock.patch("urllib.request.urlopen",
                               side_effect=AssertionError("should not download")):
                earth_source.build_mask(root, 8)

    def test_fetch_rejects_bad_download_hash(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "fresh"
            with self.patched_manifest(), \
                    mock.patch("urllib.request.urlopen",
                               return_value=io.BytesIO(b"not the archive")):
                with self.assertRaises(earth_source.SourceHashError):
                    earth_source.fetch_missing_layers(root)
            self.assertFalse((root / "ne_10m_land.zip").exists())
            self.assertEqual(list(root.iterdir()), [])

    def test_fetch_preserves_other_partial_download(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "fresh"
            root.mkdir()
            sentinel = root / "ne_10m_land.zip.part"
            sentinel.write_bytes(b"another process partial download")
            with self.patched_manifest(), \
                    mock.patch("urllib.request.urlopen",
                               return_value=io.BytesIO(b"bad download")):
                with self.assertRaises(earth_source.SourceHashError):
                    earth_source.fetch_missing_layers(root)
            self.assertEqual(sentinel.read_bytes(),
                             b"another process partial download")
            self.assertEqual(sorted(path.name for path in root.iterdir()),
                             ["ne_10m_land.zip.part"])

    def test_fetch_does_not_clobber_concurrent_target(self):
        land_bytes = (self.data_dir / "ne_10m_land.zip").read_bytes()
        lake_bytes = (self.data_dir / "ne_10m_lakes.zip").read_bytes()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "fresh"
            target = root / "ne_10m_land.zip"
            created_inode = []

            def fake_urlopen(url, timeout=None):
                self.assertIsNotNone(timeout)
                if url.endswith("ne_10m_land.zip"):
                    with target.open("wb") as handle:
                        handle.write(land_bytes)
                    created_inode.append(target.stat().st_ino)
                    return io.BytesIO(land_bytes)
                return io.BytesIO(lake_bytes)

            with self.patched_manifest(), \
                    mock.patch("urllib.request.urlopen",
                               side_effect=fake_urlopen):
                fetched = earth_source.fetch_missing_layers(root)
            self.assertEqual(created_inode, [target.stat().st_ino])
            self.assertEqual(Path(fetched["land"]), target)
            self.assertEqual(target.read_bytes(), land_bytes)
            self.assertEqual(sorted(path.name for path in root.iterdir()),
                             ["ne_10m_lakes.zip", "ne_10m_land.zip"])

    def test_fetch_rejects_concurrent_mismatched_target(self):
        land_bytes = (self.data_dir / "ne_10m_land.zip").read_bytes()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "fresh"
            target = root / "ne_10m_land.zip"

            def fake_urlopen(url, timeout=None):
                with target.open("wb") as handle:
                    handle.write(b"wrong concurrent target")
                return io.BytesIO(land_bytes)

            with self.patched_manifest(), \
                    mock.patch("urllib.request.urlopen",
                               side_effect=fake_urlopen):
                with self.assertRaises(earth_source.SourceHashError):
                    earth_source.fetch_missing_layers(root)
            self.assertEqual(target.read_bytes(), b"wrong concurrent target")
            self.assertEqual(sorted(path.name for path in root.iterdir()),
                             ["ne_10m_land.zip"])

    def test_cli_writes_sdf_and_reports_coverage_hash(self):
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "earth.npy"
            stdout = io.StringIO()
            with self.patched_manifest(), contextlib.redirect_stdout(stdout):
                status = earth_source.main([
                    "--data", str(self.data_dir), "--width", "8",
                    "--out", str(out),
                ])
            self.assertEqual(status, 0)
            sdf = np.load(out)
            expected = earth_source.signed_distance(self.expected_fixture)
            self.assertEqual(sdf.dtype, np.float32)
            np.testing.assert_array_equal(sdf, expected)
            report = json.loads(stdout.getvalue())
            self.assertAlmostEqual(report["coverage"], 6.0 / 32.0)
            self.assertEqual(report["sha256"], earth_source.sha256_file(out))
            self.assertEqual((report["width"], report["height"]), (8, 4))

    def test_manifest_has_approved_land_and_lakes_only(self):
        manifest = earth_source.load_manifest()
        self.assertEqual(set(manifest["layers"]), {"land", "lakes"})
        self.assertEqual(
            manifest["layers"]["land"]["sha256"],
            "e547d749445eaa0964aba76738090ec88f5e63c4585122170f98c67a7ea922dc",
        )
        self.assertEqual(
            manifest["layers"]["lakes"]["sha256"],
            "0803a06f9c3cb4671d89b68c48b142aad9366ba40f665245e12a913fbc61722a",
        )
        self.assertEqual(
            manifest["layers"]["land"]["url"],
            "https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_land.zip",
        )
        self.assertEqual(
            manifest["layers"]["lakes"]["url"],
            "https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_lakes.zip",
        )


if __name__ == "__main__":
    unittest.main()
