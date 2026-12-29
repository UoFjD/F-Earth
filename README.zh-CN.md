# F-Earth 原生矢量地球

[English](README.md) | **简体中文**

[下载 F-Earth 0.4.9](https://github.com/UoFjD/F-Earth/releases/download/v0.4.9/f-earth_0.4.9.zip) | [更新说明与校验值](https://github.com/UoFjD/F-Earth/releases/tag/v0.4.9) | [107 个出生地点](docs/research/atlas.md#出生地点)

在 **Factorio 2.1** 里把工厂建到地球上。从塔斯马尼亚起步，规划一条通往澳洲大陆的跨海线路，沿尼罗河一路向北抵达地中海，或穿过阿尔卑斯山铺设铁路。F-Earth 直接在新地星生成地形，开局前就能预览地图。

| 阿尔卑斯山 | 尼罗河三角洲与苏伊士运河 | 冰岛的 Bárðarbunga 火山 |
|:---:|:---:|:---:|
| ![意大利北部沿山脊延伸的雪线](docs/research/biomes/alps.png) | ![尼罗河三角洲和连接地中海、红海的运河](docs/research/biomes/red-sea.png) | ![冰岛雪地中的火山岩](docs/research/thermal/ice.png) |

*启用 Alien Biomes 的实机预览。前两张来自 0.4.1，第三张来自 0.4.3。为便于看清地貌，预览中隐藏了矿区和敌巢。*

## 安装与建图

支持 **Factorio 2.1 系列，最低版本为 2.1.24**。仅安装本体即可游玩。Space Age 和 Alien Biomes 都是可选项。安装包已包含地图数据，无需安装 Terra Nauvis。

1. 将 [`f-earth_0.4.9.zip`](https://github.com/UoFjD/F-Earth/releases/download/v0.4.9/f-earth_0.4.9.zip) 原样放进 Factorio 的 `mods` 目录，**无需解压**。启用 F-Earth，**新建地图**。不提供旧存档迁移。
2. 在地图生成器顶部选 **F-Earth(太平洋中心)** 或 **F-Earth(大西洋中心)**。默认开局为太平洋中心、塔斯马尼亚、450 格/度。
3. 打开 **地貌设定**，选择 **地图比例尺** 和 **出生区域**。11 个区域各有一行，只有选中的区域生效。例如，想在大阪开局，先将 **出生区域** 设为 **东亚**，再把 **东亚** 一行改为 **大阪**。
4. 确认地图预览后再开局。联机时，主机地图会保存出生地、比例尺和种子。各端同步游戏版本、模组版本及启动设置即可，无需逐人设置出生地。

[中文建图菜单](docs/research/atlas/start-menu-zh.png) | [大阪开局预览](docs/research/atlas/osaka-preview.png)

## 选择出生地点

可以从[固定地点](docs/research/atlas.md#出生地点)中挑选，也可以用以下三种方式随机开局。更换地图种子即可重抽，固定地点的坐标不随种子变化。

| 想在哪里开局 | 如何选择 |
|---|---|
| 指定区域内的任一候选地点 | 先选 **出生区域**，再在对应的区域行选择 **区内随机** |
| 全部 107 个地点中的任意一个 | 将 **出生区域** 设为 **全球随机地点** |
| 不受固定地点表限制的一处陆地 | 将 **出生区域** 设为 **全球随机陆地**。种子会在 192 个预先筛选的陆地区域中选区并确定位置。 |

**比例尺** 提供 30、90、150、270、450、600、900、1800、2700、5500 格/度十档。数值越大，地物间距离越远。超出引擎限制时，F-Earth 会自动调整比例尺并在玩家加入时提示。地图尽头是黑边，无法从另一侧绕回。

**出生保障** 始终开启，提供核心干地和取水塘。小尺度下，补陆可能封住邻近水道。想保留博斯普鲁斯海峡或巴拿马运河，可以试试 **东色雷斯** 或 **巴拿马西部**，并查看开局预览。

## 地理与玩法

- **水系。** 主干河道沿途留有浅滩渡口。苏伊士、巴拿马、基尔和科林斯四条运河连接两侧水域。[颜色较浅的近岸水带](docs/research/shelf.md)目标宽度为 5–10 格，随海岸扰动变化，仍然阻挡行人和车辆。
- **气候与山地。** 多年气温和降水影响地表与树木。悬崖沿山脊分布，途中留有山口。
- **资源。** 铁、铜、煤、原油和铀在入选产地附近有加成。常规矿斑、石料和原版资源滑杆保留。现实记录覆盖不均，游戏里的资源量不代表实际储量。

### 可选的 Alien Biomes

新建地图之前，启用 [Alien Biomes](https://mods.factorio.com/mod/alien-biomes) **0.8.1 或更高版本** 及其[图形依赖](https://mods.factorio.com/mod/alien-biomes-graphics)。若启用的 Alien Biomes 版本过低，Factorio 会禁用 F-Earth。

Alien Biomes 增加冰雪、彩色沙地和更多树种。地表沿山脊降温形成雪线。水系由 F-Earth 控制，地球上不会叠加 Alien Biomes 的随机河流和泥水洼。入选的 80 处火山从黑色火山岩向高热中心过渡。只装本体时使用深色泥地和红色荒漠。火山只改变地表，不会喷发，也不能抽取熔岩。

[群系实机预览](docs/research/alien-biomes.md) | [火山与雪线](docs/research/thermal.md) | [近岸水色](docs/research/shelf.md)

## 0.4.9 性能实测

同机测试中，F-Earth 的扩图速度比 Terra Nauvis 1.3.0 快 **40.3%**，装上 Alien Biomes（AB）后快 **39.8%**。装 AB 时，F-Earth 和原版的扩图速度基本持平，启动至建图完成并退出多用 0.504 秒。

| 配置 | 引擎就绪 | 启动至建图退出 | 预览渲染 | 区块/秒 |
|---|---:|---:|---:|---:|
| 原版 | 0.257 秒 | 0.915 秒 | 0.030 秒 | 866.9 |
| Terra Nauvis | 9.472 秒 | 10.695 秒 | 0.315 秒 | 590.1 |
| **F-Earth** | 0.558 秒 | 1.368 秒 | 0.159 秒 | **827.8** |
| 原版 + AB | 0.480 秒 | 1.217 秒 | 0.109 秒 | 759.6 |
| Terra Nauvis + AB | 10.008 秒 | 11.396 秒 | 0.363 秒 | 543.9 |
| **F-Earth + AB** | 0.802 秒 | 1.721 秒 | 0.210 秒 | **760.4** |

Linux，i9-13900H，Factorio 2.1.24 无头版，种子 42。两款地球模组均选大西洋中心、伦敦、270 格/度。AB 为 0.8.1，Graphics 为 0.8.0。引擎就绪、建图退出和 512 × 512 预览渲染各取一次计时。建图总时间包含引擎初始化。扩图每轮请求 648 个区块，预热后取三轮中位数，计入引擎额外生成的外围区块。

[逐轮计时与安装包校验值](docs/research/release-0.4.9.json) | [扩图测量脚本](tests/m2/benchmark.lua) | [0.4.6 历史对照](docs/research/ab-comparison.md)

## 构建

在 Python 3.13 虚拟环境中，从仓库根目录执行以下命令。首次构建加 `--fetch`，下载缺少的全球数据并验证 SHA-256。之后可以省略该参数，从本地缓存离线重建。

```sh
python -m pip install -r tools/requirements.txt
python tools/package_mod.py --data data-src/cache --out-dir dist/atlas --fetch
```

默认 Atlas 构建输出 `dist/atlas/f-earth_0.4.9.zip`。[0.4.9](atlas/changelog.txt) 更新了许可与源码说明，地图生成逻辑与 0.4.8 完全一致。执行 `python -m unittest discover -s tests` 运行 Python 测试。

开发对照可用 `--profile atlas-cells` 复现 [0.4.5 的内联索引](docs/research/cells.md)，或用 `--profile atlas-vertices` 复现 [0.4.4 的端点配对](docs/research/shore-study.md)。[打包脚本](tools/package_mod.py)还支持早期的[矢量海岸](docs/research/optimized.md)、[混合模型](docs/research/m2.md)和 [M1 原型](docs/research/m1-verification.md)。分层成本测量在独立的临时测试模组内执行。

[工程设计](docs/ryugi/specs/2026-12-27-f-earth-design.md) | [地图生成与联机验证](docs/research/atlas.md#建图和联机验证)

## 许可与致谢

F-Earth 模组及构建工具采用 [GNU GPL 第 3 版](LICENSE)（`GPL-3.0-only`）。项目于 2026-12-28 提取并改写了 Jake Mismas 的 [Terra Nauvis 1.3.0](https://github.com/jakemismas/factorio-terra-nauvis/tree/v1.3.0) 中的线段距离、数值导出和归并代码。地理数据独立获取，沿用各自条款。详见[许可说明](NOTICE.md)与[图层来源](data-src/NOTICE-atlas.md)。

## 发布元数据

[打包脚本](tools/package_mod.py)以 [`f-earth/info.json`](f-earth/info.json) 为模板，按 [Factorio 模组格式](https://lua-api.factorio.com/latest/auxiliary/mod-structure.html) 写入发行版本和可选依赖。0.4.9 安装包指定 `factorio_version` 为 `2.1`，依赖为 `base >= 2.1.24` 和 `? alien-biomes >= 0.8.1`。本体 2.1.24 和 Space Age 2.1.25 分别在启用和停用 Alien Biomes 0.8.1（Graphics 0.8.0）时验证建图，四种组合均通过。

将[同版本源码包](https://github.com/UoFjD/F-Earth/releases/download/v0.4.9/f-earth_0.4.9-source.tar.gz)与安装包一同提供，或在下载处标明源码的免费获取地址。在含发行标签的 Git 仓库内执行以下命令即可导出源码。外部地理数据由构建命令按清单下载。[Mod Portal](https://wiki.factorio.com/Mod_details_API#License) 单独设置许可为 **GNU GPLv3**（`default_gnugplv3`）。

```sh
git archive --format=tar.gz --prefix=F-Earth-0.4.9/ -o dist/atlas/f-earth_0.4.9-source.tar.gz v0.4.9
```
