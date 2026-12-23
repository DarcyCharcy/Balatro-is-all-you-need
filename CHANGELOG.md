# 更新日志 · Changelog

[简体中文主页](README_CN.md) · [English README](README.md) · [GitHub Releases](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases)

## [v0.4.0](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/tag/v0.4.0) · R40 · 2026-12-23

### 红牌金注，R40 在同一批 500 个开局里比 R32 多赢 18 局

R40 开始比较整家店里买得起的方案，包括花掉利息本金买礼券、卖出小丑再换购、重掷和直接离店。第 91 组和第 345 组里，它都买了「象形文字」。一次通关，一次输给高墙。打开[离线互动页](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.4.0/r40-results.html)可以先自己选，再看结果。

- **[冻结权重和离线推理](skills/balatro/references/r40-zh.md)**　P0 使用两套局面价值网络和 G2 动作模型，在第 2 至 7 底注评估每家店最多 3 个决策点，最多改变 1 个选择。保留 R25 出牌、弃牌和开包后选牌逻辑。
- **[逐局结果](research/r40/results/games.csv)**　正式对照共 1,500 局。R40 通关 75/500（15.0%），R32 通关 57/500（11.4%），R25 通关 56/500（11.2%）。R40 相对 R32 提高 3.6 个百分点，配对 95% 区间为 +0.6 至 +6.6。旧版 R32 的 100 组实验使用另一批开局。
- **[复现与检查](research/r40/README.md)**　提供匿名逐局结果、首次行动分歧、12,840 次 R40 决策和 2,789 次 R32 评分输入，可从已编码的开发数据重新拟合 5 份权重。新增离线计分、输入限制、独立安装与数据一致性测试。

### R40 gained 18 wins over R32 on 500 shared starts

Try groups 91 and 345 in the [offline viewer](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.4.0/r40-results.html). R40 bought Hieroglyph in both shops. It cleared one run and lost the other to The Wall.

- **[Frozen P0 inference](skills/balatro/references/r40.md)** combines two value networks with the G2 action model to rank purchases, swaps, rerolls and leaving. It evaluates up to three eligible decisions per shop in Antes 2–7, changing at most one. R25 still plays hands, discards and chooses from opened packs.
- **[Full-run test](research/r40/results/games.csv)** covers 1,500 runs. R40 won 75/500 (15.0%), R32 won 57/500 (11.4%) and R25 won 56/500 (11.2%). The R40–R32 paired gain was 3.6 percentage points, with a 95% interval of +0.6 to +6.6. The earlier 100-group R32 test used different starts.
- **[Reproduction](research/r40/README.md)** includes de-identified outcomes, first differences, 12,840 R40 decisions, 2,789 R32 scoring inputs and encoded development arrays for refitting the five checkpoints. The added tests cover scoring, input validation, standalone installation and data consistency.

The release keeps R32 and R22 available. It excludes live game automation for the research runs, game assets, save files, game seeds and raw play logs.

## [v0.3.0](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/tag/v0.3.0) · R32 · 2026-12-23

### 红牌金注的 25 块钱，该不该花？

第 4 底注，下一场大盲要打 13,500 分。桌上有蓝图，手里刚好 25 块。R31 直接离店，R32 花 5 块刷新。我们把两条路都打了一遍。

**[下载离线互动复盘](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.3.0/r32-shops.html)**，从第 58 例开始。第 63 例也有一次刷新，结果恰好相反。

- **先选再看。** 286 个商店局面来自 46 局验证对局。可筛选两版选择不同的 119 例、四盲结果有差别的 32 例，或手里刚好有 25 块的 12 例。每个候选只跟踪一次，第一步后统一由 R26 继续，最多观察四盲。
- **在本地算一遍。** [R32 商店模型](skills/balatro/references/r32-zh.md)附带冻结权重，比较购买或换购、付费刷新和离店。在第 3 至 6 底注有两个或三个接近的选择时，每家店最多介入一次。可以改余额，也可以输入自己的可见商店状态。
- **查每局结果。** [复现实验](research/r32/README.md)附上三代权重、训练与验证特征、[600 局匿名结果](research/r32/results/games.csv)和检验脚本，可以重算 2,428 次模型选择、5,163 个候选评分及 15 组配对比较。
- **兼容旧用法。** 原有算分、排序、R22 开局示例和截图教学保留。直接用浏览器打开互动页即可。查看文字案例只需 Python 标准库，神经网络推理需单独安装 NumPy 和 PyTorch。

**整局测试**　六版各用同一批 100 个新种子，R32 赢了 14 局，R25 赢了 17 局。双方同赢 10 局，只有 R32 赢的有 4 局，只有 R25 赢的有 7 局。配对胜率差为 −3 个百分点，95% 区间为 −10 至 +3 个百分点。这批结果尚未证实 R32 能提高通关率。

### Red Deck, Gold Stake shops

- **Choose before revealing.** [Open the offline replay](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.3.0/r32-shops.html) in a browser. Try shops 58 and 63. R31 and R32 chose different actions in 119 of 286 held-out shops. R26 played one continuation per candidate for up to four blinds.
- **Run the model.** The [R32 guide](skills/balatro/references/r32.md) covers the frozen weights, offline CPU inference, a visible shop example and a cash override. R32 ranks a shortlist in Antes 3–6 at most once per shop.
- **Check the evidence.** [Reproduce the experiment](research/r32/README.md) from de-identified features and three generations of checkpoints. Recompute 2,428 decisions across 5,163 candidate scores and compare all six frozen controllers across 100 shared starts each.
- **Keep existing workflows.** The scoring tools, R22 examples and screenshot coaching remain available. Recorded cases run on standard Python. Only neural inference and refitting require PyTorch.

R32 won **14/100** full runs and R25 won **17/100**. The paired difference was −3 percentage points, with a 95% bootstrap interval from −10 to +3. This test did not establish an improvement. The full-run experiment used an isolated macOS Steam setup. The release contains offline tools and excludes the live game runner, save files and raw play logs.

[Compare v0.2.0 with v0.3.0](https://github.com/DarcyCharcy/Balatro-is-all-you-need/compare/v0.2.0...v0.3.0)

## [v0.2.0](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/tag/v0.2.0) · R22 · 2026-12-20

新增 R22 冻结权重、红牌金注开局与固定商店试算，附 R23 和 R24 实验代码预览。

Added the R22 checkpoint, offline opening and shop examples, and R23/R24 code previews.

## [v0.1.0](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/tag/v0.1.0) · 2026-12-15

首次发布独立的 Balatro Skill，提供截图教学、算分、排序、收藏和进度记录。

Released the standalone Balatro skill with screenshot coaching, score and order checks, collection guidance and optional run tracking.
