# F-Earth 海岸计算实验

**建议保留原生矢量海岸，优先合并同一纬度上能相消的交点判断。** 本页对照当时的默认版 0.4.3 与试验版 0.4.4。两者共用 14,407 条非水平边、四层坐标扰动、资源粗场和所有其他图层。解压后除了版本信息，只改动了 `earth.lua` 的 `vector_winding`。没有添加游戏设置、逐帧回调或区块生成回调。[构建摘要](shore-study/build.json)

## 扩图与预览

[同轮数据](shore-study/benchmark.json)取自 i9-13900H、Base 2.1.24、种子 42、大西洋、伦敦、270 格/度。对照包为 Terra Nauvis 1.3.0，精细海岸开启，AB 指 Alien Biomes 0.8.1 与 Graphics 0.8.0。每次扩图按相同地理坐标请求八批 9 × 9 区块。分子采用引擎报告的新增区块数，包含外围部分生成区块。正反顺序各丢弃一次预热、保留三轮，列出六轮中位数。每组另测一次启动至完成建图和一次 512 像素预览。峰值内存为两次读档进程的峰值中位数。

| 组合 | 扩图，区块/秒 | 预览渲染，秒 | 启动至建图，秒 | 峰值内存，MiB | 地表操作数 |
|---|---:|---:|---:|---:|---:|
| 0.4.3 | 622.50 | 0.349 | 1.320 | 264.61 | 148,320 |
| 0.4.4 | **667.03** | 0.319 | 1.268 | 271.47 | 135,162 |
| Terra | 602.24 | **0.277** | 9.699 | 657.59 | 82,767 |
| 0.4.3 加 AB | 522.86 | 0.388 | 1.620 | 464.69 | 156,930 |
| 0.4.4 加 AB | **606.06** | 0.376 | 1.569 | 475.73 | 143,773 |
| Terra 加 AB | 566.85 | **0.352** | 10.197 | 829.12 | 88,856 |

0.4.4 两组扩图分别较 0.4.3 提高 7.2% 和 15.9%，较 Terra 提高 10.8% 和 6.9%。预览仍以 Terra 更快。0.4.4 读档峰值比 0.4.3 多约 7 和 11 MiB。不同模组的地形、实体和生成脚本均有差别，跨模组数据只表示这条路线的端到端速度，不能据此推算所有机器、种子和路线的帧时间。

## 省在哪里

1. [原有编译器](../../tools/fast_winding.py)将纬度单调的边合并成 9,401 组。设 `H(y) = [v ≥ y]`，`A = [u < a(v)]`。某一组向上的边提供 `(H(起点) − H(终点)) × A`，反向边取负号。
2. [试验编译器](../../tools/vertex_winding.py)按端点纬度配对正负项。令另一交点为 `B = [u < b(v)]`。若纬度线以下恒有 `a ≤ b`，线上及以上恒有 `a ≥ b`，就能把 `H(y) × (A − B)` 写成 `A × (1 − B)`。次序相反则交换两项并取负。相同纬度本身不保证可以省略判断。
3. 编译时对两侧的单精度区间分别求界，考虑分离乘加、融合乘加和嵌套的最小值、最大值。仅允许在原起点转成单精度后的经纬各 ±2⁻¹⁶ 度内放宽次序。任一方向无法验证或用完划分次数，都保留原判断。9,325 对中有 5,874 对省去纬度判断，3,451 对保留，另有 152 个未配对端点。不同纬带分别处理，仍可在建图时排除整个地图不可达的纬带。
4. 生成的绕数字符串从 761,154 增至 983,869 字节。相同子表达式可由引擎复用，编译结果更小。450 格/度加 AB，去掉精细海岸后重新编译，地表的操作数差值由 [107,410](thermal/cost-ab.json) 降到 [94,253](shore-study/cost.json)，下降 12.2%。两次移除都不改变实体和悬崖程序的操作数。组合预算仍为 19,982 项，按地理输入计数，与编译后的操作数分开记录。

## 改动了哪些格子

- [严格浮点对照](shore-study/winding.json)未通过逐点等价。绕开坐标扰动，在 129,663 个边段内部探针上无差异。另在 14,420 个顶点及其紧邻的单精度数上取 129,780 个探针，其中 2,950 个绕数改变，2,133 个跨过水陆阈值。差异点到最近原始矢量顶点的最大单轴偏移为 0.00002136°，包含原坐标转成单精度时的取整。这里刻意集中采样在最敏感的边界，不能将比例当作整张地图的错误率。
- [四档常规抽样](shore-study/fields.json)在 48,448 个位置比较精细海岸、海拔、资源粗场，三项完全一致。[实际地砖](shore-study/shores.json)覆盖明石海峡、加拿大西岸、达尔马提亚沿岸、格陵兰、巴斯海峡、印度尼西亚、库克海峡与加勒比海。270 格/度种子 42、450 格/度加 AB 种子 963，各八个 512 × 320 窗口。总计 2,621,440 格，水陆差异为零，横向和纵向水路连通性、岛屿数均相同。
- [主动搜索敏感格](shore-study/grid.json)使用太平洋、塔斯马尼亚、种子 42。按四层扰动的最大幅度在各顶点周围枚举整数格，用引擎算出扰动后的经纬度，再用两份独立 ZIP 比较落入误差范围的点。30、270、450 档分别找到 0、1、2 格，均无变化。5500 档有效尺度为 5419.609375，共找到 499 格，其中一格精细海岸和海拔符号变化，资源粗场不变。在[变号位置的 128 × 128 实机窗口](shore-study/corner.json)中，坐标 `(-151025, -373608)` 的一格由水变陆，紧邻既有海岸，岛屿数和横纵水路连通性均不变。此结果只适用于这组地图参数。
- [Space Age 2.1.25 加 AB](shore-study/water.json)在 30、270、450 格/度检查苏伊士、巴拿马、基尔、科林斯四条运河，12 次均连通。尼罗河、亚马孙河、墨累河、长江四处渡口均通过通行及取水检查。

## 能否按区块提前退出

可以在脚本里提前退出，但需先从原生程序里移除对应成本。[Wube 对噪声求值的说明](https://factorio.com/blog/post/fff-390)和 [Terra 的 bandfix.lua](https://github.com/jakemismas/factorio-terra-nauvis/blob/b701cf97cd4a4ba1c851fb4c0d35bd097edf8cef/terra-nauvis/scripts/bandfix.lua)分别展示了原生求值和按区块筛选的做法。以下两种修边实验均采用 F-Earth 独立取得的全球几何。它们测试同类思路，不代表 Terra 自身的修边误差。

[离线程序](../../tests/m4/coast_delta.py)比较完整海岸和两种简化海岸，按增陆或增水把差异面写入 0.25° 网格。两种简化均保留 966 个多边形。普通方案使用 0.35° 保拓扑简化，余 8,437 条非水平边。单向方案只削去海岸凹角，保护邻岛、内湖和日界线，并验证粗陆地完全覆盖原始陆地，余 11,094 条边。

[临时脚本](../../tests/m4/coast_trial.lua)只接管固定路线的区块事件。它先查含扰动余量的包围盒，再向引擎索取候选瓦片的扰动后坐标。普通方案补陆前还要检查河道，采用区块中现有干地作为地表样本。单向方案只需挖回水面。两者均用 [LuaSurface.set_tiles](https://lua-api.factorio.com/latest/classes/LuaSurface.html#set_tiles) 写回并处理地砖过渡、移除碰撞实体。没有尝试重新生成遗漏的资源和树木。两者都没有把写回后的海岸同步到建图预览。

[独立实测](shore-study/hybrid.json)使用 Base 加 AB、种子 42、大西洋、伦敦、270 格/度。混合路线沿用上表八处，海岸路线改用八处海岸。正反顺序各两轮，计入首轮。每条路线有 648 个完成生成的区块事件。每次读档另记外围区块，吞吐计算与上表相同。另行读档，在每处中心 288 × 288 格记录最终地砖和实体，不计入计时。应在本表内部比较速度。

| 方案 | 混合路线，区块/秒 | 海岸路线，区块/秒 | 两条路线水陆不同的格数 | 通路或岛屿数有变化的窗口 |
|---|---:|---:|---:|---:|
| 0.4.3 完整原生海岸 | 545.67 | 522.19 | 基准 | 基准 |
| 0.4.4 端点配对 | **610.24** | **607.24** | 0 | 0 |
| 普通简化后补陆和挖水 | 444.50 | 458.52 | 5,551 | 3 |
| 单向简化后挖水 | 601.19 | 596.98 | 1,854 | 0 |

- 普通方案只在 289 和 317 个区块中查询坐标，但需补回 44,431 和 32,503 格陆地。即使补陆，仍有 2,702 条基准矿物实体记录缺失。原生生成时已经按海面跳过这些区域。
- 单向方案只在 163 和 146 个区块中查询，因而能跳过约四分之三的事件。修边把水陆差异从 55,601 格降到 1,854 格。速度与端点配对接近，但仍有 2,481 条实体记录仅出现在基准，2,629 条仅出现在修边方案，其中 27 条为资源。
- 在 16 个窗口、1,327,104 格中，端点配对方案的地砖名称及所查实体记录均与基准一致。记录按类型、名称、位置、资源量作集合比较，覆盖树木、资源、悬崖、虫巢和简单实体。位置或数量改变会同时计入一条缺失和一条新增。只对这组窗口作结论。

综合吞吐、预览与实体一致性，保留原生端点配对试验。暂不把区块事件修边带入玩家地图。进一步优化优先考虑能被编译器复用的交点计算，同时记录寄存器与预览成本。

## 复现

安装 [Python 依赖](../../tools/requirements.txt)。按 [README](../../README.md) 准备数据，在仓库根目录放置 Base 2.1.24 无头版目录 `factorio` 和 Terra 发布 ZIP。令 `AB_DIR` 指向两个 AB ZIP 的目录，`SA` 指向 Space Age 2.1.25 安装根目录。基准脚本只在临时目录中建图。以下命令使用本次实验的源码提交 `777688d`。后续的启动实验见 [0.4.6](startup.md)。

```sh
D=dist/atlas-vertices
A=dist/atlas/f-earth_0.4.3.zip
B=$D/f-earth_0.4.4.zip
python tools/package_mod.py --data data-src/cache --out-dir dist/atlas
python tools/package_mod.py --profile atlas-vertices --data data-src/cache --out-dir "$D"
python tests/m4/compare_maps.py --previous "$A" --zip "$B" --terra terra-nauvis_1.3.0.zip \
  --ab-dir "$AB_DIR" --runs 3 --output "$D/benchmark.json"
python tests/m4/coast_trial.py --baseline "$A" --candidate "$B" --data data-src/cache \
  --ab-dir "$AB_DIR" --runs 2 --output "$D/hybrid.json"
python tests/m4/check_cost.py --game factorio --zip "$B" --ab-dir "$AB_DIR" --output "$D/cost.json"
python tests/m2/check_equivalence.py --game factorio --baseline "$A" --candidate "$B" \
  --output "$D/fields.json"
python tests/m4/check_shores.py --game factorio --baseline "$A" --candidate "$B" \
  --ab-dir "$AB_DIR" --output "$D/shores.json"
python tests/m2/check_vertex_tiles.py --game factorio --baseline "$A" --candidate "$B" \
  --data data-src/cache --output "$D/grid.json"
python tests/m4/check_shores.py --game factorio --baseline "$A" --candidate "$B" \
  --vertices "$D/grid.json" --output "$D/corner.json"
python tests/m4/check_waterways.py --game "$SA" --space-age --ab-dir "$AB_DIR" \
  --zip "$B" --output "$D/water.json"
```

严格对照单独运行。下列命令为不等价的包写出报告并返回非零退出码。上面的试验包会触发这一结果，未修改判据放行。

```sh
python tests/m2/check_winding.py --game factorio --baseline "$A" --candidate "$B" \
  --data data-src/cache --output "$D/winding.json"
```
