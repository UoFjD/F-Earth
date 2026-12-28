# F-Earth（M1 Alpha）

F-Earth 是一个 Factorio 2.1 地球地图模组：在默认 `nauvis` 上生成连续的
360° 全球等距圆柱地球地图，并将出生点对齐到世界原点 `(0, 0)`。当前版本为
`0.1.0` M1 alpha，适合尝鲜与反馈，不承诺每个尺度下的玩法平衡或地理精度。

## 快速开始（English Quick Start）

1. Build the deterministic mod zip with Python 3.13 and the pinned requirements
   in `tools/requirements.txt` (Fiona, Shapely, Rasterio, NumPy, SciPy, Pillow).
2. Place approved `ne_10m_land.zip` and `ne_10m_lakes.zip` in a data directory,
   or let the package command fetch missing layers explicitly with `--fetch`
   (SHA-256 verified, never silently overwriting mismatches).
3. Run `python tools/package_mod.py --data DIR --out-dir dist` from the repository
   root, optionally adding `--fetch`.
4. Install `dist/f-earth_0.1.0.zip` directly into your Factorio `mods`
   directory **without extracting it**, enable F-Earth in the Mods menu, and
   start a **fresh** game on Nauvis. Startup settings are read for new worlds;
   change them in Mod Settings and reload/start a new save to apply. 将现有 zip
   原样复制到 Factorio 的 `mods` 目录即可，不要解压；已有存档不会被转换。

## M1 默认值与当前范围

- 默认裁切：`pacific`（西经 `30°` 裁切），默认出生点：Tasmania（Hobart）。
- 默认尺度：`450` 格/度，默认南北界：`-60° ~ +85°`，默认框外：`out-of-map`。
- 默认开启出生点陆地与水源保障；`custom` 经纬度可自由开局。M1 alpha 的
  出生陆地辅助会有意抬升并填补近岸与离岸缺地，保证资源环附近形成陆地，
  同时在偏移 `(44, 12)` 处雕刻约 9 格半径的小水塘；因此默认或自定义出生点
  周围的海岸线与近岸浅水可能被改写，关闭 `f-earth-spawn-assist` 即可绕过
  全部出生辅助。
- 默认模型：4096 × 2048 参考 SDF 的**海陆分类拟合**，11500 项、20 轮优化，
  写入 `prototypes/generated/earth.lua`。这是分类场拟合，不是精确距离场，
  也不构成全尺度玩法或地理精度的证明。
- 保留原版默认 Nauvis 资源与地图预设逻辑；Island、Ribbon 等显式指定
  elevation 的非默认预设保留自身地形与原始起始矿掩码。
- 地图原点、11 个 `fe_*` 世界参数和请求尺度均随新存档固化，启动设置变化不会
  覆盖已有存档。

## 复现构建

所有命令均在仓库根目录执行。依赖版本锁定在 `tools/requirements.txt`，其中
Pillow 用于离线生成 144×144 缩略图；不下载任何图片素材。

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

## 终端冒烟测试

```bash
python -B -m unittest discover -s tests -p "test_earth_source.py" -v
python -B -m unittest discover -s tests -p "test_fit_earth.py" -v
python -B -m unittest discover -s tests -p "test_package_mod.py" -v
luajit tests/bounds.lua
luajit tests/world.lua

# 需要本机 Factorio 2.1.24 与已构建的 zip；使用隔离临时目录，不改动 mod 包
python3 -B tests/run_headless_tests.py --game /path/to/factorio --zip dist/f-earth_0.1.0.zip
```

`tests/bounds.lua` 覆盖四模式边界与安全钳制；`tests/world.lua` 通过 LuaJIT
桩验证数据阶段注册、参数固化、预设豁免、实体掩码、出生辅助与提示逻辑。
`tests/run_headless_tests.py` 在无头 Factorio 中创建并基准测试默认 Tasmania、
深海 `deepwater` 自定义出生点以及 London 5500 钳制场景，检查冻结参数、半开
边界、32 格干核心、60 格内水源和 150 格内四矿，并确认更改 startup 配置后
旧存档在相同探针点保持一致。

## 已知限制（M1）

- 仅支持**新 Nauvis 存档**；不会转换、迁移或自动接管旧存档，也不会改写已保存
  的世界参数。
- 不包含河流、运河或浅滩渡口（M4 内容）；`fe_canals_on` 与 `fe_fords_on` 固定为 `0`。
- 地图是单张有限矩形，不提供东西跨边界传送或跨边界传送带。
- 不改写其他星球，不承诺 Space Age 专属星球与资源的整合效果。
- 不保证所有尺度下都有理想的可玩性、矿产闭环或地理精度；参考模型是符号回归
  场，近岸与极小岛屿在高尺度下可能退化。
- 未对第三方模组做自动改写或全量兼容承诺。

## 许可与致谢

项目代码采用 `GPL-3.0-or-later`，完整许可文本见 `LICENSE`。Natural Earth
数据为公共领域；架构参考与数据版本说明见 `NOTICE.md`。详细设计文档位于
`docs/ryugi/specs/2026-12-27-f-earth-design.md`。
