# 红牌金注 · R32 商店决策

[English](r32.md) · [模型校验清单](../scripts/r32/manifest.json) · [复现实验与 600 局结果](https://github.com/DarcyCharcy/Balatro-is-all-you-need/tree/v0.3.0/research/r32)

R32 在第 3 至第 6 底注参与购物。基础策略先提出至多一个购买或换购方案，再与付费刷新、离店一起筛选。分数接近、还有两三个选项时，R32 才接手，每家店最多一次。未开卡包、未来商店、游戏种子和未来抽牌顺序都不会传给模型。

## 看一次真实分歧

进入已安装的 `balatro/` 目录。以下命令只需 Python 3.9 以上版本和标准库。加上 `--prompt zh` 可先看阵容、分数目标和选项，自己做选择。

```sh
python3 scripts/r32/shops.py info
python3 scripts/r32/shops.py case 58 --prompt zh
python3 scripts/r32/shops.py case 58
python3 scripts/r32/shops.py case 63
```

| 案例 | R31 的第一步 | R32 的第一步 | 后续记录 |
|---|---|---|---|
| 58 | 留下 `$25` 离店 | 花 `$5` 刷新 | 离店路线过了四盲，刷新路线过了两盲 |
| 63 | 买秘术包 | 刷新 | 买包路线下一盲就输，刷新路线过了四盲 |
| 206 | 刷新 | 刷新 | 另一选项是导演剪辑版，两条路线都过了四盲 |

每个候选只观察一条后续路线，第一步后由同一套 R26 策略继续打，最多跟踪四盲。多个局面可以来自同一局。`immediate_cash` 是执行当前交易后的预计余额，`exit_cash` 还包括同店后续收支。模型评分用于同一局面内排序，不能换算成整局胜率。

## 用模型重新计算

在独立的 Python 3.11 以上环境安装 NumPy 和 PyTorch。只翻看上面的案例可以跳过安装。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r scripts/r32/requirements.txt
python scripts/r32/shops.py case 58 --rescore
```

要从[可见商店状态](../scripts/r32/example.json)生成候选，在 macOS 或 Linux 上用 C++17 编译器构建共用的计算工具。以下操作不需要游戏、存档或账号。

```sh
python scripts/red_gold/advise.py build
python scripts/r32/shops.py shop
python scripts/r32/shops.py shop --cash 19
python scripts/r32/shops.py shop --state scripts/r32/example.json
```

默认例子重现了第 58 例的选择。把余额改成 $19，基础策略会直接离店，这次不会调用 R32。输出里的 `controller` 会说明谁做了决定。`sell` 可能是换购的第一步，位置参数从 0 开始。命令只输出建议。

自己试算时，先把样例复制到安装目录以外，再用 `--state` 指向副本。按原字段填入刚进店时的阵容、12 种牌型等级、已公开的盲注门槛和自有牌组构成。小丑按当前顺序填写，成长类小丑要填当前数值。程序会对牌组构成排序，并拒绝暗牌。只有截图而缺少必要输入时，用普通教学模式分析，写清缺失信息。

## 直接输入模型特征

```sh
python scripts/r32/shops.py case 58 --features > my-shop.json
python scripts/r32/shops.py rank my-shop.json
```

这条路径不需要编译器。输入仅含 `x`，每个候选有 62 个数。按从 0 开始的下标，0–18 描述局面，19–21 标识购买、刷新或离店，22–42 描述商品、开销和基础评分，43–53 表示操作后的预算，54–61 来自四种固定牌型的相对得分试算。详见[候选生成](../scripts/r32/bridge.py)和[特征计算](../scripts/r32/features.py)。

## 如何解读成绩

另一次独立的 Mac Steam 实验里，R32 和 R25 各打相同的 100 个新种子，分别赢了 14 局和 17 局。其中 10 局都赢，4 局只有 R32 赢，7 局只有 R25 赢。结果属于完整实验控制器。截图教学和 [R22 开局工具](red-gold-zh.md)单独使用。发布包保留离线推理，未附带私人游戏启动程序或原始日志。
