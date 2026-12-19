# Balatro is all you need

[English](README.md) · [Skill 入口](skills/balatro/SKILL.md) · [红牌金注模型](skills/balatro/references/red-gold-zh.md) · [下载版本](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases) · [MIT 开源协议](LICENSE)

让 Codex 看着《小丑牌》的画面，帮你选牌、算分、逛商店、过 Boss。你可以发一张截图让它当教练，也可以在支持窗口控制的桌面环境里授权它接手一局。

![玻璃 Q 放在 J 前面得 12,286 分，移到最后得 15,078 分，刚好超过所差的 14,876 分。](docs/first-hand.svg)

**第一课，先打 J，再打玻璃 Q。** 这手同花计入 179 筹码，初始倍率为 6，「微笑表情」给每张计分人头牌加 5 倍率，最后再乘 1.56 和 2。红印幸运 10 的随机加成按没触发计算。

| 出牌顺序 | 最后两张小丑触发前的倍率 | 实际估分 | 能否过盲 |
|---|---|---:|---|
| 玻璃 Q 先于 J | 6 × 2 + 5 + 5 = 22 | 12,286 | 差 2,590 |
| J 先于玻璃 Q | (6 + 5) × 2 + 5 = 27 | 15,078 | 多 202 |

同一手牌多出 **2,792 分**。Skill 会要求按住玻璃牌拖到目标位置，重新读画面，确认顺序和抬起的牌都对了才按出牌。遇到「照片」「悬挂的乍得」等依赖首张牌的效果，会单独比较。

**v0.2.0 更新** · 公开了[红色牌组金注的决策模型](skills/balatro/references/red-gold-zh.md)、[R22 参数](skills/balatro/scripts/red_gold/r22.json)、离线示例和 1,160 局分组统计。仓库另附 [R23、R24 实验代码](research/preview)，默认安装包使用 R22。

## 安装

把下面这一行发给 Codex。

```text
$skill-installer install https://github.com/DarcyCharcy/Balatro-is-all-you-need/tree/main/skills/balatro
```

下一轮对话中输入 `$balatro` 调用。如果列表暂时没有显示，重启 Codex。想固定使用本版，可把链接中的 `main` 改成 `v0.2.0`。手动安装时，只需把 [balatro 文件夹](skills/balatro) 放进 `$CODEX_HOME/skills/`，通常是 `~/.codex/skills/`。已有的个性化版本请另行保留。

## 三种玩法

**截图教学**

> $balatro 这手还差 14,876 分。告诉我选哪几张、怎么排、最少能打多少，先别操作。

**接手当前对局**

> $balatro 继续这局打到第八底注。不要占用我的鼠标，玻璃牌和红印牌按住拖到最后再确认，赢了或输了都停下。

**连续挑战和收藏**

> $balatro 从当前牌组最高可选赌注开始，打到金注就换下一个牌组，不打金注。输了或者赢了也没升注就换牌组。每局记录结果，顺手拿缺的小丑和礼券。

## 运行条件和边界

- 看图讲解需要能理解图片的 Codex。分数和牌型工具使用 Python 3.9 以上版本，只依赖标准库。
- 可选的 R22 决策示例需要 Python 3.9 以上版本及 macOS 或 Linux 上的 C++17 编译器。普通截图教学和算分不用编译。
- 实际代玩需要你自己的游戏和可操作游戏窗口的工具。Skill 本身不会安装后台服务，也不读取或修改游戏存档。
- 随附的可选 Mac 控制程序仅针对 Apple Arcade 的 Balatro+，需要 Swift 和现有的屏幕录制、辅助功能权限。后台拖动可能被游戏忽略，必须看新画面确认。程序不会退回到全局鼠标操作。
- 计分工具支持 12 类标准牌型和明确输入的触发效果。暗牌、随机事件、复制目标变化和特殊判型要结合游戏画面判断。
- 战绩记录按需启用，保存在本机。胜利、下一档赌注可选、收藏已登记是三件事，分别核对。下方的模型实验与截图版 Skill 分开统计。

## 先在本地试算一手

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

## 试试红牌金注模型

开局摸到 **K♠ K♦ 9♠ 7♠ 4♠ 3♦ 2♣ J♥**，要不要拆掉一对 K 去追同花？R22 选择弃掉 **3♦ 2♣ J♥**，留住一对 K 和四张黑桃。你也可以把下面的八张牌换成自己的普通开局手牌，10 写成 T。

```sh
python3 skills/balatro/scripts/red_gold/advise.py info
python3 skills/balatro/scripts/red_gold/advise.py build
python3 skills/balatro/scripts/red_gold/advise.py opening KS KD 9S 7S 4S 3D 2C JH
python3 skills/balatro/scripts/red_gold/advise.py shop --cash 34
```

最后一条命令会在固定商店里做一次决定。带 34 美元时，模型花 6 美元买 Card Sharp。把 `34` 改成 `5`，它会直接离店。整个过程不启动游戏。[模型说明](skills/balatro/references/red-gold-zh.md)列出了开局假设、商店对照选项和训练方法。

**如何看战绩。** R22 有 860 局训练和 300 局冻结评估。三次评估合计，原规则组赢 19/150，自适应组赢 17/150。本次发布的第 53 次参数更新没有单独的冻结评估，现有数据也不能代表截图版 Skill 的胜率。可查看[按阶段分组的数据](skills/balatro/references/r22-results.json)。

## 规则和测试

[计分工具](skills/balatro/references/calculators.md) · [15 个牌组与 Boss](skills/balatro/references/playbook.md) · [窗口操作](skills/balatro/references/controls.md) · [收藏解锁](skills/balatro/references/collection.md) · [战绩与换牌组](skills/balatro/references/session.md)

```sh
python3 -m unittest discover -s tests -v
# macOS 可选测试，使用模拟窗口，不发送输入
swift skills/balatro/scripts/mac.swift self-test
```

欢迎提交算分反例。请说明手牌、牌型等级、实际触发顺序和游戏得分，删掉截图里的私人信息。新增规则时，建议同时给一个触发案例和一个不应该触发的案例。

项目代码、模型参数、文档和原创示意图采用 [MIT 协议](LICENSE)。这是独立玩家项目，与 LocalThunk、Playstack 和 OpenAI 均无隶属关系，不含游戏本体、游戏美术资源或个人存档。
