# F-Earth：Factorio 2.1 全球地球地图模组设计书

## 1. 意图与背景（Why）

现有 Factorio 2.1 地球地图模组存在明显遗憾：
- **Earth Maps** 并非重写默认地表 `nauvis`，而是新建独立地表并锁死 `nauvis`，使用运行时逐区块 `set_tiles` 铺砖，新建游戏无地图预览且开局预生成缓慢。
- **Terra Nauvis** 虽然采用了优秀的原生 `noise-expression` 技术路线（保留 `nauvis`、支持地图预览、零逐区块脚本负担），但它的底图直接继承自残缺裁剪栅格：没有“太平洋居中”完整世界图，最大的 Atlantic 图也只有 `348.64° × 144.98°`（缺失白令海峡以西的日界线海域及整个南极洲，澳大利亚被挤在右下死角无法跨太平洋东进美洲），出生点仅限固定城市列表，尺度最大锁死在 `1,080 格/度`（宽约 37.6 万格），远未发挥 Factorio 引擎 `±1,000,000` 格（总跨度 200 万格）的潜力。

**F-Earth** 的核心目标是：直接将 Factorio 2.1 默认地表 `nauvis` 重写为一张**真正完整 `360° × 180°`、东西无缝周期拟合、可自由设定任意出生点偏移与超大连续尺度、并支持太平洋/大西洋/对称自动裁切推导**的纯净地球世界地图——例如支持“太平洋居中地图 + 澳大利亚东南（塔斯马尼亚）孤岛开局 + 百万人格级超大尺度反攻全世界”的宏大体验。

---

## 2. 目标、非目标与反目标

### 目标（Goals）
1. **原生重写默认 `nauvis`**：完全基于 Data 阶段原生 `noise-expression` 生成地球海陆、岛屿、海峡、主要内陆湖泊与大河；新建游戏默认界面即可在**地图预览**中直接看到真实地球轮廓与边界，保留原版坠机开场与 `nauvis` 地表身份。
2. **完整 `360° × 180°` 无缝周期底图**：离线构建工具基于公共领域（CC0）Natural Earth `1:10m` 全球地理矢量数据生成完整 `[-180°, +180°] × [-90°, +90°]` 参考场，经度方向采用 `360°` 周期环绕拟合，任何经线位置均无拼接裂痕。
3. **出生点固定世界零点 `(0, 0)` + 全地图边界自动推导**：
   - 玩家所选出生位置始终对齐世界坐标 `(0, 0)`，天然复用原版新手无虫安全区、起始四矿（铁/铜/煤/石）和距离矿脉丰度公式。
   - 支持 **太平洋模式（非对称）**、**大西洋模式（非对称）**、**自动对称裁切（对称）** 与 **自定义裁切经线（非对称）** 四种水平展开模式，以及可调南北纬度裁剪范围。
4. **直达引擎极限的连续尺度变换**：支持自由输入连续尺度（`tiles_per_degree`，每度格数），最高支持到 Factorio 引擎坐标硬上限（单侧安全边界 `±990,000` 格，居中时全图总宽最高约 `1,980,000` 格 ≈ `5,500 格/度`，`1 格 ≈ 20 米`），并在非对称模式下自动按最远边界做安全钳制防止越界。
5. **纯净原版生态与模组兼容性**：不魔改原版矿产平衡、科技树或塞入传送门/预置发射井等剧本机制；原生兼容 Space Age（地球作为母星发射火箭前往其他行星）以及 *Everything on Nauvis*、Krastorio 2、RSO 等任何向 `nauvis` 注册矿产/生态的第三方模组。

### 非目标（Non-Goals）
- **不做东西边界玩家自动传送与跨界关联传送带**：保持纯单张有限地球展开与接近零的运行时脚本复杂度。
- **不在本模组内下放 Space Age 外星专属资源**：如需单球游玩 SA 外星矿产，由玩家自行搭配 *Everything on Nauvis* 等现成模组即可。
- **不定制柯本现实气候带或现实地理超级矿区（第 1 版）**：陆地群系（温度/湿度/草地/沙漠）、树木、悬崖、矿脉与虫巢维持 Factorio 2.1 原版分布逻辑。

### 反目标（Anti-Goals）
- **绝不使用 `on_chunk_generated` 全量铺砖**：不能丢失新建游戏地图预览，也不能在高速开图或百万格大地图中引入 Lua 运行时卡顿和存档膨胀。
- **绝不抄袭或复用 GPLv3 参考模组的数据与代码**：本地 `~/F-Earth/terra-nauvis_1.3.0.zip` 仅作引擎噪声机制研究参考（已列入 `.gitignore`）；所有 Python 拟合工具、Lua 代码及基于 CC0 Natural Earth 的地理数据均为全新独立实现。
- **绝不在玩家修改 Startup 设置后破坏旧存档地形**：已创建的存档必须固化其创建时的出生点、尺度与边界参数。

---

## 3. 环境与技术约束（Constraints）

1. **目标引擎版本**：本地 `~/F-Earth/factorio_linux_2.1.24.tar.xz`（解压为 `factorio/`，版本 `2.1.24`，含 `core` 与 `base`；`info.json` 声明 `"factorio_version": "2.1"`，依赖 `"base >= 2.1.0"`）。
2. **Factorio 坐标与噪声虚拟机限制**：
   - 地表有效坐标硬上限为 `[-1,000,000, +1,000,000]`；本模组设定单轴绝对值安全上限 `MAX_COORD = 990,000` 格。
   - Factorio 会分别为 **Tile（地表砖）**、**Entity（矿脉/树木/虫巢/装饰物）**、**Cliff（悬崖）** 编译独立的噪声程序。精细海岸线表达式（约 10,000～14,000 个基函数项）必须严格隔离在 **Tile** 程序的 `elevation` 中；`starting_resources_lake_mask` 必须绑定到轻量粗粒度陆地场（约 250～400 项），防止 Entity 噪声程序编译缓慢。
   - 大规模求和表达式必须组织为**平衡二叉树** `((a + b) + (c + d))` 并通过 `local_expressions` 按纬度行提取公因式，避免 Lua 局部变量上限（200 个）与 C++ 表达式解析器递归栈溢出。

---

## 4. 已确定的核心设计（Settled Decisions）

### 4.1 模组设置（Startup Settings）

全部位于 `Settings > Mod settings > Startup`：

1. **`f-earth-spawn-preset`（出生点快捷预设，`string-setting`）**
   - 默认值：`tasmania`（或 `custom`；【构建者默认决策】默认设为 `custom`，并提供包含 `tasmania`（塔斯马尼亚/东南孤岛 `147.3°E, -42.8°S`）、`sydney`（悉尼 `151.2°E, -33.9°S`）、`perth`（珀斯 `115.9°E, -32.0°S`）、`pearl-river`（珠三角 `113.3°E, 23.1°N`）、`beijing`（华北 `116.4°E, 39.9°N`）、`tokyo`（东京 `139.7°E, 35.7°N`）、`singapore`（新加坡 `103.8°E, 1.35°N`）、`london`（伦敦 `-0.1°W, 51.5°N`）、`paris`（巴黎 `2.35°E, 48.85°N`）、`cairo`（开罗 `31.2°E, 30.0°N`）、`new-york`（纽约 `-74.0°W, 40.7°N`）、`san-francisco`（旧金山 `-122.4°W, 37.8°N`）、`sao-paulo`（圣保罗 `-46.6°W, -23.5°S`）等代表性预设；当选择非 `custom` 项时使用预设经纬度，选择 `custom` 时读取下方两个自定义输入框）。
2. **`f-earth-spawn-lat`（自定义出生纬度，`double-setting`）**
   - 范围：`[-85.0, 85.0]`，默认：`23.1`（北纬为正，南纬为负）。
3. **`f-earth-spawn-lon`（自定义出生经度，`double-setting`）**
   - 范围：`[-180.0, 180.0]`，默认：`113.3`（东经为正，西经为负）。
4. **`f-earth-scale`（尺度变换：每度格数，`double-setting`）**
   - 范围：`[30.0, 5500.0]`，默认：`450.0`（即全球宽 `162,000` 格 × 高 `81,000` 格，`1 格 ≈ 247 米`；作为参照，`Terra Nauvis` 默认 `scale=6` 为 `270 格/度`，最大 `scale=24` 为 `1,080 格/度`；拉满 `5500` 时全球宽 `1,980,000` 格，`1 格 ≈ 20 米`）。
5. **`f-earth-cut-mode`（世界地图展开/裁切模式，`string-setting`）**
   - 可选值：
     - `pacific`（**默认**：太平洋居中模式，非对称，裁切线位于大西洋中央西经 `-30.0°`）
     - `atlantic`（大西洋居中模式，非对称，裁切线位于国际日期变更线 `180.0°`）
     - `auto-symmetric`（自动对称裁切模式，对称，裁切线自动位于 `出生经度 ± 180°`）
     - `custom`（自定义裁切经线模式，非对称，读取 `f-earth-custom-cut-lon`）
6. **`f-earth-custom-cut-lon`（自定义裁切经度，`double-setting`）**
   - 范围：`[-180.0, 180.0]`，默认：`-30.0`（仅在 `f-earth-cut-mode = custom` 时生效）。
7. **`f-earth-lat-north` / `f-earth-lat-south`（北界纬度 / 南界纬度，`double-setting`）**
   - `f-earth-lat-north`：范围 `[10.0, 90.0]`，默认 `85.0`。
   - `f-earth-lat-south`：范围 `[-90.0, -10.0]`，默认 `-60.0`（默认裁去南极洲底部横条，改为 `-90.0` 即可完整放出南极洲大陆）。
8. **`f-earth-boundary-tile`（世界边界外表现，`string-setting`）**
   - 可选值：`out-of-map`（**默认**，黑色不可通行硬边界，阻止雷达与区块向框外无效扩展）或 `deepwater`（框外为无尽深海）。
9. **`f-earth-spawn-assist`（出生点陆地与水源保障，`bool-setting`）**
   - 默认：`true`（在原点 `(0, 0)` 保证半径约 24 格的可站立起始陆地，防止选在海面/微小珊瑚礁淹死；同时保留原版起始小湖，确保内陆腹地开局也有锅炉用水）。

---

### 4.2 坐标映射与全地图边界自动推导公式

设解析后的出生点经纬度为 $(\text{lon}_0, \text{lat}_0)$，有效南北界为 $\text{lat}_N = \max(\text{lat}_{\text{north}}, \min(90, \text{lat}_0 + 1))$，$\text{lat}_S = \min(\text{lat}_{\text{south}}, \max(-90, \text{lat}_0 - 1))$。

1. **水平裁切跨度计算**：
   - 确定裁切经线 $\text{lon}_{\text{cut}}$：
     - `pacific` $\to -30.0^\circ$
     - `atlantic` $\to 180.0^\circ$
     - `auto-symmetric` $\to ((\text{lon}_0 + 360.0) \bmod 360.0) - 180.0^\circ$
     - `custom` $\to \text{custom\_cut\_lon}$
   - 计算出生点向西到裁切线的经度跨度 $\Delta\text{lon}_W = (\text{lon}_0 - \text{lon}_{\text{cut}}) \bmod 360.0 \in [0, 360)$：
     - 若 $\Delta\text{lon}_W < 0.01^\circ$（玩家恰好把出生点设在裁切经线上），取 $\Delta\text{lon}_W = 0.01^\circ$（或对称视情况微移），使原点严格位于地图内部；
     - 向东跨度 $\Delta\text{lon}_E = 360.0 - \Delta\text{lon}_W$。
   - 北侧纬度跨度 $\Delta\text{lat}_N = \text{lat}_N - \text{lat}_0$，南侧纬度跨度 $\Delta\text{lat}_S = \text{lat}_0 - \text{lat}_S$。

2. **尺度安全钳制（防百万格溢出）**：
   $$S_{\text{max}} = \frac{990000}{\max(\Delta\text{lon}_W, \Delta\text{lon}_E, \Delta\text{lat}_N, \Delta\text{lat}_S)}$$
   $$S = \min(\text{user\_scale}, S_{\text{max}})$$

3. **世界矩形边界（单位：Tile，Factorio 中 $+x$ 向东、$+y$ 向南）**：
   $$x_{\min} = -\Delta\text{lon}_W \cdot S, \quad x_{\max} = +\Delta\text{lon}_E \cdot S$$
   $$y_{\min} = -\Delta\text{lat}_N \cdot S, \quad y_{\max} = +\Delta\text{lat}_S \cdot S$$
   整张地球水平总宽度恒为 $x_{\max} - x_{\min} = 360 \cdot S$。

4. **噪声表达式内的逆投影（Tile $(x, y) \to$ 球面周期经纬度）**：
   $$\text{lat}(y) = \text{lat}_0 - \frac{y}{S}$$
   $$\text{lon}_{\text{raw}}(x) = \text{lon}_0 + \frac{x}{S}$$
   $$\text{lon}(x) = \text{lon}_{\text{raw}}(x) - 360 \cdot \left\lfloor \frac{\text{lon}_{\text{raw}}(x) + 180}{360} \right\rfloor \in [-180, 180)$$

---

### 4.3 离线全球地理编译流水线（`tools/`）

1. **数据源**：下载/缓存 Natural Earth `1:10m` 公共领域（CC0）矢量数据（`ne_10m_land`、`ne_10m_minor_islands`、`ne_10m_lakes`、`ne_10m_rivers_lake_centerlines`）。
2. **栅格化与有向距离场（SDF）构建**：
   - 生成完整 `360° × 180°` 等距圆柱栅格（如 `16,200 × 8,100` 像素，即 `45 px/deg`），并在**经度轴周期环绕（circular padding）**条件下计算截断有向距离场（Signed Distance Field，陆地为正、海洋/大湖为负）。
   - 对关键通航海峡（直布罗陀、博斯普鲁斯、达达尼尔、多佛尔、马六甲、巽他、龙目、津轻、宗谷、琼州、台湾、托雷斯、巴斯、麦哲伦、白令等）与关键地峡（巴拿马、苏伊士连接处或可控运河宽度）做拓扑连通性校验，确保岛屿（如塔斯马尼亚、新西兰南北岛、日本四岛、不列颠、爱尔兰、海南、台湾、斯里兰卡、马达加斯加、古巴等）与大陆不会粘连或消失。
3. **多分辨率周期二进帐篷小波拟合（Periodic Dyadic Tent Wavelets）**：
   - 在尺度层 $k \in \{0, \dots, 10\}$ 上用可分离二维帐篷基函数 $\phi(u) \cdot \phi(v)$ 稀疏贪心/最小二乘拟合全球 SDF，其中水平基函数在 `0` 与 `W_px` 处按周期取模闭合。
   - 导出两个纯数据 Lua 模块到模组目录 `prototypes/generated/`：
     - `earth_coarse.lua`（约 250～400 项）：供 `starting_resources_lake_mask` 使用；
     - `earth_fine.lua`（约 10,000～14,000 项）+ 主要世界大河折线/水系雕刻层：供 `elevation` 使用。
   - 在高倍率尺度（$S > 90$ 格/度）叠加零均值受限振幅的多倍频海岸细节噪声（`basis_noise`），使数千格/度下的海岸线自然平滑、无像素锯齿台阶，同时不改变海峡通断。

---

### 4.4 Factorio 原型与存档固化架构

1. **默认 `nauvis` 无缝接管**：
   - 定义 8 个参数型命名噪声表达式（`fe_lon0`、`fe_lat0`、`fe_scale`、`fe_xmin`、`fe_xmax`、`fe_ymin`、`fe_ymax`、`fe_use_oom`），其原型默认值由当前 `settings.startup` 计算得出。
   - 重写 `nauvis` 默认海拔入口（替换 `elevation_nauvis` 或在 `data.raw.planet.nauvis.map_gen_settings.property_expression_names` 中绑定 `elevation = "fe_elevation_earth"` 与 `starting_resources_lake_mask = "fe_starting_lake_mask"`），使得玩家直接点 **New Game -> Default** 就能在预览图看到按当前 Startup 设置推导出的地球与精确边界。
   - 若 `f-earth-boundary-tile == "out-of-map"`，为 `data.raw.tile["out-of-map"]` 挂载基于 `d_box = min(x - fe_xmin, fe_xmax - x, y - fe_ymin, fe_ymax - y) < 0` 的 `autoplace` 表达式，并注册到 `nauvis` 的 tile autoplace 列表中；同时框外 `elevation` 强制压低至深海以下，确保框外绝不生成矿脉、树木、悬崖与虫巢。
2. **存档参数终身固化（`control.lua`）**：
   - 仅在 `script.on_init`（新存档创建第 0 tick）运行一次：将当前世界的 8 个 `fe_*` 参数值写入 `nauvis.map_gen_settings.property_expression_names`（并在发生 `S` 安全钳制时向玩家打印一条友好的提示信息，显示实际生效的尺度与地图总宽高）。
   - 无任何 `on_tick` 或 `on_chunk_generated` 处理器！运行时性能开销严格为 **0**。

---

## 5. 留给实现者自行决定的工程细节（Left to the Builder）

- 离线构建脚本 `tools/` 的具体 Python 依赖组织、SDF 截断带宽与小波稀疏化超参数（只要满足 Factorio 2.1.24 无头加载编译耗时合理、关键岛屿/海峡连通率与海岸线保真度达标）。
- 主要世界大河的数量选取（建议全球 Top 30～50 条干流）及其随尺度 $S$ 变化的河宽曲线（确保小尺度下不把大陆切成碎片，大尺度下大河清晰壮观且保留浅水可通行渡口或合理宽度）。
- 中英文双语本地化文案（`locale/zh-CN/` 与 `locale/en/`）的具体措辞与模组缩略图生成。
- 仓库目录布局（例如仓库根目录放 `tools/`、`tests/`、`docs/`，模组本体放子目录 `f-earth/` 并支持一键打包 `f-earth_<version>.zip`）。

---

## 6. 验证标准（Verification Criteria）

全部验证必须使用本地解压的 `~/F-Earth/factorio/bin/x64/factorio` 无头二进制实测通过：
1. **原型加载与噪声编译测试**：在不同设置组合（太平洋模式+塔斯马尼亚、大西洋模式+伦敦、对称模式+珠三角、极大尺度 `5500 格/度` + 触发百万格安全钳制、开启/关闭南极洲）下启动 Factorio 2.1.24 `--create` 创建存档，零报错、零崩溃，记录并验证噪声程序编译时间。
2. **地理保真度与连通性测试**：通过运行时 Lua 测试脚本调用 `surface.calculate_tile_properties({"elevation"}, positions)` 在全球采样网格与关键地标（各大洲中心、塔斯马尼亚、新西兰、日本、英国、台湾、白令海峡、直布罗陀、马六甲、巴拿马等）核验海陆正负号、太平洋模式跨 `±180°` 日界线零接缝、以及 `[x_min, x_max] × [y_min, y_max]` 四周边界精确切换为 `out-of-map`。
3. **出生点可玩性测试**：核验 `(0, 0)` 出生点陆地可站立、起始四矿与起始水源正常生成，且 `on_init` 固化参数后修改 Startup 设置再读档，旧存档地形坐标保持不变。

---

## 7. 会话参考文件记录（Artifacts & References）

- 会话初期曾创建临时讨论草稿 `.artideck/artifacts/document/nauvis-earth-wrap/doc.xml`，应用户要求改为纯聊天讨论后已清理删除；其中已确认的全部决策（重写默认 `nauvis`、单张有限地球、太平洋/大西洋/对称三种裁切模式、不做跨界自动传送与关联带、不内置 SA 外星矿）均已完整写入本文第 2、4 节。
- 本地参考环境（均已由 `.gitignore` 忽略，不入库）：
  - 游戏本体：`~/F-Earth/factorio_linux_2.1.24.tar.xz`（解压于 `~/F-Earth/factorio/`）
  - 机制参考包：`~/F-Earth/terra-nauvis_1.3.0.zip`（GPLv3，仅作噪声机制对照，不复用任何代码与数据）
