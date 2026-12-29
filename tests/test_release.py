import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import unittest
from unittest import mock
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from PIL import Image

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "tests"))
import check_release  # noqa: E402
import package_mod  # noqa: E402
from test_atlas_profile import (  # noqa: E402
    ATLAS_MANIFEST,
    ATLAS_VERSION,
    make_fake_repo,
    synthetic_canals,
    synthetic_layers,
    synthetic_model,
    synthetic_rivers,
)

ZIP_NAME = f"f-earth_{ATLAS_VERSION}.zip"
TAR_NAME = f"f-earth_{ATLAS_VERSION}-source.tar.gz"
ZIP_ROOT = f"f-earth_{ATLAS_VERSION}"
TAR_ROOT = f"F-Earth-{ATLAS_VERSION}"
parts = ATLAS_VERSION.split(".")
OLDER_VERSION = ".".join(parts[:-1] + [str(max(int(parts[-1]) - 1, 0))])
if OLDER_VERSION == ATLAS_VERSION:
    OLDER_VERSION = ".".join(parts[:-1] + [str(int(parts[-1]) + 1)])

SOURCE_INPUTS = (
    "atlas/info.json",
    "atlas/changelog.txt",
    "LICENSE",
    "NOTICE.md",
    "data-src/NOTICE-atlas.md",
    "data-src/NOTICE-10m.md",
    "data-src/NOTICE-50m.md",
    "data-src/sources.json",
    "data-src/sources-50m.json",
    "data-src/sources-atlas.json",
    "data-src/sources-waterways.json",
    "tools/package_mod.py",
    "tools/requirements.txt",
    "README.md",
    "README.zh-CN.md",
)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_sums(directory, older=()):
    directory = Path(directory)
    names = [ZIP_NAME, TAR_NAME, *older]
    (directory / "SHA256SUMS").write_text(
        "".join(f"{digest(directory / name)}  {name}\n" for name in names),
        encoding="utf-8",
    )


def write_tar(path, entries, extra=()):
    with tarfile.open(path, "w:gz") as archive:
        for name, data in sorted(entries.items()):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(data))
        for info, data in extra:
            archive.addfile(info, None if data is None else io.BytesIO(data))


def read_tar(path):
    with tarfile.open(path, "r:gz") as archive:
        return {
            member.name: archive.extractfile(member).read()
            for member in archive.getmembers()
            if member.isfile()
        }


def rewrite_tar(path, remove=(), change=None, add=None, extra=()):
    entries = read_tar(path)
    for name in remove:
        entries.pop(name, None)
    entries.update(change or {})
    entries.update(add or {})
    write_tar(path, entries, extra)


def rewrite_zip(path, remove=(), change=None, add=None, modes=None):
    path = Path(path)
    change = change or {}
    add = add or {}
    modes = modes or {}
    with ZipFile(path) as archive:
        items = [(info, archive.read(info)) for info in archive.infolist()]
    temporary = path.with_suffix(".new")
    with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as archive:
        for info, data in items:
            if info.filename in remove:
                continue
            data = change.get(info.filename, data)
            clone = ZipInfo(info.filename, date_time=info.date_time)
            clone.compress_type = ZIP_DEFLATED
            clone.create_system = info.create_system
            clone.external_attr = modes.get(info.filename, info.external_attr)
            archive.writestr(clone, data)
        for name, data in add.items():
            info = ZipInfo(name)
            info.compress_type = ZIP_DEFLATED
            info.external_attr = modes.get(name, 0o100644 << 16)
            archive.writestr(info, data)
    os.replace(temporary, path)


def corrupt_zip_entry(path, arcname):
    path = Path(path)
    with ZipFile(path) as archive:
        info = archive.getinfo(arcname)
    raw = bytearray(path.read_bytes())
    offset = info.header_offset
    name_len = int.from_bytes(raw[offset + 26:offset + 28], "little")
    extra_len = int.from_bytes(raw[offset + 28:offset + 30], "little")
    start = offset + 30 + name_len + extra_len
    raw[start + max(0, info.compress_size // 2)] ^= 0xFF
    path.write_bytes(bytes(raw))


def signed_manifest(**updates):
    manifest = dict(ATLAS_MANIFEST)
    manifest.update(updates)
    return json.dumps(manifest, indent=2) + "\n"


def build_release(directory):
    directory = Path(directory)
    directory.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as work:
        repo = make_fake_repo(Path(work) / "repo")
        for name in ("LICENSE", "NOTICE.md", "data-src/NOTICE-atlas.md",
                     "data-src/NOTICE-50m.md", "data-src/NOTICE-10m.md"):
            target = repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((REPO / name).read_bytes())
        report = package_mod.package_atlas_model(
            synthetic_model(), synthetic_rivers(), synthetic_canals(),
            synthetic_layers(), directory, repo)
        assert Path(report["path"]).name == ZIP_NAME
        source = {}
        for name in SOURCE_INPUTS:
            origin = repo if (repo / name).is_file() else REPO
            source[f"{TAR_ROOT}/{name}"] = (origin / name).read_bytes()
        write_tar(directory / TAR_NAME, source)
    write_sums(directory)


def run_check(directory):
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = check_release.main(["--directory", str(directory)])
    return code, stdout.getvalue(), stderr.getvalue()


class ReleaseCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._temporary = tempfile.TemporaryDirectory()
        cls.base = Path(cls._temporary.name) / "base"
        build_release(cls.base)

    @classmethod
    def tearDownClass(cls):
        cls._temporary.cleanup()

    def copy_release(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        destination = Path(temporary.name) / "release"
        shutil.copytree(self.base, destination)
        return destination

    def assert_fails(self, directory, *needles):
        code, stdout, stderr = run_check(directory)
        self.assertNotEqual(code, 0, stdout)
        self.assertEqual(stdout, "")
        for needle in needles:
            self.assertIn(needle.lower(), stderr.lower())

    def test_valid_release_and_older_entries(self):
        release = self.copy_release()
        older_zip = f"f-earth_{OLDER_VERSION}.zip"
        older_tar = f"f-earth_{OLDER_VERSION}-source.tar.gz"
        (release / older_zip).write_bytes(b"older zip")
        (release / older_tar).write_bytes(b"older source")
        write_sums(release, older=(older_zip, older_tar))
        code, stdout, stderr = run_check(release)
        self.assertEqual(code, 0, stderr)
        self.assertIn(ATLAS_VERSION, stdout)
        self.assertEqual(stderr, "")

    def test_default_directory_anchored_to_repo_from_other_cwd(self):
        release = self.copy_release()
        with tempfile.TemporaryDirectory() as work:
            fake_repo = Path(work) / "repo"
            (fake_repo / "atlas").mkdir(parents=True)
            shutil.copyfile(REPO / "atlas" / "info.json",
                            fake_repo / "atlas" / "info.json")
            shutil.copytree(release, fake_repo / "dist" / "atlas")
            elsewhere = Path(work) / "elsewhere"
            elsewhere.mkdir()
            previous = Path.cwd()
            try:
                os.chdir(elsewhere)
                with mock.patch.object(check_release, "REPO_ROOT", fake_repo):
                    stdout, stderr = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stdout(stdout), \
                            contextlib.redirect_stderr(stderr):
                        code = check_release.main([])
                self.assertEqual(code, 0, stderr.getvalue())
            finally:
                os.chdir(previous)

    def test_sha256sums_reject_missing_duplicate_and_wrong_checksum(self):
        release = self.copy_release()
        path = release / "SHA256SUMS"
        original = path.read_text(encoding="utf-8")
        with self.subTest(kind="wrong checksum"):
            lines = original.splitlines()
            lines[0] = ("0" if lines[0][0] != "0" else "1") + lines[0][1:]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.assert_fails(release, "SHA256SUMS", "checksum")
        with self.subTest(kind="duplicate"):
            path.write_text(original + original.splitlines()[0] + "\n",
                            encoding="utf-8")
            self.assert_fails(release, "SHA256SUMS", "duplicate")
        with self.subTest(kind="missing"):
            path.write_text(original.splitlines()[0] + "\n", encoding="utf-8")
            self.assert_fails(release, "SHA256SUMS", "missing", TAR_NAME)

    def test_stale_zip_and_source_manifest_rejected(self):
        stale = dict(ATLAS_MANIFEST, version=OLDER_VERSION)
        stale_text = (json.dumps(stale, indent=2) + "\n").encode()
        with self.subTest(kind="stale ZIP"):
            release = self.copy_release()
            rewrite_zip(release / ZIP_NAME,
                        change={f"{ZIP_ROOT}/info.json": stale_text})
            write_sums(release)
            self.assert_fails(release, "info.json", "manifest")
        with self.subTest(kind="stale source"):
            release = self.copy_release()
            rewrite_tar(release / TAR_NAME,
                        change={f"{TAR_ROOT}/atlas/info.json": stale_text})
            write_sums(release)
            self.assert_fails(release, "source", "manifest")

    def test_zip_required_files_forbidden_paths_and_crc(self):
        with self.subTest(kind="missing shelf"):
            release = self.copy_release()
            rewrite_zip(release / ZIP_NAME,
                        remove={f"{ZIP_ROOT}/prototypes/shelf.lua"})
            write_sums(release)
            self.assert_fails(release, "prototypes/shelf.lua")
        with self.subTest(kind="missing biomes"):
            release = self.copy_release()
            rewrite_zip(release / ZIP_NAME,
                        remove={f"{ZIP_ROOT}/prototypes/biomes.lua"})
            write_sums(release)
            self.assert_fails(release, "prototypes/biomes.lua")
        with self.subTest(kind="settings and tests"):
            release = self.copy_release()
            rewrite_zip(release / ZIP_NAME, add={
                f"{ZIP_ROOT}/settings.lua": b"return {}\n",
                f"{ZIP_ROOT}/tests/probe.lua": b"-- probe\n",
            })
            write_sums(release)
            self.assert_fails(release, "settings.lua")
        with self.subTest(kind="executable mode"):
            release = self.copy_release()
            rewrite_zip(release / ZIP_NAME, modes={
                f"{ZIP_ROOT}/data.lua": 0o100755 << 16,
            })
            write_sums(release)
            self.assert_fails(release, "executable")
        with self.subTest(kind="unsafe path"):
            release = self.copy_release()
            rewrite_zip(release / ZIP_NAME, add={
                f"{ZIP_ROOT}/../escape.lua": b"-- escape\n",
            })
            write_sums(release)
            self.assert_fails(release, "ZIP", "path")
        with self.subTest(kind="CRC"):
            release = self.copy_release()
            corrupt_zip_entry(release / ZIP_NAME,
                              f"{ZIP_ROOT}/prototypes/generated/earth.lua")
            write_sums(release)
            self.assert_fails(release, "ZIP")

    def test_thumbnail_license_notice_and_source_url(self):
        with self.subTest(kind="thumbnail size"):
            release = self.copy_release()
            buffer = io.BytesIO()
            Image.new("RGB", (8, 8)).save(buffer, format="PNG")
            rewrite_zip(release / ZIP_NAME,
                        change={f"{ZIP_ROOT}/thumbnail.png": buffer.getvalue()})
            write_sums(release)
            self.assert_fails(release, "thumbnail")
        with self.subTest(kind="license mismatch"):
            release = self.copy_release()
            rewrite_zip(release / ZIP_NAME,
                        change={f"{ZIP_ROOT}/LICENSE": b"stale license\n"})
            write_sums(release)
            self.assert_fails(release, "LICENSE")
        with self.subTest(kind="notice credit"):
            release = self.copy_release()
            notice = b"SPDX-License-Identifier: GPL-3.0-only\n"
            rewrite_zip(release / ZIP_NAME,
                        change={f"{ZIP_ROOT}/NOTICE.md": notice})
            rewrite_tar(release / TAR_NAME,
                        change={f"{TAR_ROOT}/data-src/NOTICE-atlas.md": notice})
            write_sums(release)
            self.assert_fails(release, "notice", "Terra")
        with self.subTest(kind="source URL"):
            release = self.copy_release()
            with ZipFile(release / ZIP_NAME) as archive:
                source = archive.read(f"{ZIP_ROOT}/SOURCE.txt").decode()
            bad = source.replace(f"tree/v{ATLAS_VERSION}",
                                 f"tree/v{OLDER_VERSION}")
            rewrite_zip(release / ZIP_NAME,
                        change={f"{ZIP_ROOT}/SOURCE.txt": bad.encode()})
            write_sums(release)
            self.assert_fails(release, "SOURCE.txt")

    def test_changelog_version_and_separator(self):
        changelog = (REPO / "atlas" / "changelog.txt").read_text(encoding="utf-8")
        with self.subTest(kind="version"):
            release = self.copy_release()
            bad = changelog.replace(f"Version: {ATLAS_VERSION}",
                                    f"Version: {OLDER_VERSION}", 1).encode()
            rewrite_zip(release / ZIP_NAME,
                        change={f"{ZIP_ROOT}/changelog.txt": bad})
            rewrite_tar(release / TAR_NAME,
                        change={f"{TAR_ROOT}/atlas/changelog.txt": bad})
            write_sums(release)
            self.assert_fails(release, "changelog", "Version")
        with self.subTest(kind="separator"):
            release = self.copy_release()
            bad = ("-" * 98 + changelog[len("-" * 99):]).encode()
            rewrite_zip(release / ZIP_NAME,
                        change={f"{ZIP_ROOT}/changelog.txt": bad})
            rewrite_tar(release / TAR_NAME,
                        change={f"{TAR_ROOT}/atlas/changelog.txt": bad})
            write_sums(release)
            self.assert_fails(release, "changelog", "99")

    def test_source_archive_safety_inputs_and_root(self):
        with self.subTest(kind="missing input"):
            release = self.copy_release()
            rewrite_tar(release / TAR_NAME,
                        remove={f"{TAR_ROOT}/tools/requirements.txt"})
            write_sums(release)
            self.assert_fails(release, "source", "tools/requirements.txt")
        with self.subTest(kind="traversal"):
            release = self.copy_release()
            info = tarfile.TarInfo(f"{TAR_ROOT}/../escape.lua")
            info.size = 2
            rewrite_tar(release / TAR_NAME, extra=[(info, b"x\n")])
            write_sums(release)
            self.assert_fails(release, "source", "path")
        with self.subTest(kind="link"):
            release = self.copy_release()
            info = tarfile.TarInfo(f"{TAR_ROOT}/link.lua")
            info.type = tarfile.SYMTYPE
            info.linkname = "data.lua"
            rewrite_tar(release / TAR_NAME, extra=[(info, None)])
            write_sums(release)
            self.assert_fails(release, "source", "link")
        with self.subTest(kind="cache"):
            release = self.copy_release()
            info = tarfile.TarInfo(
                f"{TAR_ROOT}/data-src/cache/download.bin")
            info.size = 1
            rewrite_tar(release / TAR_NAME, extra=[(info, b"x")])
            write_sums(release)
            self.assert_fails(release, "data-src/cache")
        with self.subTest(kind=".aed"):
            release = self.copy_release()
            info = tarfile.TarInfo(f"{TAR_ROOT}/.aed/state")
            info.size = 1
            rewrite_tar(release / TAR_NAME, extra=[(info, b"x")])
            write_sums(release)
            self.assert_fails(release, ".aed")
        with self.subTest(kind="wrong root"):
            release = self.copy_release()
            old = f"F-Earth-{OLDER_VERSION}"
            entries = {
                name.replace(f"{TAR_ROOT}/", f"{old}/", 1): data
                for name, data in read_tar(release / TAR_NAME).items()
            }
            write_tar(release / TAR_NAME, entries)
            write_sums(release)
            self.assert_fails(release, "root", TAR_ROOT)

    def test_manifest_expectations(self):
        mutations = (
            ("title", {"title": "Other"}),
            ("homepage", {"homepage": "https://example.invalid/F-Earth"}),
            ("factorio", {"factorio_version": "2.0"}),
            ("dependencies", {"dependencies": ["base >= 2.1.24"]}),
            ("description", {"description": ""}),
        )
        for label, updates in mutations:
            with self.subTest(kind=label):
                release = self.copy_release()
                with tempfile.TemporaryDirectory() as work:
                    fake_repo = Path(work) / "repo"
                    (fake_repo / "atlas").mkdir(parents=True)
                    (fake_repo / "atlas" / "info.json").write_text(
                        signed_manifest(**updates), encoding="utf-8")
                    with mock.patch.object(check_release, "REPO_ROOT", fake_repo):
                        self.assert_fails(release, "manifest")


if __name__ == "__main__":
    unittest.main()
