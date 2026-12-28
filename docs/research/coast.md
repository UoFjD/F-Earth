# 矢量海岸的长直边与尖角

**0.2.2 预览版保留矢量内外判定，先弯曲整段海岸，再生成小尺度细节。** 对已经缩成三角形的岛屿，离线从原矢量取回部分顶点。使用 `--profile coast-022` 可重建本次测量的旧版。当前 `--profile coast` 构建的是[同一轮廓的优化版 0.2.3](optimized.md)。

![明石海峡、小巽他群岛、库克海峡三处海岸的原始矢量、只加短波和分层弯曲对比](coast/compare.png)

中列只在 0.2.1 的采样坐标上加入 9 格和 4.5 格两档短波。放大能看到岸边起伏，缩小后淡路岛依然接近三角形。右列改变了长边的走向和部分小岛轮廓。库克海峡的尖岬仍可见。

## 原版和 Terra Nauvis 的做法

- **Wube** 在 [Factorio 2.1.24 的 Nauvis 海拔函数](https://github.com/wube/factorio-data/blob/2.1.24/core/prototypes/noise-programs.lua#L213-L241)中合成大地貌、陆桥和高地，再叠加[五层细节噪声](https://github.com/wube/factorio-data/blob/2.1.24/core/prototypes/noise-programs.lua#L374-L398)。细节的持续性随位置变化。海岸来自连续海拔穿过水位的等值线，起伏和海陆通路可分开控制。[开发说明](https://www.factorio.com/blog/post/fff-401)解释了高地、悬崖与陆桥的关系。
- **Terra Nauvis 1.3.0** 的[原生路径](https://github.com/jakemismas/factorio-terra-nauvis/blob/v1.3.0/terra-nauvis/prototypes/expressions/coast.lua#L215-L237)先偏移两轴采样坐标，之后才读取连续的帐篷拟合场。[高倍率处理](https://github.com/jakemismas/factorio-terra-nauvis/blob/v1.3.0/terra-nauvis/prototypes/config.lua#L2746-L2759)另加瓦片尺度的短波。某些地图和倍率还会走[精确海岸](https://github.com/jakemismas/factorio-terra-nauvis/blob/v1.3.0/terra-nauvis/scripts/bandfix.lua#L308-L348)，用邻域二次 B 样条重建栅格边界并在区块生成时校正。[适用范围](https://github.com/jakemismas/factorio-terra-nauvis/blob/v1.3.0/ARCHITECTURE.md#L320-L330)有限。本地 ZIP 里的上述 Lua、`coast_fray.lua` 与仓库 `b701cf9` 逐字节一致。
- **F-Earth 0.2.1** 的精细场只输出 ±1。判完内外后加一点噪声，达不到改变轮廓的效果。坐标偏移可以使一条长边弯曲，但原顶点处的两条切线仍可能不同。需要单独检查源轮廓简化时丢失的转折。

## 0.2.2 选择了哪些改动

1. [离线补回转折](../../tools/vector_model.py)。原包的 966 个多边形外环中有 469 个三角形。对面积至少 0.03 平方度、无孔、远离切缝、简化后仅剩三点的面，用与面积平方根相关的较小容差重新简化。只有与原始几何的对称差面积减小且不与其他陆块碰撞时才替换。最多多用 800 条边，之后照常执行两岸校正。共重做 288 个面，校正后剩 217 个三角形。没有按地点加例外。全局切角实验仍会产生折线，也没有恢复原来的岛形，因此未采用。
2. [四层坐标偏移](../../tools/emit_earth.py)。每层都用**上一层的同一对坐标**做两次原生噪声采样，再同时更新经纬度。大尺度先定轮廓，中尺度弯曲岸线，最后一层只改近岸细节。450 格/度时四层的输入波长约为 284、74、23、7 格。超过 900 格/度后限制前三层的瓦片位移与波长，接近日界线和两极时偏移渐退。
3. **成本与隔离。** 所有边共享 8 个命名坐标表达式。14,407 条海岸边、544 项资源粗场和 8 次噪声采样合计 14,959 项。项数只用来核对编译预算。粗场内容与 0.2.1 逐字节相同。没有引入逐帧、区块生成回调或运行时模型推理。

## 实测与局限

**长直边。** Base 2.1.24，450 格/度，种子 42。[形状测试](../../tests/m2/check_shoreline.py)读取八处 768 × 480 实机海陆掩码。沿轮廓每走一步取一个中心，取前后各 48 步的两端连线，统计整段到直线的最大垂距。排除碰到窗口裁切边的片段和周长不足 128 步的环。以下是[各窗口合计](coast/shape.json)的比例，样本会重叠。它衡量直线感，不能用来判定真实海岸的分形维数。

| 方案 | 有效采样点 | 偏离不超过 3 格 | 偏离不超过 5 格 |
|---|---:|---:|---:|
| 0.2.1 原始矢量 | 12,051 | 71.8% | 75.4% |
| 0.2.1 只加短波 | 12,205 | 60.4% | 75.1% |
| 0.2.2 分层弯曲与修形 | 12,445 | 7.5% | 40.1% |

**地理误差。** [全球扫描](coast/geometry.json)在 16384 × 8192 网格上测量偏移前的几何，对比 1:1000 万原始参考，一致率由 99.3062% 提高到 99.3189%。海岸带误分由 17.09% 降到 16.78%。这项复核不含游戏种子。另用[原有八处窗口](coast/tiles.json)在 270 格/度测最终瓦片，每个种子 6,406,144 格。种子 42 的误分从 5.48% 变为 5.56%，种子 187452619 为 5.59%。两次的 16 项水路方向都与参考一致，明石海峡两岸分离，最少填海分别为 13、12 格。面积不超过 8 格的窗口内孤岛由旧包种子 42 的 1 个变成 3、2 个。仍可能出现小碎片或窄道变形。

**折叠与接缝。** 同时叠加四档强偏移的早期实验在 450 格/度出现局部坐标翻转。改用逐层偏移并收紧振幅后，[四档尺度、两个种子](coast/warp.json)共 98,800 个点的局部有向面积均为正。30、270、450 比较原点及其东西各一个周期的坐标与符号。5500 只比较 ±990,000 两侧对应取值。未发现跨周期差异。这是抽样结果，不能保证所有种子下每个通道都保持拓扑。

**性能。** i9-13900H，Factorio 2.1.24，450 格/度，种子 42，轮换执行两个安装包。预热后取六轮中位数。每轮请求 648 个核心区块，实际生成 1,840 个。[全部记录](coast/performance.json)仅衡量强制区块生成。

| 安装包 | 每轮秒数 | 区块/秒 | 进程峰值内存 |
|---|---:|---:|---:|
| 0.2.1 | 2.930 | 628.1 | 272.2 MiB |
| 0.2.2 | 3.159 | 582.6 | 273.6 MiB |

吞吐下降约 7.3%，不能换算成正常游戏 UPS。旧包仍可单独构建。两版在 Base 2.1.24、Space Age 2.1.25 的[边界](coast/boundaries.csv)和[同包读档](coast/world.json)回归均通过。0.2.2 在两套引擎上均通过[无探针安装](coast/clean.json)，输出相同的 [512 像素地图预览](coast/preview.png)。预览中靠近原点的规则浅水弧来自既有局部辅助层，本次未更改。两版地形摘要不同，请勿混用存档。

**分别测量偏移和岛形的开销。** [第二轮三组交替实测](coast/ablation.json)使用同一套最终偏移表达式。原始 0.2.1 为 619.1 区块/秒，保留旧轮廓只加四层偏移为 614.7，完整 0.2.2 为 566.4。前两者相差约 0.7%，落在单轮波动范围内。主要开销来自新增的海岸边。中间组是临时性能对照，未作为另一个同版本安装包发布。

## 复现

从仓库根目录执行，依赖和数据准备见 [README](../../README.md)。首次获取数据可在打包命令加 `--fetch`。

```bash
A=dist/vector/f-earth_0.2.1.zip
B=dist/coast/f-earth_0.2.2.zip
python tools/package_mod.py --data data-src/cache --profile vector --out-dir dist/vector
python tools/package_mod.py --data data-src/cache --profile coast-022 --out-dir dist/coast
python tests/m2/check_vector.py --data data-src/cache --coast
python tests/m2/check_shoreline.py --game factorio --zip "$A" --output dist/coast/raw.json
python tests/m2/check_shoreline.py --game factorio --zip "$A" --short-only --output dist/coast/fray.json
python tests/m2/check_shoreline.py --game factorio --zip "$B" --output dist/coast/shape.json
python tests/m2/check_warp.py --game factorio --zip "$B" --output dist/coast/warp.json
for seed in 42 187452619; do
  python tests/m2/check_tiles.py --game factorio --zip "$B" --seed "$seed" --data data-src/cache \
    --output "dist/coast/tiles-$seed.json" --maps "dist/coast/tiles-$seed.npz"
  python tests/m2/check_routes.py --maps "dist/coast/tiles-$seed.npz"
done
python tests/m2/bench_models.py "$A" "$B"
```

形状测试可加 `--maps FILE.npz` 保存逐格掩码。按[边界与存档命令](vector-verification.md)将 Z 指向 0.2.2 包即可复核兼容范围。

需要单独复核成本来源时，在临时目录用 0.2.1 的矢量轮廓加上新坐标表达式。以下命令只生成测量报告，存档和安装包保存在临时目录中。

```bash
PYTHONPATH=tools:tests/m2 python - <<'PY'
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import bench_models, package_mod, vector_model

with TemporaryDirectory() as tmp:
    old = vector_model.build_playable_model(Path("data-src/cache"))
    control = package_mod.package_coast_model(old, Path(tmp) / "no-islands", reference=True)
    paths = [Path("dist/vector/f-earth_0.2.1.zip"), Path(control["path"]),
             Path("dist/coast/f-earth_0.2.2.zip")]
    print(json.dumps(bench_models.run(paths), indent=2))
PY
```
