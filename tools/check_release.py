"""Read-only local self-check for an F-Earth Atlas release directory."""
from __future__ import annotations

import argparse, hashlib, io, json, re, sys, tarfile
from pathlib import Path
from zipfile import ZipFile
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {"name": "f-earth", "title": "F-Earth",
            "homepage": "https://github.com/UoFjD/F-Earth",
            "factorio_version": "2.1",
            "dependencies": ["base >= 2.1.24", "? alien-biomes >= 0.8.1"]}
SEPARATOR, THUMBNAIL = "-" * 99, (144, 144)
REQUIRED_ZIP = (
    "info.json", "thumbnail.png", "changelog.txt", "LICENSE", "NOTICE.md",
    "SOURCE.txt", "data.lua", "control.lua", "prototypes/atlas.lua",
    "prototypes/biomes.lua", "prototypes/shelf.lua",
    "locale/en/f-earth.cfg", "locale/zh-CN/f-earth.cfg",
    *(f"prototypes/generated/{name}.lua" for name in
      ("earth", "water", "climate", "relief", "ores", "volcanoes", "starts")),
)
REQUIRED_SOURCE = (
    "atlas/info.json", "atlas/changelog.txt", "LICENSE", "NOTICE.md",
    "data-src/NOTICE-atlas.md", "data-src/NOTICE-10m.md",
    "data-src/NOTICE-50m.md", "data-src/sources.json",
    "data-src/sources-50m.json", "data-src/sources-atlas.json",
    "data-src/sources-waterways.json", "tools/package_mod.py",
    "tools/requirements.txt", "README.md", "README.zh-CN.md",
)
FORBIDDEN_ZIP_PARTS = {".git", ".aed", ".cache", "cache", "__pycache__",
                       ".pytest_cache", "tests", "test"}
EXECUTABLE_SUFFIXES = {".exe", ".dll", ".so", ".dylib", ".bat", ".cmd",
                       ".com", ".msi", ".sh", ".py", ".pyc", ".pyo",
                       ".ps1", ".jar", ".bin", ".elf"}


class ReleaseError(Exception):
    """A release check failed."""


def require(condition, message):
    if not condition:
        raise ReleaseError(message)


def decode(data, label):
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ReleaseError(f"{label} is not UTF-8") from exc


def sha256(path):
    digest = hashlib.sha256()
    try:
        with Path(path).open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
    except OSError as exc:
        raise ReleaseError(f"cannot read {path}: {exc}") from exc
    return digest.hexdigest()


def load_manifest(root):
    path = Path(root) / "atlas" / "info.json"
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReleaseError(f"cannot read release manifest {path}: {exc}") from exc
    require(isinstance(manifest, dict), "release manifest must be a JSON object")
    for field, expected in EXPECTED.items():
        require(manifest.get(field) == expected,
                f"release manifest {field} must be {expected!r}")
    for field in ("description", "version"):
        value = manifest.get(field)
        require(isinstance(value, str) and value.strip(),
                f"release manifest {field} is empty")
    return manifest


def check_checksums(directory, names):
    path = directory / "SHA256SUMS"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise ReleaseError(f"cannot read SHA256SUMS: {exc}") from exc
    found = {name: [] for name in names}
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        match = re.fullmatch(r"([0-9a-fA-F]{64})[ \t]+\*?(.+)", line)
        require(match, f"SHA256SUMS line {number} is malformed")
        filename = match.group(2).strip().replace("\\", "/").rsplit("/", 1)[-1]
        if filename in found:
            found[filename].append(match.group(1).lower())
    for name in names:
        entries = found[name]
        require(entries, f"SHA256SUMS missing entry for {name}")
        require(len(entries) == 1, f"SHA256SUMS duplicate entry for {name}")
        require(entries[0] == sha256(directory / name),
                f"SHA256SUMS checksum mismatch for {name}")


def check_zip_names(archive, root):
    infos = archive.infolist()
    require(infos, "ZIP archive is empty")
    seen = set()
    for info in infos:
        name = info.filename
        require(name not in seen, f"ZIP duplicate path: {name}")
        seen.add(name)
        require(not info.is_dir(), f"ZIP unexpected directory entry: {name}")
        require(name and "\x00" not in name and "\\" not in name and
                not name.startswith("/") and not re.match(r"^[A-Za-z]:", name),
                f"ZIP unsafe path: {name!r}")
        parts = name.split("/")
        require(all(part and part not in (".", "..") for part in parts),
                f"ZIP unsafe path: {name!r}")
        require(parts[0] == root and len(parts) > 1,
                f"ZIP entry outside single root {root}/: {name}")
        rel = "/".join(parts[1:])
        lower = [part.lower() for part in parts[1:]]
        require(not any(part in FORBIDDEN_ZIP_PARTS for part in lower),
                f"ZIP contains forbidden path: {rel}")
        require(Path(rel).name.lower() != "settings.lua",
                f"ZIP contains forbidden settings.lua: {rel}")
        require("probe" not in rel.lower(), f"ZIP contains probe file: {rel}")
        require(rel == "info.json" or Path(rel).name.lower() != "info.json",
                f"ZIP contains extra mod metadata: {rel}")
        require(Path(rel).suffix.lower() not in EXECUTABLE_SUFFIXES,
                f"ZIP contains executable file type: {rel}")
        require(not (((info.external_attr >> 16) & 0o777) & 0o111),
                f"ZIP entry has executable permissions: {rel}")


def read_zip(path, root):
    try:
        with ZipFile(path) as archive:
            check_zip_names(archive, root)
            try:
                bad = archive.testzip()
            except Exception as exc:
                raise ReleaseError(f"ZIP CRC/read failure: {exc}") from exc
            require(bad is None, f"ZIP CRC failure for {bad}")
            files = {}
            for rel in REQUIRED_ZIP:
                try:
                    data = archive.read(f"{root}/{rel}")
                except KeyError as exc:
                    raise ReleaseError(f"ZIP missing required file {rel}") from exc
                except Exception as exc:
                    raise ReleaseError(f"ZIP cannot read {rel}: {exc}") from exc
                require(data.strip(), f"ZIP required file is empty: {rel}")
                files[rel] = data
            return files
    except ReleaseError:
        raise
    except Exception as exc:
        raise ReleaseError(f"cannot read ZIP archive: {exc}") from exc


def locale_description(data, label):
    lines = decode(data, f"ZIP {label} locale").splitlines()
    try:
        start = lines.index("[mod-description]") + 1
    except ValueError as exc:
        raise ReleaseError(f"ZIP {label} locale missing [mod-description]") from exc
    for line in lines[start:]:
        if line.startswith("["):
            break
        if line.startswith("f-earth="):
            require(line.split("=", 1)[1].strip(), f"ZIP {label} description is empty")
            return
    raise ReleaseError(f"ZIP {label} locale missing f-earth description")


def check_thumbnail(data):
    try:
        with Image.open(io.BytesIO(data)) as image:
            require(image.format == "PNG", f"thumbnail format is {image.format}, expected PNG")
            require(image.size == THUMBNAIL, f"thumbnail size is {image.size}, expected 144x144")
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            image.load()
    except ReleaseError:
        raise
    except Exception as exc:
        raise ReleaseError(f"thumbnail is not a valid PNG: {exc}") from exc


def check_changelog(data, version):
    lines = decode(data, "changelog.txt").splitlines()
    require(lines and lines[0] == SEPARATOR, "changelog first line must be 99 dashes")
    require(len(lines) > 2 and lines[1] == f"Version: {version}",
            f"changelog first Version must be {version}")
    try:
        end = lines.index(SEPARATOR, 1)
    except ValueError:
        end = len(lines)
    entry = lines[2:end]
    require(any(line.strip().startswith("Date:") for line in entry),
            "changelog first entry missing Date")
    require(any(line.strip().startswith("-") for line in entry),
            "changelog first entry missing change item")


def check_zip_metadata(files, manifest, version):
    try:
        metadata = json.loads(decode(files["info.json"], "ZIP info.json"))
    except ValueError as exc:
        raise ReleaseError(f"ZIP info.json is invalid JSON: {exc}") from exc
    require(metadata == manifest, "ZIP metadata (info.json) does not match release manifest")
    check_thumbnail(files["thumbnail.png"])
    check_changelog(files["changelog.txt"], version)
    locale_description(files["locale/en/f-earth.cfg"], "English")
    locale_description(files["locale/zh-CN/f-earth.cfg"], "Chinese")
    license_text = decode(files["LICENSE"], "ZIP LICENSE")
    require("GNU GENERAL PUBLIC LICENSE" in license_text and "Version 3" in license_text,
            "ZIP LICENSE is not GNU GPL version 3")
    notice = decode(files["NOTICE.md"], "ZIP NOTICE.md")
    require("GPL-3.0-only" in notice, "ZIP NOTICE.md is missing GPL-3.0-only")
    require("Terra Nauvis" in notice, "ZIP NOTICE.md is missing Terra credit")
    homepage = manifest["homepage"].rstrip("/")
    archive_url = f"{homepage}/releases/download/v{version}/f-earth_{version}-source.tar.gz"
    tree_url = f"{homepage}/tree/v{version}"
    source_text = decode(files["SOURCE.txt"], "SOURCE.txt")
    require(archive_url in source_text,
            f"SOURCE.txt missing versioned source archive URL {archive_url}")
    require(tree_url in source_text, f"SOURCE.txt missing versioned source tree URL {tree_url}")


def check_source(path, root, manifest, zip_files):
    try:
        with tarfile.open(path, "r:gz") as archive:
            members = archive.getmembers()
            require(members, "source archive is empty")
            seen, files = set(), {}
            for member in members:
                raw = member.name
                require(raw and "\x00" not in raw and "\\" not in raw
                        and not raw.startswith("/"),
                        f"source archive unsafe path: {raw!r}")
                name = raw.rstrip("/") if member.isdir() else raw
                parts = name.split("/")
                require(all(part and part not in (".", "..") for part in parts),
                        f"source archive unsafe path: {raw!r}")
                require(parts[0] == root,
                        f"source archive entry outside single root {root}/: {raw}")
                require(name not in seen, f"source archive duplicate path: {name}")
                seen.add(name)
                require(not member.issym() and not member.islnk(),
                        f"source archive link not allowed: {raw}")
                require(member.isfile() or member.isdir(),
                        f"source archive unsupported member: {raw}")
                if len(parts) == 1:
                    require(member.isdir(), f"source archive root entry is not a directory: {raw}")
                    continue
                rel = "/".join(parts[1:])
                lower = [part.lower() for part in parts[1:]]
                require(not (rel == "data-src/cache" or rel.startswith("data-src/cache/")),
                        f"source archive forbidden cache path: {rel}")
                require(".aed" not in lower, f"source archive forbidden .aed path: {rel}")
                require("__pycache__" not in lower and not rel.endswith((".pyc", ".pyo")),
                        f"source archive forbidden cache path: {rel}")
                if member.isdir():
                    continue
                try:
                    files[rel] = archive.extractfile(member).read()
                except Exception as exc:
                    raise ReleaseError(f"source archive cannot read {rel}: {exc}") from exc
    except ReleaseError:
        raise
    except Exception as exc:
        raise ReleaseError(f"cannot read source archive: {exc}") from exc
    for rel in REQUIRED_SOURCE:
        require(rel in files, f"source archive missing required input {rel}")
        require(files[rel].strip(), f"source archive required input is empty: {rel}")
    try:
        metadata = json.loads(decode(files["atlas/info.json"], "source archive atlas/info.json"))
    except ValueError as exc:
        raise ReleaseError(f"source archive atlas/info.json is invalid JSON: {exc}") from exc
    require(metadata == manifest, "source archive atlas/info.json does not match release manifest")
    require(files["LICENSE"] == zip_files["LICENSE"],
            "ZIP LICENSE does not match source LICENSE")
    require(files["data-src/NOTICE-atlas.md"] == zip_files["NOTICE.md"],
            "ZIP NOTICE.md does not match source data-src/NOTICE-atlas.md")
    require(files["atlas/changelog.txt"] == zip_files["changelog.txt"],
            "ZIP changelog.txt does not match source atlas/changelog.txt")


def check_release(directory, repo_root=None):
    manifest = load_manifest(REPO_ROOT if repo_root is None else repo_root)
    version = manifest["version"]
    root_name = f"f-earth_{version}"
    zip_name, tar_name = f"{root_name}.zip", f"{root_name}-source.tar.gz"
    directory = Path(directory).expanduser().resolve()
    require(directory.is_dir(), f"release directory does not exist: {directory}")
    zip_path, tar_path = directory / zip_name, directory / tar_name
    require(zip_path.is_file(), f"missing release ZIP: {zip_path}")
    require(tar_path.is_file(), f"missing source archive: {tar_path}")
    require((directory / "SHA256SUMS").is_file(), f"missing SHA256SUMS in {directory}")
    check_checksums(directory, (zip_name, tar_name))
    zip_files = read_zip(zip_path, root_name)
    check_zip_metadata(zip_files, manifest, version)
    check_source(tar_path, f"F-Earth-{version}", manifest, zip_files)
    return version


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check a local F-Earth release directory without network access or extraction.")
    parser.add_argument("--directory", type=Path, default=REPO_ROOT / "dist" / "atlas",
                        help="release directory (default: <repository>/dist/atlas)")
    args = parser.parse_args(argv)
    try:
        version = check_release(args.directory)
    except Exception as exc:
        print(f"release check failed: {exc}", file=sys.stderr)
        return 1
    print(f"release check passed: f-earth {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
