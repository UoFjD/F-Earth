# F-Earth 0.4.8 coastal water

**English** | [简体中文](shelf.md)

A band of lighter water follows the coastline. Version 0.4.8 uses the strongest of the three tested variations by default. Its target width varies from 5 to 10 tiles with position and map seed. The color does not change collisions. Characters and vehicles still follow the existing river ford rules.

[Akashi Strait](shelf/jp.png) | [Cook Strait](shelf/cook.png) | [Dalmatian coast](shelf/it.png)

These 640 × 640 previews come from Base 2.1.24 with Alien Biomes 0.8.1 and Graphics 0.8.0, seed 42. Each image from the finished build matched the selected preview byte for byte.

## Implementation

- [Distance to shore](../../tools/atlas_shelf.py) reuses the decoded vertices and warped sample point to calculate squared distance to each coastline segment. It skips the artificial eastern edge introduced when clipping a cell. Spare slots hold approximate endpoints of segments already handled by direct intersections. None of the 305 additional pairs has a join bit, so the original winding calculation ignores them.
- The [water tile rule](../../atlas/shelf.lua) reuses the second longitude warp. It reverses the attenuation at high scales and clamps the result to ±1. The target width is 7.5 plus 2.5 times that value. Disabling deep water directly changed Factorio's shoreline corrections. The new `fe-coastal-water` tile retains deep water's collision and fluid properties with ordinary water's appearance. It applies only to natural water on the Earth map more than 185 tiles from the starting location. Mods that list water tiles by name may need to include it.
- The [build report](shelf/build.json) counts 17 lookups within 19,999 geographic terms and noise calls. The tables hold 80,045 integers including spare endpoints and padding. The change adds no noise samples, recurring scripts or player settings. The engine's compiled operation count is a separate metric.

## Results in Factorio

We compared eight 512 × 320 coastal windows with 0.4.6 at two settings. The 450 tiles/degree run used seed 42 without Alien Biomes. The 270 run used seed 963 with Alien Biomes. [All 2,621,440 tiles](shelf/shore.json) kept their land or water classification.

We excluded the outer 12 tiles of each window, selected light water sharing an edge with deep water and measured Euclidean distance to the nearest land tile center.

| Variant | In range at 450 tiles/degree | In range at 270 tiles/degree | Combined |
|---|---:|---:|---:|
| [0.4.7 fixed width](shelf/fixed-shore.json) | 4,191 / 4,706 | 5,920 / 6,450 | 90.6% |
| 0.4.8 strong variation | 3,914 / 4,750 | 5,073 / 6,421 | 80.4% |

Of 64,868 water tiles within five tiles of land, 98.2% kept the lighter color. The calculation uses warped coordinates and the game samples discrete tiles. On crowded coastlines and near cell boundaries the band can be narrower, wider or locally absent. These samples cover only the tested locations, scales and seeds.

With [Space Age 2.1.25 and Alien Biomes](shelf/water.json), all four canals remained open at 30, 270 and 450 tiles/degree. Crossing and pump placement results on the Nile, Amazon, Murray and Yangtze matched 0.4.6. The [timing data](shelf/fixed-benchmark.json) compare the fixed-width 0.4.7 trial against 0.4.6. There was no separate timing run for 0.4.8.

## Reproduction

Follow the [build guide](../build.md) to prepare the data. See the [installation guide](../../README.md) for players. Build 0.4.6 at `a7baea5` and 0.4.8 at `716c38e`, or use the corresponding packages. All 17 Lua files in 0.4.9 match 0.4.8 byte for byte. Set `AB_DIR` to the directory containing both Alien Biomes ZIPs and `SA` to the Space Age installation root.

```sh
D=dist/atlas
A=$D/f-earth_0.4.6.zip
B=$D/f-earth_0.4.8.zip
python tests/m4/check_shelf.py --game factorio --baseline "$A" --candidate "$B" \
  --ab-dir "$AB_DIR" --output "$D/shore.json"
python tests/m4/check_waterways.py --game "$SA" --space-age --zip "$B" \
  --ab-dir "$AB_DIR" --output "$D/water.json"
```
