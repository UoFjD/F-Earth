# F-Earth Atlas

## Software license

SPDX-License-Identifier: GPL-3.0-only

F-Earth, Copyright (C) 2026 F-Earth contributors

You may redistribute and modify this software under version 3 of the
GNU General Public License as published by the Free Software Foundation.
It comes without warranty, including any implied warranty of merchantability
or fitness for a particular purpose. The full terms are in LICENSE.
The data sources below retain their own terms.

## Modified code from Terra Nauvis

Terra Nauvis 1.3.0, Copyright (C) 2026 Jake Mismas, GNU GPL version 3.

On 2026-12-28 F-Earth contributors extracted the segment distance function,
segment calls, number formatting and minimum reduction from the following
upstream file into `tools/terra_segments.py`:
https://github.com/jakemismas/factorio-terra-nauvis/blob/b701cf97cd4a4ba1c851fb4c0d35bd097edf8cef/tools/build_waterways.py
(SHA-256 d173a2321cc90dbee8685661f8601afaaf324515bc6f58f50310ad9344a44962).
On the same date F-Earth adapted the routines for global coordinates and
added a bounded-slope projection in a local orthogonal frame for rivers
and ridges. The original projection is retained for canals.

Terra Nauvis is based on EarthMaps by HySpeed, descended from Factorio
World by TheOddler. Both projects are licensed under GNU GPL version 3.
No Terra Nauvis geographic data, art, game assets or precompiled maps are
included or used to generate Atlas. Terra Nauvis is not a runtime dependency.

## Physical vectors

Made with Natural Earth, public domain. https://www.naturalearthdata.com/about/terms-of-use/
Land and lakes at 1:50m and 1:10m, plus 1:10m rivers and lake centerlines.
The source repository records exact versions, URLs and SHA-256 digests in
data-src/sources-50m.json, data-src/sources.json and data-src/sources-waterways.json.

Factorio is a trademark of Wube Software. This mod is unaffiliated with Wube Software.

## Additional inputs

The versioned input manifest data-src/sources-atlas.json records exact
source files and SHA-256 digests. These transformations are by F-Earth.
The following acknowledgements and data terms remain applicable.

- Eurostat GISCO, SeaRoute, revision 88a2e568. The classified Kiel and
  Corinth routes come from the 5 km maritime network. The project credits
  the Oak Ridge National Labs CTA Transportation Network Group, Global
  Shipping Lane Network, World, 2000, with European AIS-based additions.
  F-Earth joins and simplifies the route lines and extends them to water
  on its own coastline. No SeaRoute code is included.
  https://github.com/eurostat/searoute/tree/88a2e568a8e0144d1f5a81c3931a7bc2bcce6901
- NCEP/NCAR Reanalysis 1 data provided by NOAA Physical Sciences Laboratory,
  Boulder, Colorado, USA. F-Earth uses the 1991–2020 climatological monthly
  means of 2 m air temperature and precipitation rate. They are weighted by
  month length, converted to gameplay fields and resampled globally.
  https://psl.noaa.gov/data/gridded/data.ncep.reanalysis.html
- SRTM15+ v2.7, Tozer et al. (2019), https://doi.org/10.1029/2019EA000658
  via the GMT Earth Relief 10 arc minute pixel grid. F-Earth estimates
  local prominence and relief and fits sparse chains of mountain ridges.
  https://www.generic-mapping-tools.org/remote-datasets/earth-relief.html
- Global Volcanism Program, Smithsonian Institution. Volcanoes of the World,
  v5.4.2 (23 December 2026), compiled by Venzke, E. Holocene Volcanoes
  retrieved through WFS on 28 December 2026. CC0 1.0. F-Earth retains five
  factual columns in data-src/volcanoes.csv and selects a subset of sites
  on the simplified land. Terrain effects are gameplay approximations.
  https://doi.org/10.5479/si.GVP.VOTW5-2026.5.4
  https://volcano.si.edu/database/webservices.cfm
  https://volcano.si.edu/gvp_termsofuse.cfm
  https://creativecommons.org/publicdomain/zero/1.0/
- Global Energy Monitor, Global Iron Ore Mines Tracker (September 2026),
  Global Coal Mine Tracker (August 2026) and Global Oil and Gas Extraction
  Tracker (March 2026). F-Earth filters operating locations, drops entries
  with country-only positioning and selects a geographically dispersed
  sample on its playable land. Only gameplay influences are generated.
  These data are provided under Creative Commons Attribution 4.0 International.
  https://creativecommons.org/licenses/by/4.0/
  https://globalenergymonitor.org/projects/global-iron-ore-mines-tracker
  https://globalenergymonitor.org/projects/global-coal-mine-tracker
  https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker
- U.S. Geological Survey, porphyry copper, sediment-hosted copper and
  volcanogenic massive sulfide records, via the USGS_MRDS files in the
  Global Copper Deposit Dataset repository, revision b4ac3852.
  F-Earth filters by deposit class and copper grade, then selects sites by
  geographic separation with a size weight. No merged database is shipped.
  https://github.com/dawn-a/Global-copper-deposit-dataset/tree/b4ac3852ea0d36e25d3fbbf456ff8ee43e966318
  https://doi.org/10.1002/gdj3.70040
- Wikidata contributors, CC0 1.0. A query for mine items reporting uranium
  or uranium ore as output was retrieved on 2026-12-28. F-Earth discards
  ambiguous coordinates and retains item identifiers and rounded points.
  The query and normalized snapshot are in data-src/uranium.json.
  https://www.wikidata.org/wiki/Wikidata:Licensing
  https://creativecommons.org/publicdomain/zero/1.0/

Resource sites are selective gameplay approximations. They do not indicate
actual reserves, ownership, resource availability or complete coverage.
