import json
from pathlib import Path

BIOME_ZIPS = ("alien-biomes_0.8.1.zip", "alien-biomes-graphics_0.8.0.zip")
MODS = ("alien-biomes", "alien-biomes-graphics")


def enable_biomes(mods, directory):
    mods, directory = Path(mods), Path(directory)
    for name in BIOME_ZIPS:
        link = mods / name
        if link.exists() or link.is_symlink():
            link.unlink()
        link.symlink_to((directory / name).resolve(strict=True))
    path = mods / "mod-list.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    entries = document.setdefault("mods", [])
    by_name = {entry["name"]: entry for entry in entries if "name" in entry}
    for name in MODS:
        if name in by_name:
            by_name[name]["enabled"] = True
        else:
            entries.append({"name": name, "enabled": True})
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")
