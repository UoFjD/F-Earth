# F-Earth NOTICE

F-Earth is an independent implementation released under the GNU General Public
License v3.0 or later (`GPL-3.0-or-later`). No source code, city tables, fitted
parameters, or raster assets from other Earth-map mods are copied into this
project.

## Map data

The vector profile uses Natural Earth Physical Vectors at 1:50m scale for the
primary coastline, and 1:10m scale for bank restoration and additional lakes.
Both datasets are public domain:

- 1:50m dataset page: https://www.naturalearthdata.com/downloads/50m-physical-vectors/
- 1:10m dataset page: https://www.naturalearthdata.com/downloads/10m-physical-vectors/
- Terms of use: https://www.naturalearthdata.com/about/terms-of-use/
- 1:50m land 4.1.0: https://naturalearth.s3.amazonaws.com/50m_physical/ne_50m_land.zip
- 1:50m lakes 5.0.0: https://naturalearth.s3.amazonaws.com/50m_physical/ne_50m_lakes.zip
- 1:10m land 5.1.1: https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_land.zip
- 1:10m lakes 5.0.0: https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_lakes.zip

Exact download URLs and SHA-256 digests are recorded in
`data-src/sources-50m.json` for the primary 1:50m inputs and
`data-src/sources.json` for the 1:10m bank and additional-lake inputs in the
source repository.

## Architectural credit

The following projects informed the architecture without contributing code:

- **Terra Nauvis** (`jakedotjar`): separable dyadic tent basis ideas, balanced
  expression trees, and storing world-generation parameters as saved map
  property expressions.
- **EarthMaps** (`HySpeed`): Earth map scale and standalone Earth-world
  presentation concepts.
- **Factorio World**: long-form Factorio Earth-map modding precedent.

Factorio is a trademark of Wube Software. This mod is not affiliated with or
endorsed by Wube Software.
