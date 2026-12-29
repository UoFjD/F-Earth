import contextlib
import copy
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock
from zipfile import ZipFile

import numpy as np
import shapely as sh

REPO = Path(__file__).resolve().parents[1]
ATLAS_MANIFEST = json.loads(
    (REPO / "atlas" / "info.json").read_text(encoding="utf-8"))
ATLAS_VERSION = ATLAS_MANIFEST["version"]
sys.path.insert(0, str(REPO / "tools"))
import atlas_water  # noqa: E402
import cell_winding  # noqa: E402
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
    shutil.copyfile(REPO / "data-src/LICENSE-SeaRoute.txt", notice_dir / "LICENSE-SeaRoute.txt")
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
    geometry = sh.box(-1.0, -1.0, 1.0, 1.0)
    return {
        "width": 32,
        "height": 16,
        "count": len(edges),
        "vector_edges": edges,
        "coarse_terms": coarse_terms,
        "digest": hashlib.sha256(b"atlas-synthetic-digest").hexdigest(),
        "sign_error": 0.125,
        "field": field,
        "coast_references": (geometry, geometry),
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


def synthetic_layers():
    return {key: (f"-- {key}\n", {"terms": 1}) for key in ("climate", "relief", "ores", "volcanoes")}


class AtlasProfileTests(unittest.TestCase):
    def test_release_metadata_and_license_from_repository(self):
        self.assertEqual(ATLAS_VERSION, package_mod.ATLAS_VERSION)
        self.assertEqual(ATLAS_MANIFEST["homepage"],
                         "https://github.com/UoFjD/F-Earth")
        self.assertEqual(ATLAS_MANIFEST["dependencies"], [
            "base >= 2.1.24", "? alien-biomes >= 0.8.1", "? elevated-rails"])

        def description_from(path):
            lines = path.read_text(encoding="utf-8").splitlines()
            return lines[lines.index("[mod-description]") + 1].split("=", 1)[1]

        description = description_from(REPO / "atlas/locale/en.cfg")
        chinese = description_from(REPO / "atlas/locale/zh-CN.cfg")
        self.assertEqual(ATLAS_MANIFEST["description"], description)
        catalog = json.loads((REPO / "atlas/starts.json").read_text())
        for text in (description, chinese):
            self.assertIn(str(sum(len(r["sites"]) for r in catalog["regions"])), text)
            self.assertIn(str(len(catalog["scales"])), text)
            self.assertIn("Space Age", text)
            self.assertIn("Alien Biomes", text)
        with tempfile.TemporaryDirectory() as work:
            report = package_mod.package_atlas_model(
                synthetic_model(), synthetic_rivers(), synthetic_canals(),
                synthetic_layers(), work)
            path = Path(report["path"])
            self.assertEqual(path.name, f"f-earth_{ATLAS_VERSION}.zip")
            with ZipFile(path) as archive:
                def read(name):
                    return archive.read(f"{path.stem}/{name}").decode()
                meta = json.loads(read("info.json"))
                self.assertEqual(meta, ATLAS_MANIFEST)
                self.assertEqual(meta["version"], ATLAS_VERSION)
                self.assertEqual(meta["dependencies"], [
                    "base >= 2.1.24", "? alien-biomes >= 0.8.1", "? elevated-rails"])
                self.assertNotIn("license", meta)  # Set separately on the Mod Portal.
                changelog = read("changelog.txt")
                self.assertEqual(changelog.splitlines()[:2], [
                    "-" * 99, f"Version: {ATLAS_VERSION}"])
                self.assertEqual(read("LICENSE"), (REPO / "LICENSE").read_text())
                self.assertEqual(read("LICENSE-SeaRoute.txt"),
                                 (REPO / "data-src/LICENSE-SeaRoute.txt").read_text())
                notice = read("NOTICE.md")
                self.assertIn("SPDX-License-Identifier: GPL-3.0-only", notice)
                self.assertIn("Copyright (C) 2026 Jake Mismas", notice)
                self.assertIn("2026-12-28", notice)
                source = read("SOURCE.txt")
                homepage = ATLAS_MANIFEST["homepage"].rstrip("/")
                self.assertIn(
                    f"{homepage}/releases/download/v{ATLAS_VERSION}/"
                    f"f-earth_{ATLAS_VERSION}-source.tar.gz", source)
                self.assertIn(f"{homepage}/tree/v{ATLAS_VERSION}", source)
                self.assertIn("GPL-3.0-only", source)
                self.assertIn("rebuild", source)
                self.assertIn("docs/build.md", source)
                self.assertIn("docs/build.zh-CN.md", source)
                self.assertIn(f"f-earth={description}\n",
                              read("locale/en/f-earth.cfg"))
                self.assertIn(f"f-earth={chinese}\n",
                              read("locale/zh-CN/f-earth.cfg"))

    def test_atlas_archive_staging_report_and_source_immutability(self):
        model = synthetic_model()
        rivers, canals, layers = synthetic_rivers(), synthetic_canals(), synthetic_layers()
        original = copy.deepcopy(model)
        with tempfile.TemporaryDirectory() as work:
            root = make_fake_repo(Path(work) / "repo")
            def snapshot():
                return {f.relative_to(root): f.read_bytes() for f in root.rglob("*") if f.is_file()}

            before = snapshot()
            out_dir = Path(work) / "dist"
            geometry = model["coast_references"][1]
            program = cell_winding.compile_cells(geometry, shelf=True)
            with mock.patch.object(package_mod, "render_thumbnail", return_value=b"THUMB"):
                report = package_mod.package_atlas_model(model, rivers, canals, layers, out_dir, root)
                path = out_dir / f"f-earth_{ATLAS_VERSION}.zip"
                content = path.read_bytes()
                again = package_mod.package_atlas_model(model, rivers, canals, layers, out_dir, root)
            self.assertEqual(report, again)
            self.assertEqual(content, path.read_bytes())
            self.assertEqual(snapshot(), before)
            np.testing.assert_array_equal(model.pop("field"), original.pop("field"))
            self.assertEqual(model, original)
            self.assertEqual(report["profile"], "atlas")
            self.assertEqual(report["version"], ATLAS_VERSION)
            self.assertEqual(report["warp"], f"atlas:{ATLAS_VERSION}")
            self.assertEqual(report["cells"], program.stats)
            self.assertEqual(report["index_noise_calls"], 2)
            self.assertEqual(sorted(program.columns),
                             ["fe_cell_column_0", "fe_cell_column_1"])
            self.assertEqual(report["sha256"], hashlib.sha256(content).hexdigest())
            self.assertEqual(report["digest"], model["digest"])
            self.assertAlmostEqual(report["agreement"], .875)
            water = report["atlas"]["water"]
            self.assertEqual((water["river_segments"], water["canal_segments"]), (2, 2))
            self.assertEqual(report["hook_noise_calls"], 10)
            self.assertEqual(report["atlas_terms"], 5 + 4 + 10)
            self.assertEqual(report["start_sites"], 107)
            self.assertGreater(report["land_windows"], 0)
            self.assertEqual(report["combined_terms"],
                             2 + 2 + 8 + 19 + 107 + report["land_windows"] + 2)
            json.dumps(report)
            with ZipFile(path) as archive:
                def read(name):
                    return archive.read(path.stem + "/" + name).decode()
                names = archive.namelist()
                self.assertEqual(names, sorted(names))
                self.assertTrue(all(k.startswith(path.stem + "/") for k in names))
                meta = json.loads(read("info.json"))
                self.assertEqual(meta["version"], ATLAS_VERSION)
                self.assertEqual(meta["dependencies"], ATLAS_MANIFEST["dependencies"])
                self.assertEqual(read("prototypes/biomes.lua"), (root / "atlas/biomes.lua").read_text())
                starts = read("prototypes/generated/starts.lua")
                self.assertIn("  well = {", starts)
                self.assertIn("    tiles = {{12,-4},{8,-10},{0,-14},{-6,-13},"
                              "{-10,9},{-4,13},{5,12},{11,6}},", starts)
                self.assertFalse(any("alien-biomes" in f for f in names))
                self.assertNotIn(path.stem + "/prototypes/config.lua", names)
                self.assertEqual(read("NOTICE.md"), "FIXTURE ATLAS NOTICE\n")
                self.assertEqual(read("LICENSE"), "FIXTURE LICENSE\n")
                self.assertEqual(read("thumbnail.png"), "THUMB")
                earth = read("prototypes/generated/earth.lua")
                self.assertEqual(earth, emit_earth.emit_vector_lua(
                    model["width"], model["height"], model["count"], model["digest"],
                    model["coarse_terms"], model["vector_edges"], bent=True,
                    optimized=True, rebase=True, cell_program=program))
                for column in program.columns:
                    self.assertIn(f'name = "{column}"', earth)
                expected = {key: value[0] for key, value in layers.items()}
                expected["water"] = atlas_water.emit_waterways(rivers, canals)
                for name, text in expected.items():
                    lua = read(f"prototypes/generated/{name}.lua")
                    self.assertEqual(lua, text)
                    self.assertEqual(report["atlas"][name]["sha256"], hashlib.sha256(lua.encode()).hexdigest())
                for src, dest in (("atlas", "atlas"),
                                  ("resources", "atlas_resources")):
                    self.assertEqual(read(f"prototypes/{dest}.lua"), (root/"atlas"/f"{src}.lua").read_text())
                self.assertTrue(read("data.lua").endswith(
                    'require("prototypes.atlas")\nrequire("prototypes.shelf")\n'))
                shelf = read("prototypes/shelf.lua")
                self.assertIn("fe-coastal-water", shelf)
                self.assertIn("fe_bend_u2-fe_bend_u1", shelf)
                self.assertNotIn("@NEAR@", shelf)
                self.assertNotIn("word2", shelf)  # Only two columns in this fixture.
                self.assertNotIn(path.stem + "/settings.lua", names)
                self.assertFalse(any("atlas_settings" in f or f.endswith("atlas.cfg") for f in names))
                self.assertNotIn("settings.startup", read("prototypes/atlas.lua"))
                self.assertNotIn("_on", read("prototypes/generated/water.lua"))

    def test_atlas_optional_dependency_preserves_source_info(self):
        model = synthetic_model()
        rivers, canals, layers = synthetic_rivers(), synthetic_canals(), synthetic_layers()
        with tempfile.TemporaryDirectory() as work:
            root = make_fake_repo(Path(work) / "repo")
            manifest_path = root / "atlas" / "info.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["version"], ATLAS_VERSION)
            manifest["dependencies"] = [
                "base >= 2.1.24", "existing-mod >= 1.2.3",
                "? alien-biomes >= 0.8.1"]
            manifest_path.write_text(
                json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            before = manifest_path.read_bytes()
            legacy_path = root / "f-earth" / "info.json"
            legacy_before = legacy_path.read_bytes()
            out_dir = Path(work) / "dist"
            with mock.patch.object(package_mod, "render_thumbnail", return_value=b"THUMB"):
                package_mod.package_atlas_model(
                    model, rivers, canals, layers, out_dir, root)
            self.assertEqual(manifest_path.read_bytes(), before)
            self.assertEqual(legacy_path.read_bytes(), legacy_before)
            with ZipFile(out_dir / f"f-earth_{ATLAS_VERSION}.zip") as archive:
                meta = json.loads(archive.read(
                    f"f-earth_{ATLAS_VERSION}/info.json"))
            self.assertEqual(meta, manifest)
            self.assertEqual(meta["dependencies"], manifest["dependencies"])

    def test_atlas_rejects_a_mismatched_release_manifest(self):
        with tempfile.TemporaryDirectory() as work:
            root = make_fake_repo(Path(work) / "repo")
            # A real build needs only terrain.lua from the historical mod directory.
            (root / "f-earth/info.json").unlink()
            package_mod.package_atlas_model(synthetic_model(), synthetic_rivers(),
                                            synthetic_canals(), synthetic_layers(), work, root)
            manifest = root / "atlas/info.json"
            manifest.write_text(json.dumps(dict(ATLAS_MANIFEST, version="9.9.9")))
            with self.assertRaisesRegex(ValueError, "version"):
                package_mod.package_atlas_model(synthetic_model(), synthetic_rivers(),
                                                synthetic_canals(), synthetic_layers(), work, root)

    def test_default_is_the_complete_world(self):
        with mock.patch.object(package_mod,"build_atlas_package",return_value={}) as build:
            with contextlib.redirect_stdout(io.StringIO()):
                package_mod.main(["--data", "cache"])
            build.assert_called_once_with(
                Path("cache"), out_dir=Path("dist"), fetch=False, profile="atlas")
            package_mod.build_package(Path("cache"))
            self.assertEqual(build.call_count, 2)

    def test_build_atlas_package_calls_expected_inputs(self):
        model = synthetic_model()
        rivers, canals, layers = synthetic_rivers(), synthetic_canals(), synthetic_layers()
        expected_model = dict(model, coast_references=("original", "playable"))
        with (mock.patch.object(package_mod.vector_model, "build_playable_model",
                                side_effect=lambda *a, **k: expected_model) as build,
              mock.patch.object(package_mod.build_waterways, "build_network", return_value=(rivers, {})) as river_reader,
              mock.patch.object(package_mod.atlas_canals, "load_canals", return_value=canals) as canal_reader,
              mock.patch.object(package_mod, "_atlas_layers", return_value=layers) as rest,
              mock.patch.object(package_mod, "package_atlas_model") as package):
            for profile in package_mod.ATLAS_PROFILES:
                for fetch in (False, True):
                    package_mod.build_atlas_package(
                        "data", "out", fetch, repo_root="repo", profile=profile)
                    build.assert_called_with(
                        "data", fetch=fetch, refine_triangles=True,
                        include_geometries=True)
                    river_reader.assert_called_with(
                        "data", ("original", "playable"), fetch=fetch)
                    canal_reader.assert_called_with(
                        "data", model["vector_edges"], fetch=fetch)
                    rest.assert_called_with(
                        "data", expected_model, "playable", fetch=fetch)
                    package.assert_called_with(
                        expected_model, rivers, canals, layers,
                        out_dir="out", repo_root="repo", profile=profile)
            with self.assertRaisesRegex(ValueError, "Unknown Atlas profile"):
                package_mod.build_atlas_package("data", "out", profile="bogus")
        without = dict(model)
        without.pop("coast_references")
        with mock.patch.object(package_mod.vector_model, "build_playable_model",
                               return_value=without):
            with self.assertRaisesRegex(ValueError, "coast_references"):
                package_mod.build_atlas_package("data", "out")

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
                    data_dir, out_dir=out_dir, fetch=True, profile="atlas")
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
                    data_dir, out_dir=out_dir, fetch=True, repo_root=root,
                    profile="atlas")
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
            for needle in ("atlas", ATLAS_VERSION, "atlas-vertices", "0.4.4",
                           "atlas-cells", "0.4.5", "rivers", "canals", "fords"):
                self.assertIn(needle, text)
            self.assertNotIn("0.4.3", text)

    def test_atlas_research_profiles_cli_routing_and_m2_rejection(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            data_dir = root / "data"
            data_dir.mkdir()
            for profile in (package_mod.ATLAS_VERTICES_PROFILE,
                            package_mod.ATLAS_CELLS_PROFILE):
                report = {"profile": profile, "sentinel": True}
                out_dir = root / ("dist-" + profile)
                expected = {"profile": profile}
                with mock.patch.object(
                        package_mod, "build_atlas_package",
                        return_value=report) as atlas, \
                        mock.patch.object(
                            package_mod, "build_m2_package") as m2:
                    stdout = io.StringIO()
                    with contextlib.redirect_stdout(stdout):
                        status = package_mod.main([
                            "--data", str(data_dir), "--out-dir", str(out_dir),
                            "--profile", profile, "--fetch"])
                    self.assertEqual(status, 0)
                    atlas.assert_called_once_with(
                        data_dir, out_dir=out_dir, fetch=True, **expected)
                    self.assertEqual(json.loads(stdout.getvalue()), report)
                    atlas.reset_mock()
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
                    atlas.assert_not_called()
                    m2.assert_not_called()
                with mock.patch.object(
                        package_mod, "build_atlas_package",
                        return_value=report) as atlas:
                    result = package_mod.build_package(
                        data_dir, out_dir=out_dir, fetch=True,
                        profile=profile, repo_root=root)
                    self.assertIs(result, report)
                    atlas.assert_called_once_with(
                        data_dir, out_dir=out_dir, fetch=True, repo_root=root,
                        **expected)
                    for kwargs in (
                            {"ranking": "exact"}, {"base_terms": 14000},
                            {"residual_terms": 2000}, {"width": 2048}):
                        with self.assertRaises(ValueError):
                            package_mod.build_package(
                                data_dir, out_dir=out_dir, profile=profile,
                                **kwargs)

    def test_atlas_vertices_profile_archive_and_winding(self):
        model = synthetic_model()
        rivers, canals, layers = synthetic_rivers(), synthetic_canals(), synthetic_layers()
        stub = types.ModuleType("vertex_winding")
        stub.winding_expression = mock.Mock(return_value="VERTEX_WINDING")
        with tempfile.TemporaryDirectory() as work:
            root = make_fake_repo(Path(work) / "repo")
            source_info = (root / "f-earth" / "info.json").read_bytes()
            out_dir = Path(work) / "dist"
            with mock.patch.dict(sys.modules, {"vertex_winding": stub}), \
                    mock.patch.object(package_mod, "render_thumbnail",
                                      return_value=b"THUMB"):
                report = package_mod.package_atlas_model(
                    model, rivers, canals, layers, out_dir, root,
                    profile=package_mod.ATLAS_VERTICES_PROFILE)
            path = out_dir / "f-earth_0.4.4.zip"
            self.assertTrue(path.is_file())
            self.assertEqual(report["profile"], "atlas-vertices")
            self.assertEqual(report["version"], "0.4.4")
            self.assertEqual(report["warp"], "atlas-vertices:0.4.4")
            self.assertNotIn("cells", report)
            stub.winding_expression.assert_called_once_with(
                model["vector_edges"])
            with ZipFile(path) as archive:
                meta = json.loads(archive.read("f-earth_0.4.4/info.json"))
                self.assertNotIn(path.stem + "/changelog.txt", archive.namelist())
                self.assertNotIn(path.stem + "/SOURCE.txt", archive.namelist())
                self.assertEqual(meta["version"], "0.4.4")
                self.assertEqual(meta["dependencies"], [
                    "base >= 2.1.24", "? alien-biomes >= 0.8.1"])
                earth = archive.read(
                    "f-earth_0.4.4/prototypes/generated/earth.lua").decode()
                self.assertIn('vector_winding = "VERTEX_WINDING",', earth)
            self.assertEqual(
                (root / "f-earth" / "info.json").read_bytes(), source_info)
        stub.winding_expression.reset_mock()
        with mock.patch.dict(sys.modules, {"vertex_winding": stub}):
            legacy = emit_earth.emit_vector_lua(
                model["width"], model["height"], model["count"], model["digest"],
                model["coarse_terms"], model["vector_edges"],
                bent=True, optimized=True, rebase=True)
        self.assertIn("fe_lat0", legacy)
        stub.winding_expression.assert_not_called()
        with self.assertRaisesRegex(ValueError, "vertices winding"):
            emit_earth.emit_vector_lua(
                model["width"], model["height"], model["count"], model["digest"],
                model["coarse_terms"], model["vector_edges"],
                bent=True, optimized=True, rebase=False, vertices=True)

    def test_atlas_cells_profile_archive_and_winding(self):
        model = synthetic_model()
        rivers, canals, layers = synthetic_rivers(), synthetic_canals(), synthetic_layers()
        geometry = model["coast_references"][1]
        program = cell_winding.compile_cells(geometry, inline=True)
        with tempfile.TemporaryDirectory() as work:
            root = make_fake_repo(Path(work) / "repo")
            out_dir = Path(work) / "dist"
            with mock.patch.object(package_mod, "render_thumbnail",
                                   return_value=b"THUMB"):
                report = package_mod.package_atlas_model(
                    model, rivers, canals, layers, out_dir, root,
                    profile=package_mod.ATLAS_CELLS_PROFILE)
            path = out_dir / "f-earth_0.4.5.zip"
            self.assertTrue(path.is_file())
            self.assertEqual(report["profile"], "atlas-cells")
            self.assertEqual(report["version"], "0.4.5")
            self.assertEqual(report["warp"], "atlas-cells:0.4.5")
            self.assertEqual(report["cells"], program.stats)
            self.assertEqual(report["index_noise_calls"], 2)
            self.assertEqual(report["atlas_terms"], 5 + 4 + 10)
            self.assertEqual(report["combined_terms"],
                             2 + 2 + 8 + 19 + 107 + report["land_windows"] + 2)
            with ZipFile(path) as archive:
                meta = json.loads(archive.read("f-earth_0.4.5/info.json"))
                self.assertEqual(meta["version"], "0.4.5")
                earth = archive.read(
                    "f-earth_0.4.5/prototypes/generated/earth.lua").decode()
                self.assertEqual(earth, emit_earth.emit_vector_lua(
                    model["width"], model["height"], model["count"], model["digest"],
                    model["coarse_terms"], model["vector_edges"], bent=True,
                    optimized=True, rebase=True, cell_program=program))
                self.assertNotIn('name = "fe_cell_column_', earth)
                self.assertNotIn(path.stem + "/prototypes/shelf.lua", archive.namelist())
        with self.assertRaisesRegex(ValueError, "combine"):
            emit_earth.emit_vector_lua(
                model["width"], model["height"], model["count"], model["digest"],
                model["coarse_terms"], model["vector_edges"],
                bent=True, optimized=True, rebase=True, vertices=True,
                cell_program=program)
        with self.assertRaisesRegex(ValueError, "cells winding"):
            emit_earth.emit_vector_lua(
                model["width"], model["height"], model["count"], model["digest"],
                model["coarse_terms"], model["vector_edges"],
                bent=True, optimized=True, rebase=False, cell_program=program)

    def test_invalid_layers_and_vertices_skip_index_construction(self):
        model = synthetic_model()
        rivers, canals, layers = synthetic_rivers(), synthetic_canals(), synthetic_layers()
        with mock.patch.object(cell_winding, "compile_cells") as compile_cells:
            with self.assertRaisesRegex(ValueError, "climate"):
                package_mod.package_atlas_model(model, rivers, canals, {})
            with self.assertRaisesRegex(ValueError, "Unknown Atlas profile"):
                package_mod.package_atlas_model(
                    model, rivers, canals, layers, profile="atlas-nope")
            del model["coast_references"]
            with self.assertRaisesRegex(ValueError, "coast_references"):
                package_mod.package_atlas_model(model, rivers, canals, layers)
            # Only the vertices profile can be packaged with just the edge list.
            with mock.patch.object(package_mod, "_package_vector_model", return_value={}):
                report = package_mod.package_atlas_model(
                    model, rivers, canals, layers, profile="atlas-vertices")
            self.assertNotIn("cells", report)
            compile_cells.assert_not_called()

    def test_atlas_budget_and_nonempty_layers_before_staging(self):
        model = synthetic_model()
        rivers = synthetic_rivers()
        canals = synthetic_canals()
        with tempfile.TemporaryDirectory() as work:
            root = make_fake_repo(Path(work) / "repo")
            out_dir = Path(work) / "dist"
            report = {"profile": "atlas", "sentinel": True}
            vertices_report = {"profile": "atlas-vertices", "sentinel": True}
            with mock.patch.object(
                    package_mod, "_stage_and_write_archive") as stage, \
                    mock.patch.object(
                        package_mod, "_package_vector_model",
                        side_effect=[report, vertices_report]) as shared:
                under = dict(model)
                import atlas_starts
                slots = len(atlas_starts.land_windows(model["field"], rivers + canals))
                calls = sum(expr.count("spot_noise{")
                            for expr in cell_winding.compile_cells(
                                model["coast_references"][1]).fields.values())
                self.assertEqual(calls, 2)
                room = 19999 - (2 + 8 + 19 + 107 + calls) - slots
                under["vector_edges"] = [(0.0, 0.0, 0.0, 1.0)] * room
                under["count"] = room
                result = package_mod.package_atlas_model(
                    under, rivers, canals, synthetic_layers(), out_dir=out_dir, repo_root=root)
                self.assertIs(result, report)
                self.assertEqual(result["combined_terms"], 19999)
                self.assertEqual(result["index_noise_calls"], calls)
                self.assertEqual(shared.call_count, 1)
                over = dict(model)
                over["vector_edges"] = [(0.0, 0.0, 0.0, 1.0)] * (room + 1)
                over["count"] = room + 1
                with self.assertRaisesRegex(ValueError, "below 20000"):
                    package_mod.package_atlas_model(
                        over, rivers, canals, synthetic_layers(), out_dir=out_dir,
                        repo_root=root)
                # Without cell lookups the same edge budget would still fit.
                without_calls = dict(model)
                without_calls["vector_edges"] = [(0.0, 0.0, 0.0, 1.0)] * (room + calls)
                without_calls["count"] = room + calls
                vertices = package_mod.package_atlas_model(
                    without_calls, rivers, canals, synthetic_layers(),
                    out_dir=out_dir, repo_root=root,
                    profile=package_mod.ATLAS_VERTICES_PROFILE)
                self.assertEqual(vertices["combined_terms"], 19999)
                self.assertNotIn("cells", vertices)
                self.assertEqual(shared.call_count, 2)
                for layers in ({}, {k: v for k, v in synthetic_layers().items() if k != "volcanoes"},
                               {**synthetic_layers(), "ores": ("", {"terms": 2})}):
                    with self.assertRaises(ValueError):
                        package_mod.package_atlas_model(model, rivers, canals, layers)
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
                            model, bad_rivers, bad_canals, synthetic_layers(),
                            out_dir=out_dir, repo_root=root)
                self.assertEqual(shared.call_count, 2)
                stage.assert_not_called()
            self.assertFalse(out_dir.exists())


if __name__ == "__main__":
    unittest.main()
