# Balatro is all you need

[English](README.md) · [Skill 入口](skills/balatro/SKILL.md) · [R40 商店模型](skills/balatro/references/r40-zh.md) · [R32 商店模型](skills/balatro/references/r32-zh.md) · [更新日志](CHANGELOG.md) · [下载版本](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases) · [MIT 开源协议](LICENSE)

让 Codex 看着《小丑牌》的画面，帮你选牌、算分、逛商店、过 Boss。你可以发一张截图让它当教练，也可以在支持窗口控制的桌面环境里授权它接手一局。

## R40 · 红牌金注 500 局，通关 75 局

[![每格代表一组开局。R40 赢了 75 局，R32 赢了 57 局。点击下载离线互动复盘。](docs/r40/cover-zh.svg)](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.4.0/r40-results.html)

第 3 底注，手上有 **$24**。你会花 $10 买下「象形文字」，用每回合少一次出牌，换一个底注的成长时间吗？第 91 组，R40 买了，最终通关。R25 和 R32 都直接离店，止步第 6 底注。第 345 组，R40 做了相同的购买决定，这一次却只有它输了。

**[下载离线互动复盘](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.4.0/r40-results.html)**，在浏览器打开就能按胜负筛选 500 组对局，查看两版第一次做出不同选择的时刻。也可以进入「商店挑战」，先试 8 个真实局面，再揭晓模型选择。

我们在 macOS Steam 独立环境里，让三个冻结策略各打同一批 500 个开局。R40 通关 **75 局（15.0%）**，R32 通关 **57 局（11.4%）**，R25 通关 **56 局（11.2%）**。与 R32 对比，39 组只有 R40 赢，21 组只有 R32 赢，净多赢 18 局。配对胜率差为 **+3.6 个百分点**，95% 区间为 +0.6 至 +6.6 个百分点。两版后续的决策和随机事件也会变化，单次购物无法解释整局胜负。

[下载 v0.4.0](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/tag/v0.4.0) · [独立 Skill 压缩包](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.4.0/balatro-v0.4.0.zip) · [运行 R40](skills/balatro/references/r40-zh.md) · [复现实验](research/r40/README.md) · [1,500 局明细](research/r40/results/games.csv)

## 旧版 R32 · 手里刚好有 25 块，你会花 5 块刷新吗？

[![R31 带着 25 元离店，R32 刷新后剩 20 元。点击下载互动复盘。](docs/r32/cover-zh.svg)](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.3.0/r32-shops.html)

第 4 底注，下一场大盲需要 13,500 分。你的阵容从左到右是乌合之众、蓝图、侠盗、黄金小丑、烂脱口秀演员。保住利息，还是再刷一次？

<details>
<summary>揭晓第 58 例的两条路线</summary>

R31 带着 25 块离店，接下来连过四盲。R32 花 5 块刷新，带着 20 块离店，过了两盲后出局。换到第 63 例，刷新路线过了四盲，买秘术包的路线却连下一盲都没过。每个候选只试了一次，无法据此断定该不该刷。

</details>

**[下载互动复盘](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.3.0/r32-shops.html)**，用浏览器打开 HTML 即可。先自己选，再揭晓结果。286 个验证商店里，R31 和 R32 有 119 次意见不同。

[v0.3.0](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/tag/v0.3.0) 公开了 R32 冻结权重、离线推理代码和[复现实验](research/r32/README.md)。六个版本分别打了相同的 100 个新种子，共 600 局红牌金注。R32 赢了 **14 局**，R25 赢了 **17 局**。配对胜率差为 −3 个百分点，95% 区间为 −10 至 +3 个百分点，暂时无法确认胜率提升。

## 安装

把下面这一行发给 Codex。

```text
$skill-installer install https://github.com/DarcyCharcy/Balatro-is-all-you-need/tree/main/skills/balatro
```

下一轮对话中输入 `$balatro` 调用。如果列表暂时没有显示，重启 Codex。想固定使用本版，可把链接中的 `main` 改成 `v0.4.0`。手动安装时，只需把 [balatro 文件夹](skills/balatro) 放进 `$CODEX_HOME/skills/`，通常是 `~/.codex/skills/`。已有的个性化版本请另行保留。

## 四种玩法

**复盘商店**

> $balatro 打开 R40 第 91 组，先让我自己选。揭晓后，再和第 345 组对比，看看同一张礼券为什么值得讨论。

**截图教学**

> $balatro 这手还差 14,876 分。告诉我选哪几张、怎么排、最少能打多少，先别操作。

**接手当前对局**

> $balatro 继续这局打到第八底注。不要占用我的鼠标，玻璃牌和红印牌按住拖到最后再确认，赢了或输了都停下。

**连续挑战和收藏**

> $balatro 从当前牌组最高可选赌注开始，打到金注就换下一个牌组，不打金注。输了或者赢了也没升注就换牌组。每局记录结果，顺手拿缺的小丑和礼券。

## 运行条件和边界

- 看图讲解需要能理解图片的 Codex。分数和牌型工具使用 Python 3.9 以上版本，只依赖标准库。
- R40 案例只需浏览器或标准 Python。用冻结权重重算或试算新商店，需要 Python 3.11 以上版本、NumPy、PyTorch 和 C++17 编译器。
- R32 案例可直接用浏览器或标准 Python 查看。重算评分需 Python 3.11 以上版本、NumPy 和 PyTorch。从新商店状态生成候选还需 C++17 工具。
- 可选的 R22 决策示例需要 Python 3.9 以上版本及 macOS 或 Linux 上的 C++17 编译器。普通截图教学和算分不用编译。
- 实际代玩需要你自己的游戏和可操作游戏窗口的工具。Skill 本身不会安装后台服务，也不读取或修改游戏存档。
- 随附的可选 Mac 控制程序仅针对 Apple Arcade 的 Balatro+，需要 Swift 和现有的屏幕录制、辅助功能权限。后台拖动可能被游戏忽略，必须看新画面确认。程序不会退回到全局鼠标操作。
- 计分工具支持 12 类标准牌型和明确输入的触发效果。暗牌、随机事件、复制目标变化和特殊判型要结合游戏画面判断。
- 战绩记录按需启用，保存在本机。胜利、下一档赌注可选、收藏已登记是三件事，分别核对。下方的模型实验与截图版 Skill 分开统计。

## 在本地复盘 R40

在完整仓库根目录运行以下命令，只需 Python 3.9 以上版本和标准库。

```sh
python3 skills/balatro/scripts/r40/shops.py case 91 --prompt zh
python3 skills/balatro/scripts/r40/shops.py case 91
python3 skills/balatro/scripts/r40/shops.py case 345
python3 research/r40/verify.py --shops
```

R40 在第 2 至 7 底注比较购买、换购、重掷与离店。每家店最多改动一次。按照[推理说明](skills/balatro/references/r40-zh.md)编译后，试试保持第 91 组阵容不变，只把钱从 $24 改到 $11。查看完整的[对照方法和复现命令](research/r40/README.md)。

## 在本地复盘 R32

从仓库根目录运行，以下命令只用 Python 标准库。

```sh
python3 skills/balatro/scripts/r32/shops.py case 58 --prompt zh
python3 skills/balatro/scripts/r32/shops.py case 58
python3 skills/balatro/scripts/r32/shops.py case 63
python3 research/r32/verify.py
```

每个候选只观察一条后续路线，第一步后统一由 R26 接手，最多跟踪四盲。[600 局完整结果](research/r32/results/games.csv)来自另一组独立的 Mac Steam 实验。两批数据都不能用来推算截图版 Skill 的胜率。[用自己的商店试算](skills/balatro/references/r32-zh.md) · [复现三代模型](research/r32/README.md)

## 在本地试算一手

![玻璃 Q 放在 J 前面得 12,286 分，移到最后得 15,078 分，刚好超过所差的 14,876 分。](docs/first-hand.svg)

**第一课，先打 J，再打玻璃 Q。** 这手同花计入 179 筹码，初始倍率为 6，「微笑表情」给每张计分人头牌加 5 倍率，最后再乘 1.56 和 2。红印幸运 10 的随机加成按没触发计算。

| 出牌顺序 | 最后两张小丑触发前的倍率 | 实际估分 | 能否过盲 |
|---|---|---:|---|
| 玻璃 Q 先于 J | 6 × 2 + 5 + 5 = 22 | 12,286 | 差 2,590 |
| J 先于玻璃 Q | (6 + 5) × 2 + 5 = 27 | 15,078 | 多 202 |

同一手牌多出 **2,792 分**。Skill 会要求按住玻璃牌拖到目标位置，重新读画面，确认顺序和抬起的牌都对了才按出牌。遇到「照片」「悬挂的乍得」等依赖首张牌的效果，会单独比较。

在仓库根目录运行，无需登录、启动游戏或安装第三方 Python 包。

```sh
python3 skills/balatro/scripts/score.py demo --optimize played,jokers --trace
```

查看 `as_shown.score`、`candidate.score` 和 `gain`，分别对应当前顺序、建议顺序和差额。[算例输入](skills/balatro/references/glass.json) 可以直接查看和复算。

下面这手的 `g` 代表玻璃，`r` 代表红印，`s` 代表钢牌。`face=m5` 代表计分人头牌每次触发加 5 倍率。

```sh
python3 skills/balatro/scripts/hands.py QS:g JS TS:r 9S 7S KS:s 4D AC \
  --on-score face=m5 --joker x2 --need 10000 --optimize --top 1
```

最佳候选是原画面的第 **1、2、3、4、6** 张，建议按 **2、4、6、3、1** 的顺序出。当前估分为 9,858，换位成功后为 13,038。

## R22 · 开局与固定商店

开局摸到 **K♠ K♦ 9♠ 7♠ 4♠ 3♦ 2♣ J♥**，要不要拆掉一对 K 去追同花？R22 选择弃掉 **3♦ 2♣ J♥**，留住一对 K 和四张黑桃。你也可以把下面的八张牌换成自己的普通开局手牌，10 写成 T。

```sh
python3 skills/balatro/scripts/red_gold/advise.py info
python3 skills/balatro/scripts/red_gold/advise.py build
python3 skills/balatro/scripts/red_gold/advise.py opening KS KD 9S 7S 4S 3D 2C JH
python3 skills/balatro/scripts/red_gold/advise.py shop --cash 34
```

最后一条命令会在固定商店里做一次决定。带 34 美元时，模型花 6 美元买 Card Sharp。把 `34` 改成 `5`，它会直接离店。整个过程不启动游戏。[模型说明](skills/balatro/references/red-gold-zh.md)列出了开局假设、商店对照选项和训练方法。

**如何看战绩。** R22 有 860 局训练和 300 局冻结评估。三次评估合计，原规则组赢 19/150，自适应组赢 17/150。v0.2.0 公开的第 53 次参数更新没有单独的冻结评估，现有数据也不能代表截图版 Skill 的胜率。可查看[按阶段分组的数据](skills/balatro/references/r22-results.json)。

[R23、R24 预览](research/preview)继续使用 [R22 参数](skills/balatro/scripts/red_gold/r22.json)。

## 规则和测试

[计分工具](skills/balatro/references/calculators.md) · [15 个牌组与 Boss](skills/balatro/references/playbook.md) · [窗口操作](skills/balatro/references/controls.md) · [收藏解锁](skills/balatro/references/collection.md) · [战绩与换牌组](skills/balatro/references/session.md)

```sh
python3 -m unittest discover -s tests -v
# macOS 可选测试，使用模拟窗口，不发送输入
swift skills/balatro/scripts/mac.swift self-test
```

欢迎提交算分反例。请说明手牌、牌型等级、实际触发顺序和游戏得分，删掉截图里的私人信息。新增规则时，建议同时给一个触发案例和一个不应该触发的案例。

项目代码、模型参数、文档和原创示意图采用 [MIT 协议](LICENSE)。这是独立玩家项目，与 LocalThunk、Playstack 和 OpenAI 均无隶属关系，不含游戏本体、游戏美术资源或个人存档。
