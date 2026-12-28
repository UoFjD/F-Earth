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
        "prototypes/config.lua": "return {}\n",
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
    (root / "NOTICE.md").write_text("FIXTURE NOTICE\n", encoding="utf-8")
    (root / "user-file.txt").write_text("private\n", encoding="utf-8")
    cache_dir = root / "data-src" / "cache"
    cache_dir.mkdir(parents=True)
    (cache_dir / "ne_10m_land.zip").write_bytes(b"cached data")
    return root, files["info.json"], stale_generated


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
                    "--fetch",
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


if __name__ == "__main__":
    unittest.main()
