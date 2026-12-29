# F-Earth 0.4.1 with Alien Biomes

**English** | [简体中文](alien-biomes.md)

[Installation](../../README.md#optional-alien-biomes) | [Map presets and starts](atlas.en.md) | [Adapter](../../atlas/biomes.lua) | [Compatibility results](biomes/compatibility.json)

**Optional installation.** Enable [Alien Biomes](https://mods.factorio.com/mod/alien-biomes) and its graphics dependency in the mod manager before creating a new map. The tested pair is Alien Biomes 0.8.1 with Alien Biomes Graphics 0.8.0. F-Earth bundles neither mod and adds no startup settings. Multiplayer clients need matching mods and settings.

This page records screenshots and measurements from 0.4.1. See [0.4.3 volcanoes and snow lines](thermal.en.md) for later previews. Version [0.4.2](performance.md) kept ridge cooling for ground temperature. Trees use climate temperature and tile restrictions, and ground textures share noise calculations.

## What changes

Factorio generated these previews using seed 42 at 90 tiles/degree. Resource and enemy base sizes were set to zero for visibility. The resource tests below used default settings.

| Alps and northern Italy | Nile, Suez Canal and Red Sea |
|---|---|
| ![Alpine snow line](biomes/alps.png) | ![Red Sea and Nile delta](biomes/red-sea.png) |

- Global temperature and rainfall set the broad pattern. Alien Biomes adds local temperature variation, and cooling near ridges creates an approximate snow line. Aridity and terrain noise influence sand color. The calculation uses no place names, test locations or additional geographic terms.
- Ordinary temperatures stay below the volcanic range. Version 0.4.1 had no separate volcano layer. Snow reflects ridge geometry and climate, so it cannot establish true elevation or glacier boundaries.
- F-Earth supplies coasts, rivers, fords, canals and the starting pond. Only deep water needs a change to the Alien Biomes depth threshold. Its random rivers, coastal shallows and inland mud pools are suppressed on Earth. Its decorations, tree varieties and placement rules still apply.
- Both palm species depend on sand and climate. On Earth their local elevation input stays at the midpoint of their preferred range. This avoids evaluating detailed coasts and rivers for tree placement and allows palms on suitable inland sand.

## Verification

[Base 2.1.24](biomes/regions.json) sampled 34 windows at 270 tiles/degree. In 128 × 128 samples for seeds 42 and 963, Greenland had snow and ice, the Amazon had green vegetation, the Sahara had sand and the South Pacific had deep water. The Himalayan windows had 12,836 and 16,295 snow or ice tiles respectively. Other checks covered six mountain passes, the centers and edges of five resource types and the effect of setting patch size or frequency to zero.

[Space Age 2.1.25](biomes/water.json) used seed 42 for all four canals at 30, 270 and 450 tiles/degree. At 450 tiles/degree we also checked fords, character and vehicle placement and offshore pump sites on the Nile, Amazon, Murray and Yangtze. Passage varies with scale and location.

With the same settings and seed, Earth without Alien Biomes matched the 0.4.0 preview. With Alien Biomes, the Island and Vulcanus previews matched their respective Alien Biomes controls. F-Earth switches climate and cliff behavior inside the default expressions and preserves attributes explicitly set by other presets.

## Cost

Both columns use Base 2.1.24, Alien Biomes, seed 42 and 270 tiles/degree. The old version loaded successfully, but trees reading elevation pulled all detailed terrain into the entity program.

| Compiled operations | 0.4.0 + AB | 0.4.1 + AB |
|---|---:|---:|
| Tile | 167,947 | 175,709 |
| Entity | 174,933 | 20,612 |
| Cliff | 7,823 | 7,823 |

At this stage ridge cooling affected both ground and vegetation. Entity operations fell by about 88% while tile operations rose by 4.6%. These counts do not directly predict chunks/s or UPS.

## Reproduction

Check out `02701c8` for the historical measurements and run from the repository root. See the [build guide](../build.md) for build setup. Set `BASE` and `SPACE_AGE` to the respective installation directories and `AB_DIR` to the directory containing both Alien Biomes ZIPs. The scripts enable the specified mods only in temporary directories.

```sh
Z=dist/atlas/f-earth_0.4.1.zip
python tests/m4/check_regions.py --game "$BASE" --zip "$Z" --ab-dir "$AB_DIR" --output dist/regions-ab.json
python tests/m4/check_waterways.py --game "$SPACE_AGE" --zip "$Z" --space-age --ab-dir "$AB_DIR" --output dist/water-ab.json
```
