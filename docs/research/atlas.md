# F-Earth 0.3.1 · 全球图层实测

[安装和构建](../../README.md) · [规格](../ryugi/specs/2026-12-27-f-earth-design.md) · [输入与许可](../../data-src/NOTICE-atlas.md) · [构建摘要](atlas/build.json)

默认包将河流、运河、渡口、气候、山脉和矿产直接用于 Nauvis 地球地图。游戏注册 10 项启动设置，唯一的布尔项是出生保障。地理编译全部离线完成，运行时不监听逐帧或区块生成事件。

## 来源与生成

[Terra Nauvis 的通用几何算法](../../tools/terra_segments.py)用于数值导出、距离计算和平衡归并。运河保留原始投影，天然河道与山脊使用适配全球经纬度的主轴投影。所有地理输入由 F-Earth 独立获取。

| 特征 | 数据 | 游戏中的作用 |
|---|---|---|
| 海岸与河流 | [Natural Earth](https://www.naturalearthdata.com/downloads/10m-physical-vectors/10m-rivers-lake-centerlines/) | 1:5000 万主轮廓、1:1000 万岸线参考与河湖中心线。河流和海岸共用四层坐标扰动 |
| 运河 | Natural Earth、[Eurostat SeaRoute](https://github.com/eurostat/searoute) | 苏伊士、巴拿马采用河湖中心线，基尔、科林斯采用航道线 |
| 气候 | [NOAA PSL](https://psl.noaa.gov/data/gridded/data.ncep.reanalysis.html) | 1991–2020 月常年气温、降水与原版局部噪声共同影响地表和树木 |
| 山地 | [GMT SRTM15+](https://www.generic-mapping-tools.org/remote-datasets/earth-relief.html) | 从高程和地势起伏提取 620 段山脊，沿两侧生成悬崖并留出山口 |
| 资源 | [Global Energy Monitor](https://globalenergymonitor.org/)、[USGS 铜矿记录](https://github.com/dawn-a/Global-copper-deposit-dataset/tree/b4ac3852ea0d36e25d3fbbf456ff8ee43e966318)、[Wikidata 快照](../../data-src/uranium.json) | 600 个陆上中心。近处增加矿斑，外围只提升常规矿斑强度。石料无地理加成 |

## 实机验收

**水系**　145 个不同标签，454 段折线，1,929 条天然河段，另有 39 条运河线段。原始河线支持的 218 处近接点中，简化后有 52 处超出间距限制。插回 51 个投影点后，复检全部通过。56 处河口可直达参考水域，另有 18 处通过原水域绕行。检查了所有新增拐点，并在生成后的水域瓦片上验证四邻域连通。两组地图共 [252 次检查](atlas/links.json)均通过，分别使用 450 格/度、种子 42 和 270 格/度、种子 963。

[10 个候选端点](atlas/unresolved.json)仍缺少满足约束的出路，包括长江下游一处。保留原始终点，避免凿穿岬角或误接内湖。此处统计的是候选端点，不能据此判断整条河是否断流。

**通行**　[Base](atlas/base-water.json) 在 30、270、450 格/度和两颗种子下检查了四条运河，24 个窗口都能连通两侧水域。临时探针移除运河后，陆桥恢复。按正方形腐蚀估算可贯通的边长分别至少为 2、5、8 格。尼罗河、亚马孙河、墨累河、长江四个窗口每颗种子共找到 13 条连续浅滩，沿途逐格核验人物和车辆放置条件，每个窗口都存在可放泵的岸位。另见 [Space Age](atlas/space-water.json)。该检查没有模拟驾驶、船舶转向或其他模组的船型。

**地表与矿产**　[Base](atlas/base-regions.json) 与 [Space Age](atlas/space-regions.json) 各取 32 个窗口。在 270 格/度、种子 42 下，亚马孙和撒哈拉的 128×128 窗口分别有 529 和 0 棵活树。六处山地均有悬崖，预留山口中央无悬崖。五种资源各抽三处，15 个核心窗口均有对应资源。五处外围常规矿斑的储量提升约 12% 至 30%。矿点分布只表达已知产地偏向，不提供真实储量或海上采油。

**引擎边界**　[Base 2.1.24](atlas/base-bounds.json) 和 [Space Age 2.1.25](atlas/space-bounds.json) 各检查 18 组边界、9 种预设以及同一世界读档后扩图的参数一致性。[基础版](atlas/base-world.json) · [扩展版及四个外星地表](atlas/space-world.json)

## 计算成本

原始海岸和粗场等 14,959 项、水系 1,969 项、气候 1,448 项、山脊 622 项、矿点 600 项以及额外噪声 3 项，共 19,601 项。实际引擎操作数单独记录。

[分层测试](atlas/cost.json)用临时模组逐项移除图层并读取引擎日志。完整地表程序 165,268 个操作，实体 10,783 个，悬崖 7,822 个。河流连同渡口占地表增量约 34,244 个操作。单独移除渡口只减少 35 个。河网没有进入实体或悬崖程序。各项可能复用计算，增量不能直接相加。

[完整包性能](atlas/benchmark.json)在本机 Linux x86-64、Base 2.1.24、450 格/度、种子 42 下测得。固定八处窗口，预热后六轮均实际生成 1,834 个区块。每秒区块数中位值 511.25，峰值常驻内存中位值 279.5 MiB。单独重复建图和 512 像素预览，中位耗时分别为 1.47 秒和 0.92 秒。该测量不代表长期运行的 UPS。

## 复现

从仓库根目录运行。下例中 `GAME` 指向 Factorio 安装目录。测试只使用临时配置、地图和测试模组。

```sh
python tools/package_mod.py --data data-src/cache --out-dir dist/atlas --fetch
Z=dist/atlas/f-earth_0.3.1.zip
GAME=/path/to/factorio
python -m unittest discover -s tests
luajit tests/bounds.lua
luajit tests/world.lua
python tests/m4/check_links.py --game "$GAME" --zip "$Z" --data data-src/cache --output dist/links.json
python tests/m4/check_waterways.py --game "$GAME" --zip "$Z" --seeds 42 963 --output dist/water.json
python tests/m4/check_regions.py --game "$GAME" --zip "$Z" --output dist/regions.json
python tests/m4/check_cost.py --game "$GAME" --zip "$Z" --output dist/cost.json
python tests/m2/check_bounds.py --game "$GAME" --zip "$Z" --output dist/bounds.json
python tests/m2/check_world.py --game "$GAME" --zip "$Z" --output dist/world.json
```

扩展版的边界、预设、区域和水道脚本接受 `--space-age`。性能脚本使用仓库下的本机 `factorio/` 安装，执行 `python tests/m2/bench_models.py --details "$Z"`。
