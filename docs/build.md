# Building F-Earth 0.5.4

[简体中文](build.zh-CN.md) | [Install the mod](../README.md) | [Architecture](design.md)

## Build from source

Use the current checkout or the matching source archive from [GitHub Releases](https://github.com/UoFjD/F-Earth/releases). Run the following commands in the project root on Linux with Python 3.13.

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r tools/requirements.txt
python tools/package_mod.py --data data-src/cache --out-dir dist/atlas --fetch
```

The result is `dist/atlas/f-earth_0.5.4.zip`. Factorio loads this ZIP directly. The game never downloads geographic data. Omit `--fetch` for offline builds with a populated cache.

The builder verifies the files in [land and lakes](../data-src/sources-50m.json), [detailed coastlines](../data-src/sources.json), [waterways](../data-src/sources-waterways.json) and [other geographic inputs](../data-src/sources-atlas.json). If a provider changes a file, obtain the matching revision before rebuilding. Replacing the checksum would change the input. The uranium and volcano snapshots and [excluded records](../data-src/deposit-exclusions.json) ship with the source. See [data review](portal/data-review.md).

[atlas/info.json](../atlas/info.json) is the release manifest. The builder expands the [location catalog](../atlas/starts.json) into both locales and generates the versioned source links in `SOURCE.txt`. The `f-earth/` directory also contains the early research profiles. Installing it as a mod will not produce the current game.

## Checks

```sh
python -m unittest discover -s tests
for test in start_bounds start_menu start_notice stone; do luajit "tests/m4/$test.lua"; done
python tests/m4/check_starts.py --game factorio --zip dist/atlas/f-earth_0.5.4.zip --output dist/starts.json
python tests/m4/check_cell_index.py --game factorio --data data-src/cache --zip dist/atlas/f-earth_0.5.4.zip --output dist/index.json
```

LuaJIT is an offline test runner. The index probe uses the real game. Replace `factorio` with a Linux game directory containing `bin/x64/factorio` and `data/`. It creates an isolated test mod, compares the 17 values read through `spot_noise` in every 1° cell against the compiler, and fails on a mismatch. Run it again when changing engine version. Keep the [observed engine version and differences](research/release-0.5.0/index-2124.json) with the result.

The start probe checks the native selectors, the starter well and the crude oil controls. It compares starting deposits at 32, 45 and 64 tiles per degree. A temporary test mod holds the candidate draw fixed across three maps with full-size patches, compressed patches on dry land and the same compressed patches in open ocean.

Pass `--ab-dir` with the directory containing Alien Biomes and its graphics archive to repeat the oil test with those mods. The test builds a pumpjack next to the freeplay wreck and checks its output after reloading the save.

For site sampling and the native resource controls, use `tests/m4/check_regions.py` with `--game`, `--zip` and `--output`. Add `--space-age` and/or `--ab-dir` with the local Alien Biomes archives for those configurations. See [resource measurements](research/resources.en.md) for the separate resource audit.

To compare resource sources, run the four modes with the same map and settings. The capped run keeps full ordinary richness under the new distance curve. The difference between the combined and ordinary runs is the net geographic contribution, including placement conflicts. Drop `--full` from both commands for a stratified sample.

```sh
mkdir -p dist/mining
for mode in land capped ordinary atlas; do
    name=$mode
    if [ "$mode" = atlas ]; then name=final; fi
    python tests/m4/resource_census.py --game factorio --zip dist/atlas/f-earth_0.5.4.zip --scale 32 --seed 3436522328 --mode "$mode" --full --output "dist/mining/32-$name.json"
done
python tests/m4/resource_totals.py dist/mining --scale 32 --full
```

## Release archive

From a clean Git checkout of the tagged revision, build the ZIP first. Export the corresponding source and check both files.

```sh
git archive --format=tar.gz --prefix=F-Earth-0.5.4/ -o dist/atlas/f-earth_0.5.4-source.tar.gz HEAD
(cd dist/atlas && sha256sum f-earth_0.5.4.zip f-earth_0.5.4-source.tar.gz > SHA256SUMS)
python tools/check_release.py --directory dist/atlas
```

The check reads the ZIP, source archive and checksums. It validates paths, versions, manifest, dependencies, thumbnail, changelog, notices, locale descriptions and source links against the checkout. Publish the mod, matching source and checksums together. The [Portal material](portal/README.md) is separate.

Historical experiments used `--profile m1`, `m2`, `vector`, `coast-022`, `coast`, `atlas-vertices` or `atlas-cells`. To reproduce an old measurement, use its recorded commit and inputs. Current comparison profiles share the current resource rules.
