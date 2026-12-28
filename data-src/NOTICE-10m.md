# F-Earth NOTICE

F-Earth is an independent implementation released under the GNU General Public
License v3.0 or later (`GPL-3.0-or-later`). No source code, city tables, fitted
parameters, or raster assets from other Earth-map mods are copied into this
project.

## Map data

The reference land and lake geometry comes from Natural Earth Physical Vectors
at 1:10m scale, which is public domain:

- Dataset page: https://www.naturalearthdata.com/downloads/10m-physical-vectors/
- Terms of use: https://www.naturalearthdata.com/about/terms-of-use/
- Land 5.1.1: https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_land.zip
- Lakes 5.0.0: https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_lakes.zip

Exact download URLs and SHA-256 digests are recorded in
`data-src/sources.json` in the source repository.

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
