Build a factory on Earth. Plan a crossing from Tasmania to mainland Australia, follow the Nile to the Mediterranean or take a railway through the Alps.

## Choose where to start

F-Earth generates Earth on Nauvis. Pick **F-Earth (Pacific centered)** or **F-Earth (Atlantic centered)** in the map generator. Under **Terrain**, choose a scale and starting region, then select a location in that region's row. Check the native preview before you start.

Choose from [107 locations](https://github.com/UoFjD/F-Earth/blob/v0.5.5/docs/research/atlas.en.md#starting-locations) across 11 regions, or let the map seed pick a location. Seven scales range from 32 to 256 tiles per degree. Both presets start in Tasmania at 128. Try 64 for a shorter crossing to Australia.

## Explore the map

Major rivers have shallow fords. The Suez, Panama, Kiel and Corinth canals link adjacent waters. A lighter band along the coast still blocks travel. Cliffs follow mountain ridges and leave gaps for passes.

Major mining districts have large deposits that can supply a railway for a long time. Ordinary resources still spawn elsewhere. Their richness increases with distance and gradually levels off. Smaller maps have more frequent stone patches to help with landfill.

## Compatibility and limits

Requires Factorio 2.1.24 or later in the 2.1 series. Start a new map. The base game is sufficient. Space Age and Elevated Rails are optional. Other planets keep their terrain.

The first world view and regional previews use [Alien Biomes](https://mods.factorio.com/mod/alien-biomes) 0.8.1 and [Alien Biomes Graphics](https://mods.factorio.com/mod/alien-biomes-graphics) 0.8.0. The second world view shows the same map with base terrain. If you use Alien Biomes, enable version 0.8.1 or later.

The map has fixed edges. Small islands and channels may disappear. Land added around the crash site and starting ores can still close a narrow strait. At 32 and 45 tiles per degree, smaller starting patches hold more ore per tile.

## Performance

In the [0.5.5 benchmark](https://github.com/UoFjD/F-Earth/blob/v0.5.5/docs/research/benchmark.md), F-Earth generated a median 811 chunks/s without Alien Biomes and 772 with it, including partially generated neighbors. Six runs used headless Factorio 2.1.24 on Linux, an i9-13900H, London, 128 tiles per degree and seed 42. Median time from launch through map creation and exit was 1.37 s without Alien Biomes and 1.67 s with it.

## Credits and source

Segment calculations are adapted from Jake Mismas's [Terra Nauvis](https://github.com/jakemismas/factorio-terra-nauvis). No additional Earth mod is required. See [geographic data and credits](https://github.com/UoFjD/F-Earth/blob/v0.5.5/data-src/NOTICE-atlas.md) for Natural Earth and the other sources.

[Source archives](https://github.com/UoFjD/F-Earth/releases) under [GNU GPL version 3 only](https://github.com/UoFjD/F-Earth/blob/master/LICENSE). [Report an issue](https://github.com/UoFjD/F-Earth/issues).
