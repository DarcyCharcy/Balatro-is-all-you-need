# 红色牌组 · 金注 R22 模型说明

[English](red-gold.md) · [参数文件](../scripts/red_gold/r22.json) · [分组统计](r22-results.json)

**第一手该出牌还是弃牌？同一家商店，手里的钱变了，购买决定会不会变？** R22 把牌型估分、抽牌模拟、规则和训练得到的权重结合起来，给出下一步动作。截图教学和精确算分依然可以独立使用。

## 在本地试一手

从安装好的 `balatro/` 目录运行。若在仓库根目录，先进入 `skills/balatro/`。第一条命令只需 Python 3.9 以上版本。第二条在可写目录里用 `c++` 编译 [C++17 抽牌程序](../scripts/red_gold/drawcalc.cpp)，产物只放在 `scripts/red_gold/.build/`。适用于 macOS 和 Linux。无需登录、联网、启动游戏或安装第三方 Python 包。

```sh
python3 scripts/red_gold/advise.py info
python3 scripts/red_gold/advise.py build
python3 scripts/red_gold/advise.py opening
python3 scripts/red_gold/advise.py opening AS KS QS JS TS 3H 4D 5C
python3 scripts/red_gold/advise.py shop --cash 34
python3 scripts/red_gold/advise.py shop --cash 5
python3 scripts/red_gold/advise.py shop --cash 34 --all-offers
```

**开局示例。** 固定为第一底注小盲 300 分、4 次出牌、3 次弃牌、4 美元、普通红色牌组、牌型均为 1 级、没有小丑和消耗牌，预告 Boss 为 The Wheel。输入 8 张互不重复的普通牌，先写点数 `23456789TJQKA`，再写花色 `SHDC`，分别对应黑桃、红桃、方块、梅花。10 写成 T。位置从左到右由 1 开始。

| 手牌 | 模型选择 | 理由 |
|---|---|---|
| K♠ K♦ 9♠ 7♠ 4♠ 3♦ 2♣ J♥ | 弃第 6、7、8 张 | 留住一对 K，同时保留四张黑桃。再摸到一张黑桃就能凑同花。 |
| A♠ K♠ Q♠ J♠ 10♠ 3♥ 4♦ 5♣ | 出前五张 | 同花顺估分为 (100 + 51) × 8 = 1,208。 |

弃牌结果中的 `sample_mean_score` 是模拟补牌后下一手的平均估分。`sample_clear_fraction` 是样本中下一手能拿够当前缺口的比例。模型只用已知信息估计剩余牌，不能预知牌序。若实战中已有小丑、增强牌或特殊规则，请结合[算分工具](calculators.md)和[打法说明](playbook.md)另算。

**商店示例。** 第四底注，没有已持有的小丑。货架上只有 6 美元的 Card Sharp 和 7 美元的 Hologram，刷新费为 5 美元。带 34 美元时，模型买 Card Sharp，剩 28 美元。改成 5 美元时，模型直接离店。这个固定场景只能改变现金，无法代入任意实战商店。

保存的配置 `_market_trial = 0` 会先选一个购买方案，再与刷新、离店比较。显式加上 `--all-offers` 时，34 美元的例子会同时比较两种购买、刷新、离店共四个方案。这个选项只改变本次运行的配置。要设计自己的对照场景，可以从 [scenarios.py](../scripts/red_gold/scenarios.py) 开始。

## 模型怎样更新

- [policy.py](../scripts/red_gold/policy.py) 给出 48 个有上下限的策略参数。[learn.py](../scripts/red_gold/learn.py) 用相反方向的扰动、不同的随机开局和结算回报更新参数，保留平滑后的数值。
- [power.py](../scripts/red_gold/power.py) 根据可见局面调用各项决策。[sampling.py](../scripts/red_gold/sampling.py) 和 [scoring.py](../scripts/red_gold/scoring.py) 比较直接出牌和继续摸牌。部分联动采用近似计算，实战前仍要核对牌型预览。
- [adaptive.py](../scripts/red_gold/adaptive.py) 载入 9 组决策参数，涉及牌型、刷新、动作选择、刷新影响、后续规划、货架方案、升级收益、蓝印收益和资金成本。参数中包含分组统计。[商店选择代码](../scripts/red_gold/decision_set.py) 以通关、再推进两个底注或提前通关、打过下一盲或提前通关作为反馈，权重分别为 56%、27%、17%。
- [advise.py](../scripts/red_gold/advise.py) 核对 SHA-256，读取冻结的评估配置并关闭探索。R22 共完成 860 局训练，其中 848 局组成 53 批，每批 16 局。最后 12 局还没有凑够下一批。部分决策参数随每局训练结算继续更新。

## 怎样解读成绩

原实验在隔离的游戏环境中进行。每完成 256 局训练，就固定当时的平滑参数，用独立随机开局分别测试两组，每组 50 局。两组使用相同的主参数，`before` 走原有规则，`after` 启用自适应决策。两组发牌不同，评估局不参与训练。

| 冻结时的参数更新次数 | 原有规则 | 自适应决策 |
|---|---:|---:|
| 16 | 10 / 50 | 7 / 50 |
| 32 | 4 / 50 | 8 / 50 |
| 48 | 5 / 50 | 2 / 50 |
| **三轮合计** | **19 / 150** | **17 / 150** |

训练 860 局赢 82 局，评估 300 局赢 36 局。118 次胜利都核对了第八底注 Boss 的通关记录。三轮评估合计，自适应组比原规则组少赢 2 局，现有数据无法证明胜率提高。1,160 局中混有训练、探索和不同时间的模型。**第 53 次更新后的参数没有单独的冻结胜率，截图版 Skill 也没有对应胜率。**

[汇总数据](r22-results.json) 按组和更新次数给出局数、胜局及结束底注分布。`ante_counts` 从第一底注排到第八底注。公开包能复算离线决策。完整重训还需要原游戏环境和训练轨迹，包内不含个人日志、开局种子、游戏素材、存档、启动器或预编译库。
