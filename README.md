# F-Earth · 原生矢量地球

F-Earth 在 Factorio 2.1 的 Nauvis 上生成覆盖 360° 经度的地球。可以从塔斯马尼亚起步，沿墨累河建设，也可以换到自己熟悉的经纬度。海岸、水系、气候、山地与矿产都参与同一张地图的生成。

## 安装与建图

将 `dist/atlas/f-earth_0.3.1.zip` 原样放进 Factorio 的 `mods` 目录，启用 F-Earth，**新建 Nauvis 地图**。最低版本为 2.1.24。无需安装 Terra Nauvis，也无需另下地理数据。

默认以太平洋居中，从塔斯马尼亚开始，每度 450 格。玩家可以调整出生点、尺度、裁切经线、纬度范围和边界表现。出生保障会在原点附近补陆、造水塘。关闭保障可以保留出生地原貌，落点也可能在水中。

- 主要河道随地形弯曲，沿河留有可涉水浅滩。苏伊士、巴拿马、基尔和科林斯四条运河贯通两侧水域。
- 多年气温和降水影响地表与树木，山脊上生成带山口的悬崖。
- 铁、铜、煤、石油和铀在入选产地附近有加成。常规矿斑、石料和原版资源滑杆保留。现实记录覆盖不均，游戏里的资源量不代表实际储量。

[实机检查与局限](docs/research/atlas.md) · [工程设计](docs/ryugi/specs/2026-12-27-f-earth-design.md) · [数据和许可](data-src/NOTICE-atlas.md)

## 构建

在 Python 3.13 环境中安装固定版本的依赖。首次构建加 `--fetch`，下载缺少的全球数据并验证 SHA-256。之后可以省略该参数离线构建。

```sh
python -m pip install -r tools/requirements.txt
python tools/package_mod.py --data data-src/cache --out-dir dist/atlas --fetch
```

默认构建完整地球。开发用的 `--profile` 可复现 [矢量海岸](docs/research/optimized.md)、[混合模型](docs/research/m2.md)和 [M1 原型](docs/research/m1-verification.md)。分层成本测量在独立的临时测试模组内执行。

## English quick start

Install `dist/atlas/f-earth_0.3.1.zip` in your Factorio 2.1.24+ mods directory and create a new Nauvis map. The default build includes the global shoreline, rivers, canals, fords, climate, mountain passes and resource bonuses. No external mod or dataset is required to play. Use the Python 3.13 commands above to build from source.

## 许可与致谢

F-Earth 原创代码采用 `GPL-3.0-or-later`。组合包按 GPL 第 3 版分发，复用了 Terra Nauvis 1.3.0 的线段距离、数值导出和归并代码。全部地理输入独立获取。[许可说明](NOTICE.md)和[图层来源](data-src/NOTICE-atlas.md)列出作者、原始数据及处理方式。
