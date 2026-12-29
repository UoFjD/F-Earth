# F-Earth 0.5.0 verification / 发布核验

[Build summary / 构建摘要](build.json) | [Loaded mods / 实际加载组合](configurations.json) | [Performance / 性能](../benchmark.md) | [Resources / 资源](../resources.md)

The release ZIP has SHA-256 `8e10f9612d3239b3acca140c31c440963bf4c16ddb4160ce04b590d236faa075`. Run [the release check](../../build.md) against the corresponding checkout.

| Evidence / 记录 | Scope / 范围 |
|---|---|
| [Map creation](configurations.json) | Base 2.1.24 and Space Age 2.1.25 with and without Alien Biomes 0.8.1 and Graphics 0.8.0. A fifth test enabled only Base 2.1.25, Elevated Rails and F-Earth. |
| [Index](index-2124.json) | Base 2.1.24 matched all 1,101,600 words. |
| [Resource windows](regions-ab.json) | Space Age 2.1.25 with AB. All 15 sampled sites had the expected resource. Size and frequency set to zero were tested separately in 34 windows. |
| [Benchmark](benchmark.json) | Release ZIP, Base 2.1.24, six measured reloads per configuration. |
| [Candidate index](candidate-index-2125.json) and [Base windows](candidate-regions.json) | Same Lua, before the release version changed. The candidate's Space Age 2.1.25 index matched all words. |
| [Bass Strait](bass.json) | Earlier terrain measurement with the same shoreline. At each scale, the line runs due north near 146.35° E. It is one route, with no search for a minimum. [Probe](../../../tests/m4/check_bass.py) |

The resource census used an internal candidate with ZIP digest `2340b8ae54e7fb4dfe4f6f1e44fc2bede62b5eb2bc388fb57ac6838fdef9e646`. The updated notices gave the next ZIP digest `16ebd003dd5254ed98c50c10d45f0545c83053c675cc95011f4bb215301c1772`. Both candidates used the working version 0.4.10. Neither was published. Their 17 Lua files match the 0.5.0 ZIP byte for byte. The SHA-256 of the concatenated Lua bytes in sorted relative path order is `a7e01fc7c74681bc2c72b6bdf8537fabf716d38723d59439ad52102c9c687b39`. Compared with 0.4.9, the only Lua changes are the resource hook and generated site expressions.

正式包在五种组合下完成建图，包括单独启用高架铁路。Base 2.1.24 的索引逐项相同，Space Age 加 AB 的资源与关闭滑杆探针也已通过。候选包的内部版本为 0.4.10，未对外发布。资源普查、另一次基础版区域检查和 Space Age 索引检查保留了原始版本号。两份候选包的 17 个 Lua 文件均与正式包逐字节一致。巴斯海峡记录取自资源调整前的相同海岸。表中分开标明各次实测的对象，未把候选包的记录改成发行包数据。
