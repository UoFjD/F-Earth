"""Exercise the release checks on small archives with a synthetic terrain model."""
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
import warnings
from zipfile import BadZipFile, ZipFile, ZipInfo

from test_atlas_profile import (ATLAS_MANIFEST, ATLAS_VERSION, REPO, package_mod,
                                synthetic_canals, synthetic_layers,
                                synthetic_model, synthetic_rivers)
import check_release

BASE = f"f-earth_{ATLAS_VERSION}"
ROOT = f"F-Earth-{ATLAS_VERSION}"
OTHER = "9.9.9"


class ReleaseChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as work:
            report = package_mod.package_atlas_model(
                synthetic_model(), synthetic_rivers(), synthetic_canals(), synthetic_layers(), work)
            with ZipFile(report["path"]) as z:
                cls.files = {key[len(BASE)+1:]: z.read(key) for key in z.namelist()}
        cls.sources = {p.relative_to(REPO).as_posix(): p.read_bytes()
                       for glob in ("*.md", "docs/build*.md", "docs/portal/faq*.md", "LICENSE",
                                    "tools/*.py", "tools/requirements.txt",
                                    "atlas/*", "atlas/locale/*.cfg", "f-earth/prototypes/terrain.lua",
                                    "data-src/*")
                       for p in REPO.glob(glob) if p.is_file()}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.zip = self.directory / (BASE + ".zip")
        self.tar = self.directory / (BASE + "-source.tar.gz")
        self.sums = self.directory / "SHA256SUMS"
        self.package()
        self.source()

    def package(self, updates=None, duplicate=False, executable=False):
        with ZipFile(self.zip, "w") as z:
            for name, data in {**self.files, **(updates or {})}.items():
                if data is not None:
                    info = ZipInfo(f"{BASE}/{name}")
                    info.external_attr = (0o100755 if executable else 0o100644) << 16
                    z.writestr(info, data)
            if duplicate:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    z.writestr(f"{BASE}/info.json", b"duplicate")

    def source(self, updates=None, root=ROOT, link=False):
        with tarfile.open(self.tar, "w:gz") as t:
            for name, data in {**self.sources, **(updates or {})}.items():
                if data is not None:
                    entry = tarfile.TarInfo(f"{root}/{name}")
                    entry.size = len(data)
                    t.addfile(entry, io.BytesIO(data))
            if link:
                entry = tarfile.TarInfo(f"{root}/link")
                entry.type, entry.linkname = tarfile.SYMTYPE, "LICENSE"
                t.addfile(entry)

    def sign(self):
        lines = [f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in (self.zip, self.tar)]
        self.sums.write_text("".join(lines))
        return lines

    def reject(self, reason):
        self.sign()
        with self.assertRaisesRegex(ValueError, reason):
            check_release.check_release(self.directory)

    def test_release_from_another_working_directory(self):
        self.sign()
        with self.sums.open("a") as out:
            out.write("0"*64 + "  f-earth_0.1.0.zip\n")
        subprocess.run([sys.executable, "-B", str(REPO/"tools/check_release.py"),
                        "--directory", "."], cwd=self.directory, check=True,
                       stdout=subprocess.PIPE)
        self.assertEqual(check_release.check_release(self.directory), ATLAS_VERSION)

    def test_checksums_must_identify_the_exact_pair(self):
        a, b = self.sign()
        for bad in (a, a+a+b, "0"*64+a[64:]+b, a.replace(BASE, "elsewhere/"+BASE)+b):
            with self.subTest(sums=bad), self.assertRaisesRegex(ValueError, "SHA256SUMS"):
                self.sums.write_text(bad)
                check_release.check_release(self.directory)

    def test_runtime_contents(self):
        for path in ("../escape.lua", "settings.lua", "another/info.json", ".aed/a",
                     "tests/check.lua", "bin.exe", "prototypes/probe.lua", "extra.zip"):
            with self.subTest(path=path):
                self.package({path: b"x"})
                self.reject("ZIP")
        for path in ("LICENSE", "NOTICE.md", "prototypes/start_menu.lua", "prototypes/spawn.lua",
                     "prototypes/generated/earth.lua", "data.lua", "changelog.txt"):
            with self.subTest(missing=path):
                self.package({path: None})
                self.reject("ZIP")
        self.package(duplicate=True)
        self.reject("duplicate")
        self.package(executable=True)
        self.reject("executable")

    def test_crc_is_checked_even_if_the_archive_has_been_resigned(self):
        payload = bytearray(self.zip.read_bytes())
        payload[payload.index(self.files["prototypes/start_menu.lua"])] ^= 1
        self.zip.write_bytes(payload)
        self.sign()
        with self.assertRaisesRegex(BadZipFile, "CRC"):
            check_release.check_release(self.directory)

    def test_release_text_and_thumbnail(self):
        changes = self.files["changelog.txt"]
        for name, data in [
            ("info.json", json.dumps(dict(ATLAS_MANIFEST, version=OTHER)).encode()),
            ("info.json", json.dumps(dict(ATLAS_MANIFEST, dependencies=[])).encode()),
            ("thumbnail.png", b"wrong format"),
            ("LICENSE", b"old"), ("NOTICE.md", b"missing credits"),
            ("SOURCE.txt", self.files["SOURCE.txt"].replace(b"v"+ATLAS_VERSION.encode(), b"v9")),
            ("changelog.txt", changes[1:]),
            ("changelog.txt", changes.replace(ATLAS_VERSION.encode(), b"9.9.9")),
            ("locale/en/f-earth.cfg", b"[mod-description]\nf-earth=wrong\n"),
            ("locale/zh-CN/f-earth.cfg", b"[mod-description]\nf-earth=\n"),
        ]:
            with self.subTest(file=name):
                self.package({name: data})
                self.reject(name)

    def test_source_contents(self):
        for path, data in [("docs/build.md", None), ("tools/requirements.txt", None), ("tools/terra_segments.py", None),
                           ("atlas/starts.json", b"old"), ("atlas/info.json", b"{}"),
                           ("data-src/volcanoes.csv", None), ("data-src/cache/a", b"x"),
                           ("data-src/deposit-exclusions.json", None),
                           ("../escape", b"x"), (".aed/state.db", b"x"), ("aed.toml", b"x")]:
            with self.subTest(path=path):
                self.source({path: data})
                self.reject("source")
        self.source(link=True)
        self.reject("source")
        self.source(root=f"F-Earth-{OTHER}")
        self.reject("source")
