"""Deterministic offline F-Earth M1 mod package builder."""
from __future__ import annotations

import os

for _thread_var in (
    "OPENBLAS_NUM_THREADS",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
):
    os.environ[_thread_var] = "1"

import argparse
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import numpy as np
from PIL import Image

import earth_source
import emit_earth
import fit_earth

REPO_ROOT = Path(__file__).resolve().parents[1]
WIDTH = 4096
TERMS = 11500
ITERATIONS = 20
THUMBNAIL_SIZE = 144
ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def collect_module_files(module_dir):
    """Select info.json plus Lua/cfg sources, never local generated or caches."""
    module_dir = Path(module_dir)
    files = []
    info = module_dir / "info.json"
    if not info.is_file():
        raise FileNotFoundError(f"missing module info.json at {info}")
    files.append(Path("info.json"))
    for pattern in ("**/*.lua", "**/*.cfg"):
        for path in sorted(module_dir.glob(pattern)):
            if not path.is_file():
                continue
            relative = path.relative_to(module_dir)
            parts = relative.parts
            if any(part.startswith(".") or part == "__pycache__"
                   for part in parts):
                continue
            if len(parts) >= 2 and parts[0] == "prototypes" and parts[1] == "generated":
                continue
            files.append(relative)
    return sorted(set(files), key=lambda item: item.as_posix())


def render_thumbnail(field, size=THUMBNAIL_SIZE):
    """Render a deterministic 144x144 Pacific orthographic globe PNG."""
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


def write_deterministic_zip(entries, path):
    with ZipFile(path, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for arcname in sorted(entries):
            info = ZipInfo(arcname, date_time=ZIP_TIMESTAMP)
            info.compress_type = ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = (0o100644 & 0xFFFF) << 16
            info.internal_attr = 0
            archive.writestr(info, entries[arcname],
                             compress_type=ZIP_DEFLATED, compresslevel=9)


def package_built_model(model, out_dir="dist", repo_root=None):
    """Assemble a deterministic mod zip around an already fitted model dict."""
    root = Path(repo_root).resolve() if repo_root is not None else REPO_ROOT
    module_dir = root / "f-earth"
    info = json.loads((module_dir / "info.json").read_text(encoding="utf-8"))
    name = str(info["name"])
    version = str(info["version"])
    root_name = f"{name}_{version}"
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"{root_name}.zip"

    module_files = collect_module_files(module_dir)
    license_path = root / "LICENSE"
    notice_path = root / "NOTICE.md"
    for required in (license_path, notice_path):
        if not required.is_file():
            raise FileNotFoundError(f"missing required package input {required}")

    with tempfile.TemporaryDirectory(prefix="f-earth-build-") as temp:
        build_root = Path(temp) / root_name
        for relative in module_files:
            destination = build_root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(module_dir / relative, destination)
        generated = build_root / "prototypes" / "generated" / "earth.lua"
        generated.parent.mkdir(parents=True, exist_ok=True)
        emit_earth.write_lua(
            generated, model["width"], model["height"], model["count"],
            model["digest"], model["fine_terms"], model["coarse_terms"])
        shutil.copyfile(license_path, build_root / "LICENSE")
        shutil.copyfile(notice_path, build_root / "NOTICE.md")
        (build_root / "thumbnail.png").write_bytes(
            render_thumbnail(model["field"], THUMBNAIL_SIZE))

        entries = {}
        for path in sorted(build_root.rglob("*")):
            if path.is_file():
                arcname = root_name + "/" + path.relative_to(build_root).as_posix()
                entries[arcname] = path.read_bytes()

        descriptor, temporary_zip = tempfile.mkstemp(
            prefix=".f-earth-package-", suffix=".zip", dir=out_dir)
        os.close(descriptor)
        try:
            write_deterministic_zip(entries, temporary_zip)
            os.replace(temporary_zip, zip_path)
        finally:
            if os.path.exists(temporary_zip):
                os.unlink(temporary_zip)

    terms = int(model["count"])
    agreement = 1.0 - float(model.get("sign_error", 0.0))
    archive_digest = sha256_file(zip_path)
    return {
        "path": str(zip_path),
        "zip": str(zip_path),
        "version": version,
        "terms": terms,
        "count": terms,
        "agreement": agreement,
        "sha256": archive_digest,
        "digest": model["digest"],
    }


def generate_model(data_dir, width=WIDTH, terms=TERMS, iterations=ITERATIONS,
                   fetch=False):
    if fetch:
        earth_source.fetch_missing_layers(data_dir)
    mask = earth_source.build_mask(data_dir, width)
    sdf = earth_source.signed_distance(mask)
    return fit_earth.fit_sdf(sdf, terms=terms, iterations=iterations)


def build_package(data_dir, out_dir="dist", fetch=False, width=WIDTH,
                  terms=TERMS, iterations=ITERATIONS, repo_root=None):
    model = generate_model(data_dir, width=width, terms=terms,
                           iterations=iterations, fetch=fetch)
    return package_built_model(model, out_dir=out_dir, repo_root=repo_root)


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Build the deterministic F-Earth M1 mod package")
    parser.add_argument("--data", required=True, type=Path,
                        help="directory with approved Natural Earth zip archives")
    parser.add_argument("--out-dir", type=Path, default=Path("dist"))
    parser.add_argument("--fetch", action="store_true",
                        help="download missing approved layers with sha256 verification")
    return parser.parse_args(argv)


def main(argv=None):
    args = _parse_args(argv)
    report = build_package(args.data, out_dir=args.out_dir, fetch=args.fetch)
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
