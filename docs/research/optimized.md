# 0.2.3 矢量海岸编译优化

`--profile coast` 构建 0.2.3，`--profile coast-022` 重建对照包。两版使用[相同的海岸、湖泊和四层坐标偏移](coast.md)，模型摘要相同。原有 14,407 条有向边、544 项起始矿水陆粗场和 8 次噪声采样仍合计 14,959 项。安装包由 469,554 字节缩至 352,467 字节。

## 变化

- [编译器](../../tools/fast_winding.py)沿纬度单调的连续边，把射线与各段的交点横坐标合并为嵌套的 `min` 或 `max`。原锚点和斜率保留。先按旧版小数位数舍入，再输出可往返单精度的短字面量。只有能验证新直线在各段有效区间内的次序才合并，精度不确定时保留独立判断。实际输出 9,401 次横向比较。方向相反且纬度区间相同的两组共用一次判断，剩 8,943 组纬度判断。
- 按起始纬度分成六个 30° 纬带，用各组实际覆盖范围外扩 0.1°，覆盖四层最大单轴偏移 0.0366°。引擎可按存档纬界和实际尺度在编译时跳过整组。默认范围少算 1,061 条边，南界放至极点时恢复。地图外的内部精细场可能不同，最终地图仍受边界规则约束。
- [两岸修正](../../tools/vector_detail.py)先用空间索引筛选候选，再按原阈值双向确认。只在编辑顶点及两邻点覆盖范围内查询静态索引，仍检查此前移动和同时移动的面。最近点保持原有查询顺序，避免平行两岸有多个等距解时改变选点。

## 引擎实测

Linux x86-64，i9-13900H，Factorio Base 2.1.24，450 格/度，种子 42。两版在八处区域交替运行，预热一轮，取其后六轮中位数。每轮请求 648 个核心区块，实际生成 1,840 个。建图和 512 像素预览各另测六次。峰值内存取每轮强制生成进程的最大常驻内存中位数。

| 纬度范围与完整记录 | 包 | 地表程序操作数 | 区块/秒 | 建图秒 | 预览秒 | 峰值 MiB |
|---|---|---:|---:|---:|---:|---:|
| [−60° 至 85°](optimized/bench-default.json) | 0.2.2 | 158,563 | 577.8 | 1.319 | 0.816 | 274.7 |
| 默认范围 | 0.2.3 | 127,571 | 657.7 | 1.168 | 0.718 | 269.1 |
| [−90° 至 90°](optimized/bench-full.json) | 0.2.2 | 158,563 | 568.1 | 1.319 | 0.816 | 273.6 |
| 全纬度 | 0.2.3 | 137,662 | 653.2 | 1.219 | 0.767 | 268.3 |

默认范围吞吐提高 13.8%，全纬度提高 15.0%。两组测量有运行波动，不能据此比较两种纬界的加速幅度或推算游戏 UPS。操作数来自单独建图时的引擎编译日志。实体程序和悬崖程序分别保持 1,057 和 134 个操作。

## 一致性

[验收记录](optimized/verification.json)按包的 SHA-256 标识。以下结论限定于实际覆盖的样本。

- 绕过坐标偏移，将两个包的绕数表达式直接送进引擎。顶点及其相邻单精度值 129,780 次、边内及两侧 129,663 次，检查引擎实际收到的坐标和带符号绕数，零差异。
- 六种地图设置覆盖 30、270.5、450、5500 格/度、裁切北界及两极，地图内共 75,163 个位置的精细场、海拔和粗场一致。四档尺度两个种子的 98,800 个坐标样本与旧版记录一致。
- 270 格/度两种子和 450 格/度一种子共 24 组窗口，逐格比较 15,761,408 格水陆掩码，零差异。掩码摘要按窗口名排序，排除 `_ref` 后拼接布尔数组的行序字节计算。
- Base 2.1.24 与 Space Age 2.1.25 各通过 18 项边界、9 种预设和干净安装。各用临时 0.2.2 存档切换至 0.2.3，改变启动设置后生成新区块。219 个区块的地块名称、原新区块交界和 4,308 个资源实体的位置、类型与数量均与旧包及新建对照一致。升级前仍建议备份，其他地理版本保留原包。

## 复现

数据准备见 [README](../../README.md)。引擎性能脚本使用仓库根目录下的 `factorio`。第二套引擎验收对边界和读档命令改用对应游戏目录并追加 `--space-age`。

```bash
A=dist/coast/f-earth_0.2.2.zip
B=dist/coast/f-earth_0.2.3.zip
for profile in coast-022 coast; do
  python tools/package_mod.py --data data-src/cache --profile "$profile" --out-dir dist/coast
done
python tests/m2/bench_models.py --details "$A" "$B"
python tests/m2/bench_models.py --details --full-latitude "$A" "$B"
python tests/m2/check_equivalence.py --game factorio --baseline "$A" --candidate "$B" --output dist/fields.json
python tests/m2/check_winding.py --game factorio --data data-src/cache --baseline "$A" --candidate "$B" --output dist/winding.json
python tests/m2/check_bounds.py --game factorio --zip "$B" --output dist/bounds.json
python tests/m2/check_world.py --game factorio --zip "$B" --upgrade-from "$A" --output dist/world.json
```

对两版分别运行[原有轮廓、偏移和窗口命令](coast.md#复现)，用各自的 `--maps` 输出核对同名窗口。
