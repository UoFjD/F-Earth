import contextlib
import copy
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from zipfile import ZipFile

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import atlas_water  # noqa: E402
import emit_earth  # noqa: E402
import package_mod  # noqa: E402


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
    stale = module / "prototypes" / "generated" / "water.lua"
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_text("-- STALE WATER\n", encoding="utf-8")
    shutil.copytree(REPO / "atlas", root / "atlas")
    (root / "LICENSE").write_text("FIXTURE LICENSE\n", encoding="utf-8")
    notice_dir = root / "data-src"
    notice_dir.mkdir(parents=True)
    (notice_dir / "NOTICE-50m.md").write_text(
        "FIXTURE 50M NOTICE\n", encoding="utf-8")
    (notice_dir / "NOTICE-atlas.md").write_text(
        "FIXTURE ATLAS NOTICE\n", encoding="utf-8")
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
        "digest": hashlib.sha256(b"atlas-synthetic-digest").hexdigest(),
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


def synthetic_rivers():
    return [
        {"name": "north", "rank": 1, "points": [(0.0, 0.0), (2.0, 0.0)]},
        {"name": "east", "rank": 3,
         "points": [(5.0, 5.0), (5.0, 7.0)]},
    ]


def synthetic_canals():
    return [
        {"name": "canal", "points": [(0.0, 0.0), (0.0, 2.0), (1.0, 2.0)]},
    ]


class AtlasProfileTests(unittest.TestCase):
    def test_atlas_archive_staging_report_and_source_immutability(self):
        model = synthetic_model()
        rivers = synthetic_rivers()
        canals = synthetic_canals()
        water_lua = atlas_water.emit_waterways(rivers, canals)
        detail_before = copy.deepcopy(model["detail"])
        edges_before = list(model["vector_edges"])
        coarse_before = list(model["coarse_terms"])
        field_before = model["field"].copy()
        keys_before = set(model)
        rivers_before = copy.deepcopy(rivers)
        canals_before = copy.deepcopy(canals)
        with tempfile.TemporaryDirectory() as work:
            root = make_fake_repo(Path(work) / "repo")
            module_dir = root / "f-earth"
            source_before = {
                path.relative_to(root).as_posix(): path.read_bytes()
                for path in sorted(root.rglob("*")) if path.is_file()
            }
            data_dir = Path(work) / "data"
            data_dir.mkdir()
            out_dir = Path(work) / "dist"
            with mock.patch.object(
                    package_mod.vector_model, "build_playable_model",
                    return_value=model) as build, \
                    mock.patch.object(
                        package_mod.build_waterways, "load_rivers",
                        side_effect=lambda *a, **k: copy.deepcopy(rivers)
                    ) as load_rivers, \
                    mock.patch.object(
                        package_mod.atlas_canals, "load_canals",
                        side_effect=lambda *a, **k: copy.deepcopy(canals)
                    ) as load_canals, \
                    mock.patch.object(
                        package_mod, "render_thumbnail",
                        return_value=b"ATLAS THUMB"):
                report = package_mod.build_package(
                    data_dir, out_dir=out_dir, fetch=False,
                    profile="atlas", repo_root=root)
                zip_path = out_dir / "f-earth_0.3.0.zip"
                first_bytes = zip_path.read_bytes()
                again = package_mod.build_package(
                    data_dir, out_dir=out_dir, fetch=True,
                    profile="atlas", repo_root=root)
            self.assertEqual(again, report)
            self.assertEqual(zip_path.read_bytes(), first_bytes)
            self.assertEqual(build.call_count, 2)
            build.assert_has_calls([
                mock.call(data_dir, fetch=False, refine_triangles=True),
                mock.call(data_dir, fetch=True, refine_triangles=True),
            ])
            self.assertEqual(load_rivers.call_args_list, [
                mock.call(data_dir, fetch=False),
                mock.call(data_dir, fetch=True),
            ])
            self.assertEqual(load_canals.call_args_list, [
                mock.call(data_dir, model["vector_edges"], fetch=False),
                mock.call(data_dir, model["vector_edges"], fetch=True),
            ])

            self.assertEqual(report["profile"], "atlas")
            self.assertEqual(report["version"], "0.3.0")
            self.assertEqual(Path(report["path"]), zip_path)
            self.assertEqual(report["terms"], model["count"])
            self.assertEqual(report["coarse_terms"],
                             len(model["coarse_terms"]))
            self.assertEqual(report["detail"], detail_before)
            self.assertEqual(report["digest"], model["digest"])
            self.assertEqual(report["warp"], "atlas:0.3.0")
            self.assertEqual(report["warp_noise_calls"], 8)
            self.assertAlmostEqual(report["agreement"], 0.875)
            self.assertEqual(report["river_segments"], 2)
            self.assertEqual(report["canal_segments"], 2)
            self.assertEqual(report["atlas_terms"], 5)
            self.assertEqual(report["combined_terms"],
                             model["count"] + len(model["coarse_terms"])
                             + 8 + 5)
            self.assertEqual(report["atlas_digest"],
                             hashlib.sha256(
                                 water_lua.encode("utf-8")).hexdigest())
            self.assertEqual(report["sha256"],
                             hashlib.sha256(first_bytes).hexdigest())
            json.dumps(report, sort_keys=True)

            root_name = "f-earth_0.3.0"
            with ZipFile(zip_path) as archive:
                names = archive.namelist()
                self.assertEqual(names, sorted(names))
                self.assertTrue(all(name.startswith(root_name + "/")
                                    for name in names))
                info = json.loads(archive.read(
                    root_name + "/info.json").decode("utf-8"))
                self.assertEqual(info["version"], "0.3.0")
                config = archive.read(
                    root_name + "/prototypes/config.lua").decode("utf-8")
                self.assertIn('config.version = "0.3.0"', config)
                self.assertNotIn("9.9.9", config)
                self.assertEqual(archive.read(
                    root_name + "/NOTICE.md").decode("utf-8"),
                    "FIXTURE ATLAS NOTICE\n")
                self.assertEqual(archive.read(
                    root_name + "/thumbnail.png"), b"ATLAS THUMB")
                earth_lua = archive.read(
                    root_name + "/prototypes/generated/earth.lua"
                ).decode("utf-8")
                self.assertEqual(earth_lua, emit_earth.emit_vector_lua(
                    model["width"], model["height"], model["count"],
                    model["digest"], model["coarse_terms"],
                    model["vector_edges"], bent=True, optimized=True))
                self.assertEqual(archive.read(
                    root_name + "/prototypes/generated/water.lua"
                ).decode("utf-8"), water_lua)
                self.assertIn("fe_river", water_lua)
                self.assertIn("fe_canal", water_lua)
                self.assertEqual(archive.read(
                    root_name + "/prototypes/atlas.lua").decode("utf-8"),
                    (root / "atlas" / "atlas.lua").read_text(
                        encoding="utf-8"))
                self.assertEqual(archive.read(
                    root_name + "/prototypes/atlas_settings.lua"
                ).decode("utf-8"),
                    (root / "atlas" / "settings.lua").read_text(
                        encoding="utf-8"))
                self.assertEqual(archive.read(
                    root_name + "/locale/en/atlas.cfg").decode("utf-8"),
                    (root / "atlas" / "locale" / "en.cfg").read_text(
                        encoding="utf-8"))
                self.assertEqual(archive.read(
                    root_name + "/locale/zh-CN/atlas.cfg").decode("utf-8"),
                    (root / "atlas" / "locale" / "zh-CN.cfg").read_text(
                        encoding="utf-8"))
                staged_data = archive.read(
                    root_name + "/data.lua").decode("utf-8")
                self.assertEqual(
                    staged_data,
                    "-- fixture data\n"
                    'require("prototypes.atlas")\n')
                staged_settings = archive.read(
                    root_name + "/settings.lua").decode("utf-8")
                self.assertEqual(
                    staged_settings,
                    "-- fixture settings\n"
                    'require("prototypes.atlas_settings")\n')
                self.assertNotIn("STALE", archive.read(
                    root_name + "/prototypes/generated/water.lua"
                ).decode("utf-8"))
                self.assertFalse(any("__pycache__" in name for name in names))
            after = {
                path.relative_to(root).as_posix(): path.read_bytes()
                for path in sorted(root.rglob("*")) if path.is_file()
            }
            self.assertEqual(after, source_before)
            self.assertEqual(
                (module_dir / "prototypes" / "generated" / "water.lua")
                .read_text(encoding="utf-8"), "-- STALE WATER\n")
        self.assertEqual(model["detail"], detail_before)
        self.assertEqual(set(model), keys_before)
        self.assertEqual(model["vector_edges"], edges_before)
        self.assertEqual(model["coarse_terms"], coarse_before)
        np.testing.assert_array_equal(model["field"], field_before)
        self.assertEqual(rivers, rivers_before)
        self.assertEqual(canals, canals_before)

    def test_build_atlas_package_calls_expected_inputs(self):
        model = synthetic_model()
        rivers = synthetic_rivers()
        canals = synthetic_canals()
        report = {"profile": "atlas", "sentinel": True}
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            data_dir = root / "data"
            data_dir.mkdir()
            out_dir = root / "dist"
            with mock.patch.object(
                    package_mod.vector_model, "build_playable_model",
                    return_value=model) as build, \
                    mock.patch.object(
                        package_mod.build_waterways, "load_rivers",
                        return_value=rivers) as load_rivers, \
                    mock.patch.object(
                        package_mod.atlas_canals, "load_canals",
                        return_value=canals) as load_canals, \
                    mock.patch.object(
                        package_mod, "package_atlas_model",
                        return_value=report) as package:
                result = package_mod.build_atlas_package(
                    data_dir, out_dir=out_dir, fetch=True, repo_root=root)
            self.assertIs(result, report)
            build.assert_called_once_with(
                data_dir, fetch=True, refine_triangles=True)
            load_rivers.assert_called_once_with(data_dir, fetch=True)
            load_canals.assert_called_once_with(
                data_dir, model["vector_edges"], fetch=True)
            package.assert_called_once_with(
                model, rivers, canals, out_dir=out_dir, repo_root=root)

    def test_cli_profile_separation_and_validation(self):
        report = {"profile": "atlas", "sentinel": True}
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            data_dir = root / "data"
            data_dir.mkdir()
            out_dir = root / "dist"
            with mock.patch.object(
                    package_mod, "build_atlas_package",
                    return_value=report) as atlas, \
                    mock.patch.object(
                        package_mod, "build_coast_package") as coast, \
                    mock.patch.object(
                        package_mod, "build_vector_package") as vector, \
                    mock.patch.object(
                        package_mod, "build_m2_package") as m2, \
                    mock.patch.object(package_mod, "generate_model") as m1:
                stdout = io.StringIO()
                with contextlib.redirect_stdout(stdout):
                    status = package_mod.main([
                        "--data", str(data_dir),
                        "--out-dir", str(out_dir),
                        "--profile", "atlas", "--fetch",
                    ])
                self.assertEqual(status, 0)
                atlas.assert_called_once_with(
                    data_dir, out_dir=out_dir, fetch=True)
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
                                "--profile", "atlas"] + extra)
                    self.assertNotEqual(caught.exception.code, 0)
                atlas.reset_mock()
                for extra in (
                        {"ranking": "exact"},
                        {"base_terms": 14000},
                        {"residual_terms": 2000}):
                    with self.assertRaises(ValueError):
                        package_mod.build_package(
                            data_dir, out_dir=out_dir, profile="atlas",
                            **extra)
                atlas.assert_not_called()
                coast.assert_not_called()
                vector.assert_not_called()
                m2.assert_not_called()
                m1.assert_not_called()
            with mock.patch.object(
                    package_mod, "build_atlas_package",
                    return_value=report) as atlas:
                result = package_mod.build_package(
                    data_dir, out_dir=out_dir, fetch=True,
                    profile="atlas", repo_root=root)
                self.assertIs(result, report)
                atlas.assert_called_once_with(
                    data_dir, out_dir=out_dir, fetch=True, repo_root=root)
                for kwargs in (
                        {"width": 2048}, {"terms": 11000},
                        {"iterations": 10}):
                    with self.assertRaises(ValueError):
                        package_mod.build_package(
                            data_dir, out_dir=out_dir, profile="atlas",
                            **kwargs)
            help_output = io.StringIO()
            with contextlib.redirect_stdout(help_output):
                with self.assertRaises(SystemExit) as caught:
                    package_mod.main(["--help"])
            self.assertEqual(caught.exception.code, 0)
            text = help_output.getvalue()
            for needle in ("atlas", "0.3.0", "rivers", "canals", "fords"):
                self.assertIn(needle, text)

    def test_atlas_budget_and_nonempty_layers_before_staging(self):
        model = synthetic_model()
        rivers = synthetic_rivers()
        canals = synthetic_canals()
        with tempfile.TemporaryDirectory() as work:
            root = make_fake_repo(Path(work) / "repo")
            out_dir = Path(work) / "dist"
            report = {"profile": "atlas", "sentinel": True}
            with mock.patch.object(
                    package_mod, "_stage_and_write_archive") as stage, \
                    mock.patch.object(
                        package_mod, "_package_vector_model",
                        return_value=report) as shared:
                under = dict(model)
                under["vector_edges"] = [(0.0, 0.0, 0.0, 1.0)] * 19984
                under["count"] = 19984
                result = package_mod.package_atlas_model(
                    under, rivers, canals, out_dir=out_dir, repo_root=root)
                self.assertIs(result, report)
                shared.assert_called_once()
                over = dict(model)
                over["vector_edges"] = [(0.0, 0.0, 0.0, 1.0)] * 19985
                over["count"] = 19985
                with self.assertRaises(ValueError):
                    package_mod.package_atlas_model(
                        over, rivers, canals, out_dir=out_dir,
                        repo_root=root)
                for bad_rivers, bad_canals in (
                        ([], canals), (rivers, []),
                        ([{"points": [(0.0, 0.0)]}], canals),
                        (rivers, [{"points": [(0.0, 0.0)]}]),
                        ([{"rank": 1, "points": [(0, 0), (0, 0)]}],
                         canals),
                        ([{"rank": 1, "points": [(0, 0), (1e-9, 0)]}],
                         canals),
                        (rivers,
                         [{"points": [(0, 0), (0, 1e-9)]}])):
                    with self.assertRaises(ValueError):
                        package_mod.package_atlas_model(
                            model, bad_rivers, bad_canals,
                            out_dir=out_dir, repo_root=root)
                shared.assert_called_once()
                stage.assert_not_called()
            self.assertFalse(out_dir.exists())


if __name__ == "__main__":
    unittest.main()
