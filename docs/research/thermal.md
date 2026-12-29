# F-Earth 0.4.3 火山与雪线

[English](thermal.en.md) | **简体中文**

[安装说明](../../README.zh-CN.md) / [构建摘要](thermal/build.json) / [地理输入与许可](../../data-src/NOTICE-atlas.md) / [逐轮性能](thermal/benchmark.json)

在地球上，80 处火山周围会生成深色岩地和火山口。启用 Alien Biomes（AB）后可见四级热度，雪地中最热的火山地砖仍集中在火山口附近。原版地砖也可独立使用。火山只改变地貌，没有喷发事件、可抽取熔岩或外星专属资源。

| 西西里岛的埃特纳，原版地砖 | 埃特纳，AB | 冰岛的 Bárðarbunga，AB |
|---|---|---|
| ![埃特纳，原版](thermal/etna-base.png) | ![埃特纳，AB](thermal/etna.png) | ![冰岛的火山和雪地](thermal/ice.png) |

| 日本浅间山，AB | 喜马拉雅雪线，AB |
|---|---|
| ![日本浅间山](thermal/japan.png) | ![喜马拉雅](thermal/himalaya.png) |

以上为 Factorio 原始预览。450 格/度，种子 42，384 像素，敌巢和资源尺寸设为 0 便于观察。以下检查使用正常设置。

## 火山怎么选

[美国史密森尼学会全球火山计划](https://volcano.si.edu/database/webservices.cfm)的 [Volcanoes of the World 5.4.2](https://doi.org/10.5479/si.GVP.VOTW5-2026.5.4) 提供全新世火山位置、海拔和喷发年代。按[使用条款](https://volcano.si.edu/gvp_termsofuse.cfm)注明来源和 CC0 许可。[离线快照](../../data-src/volcanoes.csv)取自 2026-12-28 的 WFS 图层 `GVP-VOTW:Smithsonian_VOTW_Holocene_Volcanoes`，保留表头所列五个字段，按编号排序，空值留空。构建前验证快照摘要。玩家无需联网。

[选点程序](../../tools/atlas_volcanoes.py)从 1,206 条记录中筛出 1500 年以来有喷发记录、海拔为正且落在地图南界以北陆地上的候选。相对合并后的矢量海岸和湖岸保留 0.055° 余量，避免小岛上的中心被扰动推入水中。对余下 305 处候选，按喷发时间、海拔和球面间距选出 80 处，无地名权重或手工补点。入选仅用于游戏辨识，不能据此判断活动性。

- 半径参数为每度格数的 0.11 倍，在 5–60 格之间截断。另有两层有界噪声调整轮廓。只影响最终海拔为正、距出生地点超过 185 格的地面，不会将水域填成陆地。
- [AB 适配](../../atlas/biomes.lua)只把局部地表映射到 105–150，普通气候仍以 85 为上限。未启用 AB 时由[地貌层](../../atlas/atlas.lua)使用 `dirt-7` 和 `red-desert-2`。在 AB 中禁用所有火山色系会保留普通群系。
- [80 处中心全部通过检查](thermal/volcanoes.json)。Base 2.1.24 加 AB 0.8.1，270 格/度，种子 42，80 个窗口的中心均为火山地砖。另在六处典型火山和四处对照区逐格核验水陆。开关实验层后撒哈拉、格陵兰、南太平洋及出生地的地砖摘要不变。地貌改变可能影响原版实体落位，例如塞梅鲁窗口的资源实体从 13 个变为 10 个。矿产加成未改变。
- [兼容性复查](thermal/compat.json)覆盖 Space Age 2.1.25 加 AB 的六处火山和四处对照、禁用全部火山色系，以及原版独岛和火神星的 AB 预览。后两个预览分别与只装 AB 的对照逐字节一致。东京开局时，浅间山在 90、150 格/度下中心受出生保护覆盖，270 格/度下可见高热中心。三档样本在保护圈内均没有火山地砖。

## 雪线怎么保留

悬崖与积雪原来分别计算全部 620 条山脊。[编译器](../../tools/atlas_relief.py)在打包时按气候将它们分成两组。地表温度读取可能影响雪线的 457 段，悬崖仍读取全部 620 段。各段的强弱归属、坐标与扰动沿用原值，每段只导出一次。

在 30 格/度下，山脊降温和扰动单轴最远覆盖约 0.664°。按 0.68° 扩展线段包围盒，在盒内网格节点、盒角和网格线与盒边交点求双线性温度场的极值。AB 的冷热输入贡献在 −5.6 至 8 之间，山地最多降温 12。整片气候温度高于 21 时，最冷处仍高于积雪阈值 3。低于 −10 时，即使加到最热，地表也已经达到最低温度。只有这两种情况可跳过该段。较暖山地的非雪地颜色可能改变。

与[加入火山但尚未筛选山脊的对照包](thermal/before.json)相比，[150](thermal/snow-150.json)、[270](thermal/snow-270.json)、[450](thermal/snow-450.json) 格/度各测种子 42 和 963。14 处地理窗口共 1,376,256 格，586,720 格冰雪。逐格对比冰雪、水域和火山掩码，三项差异均为零。上述对比限于所测窗口。[另 34 个窗口](thermal/regions-ab.json)的气候、山口和资源检查均通过。

## 历史性能结果

[同轮对照](thermal/benchmark.json)沿用 [0.4.2 测量方法](performance.md)，Base 2.1.24、大西洋、伦敦、270 格/度、种子 42，八处地理窗口，正反序各三次有效读档。表内为新增区块/秒中位数，启动到建图和 512 像素预览渲染各测一次。两份 0.4.3 由包摘要区分，对照包来自提交 `266f07c`。两组测量分时进行，机器负载可能不同。

| 配置 | 全部山脊参与降温 | 筛选后发布包 | Terra Nauvis 1.3.0 |
|---|---:|---:|---:|
| 不装 AB | 617.21 | 628.31 | 602.14 |
| 启用 AB | 502.65 | 517.90 | 567.62 |

启用 AB 后，筛选使区块/秒提升 3.0%，仍落后 Terra 8.8%。筛选后发布包启动到建图 1.62 秒，Terra Nauvis 10.15 秒。仅预览渲染分别为 0.404 和 0.353 秒。未装 AB 时地表不需要山地降温，不能把该组的时间差归因于雪线优化。这些计时未测成熟基地的 UPS。

[普通配置](thermal/cost.json)和 [AB 配置](thermal/cost-ab.json)分别移除单层作诊断。火山新增地表操作数 671 和 670 个，实体和悬崖不增加。启用 AB 的伦敦对照里，山地降温从 7,694 个操作降到 5,815 个，地表程序寄存器从 641 降到 510。完整构建预算为 19,982 项。

## 按区块提前退出

[Wube 解释了原生噪声的线性求值方式](https://factorio.com/blog/post/fff-390)。对当前瓦片作 `if` 判断，两边仍需计算。Terra 的[海岸修正脚本](https://github.com/jakemismas/factorio-terra-nauvis/blob/b701cf97cd4a4ba1c851fb4c0d35bd097edf8cef/terra-nauvis/scripts/bandfix.lua)在区块生成后先看空间索引，跳过无关区块。要节省原生计算，必须把相应依赖从原生地表程序中移除。

本次用[临时模组](../../tests/m4/early_exit.lua)在混合路线和山地路线分别计时。每条路线有 648 个完成生成的区块事件，计数不含只生成一部分的外围区块。所有组都检查按区块行索引的山脊范围。原生组完整生成地表，另外两组移除地表的降温依赖，遇到候选区块时分别查询完整降温场，或只向引擎索取扰动坐标、在 Lua 中计算附近线段。下面是[正反序各一次、预热后保留两轮的耗时中位值](thermal/early-exit.json)。

| 路线 | 可跳过事件 | 原生完整生成 | 命中后查询全部山段 | 命中后仅算邻近山段 |
|---|---:|---:|---:|---:|
| 八处混合地理 | 621/648 | 3.587 秒 | 3.267 秒 | 3.253 秒 |
| 八处山地 | 36/648 | 3.926 秒 | 4.714 秒 | 3.969 秒 |

**后两列只计算降温范围，没有写回地砖。** 局部计算在混合路线节省约 9.3% 的时间，在山区多花约 1.1%。局部法与引擎查询在两个山区的降温格数各差一格，方向相反。两者都没有验证最终地砖和实体的一致性。完整应用还要处理地砖过渡、已有树木和预览差异。0.4.3 采用编译期筛选，发布包没有注册区块生成或逐帧回调。

## 复现

按[构建说明](../build.zh-CN.md)准备数据。将提交 `266f07c` 和 `e476df2` 的构建结果分别放在 `dist/before` 和 `dist/atlas`。两个 ZIP 文件名相同。`AB_DIR` 包含已安装的两个 AB 发行包。基准使用仓库根目录下的 `factorio/` 和 GNU time，需单独串行运行。

```sh
A=dist/before/f-earth_0.4.3.zip
B=dist/atlas/f-earth_0.4.3.zip
python tools/package_mod.py --data data-src/cache --out-dir dist/atlas >dist/current.json
python tests/m4/check_volcanoes.py --game factorio --zip "$B" --ab-dir "$AB_DIR" \
  --build dist/current.json --output dist/volcanoes.json
for S in 150 270 450; do
  python tests/m4/check_snow.py --game factorio --baseline "$A" --candidate "$B" \
    --ab-dir "$AB_DIR" --scale "$S" --output "dist/snow-$S.json"
done
python tests/m4/compare_maps.py --previous "$A" --zip "$B" --terra terra-nauvis_1.3.0.zip \
  --ab-dir "$AB_DIR" --output dist/thermal-benchmark.json
python tests/m4/check_early_exit.py --data data-src/cache --zip "$B" --ab-dir "$AB_DIR" \
  --output dist/early-exit.json
```
