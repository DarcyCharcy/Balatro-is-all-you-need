# 红牌金注 · R40 商店决策

[English](r40.md) · [校验清单](../scripts/r40/manifest.json) · [离线互动页](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.4.0/r40-results.html) · [实验数据与复现](https://github.com/DarcyCharcy/Balatro-is-all-you-need/tree/v0.4.0/research/r40)

R40 先让 R25 提出一步，再一起比较离店、重掷、购买和卖掉小丑后换购的可行方案。它可以花掉利息本金。下一盲风险较高或离终局较近时，保留现金的权重会降低。`utility` 只用于同一个商店内排序，不能解读为胜率。

## 先自己选，再看结局

在已安装的 `balatro/` 目录运行以下命令。查看记录只需 Python 3.9 以上版本和标准库。也可以下载互动页，在浏览器里打开，切到「商店挑战」。

```sh
python3 scripts/r40/shops.py info
python3 scripts/r40/shops.py case 91 --prompt zh
python3 scripts/r40/shops.py case 91
python3 scripts/r40/shops.py case 345
```

第 91 组，第 3 底注，手里有 $24，下一盲要打 6,400 分。象形文字（Hieroglyph）要花 $10，能把底注降低一级，代价是每回合少一次出牌。你会买吗？

<details>
<summary>展开看两组结果</summary>

- 第 91 组，R25、R32 都离店，最后止步第 6 底注。R40 买下礼券，留下 $14，最终以 427,680 / 400,000 击败翠绿之叶。
- 第 345 组，R40 在第 2 底注手持 $20 时做了相同选择，最后在第 7 底注以 278,783 / 440,000 输给高墙。两个对照版本都通关了。

每组内三个版本的开局和首手相同。每局都由各自的完整策略打到底，后面的行动和随机事件还会发生变化。最终输赢不能单独归因于这张礼券。

</details>

| 组号 | 相对 R25 的第一次分歧 |
|---|---|
| 91、345 | 花 $10 买象形文字，放弃直接离店 |
| 312、278 | 两次都带着 $27 离开，放弃不同的卡包 |
| 73、38 | 重掷，分别花 $0 和 $5 |
| 94、50 | 卖出不同的小丑，为火箭或星座腾位置 |

`--prompt zh` 隐去模型选择、评分和结局，并重新排列候选。去掉该选项即可看到 R25 的方案 `reference`、R40 的最终方案 `choice`、候选排序 `ranked` 及三局结算 `final_results`。这 8 组是特选例子。整体表现请看 500 组正式对照。

## 在本地重新计算

使用 macOS 或 Linux、Python 3.11 以上版本、NumPy、PyTorch 和支持 C++17 的 `c++`。以下命令创建独立环境，编译两个本地计算工具，检查同花、玻璃牌、红蜡封、倍率顺序和 Boss 效果，再运行冻结模型。

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r scripts/r40/requirements.txt
python scripts/r40/shops.py build
python scripts/r40/shops.py self-test
python scripts/r40/shops.py case 91 --rescore
python scripts/r40/shops.py shop
python scripts/r40/shops.py shop --cash 11
```

- `case 91 --rescore` 只把该次的公开状态和候选传入模型，重算全部分数后与记录比较。不同硬件可能产生微小的浮点差异。`max_error` 为候选评分最大绝对差。
- `shop` 从[示例局面](../scripts/r40/example.json)出发，重新生成候选。$24 时选购象形文字，改为 $11 后选离店。余额修改只对这次试算有效。该命令不会模拟后续整局。
- `action` 是下一步，索引从 0 开始。换购时先卖出，再检查价格、空位和目标是否仍在。`cash_after_plan` 仅按标价和卖价计算，不含后续触发的收入。不要把换购当成可无条件连续执行的两步。

## 试算另一个可见商店

复制 `example.json`，用公开信息替换对应字段。使用 `python scripts/r40/shops.py shop --state my-shop.json`。每次调用都从新商店的空操作历史开始。已买过东西、刚卖出小丑或已经多次重掷时，与历史对局可能存在差异。

- 只接受 `SHOP` 状态。提供余额、当前底注、回合、重掷费、已持有的礼券、当前底注的三个已知盲注及 12 种牌型数值。物品区用 `limit` 和 `cards` 表示，保留可见顺序与价格。`value.effect` 可用 `Current 15` 等简短标识记录动态数值。
- `composition` 是整副已拥有牌的公开构成。一次试算支持 5 至 95 张。使用如 `S_A`、`H_T` 的牌名及对应点数、花色和修饰。`pillar_marks` 是受柱子影响的牌在输入列表中的索引，重新排序时一并映射。不要传随机种子、牌堆顺序、暗牌身份、未开包内容、后续商店或存档。
- 红牌金注正式测试中，P0 仅在第 2 至 7 底注评估每家店前 3 个符合条件的决策点，最多改动一次。没有可比较方案或超出范围时，会沿用 R25。`controller` 表示实际参与决策的策略，`changed` 表示 R40 是否改了 R25 的方案。出牌、弃牌和开包后选牌仍由 R25 处理。

## 怎样解读战绩

macOS Steam 独立游戏环境中的 500 组测试共 1,500 局。R40 通关 75 局，R32 通关 57 局，R25 通关 56 局。R40 对 R32 的配对胜率差为 +3.6 个百分点，95% 区间为 +0.6 至 +6.6。此前 R32 的 100 组实验使用另一批开局。请分别报告。

这个目录只提供离线决策工具和案例。安装不会启动游戏、操作鼠标、读写存档或替换玩家当前的策略。要核对全部逐局明细、复算评分或从编码特征重训，请使用上方的完整仓库链接。
