# F-Earth 原生矢量地球

在 Factorio 2.1 的新地星上建设横跨全球的工厂。从塔斯马尼亚起步，沿墨累河铺设铁路，或在地图预览里换一个海岛、河口或内陆高原。海岸、水系、气候、山地和矿产共同参与地图生成。

## 安装与建图

将 `dist/atlas/f-earth_0.4.9.zip` 原样放进 Factorio 的 `mods` 目录，启用 F-Earth，**新建地图**。支持 Factorio 2.1 系列，最低版本为 2.1.24。无需安装 Space Age、Terra Nauvis 或另下地理数据。面向新地图，不提供旧存档迁移。

1. 在地图生成器顶部选 **F-Earth(太平洋中心)** 或 **F-Earth(大西洋中心)**。默认开局为太平洋中心、塔斯马尼亚、450 格/度。
2. 打开 **地貌设定**，选择地图比例尺和出生区域。11 个区域各有一行，选中的区域决定哪一行生效。例如，先将出生区域设为东亚，再把东亚一行改为大阪。其他行可以保持原样。
3. 从 [107 个固定地点](docs/research/atlas.md#出生地点)中挑选，或用区内随机、全球随机地点、全球随机陆地。更换地图种子即可重抽，预览、建图和联机使用同一组参数。

[中文界面实测](docs/research/atlas/start-menu-zh.png) / [English UI](docs/research/atlas/start-menu-en.png) / [实机检查与局限](docs/research/atlas.md) / [火山、雪线和性能实测](docs/research/thermal.md) / [工程设计](docs/ryugi/specs/2026-12-27-f-earth-design.md) / [数据和许可](data-src/NOTICE-atlas.md)

比例尺提供 30、90、150、270、450、600、900、1800、2700、5500 格/度十档。数值越大，地物间距离越远。接近引擎边界时会自动缩小并在开局提示。地图尽头为黑边，无法从另一侧绕回。联机沿用主机的地图，玩家只需像平时一样同步游戏和模组版本，无需逐人设置出生地。

出生保障始终开启，核心干地、补陆和水塘帮助海岛及内陆起步。小尺度下，补陆可能封住邻近水道。想保留博斯普鲁斯海峡或巴拿马运河，可以选东色雷斯或巴拿马西部。

## 可选的 Alien Biomes

要使用冰雪、彩色沙地和更多树种，请启用 [Alien Biomes](https://mods.factorio.com/mod/alien-biomes) 0.8.1 或更高版本及其依赖 [Alien Biomes Graphics](https://mods.factorio.com/mod/alien-biomes-graphics)，再新建地图。若启用的 Alien Biomes 版本过低，Factorio 会禁用 F-Earth。只装 F-Earth 也能使用全部地球地图功能。联机各端仍需同步模组及启动设置。

地球上的气温、降水和山脊影响群系。河网、浅滩渡口与运河由 F-Earth 控制，AB 自带的随机河流和泥水洼不会叠加。高山仍有雪线。入选的 80 处火山在 AB 下可见从黑色火山岩到高热中心的过渡。只装 F-Earth 时使用深色泥地和红色荒漠。火山只改变地表，不会喷发，也不能抽取熔岩。详见[火山实机预览](docs/research/thermal.md)和[群系适配](docs/research/alien-biomes.md)。

## 地理与玩法

- 主干河道随地形弯曲，沿河留有浅滩。苏伊士、巴拿马、基尔和科林斯四条运河连接两侧水域。
- 多年气温和降水影响地表与树木，山脊上生成带山口的悬崖。
- 铁、铜、煤、石油和铀在入选产地附近有加成。常规矿斑、石料和原版资源滑杆保留。现实记录覆盖不均，游戏里的资源量不代表实际储量。

## 构建

在 Python 3.13 环境中安装固定版本的依赖。首次构建加 `--fetch`，下载缺少的全球数据并验证 SHA-256。之后可以省略该参数离线构建。

```sh
python -m pip install -r tools/requirements.txt
python tools/package_mod.py --data data-src/cache --out-dir dist/atlas --fetch
```

0.4.9 更新了[许可与发布说明](atlas/changelog.txt)，沿用 [0.4.8 的分区矢量海岸](docs/research/shelf.md)。近岸水色采用强扰动，目标宽度为 5–10 格。近岸水仍不可涉水。沿河浅滩渡口保留原有通行规则。

开发对照可用 `--profile atlas-cells` 复现 [0.4.5 内联索引](docs/research/cells.md)，或用 `--profile atlas-vertices` 复现 [0.4.4 端点配对](docs/research/shore-study.md)。其他开发用的 `--profile` 可复现[矢量海岸](docs/research/optimized.md)、[混合模型](docs/research/m2.md)和 [M1 原型](docs/research/m1-verification.md)。分层成本测量在独立的临时测试模组内执行。

## English quick start

Install `dist/atlas/f-earth_0.4.9.zip` in the Factorio 2.1 mods directory (minimum 2.1.24) and create a new game. Choose the Pacific or Atlantic F-Earth preset. Under **Terrain**, pick a map scale, a starting region and a location in that region's row. Other regions' rows have no effect. Change the map seed to reroll a random start. The host's map carries these choices. No separate download or startup configuration is required. For the optional biomes, enable Alien Biomes 0.8.1 or newer and its graphics dependency before creating the map. F-Earth adapts the climate, retains control of waterways and maps 80 real volcanic sites to volcanic ground. Without Alien Biomes, these sites use dark dirt and red desert. Volcanoes are terrain features without eruptions or fluid production. The lighter coastal water band varies in width around a target of 5–10 tiles and remains impassable.

## 许可与致谢

F-Earth 模组及构建工具采用 [GNU GPL 第 3 版](LICENSE)（`GPL-3.0-only`）。项目于 2026-12-28 提取并改写了 Jake Mismas 的 [Terra Nauvis 1.3.0](https://github.com/jakemismas/factorio-terra-nauvis/tree/v1.3.0) 中的线段距离、数值导出和归并代码。地理数据独立获取，沿用各自条款。详见[许可说明](NOTICE.md)与[图层来源](data-src/NOTICE-atlas.md)。

## 发布元数据

[打包脚本](tools/package_mod.py)以 [`f-earth/info.json`](f-earth/info.json) 为模板，按 [Factorio 模组格式](https://lua-api.factorio.com/latest/auxiliary/mod-structure.html) 写入发行版本和可选依赖。0.4.9 安装包指定 `factorio_version` 为 `2.1`，依赖为 `base >= 2.1.24` 和 `? alien-biomes >= 0.8.1`。已在本体 2.1.24 和 Space Age 2.1.25 上分别启用、停用 Alien Biomes 0.8.1（Graphics 0.8.0）验证建图。

发布时在 [Mod Portal](https://wiki.factorio.com/Mod_details_API#License) 单独选择 **GNU GPLv3**（`default_gnugplv3`）。将 `f-earth_0.4.9-source.tar.gz` 与安装包一同提供，或在下载处标明同版本源码的免费获取地址。源码包从用于构建的干净提交导出，外部地理数据由构建命令按清单下载。

```sh
git archive --format=tar.gz --prefix=F-Earth-0.4.9/ -o dist/atlas/f-earth_0.4.9-source.tar.gz HEAD
```
