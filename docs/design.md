# F-Earth 0.5.3 map generation

[中文设计书](ryugi/specs/2026-12-27-f-earth-design.md) | [Build and verify](build.md) | [Player guide](../README.md)

## What the game loads

[The build](../tools/package_mod.py) reads pinned geographic inputs, compiles Lua noise expressions and writes both locales. Factorio uses the same expressions for its preview, initial map and newly explored chunks. The only runtime handler tells new players about a random start or scale adjustment. There are no per-tick or per-chunk terrain edits.

Only the Pacific and Atlantic F-Earth presets enable Earth on Nauvis. Other presets and planets keep their generators. A separate 544-term land mask supplies starting resources, keeping detailed shores and waterways out of the entity program. [AB compatibility tests](research/alien-biomes.en.md) include checks for expressions that would introduce this cost indirectly.

## Map coordinates

The [catalog](../atlas/starts.json) holds 107 locations in 11 regions and seven scales from 32 to 256 tiles per degree. Both presets default to Tasmania at 128. A fixed start uses hundredths of a degree. For random land the seed selects one of 185 pre-screened areas and an offset within it. The native menu keeps every regional row visible. Only the selected row enters the calculation.

At scale S, longitude increases by 1/S per tile east and latitude decreases by 1/S per tile south. This [equirectangular projection](https://proj.org/en/stable/operations/projections/eqc.html) stretches east–west distances at high latitudes. The usual extent of 360° by 145° gives an aspect ratio of about 2.48 to 1. Longitude is periodic in the model. Travel stops at the map edges.

The Pacific layout normally splits at 30° W and the Atlantic layout at 180°. The [bounds code](../atlas/start_bounds.lua) allows space for the starting area, moves a nearby edge if necessary and reduces the scale if the furthest edge would exceed 990,000 tiles. The game uses a half-open rectangle with rounded-out tile bounds. Options and the seed travel with the map.

## Coast and water

The compiler [simplifies polygons](../tools/vector_model.py) from Natural Earth 1:50m and checks them against 1:10m coastlines. It recovers selected lakes, island shapes and opposing shores. Named locations and test windows do not steer the fit. Early [raster experiments](research/m2.md) lost detail at high magnification. At 5500 tiles per degree a 16,384-column grid spans about 121 tiles per pixel.

Four successive coordinate offsets bend long straight edges and add smaller detail. Each 1° cell stores a short sequence of oriented vertices. The engine retrieves 17 values through native `spot_noise` queries and evaluates the winding of the segments. Sensitive vertices and overflow edges use direct calculations. Moving the [lookup tables](../tools/cell_winding.py) to separate noise expressions reduced map creation time in the [0.4.6 comparison](research/ab-comparison.en.md).

Rivers follow the distorted coordinates. Canals keep their surveyed paths. Shallow fords can occur along natural rivers. The [coastal band](research/shelf.en.md) varies around a target width of 5–10 tiles and retains the collision rules of deep water. The [starting area](../atlas/spawn.lua) keeps a dry 32-tile core and water near (44, 12). Four native spot queries share their candidate points with the starting ores. They extend land toward the patches after rivers and canals have been cut. The terrain keeps its full reach even when the ore quota shrinks the last patch. A nearby channel can still close.

At 32 and 45 tiles per degree, starting patch distances and widths scale by 0.5 and about 0.681. The inverse area factor increases ore per tile by 4 and about 2.16, respectively. Tile rounding and overlapping patches can affect the total. From 64 up the factor is 1. The transform never applies to regular patches.

On Base 2.1.24, seed 42 and 32 tiles per degree, the previous 172-tile floor added 82,937 land tiles at Tasmania and 56,386 at Singapore. The new floor added 3,408 and 4,455 respectively. Both rules were evaluated at the same scale against the unassisted terrain. The old menu did not offer 32.

## Climate, relief and resources

Temperature and precipitation use annual fields derived from 1991–2020 monthly means. Cliffs follow 620 ridge segments. With Alien Biomes, 457 of those segments contribute to surface cooling near the snow line. Trees read regional temperature. Eighty volcanic sites change the ground outside the protected start. [Volcano and snow tests](research/thermal.en.md)

The [resource compiler](../tools/atlas_deposits.py) ranks records within each commodity and retains 600 onshore sites. At 32 tiles per degree, 16 sites each for iron, copper, coal and oil and six for uranium can form major deposits. The ranking favors strong records with room between sites. Other sites enrich existing patches. Doubling the map scale allows roughly four times as many major sites, up to the available records. Once all sites qualify, the core radius grows with the scale.

The [resource rules](../atlas/resources.lua) preserve native patch placement for ordinary metals, coal and oil. Native patch growth levels off at 1,600 tiles. For additional distance `u = max(distance − 1600, 0)`, the native richness multiplier `1 + u/2600` becomes `1 + 0.5u/(1300 + u)`. This keeps the same initial slope and approaches 1.5. Outside the 184-tile starting area the yield factor is two thirds of that curve. Geographic deposits use the same bounded distance multiplier. The target is similar worldwide contributions from ordinary and geographic sources, with regional differences.

Stone has no site list. The starting area retains double stone richness, and other stone uses 2.5 times the bounded curve. At 32 and 45, smaller sampling regions and a proportional reduction in quantity per patch spread stone over more sites. [Sources and earlier measurements](research/resources.en.md)

The [full-world census](research/release-0.5.3/mining.json) covers seed 3436522328, Pacific Tasmania, 32 tiles per degree with Alien Biomes and Elevated Rails. Relative to a full-yield ordinary map with the bounded curve, ordinary iron contributed 66.7% and geographic effects added 68.6%. In the Australian window, geographic effects alone contributed 246% of the local reference. The worldwide target does not apply to individual regions.

## Limits and checks

The build counts 14,959 terms for coast, coordinate offsets and the coarse field, 17 index reads, 4,731 other geographic terms, 107 locations and 185 land areas. The total of **19,999** is an input budget. Engine instruction counts and [measured times](research/benchmark.md) are recorded separately.

The [index probe](research/release-0.5.0/index-2124.json) compares every cell with the compiler. Local tests check water routes, contiguous buildable ground, final tiles and resource entities. A high global agreement score can hide a blocked strait. The build still reports ten unresolved river outlet candidates. We have no validated best scale for every start. A useful crossing depends on the player's factory, rail network and available landfill.
