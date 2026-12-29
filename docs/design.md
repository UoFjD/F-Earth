# F-Earth 0.5.0 map generation

[中文设计书](ryugi/specs/2026-12-27-f-earth-design.md) | [Build and verify](build.md) | [Player guide](../README.md)

## What the game loads

[The build](../tools/package_mod.py) reads pinned geographic inputs, compiles Lua noise expressions and writes both locales. Factorio uses the same expressions for its preview, initial map and newly explored chunks. The only runtime handler tells new players about a random start or scale adjustment. There are no per-tick or per-chunk terrain edits.

On Nauvis, a preset with its own elevation keeps it. The Earth layers are also inactive on other planets. A separate 544-term land mask supplies starting resources, keeping detailed shores and waterways out of the entity program. [AB compatibility tests](research/alien-biomes.en.md) include checks for expressions that would introduce this cost indirectly.

## Map coordinates

The [catalog](../atlas/starts.json) holds 107 locations in 11 regions and ten scales. A fixed start uses hundredths of a degree. For random land the seed selects one of 192 pre-screened areas and an offset within it. The native menu keeps every regional row visible. Only the selected row enters the calculation.

At scale S, longitude increases by 1/S per tile east and latitude decreases by 1/S per tile south. This [equirectangular projection](https://proj.org/en/stable/operations/projections/eqc.html) stretches east–west distances at high latitudes. The usual extent of 360° by 145° gives an aspect ratio of about 2.48 to 1. Longitude is periodic in the model. Travel stops at the map edges.

The Pacific layout normally splits at 30° W and the Atlantic layout at 180°. The [bounds code](../atlas/start_bounds.lua) allows space for the starting area, moves a nearby edge if necessary and reduces the scale if the furthest edge would exceed 990,000 tiles. The game uses a half-open rectangle with rounded-out tile bounds. Options and the seed travel with the map.

## Coast and water

The compiler [simplifies polygons](../tools/vector_model.py) from Natural Earth 1:50m and checks them against 1:10m coastlines. It recovers selected lakes, island shapes and opposing shores. Named locations and test windows do not steer the fit. Early [raster experiments](research/m2.md) lost detail at high magnification. At 5500 tiles per degree a 16,384-column grid spans about 121 tiles per pixel.

Four successive coordinate offsets bend long straight edges and add smaller detail. Each 1° cell stores a short sequence of oriented vertices. The engine retrieves 17 values through native `spot_noise` queries and evaluates the winding of the segments. Sensitive vertices and overflow edges use direct calculations. Moving the [lookup tables](../tools/cell_winding.py) to separate noise expressions reduced map creation time in the [0.4.6 comparison](research/ab-comparison.en.md).

Rivers follow the distorted coordinates. Canals keep their surveyed paths. Shallow fords can occur along natural rivers. The [coastal band](research/shelf.en.md) varies around a target width of 5–10 tiles and retains the collision rules of deep water. The starting area adds land after channel cuts and provides a pond near (44, 12). On small maps that ordering can block a nearby passage. [Istanbul and Panama](research/atlas.en.md) illustrate the trade-off.

## Climate, relief and resources

Temperature and precipitation use annual fields derived from 1991–2020 monthly means. Cliffs follow 620 ridge segments. With Alien Biomes, 457 of those segments contribute to surface cooling near the snow line. Trees read regional temperature. Eighty volcanic sites change the ground outside the protected start. [Volcano and snow tests](research/thermal.en.md)

The [resource compiler](../tools/atlas_deposits.py) ranks records within each commodity, filters land candidates and selects 600 centers. The [game expressions](../atlas/resources.lua) can add a patch at the center and enrich existing patches around it. Ordinary patches keep native distance scaling. Stone has no site list. Earth maps double its native richness for landfill. [Source checks and resource budgets](research/resources.en.md)

## Limits and checks

The build counts 14,959 terms for coast, coordinate offsets and the coarse field, 17 index reads, 4,724 other geographic terms, 107 locations and 192 land areas. The total of **19,999** is an input budget. Engine instruction counts and [measured times](research/benchmark.md) are recorded separately.

The [index probe](research/release-0.5.0/index-2124.json) compares every cell with the compiler. Local tests check water routes, contiguous buildable ground, final tiles and resource entities. A high global agreement score can hide a blocked strait. The build still reports ten unresolved river outlet candidates. We have no validated best scale for every start. A useful crossing depends on the player's factory, rail network and available landfill.
