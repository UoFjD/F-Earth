"""Build the complete F-Earth world or an explicit research profile."""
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
import numbers
from pathlib import Path
import re
import shutil
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import numpy as np
from PIL import Image

import atlas_canals
import atlas_starts
import build_waterways
import earth_source
import emit_earth
import fit_earth
import generalize
import hybrid
import vector_model

REPO_ROOT = Path(__file__).resolve().parents[1]
WIDTH = 4096
TERMS = 11500
ITERATIONS = 20
THUMBNAIL_SIZE = 144
ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
M2_PROFILE = "m2"
M2_VERSION = "0.2.0"
M2_WIDTH = 16384
M2_FIT_WIDTH = 4096
M2_ITERATIONS = 20
M2_BASE_TERMS = 14000
M2_RESIDUAL_TERMS = 2000
M2_COARSE_TERMS = 544
M2_RANKINGS = ("exact", "area", "linear", "mlp")
VECTOR_PROFILE = "vector"
VECTOR_VERSION = "0.2.1"
COAST_PROFILE = "coast"
COAST_VERSION = "0.2.3"
COAST_REFERENCE_PROFILE = "coast-022"
COAST_REFERENCE_VERSION = "0.2.2"
COAST_WARP_NOISE_CALLS = 8
ATLAS_PROFILE = "atlas"
ATLAS_MANIFEST = json.loads(
    (REPO_ROOT / "atlas" / "info.json").read_text(encoding="utf-8"))
ATLAS_VERSION = ATLAS_MANIFEST["version"]
ATLAS_VERTICES_PROFILE = "atlas-vertices"
ATLAS_VERTICES_VERSION = "0.4.4"
ATLAS_CELLS_PROFILE = "atlas-cells"
ATLAS_CELLS_VERSION = "0.4.5"
ATLAS_VERSIONS = {
    ATLAS_PROFILE: ATLAS_VERSION,
    ATLAS_VERTICES_PROFILE: ATLAS_VERTICES_VERSION,
    ATLAS_CELLS_PROFILE: ATLAS_CELLS_VERSION,
}
ATLAS_PROFILES = tuple(ATLAS_VERSIONS)
ATLAS_OPTIONAL_DEPENDENCY = "? alien-biomes >= 0.8.1"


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


def _thumbnail_corner(source, rows, cols):
    values = np.asarray(source[rows, cols], dtype=np.float64)
    return np.nan_to_num(values, nan=0.0, posinf=8.0, neginf=-8.0)


def render_thumbnail(field, size=THUMBNAIL_SIZE):
    """Render a deterministic 144x144 Pacific orthographic globe PNG."""
    source = np.asarray(field)
    if source.ndim != 2 or source.size == 0:
        raise ValueError("model field must be a non-empty 2-D array")
    height, width = source.shape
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
    top_left = _thumbnail_corner(source, r0, c0)
    top_right = _thumbnail_corner(source, r0, c1)
    bottom_left = _thumbnail_corner(source, r1, c0)
    bottom_right = _thumbnail_corner(source, r1, c1)
    score = (
        (1.0 - fr) * (1.0 - fc) * top_left
        + (1.0 - fr) * fc * top_right
        + fr * (1.0 - fc) * bottom_left
        + fr * fc * bottom_right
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
    path = Path(path)
    descriptor, temporary_zip = tempfile.mkstemp(
        prefix=".f-earth-package-", suffix=".zip", dir=str(path.parent))
    os.close(descriptor)
    try:
        with ZipFile(temporary_zip, "w", compression=ZIP_DEFLATED,
                     compresslevel=9) as archive:
            for arcname in sorted(entries):
                info = ZipInfo(arcname, date_time=ZIP_TIMESTAMP)
                info.compress_type = ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = (0o100644 & 0xFFFF) << 16
                info.internal_attr = 0
                archive.writestr(info, entries[arcname],
                                 compress_type=ZIP_DEFLATED, compresslevel=9)
        os.replace(temporary_zip, path)
    finally:
        if os.path.exists(temporary_zip):
            os.unlink(temporary_zip)


def _stage_atlas(build_root, root, atlas):
    atlas_dir = Path(root) / "atlas"
    for name in ("data.lua", "control.lua"):
        shutil.copyfile(atlas_dir / name, build_root / name)
    if "shelf" in atlas:
        (build_root / "prototypes/shelf.lua").write_text(
            atlas["shelf"], encoding="utf-8", newline="\n")
        with (build_root / "data.lua").open("a", encoding="utf-8", newline="\n") as handle:
            handle.write('require("prototypes.shelf")\n')
    for name in ("atlas", "resources", "spawn", "start_menu", "start_bounds", "start_random", "biomes"):
        output = "atlas_resources.lua" if name == "resources" else name + ".lua"
        shutil.copyfile(atlas_dir / f"{name}.lua", build_root / "prototypes" / output)
    for lang in ("en", "zh-CN"):
        dest = build_root / "locale" / lang / "f-earth.cfg"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(atlas_starts.localise(atlas["catalog"], atlas_dir / "locale", lang),
                        encoding="utf-8", newline="\n")
    generated_dir = build_root / "prototypes" / "generated"
    for name, content in sorted(atlas.get("generated", {}).items()):
        target = generated_dir / f"{name}.lua"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            str(content), encoding="utf-8", newline="\n")


def _stage_and_write_archive(root, module_dir, model, out_dir, *,
                             version=None, rewrite_version=False,
                             notice_path=None, bent=False, optimized=False,
                             atlas=None):
    current_atlas = atlas is not None and (
        version is None or str(version) == ATLAS_VERSION)
    info_path = (Path(root) / "atlas" / "info.json"
                 if current_atlas else module_dir / "info.json")
    source_info = json.loads(info_path.read_text(encoding="utf-8"))
    name = str(source_info["name"])
    version = (str(source_info["version"])
               if version is None else str(version))
    if current_atlas and version != source_info["version"]:
        raise ValueError("Atlas manifest version differs from the package version")
    root_name = f"{name}_{version}"
    # Keep the old research profiles reproducible without installing their
    # startup settings, coordinate schema or locale in the playable package.
    module_files = (collect_module_files(module_dir) if atlas is None else
                    [Path("info.json"), Path("prototypes/terrain.lua")])
    license_path = root / "LICENSE"
    notice_path = (root / "data-src/NOTICE-10m.md" if notice_path is None
                   else Path(notice_path))
    for required in (license_path, notice_path):
        if not required.is_file():
            raise FileNotFoundError(f"missing required package input {required}")

    with tempfile.TemporaryDirectory(prefix="f-earth-build-") as temp:
        build_root = Path(temp) / root_name
        for relative in module_files:
            destination = build_root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            source = info_path if relative == Path("info.json") else module_dir / relative
            shutil.copyfile(source, destination)
        if rewrite_version and not current_atlas:
            staged_info = dict(source_info)
            staged_info["version"] = version
            if atlas is not None:
                dependencies = staged_info.get("dependencies", [])
                if ATLAS_OPTIONAL_DEPENDENCY not in dependencies:
                    staged_info["dependencies"] = [*dependencies, ATLAS_OPTIONAL_DEPENDENCY]
            (build_root / "info.json").write_text(
                json.dumps(staged_info, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8", newline="\n")
        if rewrite_version and atlas is None:
            config_path = build_root / "prototypes" / "config.lua"
            if not config_path.is_file():
                raise FileNotFoundError(
                    f"missing staged module file {config_path}")
            config_text = config_path.read_text(encoding="utf-8")
            replaced, count = re.subn(
                r'(config\.version\s*=\s*")[^"]*(")',
                lambda match: match.group(1) + version + match.group(2),
                config_text, count=1)
            if count != 1:
                raise ValueError("could not update staged config.version")
            config_path.write_text(replaced, encoding="utf-8", newline="\n")
        generated_path = (
            build_root / "prototypes" / "generated" / "earth.lua")
        vertices = atlas is not None and bool(atlas.get("vertices", False))
        cell_program = atlas.get("cell_program") if atlas is not None else None
        emit_kwargs = {"cell_program": cell_program} if cell_program is not None else {}
        _emit_model_lua(generated_path, model, bent=bent, optimized=optimized,
                        rebase=atlas is not None, vertices=vertices,
                        **emit_kwargs)
        shutil.copyfile(license_path, build_root / "LICENSE")
        shutil.copyfile(notice_path, build_root / "NOTICE.md")
        (build_root / "thumbnail.png").write_bytes(
            render_thumbnail(model["field"], THUMBNAIL_SIZE))
        if atlas is not None:
            _stage_atlas(build_root, root, atlas)
            shutil.copyfile(root / "data-src/LICENSE-SeaRoute.txt", build_root / "LICENSE-SeaRoute.txt")
            if current_atlas:
                shutil.copyfile(root / "atlas/changelog.txt", build_root / "changelog.txt")
                homepage = str(source_info["homepage"]).rstrip("/")
                source_url = (
                    f"{homepage}/releases/download/v{version}/"
                    f"{root_name}-source.tar.gz")
                tree_url = f"{homepage}/tree/v{version}"
                (build_root / "SOURCE.txt").write_text(
                    f"F-Earth {version} is licensed under GNU GPL version 3 only (GPL-3.0-only).\n"
                    "See LICENSE for the full terms and NOTICE.md for credits and data sources.\n\n"
                    "Source archive\n"
                    f"{source_url}\n"
                    "\nBrowse the source for this release\n"
                    f"{tree_url}\n\n"
                    "To rebuild the mod, unpack the source archive and follow docs/build.md\n"
                    "or docs/build.zh-CN.md. Use --fetch for missing datasets listed in data-src/.\n"
                    "Players only need the mod ZIP.\n",
                    encoding="utf-8", newline="\n")

        entries = {}
        for path in sorted(build_root.rglob("*")):
            if path.is_file():
                arcname = (root_name + "/"
                           + path.relative_to(build_root).as_posix())
                entries[arcname] = path.read_bytes()

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"{root_name}.zip"
    write_deterministic_zip(entries, zip_path)
    return version, zip_path


def package_built_model(model, out_dir="dist", repo_root=None):
    """Assemble a deterministic mod zip around an already fitted model dict."""
    terms = int(model["count"])
    agreement = 1.0 - float(model.get("sign_error", 0.0))
    digest = model["digest"]
    root = Path(repo_root).resolve() if repo_root is not None else REPO_ROOT
    module_dir = root / "f-earth"
    version, zip_path = _stage_and_write_archive(
        root, module_dir, model, out_dir)
    archive_digest = sha256_file(zip_path)
    return {
        "path": str(zip_path),
        "zip": str(zip_path),
        "version": version,
        "terms": terms,
        "count": terms,
        "agreement": agreement,
        "sha256": archive_digest,
        "digest": digest,
    }


def generate_model(data_dir, width=WIDTH, terms=TERMS, iterations=ITERATIONS,
                   fetch=False):
    if fetch:
        earth_source.fetch_missing_layers(data_dir)
    mask = earth_source.build_mask(data_dir, width)
    sdf = earth_source.signed_distance(mask)
    return fit_earth.fit_sdf(sdf, terms=terms, iterations=iterations)


def build_package(data_dir, out_dir="dist", fetch=False, width=WIDTH,
                  terms=TERMS, iterations=ITERATIONS, repo_root=None, *,
                  profile=ATLAS_PROFILE, ranking=None, base_terms=None,
                  residual_terms=None):
    profile, base, residual, rank = _validate_profile_options(
        profile, ranking, base_terms, residual_terms)
    if profile in (VECTOR_PROFILE, COAST_PROFILE, COAST_REFERENCE_PROFILE,
                   *ATLAS_PROFILES):
        if (width != WIDTH or terms != TERMS
                or iterations != ITERATIONS):
            raise ValueError(
                f"{profile} uses fixed vector model settings")
        if profile == VECTOR_PROFILE:
            return build_vector_package(
                data_dir, out_dir=out_dir, fetch=fetch, repo_root=repo_root)
        if profile in ATLAS_PROFILES:
            return build_atlas_package(
                data_dir, out_dir=out_dir, fetch=fetch, repo_root=repo_root,
                profile=profile)
        return build_coast_package(
            data_dir, out_dir=out_dir, fetch=fetch, repo_root=repo_root,
            reference=profile == COAST_REFERENCE_PROFILE)
    if profile == M2_PROFILE:
        if (width != WIDTH or terms != TERMS
                or iterations != ITERATIONS):
            raise ValueError(
                "M2 uses fixed 16384 source / 4096 fit / 20 iterations")
        return build_m2_package(
            data_dir, out_dir=out_dir, fetch=fetch, base_terms=base,
            residual_terms=residual, ranking=rank, repo_root=repo_root)
    model = generate_model(data_dir, width=width, terms=terms,
                           iterations=iterations, fetch=fetch)
    return package_built_model(model, out_dir=out_dir, repo_root=repo_root)


def _validate_profile_options(profile, ranking, base_terms, residual_terms):
    if profile in ("m1", VECTOR_PROFILE, COAST_PROFILE,
                   COAST_REFERENCE_PROFILE, *ATLAS_PROFILES):
        overrides = [name for name, value in (
            ("--ranking", ranking), ("--base-terms", base_terms),
            ("--residual-terms", residual_terms)) if value is not None]
        if overrides:
            raise ValueError(
                ", ".join(overrides) + " may only be used with --profile m2")
        return profile, None, None, None
    if profile != M2_PROFILE:
        raise ValueError(
            "profile must be 'm1', 'm2', 'vector', 'coast', 'coast-022', "
            "'atlas', 'atlas-vertices' or 'atlas-cells'")
    base = M2_BASE_TERMS if base_terms is None else base_terms
    residual = M2_RESIDUAL_TERMS if residual_terms is None else residual_terms
    rank = "exact" if ranking is None else ranking
    for name, value in (("base_terms", base), ("residual_terms", residual)):
        if isinstance(value, (bool, np.bool_)) or not isinstance(
                value, numbers.Integral):
            raise ValueError(f"{name} must be an integer")
        value = int(value)
        if name == "base_terms" and value < 544:
            raise ValueError("M2 base_terms must be at least 544")
        if name == "residual_terms" and value < 0:
            raise ValueError("M2 residual_terms must be non-negative")
    base = int(base)
    residual = int(residual)
    if rank not in M2_RANKINGS:
        raise ValueError(
            "ranking must be one of " + ", ".join(M2_RANKINGS))
    if base + residual + M2_COARSE_TERMS >= 20000:
        raise ValueError(
            "M2 base_terms + residual_terms + 544 coarse terms must be below 20000")
    return M2_PROFILE, base, residual, rank


def _compact_stats(value):
    if isinstance(value, dict):
        compact = {}
        for key, item in value.items():
            if isinstance(item, (list, tuple, set, np.ndarray)):
                continue
            compact[str(key)] = _compact_stats(item)
        return compact
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, (bool, int, float, str)) or value is None:
        return value
    if isinstance(value, (list, tuple, set, np.ndarray)):
        return []
    return str(value)


def _mask_agreement(field, mask):
    field_array = np.asarray(field)
    mask_array = np.asarray(mask, dtype=bool)
    if field_array.ndim != 2 or field_array.shape != mask_array.shape:
        raise ValueError("field and mask shapes must match")
    height, width = mask_array.shape
    block_rows = max(1, 1_000_000 // max(width, 1))
    matches = 0
    for y0 in range(0, height, block_rows):
        y1 = min(height, y0 + block_rows)
        matches += int(np.count_nonzero(
            (field_array[y0:y1] > 0) == mask_array[y0:y1]))
    return float(matches) / float(height * width)


def _emit_model_lua(generated, model, *, bent=False, optimized=False, rebase=False,
                    vertices=False, cell_program=None):
    generated.parent.mkdir(parents=True, exist_ok=True)
    if "vector_edges" in model:
        kwargs = {"cell_program": cell_program} if cell_program is not None else {}
        emit_earth.write_vector_lua(
            generated, model["width"], model["height"], model["count"],
            model["digest"], model["coarse_terms"], model["vector_edges"],
            bent=bent, optimized=optimized, rebase=rebase, vertices=vertices,
            **kwargs)
    elif "ellipses" in model:
        emit_earth.write_lua(
            generated, model["width"], model["height"], model["count"],
            model["digest"], model["fine_terms"], model["coarse_terms"],
            ellipses=model["ellipses"])
    else:
        emit_earth.write_lua(
            generated, model["width"], model["height"], model["count"],
            model["digest"], model["fine_terms"], model["coarse_terms"])


def package_m2_model(model, out_dir="dist", repo_root=None, *,
                     original_mask, target_mask, generalization_stats,
                     requested_base_terms=M2_BASE_TERMS,
                     requested_residual_terms=M2_RESIDUAL_TERMS):
    """Assemble the experimental M2 archive with staged 0.2.0 version."""
    target_agreement = _mask_agreement(model["field"], target_mask)
    original_agreement = _mask_agreement(model["field"], original_mask)
    compact_generalization = _compact_stats(generalization_stats)
    compact_ranking = _compact_stats(model.get("selection", {}))
    ellipses = model.get("ellipses", [])
    terms = int(model["count"])
    base_count = int(len(model["fine_terms"]))
    residual_count = int(len(ellipses))
    coarse_count = int(len(model["coarse_terms"]))
    requested_base = int(requested_base_terms)
    requested_residual = int(requested_residual_terms)
    digest = model["digest"]
    root = Path(repo_root).resolve() if repo_root is not None else REPO_ROOT
    module_dir = root / "f-earth"
    version, zip_path = _stage_and_write_archive(
        root, module_dir, model, out_dir,
        version=M2_VERSION, rewrite_version=True)
    archive_digest = sha256_file(zip_path)
    return {
        "profile": M2_PROFILE,
        "path": str(zip_path),
        "zip": str(zip_path),
        "version": version,
        "base_terms": base_count,
        "residual_terms": residual_count,
        "coarse_terms": coarse_count,
        "base_count": base_count,
        "residual_count": residual_count,
        "coarse_count": coarse_count,
        "requested_base_terms": requested_base,
        "requested_residual_terms": requested_residual,
        "terms": terms,
        "count": terms,
        "digest": digest,
        "sha256": archive_digest,
        "agreement": target_agreement,
        "agreement_target": target_agreement,
        "agreement_original": original_agreement,
        "generalization": compact_generalization,
        "ranking": compact_ranking,
    }


def _validate_vector_model(model, *, warp_noise_calls=0):
    if not isinstance(model, dict):
        raise ValueError("vector model must be a dictionary")
    for key in ("width", "height", "count", "digest", "coarse_terms",
                "vector_edges", "sign_error", "field", "detail"):
        if key not in model:
            raise ValueError(f"vector model is missing {key}")
    count = model["count"]
    if isinstance(count, (bool, np.bool_)) or not isinstance(
            count, (int, np.integer)) or int(count) < 0:
        raise ValueError("vector model count must be a non-negative integer")
    edges = model["vector_edges"]
    if not isinstance(edges, (list, tuple)):
        raise ValueError("vector model vector_edges must be a sequence")
    coarse = model["coarse_terms"]
    if not isinstance(coarse, (list, tuple)):
        raise ValueError("vector model coarse_terms must be a sequence")
    if int(count) != len(edges):
        raise ValueError("vector model count must equal vector edge count")
    if len(edges) + len(coarse) + warp_noise_calls >= 20000:
        raise ValueError(
            "vector nonhorizontal edges plus coarse terms must be below 20000")
    if not isinstance(model["detail"], dict):
        raise ValueError("vector model detail must be a dictionary")
    try:
        json.dumps(model["detail"], sort_keys=True)
    except (TypeError, ValueError) as exc:
        raise ValueError("vector model detail must be JSON-safe") from exc
    agreement = 1.0 - float(model["sign_error"])
    if not np.isfinite(agreement):
        raise ValueError("vector model sign_error must be finite")
    return int(count), int(len(coarse)), agreement


def _package_vector_model(model, out_dir, repo_root, *, profile, version,
                          bent, warp_noise_calls, optimized=False, atlas=None):
    terms, coarse_count, agreement = _validate_vector_model(
        model, warp_noise_calls=warp_noise_calls)
    detail = json.loads(json.dumps(model["detail"], sort_keys=True))
    digest = model["digest"]
    root = Path(repo_root).resolve() if repo_root is not None else REPO_ROOT
    module_dir = root / "f-earth"
    notice_path = root / "data-src" / (
        "NOTICE-atlas.md" if atlas is not None else "NOTICE-50m.md")
    stage_kwargs = {
        "version": version, "rewrite_version": True,
        "notice_path": notice_path, "bent": bent, "optimized": optimized,
    }
    if atlas is not None:
        stage_kwargs["atlas"] = atlas
    version, zip_path = _stage_and_write_archive(
        root, module_dir, model, out_dir, **stage_kwargs)
    archive_digest = sha256_file(zip_path)
    report = {
        "profile": profile,
        "version": version,
        "path": str(zip_path),
        "terms": terms,
        "coarse_terms": coarse_count,
        "detail": detail,
        "agreement": agreement,
        "digest": digest,
        "sha256": archive_digest,
        "agreement_note": (
            "Agreement is 4096-vs-50m (4096x2048 simplified vs original "
            "Natural Earth 1:50m raster), not the independent high-res "
            "score."),
    }
    if warp_noise_calls:
        report["warp"] = f"{profile}:{version}"
        report["warp_noise_calls"] = int(warp_noise_calls)
        report["combined_terms"] = (
            terms + coarse_count + int(warp_noise_calls))
    return report


def package_vector_model(model, out_dir="dist", repo_root=None):
    """Assemble the experimental vector archive with staged 0.2.1 metadata."""
    return _package_vector_model(
        model, out_dir, repo_root, profile=VECTOR_PROFILE,
        version=VECTOR_VERSION, bent=False, warp_noise_calls=0)


def package_coast_model(model, out_dir="dist", repo_root=None, *,
                        reference=False):
    """Assemble the native coast archive (0.2.3 or 0.2.2 reference)."""
    return _package_vector_model(
        model, out_dir, repo_root,
        profile=(COAST_REFERENCE_PROFILE if reference else COAST_PROFILE),
        version=(COAST_REFERENCE_VERSION if reference else COAST_VERSION),
        bent=True, warp_noise_calls=COAST_WARP_NOISE_CALLS,
        optimized=not reference)


def build_vector_package(data_dir, out_dir="dist", fetch=False,
                         repo_root=None):
    model = vector_model.build_playable_model(data_dir, fetch=fetch)
    return package_vector_model(model, out_dir=out_dir, repo_root=repo_root)


def build_coast_package(data_dir, out_dir="dist", fetch=False,
                        repo_root=None, *, reference=False):
    model = vector_model.build_playable_model(
        data_dir, fetch=fetch, refine_triangles=True)
    return package_coast_model(
        model, out_dir=out_dir, repo_root=repo_root, reference=reference)


def _water_segment_count(items, label):
    total = 0
    has_drawable = False
    for item in items:
        if not isinstance(item, dict) or "points" not in item:
            raise ValueError("Atlas layer entries need points")
        try:
            points = list(item["points"])
        except TypeError as exc:
            raise ValueError("Atlas layer points must be iterable") from exc
        total += max(0, len(points) - 1)
        for start, end in zip(points, points[1:]):
            try:
                dx = float(end[0]) - float(start[0])
                dy = float(end[1]) - float(start[1])
            except (TypeError, ValueError, IndexError):
                continue
            if dx * dx + dy * dy >= 1e-12:
                has_drawable = True
    if total <= 0 or not has_drawable:
        raise ValueError(
            f"Atlas requires a nonempty {label} layer")
    return total


def _atlas_layers(data_dir, model, land, *, fetch=False):
    import atlas_climate
    import atlas_deposits
    import atlas_relief
    import atlas_volcanoes

    ores, sites = atlas_deposits.compile_deposits(
        data_dir, model["field"], coasts=_atlas_coasts(model), fetch=fetch)
    temperature, moisture = atlas_climate.load_grids(data_dir, fetch=fetch)
    return {
        "climate": atlas_climate.emit_grids(temperature, moisture),
        "relief": atlas_relief.compile_relief(data_dir, fetch=fetch, temperature=temperature),
        "volcanoes": atlas_volcanoes.compile_volcanoes(land),
        "ores": (ores, {"terms": sum(v["centres"] for v in sites.values()), "sites": sites}),
    }


def _atlas_coasts(model):
    coasts = model.get("coast_references")
    if (not isinstance(coasts, (tuple, list)) or len(coasts) != 2
            or coasts[1] is None):
        raise ValueError("Atlas requires coast_references geometry")
    return coasts


def package_atlas_model(model, rivers, canals, layers, out_dir="dist", repo_root=None,
                        *, profile=ATLAS_PROFILE):
    """Count the full geographic budget before staging a new-world Atlas ZIP."""
    if profile not in ATLAS_PROFILES:
        raise ValueError(f"Unknown Atlas profile: {profile}")
    import atlas_water

    terms, coarse_count, _ = _validate_vector_model(
        model, warp_noise_calls=COAST_WARP_NOISE_CALLS)
    if set(layers) != {"climate", "relief", "ores", "volcanoes"}:
        raise ValueError("Atlas requires climate, relief, volcano and ore fields")
    rivers, canals = list(rivers), list(canals)
    river_segments = _water_segment_count(rivers, "river")
    canal_segments = _water_segment_count(canals, "canal")
    water = {
        "river_pieces": len(rivers),
        "river_segments": river_segments,
        "canals": len(canals),
        "canal_segments": canal_segments,
        "terms": river_segments + canal_segments + 1,  # shared width noise
    }
    layers = {**layers, "water": (atlas_water.emit_waterways(rivers, canals), water)}
    generated, details = {}, {}
    for key, (lua, info) in sorted(layers.items()):
        if not lua.strip() or type(info["terms"]) is not int or info["terms"] <= 0:
            raise ValueError(f"Missing or invalid Atlas layer {key}")
        generated[key] = lua
        details[key] = dict(info, sha256=hashlib.sha256(lua.encode()).hexdigest())
    # Ridge gaps and two ore scales, four starter footprints, their shared
    # shoreline displacement, and two compressed octaves shared by the ores.
    hook_calls = 3 + 4 + 1 + 2
    atlas_terms = sum(info["terms"] for info in details.values()) + hook_calls
    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    catalog = atlas_starts.catalog(root / "atlas" / "starts.json")
    sites = sum(len(region["sites"]) for region in catalog["regions"])
    windows = atlas_starts.land_windows(model["field"], rivers + canals)
    # The archived vertex-only experiment may not supply coastal polygons.
    wells = (atlas_starts.well_masks(_atlas_coasts(model)[1], catalog, windows, rivers + canals)
             if model.get("coast_references") else None)
    generated["starts"] = atlas_starts.emit(catalog, windows, wells)
    # Count every fixed point and land square even though selection is map-constant.
    total = terms + coarse_count + COAST_WARP_NOISE_CALLS + atlas_terms + sites + len(windows)
    vertices = profile == ATLAS_VERTICES_PROFILE
    cell_program = None
    if not vertices:
        import cell_winding
        cell_program = cell_winding.compile_cells(
            _atlas_coasts(model)[1], inline=(profile == ATLAS_CELLS_PROFILE),
            shelf=(profile == ATLAS_PROFILE))
        # Charge actual lookup calls as well as the original vector edges.
        index_calls = sum(len(re.findall(r"\bspot_noise\s*\{", expr))
                          for expr in cell_program.fields.values())
        total += index_calls
    if total >= 20000:
        raise ValueError("Atlas combined terms must be below 20000")
    staging_atlas = {"generated": generated, "catalog": catalog,
                     "vertices": vertices}
    if cell_program is not None:
        staging_atlas["cell_program"] = cell_program
    if profile == ATLAS_PROFILE:
        import atlas_shelf
        template = (root / "atlas/shelf.lua").read_text(encoding="utf-8")
        staging_atlas["shelf"] = atlas_shelf.render(template, cell_program)
    report = _package_vector_model(
        model, out_dir, repo_root, profile=profile,
        version=ATLAS_VERSIONS[profile], bent=True,
        warp_noise_calls=COAST_WARP_NOISE_CALLS, optimized=True,
        atlas=staging_atlas)
    report.update(atlas=details, atlas_terms=atlas_terms, hook_noise_calls=hook_calls,
                  start_sites=sites, land_windows=len(windows), combined_terms=total)
    if cell_program is not None:
        report["cells"] = cell_program.stats
        report["index_noise_calls"] = index_calls
    return report


def build_atlas_package(data_dir, out_dir="dist", fetch=False, repo_root=None, *,
                        profile=ATLAS_PROFILE):
    if profile not in ATLAS_PROFILES:
        raise ValueError(f"Unknown Atlas profile: {profile}")
    model = vector_model.build_playable_model(
        data_dir, fetch=fetch, refine_triangles=True, include_geometries=True)
    coasts = _atlas_coasts(model)
    rivers, stats = build_waterways.build_network(data_dir, coasts, fetch=fetch)
    canals = atlas_canals.load_canals(data_dir, model["vector_edges"], fetch=fetch)
    layers = _atlas_layers(data_dir, model, coasts[1], fetch=fetch)
    report = package_atlas_model(
        model, rivers, canals, layers, out_dir=out_dir, repo_root=repo_root,
        profile=profile)
    report["atlas"]["water"].update(stats)
    return report


def build_m2_package(data_dir, out_dir="dist", fetch=False,
                     base_terms=M2_BASE_TERMS,
                     residual_terms=M2_RESIDUAL_TERMS,
                     ranking="exact", repo_root=None):
    _, base, residual, rank = _validate_profile_options(
        M2_PROFILE, ranking, base_terms, residual_terms)
    if fetch:
        earth_source.fetch_missing_layers(data_dir)
    raw_mask = earth_source.build_raw_mask(data_dir, M2_WIDTH)
    target_mask, generalization_stats = generalize.generalize(raw_mask)
    sdf = earth_source.signed_distance(target_mask)
    model = hybrid.fit_hybrid(
        sdf, fit_width=M2_FIT_WIDTH, base_terms=base,
        residual_terms=residual, iterations=M2_ITERATIONS, ranking=rank)
    del sdf
    return package_m2_model(
        model, out_dir=out_dir, repo_root=repo_root,
        original_mask=raw_mask, target_mask=target_mask,
        generalization_stats=generalization_stats,
        requested_base_terms=base, requested_residual_terms=residual)


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Build the deterministic F-Earth mod package "
                    "(default profile atlas; experimental m2 hybrid profile "
                    "defaults to 16384 source, 14000 base + 2000 residual "
                    "ellipses, exact ranking; use M2 with fresh maps; "
                    "experimental vector profile 0.2.1 uses Natural Earth "
                    "1:50m and 1:10m vector shorelines; coast profile 0.2.3 "
                    "adds the native optimized shore preview; coast-022 is "
                    "the 0.2.2 reference)")
    parser.add_argument("--data", required=True, type=Path,
                        help="cache directory for the inputs pinned under data-src/")
    parser.add_argument("--out-dir", type=Path, default=Path("dist"))
    parser.add_argument("--fetch", action="store_true",
                        help="download missing approved layers with sha256 verification")
    parser.add_argument("--profile",
                        choices=("m1", "m2", "vector", "coast",
                                 "coast-022", *ATLAS_PROFILES),
                        default=ATLAS_PROFILE,
                        help="package profile: m1 (prototype 0.1.0), "
                             "m2 (experimental 0.2.0; use only with fresh "
                             "maps), vector (experimental 0.2.1 vector "
                             "shoreline profile using 1:50m + 1:10m inputs), "
                             "coast (optional 0.2.3 native optimized shore "
                             "preview), coast-022 (0.2.2 reference), "
                             f"atlas (default {ATLAS_VERSION} indexed coast, map menu, rivers, canals, fords, climate, ridges, volcanoes and deposits), "
                             f"atlas-vertices (experimental {ATLAS_VERTICES_VERSION} vertex winding), "
                             f"or atlas-cells ({ATLAS_CELLS_VERSION} inline index reference)")
    parser.add_argument("--ranking", choices=M2_RANKINGS, default=None,
                        help="M2 only: candidate ranking mode "
                             "(default: exact); rejected with --profile m1")
    parser.add_argument("--base-terms", type=int, default=None,
                        help="M2 only: base tent term budget "
                             "(default: 14000, minimum 544); rejected with m1")
    parser.add_argument("--residual-terms", type=int, default=None,
                        help="M2 only: maximum ellipse term budget "
                             "(default: 2000, minimum 0); rejected with m1")
    return parser.parse_args(argv)


def main(argv=None):
    parser = argparse.ArgumentParser(add_help=False)
    args = _parse_args(argv)
    try:
        profile, base, residual, rank = _validate_profile_options(
            args.profile, args.ranking, args.base_terms,
            args.residual_terms)
        if profile == "m1":
            report = build_package(args.data, out_dir=args.out_dir,
                                   fetch=args.fetch, profile="m1")
        elif profile == VECTOR_PROFILE:
            report = build_vector_package(
                args.data, out_dir=args.out_dir, fetch=args.fetch)
        elif profile in (COAST_PROFILE, COAST_REFERENCE_PROFILE):
            report = build_coast_package(
                args.data, out_dir=args.out_dir, fetch=args.fetch,
                reference=profile == COAST_REFERENCE_PROFILE)
        elif profile in ATLAS_PROFILES:
            report = build_atlas_package(
                args.data, out_dir=args.out_dir, fetch=args.fetch,
                profile=profile)
        else:
            report = build_m2_package(
                args.data, out_dir=args.out_dir, fetch=args.fetch,
                base_terms=base, residual_terms=residual, ranking=rank)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
