# F-Earth

**English** | [简体中文](README.zh-CN.md)

[Download F-Earth 0.4.9](https://github.com/UoFjD/F-Earth/releases/download/v0.4.9/f-earth_0.4.9.zip) | [Release notes and checksums](https://github.com/UoFjD/F-Earth/releases/tag/v0.4.9) | [107 starting locations](docs/research/atlas.en.md#starting-locations)

Build a factory on Earth in **Factorio 2.1**. Start in Tasmania and plan a crossing to mainland Australia, follow the Nile to the Mediterranean, or run a railway through the Alps. F-Earth generates the terrain on Nauvis, so you can preview the map before you start.

| The Alps | Nile delta and Suez Canal | Bárðarbunga, Iceland |
|:---:|:---:|:---:|
| ![Snow follows the Alpine ridge above northern Italy](docs/research/biomes/alps.png) | ![The Nile delta and the canal linking the Mediterranean to the Red Sea](docs/research/biomes/red-sea.png) | ![Volcanic rock surrounded by snow in Iceland](docs/research/thermal/ice.png) |

*In-game previews with Alien Biomes. The first two show 0.4.1 and the third shows 0.4.3. Resources and enemy bases are hidden to show the terrain.*

## Install and start a map

You need **Factorio 2.1.24 or later in the 2.1 series**. The base game is enough. Space Age and Alien Biomes are optional. The ZIP includes the map data. You do not need Terra Nauvis.

1. Place [`f-earth_0.4.9.zip`](https://github.com/UoFjD/F-Earth/releases/download/v0.4.9/f-earth_0.4.9.zip) in your Factorio `mods` directory **without extracting it**. Enable F-Earth and start a **new game**. Existing saves have no migration path.
2. In the map generator, choose **F-Earth (Pacific centered)** or **F-Earth (Atlantic centered)**. The default start is Tasmania, Pacific centered, at 450 tiles/degree.
3. Under **Terrain**, pick **Map scale** and **Starting region**. All 11 region rows stay visible. Only the selected row applies. To start in Osaka, set **Starting region** to **East Asia**, then pick **Osaka** in the **East Asia** row.
4. Check the preview before creating the map. In multiplayer, the host's map carries the location, scale and seed. Everyone needs matching game and mod versions and startup settings. Players do not need to configure a starting location individually.

[English map generator](docs/research/atlas/start-menu-en.png) | [Osaka preview](docs/research/atlas/osaka-preview.png)

## Choose a starting location

Pick a [fixed location](docs/research/atlas.en.md#starting-locations) or use one of the three random options. Change the map seed to reroll a random start. Fixed locations keep their coordinates.

| To start at | Choose |
|---|---|
| A random site in one region | A region under **Starting region**, then **Random in region** in that region's row |
| A random site from all 107 locations | **Random location worldwide** under **Starting region** |
| A land point independent of the fixed list | **Random land worldwide** under **Starting region**. The seed picks a point in one of 192 preselected land areas. |

**Scale** is measured in tiles per degree. Choose 30, 90, 150, 270, 450, 600, 900, 1800, 2700 or 5500. Higher values put places farther apart. If a map would exceed the engine's limits, F-Earth adjusts the scale and tells you when you join. The world ends at black borders. You cannot cross from one edge to the other.

**Starting protection** always provides dry ground and a pond. At smaller scales the extra land can close a narrow waterway. To keep the Bosporus or Panama Canal open, try **Eastern Thrace** or **Western Panama** and check the preview.

## Geography and gameplay

- **Waterways.** Major rivers have shallow fords. The Suez, Panama, Kiel and Corinth canals cut through the land. The [lighter coastal band](docs/research/shelf.en.md) varies around a target width of 5–10 tiles. It blocks walking and driving.
- **Climate and mountains.** Long-term temperature and rainfall influence the ground and trees. Cliffs follow mountain ridges, with gaps for passes.
- **Resources.** Selected real mining and drilling sites boost iron, copper, coal, crude oil and uranium nearby. Ordinary patches, stone and the base resource sliders remain available. Coverage varies by region and in-game quantities do not represent actual reserves.

### Optional Alien Biomes

Enable [Alien Biomes](https://mods.factorio.com/mod/alien-biomes) **0.8.1 or later** and its [graphics dependency](https://mods.factorio.com/mod/alien-biomes-graphics) before creating a map. An older enabled version of Alien Biomes will disable F-Earth.

Alien Biomes adds snow, colored sands and more trees. Ridges cool the ground to form a snow line. F-Earth supplies the waterways, so Alien Biomes' random rivers and mud pools stay off the Earth map. At 80 volcanic sites, dark rock gives way to hotter ground near the center. The base game uses dark dirt and red desert instead. Volcanoes affect terrain only. They do not erupt or produce lava.

[Biome previews](docs/research/alien-biomes.en.md) | [Volcanoes and snow lines](docs/research/thermal.en.md) | [Coastal water](docs/research/shelf.en.md)

## Performance in 0.4.9

F-Earth generated chunks **40.3% faster** than Terra Nauvis 1.3.0 on this machine and **39.8% faster** with Alien Biomes (AB). With AB, F-Earth matched the base game’s generation rate and took 0.504 s longer to launch, create a map and exit.

| Configuration | Engine ready | Launch through exit | Preview render | Chunks/s |
|---|---:|---:|---:|---:|
| Base | 0.257 s | 0.915 s | 0.030 s | 866.9 |
| Terra Nauvis | 9.472 s | 10.695 s | 0.315 s | 590.1 |
| **F-Earth** | 0.558 s | 1.368 s | 0.159 s | **827.8** |
| Base + AB | 0.480 s | 1.217 s | 0.109 s | 759.6 |
| Terra Nauvis + AB | 10.008 s | 11.396 s | 0.363 s | 543.9 |
| **F-Earth + AB** | 0.802 s | 1.721 s | 0.210 s | **760.4** |

Headless Factorio 2.1.24 on Linux, i9-13900H, seed 42. Both Earth mods used the Atlantic layout, London and 270 tiles/degree. AB runs used 0.8.1 with Graphics 0.8.0. We timed one launch through map creation and exit, including initialization, and one separate 512 × 512 preview render per configuration. Each expansion run requested 648 chunks. Rates are medians of three runs after warmup and include extra surrounding chunks counted by the engine.

[Run timings and package hashes](docs/research/release-0.4.9.json) | [Chunk generation probe](tests/m2/benchmark.lua) | [0.4.6 measurements](docs/research/ab-comparison.en.md)

## Build from source

Use Python 3.13 in a virtual environment. Run these commands from the repository root. The first build downloads missing geographic inputs and checks their SHA-256 hashes. Omit `--fetch` to rebuild from the local cache.

```sh
python -m pip install -r tools/requirements.txt
python tools/package_mod.py --data data-src/cache --out-dir dist/atlas --fetch
```

The default Atlas build writes `dist/atlas/f-earth_0.4.9.zip`. [0.4.9](atlas/changelog.txt) updates the license and source notices. Its map generation is identical to 0.4.8. Run `python -m unittest discover -s tests` for the Python tests.

For earlier experiments, use `--profile atlas-cells` for the 0.4.5 inline index or `--profile atlas-vertices` for the 0.4.4 paired vertices. The [packager](tools/package_mod.py) also supports the earlier vector, hybrid and M1 models. Measurements that remove individual layers use separate test mods.

[Engineering design (Chinese)](docs/ryugi/specs/2026-12-27-f-earth-design.md) | [Map generation and multiplayer tests](docs/research/atlas.en.md#map-generation-and-multiplayer-verification)

## License and credits

F-Earth and its build tools use the [GNU General Public License version 3](LICENSE) (`GPL-3.0-only`). On 2026-12-28 the project adapted segment distance, numeric formatting and minimum reduction code from Jake Mismas's [Terra Nauvis 1.3.0](https://github.com/jakemismas/factorio-terra-nauvis/tree/v1.3.0). The geographic inputs were sourced independently and retain their respective terms. See [credits](NOTICE.md) and [data sources](data-src/NOTICE-atlas.md).

## Release metadata

The [build script](tools/package_mod.py) uses [`f-earth/info.json`](f-earth/info.json) as a template and writes the version and dependencies in [Factorio's format](https://lua-api.factorio.com/latest/auxiliary/mod-structure.html). The 0.4.9 ZIP declares `factorio_version` as `2.1` with `base >= 2.1.24` and `? alien-biomes >= 0.8.1`. Map creation passed on Base 2.1.24 and Space Age 2.1.25, both with and without Alien Biomes 0.8.1 and Graphics 0.8.0.

Distribute the [matching source archive](https://github.com/UoFjD/F-Earth/releases/download/v0.4.9/f-earth_0.4.9-source.tar.gz) alongside the ZIP or provide a free download link next to it. From a Git checkout with the release tag, export the source with the command below. The build fetches external data from the pinned manifests. A [Mod Portal listing](https://wiki.factorio.com/Mod_details_API#License) has a separate license field for **GNU GPLv3** (`default_gnugplv3`).

```sh
git archive --format=tar.gz --prefix=F-Earth-0.4.9/ -o dist/atlas/f-earth_0.4.9-source.tar.gz v0.4.9
```
