import contextlib
import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from zipfile import ZipFile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import emit_earth  # noqa: E402
import package_mod  # noqa: E402

_PROFILES = (
    ("coast", "0.2.3", False),
    ("coast-022", "0.2.2", True),
)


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
    }
    for relative, content in files.items():
        path = module / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    (root / "LICENSE").write_text("FIXTURE LICENSE\n", encoding="utf-8")
    notice_dir = root / "data-src"
    notice_dir.mkdir(parents=True)
    (notice_dir / "NOTICE-50m.md").write_text(
        "FIXTURE 50M NOTICE\n", encoding="utf-8")
    return root


def synthetic_model():
    edges = [(0.0, 0.0, 2.0, 1.0), (-1.0, -2.0, 3.0, 1.0)]
    coarse_terms = [(4, 0, 0, 1.0), (4, 1, 0, -0.5)]
    ys, xs = np.mgrid[0:16, 0:32]
    field = (np.sin(xs / 32.0 * 2.0 * np.pi)
             + np.cos(ys / 16.0 * np.pi) - 0.2).astype(np.float32)
    return {
        "width": 32,
        "height": 16,
        "count": len(edges),
        "vector_edges": edges,
        "coarse_terms": coarse_terms,
        "digest": hashlib.sha256(b"coast-synthetic-digest").hexdigest(),
        "sign_error": 0.125,
        "field": field,
        "detail": {
            "removed_islands": 1,
            "added_lakes": 2,
            "eligible_pairs": 3,
            "accepted_pairs": 2,
            "added_edges": 4,
            "refined_triangles": 288,
            "triangle_added_edges": 761,
            "rejections": {"budget": 1},
        },
    }


class CoastProfileTests(unittest.TestCase):
    def test_coast_and_reference_archives_metadata_and_direct_emission(self):
        model = synthetic_model()
        detail_before = copy.deepcopy(model["detail"])
        edges_before = list(model["vector_edges"])
        coarse_before = list(model["coarse_terms"])
        field_before = model["field"].copy()
        keys_before = set(model)
        with tempfile.TemporaryDirectory() as work:
            root = make_fake_repo(Path(work) / "repo")
            module_dir = root / "f-earth"
            info_before = (module_dir / "info.json").read_bytes()
            config_before = (
                module_dir / "prototypes" / "config.lua").read_bytes()
            data_dir = Path(work) / "data"
            data_dir.mkdir()
            out_dir = Path(work) / "dist"
            reports = {}
            first_bytes = {}
            with mock.patch.object(
                    package_mod.vector_model, "build_playable_model",
                    return_value=model) as build, \
                    mock.patch.object(
                        package_mod, "render_thumbnail",
                        return_value=b"THUMB"):
                for profile, version, reference in _PROFILES:
                    reports[profile] = package_mod.build_package(
                        data_dir, out_dir=out_dir, fetch=False,
                        profile=profile, repo_root=root)
                    zip_path = out_dir / f"f-earth_{version}.zip"
                    first_bytes[profile] = zip_path.read_bytes()
                    again = package_mod.build_package(
                        data_dir, out_dir=out_dir, fetch=True,
                        profile=profile, repo_root=root)
                    self.assertEqual(again, reports[profile])
                    self.assertEqual(zip_path.read_bytes(),
                                     first_bytes[profile])
            self.assertEqual(build.call_count, 4)
            self.assertTrue(all(
                call.kwargs.get("refine_triangles") is True
                for call in build.call_args_list))
            for profile, version, reference in _PROFILES:
                report = reports[profile]
                zip_path = out_dir / f"f-earth_{version}.zip"
                self.assertEqual(Path(report["path"]), zip_path)
                self.assertEqual(report["profile"], profile)
                self.assertEqual(report["version"], version)
                self.assertEqual(report["terms"], model["count"])
                self.assertEqual(report["coarse_terms"],
                                 len(model["coarse_terms"]))
                self.assertEqual(report["detail"], detail_before)
                self.assertEqual(report["digest"], model["digest"])
                self.assertEqual(report["warp"],
                                 f"{profile}:{version}")
                self.assertEqual(report["warp_noise_calls"], 8)
                self.assertEqual(
                    report["combined_terms"],
                    model["count"] + len(model["coarse_terms"]) + 8)
                self.assertAlmostEqual(report["agreement"], 0.875)
                self.assertEqual(
                    report["sha256"], hashlib.sha256(
                        first_bytes[profile]).hexdigest())
                self.assertIn("4096", report["agreement_note"])
                json.dumps(report, sort_keys=True)

                root_name = f"f-earth_{version}"
                with ZipFile(zip_path) as archive:
                    names = archive.namelist()
                    self.assertTrue(all(name.startswith(root_name + "/")
                                        for name in names))
                    info = json.loads(archive.read(
                        root_name + "/info.json").decode("utf-8"))
                    self.assertEqual(info["version"], version)
                    config = archive.read(
                        root_name + "/prototypes/config.lua").decode("utf-8")
                    self.assertIn(f'config.version = "{version}"', config)
                    self.assertNotIn("9.9.9", config)
                    self.assertEqual(archive.read(
                        root_name + "/NOTICE.md").decode("utf-8"),
                        "FIXTURE 50M NOTICE\n")
                    self.assertEqual(archive.read(
                        root_name + "/thumbnail.png"), b"THUMB")
                    generated = archive.read(
                        root_name + "/prototypes/generated/earth.lua"
                    ).decode("utf-8")
                expected_lua = emit_earth.emit_vector_lua(
                    model["width"], model["height"], model["count"],
                    model["digest"], model["coarse_terms"],
                    model["vector_edges"], bent=True,
                    optimized=not reference)
                self.assertEqual(generated, expected_lua)
                self.assertEqual(generated.count("basis_noise("), 8)
                self.assertIn("data:extend({", generated)
                self.assertIn("2 * (vector_winding > 0) - 1", generated)
                self.assertIn("  coarse = {", generated)
                if reference:
                    self.assertIn('      fe_lon = "fe_bend_fe_lon",',
                                  generated)
                    self.assertIn('      fe_lat = "fe_bend_fe_lat",',
                                  generated)
                else:
                    self.assertIn('      u = "fe_bend_fe_lon",', generated)
                    self.assertIn('      v = "fe_bend_fe_lat",', generated)
                    self.assertNotIn('      fe_lon = "fe_bend_fe_lon",',
                                     generated)
            self.assertEqual((module_dir / "info.json").read_bytes(),
                             info_before)
            self.assertEqual(
                (module_dir / "prototypes" / "config.lua").read_bytes(),
                config_before)
        self.assertEqual(model["detail"], detail_before)
        self.assertEqual(set(model), keys_before)
        self.assertEqual(model["vector_edges"], edges_before)
        self.assertEqual(model["coarse_terms"], coarse_before)
        np.testing.assert_array_equal(model["field"], field_before)

    def test_coast_cli_build_package_and_validation(self):
        report = {"profile": "coast", "sentinel": True}
        model = synthetic_model()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            data_dir = root / "data"
            data_dir.mkdir()
            out_dir = root / "dist"
            with mock.patch.object(
                    package_mod, "build_coast_package",
                    return_value=report) as coast, \
                    mock.patch.object(
                        package_mod, "build_vector_package") as vector, \
                    mock.patch.object(
                        package_mod, "build_m2_package") as m2, \
                    mock.patch.object(package_mod, "generate_model") as m1:
                for profile, reference in (("coast", False),
                                           ("coast-022", True)):
                    coast.reset_mock()
                    stdout = io.StringIO()
                    with contextlib.redirect_stdout(stdout):
                        status = package_mod.main([
                            "--data", str(data_dir),
                            "--out-dir", str(out_dir),
                            "--profile", profile, "--fetch",
                        ])
                    self.assertEqual(status, 0)
                    coast.assert_called_once_with(
                        data_dir, out_dir=out_dir, fetch=True,
                        reference=reference)
                    self.assertEqual(json.loads(stdout.getvalue()), report)
                    for extra in (
                            ["--ranking", "exact"],
                            ["--base-terms", "14000"],
                            ["--residual-terms", "2000"]):
                        with contextlib.redirect_stderr(io.StringIO()):
                            with self.assertRaises(SystemExit) as caught:
                                package_mod.main([
                                    "--data", str(data_dir),
                                    "--out-dir", str(out_dir),
                                    "--profile", profile] + extra)
                        self.assertNotEqual(caught.exception.code, 0)
                    coast.reset_mock()
                    for extra in (
                            {"ranking": "exact"},
                            {"base_terms": 14000},
                            {"residual_terms": 2000}):
                        with self.assertRaises(ValueError):
                            package_mod.build_package(
                                data_dir, out_dir=out_dir, profile=profile,
                                **extra)
                    coast.assert_not_called()
                vector.assert_not_called()
                m2.assert_not_called()
                m1.assert_not_called()
            with mock.patch.object(
                    package_mod, "build_coast_package",
                    return_value=report) as coast:
                for profile, reference in (("coast", False),
                                           ("coast-022", True)):
                    coast.reset_mock()
                    result = package_mod.build_package(
                        data_dir, out_dir=out_dir, fetch=True,
                        profile=profile, repo_root=root)
                    self.assertIs(result, report)
                    coast.assert_called_once_with(
                        data_dir, out_dir=out_dir, fetch=True,
                        repo_root=root, reference=reference)
                    with self.assertRaises(ValueError):
                        package_mod.build_package(
                            data_dir, out_dir=out_dir, profile=profile,
                            width=2048)
            with mock.patch.object(
                    package_mod.vector_model, "build_playable_model",
                    return_value=model) as build, \
                    mock.patch.object(
                        package_mod, "package_coast_model",
                        return_value=report) as package:
                result = package_mod.build_coast_package(
                    data_dir, out_dir=out_dir, fetch=True, repo_root=root,
                    reference=True)
                self.assertIs(result, report)
                build.assert_called_once_with(
                    data_dir, fetch=True, refine_triangles=True)
                package.assert_called_once_with(
                    model, out_dir=out_dir, repo_root=root, reference=True)
            help_output = io.StringIO()
            with contextlib.redirect_stdout(help_output):
                with self.assertRaises(SystemExit) as caught:
                    package_mod.main(["--help"])
            self.assertEqual(caught.exception.code, 0)
            text = help_output.getvalue()
            for needle in ("coast", "0.2.3", "coast-022", "0.2.2",
                           "vector", "0.2.1", "1:50m", "1:10m"):
                self.assertIn(needle, text)

    def test_direct_coast_package_enforces_combined_budget(self):
        model = synthetic_model()
        overbudget = dict(model)
        overbudget["vector_edges"] = [(0.0, 0.0, 0.0, 1.0)] * 19992
        overbudget["count"] = 19992
        detail_before = copy.deepcopy(overbudget["detail"])
        with tempfile.TemporaryDirectory() as work:
            root = make_fake_repo(Path(work) / "repo")
            out_dir = Path(work) / "dist"
            with mock.patch.object(
                    package_mod, "_stage_and_write_archive") as stage:
                for reference in (False, True):
                    with self.assertRaises(ValueError):
                        package_mod.package_coast_model(
                            overbudget, out_dir=out_dir, repo_root=root,
                            reference=reference)
                stage.assert_not_called()
            self.assertFalse(out_dir.exists())
        self.assertEqual(overbudget["detail"], detail_before)
        self.assertNotIn("warp_noise_calls", overbudget)


if __name__ == "__main__":
    unittest.main()
