# Resource sites, supply and demand in 0.5.0

[简体中文](resources.md) | [Totals and standard errors](resources/summary.json) | [Site audit](resources/source-check.json) | [Recipe costs](resources/budgets.json)

Ordinary patches retain Factorio's distance scaling. Earth maps double the richness of stone for landfill. The other five resources can gain patches near selected sites. A missing production record never reduces ordinary deposits.

## How much does the map contain?

Headless Base 2.1.24, seed 42, default resources, no expansion or Alien Biomes. Earth starts in Tasmania with the Pacific layout. Base uses the same coordinate rectangle. The terrain control keeps the Earth map and starting mask but omits the geographic bonuses and stone multiplier. The census sums generated entities by their center positions. The figures cover resources across water as well as those reachable on foot.

**30 tiles/degree, complete count.** The frame covers 46,995,151 tiles. Land is in millions of tiles and solid resources in millions of items.

| Configuration | Land | Iron | Copper | Coal | Stone | Uranium | Wells | Stone/coal |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Base | 33.36 | 1,458.9 | 1,068.7 | 1,140.8 | 531.8 | 220.6 | 809 | 0.466 |
| Terrain control | 13.46 | 613.9 | 466.1 | 441.4 | 228.3 | 103.4 | 289 | 0.517 |
| [0.4.9](resources/30-atlas.json) | 13.46 | 654.9 | 500.5 | 471.3 | 228.3 | 109.9 | 636 | 0.484 |
| 0.5.0 rules | 13.46 | 655.0 | 502.7 | 471.5 | 456.5 | 109.9 | 646 | 0.968 |

Earth has less than half as much coal as the Base rectangle. Per land tile it has 35.0 units, compared with 34.2 in Base. The main difference is how much land is available. Stone reaches 90.8% of copper. Rounding to whole items produces a small difference from exactly doubling the old stone total.

**450 tiles/degree, spatial estimates.** Each run sampled 217,999,728 of 10,570,565,250 tiles. Land is in billions of tiles and solids in trillions of items.

| Configuration | Land | Iron | Copper | Coal | Stone | Uranium | Wells | Stone/coal |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Base | 7.73 | 3.68 | 3.28 | 3.13 | 1.55 | 0.66 | 198,205 | 0.496 |
| Terrain control | 3.03 | 1.61 | 1.52 | 1.41 | 0.68 | 0.31 | 76,699 | 0.483 |
| 0.5.0 rules | 3.03 | 1.64 | 1.55 | 1.45 | 1.36 | 0.31 | 81,840 | 0.939 |

The estimated stone/coal ratio has a spatial standard error of 0.105, giving an approximate 95% interval of 0.73–1.14. Stone/copper is 0.881 with a standard error of 0.093. Per land tile, Earth has about 540 iron, 511 copper, 479 coal, 450 stone and 102 uranium. The Base sample has 476, 424, 405, 201 and 85 respectively. Where land falls relative to the origin affects each average.

Compared with the terrain control, estimated global gains at 450 are 1.8% for iron, 2.2% for copper, 2.7% for coal and 1.2% for uranium. Local effects are stronger. In a separate [Space Age and AB check](release-0.5.0/regions-ab.json), all 15 sampled centers produced the matching resource. Existing iron, copper and coal patches in three nearby windows gained 29.5%, 29.6% and 17.2%. The local check deliberately targets districts.

### Oil flow

Wells keep producing. For an unmodified [pumpjack](https://wiki.factorio.com/Pumpjack), the nominal initial rate is the entity amount divided by 30,000. The lower rate is one fifth of the uncapped rate or 2 units/s, whichever is higher. Cap each rate at 1,000 units/s per well. Totals assume one pump per well with no modules, research bonuses or logistics limits.

| Scale | Base initial / floor | Control initial / floor | Earth initial / floor |
|---|---:|---:|---:|
| 30 | 25,375 / 5,083 | 9,859 / 1,972 | 15,698 / 3,145 |
| 450, estimated | 72,932,759 / 14,697,939 | 30,227,473 / 6,084,786 | 31,598,898 / 6,371,241 |

At 30, a 160-tile district radius spans 5.33°. The 135 oil centers add 124% more wells but only 59% more initial flow than the terrain control. At 450 the respective estimates are 6.7% and 4.5%. The small-map result is scale dependent.

## What the sources establish

The [compiler](../../tools/atlas_deposits.py) ranks records separately by commodity. At a duplicate coordinate it keeps the highest weight. After selecting the strongest site it scores candidates by squared spherical chord distance to the nearest selected site times a compressed log weight. Minimum separation is 0.55°. Sites must pass the coarse land mask and both the 1:10m and simplified vector land tests. In-game water, collision and resource controls can still affect individual patches.

| Material | Source rows | Filtered | On land | Unique land points | Centers | Outside bonus radius at 450 |
|---|---:|---:|---:|---:|---:|---:|
| Iron | 980 | 609 | 602 | 600 | 125 | 0 |
| Copper | 2,565 | 2,325 | 2,198 | 2,194 | 135 | 745 |
| Coal | 7,436 | 3,591 | 3,563 | 3,514 | 125 | 116 |
| Oil | 7,673 | 3,873 | 3,127 | 2,969 | 135 | 34 |
| Uranium | 157 | 157 | 155 | 153 | 80 | 0 |

The last column counts unique eligible points at least 3.5 map degrees from a matching center, before the starting-area fade. Copper has the largest coverage gap. The 600 selected coordinates are distinct. Nearby unlike resources can still compete for placement.

- **Iron.** In GEM, 533 rows with positive reserves sum to 144.46 billion tonnes. Only 67 selected records report reserves, totaling 33.03 billion tonnes. Design capacity determines the weight. Operations and complexes have different reporting boundaries.
- **Copper.** For 1,415 source records and 114 selected sites, `oreton × cugrd / 100` sums to 2,095.065 and 805.289 in source tonnage units. This historical metal proxy can include mined material. Copper-specific deposit classes can qualify at minimum weight without tonnage. Polymetallic massive sulfides require a positive copper grade.
- **Coal.** The selected sites include 91 reported positive outputs totaling 881.733 million tonnes/year and 34 missing reports with 286.71 million tonnes/year of capacity. Reporting years differ. The previous fallback also admitted 65 explicit zeros with positive capacity. Blank accuracy fields establish no positional precision.
- **Oil.** The selected production figures sum to 4,182.555 million barrels of oil equivalent per year across different reporting years. Gas-inclusive capacity cannot stand in for oil output.
- **Uranium and stone.** The Wikidata snapshot gives IDs and points with no comparable reserves or consistent operating status. Points carry equal weights. Stone has no geographic site list.

These are observations with different units and dates. The USGS reports about 200 billion tonnes of [crude iron ore reserves](https://pubs.usgs.gov/periodicals/mcs2026/mcs2026-iron-ore.pdf), 980 million tonnes of [contained copper](https://pubs.usgs.gov/periodicals/mcs2026/mcs2026-copper.pdf) and no comparable global total for [crushed stone](https://pubs.usgs.gov/periodicals/mcs2026/mcs2026-stone-crushed.pdf). We use site evidence for location, never as a cross-resource conversion rate.

### Reviewed records

A comparison against [Natural Earth administrative areas](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/10m-admin-1-states-provinces/) identified discrepancies for review. The [eight exclusions](../../data-src/deposit-exclusions.json) refer only to records in the pinned source editions. None inserts a replacement coordinate.

| Input ID | Evidence |
|---|---|
| Iron P100000128342 | [GEM](https://www.gem.wiki/Baowu-Ma_Steel_Baixiangshan_Mine) places Baixiangshan at 33.459444° N. The [mine engineering paper](https://www.fx361.com/page/2019/0603/18728172.shtml) gives 31°27′34″ N with matching longitude. |
| Coal M7221 | The cached point falls in Abuja. The [mine record](https://www.gem.wiki/Zuma_Coal_Mining_Project) locates Zuma in Kogi. |
| Coal M4326 | The [Binh Minh mine](https://www.gem.wiki/Mine_at_Binh_Minh) is in Quang Ninh. The export points to An Giang. |
| Coal M3241 | [BGG](https://www.gem.wiki/BGG_Coal_Mine) operates in South Sumatra. The export points to Jakarta. |
| Coal M1492 | [Hasil Bumi Persada](https://www.gem.wiki/Hasil_Bumi_Persada_Coal_Mine) is listed in South Kalimantan. The point lies on Sulawesi. |
| Oil L100000317372 | [Río Chico in Chubut](https://energyia.ar/energydata/yacimientos/rio-chico) and the namesake in Tierra del Fuego are distinct. The export combines the former label with the latter location. |
| Copper sed 21 | [N'Toum](https://www.mindat.org/loc-228185.html) is in Gabon. The table point lies in Equatorial Guinea. |
| Copper vms 1342 | The location of Kutam in the [USGS field survey](https://pubs.usgs.gov/of/1978/0519/report.pdf#page=7) conflicts with the point across the border. |

A label mismatch alone is insufficient. [Barsingsar](https://www.gem.wiki/Barsingsar_coal_mine) has inconsistent state labels but coordinates consistent with the mine description. [Emlichheim–Schoonebeek](https://zoek.officielebekendmakingen.nl/blg-1022400.pdf#page=33) crosses a national boundary. Historical Canadian administrative names also need care. Removing the zero-production fallback alone changes 33 coal centers. After all corrections, 5 iron, 7 copper, 36 coal and 7 oil centers change relative to 0.4.9.

### Independent samples

The [historical production database](https://zenodo.org/records/7369478) provides a separate geographic check. Select mines with positive observations and coordinates, group sub-sites by parent facility and require the primary commodity for iron, copper and coal. Uranium can be a by-product. Count facilities within 25 km of a matching filtered record, a unique land candidate and a selected center respectively. Iron scores 52 / 51 / 22 of 62, copper 45 / 45 / 5 of 60, coal 374 / 373 / 55 of 418 and uranium 3 / 3 / 3 of 4. Proximity alone does not identify a mine. Four uranium facilities cannot establish global coverage.

Of 135 oil centers, 109 intersect an onshore oil or oil-and-gas polygon in [PRIO PETRODATA 1.2](https://www.prio.org/data/11). They intersect 98 of 643 eligible polygons. Editions, dates and feature granularity differ. Neither reference is an input to generation.

## What a factory needs

The calculation uses Base 2.1.24 recipes and technology prerequisites. Fractional batches are allowed. Advanced oil processing, cracking and solid fuel share refinery outputs. No modules, productivity bonuses, electricity, smelting fuel, factory construction, freight or defenses are included.

| Scenario | Iron | Copper | Coal | Stone | Crude oil |
|---|---:|---:|---:|---:|---:|
| Silo research, one silo and one empty rocket, total | 247,591 | 188,863 | 19,092 | 19,667 | 531,581 |
| 100 SPM, including space but excluding military, per minute | 14,787 | 14,829 | 1,362 | 1,167 | 41,803 |
| 100 SPM, all seven packs, per minute | 15,362 | 14,879 | 1,862 | 2,167 | 41,803 |

These recipes consume no uranium directly. A 50 MW coal plant at ideal conversion consumes another 750 coal/min. A one-tile path across [one measured Bass Strait route](release-0.5.0/bass.json) takes 892 landfill or 44,600 stone at 450 tiles per degree. Elevated Rails changes that cost. Total resources do not guarantee that an island has oil or a dry route to a second mine.

In the [Base richness expression](https://github.com/wube/factorio-data/blob/2.1.24/core/lualib/resource-autoplace.lua), the distance multiplier is `max(1, (1000 + distance) / 2600)`. With an across-the-board 20% penalty, a patch 4,000 tiles away would have the same multiplier as an undiscounted patch at 3,000 tiles. Ordinary patches keep the original curve.

## Reproduction

[Build the package](../build.md) first. The [census](../../tests/m4/resource_census.py) uses a frame aligned to the same Pacific Tasmania coordinates for all three configurations. The 30-scale census covers every tile once. At 450 it partitions 480 × 480 blocks, including clipped edges, into 24 × 10 spatial strata. Four blocks are sampled without replacement in each stratum using RNG seed 20261229. All modes use the same 960 blocks. Totals use inverse inclusion probabilities. Ratios use paired totals and linearized standard errors with a finite population correction. The sampling errors exclude variation between seeds, locations and mod sets.

The release candidate used for the map census had the internal version 0.4.10. All 17 Lua files match the published 0.5.0 build byte for byte. Baseline and terrain-control runs used 0.4.9. The controls remove geographic overrides. The earlier Bass Strait measurement used the same terrain with resources irrelevant to the water mask. See [validation](release-0.5.0/README.md). The raw records preserve the original identifiers.

```sh
mkdir -p dist/resources
for s in 30 450; do
  for mode in base land atlas; do
    python tests/m4/resource_census.py --game factorio --zip dist/atlas/f-earth_0.5.0.zip --scale "$s" --mode "$mode" --output "dist/resources/$s-${mode/atlas/final}.json"
  done
done
python tests/m4/resource_totals.py dist/resources
python tests/m4/resource_demand.py /path/to/script-output/data-raw-dump.json
python tests/m4/audit_deposits.py --data data-src/cache --mines open_database_mine_production.zip --petroleum "PETRODATA v12 Data.zip"
```

Use Bash for the loop. Export the recipe dump with Factorio's `--dump-data` and only Base enabled. Download the two optional audit archives from the reference links above. The script checks their SHA-256 values. Omit both options for the build-input audit alone. The census runs headless in temporary directories, checkpoints after each batch and resumes the matching plan. It is a research measurement, not a required release step.
