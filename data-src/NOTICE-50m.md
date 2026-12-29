# F-Earth vector and coast research builds

This notice covers the historical vector and coast profiles only. Their original
GNU General Public License grant, version 3 or later (`GPL-3.0-or-later`),
remains in effect. The current Atlas distribution has a separate notice.

## Map data

The vector profile uses Natural Earth Physical Vectors at 1:50m scale for the
primary coastline, and 1:10m scale for bank restoration and additional lakes.
Both datasets are in the public domain.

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

## Credits

Terra Nauvis by Jake Mismas informed the early work on tent functions,
expression trees and saved map parameters. EarthMaps by HySpeed and
Factorio World by TheOddler inspired the world scale and map layout.

Factorio is a trademark of Wube Software. F-Earth is unaffiliated with Wube Software.
