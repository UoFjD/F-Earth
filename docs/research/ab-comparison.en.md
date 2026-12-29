# Base, Terra Nauvis and F-Earth 0.4.6 with Alien Biomes

**English** | [简体中文](ab-comparison.md)

[Install](../../README.md) / [Build](../build.md)

**Base started fastest.** F-Earth took 0.42 s longer than Base and 9.65 s less than Terra Nauvis to launch, create a map and exit. Across the eight generation requests, F-Earth generated chunks at about the same rate as Base and about 46% faster than Terra Nauvis.

## Results on the same computer

These measurements use **F-Earth 0.4.6** and Terra Nauvis 1.3.0. All three configurations ran headless on Linux with an i9-13900H, Base 2.1.24, Alien Biomes 0.8.1, Graphics 0.8.0 and seed 42. Space Age was disabled. The [raw results and package hashes](ab-comparison.json) include warmups, separate timings, per-batch times and terrain samples.

| Metric (median unless stated) | Base + AB | Terra Nauvis + AB | F-Earth + AB |
|---|---:|---:|---:|
| Launch to engine ready | 0.491 s | 9.884 s | 0.735 s |
| Launch through map creation and exit | 1.175 s | 11.245 s | 1.594 s |
| Render a 512 × 512 preview | 0.108 s | 0.367 s | 0.219 s |
| Complete eight generation requests | 2.491 s | 3.489 s | 2.384 s |
| New chunks/s including surrounding chunks | 758.8 | 531.2 | 777.3 |
| Requested chunks/s | 260.2 | 185.8 | 271.8 |
| Range of new chunks/s across runs | 744–777 | 495–539 | 747–794 |

## Method

- We tested all six launch orders, with six launches per configuration. Each launch used a fresh process, writable directory and save while the operating system's file cache stayed warm. Engine readiness came from the `Factorio initialised` log entry. Total time includes initialization, initial chunks, saving and exiting `--create`. Headless mode skips client texture loading. The preview figure covers rendering alone across three separate processes. Launch and preview tests used no timing mod.
- Both Earth mods used London, an Atlantic layout and 270 tiles/degree. Terra Nauvis used scale 6 with exact coastline correction verified. Base used default terrain at the same game coordinates as F-Earth.
- The [generation probe](../../tests/m2/benchmark.lua) requested eight 9 × 9 chunk squares covering Sydney, Tokyo, Jakarta, Havana, the Australian Outback, the South Pacific, Kyushu and Norway. Each configuration ran in three processes in rotating order, each with one warmup and two measured loads. Timing ran from the first request through completion of the eighth batch. Outside the timed interval we verified that all 648 requested chunks went from ungenerated to fully generated.
- The engine also counts partly generated surrounding chunks. The totals were 1,890 for Base and 1,853 each for Terra Nauvis and F-Earth. For the same requested area, F-Earth saved 0.107 s against Base and about 1.10 s against Terra Nauvis. Water covered 15.45%, 46.70% and 40.19% of requested tiles for Base, Terra Nauvis and F-Earth respectively, so terrain and entity workloads differed. Base and F-Earth ranges overlap. The ranking can change with the region or seed.
