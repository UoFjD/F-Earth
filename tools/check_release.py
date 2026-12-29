"""Verify a local release against the corresponding checkout without installing it."""
import argparse
import configparser
from datetime import date
import hashlib
import io
import json
from pathlib import Path
import re
import stat
import sys
import tarfile
from zipfile import BadZipFile, ZipFile
import zlib

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
HOME = "https://github.com/UoFjD/F-Earth"
COPIED = {
    "info.json": "atlas/info.json",
    "LICENSE": "LICENSE",
    "LICENSE-SeaRoute.txt": "data-src/LICENSE-SeaRoute.txt",
    "NOTICE.md": "data-src/NOTICE-atlas.md",
    "changelog.txt": "atlas/changelog.txt",
}
MOD_FILES = {
    *COPIED, "SOURCE.txt", "thumbnail.png", "data.lua", "control.lua",
    "locale/en/f-earth.cfg", "locale/zh-CN/f-earth.cfg",
    *(f"prototypes/{p}.lua" for p in ("atlas", "atlas_resources", "biomes",
        "start_bounds", "start_menu", "start_random", "terrain", "shelf", "spawn")),
    *(f"prototypes/generated/{p}.lua" for p in
      ("earth", "water", "climate", "relief", "ores", "volcanoes", "starts")),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_sums(directory, paths):
    sums = {}
    for line in (directory / "SHA256SUMS").read_text().splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"([a-fA-F0-9]{64}) [ *]([^/\\]+)", line)
        require(match, f"SHA256SUMS invalid entry {line!r}")
        digest, name = match.groups()
        require(name not in sums, f"SHA256SUMS duplicate entry for {name}")
        sums[name] = digest.lower()
    for path in paths:
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        require(sums.get(path.name) == digest, f"SHA256SUMS missing or incorrect for {path.name}")


def check_changelog(data, version):
    separator = "-" * 99
    entries = data.decode().split(separator + "\n")
    require(len(entries) > 1 and not entries[0], "changelog.txt must begin with 99 dashes")
    previous = None
    for entry in entries[1:]:
        lines = entry.splitlines()
        require(len(lines) >= 4 and re.fullmatch(r"Version: \d+\.\d+\.\d+", lines[0]),
                "changelog.txt invalid version header")
        current = tuple(map(int, lines[0][9:].split(".")))
        require(current < previous if previous else lines[0] == f"Version: {version}",
                f"changelog.txt out of order or stale at {lines[0]}")
        previous = current
        require(re.fullmatch(r"Date: \d{4}-\d\d-\d\d", lines[1]), "changelog.txt missing date")
        date.fromisoformat(lines[1][6:])
        require(re.fullmatch(r"  \S.*:", lines[2]) and lines[3].startswith("    - "),
                "changelog.txt missing category or item")
        for line in lines[2:]:
            require(not line or re.fullmatch(r"(?:  \S.*:|    - \S.*|      \S.*)", line)
                    and line == line.rstrip() and "\t" not in line, f"changelog.txt invalid line {line!r}")


def check_zip(path, info):
    with ZipFile(path) as archive:
        names = archive.namelist()
        expected = {f"{path.stem}/{name}" for name in MOD_FILES}
        require(len(names) == len(set(names)), "ZIP duplicate filenames")
        require(set(names) == expected, f"ZIP missing or unexpected paths {sorted(set(names) ^ expected)}")
        for member in archive.infolist():
            mode = member.external_attr >> 16
            require(not (mode & 0o111) and stat.S_IFMT(mode) in (0, stat.S_IFREG),
                    f"ZIP executable or link {member.filename}")
            require(member.file_size > 0, f"ZIP empty file {member.filename}")
        # read() verifies the CRC as it decompresses each member.
        files = {name: archive.read(f"{path.stem}/{name}") for name in MOD_FILES}
    for name, source in COPIED.items():
        require(files[name] == (ROOT / source).read_bytes(), f"ZIP {name} differs from {source}")
    require(b"GNU GENERAL PUBLIC LICENSE" in files["LICENSE"] and b"Version 3" in files["LICENSE"],
            "LICENSE must contain GNU GPL version 3")
    for term in (b"GPL-3.0-only", b"Terra Nauvis", b"Jake Mismas"):
        require(term in files["NOTICE.md"], f"NOTICE.md missing {term.decode()}")
    try:
        with Image.open(io.BytesIO(files["thumbnail.png"])) as image:
            require(image.format == "PNG" and image.size == (144, 144), "thumbnail.png must be 144x144 PNG")
            image.verify()
    except (OSError, SyntaxError, zlib.error) as exc:
        raise ValueError(f"Invalid thumbnail.png: {exc}") from exc
    version = info["version"]
    check_changelog(files["changelog.txt"], version)
    urls = files["SOURCE.txt"].decode().splitlines()
    for url in (f"{HOME}/tree/v{version}", f"{HOME}/releases/download/v{version}/{path.stem}-source.tar.gz"):
        require(url in urls, f"SOURCE.txt missing {url}")
    for lang in ("en", "zh-CN"):
        name = f"locale/{lang}/f-earth.cfg"
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read_string(files[name].decode())
        desc = cfg.get("mod-description", "f-earth", fallback="").strip()
        require(desc and (lang != "en" or desc == info["description"]), f"Invalid description in {name}")


def check_source(path, version):
    prefix = f"F-Earth-{version}"
    required = {"LICENSE", "NOTICE.md", "README.md", "README.zh-CN.md",
                "docs/build.md", "docs/build.zh-CN.md",
                "docs/portal/faq.md", "docs/portal/faq.zh-CN.md",
                "f-earth/prototypes/terrain.lua", "tools/requirements.txt"}
    for pattern in ("atlas/*.lua", "atlas/*.json", "atlas/locale/*.cfg", "atlas/changelog.txt",
                    "data-src/*.json", "data-src/*.csv", "data-src/*.md", "data-src/*.txt", "tools/*.py"):
        required.update(p.relative_to(ROOT).as_posix() for p in ROOT.glob(pattern))
    seen = set()
    with tarfile.open(path, "r|gz") as archive:
        for member in archive:
            name = member.name
            parts = name.split("/")
            require(parts[0] == prefix and "\\" not in name and
                    not {"", ".", "..", ".aed", "aed.toml", ".git", "cache", "__pycache__"}.intersection(parts),
                    f"Unexpected source path {name}")
            require(name not in seen, f"Duplicate source path {name}")
            seen.add(name)
            if member.isdir():
                continue
            require(member.isfile() and len(parts) > 1, f"Invalid source file or link {name}")
            rel = "/".join(parts[1:])
            if rel in required:
                require(archive.extractfile(member).read() == (ROOT / rel).read_bytes(),
                        f"Stale source input {rel}")
                required.remove(rel)
    require(not required, f"Missing source inputs {sorted(required)}")


def check_release(directory):
    directory = Path(directory)
    info = json.loads((ROOT / "atlas/info.json").read_text(encoding="utf-8"))
    for field, value in {"name": "f-earth", "title": "F-Earth", "factorio_version": "2.1",
                         "homepage": HOME, "dependencies": [
                             "base >= 2.1.24", "? alien-biomes >= 0.8.1", "? elevated-rails"]}.items():
        require(info.get(field) == value, f"Unexpected atlas/info.json {field}")
    require(not any(v for k, v in info.items() if k.endswith("_required")),
            "A required expansion feature would prevent Base-only play")
    version = info["version"]
    require(re.fullmatch(r"\d+\.\d+\.\d+", version)
            and max(map(int, version.split("."))) <= 65535, "Invalid atlas/info.json version")
    require(info["author"].strip() and 0 < len(info["description"].strip()) <= 500,
            "Invalid atlas/info.json author or description")
    mod = directory / f"f-earth_{version}.zip"
    source = directory / f"f-earth_{version}-source.tar.gz"
    check_sums(directory, (mod, source))
    check_zip(mod, info)
    check_source(source, version)
    return version


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT / "dist/atlas")
    try:
        print("Verified F-Earth", check_release(parser.parse_args().directory))
    except (ValueError, OSError, KeyError, BadZipFile, tarfile.TarError, configparser.Error,
            SyntaxError, zlib.error, EOFError) as exc:
        sys.exit(f"Release check failed: {exc}")
