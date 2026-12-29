# Mod Portal materials for 0.5.4

These files are for the [F-Earth listing](https://mods.factorio.com/mod/f-earth). Nothing in this directory publishes or uploads a mod.

| Portal field | Value |
|---|---|
| Name / title | `f-earth` / F-Earth |
| Category | Scenarios (`scenarios`) |
| Tag | Environment (`environment`) |
| License | GNU GPLv3 (`default_gnugplv3`), matching `GPL-3.0-only` |
| Homepage and source URL | [UoFjD/F-Earth](https://github.com/UoFjD/F-Earth) |
| Summary | Use the description in [atlas/info.json](../../atlas/info.json). The ZIP includes English and Simplified Chinese translations. |
| Description / FAQ | [English description](description.md), [English FAQ](faq.md), [中文常见问题](faq.zh-CN.md) |
| Release | Verify the matching ZIP, source archive and checksums on [GitHub Releases](https://github.com/UoFjD/F-Earth/releases) before uploading. |

Set the license on the Portal. It is separate from [Factorio's mod metadata](https://lua-api.factorio.com/latest/auxiliary/mod-structure.html). The [Portal fields](https://wiki.factorio.com/Mod_details_API) use the identifiers above. Upload only the unmodified mod ZIP as a playable release. Keep the source link in the description.

The Portal reads [the changelog](https://lua-api.factorio.com/latest/auxiliary/changelog-format.html) from the ZIP. For automated releases, the [upload API](https://wiki.factorio.com/Mod_upload_API) needs `ModPortal: Upload Mods`. Updating the listing or FAQ through the [details API](https://wiki.factorio.com/Mod_details_API) also needs `ModPortal: Edit Mods`.

## Gallery

The gallery shows Factorio terrain from 0.5.0. Use the first image as the cover. The old menu shows scales that have since changed, so leave it out of the listing.

| Image | View | Terrain | Scale (tiles/degree) |
|---|---|---|---:|
| [01](images/01-world-alien-biomes.png) | Atlantic world | Alien Biomes | 30 |
| [02](images/02-world-base.png) | Same map | Base | 30 |
| [03](images/03-japan.png) | Japan | Alien Biomes | 90 |
| [04](images/04-alps.png) | Alps | Alien Biomes | 150 |
| [05](images/05-nile-suez.png) | Nile delta and Suez Canal | Alien Biomes | 150 |
| [06](images/06-tasmania.png) | Tasmania and Bass Strait | Alien Biomes | 150 |

The terrain previews use Base 2.1.24, seed 42, Atlantic and London. Resource and enemy base sizes were set to zero to show the terrain. The two world views omit the unused margins of the square preview.

Alien Biomes 0.8.1 and Alien Biomes Graphics 0.8.0 by Earendel are optional. Factorio artwork belongs to Wube Software. See the [distribution review](data-review.md).

## After publication

Collect feedback on selected scales, the first trip across water, spawn protection and mod compatibility through [Issues](https://github.com/UoFjD/F-Earth/issues). Ask for the seed, starting location, layout, requested and actual scales, mod list and exchange string where available.
