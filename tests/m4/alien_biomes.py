"""Link player-provided releases into an isolated test directory only."""
import json

VERSIONS = {"alien-biomes": "0.8.1", "alien-biomes-graphics": "0.8.0"}


def enable_biomes(mods, directory):
    for name, version in VERSIONS.items():
        archive = f"{name}_{version}.zip"
        (mods / archive).symlink_to((directory / archive).resolve(strict=True))
    path = mods / "mod-list.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    entries = document.setdefault("mods", [])
    by_name = {entry["name"]: entry for entry in entries if "name" in entry}
    for name in VERSIONS:
        if name in by_name:
            by_name[name]["enabled"] = True
        else:
            entries.append({"name": name, "enabled": True})
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")


def check_biomes(report):
    for name, version in VERSIONS.items():
        if report.get(name) != version:
            raise RuntimeError(f"Expected {name} {version}, found {report.get(name)}")
