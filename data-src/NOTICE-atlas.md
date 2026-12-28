# F-Earth Atlas

## Software

F-Earth code is available under GPL-3.0-or-later unless indicated otherwise.
This Atlas distribution combines it with code under GPL-3.0-only and is
distributed under GNU GPL version 3. See LICENSE. There is no warranty.
Previous F-Earth profiles do not use this module.

The segment distance function, segment calls and min-reduction in
`tools/terra_segments.py` come from the GPLv3 source of Terra Nauvis by
Jake Mismas, Copyright (C) 2026 Jake Mismas. Source at version 1.3.0:
https://github.com/jakemismas/factorio-terra-nauvis/blob/b701cf97cd4a4ba1c851fb4c0d35bd097edf8cef/tools/build_waterways.py
(SHA-256 d173a2321cc90dbee8685661f8601afaaf324515bc6f58f50310ad9344a44962).
F-Earth extracted these routines on 2026-12-28 for use on global geographic
coordinates with a continuous map scale. Terra Nauvis is a modified work
based on EarthMaps by HySpeed, descended from Factorio World by TheOddler.
No Terra Nauvis geographic data, art, game assets or precompiled maps are
included or used to generate Atlas. Terra Nauvis is not a runtime dependency.

## Physical vectors

Made with Natural Earth, public domain. https://www.naturalearthdata.com/about/terms-of-use/
Land and lakes at 1:50m and 1:10m, plus 1:10m rivers and lake centerlines.
The source repository records exact versions, URLs and SHA-256 digests in
data-src/sources-50m.json, data-src/sources.json and data-src/sources-waterways.json.

Factorio is a trademark of Wube Software. This mod is unaffiliated with Wube Software.
