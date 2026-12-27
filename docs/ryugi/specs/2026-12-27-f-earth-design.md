# F-Earth：Factorio 2.1 全球地球地图模组详细工程设计书

> **文档状态：`[待审查 / Pending Review]`**
>
> **建议重点审查项（可以直接改文档或告诉我修改意见）：**
> 1. **开源协议与架构致谢（§1.2）**：主动采用 `GPL-3.0-or-later` 并在 `NOTICE.md` 致谢 `Terra Nauvis` / `EarthMaps` / `Factorio World`，地图与代码 100% 独立从 CC0 Natural Earth 生成。
> 2. **模组设置默认值与参数范围（§4）**：默认 `pacific`（西经 `-30°W` 裁切）+ `tasmania` 预设、默认尺度 `450 格/度`（上限 `5500 格/度`）、默认南北界 `-60° ~ +85°`、默认 `out-of-map` 黑边、以及运河（`canals`）与河流浅滩渡口（`river-fords`）开关。
> 3. **非对称边界与百万格安全钳制公式（§5.2–§5.3）**：出生点固定 `(0, 0)`，单侧上限 `990,000` 格自动等比缩回尺度、出生点贴近裁切线时的 `0.5°` 保底退化保护。
> 4. **离线 `16384×8192` 二进周期栅格与水系方案（§6）**：必通海峡 / 必保岛屿清单、主小波 + 残差精修双层结构、BVH 剪枝主干大河。
> 5. **出生点两级保障与海拔曲线（§7.2）**：陆地坠机点干地 + 内陆小水塘 + 纯海面自定义坐标自动浮出半径 `~128` 格火山起始岛（覆盖原版 `40 < distance < 150` 起始四矿环）。

## 1. 项目背景、动机与开源伦理（Context, Why & Moral Integrity）

### 1.1 现有 Factorio 2.1 地球模组的定量解剖

目前 Factorio 2.1 社区有两款代表性的地球地图模组，但都无法满足“在默认 `nauvis` 上体验完整 `360°` 全球地图、支持太平洋视角（如澳大利亚东南小岛开局反攻全世界）、并自由调节出生点与百万格级超大尺度”的需求：

| 维度 | **Earth Maps** (`HySpeed`) | **Terra Nauvis: Earth Maps** (`jakedotjar`) | **F-Earth（本项目目标）** |
| :--- | :--- | :--- | :--- |
| **目标地表** | 新建 `"Earth"` 独立地表并调用 `lock_space_location("nauvis")` 锁死原版 Nauvis，不支持 Space Age | 直接重写原版 `nauvis` | **直接重写默认 `nauvis`**（无需手选特殊 Preset，开局即地球，天然兼容 Space Age 与第三方矿物模组） |
| **生成机制** | 运行时 `on_chunk_generated` 解压 RLE 字符串调 `set_tiles`；无新建游戏地图预览，开局预生成几十座城市导致卡顿与存档膨胀 | Data 阶段原生 `noise-expression` + 海岸带 `on_chunk_generated` 修边（`bandfix.lua`）；有原生地图预览 | **100% 纯 Data 阶段原生 `noise-expression`**（新建游戏实时预览完整地球与硬边界，运行时**零 `on_tick`、零 `on_chunk_generated`**） |
| **地理范围与裁剪缺陷** | 8 种固定静态布局，离散切换 | 仅 `Europe`、`Old World`、`Atlantic` 三张局部裁剪图；**无太平洋居中图**；最大的 `Atlantic` 也仅覆盖经度 `-168.6444° ~ +180.0°`（共 `348.64°`，缺失白令海峡以西至日界线的 `11.36°` 海域）与纬度 `-57.80° ~ +87.18°`（砍掉整个南极洲），澳大利亚被挤在右下死角无法跨太平洋东进美洲 | **单一完整 `360° × 180°`（`[-180°, +180°] × [-90°, +90°]`）经度周期闭合全球底图**；支持**太平洋模式 / 大西洋模式 / 自动对称裁切 / 自定义切缝**及可调南北界 |
| **出生点偏移** | 仅限固定城市下拉菜单（20～50 城） | 仅限固定城市下拉菜单（33～52 城） | **快捷代表地点预设 + 任意连续经纬度 `[-85°, +85°] × [-180°, +180°]`**，出生点恒对齐世界零点 `(0, 0)` |
| **尺度上限** | 离散档位 `0.25 ~ 20`（最大约 31 万格宽） | 离散档位 `{1,2,3,4,5,6,12,24}`（基准 `45 px/deg`，默认 `scale=6` 为 `270 格/度` 宽 9.4 万格；最大 `scale=24` 锁死在 `1,080 格/度` 宽 37.6 万格） | **连续浮点尺度 `30.0 ~ 5500.0 格/度`**，直达 Factorio 引擎坐标硬上限（对称/居中时最宽 **`1,980,000` 格，`1 格 ≈ 20 米`**，面积达 Terra Nauvis 最大档的 **25 倍以上**） |

### 1.2 `[待审查]` 开源道德与许可承诺（Open-Source Moral Integrity）

在调研阶段，我们阅读了 `Terra Nauvis`（作者 Jake Mismas，GPLv3）的架构文档与发行包结构，从中吸取了三项针对 Factorio 2.1 噪声虚拟机的关键工程思路：
1. 使用多分辨率可分离二进帐篷基函数（Separable Dyadic Tent Functions）配合**按行提公因式的平衡二叉树**构造大规模 `noise-expression`，规避 C++ 解析栈溢出与 Lua 200 个局部变量限制；
2. 利用粗粒度陆地掩码接管 `starting_resources_lake_mask`，建立 **Tile 噪声程序与 Entity 噪声程序之间的复杂度防火墙**；
3. 将影响地形的世界级设置定义为命名噪声表达式，并在新世界初始化时固化进 `surface.map_gen_settings.property_expression_names`，保护旧存档不因后续修改模组设置而发生地形错位。

基于开源社区的诚实原则（Moral Integrity）：
- **地图与代码 100% 独立实现与生成**：本项目**不复制、不转换、不复用** `Terra Nauvis` 或 `EarthMaps` 的任何 Lua 源码、城市表或栅格/拟合模型数据；所有地理数据均由本项目独立编写的 Python 离线编译管线从 **CC0 公共领域（Public Domain）的 Natural Earth `1:10m` 官方矢量数据集**直接构建。
- **主动同源采用 `GPL-3.0-or-later`（GPLv3）许可证**：不采用闭源或更宽松协议去规避思路传承，主动以同等自由软件协议开源。
- **显式架构致谢（`NOTICE.md` / `README.md` / 核心源码文件头）**：像学术引用一样明确列出上述三项噪声架构思路受 **Jake Mismas (`Terra Nauvis: Earth Maps`)** 启发，并向 Factorio 地球地图方向的先驱 **HySpeed (`EarthMaps`)** 与 **TheOddler (`Factorio World`)** 致谢，同时说明 Natural Earth 数据的 CC0 来源。

---

## 2. 目标、非目标与反目标（Goals, Non-Goals & Anti-Goals）

### 2.1 核心目标（Goals）
1. **默认 `nauvis` 即完整地球**：安装模组后，直接在新建游戏的 `Default`（以及 `Rail world`、`Rich resources`、`Death world`、`Marathon` 等未覆写 `elevation` 的原版预设）下看到实时渲染的地球预览图与精确世界边界，保留坠机开场与 `nauvis` 星球身份。
2. **完整 `360° × 180°` 无缝周期地理模型**：经度方向在 `±180°` 处严格数学周期闭合；无论裁切线选在大西洋（太平洋模式）、太平洋（大西洋模式）还是任意经线，地图内部绝无拼接断层或缺失条带。
3. **世界零点 `(0, 0)` 自动对齐与四模式边界推导**：出生点永远位于世界原点 `(0, 0)`，由所选出生经纬度、尺度与裁切模式自动推导出非对称（或对称）矩形边界 `[x_min, x_max] × [y_min, y_max]`。
4. **百万格级无级连续尺度与越界保护**：支持 `30 ~ 5500 格/度` 连续输入；当非对称出生点距离较远一侧边界超过引擎安全阈值（`990,000` 格）时，自动按比例钳制到最大安全尺度并在开局提示。
5. **高保真海峡、岛屿与全球主干水系**：离线编译器内置拓扑锚点保护与残差精修层，确保全球关键通航海峡不粘连、重要岛屿不丢失，并通过空间层次包围盒（BVH）雕刻全球主干大河、大湖及可选人工运河/浅滩渡口。
6. **纯净原版玩法与生态解耦**：不篡改原版矿产丰度曲线与科技树；装有 Space Age 时地球即人类母星 `nauvis`（正常发射火箭前往其他四星）；装有 *Everything on Nauvis*、Krastorio 2、RSO 等模组时，新增矿产自动遵循地球陆地分布。

### 2.2 非目标（Non-Goals）
- **不做东西边界玩家自动传送与跨边界关联传送带**：采用单张有限矩形地球设计，不引入边界传送脚本或自定义实体。
- **不在本模组内下放 Space Age 外星专属资源与外星建筑限制修改**：单球整合需求交由 *Everything on Nauvis* 等专门模组组合实现。
- **第 1 版不接管现实柯本气候带或现实地理超级矿点**：陆地地表纹理（草地/泥地/沙漠）、树木、悬崖、矿脉与虫巢维持 Factorio 2.1 原版生成逻辑（未来可作为独立可选扩展层）。

### 2.3 反目标（Anti-Goals）
- **严禁使用 `on_chunk_generated` 或 `on_tick` 运行时逻辑**：决不允许运行时脚本拖慢大尺度跑图、雷达扫描或后期兆级基地的 UPS。
- **严禁让精细海岸表达式泄漏进 Entity 或 Cliff 噪声程序**：避免游戏启动或开局编译噪声程序耗时暴涨。
- **严禁在海面/小岛或纯内陆沙漠开局出现死档**：开启出生点保障时，必须兼容 Factorio 2.1 原版起始四矿 `40 < distance < 150` 的硬编码环形生成区与早期蒸汽发电取水需求。

---

## 3. 仓库结构与模块职责（Repository & Module Layout）

```text
~/F-Earth/
├── .gitignore                        # 忽略 factorio* 本体包/解压目录、参考 zip、data-src 原始下载缓存与构建临时产物
├── LICENSE                           # GNU General Public License v3.0
├── NOTICE.md                         # 架构思路致谢（Terra Nauvis / EarthMaps / Factorio World）与 Natural Earth CC0 声明
├── README.md                         # 模组说明、比例尺对照表、构建与无头验证指南
├── docs/
│   └── ryugi/specs/
│       └── 2026-12-27-f-earth-design.md
├── data-src/
│   ├── topology_anchors.json         # 必通海峡、必连地峡、可选运河、必保岛屿的精确经纬度线段/多边形锚点表（纳入版本控制）
│   └── fits/                         # 离线训练产出的确定性模型参数清单与校验摘要（.npz 大文件可按需生成或缓存）
├── tools/                            # 离线 GIS -> Factorio Noise 编译与打包工具链（Python 3）
│   ├── fetch_natural_earth.py        # 下载并校验 Natural Earth 1:10m CC0 矢量包（land, minor_islands, lakes, rivers）
│   ├── build_sdf.py                  # 16384×8192 二进周期栅格化、拓扑海峡/岛屿锚点强制修正、周期欧氏距离变换（Periodic EDT）
│   ├── fit_wavelets.py               # 多分辨率周期二进帐篷基函数拟合 + 必保岛屿/海峡残差精修补丁生成
│   ├── build_waterways.py            # 全球主干河流筛选、Douglas-Peucker 简化、空间 BVH 分块剪枝树与运河/渡口生成
│   ├── emit_lua.py                   # 将拟合模型确定性导出为平衡二叉树格式的纯数据 Lua 模块（单行 <= 120 字符，\z 续行）
│   └── package_mod.py                # 静态语法/局部变量数检查并打包生成标准 f-earth_<version>.zip
├── tests/                            # 自动化离线与 Factorio 2.1.24 无头引擎验证套件
│   ├── oracle_landmarks.json         # 全球陆海地标、岛屿、海峡、日界线连续性断言坐标集
│   ├── budgets.json                  # 编译耗时、生成文件体积、AST 节点与噪声寄存器复杂度上限表
│   ├── run_offline_checks.py         # 离线栅格保真度、岛屿保留率、海峡连通性与周期无接缝数学检查
│   └── run_headless_tests.py         # 调用本地 factorio/bin/x64/factorio 执行多配置创世、采样断言与旧存档固化回归测试
└── f-earth/                          # Factorio 2.1 模组本体根目录
    ├── info.json                     # name: "f-earth", factorio_version: "2.1", dependencies: ["base >= 2.1.0"]
    ├── thumbnail.png                 # 144×144 模组缩略图（由构建脚本从真实地球模型渲染生成）
    ├── settings.lua                  # 注册全部 Startup 模组设置项
    ├── data.lua                      # 加载世界参数推导、噪声表达式图、默认 nauvis 接管与便捷预设
    ├── data-final-fixes.lua          # 注册 out-of-map / water-shallow autoplace，巡检第三方模组防止精细 elevation 泄漏到 Entity 程序
    ├── control.lua                   # 仅含 on_init / on_surface_created 一次性参数固化与安全钳制提示，无任何周期事件
    ├── locale/
    │   ├── zh-CN/f-earth.cfg         # 简体中文本地化（设置名称、悬浮详细提示、比例尺换算说明、钳制提示）
    │   └── en/f-earth.cfg            # 英文本地化
    └── prototypes/
        ├── config.lua                # 零全局依赖的纯常量与预设坐标表（供 settings / data / control / Python 测试共用）
        ├── bounds.lua                # 出生点解析、四模式边界推导与百万格安全钳制纯函数（Data 与 Control 共用同一份数学逻辑）
        ├── presets.lua               # 可选便捷 Map Gen Presets（如“太平洋·塔斯马尼亚远征”、“大西洋·标准全球”等）
        ├── expressions/
        │   ├── params.lua            # 固化到每个存档的 11 个世界级标量命名噪声表达式
        │   ├── coords.lua            # (x, y) -> 球面经纬度 (lon, lat) -> 16384×8192 周期栅格坐标 (U, V) 及跨尺度亚像素微扰
        │   ├── elevation.lua         # 组合主海岸场、残差精修层、水系运河雕刻、出生点两级保障、Tile 尺度海拔传递函数与边界压制
        │   └── tiles_mask.lua        # 粗陆地场 starting_resources_lake_mask、out-of-map 非对称边界框、water-shallow 河流渡口
        └── generated/                # 由 tools/emit_lua.py 生成，严禁手工编辑
            ├── earth_coarse.lua      # ~300 项粗粒度全球陆地场（供 Entity 程序隔离使用）
            ├── earth_fine.lua        # ~10,000–13,000 项多分辨率周期帐篷主海岸场
            ├── earth_overlay.lua     # 紧凑局部残差精修层（确保狭窄海峡与关键岛屿 100% 还原）
            └── earth_waterways.lua   # BVH 分块剪枝的全球主干河流、人工运河与周期浅滩渡口表达式
```

---

## 4. `[待审查]` 模组设置详细规范（Startup Settings Specification）

所有设置均为 `setting_type = "startup"`，定义在 `f-earth/prototypes/config.lua` 并由 `settings.lua` 统一注册：

| Order | 设置 ID (`name`) | 类型 | 默认值 | 取值范围 / 允许值 | 详细行为说明 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `a-1` | `f-earth-cut-mode` | `string-setting` | `"pacific"` | `"pacific"`, `"atlantic"`, `"auto-symmetric"`, `"custom"` | **世界展开/裁切模式**：<br>• `pacific`：西经 `-30.0°`（大西洋中央纯海域）裁切，东经 `150.0°`（西太平洋/澳洲东岸）居中；<br>• `atlantic`：`180.0°`（国际日期变更线）裁切，本初子午线 `0.0°` 居中；<br>• `auto-symmetric`：自动切在 `出生经度 ± 180.0°`（地球正背面），左右严格对称；<br>• `custom`：按 `f-earth-custom-cut-lon` 指定的经度裁切。 |
| `a-2` | `f-earth-custom-cut-lon` | `double-setting` | `-30.0` | `[-180.0, 180.0]` | 仅在 `f-earth-cut-mode = "custom"` 时生效的自定义裁切经线（度）。 |
| `b-1` | `f-earth-spawn-preset` | `string-setting` | `"tasmania"` | 见表 4.1（含 `"custom"`） | **出生点快捷预设**：选具体地点时使用内置经纬度（均已校准在干爽陆地像素中心）；选 `"custom"` 时读取 `b-2` 与 `b-3`。 |
| `b-2` | `f-earth-spawn-lat` | `double-setting` | `23.13` | `[-85.0, 85.0]` | 自定义出生纬度（度，北纬为正、南纬为负；仅 `spawn-preset = "custom"` 时生效）。 |
| `b-3` | `f-earth-spawn-lon` | `double-setting` | `113.26` | `[-180.0, 180.0]` | 自定义出生经度（度，东经为正、西经为负；仅 `spawn-preset = "custom"` 时生效）。 |
| `c-1` | `f-earth-scale` | `double-setting` | `450.0` | `[30.0, 5500.0]` | **尺度变换（每度经纬度对应的格数 `tiles_per_degree`）**：连续浮点数，换算比例见表 4.2；超出引擎单轴 `±990,000` 格上限时自动安全钳制。 |
| `d-1` | `f-earth-lat-north` | `double-setting` | `85.0` | `[10.0, 90.0]` | 地图北界纬度（度）。默认 `85.0°` 略去北极点纯冰海边缘，可拉满至 `90.0°`。 |
| `d-2` | `f-earth-lat-south` | `double-setting` | `-60.0` | `[-90.0, -10.0]` | 地图南界纬度（度）。默认 `-60.0°` 裁去等距圆柱投影下横贯底部的南极洲巨型长条；设为 `-90.0°` 即可完整开放南极大陆。 |
| `e-1` | `f-earth-boundary-tile` | `string-setting` | `"out-of-map"` | `"out-of-map"`, `"deepwater"` | 世界矩形框外表现：默认 `out-of-map` 黑色不可通行硬边界（阻止区块与雷达向外无效扩张）；可选无尽深海。 |
| `e-2` | `f-earth-spawn-assist` | `bool-setting` | `true` | `true`, `false` | **出生点陆地与水源保障**：确保 `(0, 0)` 坠机点干地、海洋自定义坐标自动生成可容纳起始四矿的火山起始岛，并在纯内陆点生成起始锅炉小水塘。 |
| `e-3` | `f-earth-canals` | `bool-setting` | `true` | `true`, `false` | 是否默认凿通苏伊士、巴拿马、基尔、科林斯四大航运运河水道。 |
| `e-4` | `f-earth-river-fords` | `bool-setting` | `true` | `true`, `false` | 是否在雕刻出的主干大河上周期性生成可涉水通行（且仍可抽水）的 `water-shallow` 浅滩渡口，防止前期解锁填海料前被宽河锁死。 |

### 表 4.1：内置出生点快捷预设表（经离线栅格陆地校验）

| 预设键值 | 中文名 | 英文名 | 经度 `lon_0` | 纬度 `lat_0` | 地理战术特点 |
| :--- | :--- | :--- | ---: | ---: | :--- |
| `custom` | 自定义经纬度 | Custom Lat/Lon | *(读输入框)* | *(读输入框)* | 地球任意点自由开局 |
| `tasmania` | 塔斯马尼亚（澳洲东南孤岛） | Tasmania (Hobart) | `147.33` | `-42.88` | **太平洋模式水平正中心孤岛**，北渡巴斯海峡入澳洲、西北跳岛攻欧亚、东跨太平洋攻美洲 |
| `sydney` | 澳大利亚·悉尼 | Sydney, Australia | `151.00` | `-33.85` | 澳洲东南沿海大本营，太平洋模式正中轴 |
| `perth` | 澳大利亚·珀斯 | Perth, Australia | `116.05` | `-31.95` | 澳洲西海岸，面向印度洋与东南亚 |
| `pearl-river` | 中国·珠三角 | Pearl River Delta | `113.26` | `23.13` | 华南腹地连接南海跳岛与欧亚大陆桥 |
| `yangtze-delta` | 中国·长三角 | Yangtze River Delta | `120.90` | `31.15` | 东海与长江水系交汇枢纽 |
| `beijing` | 中国·华北平原 | North China (Beijing) | `116.40` | `39.90` | 北接西伯利亚与白令陆桥，南连中原 |
| `tokyo` | 日本·关东平原 | Tokyo, Japan | `139.55` | `35.85` | 东亚岛链开局，双向跨海扩张 |
| `singapore` | 马六甲·柔佛海峡南端 | Malay Peninsula Tip | `103.80` | `1.55` | 扼守太平洋与印度洋咽喉要道 |
| `london` | 英国·泰晤士河谷 | London, UK | `-0.45` | `51.50` | 欧洲西岸大岛开局，适合大西洋模式反攻欧陆与北美 |
| `paris` | 欧洲·巴黎盆地 | Paris Basin, France | `2.35` | `48.85` | 西欧平原核心，陆路四通八达 |
| `cairo` | 埃及·尼罗河三角洲 | Nile Delta (Cairo) | `31.15` | `30.10` | 亚非欧三大洲陆路十字路口 |
| `new-york` | 北美·哈德逊河口 | New York / Northeast US | `-74.15` | `40.75` | 北美东岸枢纽 |
| `san-francisco` | 北美·加州中央谷地 | California, USA | `-121.90` | `37.90` | 北美西岸面向太平洋中心 |
| `sao-paulo` | 南美·圣保罗高原 | São Paulo, Brazil | `-46.65` | `-23.55` | 南美大陆核心基地 |

*(注：构建管线 `tests/run_offline_checks.py` 会自动校验每一个预设点在 `16384×8192` 参考栅格上至少具有半径 3 像素的连续陆地支撑，若海岸线微调则自动吸附到最近内陆安全点。)*

### 表 4.2：尺度 `f-earth-scale` 直观比例尺参考（以全纬度 `-90° ~ +90°` 计；默认 `-60° ~ +85°` 高度为其 `80.6%`）

| `f-earth-scale`（格/度） | 对标参考 | 南北向 `1 格` 物理距离 | 全球总宽度（`360 × S`） | 全纬度总高度（`180 × S`） | 塔斯马尼亚岛东西宽（约 `3.2°`） |
| ---: | :--- | ---: | ---: | ---: | ---: |
| `45` | Terra Nauvis `scale = 1` | `2,471 m` | `16,200` 格 | `8,100` 格 | `~144` 格 |
| `270` | Terra Nauvis 默认 `scale = 6` | `412 m` | `97,200` 格 | `48,600` 格 | `~864` 格 |
| **`450`（默认）** | **适中大型全球图** | **`247 m`** | **`162,000` 格** | **`81,000` 格** | **`~1,440` 格** |
| `1,080` | Terra Nauvis 上限 `scale = 24` | `103 m` | `388,800` 格 | `194,400` 格 | `~3,456` 格 |
| `2,500` | 任意非对称出生点无钳制巨图 | `44.5 m` | `900,000` 格 | `450,000` 格 | `~8,000` 格 |
| **`5,500`（上限）** | **对称/澳洲太平洋居中极限巨图** | **`20.2 m`** | **`1,980,000` 格** | **`990,000` 格** | **`~17,600` 格** |

---

## 5. `[待审查]` 坐标映射、非对称裁切与安全钳制数学模型（Coordinate & Boundary Math）

此部分数学逻辑封装在纯函数模块 `f-earth/prototypes/bounds.lua` 中，供 Data 阶段与 Control 阶段 `on_init` 完全一致地调用。

### 5.1 输入归一化与防越界扩窗

1. 根据 `f-earth-spawn-preset` 解析出 $(\text{lon}_0, \text{lat}_0) \in [-180, 180] \times [-85, 85]$。
2. 有效南北纬度边界自动包纳出生点（保留至少 $1.0^\circ$ 余量，防止玩家设定的南北界把自己的出生点裁到地图黑边外）：
   $$\text{lat}_N = \min\!\big(90.0,\; \max(\text{user\_lat\_north},\; \text{lat}_0 + 1.0)\big)$$
   $$\text{lat}_S = \max\!\big(-90.0,\; \min(\text{user\_lat\_south},\; \text{lat}_0 - 1.0)\big)$$
   北向纬度跨度 $\Delta\text{lat}_N = \text{lat}_N - \text{lat}_0 > 0$，南向纬度跨度 $\Delta\text{lat}_S = \text{lat}_0 - \text{lat}_S > 0$。

### 5.2 四模式东西裁切跨度推导

1. 确定裁切经线 $\text{lon}_{\text{cut}}$：
   - `"pacific"`：$\text{lon}_{\text{cut}} = -30.0^\circ$
   - `"atlantic"`：$\text{lon}_{\text{cut}} = 180.0^\circ$
   - `"auto-symmetric"`：直接令 $\Delta\text{lon}_W = 180.0^\circ,\; \Delta\text{lon}_E = 180.0^\circ$（无需经由取模，消除浮点舍入误差）
   - `"custom"`：$\text{lon}_{\text{cut}} = \text{user\_custom\_cut\_lon}$
2. 对非对称模式（`"pacific"`, `"atlantic"`, `"custom"`），采用真数学正余数取模 $\operatorname{pmod}(a, m) = a - m \cdot \lfloor a / m \rfloor \in [0, m)$：
   $$\Delta\text{lon}_W = \operatorname{pmod}(\text{lon}_0 - \text{lon}_{\text{cut}},\; 360.0)$$
   - **边界退化保护**：若玩家恰好将出生经度设在裁切经线附近（$\Delta\text{lon}_W < 0.5^\circ$ 或 $\Delta\text{lon}_W > 359.5^\circ$），将其钳制到 $[0.5^\circ, 359.5^\circ]$，确保世界原点 `(0, 0)` 距离左右地图黑边至少有 $0.5 \cdot S$ 格（默认至少 225 格，最小尺度下也有 15 格以上，配合出生点保护不切碎基地），同时保持总跨度恒为 $360^\circ$：
     $$\Delta\text{lon}_W \leftarrow \operatorname{clamp}(\Delta\text{lon}_W,\; 0.5,\; 359.5), \qquad \Delta\text{lon}_E = 360.0 - \Delta\text{lon}_W$$

### 5.3 百万格引擎安全钳制与 Tile 边界框

Factorio 引擎坐标硬上限为 $\pm 1,000,000$ 格。取安全裕度 $M_{\max} = 990,000$ 格（留出 $10,000$ 格边界外视野/区块缓冲）：
$$D_{\max} = \max(\Delta\text{lon}_W,\; \Delta\text{lon}_E,\; \Delta\text{lat}_N,\; \Delta\text{lat}_S)$$
$$S_{\max} = \frac{990000.0}{D_{\max}}, \qquad S = \min(\text{user\_scale},\; S_{\max})$$

由此唯一确定世界矩形边界（Factorio 坐标系中 $+x$ 向东，$+y$ 向南）：
$$x_{\min} = \lfloor -\Delta\text{lon}_W \cdot S \rfloor, \qquad x_{\max} = \lceil +\Delta\text{lon}_E \cdot S \rceil$$
$$y_{\min} = \lfloor -\Delta\text{lat}_N \cdot S \rfloor, \qquad y_{\max} = \lceil +\Delta\text{lat}_S \cdot S \rceil$$

**典型场景验算（太平洋模式 `-30°W` + 塔斯马尼亚 `147.33°E, -42.88°S` + 默认南北界 `[-60°, +85°]`）**：
- $\Delta\text{lon}_W = \operatorname{pmod}(147.33 - (-30.0), 360) = 177.33^\circ$（向西经印度洋、欧亚、非洲直抵大西洋 `-30°W`）；
- $\Delta\text{lon}_E = 360.0 - 177.33 = 182.67^\circ$（向东经新西兰、太平洋、南北美洲直抵大西洋 `-30°W`）；
- $\Delta\text{lat}_N = 85.0 - (-42.88) = 127.88^\circ$（向北直抵北冰洋），$\Delta\text{lat}_S = -42.88 - (-60.0) = 17.12^\circ$（向南至南大洋）；
- 最大单侧跨度 $D_{\max} = 182.67^\circ \implies$ 最大安全尺度 **$S_{\max} = 990000 / 182.67 = 5,419.6\text{ 格/度}$**！
  - 在默认 `S = 450` 下：$x \in [-79799,\; +82202]$（总宽 `162,001` 格），$y \in [-57546,\; +7704]$（总高 `65,250` 格）；
  - 拉满 `S = 5419` 下：$x \in [-960952,\; +989890]$（**总宽 `1,950,842` 格 ≈ 195 万格！** 塔斯马尼亚本岛宽达 **1.7 万格**！）。

### 5.4 噪声表达式内的 2 的幂次周期栅格逆投影

为使多分辨率二进帐篷基函数（步长 $h_k = 2^k$）在经度 `360°` 周期环绕时**严格整除、零相位残差**，离线参考全球栅格定义为：
$$N_u = 16384 = 2^{14}\;\text{像素（覆盖 }360^\circ\text{，即 }45.511111\dots\text{ px/deg）}$$
$$N_v = 8192 = 2^{13}\;\text{像素（覆盖 }180^\circ\text{，即 }45.511111\dots\text{ px/deg）}$$

在 Factorio 噪声表达式中，对任意世界瓦片坐标 $(x, y)$：
1. **球面连续经纬度**：
   $$\text{lat}(y) = \text{fe\_lat0} - \frac{y}{\text{fe\_scale}}$$
   $$\text{lon}_{\text{raw}}(x) = \text{fe\_lon0} + \frac{x}{\text{fe\_scale}}$$
   $$\text{lon}(x) = \text{lon}_{\text{raw}}(x) - 360.0 \cdot \left\lfloor \frac{\text{lon}_{\text{raw}}(x) + 180.0}{360.0} \right\rfloor \in [-180.0, 180.0)$$
2. **周期栅格连续索引 $(U, V)$**（像素中心位于半整数，减 `0.5` 对齐整数节点）：
   $$U(x) = \frac{\text{lon}(x) + 180.0}{360.0} \cdot 16384.0 - 0.5 \in [-0.5,\; 16383.5)$$
   $$V(y) = \operatorname{clamp}\!\left(\frac{90.0 - \text{lat}(y)}{180.0} \cdot 8192.0 - 0.5,\; 0.0,\; 8191.0\right)$$
   > 注意：使用 `floor` 构造的周期折叠在 $\text{lon}_{\text{raw}} = \pm 180^\circ$（即国际日期变更线）处连续映射为 $U \to 16383.5 \equiv -0.5 \pmod{16384}$，彻底消除 C 语言 `%` 运算符在负数区间的符号翻转陷阱。

---

## 6. `[待审查]` 离线全球 `360° × 180°` 地理编译管线（Offline Compiler Pipeline）

### 6.1 数据获取与栅格化（`fetch_natural_earth.py` & `build_sdf.py`）

1. **数据源**：Natural Earth `1:10m` Physical Vectors（CC0 公共领域）：
   - `ne_10m_land.shp`（全球大陆与主要岛屿多边形）
   - `ne_10m_minor_islands.shp`（全球小型海岛与珊瑚礁多边形）
   - `ne_10m_lakes.shp`（全球内陆湖泊与内海多边形：保留 `scalerank <= 7` 或面积 $\ge 150\text{ km}^2$ 的真实湖泊，如里海、五大湖、贝加尔湖、维多利亚湖、坦噶尼喀湖、马拉维湖、巴尔喀什湖、咸海、青海湖、洞庭湖、鄱阳湖、太湖、琵琶湖等，将其从陆地掩码中挖除为水域）
   - `ne_10m_rivers_lake_centerlines.shp`（供 `build_waterways.py` 提取全球主干河流中心线）
2. **超采样抗锯齿栅格化**：先在 $2\times$ 分辨率（`32768 × 16384`）或直接矢量扫描线光栅化至 `16384 × 8192` 二值陆海掩码 `M[v, u]`（`1 = 陆地`，`0 = 水域`）。

### 6.2 拓扑海峡/地峡/岛屿锚点强制保护（`data-src/topology_anchors.json`）

在 `45.5 px/deg`（赤道约 `2.44 km/px`）栅格上，宽度 `< 3 km` 的著名海峡可能因像素量化粘连，微小战略海岛也可能缩成单像素。`build_sdf.py` 根据 `topology_anchors.json` 在计算距离场前执行确定性拓扑加固：
1. **必通海峡（Must-Open Straits，强制打通至少 `2~3 px` 宽的 4-连通水道）**：
   - 欧洲/地中海：直布罗陀海峡、英吉利海峡（多佛尔）、厄勒海峡与大贝尔特海峡（丹麦）、博斯普鲁斯海峡、达达尼尔海峡、墨西拿海峡、刻赤海峡；
   - 中东/非洲：曼德海峡、霍尔木兹海峡、莫桑比克海峡；
   - 亚洲/大洋洲：马六甲海峡、柔佛海峡、巽他海峡、龙目海峡、望加锡海峡、琼州海峡、台湾海峡、朝鲜/对马海峡、津轻海峡、宗谷海峡、间宫（鞑靼）海峡、保克海峡、托雷斯海峡、**巴斯海峡（澳洲大陆—塔斯马尼亚）**、**库克海峡（新西兰南北岛）**；
   - 美洲/极地：**白令海峡（跨越 `±180°` 周期边界检查！）**、麦哲伦海峡、德雷克海峡、佛罗里达海峡。
2. **必连自然地峡（Must-Bridge Isthmuses，在主海岸场强制保持至少 `3 px` 宽陆路连通，是否开凿运河交由 `earth_waterways.lua` 动态开关控制）**：
   - 苏伊士地峡、巴拿马地峡、科林斯地峡、佩雷科普地峡（克里米亚连接处）、基尔地峡。
3. **必保岛屿（Must-Keep Islands）**：
   - 自动扫描参考矢量中所有面积 $\ge 80\text{ km}^2$ 的岛屿多边形质心（外加显式点名清单：塔斯马尼亚、新西兰南北岛、日本四岛、冲绳、佐渡、台湾、海南、舟山、崇明、香港岛/大屿山、新加坡、斯里兰卡、安达曼-尼科巴、印尼及菲律宾主要群岛、夏威夷群岛、斐济、塔希提、不列颠、爱尔兰、冰岛、法罗、斯瓦尔巴、西西里、撒丁、科西嘉、克里特、罗得岛、塞浦路斯、马达加斯加、毛里求斯、留尼汪、古巴、伊斯帕尼奥拉、牙买加、波多黎各、巴哈马主要岛屿、纽芬兰、爱德华王子岛、温哥华岛、夏洛特皇后群岛、阿留申主要岛链、火地岛、福克兰/马尔维纳斯、南乔治亚等），保证每个岛屿在 `M[v, u]` 中至少拥有一个 `2×2` 的 4-连通陆地块。

### 6.3 经度周期欧氏有向距离场（Periodic Signed Distance Field）

- 对二值掩码 `M[v, u]` 在水平方向拼接左右各 `512 px` 的**循环填充带（Circular Wrap Padding）**，用 `scipy.ndimage.distance_transform_edt` 计算精确欧氏有向距离：
  $$\operatorname{SDF}[v, u] = d_{\text{to\_water}}[v, u] - d_{\text{to\_land}}[v, u] \quad (\text{陆地 }> 0,\;\text{水域 }< 0,\;\text{单位：参考像素})$$
- 裁剪掉左右填充带后，`SDF[:, 0]` 与 `SDF[:, 16383]` 在 `±180°` 日界线两侧严格满足周期连续性。
- 构造平滑软饱和回归目标场：
  $$Y[v, u] = 4.0 \cdot \tanh\!\left(\frac{\operatorname{SDF}[v, u]}{4.0}\right) \in (-4.0,\; +4.0)$$

### 6.4 多分辨率周期二进帐篷基函数拟合 + 残差精修层（`fit_wavelets.py`）

1. **基函数族定义**：
   在二进层级 $k \in \{0, 1, \dots, 10\}$ 上，步长 $h_k = 2^k$，水平周期节点数 $M_k = 16384 / 2^k = 2^{14-k}$，垂直节点数 $N_k = 8192 / 2^k + 1$。
   一维帐篷核 $T(t) = \max(0,\; 1 - |t|)$：
   - 垂直因子（非周期）：$v_{k, j}(V) = T(V / h_k - j)$，$j \in \{0, \dots, N_k - 1\}$；
   - 水平因子（严格 `16384` 周期）：令 $U_k = (U \bmod 16384) / h_k \in [0, M_k)$：
     - 对内部节点 $i \in \{1, \dots, M_k - 2\}$：$u_{k, i}(U) = T(U_k - i)$（支撑集 $[i-1, i+1] \subset [0, M_k]$，无需周期折叠，仅需一次 `abs` 与 `max`！）；
     - 仅对跨越日界线的边界节点 $i = 0$：$u_{k, 0}(U) = \max\!\big(0,\; 1 - \min(U_k,\; M_k - U_k)\big)$！
   > 这就是采用 $N_u = 16384 = 2^{14}$ 网格的巨大优势：在每一层二进网格上，99.9% 的水平因子都是最简 `max(0, 1 - abs(U_k - i))`，只有 $i=0$ 一列因子带周期距离折叠，就能实现**全球 `360°` 零误差周期闭合**！
2. **两阶段分层拟合**：
   - **粗粒度陆地场（`earth_coarse.lua`）**：仅在粗层 $k \in \{6, 7, 8, 9, 10\}$ 上通过贪心正交匹配追踪 / 带权最小二乘选取 **320 项** 基函数，专门服务于 Entity 噪声程序的 `starting_resources_lake_mask`（保证所有大陆与大型岛屿起始矿定位准确，Lua 文件体积 `< 30 KB`）。
   - **主精细海岸场（`earth_fine.lua`）**：在全层级 $k \in \{0, \dots, 10\}$ 上以海岸带（$|\operatorname{SDF}| \le 6\text{ px}$）高权重 + 单侧分类间隔铰链损失（Hinge Margin Loss，确保陆地 $> +0.5$、海洋 $< -0.5$）迭代增长至 **10,000～12,000 项** 并以 L-BFGS / 共轭梯度联合重拟合权重。
   - **拓扑残差精修层（`earth_overlay.lua`）**：在 `earth_fine` 评估完毕后，自动扫描：
     1. 所有“必保岛屿”中模型预测值 $< +0.6$ 的陆地像素；
     2. 所有“必通海峡”水道中心线上模型预测值 $> -0.6$ 的水域像素；
     3. 海岸线上任何产生 $> 2.5\text{ px}$ 拓扑粘连或断裂的局部连通分量；
     在残差像素处放置稀疏的 $k \in \{0, 1, 2\}$ 局部修正帐篷（上限 `2,500` 项），通过 `min(max(fine, land_patch), water_carve)` 或线性叠加直接修正，**在不引入任何运行时 `on_chunk_generated` 脚本的前提下，100% 通过所有海峡与岛屿拓扑断言**！

### 6.5 空间 BVH 剪枝的全球主干水系与运河编译器（`build_waterways.py`）

为什么不能把全球几千条河段直接写成扁平 `min(...)`？因为扁平求值会让每个瓦片计算几千次点到线段距离。我们采用 **空间网格/层次包围盒（BVH `if` 剪枝树）**：
1. **水系选取**：
   - 从 `ne_10m_rivers_lake_centerlines` 提取 `scalerank <= 4`（全球约 45～60 条主干大河水系，覆盖所有大洲代表性江河，包括澳大利亚墨累-达令河系、欧亚美非全部大江大河），用 Douglas-Peucker 算法按容差 `0.06°` 简化为紧凑折线段集（约 `800 ~ 1,200` 条折线段，总段数严控在预算内）。
   - 单独构建 4 条可控人工运河折线（苏伊士运河、巴拿马运河、基尔运河、科林斯运河），受命名开关 `fe_canals_on` 控制。
2. **BVH 空间剪枝表达式**：
   - 将全球经纬度划分为层次矩形包围盒（外层按 $30^\circ \times 30^\circ$ 分块，内层按 $10^\circ \times 10^\circ$ 子块，包围盒向外扩张最大河宽裕度）：
     `if((lon >= lon1) & (lon <= lon2) & (lat >= lat1) & (lat <= lat2), subtree_dist, inf)`
     *(在 Factorio 噪声表达式中用 `min(lon - lon1, lon2 - lon, lat - lat1, lat2 - lat) >= 0` 实现无布尔运算符的高效矩形测试！)*
   - Factorio C++ 噪声虚拟机的 `if(cond, then, else)` 对整块 Chunk 常量区间或分支做短路求值——海洋和无大河区块在顶层即直接返回 `inf`，有河区块平均只需计算 3～8 条邻近折线段的点到线段距离！
3. **自适应河宽与周期浅滩渡口**：
   - 设某河段中心线在参考像素坐标系下的距离为 $d_{\text{river\_px}}$，换算为瓦片距离 $d_{\text{river\_tiles}} = d_{\text{river\_px}} \cdot (S / 45.5111)$。
   - 目标半河宽（单位：Tile）：$r_{\text{tiles}}(S) = \operatorname{clamp}\!\big(w_{\text{rank}} \cdot (S / 270.0)^{0.75},\; 1.5,\; 24.0\big)$（小尺度下保底至少 `3` 格宽不断流，百万格极大尺度下上限 `48` 格宽大江，不会无限膨胀吞没沿岸平原）。
   - **浅滩渡口（`water-shallow`）**：当 `fe_fords_on > 0.5` 时，利用沿河弧长或空间周期噪声每隔约 `180 ~ 320` 格生成一段宽约 `4 ~ 6` 格的浅滩掩码 `fe_river_ford_mask > 0`（此处将水深限制在浅滩区间并激活 `water-shallow` tile autoplace，玩家与载具可涉水过河，抽水泵仍可正常抽水）。

---

## 7. `[待审查]` Factorio 2.1.24 原型层与噪声程序架构（Prototype & Noise Architecture）

### 7.1 11 个存档固化标量参数（`prototypes/expressions/params.lua`）

定义以下 11 个 `type = "noise-expression"` 原型，其默认 `expression` 为当前 `settings.startup` 通过 `bounds.lua` 算出的十进制常量字符串：
- `fe_lon0`, `fe_lat0`：出生点经纬度（度）
- `fe_scale`：经安全钳制后的实际尺度 $S$（格/度）
- `fe_xmin`, `fe_xmax`, `fe_ymin`, `fe_ymax`：推导出的世界矩形四边界（格）
- `fe_use_oom`：`1`（框外为 `out-of-map`）或 `0`（框外为 `deepwater`）
- `fe_spawn_assist`：`1` 或 `0`
- `fe_canals_on`：`1` 或 `0`
- `fe_fords_on`：`1` 或 `0`

### 7.2 跨尺度自然海岸微扰与海拔合成（`coords.lua` & `elevation.lua`）

1. **跨尺度亚像素海岸微扰（Sub-pixel Coast Warp）**：
   - 在 `S = 5500` 格/度下，`1` 个参考像素等于 `120.8` 格；若直接对双线性帐篷求值，放大看海岸线会呈现百格级的折线段。
   - 我们在喂入 `earth_fine` 的 `(U_w, V_w)` 上叠加两层零均值 `basis_noise` 微扰：
     - 中尺度海湾微扰（随参考像素固定波长 `2.5 px`，振幅 `0.22 px`）；
     - 瓦片级礁石细节微扰（固定世界波长 `24` 格与 `8` 格，振幅折算为 `min(0.18, 3.5 / (fe_scale / 45.5111))` 参考像素，仅在 `fe_scale > 180` 时平滑渐入）；
   - 微扰总振幅严格 $< 0.38\text{ px}$，既彻底消除了超高倍率下的像素折线感，又绝不会堵死宽度 $\ge 2\text{ px}$ 的必通海峡！
   - `earth_coarse` 始终读取未微扰的平直 `(U, V)`，确保微扰开销仅存在于 Tile 程序。

2. **以“格（Tile）”为单位的海拔传递函数（对齐 Factorio 2.1.24 原版阈值）**：
   根据我们在 `factorio/data/base/prototypes/tile/tiles.lua` 中核实的原版规则：
   - `water`：`water_base(0, 100)`（`elevation <= 0` 时生效，`-1` 处达满分 `100`）；
   - `deepwater`：`water_base(-2, 200)`（`elevation <= -2` 时生效，`-2.5` 处达 `100` 追平 `water`，`-3` 处达 `200` 胜出）；
   - `sand-1` 沙滩带：`tiles.lua:1711` 在 `elevation ∈ [-1.5, +1.5]` 且 `aux >= 0.5` 时抬升沙滩权重。

   设合成后的海岸有向距离（已合并 `earth_fine`、`earth_overlay` 并转换为**瓦片单位**）为 $d_{\text{coast\_tiles}} = c_{\text{px}} \cdot (\text{fe\_scale} / 45.511111)$：
   $$E_{\text{land\_sea}} = \begin{cases}
     0.25 + 0.55 \cdot d_{\text{coast\_tiles}}, & 0 < d_{\text{coast\_tiles}} \le 3.0 \quad (\text{生成 } 2\text{--}3 \text{ 格自然沙滩带 } E \in (0.25, 1.9]) \\
     1.90 + 18.0 \cdot \tanh\!\left(\dfrac{d_{\text{coast\_tiles}} - 3.0}{40.0}\right), & d_{\text{coast\_tiles}} > 3.0 \quad (\text{内陆平滑升至 } +20) \\
     -0.25 + 0.65 \cdot d_{\text{coast\_tiles}}, & -3.0 \le d_{\text{coast\_tiles}} \le 0 \quad (\text{恒定 } 3 \text{ 格宽近岸浅水架 } E \in [-2.2, -0.25]) \\
     -2.20 + 0.80 \cdot (d_{\text{coast\_tiles}} + 3.0), & d_{\text{coast\_tiles}} < -3.0 \quad (\text{远洋迅速降至深海 } E < -3)
   \end{cases}$$
   随后合入大河与运河雕刻层 $E_{\text{waterways}}$（河道中心海拔压至 `-1.6` 浅水或 `-2.8` 深水主航道，渡口处钳制在 `-0.8` 并由 `water-shallow` 覆盖）。

3. **出生点两级保障（严格对齐 `noise-functions.lua:200` 起始矿环形区 `40 < distance < 150`）**：
   当 `fe_spawn_assist > 0.5` 时：
   - **判断出生点基底性质**：在粗陆地场 `earth_coarse` 上联合采样原点及半径 90 格十字点，或直接构造噪声边缘的起始岛保底场：
     - **坠机核心干地（`distance <= 32`）**：强制海拔下限为 $+2.5$（确保无论是否恰好刷在长江/尼罗河中心线上，飞船残骸与玩家脚下 32 格内绝对干爽）。
     - **海洋/极小珊瑚礁开局自动火山起始岛（带噪半径 `~128` 格）**：定义带多倍频海岸扰动的起始岛场 $E_{\text{starter\_island}} = 6.0 - 0.05 \cdot \big(\text{distance} + 18 \cdot \text{basis\_noise}(x/32, y/32)\big)$，当且仅当原点周围自然陆地不足（或直接与 `E_land_sea` 在小半径内平滑融合，仅在 `E_land_sea < 0` 的海域托起半径 ~120 格的自然海岛，而在本身就是大陆的地方因 `E_land_sea > 0` 不改变任何内陆轮廓！）：
       - 关键效果：在塔斯马尼亚或欧亚大陆出生时，大陆原本就是陆地，地形毫发无损；若玩家自定义经纬度填在太平洋正中央 `(0°, -160°)`，会自动浮出一座半径约 `115~135` 格的自然海岸火山岛，恰好完美覆盖原版 `40 < distance < 150` 起始四矿生成环，**铁、铜、煤、石四矿 100% 齐全**！
     - **内陆沙漠起始取水小湖**：在偏离原点 `(x - 42, y - 12)` 处雕刻一个带噪半径约 `9` 格的起始小水塘（距离原点约 `33 ~ 51` 格，避开 `(0, 0)` 坠机点且不吞没整个起始矿环），确保在撒哈拉或澳洲内陆腹地 `S = 5000` 开局时，步行 40 格即有蒸汽发电水源。

4. **矩形外边界压制与 `out-of-map` 注入**：
   - 定义世界框内有向边距：`fe_d_box = min(x - fe_xmin, fe_xmax - x, y - fe_ymin, fe_ymax - y)`（框内 $\ge 0$，框外 $< 0$）。
   - 最终海拔：`fe_elevation_earth = if(fe_d_box < 0, -50, max(-30, E_composed))`（当框外为 `deepwater` 模式时，在 `0 <= fe_d_box < 2` 留 2 格 `-1.2` 浅水过渡圈以符合 Factorio 水面贴图规则；当框外为 `out-of-map` 模式时，`out-of-map` 砖直接以 `inf` 权重覆盖所有框外瓦片，同时 `-50` 的海拔使框外绝不生成任何陆地实体、矿脉或虫巢）。
   - 起始矿粗掩码：`fe_starting_lake_mask = if(fe_d_box < 0, 0, clamp(max(earth_coarse_elev, starter_island_mask), 0, 1))`。

### 7.3 默认 `nauvis` 接管与第三方模组防火墙（`data.lua` & `data-final-fixes.lua`）

1. **接管默认 `nauvis`**：
   - 修改 `data.raw["noise-expression"]["elevation"].expression = "fe_elevation_earth"`；
   - 修改 `data.raw["noise-expression"]["starting_resources_lake_mask"].expression = "fe_starting_lake_mask"`；
   - 同时为 `fe_elevation_earth` 标注 `intended_property = "elevation"`，使玩家在新建游戏地形下拉框（Map type）里也能显式看到并选择 `F-Earth (World Map)`，而 `Default`、`Rail world`、`Death world`、`Rich resources`、`Marathon` 等所有未覆写 `elevation` 的模式开箱即默认生效（`Island` 与 `Ribbon world` 因自身显式指定了 `elevation_island` / `elevation_lakes`，仍保留给想玩小岛/条带图的玩家）。
2. **`out-of-map` 与 `water-shallow` 注册（`data-final-fixes.lua`）**：
   - 为 `data.raw.tile["out-of-map"]` 设置 `autoplace = { probability_expression = "if((fe_use_oom > 0.5) * (fe_d_box < 0), inf, -inf)" }`；
   - 为 `data.raw.tile["water-shallow"]` 追加河流浅滩渡口 autoplace（若其他模组已给 `water-shallow` 定义了 `autoplace`，则用 `max(existing, fe_ford_prob)` 无损合并！）；
   - 确保 `data.raw.planet.nauvis.map_gen_settings.autoplace_settings.tile.settings` 中包含 `["out-of-map"] = {}` 与 `["water-shallow"] = {}`。
3. **Entity / Cliff 复杂度防火墙巡检（`data-final-fixes.lua`）**：
   - 在原版 `base` 2.1.24 中（已源码核实），没有任何 Entity、Tree、Rock、Cliff 或 Decorative 直接读取 `elevation`。
   - 若同时加载了第三方生态/星球整合模组（如 `alien-biomes` 或 `Everything on Nauvis`），`data-final-fixes.lua` 会扫描所有非 Tile 原型（`entity`, `tree`, `simple-entity`, `resource`, `turret`, `unit-spawner`, `decorative`）的 `autoplace` 表达式及引用的命名噪声表达式：若发现有非 Tile 链路直接引用了 `elevation`，自动在该非 Tile 副本中将 `elevation` 重绑定到轻量的 `fe_elevation_coarse`（仅 ~320 项），彻底杜绝第三方模组把上万项精细海岸树拖进 Entity 噪声编译器！

### 7.4 零运行时开销存档固化（`control.lua`）

`control.lua` **不注册** `on_tick`、**不注册** `on_chunk_generated`，仅监听两个一次性生命周期事件：
1. `script.on_init`（及 `on_surface_created` 当 surface 为 `"nauvis"` 时）：
   - 读取当前 `settings.startup`，调用 `bounds.compute(...)` 得出 11 个 `fe_*` 数值；
   - 读取 `local mgs = nauvis.map_gen_settings`：若 `mgs.property_expression_names["fe_scale"]` 尚未写入，则将 11 个 `fe_*` 键值作为数字字符串写入 `mgs.property_expression_names` 并赋回 `nauvis.map_gen_settings = mgs`；
   - 若本次触发了百万格安全钳制（`actual_scale < requested_scale`），在 `on_player_created` 向首位进入游戏的玩家发送一条本地化提示：`[F-Earth] 当前非对称跨度下请求尺度 X 格/度超出引擎百万格上限，已自动安全调整为 Y 格/度（世界尺寸 W × H 格）。`

---

## 8. `[待审查]` 性能预算与全矩阵验收标准（Budgets & Verification Plan）

### 8.1 量化工程预算（`tests/budgets.json`）

| 指标项 | 目标上限 / 准入红线 |
| :--- | :--- |
| 打包后模组体积 `f-earth_<version>.zip` | `<= 3.5 MB`（纯文本平衡表达式高压缩率，轻巧易分发） |
| 单个 Lua 函数局部变量数 | `<= 150`（远低于 Lua VM `200` 局部变量硬限制） |
| 生成 Lua 单行最大字符数 | `<= 120` 列（长表达式统一使用 `\z` 续行，不使用 `..` 字符串拼接） |
| 离线 `16384 × 8192` 全球陆海分类一致率 | `>= 99.3%`（薄水河道除外） |
| 必保岛屿存在率 & 必通海峡贯通率 | **`100%`**（所有 `topology_anchors.json` 名录零漏岛、零堵死海峡） |
| 本地 Factorio 2.1.24 `--create` 创世总耗时 | `<= 10.0 秒`（含原型加载 + Tile/Entity/Cliff 噪声程序编译 + 初始区块生成） |
| 运行时脚本耗时（`on_tick` / `on_chunk_generated`） | **`0.000 ms`**（无运行时事件处理器） |

### 8.2 本地 Factorio 2.1.24 无头引擎实测矩阵（`tests/run_headless_tests.py`）

使用 `~/F-Earth/factorio/bin/x64/factorio` 执行端到端实测验证：

1. **全球地标与日界线零接缝探针测试**：
   - 在无头模式下运行探针脚本调用 `nauvis.calculate_tile_properties({"elevation"}, pts)` 与 `nauvis.get_tile(x, y)`：
   - 核验七大洲核心点、30 个必保岛屿（塔斯马尼亚、新西兰南北岛、日本本州/北海道、台湾、海南、不列颠、爱尔兰、冰岛、马达加斯加、斯里兰卡、古巴、火地岛等）均为陆地（`elevation > 0`）；
   - 核验 20 个必通海峡（白令、巴斯、库克、马六甲、直布罗陀、英吉利、丹麦、博斯普鲁斯、津轻、台湾海峡等）及开启 `canals` 时的苏伊士/巴拿马运河中心点均为连通水域（`elevation < 0`）；
   - **太平洋模式跨日界线连续性断言**：在北太平洋、赤道太平洋、南太平洋及白令海峡沿经度 `+179.5° -> +179.9° -> 180.0° -> -179.9° -> -179.5°` 密集采样，验证 `elevation` 一阶连续、无突变断墙或缝隙。
2. **四模式非对称边界与 `out-of-map` 精度测试**：
   - 分别测试：
     - `pacific` + `tasmania`（`S = 450` 及 `S = 5400` 极限巨图）；
     - `atlantic` + `london`（`S = 450`）；
     - `auto-symmetric` + `pearl-river`（`S = 1000`）；
     - `custom (cut = 60°E)` + `new-york` + 开启完整南极洲 `lat_south = -90°`；
     - 非对称极端钳制用例：`pacific` + `london (lon = -0.45°, Δlon_E = 329.55°)` + 请求 `S = 5500`（验证自动钳制至 `S ≈ 3004.1`，$x_{\max} \approx +990,000$ 不崩溃）。
   - 在每个用例的 `[x_min, x_max] × [y_min, y_max]` 四条边内外各偏移 `±2` 格生成区块，验证框内为正常地形、框外 100% 为 `out-of-map` 且框外实体数为 `0`。
3. **三类极端出生点可玩性实测**：
   - **海岛开局**（塔斯马尼亚）：`(0, 0)` 干爽陆地，`150` 格内完整生成铁、铜、煤、石四片起始矿，巴斯海峡隔海相望澳洲大陆；
   - **纯内陆腹地开局**（自定义撒哈拉沙漠中心 `23°N, 12°E` 或中亚腹地，`S = 3000`）：`150` 格内四矿齐全，且 `60` 格内存在可用的起始小水塘（`water` tile 数量 `>= 50`）；
   - **纯深海自定义坐标开局**（自定义南太平洋中心 `-25°S, -135°W`）：自动浮出自然轮廓火山起始岛，**`40 < distance < 150` 环形区内铁、铜、煤、石四种资源实体数量均 `> 0`**。
4. **存档终身固化回归测试**：
   - 以 `tasmania + S = 450` 创建存档 `save1.zip`；随后修改 Startup 设置为 `london + S = 1200 + atlantic` 并加载 `save1.zip`，强制生成远方新区块，验证新生成区块依然严格遵循 `tasmania + S = 450 + pacific` 的坐标系与边界。

---

## 9. 分阶段实施路线图（Implementation Roadmap — 待批准后执行）

1. **阶段 M1：仓库底座、开源致谢文档与 Natural Earth 周期 SDF 管线**
   - 建立 `LICENSE`（GPLv3）、`NOTICE.md`、`data-src/topology_anchors.json`；完成 `fetch_natural_earth.py` 与 `build_sdf.py`，输出并通过离线拓扑连通性检查（100% 必保岛屿与必通海峡）。
2. **阶段 M2：多分辨率 `16384×8192` 周期帐篷小波拟合与残差精修器**
   - 实现 `fit_wavelets.py` 与 `emit_lua.py`，生成 `earth_coarse.lua`、`earth_fine.lua`、`earth_overlay.lua`，通过离线分类一致率（`>= 99.3%`）与日界线零接缝检查。
3. **阶段 M3：BVH 全球主干水系、运河与浅滩渡口编译器**
   - 实现 `build_waterways.py`，导出带空间包围盒剪枝的 `earth_waterways.lua`。
4. **阶段 M4：Factorio 2.1 模组原型层、四模式边界推导与存档固化**
   - 实现 `f-earth/` 下全部 Lua 模块、双语本地化与模组缩略图渲染。
5. **阶段 M5：Factorio 2.1.24 无头引擎全矩阵实测与打包验收**
   - 运行 `tests/run_headless_tests.py` 跑通第 8.2 节全部无头测试矩阵，核验 `budgets.json` 性能指标，产出最终可直接放入 `mods/` 游玩的 `f-earth_0.1.0.zip`。
