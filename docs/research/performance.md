# F-Earth 0.4.2 与 Terra Nauvis 1.3.0

[安装](../../README.md) / [逐轮数据](performance/benchmark.json) / [构建摘要](performance/build.json) / [测试脚本](../../tests/m4/compare_maps.py)

**不装 Alien Biomes 时，两者的扩图速度接近。** F-Earth 的吞吐中位数高 2.4%，单轮范围重叠。装上 Alien Biomes（AB）后，F-Earth 落后 10.3%。两种配置下 F-Earth 的建图总时间和基准进程内存更低，Terra 的预览渲染更快。

## 实机结果

| 配置 | 新区块/秒，中位数 | 六轮范围 | 启动到建图完成，秒 | 预览渲染，秒 | 基准峰值 RSS，MiB |
|---|---:|---:|---:|---:|---:|
| F-Earth 0.4.1 | 478.37 | 474–492 | 1.520 | 0.407 | 273.84 |
| **F-Earth 0.4.2** | **587.06** | 528–603 | **1.419** | 0.362 | **266.93** |
| Terra Nauvis | 573.20 | 560–582 | 10.992 | **0.332** | 658.68 |
| F-Earth 0.4.1 + AB | 426.27 | 421–430 | 2.020 | 0.542 | 478.57 |
| **F-Earth 0.4.2 + AB** | **474.10** | 472–480 | **1.821** | 0.440 | **477.27** |
| Terra Nauvis + AB | 528.37 | 511–542 | 11.745 | **0.376** | 819.52 |

- 相比 0.4.1，F-Earth 扩图吞吐分别提高 **22.7%** 和 **11.2%**。512 像素预览的渲染耗时分别缩短 11.1% 和 18.8%。
- 建图计时包含独立进程启动、原型加载、引擎初始化和创建存档。Terra 两组在进入初始化完成时已用 9.79 和 10.36 秒。预览列只计引擎报告的渲染时间。每组建图和预览各测一次，文件缓存未清空。基准峰值 RSS 取两个基准进程峰值的中位数。
- 地理负载也有差异。加 AB 时，南太平洋批次两者分别用时约 466 和 358 毫秒，挪威批次约 484 和 532 毫秒。这里比较各批的总耗时，周边实际生成区块数可能有小幅差异。
- 测的是新地图的强制扩图，未测成熟工厂 UPS、图形帧率或列车探索时的帧时间。结果仅覆盖本机、种子和样本，不能外推到所有海陆比例。

### 对照条件

Linux x86-64，Intel Core i9-13900H，Factorio Base 2.1.24，种子 42。所有配置使用原样 ZIP，AB 组额外启用 Alien Biomes 0.8.1 和 Alien Biomes Graphics 0.8.0。Space Age 仅用于下方的水道和行星检查。

选大西洋布局、伦敦、270 格/度。Terra 用自带 Atlantic 预设及倍率 6，核验精确海岸修正已开启。两套预设的伦敦原点相差约 0.71° 经度和 0.11° 纬度。按各自原点还原同一组地理坐标，依次取悉尼、东京、雅加达、哈瓦那、澳洲内陆、南太平洋、九州和挪威。预览使用各自开局中心，地物和矿斑并不完全相同。

[探针](../../tests/m2/benchmark.lua)在计时前后验证 8 片 9×9 的目标区块。计时从第一次请求前到最后一批生成完成，包含正常模组处理开销。引擎也会生成外围区块，逐轮用存档实际新增的 1,851–1,854 块除以八批总时间。六套配置串行跑一遍后反序再跑。每个进程载入同一初始存档四次，去掉第一轮预热，合计保留六轮。未重新对拍原版地图。

## 时间花在哪里

[普通配置](performance/cost.json)和 [AB 配置](performance/cost-ab.json)另用默认塔斯马尼亚、450 格/度、种子 42，每次只在临时测试模组里替换一层。表中是完整地表程序与对应替换版本的操作数之差。共享运算可能被编译器重新合并，各行不宜相加，也不能按比例折算成时间。

| 地表计算 | 无 AB | 有 AB |
|---|---:|---:|
| 精细海岸换为资源粗场 | 107,428 | 107,408 |
| 去除河流及其渡口 | 34,259 | 34,219 |
| 仅去除高山地表降温 | 无此计算 | 7,694 |
| 去除运河 | 781 | 780 |

**海岸。** 保留全部 14,407 条边和四层扰动。[编译器](../../tools/fast_winding.py)离线改写射线交点公式，11,746 条边直接使用截距，2,637 条边共用纬度原点，另有 24 条沿用原式。每条边按所在分组的整个纬度范围验证单精度误差，阈值变化限于 2⁻¹⁵ 度，即在 270 格/度下约 0.0083 格，在 5500 下小于 0.168 格。这一界限只适用于经度比较阈值。紧贴格心的岸线仍可能改变水陆判定。

**AB。** 参考 Terra 共享噪声的思路，在[适配层](../../atlas/biomes.lua)将已识别的六层地表噪声组合为 16 个共享场。实机原型中 156 个地表各有一组不同的加权组合，权重为 0.8 和正负 0.6。不同组合之间可能相关。保留其他地图的原始调用。山脊继续给地表降温，树木读取区域气温并受地砖限制，实体程序省去一遍 620 段山脊计算。原有 1,929 段河道、39 段运河、600 个矿产中心和 107 处出生地点均保留。构建预算仍为 19,900 项，替换 AB 内部噪声不计入地理项。

**剩余差距。** 在伦敦对照中，加 AB 后 F-Earth 的实体操作数从 20,611 降至 12,874，低于 Terra 的 15,498。地表从 175,708 降至 158,139，Terra 为 88,856。两者把工作分配给原生程序和运行时脚本的方式不同，不能用这组数字单独解释吞吐差距。下一步优先减少海岸和河网的地表计算。试过山脊旋转投影和方向分组，单轮高点在复测中没有稳定重现，发布包保留原山脊公式。

## 地理与兼容性

- [数值抽样](performance/fields.json)覆盖 30、270、450 和请求 5500 格/度，最后一档受边界限制实际为 5419.609375。共 48,448 个位置，精细场、海拔、粗场与 0.4.1 一致。
- [最终水陆](performance/shores.json)取八处海岸，两组各 1,310,720 格。270 格/度、种子 42、无 AB 有 10 格改变。450 格/度、种子 963、有 AB 有 26 格改变。变化均在原有水陆交界一格内，16 个窗口的封闭岛屿数量和横纵贯通水路判定均未改变。抽样不能保证全球逐格一致。
- [群系与资源](performance/regions-ab.json)使用 34 个窗口。格陵兰、亚马孙、撒哈拉分别保留雪地、绿色植被和沙地。两个种子的喜马拉雅窗口分别有 12,835 和 16,297 格冰雪。15 处矿产核心和 5 处外围数量与 [0.4.1](biomes/regions.json) 一致。局部纹理、树木和悬崖可能变化，例如种子 963 的西伯利亚窗口活树由 183 棵变为 112 棵。面向新地图。
- [Space Age 2.1.25 加 AB](performance/water-ab.json)中四条运河在 30、270、450 格/度下均贯通。450 格/度下尼罗河、亚马孙河、墨累河和长江均有可步行和通车的浅滩及取水泵岸位。[独岛与火神星](performance/other-maps.json)的 320 像素预览与各自仅装 AB 的对照逐字节相同。

## 复现

在仓库根目录运行，构建环境见 [README](../../README.md)。准备本地 `factorio/`、GNU time、两个 F-Earth ZIP 和 Terra Nauvis 1.3.0 原包。旧版可从提交 `02701c8` 构建。`AB_DIR` 指向两个 AB ZIP 所在目录，`SPACE_AGE` 指向扩展版安装目录。脚本使用临时模组目录，性能测量请单独运行。

```sh
A=dist/atlas/f-earth_0.4.1.zip
B=dist/atlas/f-earth_0.4.2.zip
python tests/m4/compare_maps.py --zip "$B" --previous "$A" --terra terra-nauvis_1.3.0.zip \
  --ab-dir "$AB_DIR" --runs 3 --output dist/benchmark.json
python tests/m4/check_cost.py --game factorio --zip "$B" --output dist/cost.json
python tests/m4/check_cost.py --game factorio --zip "$B" --ab-dir "$AB_DIR" --output dist/cost-ab.json
python tests/m2/check_equivalence.py --game factorio --baseline "$A" --candidate "$B" --output dist/fields.json
python tests/m4/check_shores.py --game factorio --baseline "$A" --candidate "$B" \
  --ab-dir "$AB_DIR" --output dist/shores.json
python tests/m4/check_regions.py --game factorio --zip "$B" --ab-dir "$AB_DIR" --output dist/regions-ab.json
python tests/m4/check_waterways.py --game "$SPACE_AGE" --space-age --zip "$B" \
  --ab-dir "$AB_DIR" --output dist/water-ab.json
```
