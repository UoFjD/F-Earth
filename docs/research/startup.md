# F-Earth 0.4.6 启动和分区矢量海岸

**此页记录 0.4.6 的启动实验。** 新版见 [0.4.8 近岸水色](shelf.md)。0.4.6 保留 [0.4.5 的分区矢量海岸](cells.md)。在本机启动并创建一张地图，无 Alien Biomes 时节省 2.33 秒，启用 Alien Biomes 时节省 2.38 秒。没有新增外部缓存或地图设置。

## 启动时间

[独立进程记录](startup/launch.json)使用 Linux、i9-13900H、Factorio Base 2.1.24 无头模式。AB 组同时加载 Alien Biomes 0.8.1 和 Graphics 0.8.0。固定大西洋、伦敦、270 格/度和种子 42。四组交替正反序，每次使用独立的游戏进程、写入目录和新存档。每组四次，表内为中位数，单位为秒。

| 阶段 | 0.4.5 | 0.4.6 | 0.4.5 加 AB | 0.4.6 加 AB |
|---|---:|---:|---:|---:|
| 处理原型的时间段 | 2.746 | 0.359 | 2.815 | 0.452 |
| 启动到引擎就绪 | 2.912 | **0.536** | 3.118 | **0.760** |
| 就绪后编译地图生成设置 | 0.072 | 0.070 | 0.083 | 0.077 |
| 进程启动到建图并退出 | 3.747 | **1.418** | 4.023 | **1.644** |

原型时段取引擎日志中核心校验和到原型列表校验和的间隔，包含在引擎就绪时间里。最后一行是外部计时，包含前面各阶段、生成出生区域、写盘和退出。独立进程模拟重新启动游戏，保留操作系统文件缓存，不含图形客户端的贴图及音频加载。

## 为什么快了

0.4.5 把每列取值表放在同一个海岸表达式的局部作用域里，最长的两列各有约 17 万个字符。临时保留 17 次查询、把表内容换成常数后，就绪时间从 2.79 秒降到 0.34 秒。把完整表移到同一作用域里的局部变量，就绪仍需 2.81 秒。独立命名原型只需 0.53 秒。这几次单次试验用于定位成本，正式比较见上表。

[编译器](../../tools/cell_winding.py)为每列生成独立的命名噪声表达式。[导出器](../../tools/emit_earth.py)只给它提供候选点索引键 `ck = x + 360*y`。原来的 `spot_noise` 按列名引用相同的取值表。图层仍由引擎原生计算，没有把查询推迟到脚本事件。

[构建记录](startup/build.json)中 14,407 条非水平原始边、79,330 个整数编码和 820 条直接求交的局部边均未改变。17 个名字引用现有数据，仍执行 17 次原生查询，按输入及调用计数合计 19,999 项。

## 扩图与地图输出

[八地扩图](startup/benchmark.json)沿用[上轮路线](cells.md)。交错正反序各去掉一次预热，每组取六轮中位数。下表沿用引擎新增区块口径，包括外围部分生成的区块。若只计每轮明确请求并完成的 648 个区块，0.4.6 两组分别为 285 和 264 区块/秒。这些速率不能换算为基地 UPS。

| 配置 | 0.4.5 区块/秒 | 0.4.6 区块/秒 | 变化 | 两版地表操作数 |
|---|---:|---:|---:|---:|
| 无 AB | 806.71 | 813.27 | +0.8% | 47,061 |
| 加 AB | 759.27 | 754.18 | −0.7% | 55,674 |

两版地表、实体和悬崖的编译统计分别相同。扩图差异小于单轮波动，未观察到稳定的提速或减速。收益主要来自加载过程。

- 解压后仅 `info.json` 和 `prototypes/generated/earth.lua` 有变化。把各列的定义代回查询点，能恢复 0.4.5 原有的表达式。
- [全图读回](startup/words.json)覆盖 64,800 个分区，每个分区 17 列。包含空槽在内的 1,101,600 个数值全部与离线索引一致。
- [实机地砖](startup/shores.json)在 270 格/度无 AB、450 格/度加 AB 各查八个海岸窗口。2,621,440 格的水陆分类均与 0.4.5 一致。
- [Space Age 2.1.25 加 AB](startup/water.json) 在 30、270、450 格/度的四条运河均连通。450 格/度下，尼罗河、亚马孙河、墨累河与长江四处渡口的步行、车辆和水泵检查均通过。

## 复现

在提交 `a7baea5` 下按 [README](../../README.md) 准备 Python 环境、地理数据和仓库内的 `factorio` 目录。计时使用 GNU time。令 `AB_DIR` 指向 AB 与图形依赖包所在目录，`SA` 指向 Space Age 2.1.25 根目录。计时命令依次运行。

```sh
D=dist/atlas
A=dist/atlas-cells/f-earth_0.4.5.zip
B=$D/f-earth_0.4.6.zip
python tools/package_mod.py --data data-src/cache --out-dir dist/atlas-cells --profile atlas-cells
python tools/package_mod.py --data data-src/cache --out-dir "$D"
python tests/m4/check_startup.py --previous "$A" --zip "$B" --ab-dir "$AB_DIR" --output "$D/launch.json"
python tests/m4/compare_maps.py --previous "$A" --zip "$B" --ab-dir "$AB_DIR" --output "$D/benchmark.json"
python tests/m4/check_cell_index.py --game factorio --zip "$B" --data data-src/cache --output "$D/words.json"
python tests/m4/check_shores.py --game factorio --baseline "$A" --candidate "$B" --ab-dir "$AB_DIR" --output "$D/shores.json"
python tests/m4/check_waterways.py --game "$SA" --space-age --zip "$B" --ab-dir "$AB_DIR" --output "$D/water.json"
```
