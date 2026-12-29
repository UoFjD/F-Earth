# F-Earth

SPDX-License-Identifier: GPL-3.0-only

Copyright (C) 2026 F-Earth contributors

You may redistribute and modify this software under version 3 of the GNU
General Public License as published by the Free Software Foundation.
It comes without warranty, including any implied warranty of merchantability
or fitness for a particular purpose. See LICENSE for the full terms and
SOURCE.txt for the source of this release. Third-party data retain their
own terms.

## Modified code from Terra Nauvis

Terra Nauvis 1.3.0, Copyright (C) 2026 Jake Mismas, GNU GPL version 3.

On 2026-12-28 F-Earth contributors adapted the segment distance function,
call generator, number formatting and minimum reduction from
[tools/build_waterways.py](https://github.com/jakemismas/factorio-terra-nauvis/blob/b701cf97cd4a4ba1c851fb4c0d35bd097edf8cef/tools/build_waterways.py)
in `tools/terra_segments.py`. The original file has SHA-256
`d173a2321cc90dbee8685661f8601afaaf324515bc6f58f50310ad9344a44962`.
F-Earth uses global coordinates and a bounded-slope projection for rivers
and ridges. Canals retain the original projection.

Terra Nauvis builds on EarthMaps by HySpeed and Factorio World by TheOddler,
both under GNU GPL version 3. F-Earth supplies its own geography and does
not require Terra Nauvis.

## Land, water and climate

The source package records the input files, versions and checksums in
`data-src/sources*.json`. F-Earth contributors made the adaptations below.

- Made with [Natural Earth](https://www.naturalearthdata.com/about/terms-of-use/),
  public domain. We simplified the 1:50m and 1:10m land and lake outlines
  and the 1:10m river and lake centerlines.
- Eurostat GISCO, [SeaRoute](https://github.com/eurostat/searoute/tree/88a2e568a8e0144d1f5a81c3931a7bc2bcce6901),
  revision 88a2e568, 5 km maritime network. The project credits the Oak
  Ridge National Laboratory CTA Transportation Network Group, Global
  Shipping Lane Network, World, 2000, with European AIS additions. On
  2026-12-28 we joined and simplified the classified Kiel and Corinth
  routes and extended them to our shoreline. Eurostat is not responsible
  for these changes. See LICENSE-SeaRoute.txt for the European Union
  Public Licence v. 1.2. We distribute neither the original network nor
  the SeaRoute software.
- [NCEP/NCAR Reanalysis 1](https://psl.noaa.gov/data/gridded/data.ncep.reanalysis.html)
  data provided by NOAA Physical Sciences Laboratory, Boulder, Colorado,
  USA. We weighted 1991–2020 monthly means of 2 m air temperature and
  precipitation rate by month length and resampled them for the game.
- [SRTM15+ v2.7](https://topex.ucsd.edu/pub/srtm15_plus/README_V2.7.txt),
  [Tozer et al. (2019)](https://doi.org/10.1029/2019EA000658), via
  [GMT Earth Relief](https://www.generic-mapping-tools.org/remote-datasets/earth-relief.html).
  We derived ridge lines from the 10 arc-minute grid. The authors published
  the [SRTM15+ GMT grids](https://doi.org/10.6084/m9.figshare.7979780.v2)
  under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Smithsonian Institution, Global Volcanism Program, [Volcanoes of the World](https://doi.org/10.5479/si.GVP.VOTW5-2026.5.4),
  v5.4.2 (23 December 2026), compiled by E. Venzke. We retained five
  factual columns of the Holocene Volcanoes [WFS export](https://volcano.si.edu/database/webservices.cfm)
  of 28 December 2026 in `data-src/volcanoes.csv` and selected 80 sites.
  [Smithsonian terms](https://volcano.si.edu/gvp_termsofuse.cfm),
  [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).

## Mineral and oil locations

The mod uses selected coordinates to influence nearby resource patches.
Production, capacity and geological observations are used to select sites.
They do not represent the quantity of ore available in the game.

- Global Energy Monitor, [Global Iron Ore Mines Tracker](https://globalenergymonitor.org/projects/global-iron-ore-mines-tracker)
  (September 2026), [Global Coal Mine Tracker](https://globalenergymonitor.org/projects/global-coal-mine-tracker)
  (August 2026) and [Global Oil and Gas Extraction Tracker](https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker)
  (March 2026), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
  We filtered operating sites, excluded country-only locations and
  conflicting records, and selected 125 iron, 125 coal and 135 oil sites
  on land. The Lua expressions retain their coordinates.
- U.S. Geological Survey, porphyry copper, sediment-hosted copper and
  volcanogenic massive sulfide records, via the USGS_MRDS files in the
  [Global Copper Deposit Dataset](https://github.com/dawn-a/Global-copper-deposit-dataset/tree/b4ac3852ea0d36e25d3fbbf456ff8ee43e966318)
  by [Bin Wang, Renguang Zuo and Oliver P. Kreuzer (2025)](https://doi.org/10.1002/gdj3.70040).
  We selected 135 copper sites by deposit class, reported grade and
  tonnage where available, and geographic separation. The merged
  database is not included.
- [Wikidata contributors](https://www.wikidata.org/wiki/Wikidata:Licensing),
  [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).
  We queried mines reporting uranium or uranium ore on 2026-12-28,
  discarded ambiguous points and rounded the coordinates. The source
  package includes the query and snapshot in `data-src/uranium.json`.
  The game uses 80 sites.

Factorio is a trademark of Wube Software. F-Earth is unaffiliated with Wube Software.
