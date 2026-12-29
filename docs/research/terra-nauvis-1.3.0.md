# Terra Nauvis 1.3.0 源码核查

参考 [上游 v1.3.0](https://github.com/jakemismas/factorio-terra-nauvis/tree/v1.3.0)。本文记录前期架构调研。当前 Atlas 发行版的安装和玩法见[中文指南](../../README.zh-CN.md)。后续 [Atlas 0.3.1](atlas.md) 提取通用几何算法，全球地理输入独立取材。[代码与数据来源](../../data-src/NOTICE-atlas.md)。

后续已用两个发行包实测补矿、寻路与巴斯海峡地形。见[上游对照与 M2 方案](m2-comparison/README.md)和[塔斯马尼亚比例尺建议](m2-comparison/scale.md)。

## 海岸模型

[build_geo.py](https://github.com/jakemismas/factorio-terra-nauvis/blob/v1.3.0/tools/build_geo.py) 支持分阶段增长、断点续算、剪枝、局部重拟合、离线指标和重复导出检查。输出复用行列因子，按行组织平衡求和树。粗模型来自同一拟合过程的早期检查点。F-Earth 可以先实现一套可保存中间结果的拟合流程，比较各检查点的误差与引擎成本，再决定粗细模型的项数。

上游 Atlantic v3 文件记录 11,000 项，适用于比例尺大于 6 的场景。此前本机创世日志确认的是比例尺 6、开启 Exact coastlines。该次 11.086 秒包含引擎启动，不能用于推断 v3 在游玩中的区块生成速率。上游打包脚本采用 ZIP 存储模式，比较包体时需统一压缩方式。

## 水系与开局

[build_waterways.py](https://github.com/jakemismas/factorio-terra-nauvis/blob/v1.3.0/tools/build_waterways.py) 从底图水域计算路径，按比例尺重采样、平滑、简化并检查急弯，必要时加宽转向区域。按宽度与深度等属性分组计算线段距离。这里没有验证 F-Earth 规划的 BVH 性能。建议先用相同河段比较平铺和 BVH，再对比例尺上下限及中间值检查航道宽度和转弯空间。

[start_ore.lua](https://github.com/jakemismas/factorio-terra-nauvis/blob/v1.3.0/terra-nauvis/scripts/start_ore.lua) 在初始化时统计出生地点所在干地上的矿量并按需补矿。浅水和障碍物会使干地连通性与人物实际通行能力出现差异。F-Earth 优先改进原版起始矿的候选位置，另用寻路和实际开采验证。

## 验证顺序

参考 [架构文档](https://github.com/jakemismas/factorio-terra-nauvis/blob/v1.3.0/ARCHITECTURE.md) 和 [测试入口](https://github.com/jakemismas/factorio-terra-nauvis/blob/v1.3.0/tools/earth_test.py)，分开执行静态检查、离线几何检查和实际游戏回归。优先保留固定种子与区域、参考栅格、发行包摘要、引擎日志和失败坐标。先验证低分辨率全球周期接缝及旧存档参数，再投入精细拟合。完整工具的源码规模不能直接换算成 F-Earth 工时。

## 本机复核结果

标签对应提交 `b701cf97cd4a4ba1c851fb4c0d35bd097edf8cef`。本地发行 ZIP 内 130 个非目录文件均与此提交逐字节一致。在上游仓库根目录执行以下检查，均通过，工作树保持干净。

```sh
python tools/build_geo.py check --map atlantic
python tools/build_waterways.py check --map atlantic
```

两项检查分别重复导出两次并与已提交文件比较。另单独核对 Atlantic 的 256、10,400、11,000 项模型，输出一致。验证范围从已有检查点和水系输入开始，未从原始栅格重新拟合，也未运行全套游戏测试。
