"""Verified global inputs for Atlas. No downloads in normal builds."""
from pathlib import Path

import earth_source

MANIFEST = Path(__file__).resolve().parents[1] / "data-src/sources-atlas.json"


def source(data_dir, name, *, fetch=False):
    entry = earth_source.load_manifest(MANIFEST)["layers"][name]
    if fetch:
        return earth_source.fetch_layer(data_dir, name, entry)
    path = earth_source.find_source(data_dir, name, entry)
    return earth_source.verify_source(path, name, entry)
