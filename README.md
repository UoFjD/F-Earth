# F-Earth（M1 Alpha / M2 矢量实验版）

F-Earth 是一个 Factorio 2.1 地球地图模组，在默认 `nauvis` 上生成连续的
360° 全球等距圆柱地球地图，并将出生点对齐到世界原点 `(0, 0)`。默认构建为
`0.1.0` M1 Alpha，新地图可试用 [原生矢量海岸 0.2.1](#原生矢量海岸-021)。
[混合模型 0.2.0](#m2-混合模型-020) 保留离线神经网络和逐项精算两种方案。

## 原生矢量海岸 0.2.1

将 `dist/vector/f-earth_0.2.1.zip` 原样放进 Factorio 的 `mods` 目录，移出该目录里的其他 F-Earth 版本，启用后新建 Nauvis 地图。请保留旧存档对应的原包，避免切换后新旧地形不连续。

以 1:5000 万矢量为主，用 1:1000 万数据补回内陆湖泊并校正狭窄水道。游戏直接用经纬度计算海陆，海岸与资源合计 14,168 项。河流和人工运河尚未启用。见[实机对照与已知限制](docs/research/vector.md)。

按下文安装锁定的 Python 依赖后即可构建。首次准备四个已校验图层可加 `--fetch`。

```bash
python tools/package_mod.py --data data-src/cache --profile vector --out-dir dist/vector
```

## M1 安装与开局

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
2. Place approved `ne_10m_land.zip` and `ne_10m_lakes.zip` in a data directory,
   or let the package command fetch missing layers explicitly with `--fetch`
   (SHA-256 verified, never silently overwriting mismatches).
3. Run `python tools/package_mod.py --data DIR --out-dir dist` from the repository
   root, optionally adding `--fetch`.
4. Install `dist/f-earth_0.1.0.zip` directly into your Factorio `mods`
   directory **without extracting it**, enable F-Earth in the Mods menu, and
   start a **fresh** game on Nauvis. Changes to startup settings apply to new
   worlds. Keep spawn assistance enabled for your first game. Deep ocean
   starts can run short of stone before you reach other land.

For the 0.2.1 vector build, add `--profile vector`, use `--out-dir dist/vector`
and add `--fetch` once to retrieve any missing 1:50m and 1:10m layers. The
0.2.0 hybrid builds use `--profile m2`. Install one package at a time and use
a fresh map for each model.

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

## 复现构建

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

## 验证安装包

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
数据为公共领域。架构参考与数据版本见 [NOTICE](NOTICE.md)，后续目标见
[设计书](docs/ryugi/specs/2026-12-27-f-earth-design.md)。
