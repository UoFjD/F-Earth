# 矢量海岸 0.2.1 与规格的差距

2026-12-28，Linux x86-64，F-Earth 0.2.1。后续的[0.2.2 预览版](coast.md)单独验证了弯曲坐标和岛形恢复。对应[设计书 §9](../ryugi/specs/2026-12-27-f-earth-design.md#9-分阶段实施路线图与规格差距)。地理编译和原生生成可用，重点缺口是岸线观感、局部通路与可用空间，以及更换生成器时的存档保护。

本次使用 `e9eb35f` 的产品代码。隔离构建只保留打包所需的源码、许可、图层清单和四个陆地与湖泊 ZIP，去掉所有测试、地标、研究资料及河流数据后重新构建，得到相同的 447,689 字节安装包。SHA-256 为 `cbe77b7220f00ef57c1daa8396fdade37c6ed886937b8e27d8dafb87c72d24d8`。精细海岸 13,624 条有向边，另有 544 项资源粗场。生成的 Lua 最长行约 199 万字节，超过 120 字符软目标，引擎能加载。

## 地理表现与失真

[全球复测](vector/geometry.json)在 16384 × 8192 网格上对比 1:1000 万参考，海陆一致率 99.3062%，海岸带误分率 17.09%。打包日志中的 99.4854% 使用 4096 宽和 1:5000 万底图，不能混用。

- [八个实机窗口](vector/tiles.json)的 16 项方向连通关系与参考相符。库克海峡与芬兰西南群岛沿用混合模型的留出窗口，合计误分 4.55%。这两处已被多轮查看，后续调参需另留未使用的区域。
- 小安的列斯窗口整体误分只有 1.50%，但用 32 × 32 格方形模板腐蚀后，最大连续可放置中心数从 932 降至 176。中心可以重叠，这个指标只衡量陆地形状，不能直接换算成可建工厂数。还缺有效泵岸、取水距离及独立地标的系统验收。
- **长直边和折角仍明显。** 当前用简化多边形的内外符号直接定海陆，没有恢复曲率，也没有渐变浅水架。[命令行预览](vector/preview.png)只证明图像可生成。几何平滑、长边弯曲与贴岸小尺度细节应分开比较。

### 八处疑似断水的复核

按 [blocked_water](../../tests/m2/check_models.py) 的 32 像素外扩窗口，在参考与模型共同为水的两侧分别选距岸较远的像素中心。冻结[窗口和端点](../../tests/m2/check_alerts.py)后，在相同地理范围内直接栅格化两个精度的原始矢量，用实机碰撞层判水，裁掉区块补齐区，再检查两个端点能否通过上下左右的水格连通。未使用地名做生成输入。

[逐窗结果](vector/alerts.json)覆盖 270 格/度种子 42、97 和 450 格/度种子 97。每组 4 个窗口均连通，3 个窗口在高精度参考和游戏里均断开，只有 P3 在参考中连通而游戏中断开。前两个窗口共享端点，不代表两条独立海峡。270 格/度的两次水陆掩码完全一致。

P3 位于格陵兰东北岸地理学会岛两侧，北为 [Sofia Sund](https://eng.gst.dk/media/9092/greenland-pilot-sailing_directions-for-east-greenland_1st-edition_updated-to-skr-32-2019.pdf#page=149)，南为 [Vega Sund](https://eng.gst.dk/media/9092/greenland-pilot-sailing_directions-for-east-greenland_1st-edition_updated-to-skr-32-2019.pdf#page=143)。单个窗口涉及两片独立缺失水域，其中任何一片按参考恢复都能接通两个端点。原始 1:5000 万底图也已断开。默认 450 格/度时，在西经 23.75° 的北水道截面，参考有连续 22 格水在游戏里成为陆地，中心约 `(-76986, -52167)`。保留为回归证据，接受这一局部损失，不按坐标修图。

## 核心功能与兼容范围

| 实测项目 | Base 2.1.24 build 87808 | Space Age 2.1.25 build 88022 |
|---|---:|---:|
| [独立安装](vector/clean.json)，创世首次 / 后五次中位数 | 1.90 / 1.42 秒 | 1.71 / 1.71 秒 |
| [四种裁切与两种边界](vector/boundaries.csv) | 18 组，3,600 点 | 18 组，3,600 点 |
| 地图预设 | [6 接管、3 豁免](vector/world-base.json) | [6 接管、3 豁免](vector/world-space.json) |
| 旧存档远方样本 | 216 个新区块一致 | 216 个新区块一致 |

两种安装均只启用产品及相应原版组件，在隔离目录下用种子 42 运行 `--create` 六次，记录进程总耗时，再生成 512 × 512 命令行预览。功能探针单独运行。边界每组检查四边四角附近的 96 个框内和 104 个框外瓦片，检查所在区块中框外实体的中心（鱼除外）。未发现异常。包括对称 5500、非对称钳制、两极 ±85° 请求 30 和裁切线与原点重合的情况。

两个引擎版本均确认 Island、Lakes 和 Ribbon World 保留原海拔与原起始矿掩码。Space Age 的`vulcanus`、`fulgora`、`gleba`、`aquilo` 四个地表能够创建和生成区块，未继承地球尺度及海拔入口。第三方模组与星际流程尚无兼容承诺。

同一默认存档预先保留三个远方区块。先用原设置读档，再切到伦敦、1200、大西洋与深水边界读档。探针确认新设置生效且存档未改写，比较全部固化参数、12 处新旧区块交界、逐格瓦片名及 4,308 个资源实体的位置、类型与数量。两组分别完全一致。跨版本、跨模型与部分参数丢失的情况不在此保证内。

## 复现

按 [README](../../README.md) 准备数据、环境和矢量包。实机探针只写各自的临时配置与存档。把 `SA` 设为安装了 Space Age 的游戏目录。

```bash
Z=dist/vector/f-earth_0.2.1.zip
python -B tests/m2/check_vector.py --data data-src/cache
python -B tests/m2/check_alerts.py --game factorio --zip "$Z" --data data-src/cache --output dist/vector/alerts.json
for test in bounds world; do
  python -B "tests/m2/check_$test.py" --game factorio --zip "$Z" --output "dist/vector/$test-base.json"
  python -B "tests/m2/check_$test.py" --game "$SA" --space-age --zip "$Z" --output "dist/vector/$test-space.json"
done
```

运行 `check_alerts.py` 会记录差异，传回成功只表示采样完成。边界和存档测试会拒绝缺失证据、版本不符或验证失败的结果。
