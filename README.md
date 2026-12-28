# F-Earth · 原生矢量地球

F-Earth 在 Factorio 2.1 的默认 `nauvis` 上生成一张覆盖 360° 经度的地球地图，将所选出生点对齐世界原点。后续开发采用原生矢量海岸，新地图可试用 **[0.2.3 矢量海岸](docs/research/optimized.md)**。当前处于 M2 地理验收和 M3 核心回归阶段。详见[规格差距](docs/ryugi/specs/2026-12-27-f-earth-design.md#9-分阶段实施路线图与规格差距)和[矢量版验收记录](docs/research/vector-verification.md)。

## 矢量海岸预览 0.2.3

将 `dist/coast/f-earth_0.2.3.zip` 原样复制到 Factorio 的 `mods` 目录，只保留一个 F-Earth 版本。可新建 Nauvis 地图，或备份 0.2.2 存档后升级。更早版本的地图请保留对应原包。

保留 [0.2.2 的四层弯曲、岛形和资源生成](docs/research/coast.md)，离线合并可以共用一次判断的相邻岸线。默认范围实测区块生成从每秒 578 个提高到 658 个，抽查的 1,576 万格海陆一致。原有尖岬和小碎片仍可能出现。[性能、存档与复现](docs/research/optimized.md)

```bash
python tools/package_mod.py --data data-src/cache --profile coast --out-dir dist/coast
```

首次准备数据时可加 `--fetch`。`--profile coast-022` 可重建 0.2.2，`--profile vector` 可重建原始矢量版 0.2.1，省略 `--profile` 仍生成 M1 0.1.0。混合模型 0.2.0 保留为离线算法对照。

## 原生矢量海岸 0.2.1

将 `dist/vector/f-earth_0.2.1.zip` 原样放进 Factorio 的 `mods` 目录，移出该目录里的其他 F-Earth 版本，启用后新建 Nauvis 地图。请保留旧存档对应的原包，避免切换后新旧地形不连续。

以 1:5000 万矢量为主，用 1:1000 万数据补回内陆湖泊并校正狭窄水道。游戏直接用经纬度计算海陆，海岸与资源合计 14,168 项。河流和人工运河尚未启用。见[实机对照与已知限制](docs/research/vector.md)。

按下文安装锁定的 Python 依赖后即可构建。首次准备四个已校验图层可加 `--fetch`。

```bash
python tools/package_mod.py --data data-src/cache --profile vector --out-dir dist/vector
```

## M1 安装与开局（旧版）

将 `dist/f-earth_0.1.0.zip` 原样复制到 Factorio 的 `mods` 目录，无需解压。
启用 F-Earth 并重启游戏，在默认 Nauvis 地图上新开存档。源码目录缺少构建时生成的地理模型。
修改启动设置只影响新地图。建议第一次保留出生辅助，从塔斯马尼亚开始。
想早点跨海可以从 **180 格/度左右** 试起，想多留建厂空间可以试 270，长线开局保留默认 450。
这些都是[塔斯马尼亚的参考值](docs/research/m2-comparison/scale.md)，可自由调整。

**自定义深海开局有资源耗尽风险。** 即使四矿齐备，岛上石料也可能不够铺到下一块陆地。
[实测记录](docs/research/m1-verification.md)包含 300 个开局样本、三档跨海回运和存档回归。

![太平洋视角和地区海陆分类误差](docs/research/m1/world.png)

## M2 混合模型 0.2.0

混合版在 16384 × 8192 的参考网格上自动修复海岸、岛湖和被堵住的水道。玩家端运行原生噪声表达式。模型与实机瓦片见[八处海岸对照](docs/research/m2.md)。

按下文准备锁定依赖和同一份 Natural Earth 数据。以下命令依次生成默认精算版、神经网络版和轻量神经网络版。

```bash
python tools/package_mod.py --data data-src/cache --profile m2 --out-dir dist/m2
python tools/package_mod.py --data data-src/cache --profile m2 --base-terms 11500 \
  --residual-terms 2500 --ranking mlp --out-dir dist/m2-mlp
python tools/package_mod.py --data data-src/cache --profile m2 --base-terms 9500 \
  --residual-terms 2000 --ranking mlp --out-dir dist/m2-lite
```

**三个包同名同版本，只选一个。** 把对应目录中的 `f-earth_0.2.0.zip` 放进 `mods`，新建地图。请保留旧存档所用的原包，切换模型会改变未生成区块的地形。M1 仍是省略 `--profile` 时的默认构建。

`--ranking` 支持按实测局部收益排序的 `exact`（M2 默认值）、神经网络 `mlp`、线性回归 `linear` 和面积 `area`。可用 `--base-terms` 和 `--residual-terms` 控制主场和修正项数。两者与 544 项资源粗场合计必须少于 20,000。

## English Quick Start

1. Build the deterministic mod zip with Python 3.13 and the pinned requirements
   in `tools/requirements.txt` (Fiona, Shapely, Rasterio, NumPy, SciPy, Pillow).
2. For the curved vector preview, run
   `python tools/package_mod.py --data data-src/cache --profile coast --out-dir dist/coast --fetch`.
   This retrieves only missing 1:50m and 1:10m land and lake files and verifies SHA-256.
   Omit `--fetch` for offline builds.
3. Install `dist/coast/f-earth_0.2.3.zip` directly into the Factorio `mods` directory.
   Enable F-Earth and start a new map on Nauvis. Install one version at a time.
   Back up 0.2.2 saves before upgrading. Keep the original package for earlier saves.
   Use `--profile coast-022` to rebuild 0.2.2. Omitting `--profile` builds M1 0.1.0.
4. See the [performance and upgrade tests](docs/research/optimized.md) and
   [shoreline measurements](docs/research/coast.md). Rivers and canals are pending.

## M1 默认值与当前范围

- 默认从塔斯马尼亚霍巴特开局，按太平洋视角在西经 30° 裁切。默认尺度为 450 格/度，
  纬度范围为南纬 60° 至北纬 85°，框外显示黑边。
- 提供 14 个出生预设和自定义经纬度，支持 4 种裁切模式与 30–5500 格/度连续输入。
  地图单侧距离与出生安全余量可能调整实际尺度。
- 出生辅助默认开启，在半径约 160–184 格内补陆，并在偏移 `(44, 12)` 处加入半径约
  9 格的水塘。关闭 `f-earth-spawn-assist` 可保留自然海岸，也可能失去水源或起始矿。
- 4096 × 2048 栅格上的海陆分类拟合使用 11,500 项主场和 544 项资源粗场。
  地形由原生噪声表达式生成，模组没有逐帧或逐区块改地形脚本。
- 保留原版资源逻辑。Island、Ribbon World 和 Lakes 等显式指定海拔的地图预设保留
  自身地形与起始矿掩码。
- 地图原点、11 个 `fe_*` 世界参数和请求尺度随新存档保存。

## 复现构建（M1 兼容包）

所有命令均在仓库根目录执行。依赖版本锁定在 `tools/requirements.txt`，其中
Pillow 用于离线生成 144×144 缩略图。

```bash
# 1) 安装依赖到你的 Python 环境（不要求使用系统 Python）
python -m pip install -r tools/requirements.txt

# 2) 显式下载缺失的 Natural Earth 图层（会校验 SHA-256；默认离线）
python tools/package_mod.py --data data-src/cache --out-dir dist --fetch

# 3) 离线可复现打包（数据已存在时）
OPENBLAS_NUM_THREADS=1 python tools/package_mod.py --data data-src/cache --out-dir dist
```

打包脚本使用全新临时构建目录、固定顺序与固定 1980-01-01 时间戳 ZIP 条目，
并强制单线程 BLAS。输出 `f-earth_0.1.0.zip` 具有唯一根目录
`f-earth_0.1.0/`，包含 `info.json`、Lua/cfg 源码、生成的
`prototypes/generated/earth.lua`、`LICENSE`、`NOTICE.md` 与 `thumbnail.png`。
终端会打印 zip 路径、版本、项数、分类一致率、zip SHA-256 与模型 digest。

## 验证安装包（M1 兼容包）

```bash
python -B -m unittest discover -s tests -p "test_earth_source.py" -v
python -B -m unittest discover -s tests -p "test_fit_earth.py" -v
python -B -m unittest discover -s tests -p "test_package_mod.py" -v
luajit tests/bounds.lua
luajit tests/world.lua

# 指向本机 Factorio 2.1.24 安装目录。测试使用临时配置和独立的 mods 目录。
python3 -B tests/run_headless_tests.py --game /path/to/factorio --zip dist/f-earth_0.1.0.zip
```

LuaJIT 测试覆盖边界计算、数据阶段注册、参数固化、预设豁免、出生辅助和提示。
无头回归会创建、预览并重新加载塔斯马尼亚、深海和伦敦极限尺度地图，检查边界、
海峡、出生核心、泵出水量、四矿储量和更改启动设置后的旧存档。

以下较长的可选试验用种子 42 回放 150、270 和 450 格/度的跨海生产。
追加 `--scales 150` 可只跑最小的一档。脚本负责搬运和建造，敌我停火，
验收点为大陆生产的第 20 块铁板经输送带进入岛上收件箱。

```bash
python3 -B tests/run_crossing.py --game /path/to/factorio --zip dist/f-earth_0.1.0.zip
```

## 已知限制（M1）

- 面向新建 Nauvis 存档，未提供旧世界转换或跨模型迁移。
- 河流、运河与浅滩渡口留到 M4。地图采用有限矩形，不提供东西跨界传送。
- 小岛和狭窄通道可能消失，极大尺度会放大栅格误差。推荐尺度仍需真人试玩。
- Space Age 已测四个外星地表的创建，未完成星际流程和第三方模组兼容性验证。

## 许可与致谢

项目代码采用 `GPL-3.0-or-later`，完整许可文本见 `LICENSE`。Natural Earth
数据为公共领域。来源与致谢见[矢量版说明](data-src/NOTICE-50m.md)和[旧版说明](NOTICE.md)，后续目标见
[设计书](docs/ryugi/specs/2026-12-27-f-earth-design.md)。
