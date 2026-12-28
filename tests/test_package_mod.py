import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import package_mod  # noqa: E402
import numpy as np  # noqa: E402
import vector_coast  # noqa: E402
from PIL import Image  # noqa: E402


def synthetic_model(width=32, height=16):
    fine_terms = [
        (4, 0, 0, 0.5),
        (2, 1, 2, -0.25),
        (1, 0, 1, 0.125),
    ]
    coarse_terms = [
        (4, 0, 0, 1.0),
        (4, 1, 0, -0.5),
    ]
    digest = package_mod.fit_earth.compute_digest(
        width, height, fine_terms, coarse_terms)
    ys, xs = np.mgrid[0:height, 0:width]
    field = (np.sin(xs / width * 2.0 * np.pi)
             + np.cos(ys / height * np.pi) - 0.2).astype(np.float32)
    return {
        "width": width,
        "height": height,
        "count": len(fine_terms),
        "digest": digest,
        "fine_terms": fine_terms,
        "coarse_terms": coarse_terms,
        "field": field,
        "sign_error": 0.125,
    }


def synthetic_m2_model(width=32, height=16):
    model = synthetic_model(width, height)
    ellipses = [
        (True, 10.0, 8.0, 0.15, 0.0, 0.15),
        (False, 20.0, 7.0, 0.2, 0.03, 0.2),
    ]
    model.update({
        "count": len(model["fine_terms"]) + len(ellipses),
        "ellipses": ellipses,
        "digest": hashlib.sha256(b"m2-synthetic-digest").hexdigest(),
        "selection": {
            "requested_ranking": "mlp",
            "effective_ranking": "mlp",
            "fallback": False,
            "fallback_reason": None,
            "candidates": 4,
            "selected": 2,
            "land": 1,
            "water": 1,
            "counts": {"land": 1, "water": 1},
            "rejected": {"conflict": 0, "redundant": 0, "unsafe": 0},
        },
    })
    return model


def synthetic_vector_model(width=32, height=16):
    edges = [
        (0.0, 0.0, 2.0, 1.0),
        (-1.0, -2.0, 3.0, 1.0),
    ]
    coarse_terms = [
        (4, 0, 0, 1.0),
        (4, 1, 0, -0.5),
    ]
    ys, xs = np.mgrid[0:height, 0:width]
    field = (np.sin(xs / width * 2.0 * np.pi)
             + np.cos(ys / height * np.pi) - 0.2).astype(np.float32)
    return {
        "width": width,
        "height": height,
        "count": len(edges),
        "vector_edges": edges,
        "coarse_terms": coarse_terms,
        "digest": hashlib.sha256(b"vector-synthetic-digest").hexdigest(),
        "sign_error": 0.125,
        "field": field,
        "detail": {
            "removed_islands": 1,
            "added_lakes": 2,
            "eligible_pairs": 3,
            "accepted_pairs": 2,
            "added_edges": 4,
            "rejections": {"budget": 1},
        },
    }


def make_fake_repo(root):
    root = Path(root)
    module = root / "f-earth"
    files = {
        "info.json": json.dumps({
            "name": "f-earth",
            "version": "9.9.9",
            "title": "F-Earth Fixture",
            "author": "F-Earth",
            "factorio_version": "2.1",
            "dependencies": ["base >= 2.1.24"],
        }, indent=2) + "\n",
        "settings.lua": "-- fixture settings\n",
        "data.lua": "-- fixture data\n",
        "control.lua": "-- fixture control\n",
        "prototypes/bounds.lua": "return {}\n",
        "prototypes/config.lua": (
            'local config = {}\n'
            'config.version = "9.9.9"\n'
            'return config\n'),
        "prototypes/terrain.lua": "return {}\n",
        "locale/en/f-earth.cfg": "[f-earth]\nfixture=English\n",
        "locale/zh-CN/f-earth.cfg": "[f-earth]\nfixture=中文\n",
    }
    for relative, content in files.items():
        path = module / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    stale_generated = module / "prototypes" / "generated" / "earth.lua"
    stale_generated.parent.mkdir(parents=True, exist_ok=True)
    stale_generated.write_text("-- STALE GENERATED FILE\n", encoding="utf-8")
    (module / "prototypes" / "generated" / "old.lua").write_text(
        "-- stale extra\n", encoding="utf-8")
    cache = module / "__pycache__" / "cache.pyc"
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(b"bytecode")
    (module / "unrelated.txt").write_text("do not package\n", encoding="utf-8")
    (module / "thumbnail.png").write_bytes(b"old thumbnail asset")

    (root / "LICENSE").write_text("FIXTURE LICENSE\n", encoding="utf-8")
    (root / "user-file.txt").write_text("private\n", encoding="utf-8")
    cache_dir = root / "data-src" / "cache"
    cache_dir.mkdir(parents=True)
    (cache_dir / "ne_10m_land.zip").write_bytes(b"cached data")
    (root / "data-src/NOTICE-10m.md").write_text("FIXTURE NOTICE\n", encoding="utf-8")
    (root / "data-src" / "NOTICE-50m.md").write_text(
        "FIXTURE 50M NOTICE\n", encoding="utf-8")
    return root, files["info.json"], stale_generated


def legacy_render_thumbnail(field, size=package_mod.THUMBNAIL_SIZE):
    data = np.asarray(field, dtype=np.float64)
    if data.ndim != 2 or data.size == 0:
        raise ValueError("model field must be a non-empty 2-D array")
    data = np.nan_to_num(data, nan=0.0, posinf=8.0, neginf=-8.0)
    height, width = data.shape
    supersample = 3
    grid = size * supersample
    ys, xs = np.mgrid[0:grid, 0:grid]
    px = ((xs + 0.5) / grid * 2.0 - 1.0) / 0.92
    py = (1.0 - (ys + 0.5) / grid * 2.0) / 0.92
    radius2 = px * px + py * py
    inside = radius2 <= 1.0
    depth = np.sqrt(np.clip(1.0 - radius2, 0.0, 1.0))
    lat0 = np.deg2rad(5.0)
    lon0 = np.deg2rad(155.0)
    cos_lat0, sin_lat0 = np.cos(lat0), np.sin(lat0)
    cos_lon0, sin_lon0 = np.cos(lon0), np.sin(lon0)
    nx, ny, nz = cos_lat0 * cos_lon0, cos_lat0 * sin_lon0, sin_lat0
    ex, ey, ez = -sin_lon0, cos_lon0, 0.0
    ux, uy, uz = -sin_lat0 * cos_lon0, -sin_lat0 * sin_lon0, cos_lat0
    qx = px * ex + py * ux + depth * nx
    qy = px * ey + py * uy + depth * ny
    qz = px * ez + py * uz + depth * nz
    lat = np.arcsin(np.clip(qz, -1.0, 1.0))
    lon = np.arctan2(qy, qx)
    col_f = ((lon / (2.0 * np.pi) + 0.5) * width - 0.5) % width
    row_f = np.clip((0.5 - lat / np.pi) * height - 0.5, 0.0, height - 1.0)
    c0 = np.floor(col_f).astype(np.int64)
    fc = col_f - c0
    c0 %= width
    c1 = (c0 + 1) % width
    r0 = np.floor(row_f).astype(np.int64)
    fr = row_f - r0
    r0 = np.clip(r0, 0, height - 1)
    r1 = np.clip(r0 + 1, 0, height - 1)
    score = (
        (1.0 - fr) * (1.0 - fc) * data[r0, c0]
        + (1.0 - fr) * fc * data[r0, c1]
        + fr * (1.0 - fc) * data[r1, c0]
        + fr * fc * data[r1, c1]
    )
    land = 1.0 / (1.0 + np.exp(-np.clip(score * 2.8, -30.0, 30.0)))
    deep = 1.0 / (1.0 + np.exp(np.clip(score * 2.0, -30.0, 30.0)))
    ocean_deep = np.array([9.0, 32.0, 70.0]) / 255.0
    ocean_shallow = np.array([52.0, 128.0, 168.0]) / 255.0
    ocean = ocean_shallow * (1.0 - deep[..., None]) + ocean_deep * deep[..., None]
    land_low = np.array([58.0, 116.0, 72.0]) / 255.0
    land_high = np.array([164.0, 143.0, 99.0]) / 255.0
    high = 1.0 / (1.0 + np.exp(-np.clip((score - 0.9) * 2.2, -30.0, 30.0)))
    land_rgb = land_low * (1.0 - high[..., None]) + land_high * high[..., None]
    arid = np.exp(-((lat / np.pi * 180.0) / 18.0) ** 2) * 0.18
    land_rgb = (land_rgb * (1.0 - arid[..., None])
                + (np.array([186.0, 158.0, 106.0]) / 255.0) * arid[..., None])
    base = ocean * (1.0 - land[..., None]) + land_rgb * land[..., None]
    light = np.array([-0.45, 0.55, 0.70])
    light /= np.linalg.norm(light)
    diffuse = np.clip(px * light[0] + py * light[1] + depth * light[2],
                      -1.0, 1.0)
    shade = 0.52 + 0.55 * np.maximum(diffuse, 0.0)
    background = np.array([7.0, 11.0, 19.0]) / 255.0
    rgb = np.where(inside[..., None], base * shade[..., None], background)
    rim_distance = np.sqrt(np.maximum(radius2, 0.0))
    glow = np.exp(-((rim_distance - 1.0) / 0.045) ** 2)
    atmosphere = np.array([78.0, 154.0, 214.0]) / 255.0
    rgb = rgb + atmosphere * (glow * 0.42)[..., None]
    pixels = np.rint(np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8)
    image = Image.fromarray(pixels, "RGB").resize(
        (size, size), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=False, compress_level=9)
    return buffer.getvalue()


class PackageModTests(unittest.TestCase):
    def test_thumbnail_is_deterministic_png_with_expected_size(self):
        model = synthetic_model()
        first = package_mod.render_thumbnail(model["field"])
        second = package_mod.render_thumbnail(model["field"])
        self.assertEqual(first, second)
        image = Image.open(io.BytesIO(first))
        self.assertEqual(image.format, "PNG")
        self.assertEqual(image.size, (144, 144))
        self.assertEqual(image.mode, "RGB")

    def test_thumbnail_bounded_nonfinite_and_legacy_equivalence(self):
        tiny = np.array([
            [np.nan, np.inf, -np.inf, 0.0],
            [1.0, -2.5, 3.25, np.nan],
        ], dtype=np.float64)
        for dtype in (np.float32, np.float64):
            field = tiny.astype(dtype)
            self.assertEqual(
                package_mod.render_thumbnail(field, size=20),
                legacy_render_thumbnail(field, size=20))
        rng = np.random.default_rng(1234)
        for dtype in (np.float32, np.float64):
            field = rng.normal(0.0, 2.0, size=(32, 64)).astype(dtype)
            field[0, 0] = np.nan
            field[1, 2] = np.inf
            field[3, 4] = -np.inf
            self.assertEqual(
                package_mod.render_thumbnail(field, size=36),
                legacy_render_thumbnail(field, size=36))

    def test_mismatched_masks_and_staging_failure_preserve_archive(self):
        model = synthetic_m2_model()
        raw_mask = np.zeros((16, 32), dtype=bool)
        raw_mask[4:10, 6:14] = True
        target_mask = raw_mask.copy()
        target_mask[12, 20] = True
        stats = {"raw_land_components": 2, "removed_components": 0}
        with tempfile.TemporaryDirectory() as work:
            fixture_root, _, _ = make_fake_repo(Path(work) / "repo")
            out_dir = Path(work) / "dist"
            report = package_mod.package_m2_model(
                model, out_dir=out_dir, repo_root=fixture_root,
                original_mask=raw_mask, target_mask=target_mask,
                generalization_stats=stats)
            zip_path = Path(report["path"])
            before = zip_path.read_bytes()
            with self.assertRaises(ValueError):
                package_mod.package_m2_model(
                    model, out_dir=out_dir, repo_root=fixture_root,
                    original_mask=np.zeros((4, 4), dtype=bool),
                    target_mask=target_mask,
                    generalization_stats=stats)
            self.assertEqual(zip_path.read_bytes(), before)
            with mock.patch.object(
                    package_mod, "render_thumbnail",
                    side_effect=RuntimeError("staging failure")):
                with self.assertRaises(RuntimeError):
                    package_mod.package_m2_model(
                        model, out_dir=out_dir, repo_root=fixture_root,
                        original_mask=raw_mask, target_mask=target_mask,
                        generalization_stats=stats)
            self.assertEqual(zip_path.read_bytes(), before)

    def test_synthetic_package_layout_exclusions_and_report(self):
        model = synthetic_model()
        with tempfile.TemporaryDirectory() as work:
            fixture_root, info_text, stale_generated = make_fake_repo(
                Path(work) / "repo")
            stale_before = stale_generated.read_bytes()
            out_dir = fixture_root / "dist"
            report = package_mod.package_built_model(
                model, out_dir=out_dir, repo_root=fixture_root)

            root_name = "f-earth_9.9.9"
            zip_path = out_dir / f"{root_name}.zip"
            self.assertEqual(Path(report["path"]), zip_path)
            self.assertEqual(report["version"], "9.9.9")
            self.assertEqual(report["terms"], model["count"])
            self.assertEqual(report["count"], model["count"])
            self.assertAlmostEqual(report["agreement"], 0.875)
            self.assertEqual(report["digest"], model["digest"])
            self.assertEqual(report["sha256"],
                             hashlib.sha256(zip_path.read_bytes()).hexdigest())
            self.assertEqual(sorted(path.name for path in out_dir.iterdir()),
                             [f"{root_name}.zip"])

            expected_relative = {
                "info.json", "settings.lua", "data.lua", "control.lua",
                "prototypes/bounds.lua", "prototypes/config.lua",
                "prototypes/terrain.lua", "locale/en/f-earth.cfg",
                "locale/zh-CN/f-earth.cfg", "prototypes/generated/earth.lua",
                "LICENSE", "NOTICE.md", "thumbnail.png",
            }
            expected_names = sorted(root_name + "/" + path
                                    for path in expected_relative)
            with ZipFile(zip_path) as archive:
                names = archive.namelist()
                self.assertEqual(names, sorted(names))
                self.assertEqual(names, expected_names)
                for entry in archive.infolist():
                    self.assertTrue(entry.filename.startswith(root_name + "/"))
                    self.assertEqual(entry.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual(
                    archive.read(root_name + "/info.json").decode("utf-8"),
                    info_text)
                generated = archive.read(
                    root_name + "/prototypes/generated/earth.lua").decode("utf-8")
                expected_lua = package_mod.emit_earth.emit_lua(
                    model["width"], model["height"], model["count"],
                    model["digest"], model["fine_terms"], model["coarse_terms"])
                self.assertEqual(generated, expected_lua)
                self.assertNotIn("STALE", generated)
                self.assertNotIn("old.lua", names)
                self.assertEqual(
                    archive.read(root_name + "/LICENSE").decode("utf-8"),
                    "FIXTURE LICENSE\n")
                self.assertEqual(
                    archive.read(root_name + "/NOTICE.md").decode("utf-8"),
                    "FIXTURE NOTICE\n")
                thumb = archive.read(root_name + "/thumbnail.png")
                image = Image.open(io.BytesIO(thumb))
                self.assertEqual(image.size, (144, 144))
                self.assertEqual(image.format, "PNG")
                self.assertFalse(any(name.endswith(".txt") for name in names))
                self.assertFalse(any("__pycache__" in name for name in names))

            self.assertEqual(stale_generated.read_bytes(), stale_before)
            self.assertEqual(
                (fixture_root / "f-earth" / "thumbnail.png").read_bytes(),
                b"old thumbnail asset")
            self.assertFalse((fixture_root / "f-earth" / "prototypes"
                              / "generated" / "other.lua").exists())

    def test_package_bytes_are_reproducible(self):
        model = synthetic_model()
        with tempfile.TemporaryDirectory() as work:
            fixture_root, _, _ = make_fake_repo(Path(work) / "repo")
            first_dir = Path(work) / "out1"
            second_dir = Path(work) / "out2"
            first = package_mod.package_built_model(
                model, out_dir=first_dir, repo_root=fixture_root)
            second = package_mod.package_built_model(
                model, out_dir=second_dir, repo_root=fixture_root)
            first_bytes = Path(first["path"]).read_bytes()
            second_bytes = Path(second["path"]).read_bytes()
            self.assertEqual(first_bytes, second_bytes)
            self.assertEqual(first["sha256"], second["sha256"])
            self.assertEqual(first["digest"], second["digest"])

    def test_generate_model_is_offline_by_default_and_uses_defaults(self):
        model = synthetic_model()
        mask = np.zeros((8, 16), dtype=bool)
        sdf = np.ones((8, 16), dtype=np.float32)
        with mock.patch.object(package_mod.earth_source, "build_mask",
                               return_value=mask) as build_mask, \
                mock.patch.object(package_mod.earth_source, "signed_distance",
                                  return_value=sdf) as signed_distance, \
                mock.patch.object(package_mod.fit_earth, "fit_sdf",
                                  return_value=model) as fit_sdf, \
                mock.patch.object(package_mod.earth_source,
                                  "fetch_missing_layers") as fetch:
            result = package_mod.generate_model("DATA")
            self.assertIs(result, model)
            fetch.assert_not_called()
            build_mask.assert_called_once_with("DATA", 4096)
            signed_distance.assert_called_once_with(mask)
            fit_sdf.assert_called_once_with(sdf, terms=11500, iterations=20)

            package_mod.generate_model("DATA", fetch=True)
            fetch.assert_called_once_with("DATA")

        for variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS",
                         "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS",
                         "VECLIB_MAXIMUM_THREADS"):
            self.assertEqual(os.environ.get(variable), "1")

    def test_cli_reports_metadata_with_synthetic_model(self):
        model = synthetic_model()
        with tempfile.TemporaryDirectory() as work:
            fixture_root, _, _ = make_fake_repo(Path(work) / "repo")
            data_dir = Path(work) / "data"
            data_dir.mkdir()
            out_dir = Path(work) / "dist"
            stdout = io.StringIO()
            with mock.patch.object(package_mod, "REPO_ROOT", fixture_root), \
                    mock.patch.object(package_mod, "generate_model",
                                      return_value=model) as generator, \
                    contextlib.redirect_stdout(stdout):
                status = package_mod.main([
                    "--data", str(data_dir), "--out-dir", str(out_dir),
                    "--fetch", "--profile", "m1",
                ])
            self.assertEqual(status, 0)
            generator.assert_called_once()
            self.assertEqual(generator.call_args.args[0], data_dir)
            self.assertTrue(generator.call_args.kwargs["fetch"])
            self.assertEqual(generator.call_args.kwargs["width"], 4096)
            self.assertEqual(generator.call_args.kwargs["terms"], 11500)
            self.assertEqual(generator.call_args.kwargs["iterations"], 20)
            report = json.loads(stdout.getvalue())
            for key in ("path", "version", "terms", "agreement",
                        "sha256", "digest"):
                self.assertIn(key, report)
            self.assertEqual(report["version"], "9.9.9")
            self.assertEqual(report["terms"], model["count"])
            self.assertTrue(Path(report["path"]).is_file())
            self.assertEqual(report["digest"], model["digest"])


    def test_m2_package_archive_summary_compactness_and_repeatability(self):
        model = synthetic_m2_model()
        raw_mask = np.zeros((16, 32), dtype=bool)
        raw_mask[4:10, 6:14] = True
        raw_mask[1, 30] = True
        target_mask = raw_mask.copy()
        target_mask[1, 30] = False
        target_mask[12, 20] = True
        sdf = np.where(target_mask, 1.0, -1.0).astype(np.float32)
        generalization_stats = {
            "raw_land_components": 12,
            "stable_components": 7,
            "removed_components": 2,
            "removed_pixels": 9,
            "removed_component_ids": list(range(5000)),
            "min_land_pixels": 5,
            "near_radius": 8,
        }
        with tempfile.TemporaryDirectory() as work:
            fixture_root, _, stale_generated = make_fake_repo(
                Path(work) / "repo")
            data_dir = Path(work) / "data"
            data_dir.mkdir()
            out_dir = Path(work) / "dist"
            source_info = (fixture_root / "f-earth" / "info.json").read_bytes()
            source_config = (fixture_root / "f-earth" / "prototypes"
                             / "config.lua").read_bytes()
            stale_before = stale_generated.read_bytes()
            with mock.patch.object(
                    package_mod.earth_source, "build_raw_mask",
                    return_value=raw_mask) as build_raw, \
                    mock.patch.object(
                        package_mod.generalize, "generalize",
                        return_value=(target_mask,
                                      generalization_stats)) as generalize_mock, \
                    mock.patch.object(
                        package_mod.earth_source, "signed_distance",
                        return_value=sdf) as signed_distance, \
                    mock.patch.object(
                        package_mod.hybrid, "fit_hybrid",
                        return_value=model) as fit_hybrid, \
                    mock.patch.object(
                        package_mod.earth_source, "fetch_missing_layers"
                    ) as fetch:
                report = package_mod.build_m2_package(
                    data_dir, out_dir=out_dir, fetch=False,
                    base_terms=15000, residual_terms=1000, ranking="mlp",
                    repo_root=fixture_root)
                zip_path = out_dir / "f-earth_0.2.0.zip"
                first_bytes = zip_path.read_bytes()
                second_report = package_mod.build_m2_package(
                    data_dir, out_dir=out_dir, fetch=False,
                    base_terms=15000, residual_terms=1000, ranking="mlp",
                    repo_root=fixture_root)
                second_bytes = zip_path.read_bytes()
            fetch.assert_not_called()
            self.assertEqual(build_raw.call_count, 2)
            build_raw.assert_any_call(data_dir, 16384)
            self.assertEqual(generalize_mock.call_count, 2)
            generalize_mock.assert_any_call(raw_mask)
            self.assertEqual(signed_distance.call_count, 2)
            signed_distance.assert_any_call(target_mask)
            self.assertEqual(fit_hybrid.call_count, 2)
            fit_hybrid.assert_any_call(
                sdf, fit_width=4096, base_terms=15000,
                residual_terms=1000, iterations=20, ranking="mlp")
            self.assertEqual(first_bytes, second_bytes)
            self.assertEqual(report, second_report)

            self.assertEqual(report["profile"], "m2")
            self.assertEqual(Path(report["path"]), zip_path)
            self.assertEqual(report["version"], "0.2.0")
            self.assertEqual(report["base_count"], len(model["fine_terms"]))
            self.assertEqual(report["residual_count"], len(model["ellipses"]))
            self.assertEqual(report["coarse_count"], len(model["coarse_terms"]))
            self.assertEqual(report["base_terms"], len(model["fine_terms"]))
            self.assertEqual(report["residual_terms"], len(model["ellipses"]))
            self.assertEqual(report["coarse_terms"], len(model["coarse_terms"]))
            self.assertEqual(report["requested_base_terms"], 15000)
            self.assertEqual(report["requested_residual_terms"], 1000)
            self.assertEqual(report["terms"], model["count"])
            self.assertEqual(report["count"], model["count"])
            self.assertEqual(report["digest"], model["digest"])
            self.assertEqual(report["sha256"],
                             hashlib.sha256(first_bytes).hexdigest())
            expected_target = float(np.mean((model["field"] > 0) == target_mask))
            expected_original = float(np.mean((model["field"] > 0) == raw_mask))
            self.assertAlmostEqual(report["agreement"], expected_target)
            self.assertAlmostEqual(report["agreement_target"], expected_target)
            self.assertAlmostEqual(report["agreement_original"], expected_original)
            self.assertNotIn("removed_component_ids", report["generalization"])
            self.assertEqual(report["generalization"]["removed_components"], 2)
            self.assertEqual(report["ranking"]["requested_ranking"], "mlp")
            self.assertEqual(report["ranking"]["counts"],
                             {"land": 1, "water": 1})
            json.dumps(report, sort_keys=True)
            self.assertLess(len(json.dumps(report)), 10000)

            root_name = "f-earth_0.2.0"
            with ZipFile(zip_path) as archive:
                names = archive.namelist()
                self.assertEqual(names, sorted(names))
                self.assertTrue(all(name.startswith(root_name + "/")
                                    for name in names))
                info = json.loads(archive.read(
                    root_name + "/info.json").decode("utf-8"))
                self.assertEqual(info["name"], "f-earth")
                self.assertEqual(info["version"], "0.2.0")
                self.assertEqual(info["title"], "F-Earth Fixture")
                config = archive.read(
                    root_name + "/prototypes/config.lua").decode("utf-8")
                self.assertIn('config.version = "0.2.0"', config)
                self.assertNotIn("9.9.9", config)
                generated = archive.read(
                    root_name + "/prototypes/generated/earth.lua").decode("utf-8")
                expected_lua = package_mod.emit_earth.emit_lua(
                    model["width"], model["height"], model["count"],
                    model["digest"], model["fine_terms"],
                    model["coarse_terms"], ellipses=model["ellipses"])
                self.assertEqual(generated, expected_lua)
                self.assertIn("e0_dx", generated)
                self.assertNotIn("STALE", generated)
                self.assertNotIn("old.lua", names)
                image = Image.open(io.BytesIO(archive.read(
                    root_name + "/thumbnail.png")))
                self.assertEqual(image.size, (144, 144))

            self.assertEqual((fixture_root / "f-earth" / "info.json").read_bytes(),
                             source_info)
            self.assertEqual((fixture_root / "f-earth" / "prototypes"
                              / "config.lua").read_bytes(), source_config)
            self.assertEqual(stale_generated.read_bytes(), stale_before)

            # The default M1 bundle still uses the untouched source version.
            m1_out = Path(work) / "m1-dist"
            m1_report = package_mod.package_built_model(
                synthetic_model(), out_dir=m1_out, repo_root=fixture_root)
            self.assertEqual(m1_report["version"], "9.9.9")
            self.assertEqual(Path(m1_report["path"]).name, "f-earth_9.9.9.zip")

    def test_cli_profile_separation_defaults_and_help(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            data_dir = root / "data"
            data_dir.mkdir()
            out_dir = root / "dist"
            with mock.patch.object(package_mod, "generate_model") as generated, \
                    mock.patch.object(package_mod, "build_m2_package") as m2:
                for extra in (
                    ["--ranking", "exact"],
                    ["--profile", "m1", "--ranking", "exact"],
                    ["--base-terms", "14000"],
                    ["--residual-terms", "2000"],
                    ["--profile", "m1", "--base-terms", "14000"],
                ):
                    with contextlib.redirect_stderr(io.StringIO()):
                        with self.assertRaises(SystemExit) as caught:
                            package_mod.main(
                                ["--data", str(data_dir),
                                 "--out-dir", str(out_dir)] + extra)
                    self.assertNotEqual(caught.exception.code, 0)
                generated.assert_not_called()
                m2.assert_not_called()

            report = {"profile": "m2", "sentinel": True}
            stdout = io.StringIO()
            with mock.patch.object(package_mod, "build_m2_package",
                                   return_value=report) as m2, \
                    contextlib.redirect_stdout(stdout):
                status = package_mod.main([
                    "--data", str(data_dir), "--out-dir", str(out_dir),
                    "--profile", "m2",
                ])
            self.assertEqual(status, 0)
            m2.assert_called_once_with(
                data_dir, out_dir=out_dir, fetch=False,
                base_terms=14000, residual_terms=2000, ranking="exact")
            self.assertEqual(json.loads(stdout.getvalue()), report)

            stdout = io.StringIO()
            with mock.patch.object(package_mod, "build_m2_package",
                                   return_value=report) as m2, \
                    contextlib.redirect_stdout(stdout):
                status = package_mod.main([
                    "--data", str(data_dir), "--out-dir", str(out_dir),
                    "--profile", "m2", "--ranking", "mlp",
                    "--base-terms", "15000", "--residual-terms", "500",
                    "--fetch",
                ])
            self.assertEqual(status, 0)
            m2.assert_called_once_with(
                data_dir, out_dir=out_dir, fetch=True,
                base_terms=15000, residual_terms=500, ranking="mlp")

            help_output = io.StringIO()
            with contextlib.redirect_stdout(help_output):
                with self.assertRaises(SystemExit) as caught:
                    package_mod.main(["--help"])
            self.assertEqual(caught.exception.code, 0)
            text = help_output.getvalue()
            for needle in ("--profile", "m2", "14000", "2000", "exact",
                           "fresh maps", "--ranking", "--base-terms",
                           "--residual-terms", "16384"):
                self.assertIn(needle, text)

    def test_m2_budget_validation_happens_before_expensive_work(self):
        data_dir = Path("/tmp/unused-f-earth-data")
        out_dir = Path("/tmp/unused-f-earth-out")
        with mock.patch.object(
                package_mod.earth_source, "build_raw_mask") as build_raw, \
                mock.patch.object(package_mod.generalize,
                                  "generalize") as generalize_mock, \
                mock.patch.object(package_mod.hybrid,
                                  "fit_hybrid") as fit:
            for kwargs in (
                {"base_terms": 543, "residual_terms": 0},
                {"base_terms": 14000, "residual_terms": -1},
                {"base_terms": 19456, "residual_terms": 0},
                {"base_terms": 15000, "residual_terms": 5000},
                {"base_terms": 14000, "residual_terms": 2000,
                 "ranking": "invalid"},
                {"base_terms": 1.5, "residual_terms": 0},
                {"base_terms": True, "residual_terms": 0},
            ):
                with self.assertRaises(ValueError):
                    package_mod.build_m2_package(
                        data_dir, out_dir=out_dir, **kwargs)
            build_raw.assert_not_called()
            generalize_mock.assert_not_called()
            fit.assert_not_called()

        validated = package_mod._validate_profile_options(
            "m2", "exact", 19455, 0)
        self.assertEqual(validated, ("m2", 19455, 0, "exact"))
        with self.assertRaises(ValueError):
            package_mod._validate_profile_options(
                "m2", "exact", 19456, 0)

        with mock.patch.object(package_mod, "generate_model") as generated, \
                mock.patch.object(package_mod, "build_m2_package") as m2:
            with self.assertRaises(ValueError):
                package_mod.build_package(
                    data_dir, out_dir=out_dir, profile="m1",
                    ranking="exact")
            with self.assertRaises(ValueError):
                package_mod.build_package(
                    data_dir, out_dir=out_dir, profile="m2",
                    base_terms=543, residual_terms=0)
            generated.assert_not_called()
            m2.assert_not_called()
        sentinel = {"ok": True}
        with mock.patch.object(package_mod, "build_m2_package",
                               return_value=sentinel) as m2:
            result = package_mod.build_package(
                data_dir, out_dir=out_dir, fetch=True, profile="m2",
                base_terms=15000, residual_terms=1000, ranking="linear",
                repo_root=Path("/tmp/repo"))
            self.assertIs(result, sentinel)
            m2.assert_called_once_with(
                data_dir, out_dir=out_dir, fetch=True, base_terms=15000,
                residual_terms=1000, ranking="linear",
                repo_root=Path("/tmp/repo"))

    def test_vector_package_full_synthetic_contents_and_repeatability(self):
        model = synthetic_vector_model()
        with tempfile.TemporaryDirectory() as work:
            fixture_root, info_text, stale_generated = make_fake_repo(
                Path(work) / "repo")
            source_info = (fixture_root / "f-earth" / "info.json").read_bytes()
            source_config = (fixture_root / "f-earth" / "prototypes"
                             / "config.lua").read_bytes()
            stale_before = stale_generated.read_bytes()
            out_dir = fixture_root / "dist"
            data_dir = Path(work) / "data"
            data_dir.mkdir()
            with mock.patch.object(
                    package_mod.vector_model, "build_playable_model",
                    return_value=model) as build:
                report = package_mod.build_vector_package(
                    data_dir, out_dir=out_dir, repo_root=fixture_root)
                second_report = package_mod.build_vector_package(
                    data_dir, out_dir=out_dir, repo_root=fixture_root)
            self.assertEqual(build.call_count, 2)
            build.assert_any_call(data_dir, fetch=False)
            zip_path = out_dir / "f-earth_0.2.1.zip"
            self.assertEqual(Path(report["path"]), zip_path)
            self.assertEqual(report, second_report)
            self.assertEqual(
                report["sha256"],
                hashlib.sha256(zip_path.read_bytes()).hexdigest())
            for key in ("profile", "version", "path", "terms",
                        "coarse_terms", "detail", "agreement", "digest",
                        "sha256"):
                self.assertIn(key, report)
            self.assertEqual(report["profile"], "vector")
            self.assertEqual(report["version"], "0.2.1")
            self.assertEqual(report["terms"], model["count"])
            self.assertEqual(report["coarse_terms"],
                             len(model["coarse_terms"]))
            self.assertEqual(report["detail"], model["detail"])
            self.assertAlmostEqual(report["agreement"], 0.875)
            self.assertEqual(report["digest"], model["digest"])
            self.assertIn("4096", report["agreement_note"])
            self.assertIn("50m", report["agreement_note"])
            self.assertIn("not", report["agreement_note"])
            json.dumps(report, sort_keys=True)
            self.assertEqual(
                sorted(path.name for path in out_dir.iterdir()),
                ["f-earth_0.2.1.zip"])
            root_name = "f-earth_0.2.1"
            expected_relative = {
                "info.json", "settings.lua", "data.lua", "control.lua",
                "prototypes/bounds.lua", "prototypes/config.lua",
                "prototypes/terrain.lua", "locale/en/f-earth.cfg",
                "locale/zh-CN/f-earth.cfg", "prototypes/generated/earth.lua",
                "LICENSE", "NOTICE.md", "thumbnail.png",
            }
            expected_names = sorted(root_name + "/" + path
                                    for path in expected_relative)
            with ZipFile(zip_path) as archive:
                names = archive.namelist()
                self.assertEqual(names, sorted(names))
                self.assertEqual(names, expected_names)
                info = json.loads(archive.read(
                    root_name + "/info.json").decode("utf-8"))
                self.assertEqual(info["version"], "0.2.1")
                self.assertEqual(info["name"], "f-earth")
                config = archive.read(
                    root_name + "/prototypes/config.lua").decode("utf-8")
                self.assertIn('config.version = "0.2.1"', config)
                self.assertNotIn("9.9.9", config)
                self.assertEqual(
                    archive.read(root_name + "/NOTICE.md").decode("utf-8"),
                    "FIXTURE 50M NOTICE\n")
                generated = archive.read(
                    root_name + "/prototypes/generated/earth.lua").decode("utf-8")
                expected_lua = package_mod.emit_earth.emit_vector_lua(
                    model["width"], model["height"], model["count"],
                    model["digest"], model["coarse_terms"],
                    model["vector_edges"])
                self.assertEqual(generated, expected_lua)
                self.assertIn("2 * (vector_winding > 0) - 1", generated)
                self.assertIn("vector_winding", generated)
                self.assertIn("fe_lon", generated)
                self.assertIn("fe_lat", generated)
                fine_part, coarse_part = generated.split(
                    "  coarse = {", 1)
                self.assertIn("vector_winding", fine_part)
                self.assertNotIn("fe_u", fine_part)
                self.assertNotIn("fe_v", fine_part)
                self.assertNotIn("vector_winding", coarse_part)
                self.assertIn("fe_u0", coarse_part)
                self.assertIn("fe_v0", coarse_part)
                self.assertNotIn("STALE", generated)
                self.assertNotIn("e0_dx", generated)
                image = Image.open(io.BytesIO(archive.read(
                    root_name + "/thumbnail.png")))
                self.assertEqual(image.size, (144, 144))
            self.assertEqual(
                (fixture_root / "f-earth" / "info.json").read_bytes(),
                source_info)
            self.assertEqual(
                (fixture_root / "f-earth" / "prototypes"
                 / "config.lua").read_bytes(), source_config)
            self.assertEqual(stale_generated.read_bytes(), stale_before)

    def test_vector_cli_fetch_wrong_args_and_capabilities(self):
        report = {"profile": "vector", "sentinel": True}
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            data_dir = root / "data"
            data_dir.mkdir()
            out_dir = root / "dist"
            with mock.patch.object(
                    package_mod, "build_vector_package",
                    return_value=report) as build_vector, \
                    mock.patch.object(package_mod, "build_m2_package") as m2, \
                    mock.patch.object(package_mod, "generate_model") as m1:
                stdout = io.StringIO()
                with contextlib.redirect_stdout(stdout):
                    status = package_mod.main([
                        "--data", str(data_dir), "--out-dir", str(out_dir),
                        "--profile", "vector",
                    ])
                self.assertEqual(status, 0)
                build_vector.assert_called_once_with(
                    data_dir, out_dir=out_dir, fetch=False)
                self.assertEqual(json.loads(stdout.getvalue()), report)
                build_vector.reset_mock()
                stdout = io.StringIO()
                with contextlib.redirect_stdout(stdout):
                    status = package_mod.main([
                        "--data", str(data_dir), "--out-dir", str(out_dir),
                        "--profile", "vector", "--fetch",
                    ])
                self.assertEqual(status, 0)
                build_vector.assert_called_once_with(
                    data_dir, out_dir=out_dir, fetch=True)
                for extra in (
                    ["--ranking", "exact"],
                    ["--base-terms", "14000"],
                    ["--residual-terms", "2000"],
                ):
                    with contextlib.redirect_stderr(io.StringIO()):
                        with self.assertRaises(SystemExit) as caught:
                            package_mod.main(
                                ["--data", str(data_dir),
                                 "--out-dir", str(out_dir),
                                 "--profile", "vector"] + extra)
                    self.assertNotEqual(caught.exception.code, 0)
                build_vector.reset_mock()
                for extra in (
                    {"ranking": "exact"},
                    {"base_terms": 14000},
                    {"residual_terms": 2000},
                ):
                    with self.assertRaises(ValueError):
                        package_mod.build_package(
                            data_dir, out_dir=out_dir, profile="vector",
                            **extra)
                build_vector.assert_not_called()
                m2.assert_not_called()
                m1.assert_not_called()
            with mock.patch.object(
                    package_mod, "build_vector_package",
                    return_value=report) as build_vector:
                result = package_mod.build_package(
                    data_dir, out_dir=out_dir, fetch=True,
                    profile="vector", repo_root=root)
                self.assertIs(result, report)
                build_vector.assert_called_once_with(
                    data_dir, out_dir=out_dir, fetch=True, repo_root=root)
                with self.assertRaises(ValueError):
                    package_mod.build_package(
                        data_dir, out_dir=out_dir, profile="vector",
                        width=2048)
            help_output = io.StringIO()
            with contextlib.redirect_stdout(help_output):
                with self.assertRaises(SystemExit) as caught:
                    package_mod.main(["--help"])
            self.assertEqual(caught.exception.code, 0)
            text = help_output.getvalue()
            for needle in ("vector", "0.2.1", "1:50m", "1:10m"):
                self.assertIn(needle, text)

    def test_vector_invalid_inputs_preserve_previous_archive(self):
        model = synthetic_vector_model()
        with tempfile.TemporaryDirectory() as work:
            fixture_root, _, _ = make_fake_repo(Path(work) / "repo")
            out_dir = Path(work) / "dist"
            report = package_mod.package_vector_model(
                model, out_dir=out_dir, repo_root=fixture_root)
            zip_path = Path(report["path"])
            before = zip_path.read_bytes()
            bad_count = dict(model)
            bad_count["count"] = model["count"] + 1
            with self.assertRaises(ValueError):
                package_mod.package_vector_model(
                    bad_count, out_dir=out_dir, repo_root=fixture_root)
            self.assertEqual(zip_path.read_bytes(), before)
            overbudget = dict(model)
            overbudget["vector_edges"] = [(0.0, 0.0, 0.0, 1.0)] * 19999
            overbudget["count"] = 19999
            with self.assertRaises(ValueError):
                package_mod.package_vector_model(
                    overbudget, out_dir=out_dir, repo_root=fixture_root)
            self.assertEqual(zip_path.read_bytes(), before)
            with mock.patch.object(
                    package_mod, "render_thumbnail",
                    side_effect=RuntimeError("staging failure")):
                with self.assertRaises(RuntimeError):
                    package_mod.package_vector_model(
                        model, out_dir=out_dir, repo_root=fixture_root)
            self.assertEqual(zip_path.read_bytes(), before)
            with self.assertRaises(ValueError):
                package_mod.emit_earth.emit_vector_lua(
                    model["width"], model["height"], 3, model["digest"],
                    model["coarse_terms"], model["vector_edges"])
            with self.assertRaises(ValueError):
                package_mod.emit_earth.emit_vector_lua(
                    model["width"], model["height"], -1, model["digest"],
                    model["coarse_terms"], [])

    def test_vector_lua_local_wiring_float32_wrap_and_isolation(self):
        model = synthetic_vector_model()
        edges = model["vector_edges"]
        generated = package_mod.emit_earth.emit_vector_lua(
            model["width"], model["height"], model["count"],
            model["digest"], model["coarse_terms"], edges)
        fine_part, coarse_part = generated.split("  coarse = {", 1)
        self.assertIn(
            '    expression = "2 * (vector_winding > 0) - 1",', fine_part)
        locals_block = fine_part.split("    local_expressions = {", 1)[1]
        locals_block = locals_block.split("    },", 1)[0]
        local_lines = [line.strip()
                       for line in locals_block.splitlines() if line.strip()]
        escape = package_mod.emit_earth._lua_string
        expected_lines = [
            f'vector_period = {escape("360 * fe_scale")},',
            f'vector_x = {escape("floor(x) - vector_period * floor(floor(x) / vector_period + 0.5)")},',
            f'vector_lon_raw = {escape("fe_lon0 + vector_x / fe_scale")},',
            f'fe_lon = {escape("vector_lon_raw - 360 * floor((vector_lon_raw + 180) / 360)")},',
            f'vector_winding = {escape(vector_coast.winding_expression(edges))},',
        ]
        self.assertEqual(local_lines, expected_lines)
        for name in ("vector_period", "vector_x", "vector_lon_raw",
                     "fe_lon", "vector_winding"):
            self.assertNotIn(f"      {name} =", coarse_part)
        self.assertIn("u4_0", coarse_part)
        self.assertIn("fe_u0", coarse_part)
        self.assertIn("fe_v0", coarse_part)

        # Vector-local x/lon wiring is equivalent under ±one full period in
        # float32 arithmetic, including negative x and the ±180 seam.
        def wrap_x_f32(x, scale):
            x = np.asarray(x, dtype=np.float32)
            scale32 = np.float32(scale)
            period = np.float32(360.0) * scale32
            floored = np.floor(x)
            return floored - period * np.floor(
                floored / period + np.float32(0.5))

        def wrap_lon_f32(x, scale, lon0):
            scale32 = np.float32(scale)
            vector_x = wrap_x_f32(x, scale)
            lon_raw = np.float32(lon0) + vector_x / scale32
            return (lon_raw - np.float32(360.0) * np.floor(
                (lon_raw + np.float32(180.0)) / np.float32(360.0)))

        scale = 270
        period = 360 * scale
        xs = np.arange(-period, period + 1, dtype=np.float32)
        for lon0 in (0.0, 147.33, -42.88, 179.5):
            base = wrap_lon_f32(xs, scale, lon0)
            shifted = wrap_lon_f32(xs + np.float32(period), scale, lon0)
            np.testing.assert_array_equal(base, shifted)
            self.assertTrue(np.isfinite(base).all())
            self.assertTrue(np.all(base >= np.float32(-180.0)))
            self.assertTrue(np.all(base <= np.float32(180.0)))
        self.assertEqual(
            float(wrap_x_f32(-1.0, scale)),
            float(wrap_x_f32(float(period - 1), scale)))
        self.assertEqual(
            float(wrap_lon_f32(-1.0, scale, 147.33)),
            float(wrap_lon_f32(float(period - 1), scale, 147.33)))
        self.assertEqual(
            float(wrap_lon_f32(180.0 * scale, scale, 0.0)),
            float(wrap_lon_f32(-180.0 * scale, scale, 0.0)))
        self.assertEqual(
            float(wrap_lon_f32(0.0, scale, 180.0)),
            float(wrap_lon_f32(float(period), scale, 180.0)))

        # Coarse only keeps its own fe_u0/fe_v0 locals; M1/M2 never gain the
        # vector-local formulas.
        self.assertNotIn("vector_winding", coarse_part)
        self.assertNotIn("vector_period", coarse_part)
        self.assertNotIn("vector_x", coarse_part)
        self.assertNotIn("vector_lon_raw", coarse_part)
        self.assertNotIn("fe_lon", coarse_part)
        base_model = synthetic_model()
        m1_lua = package_mod.emit_earth.emit_lua(
            base_model["width"], base_model["height"], base_model["count"],
            base_model["digest"], base_model["fine_terms"],
            base_model["coarse_terms"])
        m2_model = synthetic_m2_model()
        m2_lua = package_mod.emit_earth.emit_lua(
            m2_model["width"], m2_model["height"], m2_model["count"],
            m2_model["digest"], m2_model["fine_terms"],
            m2_model["coarse_terms"], ellipses=m2_model["ellipses"])
        for text in (m1_lua, m2_lua):
            self.assertNotIn("vector_period", text)
            self.assertNotIn("vector_x", text)
            self.assertNotIn("vector_lon_raw", text)
            self.assertNotIn("vector_winding", text)
            self.assertNotIn('      fe_lon = "', text)

if __name__ == "__main__":
    unittest.main()
