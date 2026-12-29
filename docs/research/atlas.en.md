# F-Earth starting locations and 0.4.0 map tests

**English** | [简体中文](atlas.md)

[Install](../../README.md) / [Build](../build.md) / [Specification in Chinese](../ryugi/specs/2026-12-27-f-earth-design.md) / [Inputs and license](../../data-src/NOTICE-atlas.md) / [Build summary](atlas/build.json)

The site table below remains current through **0.4.10**. This report records historical **0.4.0** measurements. [0.4.1 biome support](alien-biomes.en.md), [0.4.2 performance work in Chinese](performance.md), and [0.4.3 volcanoes and snowline](thermal.en.md) reuse the same table.

## Starting locations

F-Earth adds two presets, **F-Earth (Pacific centered)** and **F-Earth (Atlantic centered)**. Under **Terrain**, choose **Map scale**, then **Starting region** and a location in that region's row. The interface uses native dropdowns and the existing blue information icon, with persistent explanatory text below the preset. Every region row stays visible, and only the selected region's row takes effect.

[Chinese menu](atlas/start-menu-zh.png) / [English menu](atlas/start-menu-en.png) / [Osaka start preview](atlas/osaka-preview.png) / [Osaka map exchange string](atlas/osaka-map.txt) (Space Age 2.1.25)

| Starting region | Count | Options |
|---|---:|---|
| Oceania | 10 | Tasmania, Sydney, Perth, Darwin, Australian Outback, Auckland, South Island, New Guinea, Fiji, Hawaii |
| East Asia | 11 | Beijing, Yangtze Delta, Pearl River Delta, Wuhan, Chengdu Plain, Taipei, Tokyo, Osaka, Hokkaido, Seoul, Ulaanbaatar |
| Southeast Asia | 9 | Singapore, Manila, Bangkok, Mekong Delta, Jakarta, Java, Bali, Borneo, Sumatra |
| South Asia | 7 | Mumbai, New Delhi, Ganges Delta, Indus Plain, Kathmandu, Deccan Plateau, Sri Lanka |
| North and Central Asia | 10 | Lake Baikal west shore, Yenisei River, Kamchatka, Lake Balkhash north shore, Almaty, Samarkand, Yakutsk, Ob River, Vladivostok, Lena Delta |
| Northwestern Europe | 9 | London, Paris, Berlin, Stockholm, Iceland, Norwegian fjords, Alpine foothills, Rhine Delta, Ireland |
| Southern and Eastern Europe | 10 | Rome, Madrid, Athens, Lisbon, Istanbul, Eastern Thrace, Moscow, Danube Delta, Lower Volga, Sicily |
| West Asia and North Africa | 10 | Cairo, Central Sahara, Khartoum, Casablanca, Dubai, Baghdad, Tehran, Mesopotamian Plain, Strait of Hormuz, Eastern Red Sea |
| Sub-Saharan Africa | 9 | Cape Town, Madagascar, Lake Victoria, Congo Basin, Nairobi, Lagos, Ethiopian Highlands, Namib Coast, Zambezi River |
| North America | 11 | New York, San Francisco, Chicago, Vancouver, Lake Winnipeg west shore, Great Slave Lake, Southern Alaska, Western Greenland, Mexico City, Mississippi Delta, Colorado Plateau |
| Central & South America, Caribbean | 11 | São Paulo, Havana, Lima, Buenos Aires, Isthmus of Panama, Western Panama, Amazon River, Andean Plateau, Orinoco Delta, Santiago, Tierra del Fuego |

The [location source table](../../atlas/starts.json) contains 107 locations in Chinese and English plus their coordinates. Each region also ends with a **Random in region** option. **Random location worldwide** draws from all locations. **Random land worldwide** uses the seed to pick one of 192 preselected areas, then offsets the start within that area. Fixed locations do not move with the seed.

### Starting protection and narrow waterways

F-Earth always enables spawn protection. On small maps that can close a nearby waterway. These [in-game results](atlas/start-passages.json) show how the starting location changes the outcome. For Base 2.1.24 with the Pacific centered layout and seed 42, we search fixed geographic windows from north to south along orthogonally adjacent water tiles. With the distant Tasmania start as a reference, both waterways remain connected at both tested scales.

| Waterway | Start location | 150 tiles/degree | 450 tiles/degree |
|---|---|---:|---:|
| Bosporus | Istanbul | Blocked | Connected |
| Bosporus | Eastern Thrace | Connected | Connected |
| Panama Canal | Isthmus of Panama | Blocked | Connected |
| Panama Canal | Western Panama | Connected | Connected |

At smaller scales, prefer Eastern Thrace or Western Panama to keep the waterway open. Check the map preview for other seeds and scales.

## Map generation and multiplayer verification

- [Location regression](atlas/starts.json) covers Base 2.1.24 and Space Age 2.1.25. Each engine checks all 107 fixed locations, the two layout presets, defaults, inactive regions, fixed-location seed changes, and the three random modes, for 125 cases total. Random tests use seeds 42, 43, 65578, and 4294967295, covering the high and low ends of the 32-bit seed range. Save reload checks cover fixed Osaka and seed 42 samples for the three random modes.
- [Random land spot checks](atlas/land-windows.json) use Base 2.1.24 with Tasmania as the coordinate origin. They read natural elevation before spawn protection at the center, four corners, and four edge midpoints of each of 192 windows. Seeds 42 and 963 each request 30, 450, and 5500 tiles/degree, and the highest request is actually about 5419.61 tiles/degree. All 10,368 samples were land. The test does not cover all seeds.
- A separate test map forces longitude 135° W and latitude 25° S at 150 tiles/degree with default resources. Each engine checks seeds 1–5 and 42. Each case verifies that raw elevation is below zero, the 32-tile-radius core is dry land, the pump pond contains water, and iron, copper, coal, and stone each have reserves within 150 tiles. This check does not simulate technology research or expansion.
- The [actual client check](atlas/client.json) uses Space Age 2.1.25. It exports a map exchange string at Atlantic centered, East Asia, Osaka, 270 tiles/degree, seed 42, reopens the client, imports the string, and then separately changes the inactive Oceania row to Fiji. Three preview images of the same viewport have identical digests.
- Two independent clients, one in Chinese and one in English, join a server listening only on localhost. With Pacific centered, North America **Random in region**, 600 tiles/degree, seed 42, both receive the Lake Winnipeg west shore notice. Server and clients use the same game and mod versions and find no requirement to synchronize F-Earth startup settings. This check covers joining and notices. Long-running multiplayer stability was not tested.

## Sources and generation

Numeric export, distance calculations and balanced merging use [general geometry algorithms from Terra Nauvis](../../tools/terra_segments.py). Canals keep the original projection. Natural rivers and ridges use principal-axis projections adapted to global longitude and latitude. F-Earth acquires all geographic inputs independently.

| Feature | Data | Role in the game |
|---|---|---|
| Coast and rivers | [Natural Earth](https://www.naturalearthdata.com/downloads/10m-physical-vectors/10m-rivers-lake-centerlines/) | A 1:50 million outline, a 1:10 million coastline reference, and river and lake centerlines. Rivers and coast share four coordinate-warp layers. |
| Canals | Natural Earth, [Eurostat SeaRoute](https://github.com/eurostat/searoute) | Suez and Panama use river and lake centerlines, while Kiel and Corinth use navigation routes. |
| Climate | [NOAA PSL](https://psl.noaa.gov/data/gridded/data.ncep.reanalysis.html) | 1991–2020 monthly climatological temperature and precipitation together with native local noise shape ground and trees. |
| Mountains | [GMT SRTM15+](https://www.generic-mapping-tools.org/remote-datasets/earth-relief.html) | Extract 620 ridge segments from elevation and relief, place cliffs along both sides, and leave mountain passes. |
| Resources | [Global Energy Monitor](https://globalenergymonitor.org/), [USGS copper records](https://github.com/dawn-a/Global-copper-deposit-dataset/tree/b4ac3852ea0d36e25d3fbbf456ff8ee43e966318), [Wikidata snapshot](../../data-src/uranium.json) | 600 onshore centers. Nearby deposits gain patches, and outer areas only increase the strength of ordinary patches. Stone has no geographic bonus. |

## In-engine verification

**Waterways.** There are 145 distinct labels, 454 polylines, 1,929 natural river segments, and 39 canal segments. Of 218 close approaches in the raw river lines, 52 exceed the spacing limit after simplification. Reinserting 51 projected points makes all rechecks pass. 56 river mouths can reach reference water directly, and another 18 route through original water.
Every new bend is checked, and four-neighbor connectivity is verified on generated water tiles. The two map sets pass [252 checks](atlas/links.json) in total, at 450 tiles/degree with seed 42 and at 270 tiles/degree with seed 963.

[Ten candidate endpoints](atlas/unresolved.json) still lack an outlet that meets the constraints, including one in the lower Yangtze. Original endpoints are kept to avoid cutting through headlands or misconnecting inland lakes. This count covers candidate endpoints only and does not determine whether an entire river is disconnected.

**Navigation.** [Base](atlas/base-water.json) checks four canals at 30, 270, and 450 tiles/degree with two seeds. All 24 windows connect water on both sides. A temporary probe removes the canals and the land bridge returns. Square erosion gives minimum passable edge lengths of 2, 5 and 8 tiles. Across the Nile, Amazon, Murray and Yangtze windows, we found 13 continuous fords per seed. Character and vehicle placement was checked tile by tile along each ford, and every window had a suitable offshore pump site. See also [Space Age](atlas/space-water.json). This check does not simulate driving, boat steering, or boat types from other mods.

**Terrain and deposits.** [Base](atlas/base-regions.json) and [Space Age](atlas/space-regions.json) each use 32 windows. At 270 tiles/degree and seed 42, the 128×128 Amazon and Sahara windows contain 529 and 0 living trees. All six mountain sites have cliffs, and reserved mountain pass centers have no cliffs. Each of the five resources is sampled at three locations, and all 15 core windows contain the matching resource. Five surrounding ordinary deposit patches gain about 12% to 30% more reserves. Deposit distribution reflects known-source bias only and does not provide real reserves or offshore oil extraction.

**Engine boundaries.** [Base](atlas/base-bounds.json) and [Space Age](atlas/space-bounds.json) each check 14 boundary groups with 200 tiles per group. Coverage includes the ten scale steps, both layout options, starts near the cut seam, integer endpoints, and extreme scales. Pacific centered Tasmania at 5500 tiles/degree is actually about 5419.61 tiles/degree, and London is about 2995.91 tiles/degree.

**Saves and planets.** [Base](atlas/base-world.json) and [Space Age](atlas/space-world.json) each verify 9 stock presets and 2 Earth presets. The check separately creates an Osaka world, loads the Tasmania save again, and compares terrain, resources, and seams between existing and new chunks over the same 216 new chunks. Results agree. Alien planets can inherit the menu key, while the Earth layers and black border do not take effect. With Nauvis settings held fixed, we removed the inherited options in the control map. Samples of tiles and entities in a 64 × 64 area matched on each of the four other planets. Different Nauvis starts can produce different results on other planets.

## Computational cost

Coast and coarse resource terms and related items total 14,959, waterways 1,969, climate 1,448, ridges 622, deposits 600, and extra noise calls 3, for 19,601 terms total. Including 107 fixed locations and 192 land windows, the build budget is **19,900 terms**. The release package registers no startup settings, and at runtime it only reports random results and scale adjustments when a player is created.

[Layer tests](atlas/cost.json) use a temporary mod to remove layers one at a time and read engine logs. The full tile program has 165,267 operations, the entity program has 10,783, and the cliff program has 7,822. Rivers and fords add 34,244 tile operations. Removing only the fords saves 35 operations. The river network does not enter the entity or cliff programs. Features can reuse calculations, so increments cannot be added directly.

[Full-package performance](atlas/benchmark.json) was measured on local Linux x86-64, Base 2.1.24, 450 tiles/degree, seed 42. With eight fixed windows, six rounds after warmup each actually generated 1,834 chunks. The median rate was 454 chunks/s and median peak resident memory was 273.9 MiB. Separate repeated map creation and 512-pixel preview had median times of 1.62 seconds and 0.97 seconds. This measurement covers fixed-point forced generation only. Long-running UPS was not tested.

## Reproduction

The 0.4.0 record on this page corresponds to Git commit `8ab28b8`. The example below keeps the original 0.4.9 package path. Replace the ZIP filename with the version under test.

Run from the repository root. The `raw_report_sha256` field in the location regression record corresponds to full output with `--all`. In the example below, `GAME` points to the Factorio installation directory. Tests use only temporary configuration, maps, and test mods.

```sh
python tools/package_mod.py --data data-src/cache --out-dir dist/atlas --fetch
Z=dist/atlas/f-earth_0.4.9.zip
GAME=/path/to/factorio
python -m unittest discover -s tests
luajit tests/bounds.lua
luajit tests/world.lua
luajit tests/m4/start_menu.lua
luajit tests/m4/start_bounds.lua
luajit tests/m4/start_notice.lua
python tests/m4/check_starts.py --game "$GAME" --zip "$Z" --all --output dist/starts.json
python tests/m4/check_links.py --game "$GAME" --zip "$Z" --data data-src/cache --output dist/links.json
python tests/m4/check_waterways.py --game "$GAME" --zip "$Z" --seeds 42 963 --output dist/water.json
python tests/m4/check_regions.py --game "$GAME" --zip "$Z" --output dist/regions.json
python tests/m4/check_cost.py --game "$GAME" --zip "$Z" --output dist/cost.json
python tests/m2/check_bounds.py --game "$GAME" --zip "$Z" --output dist/bounds.json
python tests/m2/check_world.py --game "$GAME" --zip "$Z" --output dist/world.json
```

The Space Age versions of start, bounds, presets, regions, and waterway scripts accept `--space-age`. The performance script uses the local `factorio/` installation under the repository and runs with `python tests/m2/bench_models.py --details "$Z"`.
