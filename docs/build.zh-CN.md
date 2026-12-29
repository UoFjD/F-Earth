# 构建 F-Earth 0.5.4

[English](build.md) | [安装说明](../README.zh-CN.md) | [工程设计](ryugi/specs/2026-12-27-f-earth-design.md)

## 从源码构建

使用当前工作树，或从 [GitHub Releases](https://github.com/UoFjD/F-Earth/releases) 下载与模组版本一致的源码。在项目根目录运行以下命令。构建环境为 Linux 和 Python 3.13。

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r tools/requirements.txt
python tools/package_mod.py --data data-src/cache --out-dir dist/atlas --fetch
```

生成的 `dist/atlas/f-earth_0.5.4.zip` 可直接安装。只有构建时需要地理数据，游戏运行时不下载。缓存齐全后，去掉 `--fetch` 即可离线构建。

脚本按[主轮廓](../data-src/sources-50m.json)、[精细岸线](../data-src/sources.json)、[水系](../data-src/sources-waterways.json)及[其他图层](../data-src/sources-atlas.json)清单校验文件。如果上游替换了文件，应取回对应版本。直接更新散列值会改变输入。铀矿和火山快照以及[排除记录](../data-src/deposit-exclusions.json)随源码分发。[数据来源与分发范围](portal/data-review.md)

正式包读取 [atlas/info.json](../atlas/info.json)，把[地点表](../atlas/starts.json)展开为中英文菜单，按版本生成 `SOURCE.txt` 下载链接。`f-earth/` 还保留着早期实验设置，直接安装这个目录会得到旧版配置。

## 检查

```sh
python -m unittest discover -s tests
for test in start_bounds start_menu start_notice stone; do luajit "tests/m4/$test.lua"; done
python tests/m4/check_starts.py --game factorio --zip dist/atlas/f-earth_0.5.4.zip --output dist/starts.json
python tests/m4/check_cell_index.py --game factorio --data data-src/cache --zip dist/atlas/f-earth_0.5.4.zip --output dist/index.json
```

LuaJIT 只用于离线测试。索引探针调用真实引擎，`--game` 指向含 `bin/x64/factorio` 和 `data/` 的游戏目录。探针用隔离的测试模组，逐个比对全球 1° 分区内 `spot_noise` 读出的 17 个值和编译器结果。发现差异会返回非零状态。更新引擎后应重跑并保留[版本与差异记录](research/release-0.5.0/index-2124.json)。

出生探针检查建图选项、起始油井和原油设置，并对照每度 32、45、64 格的起始矿。临时测试模组固定候选点，分别统计未缩放矿斑、全陆地上的缩放矿斑和深海补陆后的缩放矿斑。

用 `--ab-dir` 指定 Alien Biomes 及其图形包所在目录，可额外验证这组模组下的起始油井。测试会在坠船旁放置抽油机，读档后检查原油产出。

检查资源、气候和山脊可运行 `tests/m4/check_regions.py`，传入 `--game`、`--zip` 和 `--output`。可按实际配置加 `--space-age` 或 `--ab-dir`，后者指向本地 Alien Biomes 模组和图形包目录。[资源统计的复现方法](research/resources.md)

对照资源来源时，四组使用相同的地图和设置。`capped` 保留新距离曲线下的满额普通矿。`atlas` 减 `ordinary` 是计入矿斑冲突后的地理净增量。两条命令都省略 `--full` 可改用分层抽样。

```sh
mkdir -p dist/mining
for mode in land capped ordinary atlas; do
    name=$mode
    if [ "$mode" = atlas ]; then name=final; fi
    python tests/m4/resource_census.py --game factorio --zip dist/atlas/f-earth_0.5.4.zip --scale 32 --seed 3436522328 --mode "$mode" --full --output "dist/mining/32-$name.json"
done
python tests/m4/resource_totals.py dist/mining --scale 32 --full
```

## 发布自检

在干净的发行标签对应工作树中先构建 ZIP，再导出源码，计算两份文件的校验值。

```sh
git archive --format=tar.gz --prefix=F-Earth-0.5.4/ -o dist/atlas/f-earth_0.5.4-source.tar.gz HEAD
(cd dist/atlas && sha256sum f-earth_0.5.4.zip f-earth_0.5.4-source.tar.gz > SHA256SUMS)
python tools/check_release.py --directory dist/atlas
```

自检会读取两个归档及校验清单，对照源码检查目录结构、版本、依赖、缩略图、更新日志、许可、双语短描述和源码链接。安装包、对应源码和校验值一起发布。[Portal 材料](portal/README.md)单独准备。

历史实验保留 `m1`、`m2`、`vector`、`coast-022`、`coast`、`atlas-vertices` 和 `atlas-cells` 等 `--profile` 选项。复现实验时使用报告标明的提交和输入数据，当前的 Atlas 对照构建共享当前资源规则。
