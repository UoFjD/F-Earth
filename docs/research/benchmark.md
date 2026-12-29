# F-Earth map generation / 地图生成实测

[English guide](../../README.md) | [中文指南](../../README.zh-CN.md) | [Probe / 探针](../../tests/m2/benchmark.lua)

## 0.5.5 and 0.5.0 at the same scale / 同尺度对照

[Run times and package hashes / 计时与安装包校验值](release-0.5.5/benchmark.json)

| Setup / 配置 | Ready / 就绪 (s) | Create / 建图全过程 (s) | Preview / 预览 (s) | Chunks/s / 区块每秒 | Requested only / 仅请求区块每秒 |
|---|---:|---:|---:|---:|---:|
| 0.5.0 | 0.520 | 1.370 | 0.164 | 833.16 | 291.83 |
| 0.5.5 | 0.520 | 1.367 | 0.169 | 810.87 | 284.02 |
| 0.5.0 + AB | 0.756 | 1.620 | 0.218 | 773.76 | 268.99 |
| 0.5.5 + AB | 0.770 | 1.672 | 0.215 | 772.01 | 268.38 |

Both packages ran on Linux with headless Factorio 2.1.24 and an i9-13900H. The probe set London, Atlantic, seed 42 and 128 tiles per degree through map settings. This bypasses the older menu's scale list. AB used Alien Biomes 0.8.1 and Graphics 0.8.0. The table gives medians from three launches, three 512 × 512 previews and six expansion runs. The first rate includes partial neighbours. The second counts the 648 requested chunks. The comparison covers all changes between the two versions.

两版在同一台 i9-13900H 主机上运行，使用 Linux、Factorio 2.1.24 无头版、大西洋中心、伦敦和种子 42。0.5.0 菜单没有 128 档，测试用建图参数将两版都设为每度 128 格，并核对了引擎生效值。AB 使用 Alien Biomes 0.8.1 和 Graphics 0.8.0。启动、建图及 512 × 512 预览各取三次中位数，扩图取六次中位数。第一列速率计入外围部分生成区块，第二列只算请求的 648 个区块。结果包含两版之间的全部改动。

The following command runs one launch and preview per setup and both expansion orders. Repeat the launch and preview twice more to match the table. 以下命令对每组启动、建图及预览各测一次，扩图按正反顺序测量。复现表中中位数时，启动、建图和预览另测两次。

```sh
python tests/m4/compare_maps.py --zip dist/release-0.5.5/f-earth_0.5.5.zip --previous dist/release-0.5.0/f-earth_0.5.0.zip --ab-dir "$AB_DIR" --output dist/benchmark.json
```

## 0.5.0

[Raw timings / 原始记录](release-0.5.0/benchmark.json)

| Setup / 配置 | Ready / 就绪 (s) | Create / 建图全过程 (s) | Preview / 预览 (s) | Chunks/s / 区块每秒 | Range / 六轮范围 |
|---|---:|---:|---:|---:|---:|
| F-Earth | 0.524 | 1.370 | 0.178 | 810.24 | 777.73–833.41 |
| F-Earth + AB | 0.819 | 1.671 | 0.218 | 774.02 | 756.33–792.90 |

Headless Base 2.1.24, Linux, i9-13900H, Atlantic, London, 270 tiles per degree, seed 42. AB uses Alien Biomes 0.8.1 and Graphics 0.8.0. One creation and one 512 × 512 preview per setup, with the probe present. Expansion runs used the same eight requests as the previous release, three timed reloads after one warm-up in each order. Median rates count the engine's additional chunks, including partial neighbors. Counting only the 648 requested chunks gives 283.65 and 270.68 chunks/s.

Linux，i9-13900H，Base 2.1.24 无头版，大西洋中心、伦敦、270 格/度、种子 42。AB 为 Alien Biomes 0.8.1 与 Graphics 0.8.0。每组带探针建图一次、渲染 512 × 512 预览一次。沿用八地路线，正反顺序各预热一次、计时三次，取六轮中位数。表内计入引擎额外生成的外围区块。只算明确请求的 648 个区块，两组分别为 283.65 和 270.68 区块/秒。

```sh
python tests/m4/compare_maps.py --zip dist/atlas/f-earth_0.5.0.zip --ab-dir "$AB_DIR" --output dist/benchmark.json
```

Use the game in `factorio/`, GNU time and the directory containing the two Alien Biomes archives. To include another package in the comparison, add `--previous` or `--terra`.

将无头版放在 `factorio/`，安装 GNU time，令 `AB_DIR` 指向两个 AB 文件所在目录。如需同轮比较旧版或 Terra，分别追加 `--previous` 或 `--terra`。

## 0.4.9

[Raw timings / 原始记录](release-0.4.9.json)

The six-way comparison used **0.4.9**. Its launch and preview runs omitted the probe, and each configuration used three timed reloads.

下表为 **0.4.9** 的六组实测。0.5.0 随后修改了矿点筛选和石料储量，本表保留原版本和原始条件。

| Setup / 配置 | Ready / 就绪 (s) | Create / 建图全过程 (s) | Preview / 预览 (s) | Chunks/s / 区块每秒 |
|---|---:|---:|---:|---:|
| Base | 0.257 | 0.915 | 0.030 | 866.9 |
| Terra Nauvis 1.3.0 | 9.472 | 10.695 | 0.315 | 590.1 |
| F-Earth 0.4.9 | 0.558 | 1.368 | 0.159 | 827.8 |
| Base + AB | 0.480 | 1.217 | 0.109 | 759.6 |
| Terra Nauvis 1.3.0 + AB | 10.008 | 11.396 | 0.363 | 543.9 |
| F-Earth 0.4.9 + AB | 0.802 | 1.721 | 0.210 | 760.4 |

## Method

Headless Factorio Base 2.1.24, Linux x86-64, Intel Core i9-13900H, seed 42. AB means Alien Biomes 0.8.1 plus Graphics 0.8.0. Both Earth mods used London, Atlantic and 270 tiles per degree. Terra used scale 6 and exact coastlines. Base used default terrain at the same physical chunk coordinates as F-Earth.

Ready is the engine's initialization time. Create includes that time, starting chunks, saving and exit. Each configuration used one fresh process for creation and a separate 512 × 512 preview. OS file caches were retained. The preview column measures rendering only.

For throughput, reload a separate save for 20 ticks per run. Discard one warm-up and take the median of three runs between `GEO_START` and `GEO_BATCH 8`. The eight requests cover 648 core chunks. The rate includes partly generated neighbors reported by the engine. The Base-only run reversed the probe's Alien Biomes presence check. Results apply to this workload and hardware. They exclude graphical asset loading and factory simulation.

## 复现条件

Linux x86-64，i9-13900H，Factorio Base 2.1.24 无头版，种子 42。AB 指 Alien Biomes 0.8.1 和 Graphics 0.8.0。两款地球模组都用大西洋中心、伦敦、270 格/度。Terra 选第 6 档和精确海岸，原版在与 F-Earth 相同的区块坐标生成默认地形。

就绪时间取自引擎日志。建图全过程包含就绪、出生区生成、写档和退出。每组分别启动一次进程建图、一次渲染 512 × 512 预览，保留系统文件缓存。预览列只计渲染时间。

扩图另用一份存档，每次读档运行 20 刻。预热一次，再取三轮中位数。计时从 `GEO_START` 到 `GEO_BATCH 8`，八批共请求 648 个核心区块，速率计入引擎报告的外围部分生成区块。纯原版组反转了探针对 AB 是否已启用的检查。数据只反映本机生成地图的开销，不含图形客户端加载贴图或工厂运行的开销。
