# Volcanoes and snow lines in F-Earth 0.4.3

**English** | [简体中文](thermal.md)

[Installation](../../README.md) | [Build report](thermal/build.json) | [Sources and licenses](../../data-src/NOTICE-atlas.md) | [Measurements](thermal/benchmark.json)

Dark rock and craters mark 80 volcanic sites. Alien Biomes (AB) adds four heat bands. Even in snow, the hottest tiles stay close to the crater. Base terrain works on its own. Volcanoes do not erupt, yield lava or introduce resources from other planets.

| Etna, Sicily, base tiles | Etna with AB | Bárðarbunga, Iceland, with AB |
|---|---|---|
| ![Etna in the base game](thermal/etna-base.png) | ![Etna with AB](thermal/etna.png) | ![Volcanic rock in snow](thermal/ice.png) |

| Mount Asama, Japan, with AB | Himalayan snow line with AB |
|---|---|
| ![Mount Asama](thermal/japan.png) | ![Himalayas](thermal/himalaya.png) |

Factorio generated these 384-pixel previews at 450 tiles/degree with seed 42. Enemy base and resource sizes were set to zero for visibility. The checks below used normal settings.

## Selecting volcanic sites

The Smithsonian Institution's [Global Volcanism Program](https://volcano.si.edu/database/webservices.cfm) publishes locations, elevations and eruption dates in [Volcanoes of the World 5.4.2](https://doi.org/10.5479/si.GVP.VOTW5-2026.5.4). See the [CC0 terms](https://volcano.si.edu/gvp_termsofuse.cfm). The [snapshot](../../data-src/volcanoes.csv) comes from the WFS layer `GVP-VOTW:Smithsonian_VOTW_Holocene_Volcanoes` on 2026-12-28. It retains five columns in volcano number order, with missing fields left blank. The build verifies the snapshot hash before use. Players need no network connection.

The [selector](../../tools/atlas_volcanoes.py) starts with 1,206 records. Candidates need an eruption recorded since 1500, positive elevation and a land position north of the map's southern edge. A 0.055° margin from merged vector shores and lakes reduces the chance that the warp puts a center in water. Of 305 candidates, 80 were selected by eruption date, elevation and spherical separation. No place name or manual insertion influences the selection. The sites are for gameplay and do not indicate current activity.

- Radius is 0.11 times the tiles per degree, clamped to 5–60 tiles. Two bounded noise layers vary the outline. The effect applies only above sea level more than 185 tiles from the starting location. It does not turn water into land.
- The [AB adapter](../../atlas/biomes.lua) maps volcanic ground to the 105–150 range. Ordinary climates stop at 85. With AB's volcanic colors disabled, ordinary biomes remain. With no AB, [base terrain](../../atlas/atlas.lua) uses `dirt-7` and `red-desert-2`.
- [All 80 centers](thermal/volcanoes.json) had volcanic tiles on Base 2.1.24 with AB 0.8.1 at 270 tiles/degree, seed 42. Six volcano windows and four controls also had tile-level land and water checks. Switching the layer on and off preserved tile hashes in the Sahara, Greenland, South Pacific and at spawn. Terrain can affect ordinary entity placement. At Semeru the resource entity count went from 13 to 10 without changing the resource bonuses.
- [Compatibility checks](thermal/compat.json) included six volcanoes and four controls in Space Age 2.1.25 with AB, all volcanic colors disabled, and previews of Island and Vulcanus. Both previews matched their AB-only counterparts byte for byte. With a Tokyo start, protection covered Mount Asama's center at 90 and 150 tiles/degree. It was visible at 270. None of the samples contained volcanic tiles within the protected area.

## Keeping the snow line

Cliffs and snow originally evaluated all 620 ridge segments separately. The [compiler](../../tools/atlas_relief.py) partitions them by climate at build time. Ground temperature reads the 457 segments that could affect the snow line. Cliffs still use all 620. Each segment is emitted once with its original strength, coordinates and warp.

At 30 tiles/degree the maximum combined reach of cooling and displacement is about 0.664° per axis. The compiler expands each bounding box by 0.68°, then checks the extrema of the bilinear temperature field at grid nodes, corners and intersections of grid lines with the box. AB contributes −5.6 to 8 and ridges cool by at most 12. When the entire area is above 21, even the coldest point stays above the snow threshold of 3. Below −10, even the warmest point is at the minimum ground temperature. Only these two cases can be skipped. Colors on warm, snow-free mountains may change.

We compared the [build with all ridges](thermal/before.json) against the filtered build at [150](thermal/snow-150.json), [270](thermal/snow-270.json) and [450](thermal/snow-450.json) tiles/degree, using seeds 42 and 963. Fourteen geographic windows covered 1,376,256 tiles including 586,720 snow or ice tiles. The snow, water and volcano masks matched at every sampled tile. These comparisons cover the tested windows only. [Another 34 windows](thermal/regions-ab.json) passed climate, mountain pass and resource checks.

## Historical performance

This [0.4.3 comparison](thermal/benchmark.json) follows the [0.4.2 method](performance.md) on Base 2.1.24, Atlantic layout, London, 270 tiles/degree, seed 42. The table shows median new chunks per second across eight windows and three measured reloads in each order. Launch through map creation and 512-pixel preview rendering were timed once each. Package hashes distinguish the two 0.4.3 builds. The unfiltered build came from `266f07c`. The two runs took place at different times, so machine load may differ.

| Configuration | All ridges used for cooling | Filtered build | Terra Nauvis 1.3.0 |
|---|---:|---:|---:|
| Without AB | 617.21 | 628.31 | 602.14 |
| With AB | 502.65 | 517.90 | 567.62 |

With AB, filtering raised chunks/s by 3.0%, leaving F-Earth 8.8% behind Terra Nauvis in this version. Launch through map creation took 1.62 s for the filtered F-Earth build and 10.15 s for Terra Nauvis. Preview rendering took 0.404 s and 0.353 s. Base terrain skips ridge cooling, so the difference without AB cannot be attributed to the snow filter. These timings do not measure mature-factory UPS.

Removing layers individually [without AB](thermal/cost.json) and [with AB](thermal/cost-ab.json) showed that volcanoes added 671 and 670 tile operations respectively. Entity and cliff counts stayed unchanged. With AB in London, ridge cooling dropped from 7,694 operations to 5,815 and tile registers from 641 to 510. The build used 19,982 geographic terms.

## Skipping entire chunks

[Wube's description of linear noise evaluation](https://factorio.com/blog/post/fff-390) explains why a tile-level `if` still evaluates both branches. Terra Nauvis's [coast correction](https://github.com/jakemismas/factorio-terra-nauvis/blob/b701cf97cd4a4ba1c851fb4c0d35bd097edf8cef/terra-nauvis/scripts/bandfix.lua) consults a spatial index after chunk generation to skip unrelated chunks. Saving native work requires removing that dependency from the tile program.

A [temporary mod](../../tests/m4/early_exit.lua) tested mixed and mountainous routes, each with 648 fully generated chunk events. All variants checked ridge bounds by chunk row. The native one generated complete terrain. Two trials removed native ground cooling and either queried the full cooling field on a hit or requested only warped coordinates and evaluated nearby segments in Lua. [Median times](thermal/early-exit.json) cover two post-warmup runs in each order.

| Route | Skippable events | Full native | Query all ridges on hit | Nearby ridges on hit |
|---|---:|---:|---:|---:|
| Eight mixed regions | 621/648 | 3.587 s | 3.267 s | 3.253 s |
| Eight mountain regions | 36/648 | 3.926 s | 4.714 s | 3.969 s |

**Neither experimental path wrote tiles back.** Local evaluation saved about 9.3% on the mixed route and cost 1.1% more in mountains. Two mountain samples differed from the engine query by one cooled tile each, in opposite directions. Neither path verified final tiles or entities. Tile transitions, existing trees and preview consistency would still need handling. Version 0.4.3 kept build-time filtering and registers no chunk or tick callbacks.

## Reproduction

Follow the [build guide](../build.md). Put builds from `266f07c` and `e476df2` in `dist/before` and `dist/atlas` respectively. They share a filename. Set `AB_DIR` to the folder containing both AB packages. Use a local `factorio/` installation and GNU time, and run benchmarks serially.

```sh
A=dist/before/f-earth_0.4.3.zip
B=dist/atlas/f-earth_0.4.3.zip
python tools/package_mod.py --data data-src/cache --out-dir dist/atlas >dist/current.json
python tests/m4/check_volcanoes.py --game factorio --zip "$B" --ab-dir "$AB_DIR" \
  --build dist/current.json --output dist/volcanoes.json
for S in 150 270 450; do
  python tests/m4/check_snow.py --game factorio --baseline "$A" --candidate "$B" \
    --ab-dir "$AB_DIR" --scale "$S" --output "dist/snow-$S.json"
done
python tests/m4/compare_maps.py --previous "$A" --zip "$B" --terra terra-nauvis_1.3.0.zip \
  --ab-dir "$AB_DIR" --output dist/thermal-benchmark.json
python tests/m4/check_early_exit.py --data data-src/cache --zip "$B" --ab-dir "$AB_DIR" \
  --output dist/early-exit.json
```
