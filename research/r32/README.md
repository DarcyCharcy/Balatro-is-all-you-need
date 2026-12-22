# R32 · When is a reroll worth it?

[中文操作指南](../../skills/balatro/references/r32-zh.md) · [Shop guide](../../skills/balatro/references/r32.md) · [Interactive replay](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.3.0/r32-shops.html) · [Results CSV](results/games.csv) · [All comparisons](results/summary.json)

**R32 won 14 of 100 Red Deck, Gold Stake runs. R25 won 17 on the same starts.** R32 chose a paid reroll in 138 of 286 held-out shop decisions, up from 32 for R31. See the [interactive replay](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.3.0/r32-shops.html) or [inspect its source](../../docs/r32/shops.html). It did not translate into a demonstrated gain in full runs.

**中文摘要**　R32 在 286 个验证商店中选择刷新 138 次，R31 只选了 32 次。两者选中的路线都通过了 260 次下一盲，但 R32 比 R31 少了 9 次连过四盲。另一次整局实测里，R32 的 100 局有 74 局到达第 5 底注，26 局到达第 7 底注，最后 14 局通关。第 5、6 底注合计出局 48 局。单看刷新次数，无法解释这些失败。

## Six frozen controllers · 六版同种子实测

| Controller | Wins / 100 | Mean final Ante | Reached Ante 8 | Faced final Boss | Reroll spend per run | Exits with at least $25 |
|---|---:|---:|---:|---:|---:|---:|
| R25 | 17 | 5.48 | 22 | 21 | $34.72 | 38.7% |
| R28 | 14 | 5.44 | 18 | 16 | $33.84 | 50.2% |
| R29 | 14 | 5.35 | 17 | 16 | $33.96 | 45.1% |
| R30 | 16 | 5.42 | 21 | 20 | $30.67 | 42.3% |
| R31 | 16 | 5.45 | 22 | 21 | $32.63 | 47.1% |
| **R32** | **14** | **5.36** | **18** | **16** | **$36.50** | **40.3%** |

We ran all six versions on each of 100 fresh seeds in isolated macOS Steam game instances. We checked the opening and first hand for each group and retained all 600 settlements. A win required a confirmed victory screen after the Ante 8 boss. Nineteen loss records had a conflicting raw win flag. The confirmed result takes precedence. The games include 13 rejected actions. R32 kept the reference action four times when a proposed override could not be executed.

Final Ante is capped at 8 for both wins and losses. The two rightmost columns cover Antes 3–6. Spend uses all 100 starts, including runs with zero spend. The last column uses shop exits as its denominator. A balance of $25 is a common reference point. Vouchers can change the interest cap.

**Primary comparison.** R32 and R25 won the same 10 groups and lost the same 79. Only R32 won 4 groups, only R25 won 7. The paired difference of **−3 percentage points** had a 95% bootstrap interval of **−10 to +3**. The two-sided exact McNemar test gives `p = 0.548828125` on the 11 discordant groups. We resampled complete six-game groups 50,000 times, then took the 2.5th and 97.5th percentiles. R32 and R28 tied at 14 wins in the secondary comparison. The remaining comparisons are exploratory, without a multiple-testing correction. Small paired samples leave considerable uncertainty.

**统计口径**　每版打相同的 100 个新种子，600 局共 100 组。双方都赢 10 组、都输 79 组，仅 R32 赢 4 组，仅 R25 赢 7 组。以种子为单位配对重采样 50,000 次，R32 相对 R25 的胜率差为 −3 个百分点，95% 区间为 −10 至 +3。右侧两列只统计第 3 至 6 底注，刷新费按全部开局平均，留足 25 块的比例按离店次数计算。

## A shop decision · 中局购物

R25 provides the underlying policy. R26 adds a calibrated Tiny64 value estimate. In Antes 3–6 the policy proposes at most one purchase or swap, a paid reroll and leaving. On the first eligible decision in a shop, alternatives within five reference utility units of the proposed move can enter a two- or three-way comparison. The rest of the run follows the existing controller.

In its 100 test runs, R32 ranked **1,291 options across 606 decisions**. It chose a purchase or swap 145 times, a reroll 253 times and leaving 208 times. It changed R26’s recommendation 311 times. All actual play in those antes, including actions outside the shortlist, cost a total of $3,650 across 675 paid rerolls.

Each action has [62 input values](../../skills/balatro/scripts/r32/features.py). The first 19 describe the shared shop. The remaining 43 encode the action, price, interest, cash, rent, offer, reference score and four fixed scoring examples. These examples use a Pair, Two Pair, Flush and Straight to estimate the effect of a move. The models receive only the `x` matrix. Results, future draws, unopened packs, hidden card identities, game seeds and future shops are excluded from the model input.

| Stage | Change |
|---|---|
| R29 | A 32,513-parameter dueling network learns a state value and relative action advantages from multi-step returns. |
| R30 | An empirical tree adjusts R29 with up to 40 similar historical games per action. An observed successor can be another decision in the same shop. Its contribution is capped at 32%. |
| R31 | Two Transformers compare the shop as a set and the fields of each action separately. They have 41,137 and 15,073 parameters. The initial blend gives 50% to the tree-adjusted estimate and 25% to each Transformer. |
| R32 | Three generations with extra weight on difficult training examples. The selected second generation uses 65%, 20% and 15%, plus a small reference term and an economic penalty. |

See [shortlist construction](../../skills/balatro/scripts/r32/bridge.py), [the final scoring function](../../skills/balatro/scripts/r32/stack32.py) and [model selection](models/selection.json). The selected generation has zero-based index `1`. The standalone skill contains this generation in [checkpoint](../../skills/balatro/scripts/r32/checkpoint). The first and third are in [g0](models/g0) and [g2](models/g2). The history reflects earlier policies' choices, so similar observations can give biased estimates of other moves.

## How we picked the model · 模型筛选

| Split | Runs | Shop observations | What is known |
|---|---:|---:|---|
| [R19–R21 history](data/history.json.gz) | 1,848 | 54,020 | Return of the action taken. 202 runs ended in wins. |
| [Branch training](data/train.json.gz) | 117 | 686 | 1,455 action continuations |
| [Tuning](data/tune.json.gz) | 28 | 168 | 351 action continuations |
| [Held-out branch checks](../../skills/balatro/scripts/r32/cases.json.gz) | 46 | 286 | 617 action continuations |

Original runs stay together across the branch splits. We tried 16 configurations per generation. Each configuration is scored on the tuning split by averaging within each run, then across runs. The objective adds a next-blind survival bonus and a capped cash bonus to branch utility, then subtracts a capped reroll cost. A challenger needed to gain at least 0.001 while losing at most two next-blind clears. Each new generation repeated costly mistakes from the training set only. We froze the selection before evaluating the held-out shops and the new full runs.

| Held-out choices | Clear next blind | Clear four | Exit with $25+ | Pick reroll | Mean objective per run |
|---|---:|---:|---:|---:|---:|
| R26 | 260 | 186 | 131 | 79 | 0.43360 |
| R29 | 260 | 183 | 139 | 127 | 0.43708 |
| R30 | 260 | 184 | 132 | 48 | 0.44019 |
| R31 | 260 | 190 | 145 | 32 | 0.44548 |
| R32 | 260 | 181 | 130 | 138 | 0.44993 |

All counts use 286 shops. See [validation.json](models/validation.json) for the unrounded results. Each possible first action has **one** recorded continuation under R26 for up to four blinds. Several shops can come from the same run. Neither the objective nor a single continuation estimates a full-run win probability. A higher objective and fewer four-blind clears can coexist because the objective weighs runs equally and includes several other outcomes.

**案例解读**　每个可选动作只有一条实际后续。第一步后统一由 R26 继续，最多观察四盲。互动页里的 119 例指 R31 和 R32 选择不同。另有 32 例中，至少两条路线在能否连过四盲上有差别。两种筛选口径可以重叠。每个商店的分数只用于同店排序。

## Reproduce locally · 本地复核

Run from the repository root. Download the [complete source](https://github.com/DarcyCharcy/Balatro-is-all-you-need/archive/refs/tags/v0.3.0.zip) for this section. The smaller skill ZIP works independently for [individual cases and shop inference](../../skills/balatro/references/r32.md).

**1. Check results with standard Python 3.9+.** 核对文件、600 局结果、配对胜负和 15 个双侧精确检验。先看第 58 例的题目，再揭晓选择。

```sh
python3 research/r32/verify.py
python3 skills/balatro/scripts/r32/shops.py case 58 --prompt zh
python3 skills/balatro/scripts/r32/shops.py case 58
```

**2. Recompute intervals and model scores.** 使用 Python 3.11 以上版本。区间复核只需 NumPy。重算模型评分还需 PyTorch。无需游戏、编译器或 GPU。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r skills/balatro/scripts/r32/requirements.txt
python research/r32/verify.py --bootstrap
python research/r32/reproduce.py
```

This replays each of R29–R32 on all 286 held-out shops, then scores 2,428 recorded decisions and 5,163 alternatives from the full runs. The check requires the same chosen actions and a maximum absolute score difference of 0.00001. Our CPU check returned zero on Python 3.13.15, NumPy 2.5.5 and PyTorch 2.16.0.

**3. Optional offline refit.** 在全新目录复现三代训练和筛选，原有模型保持不变。运行前确认下方目标目录尚不存在。

```sh
python research/r32/reproduce.py --fit ../r32-refit
```

Look for `Same generation and configuration: True` and `Same validation metrics: True`. The script uses the published numeric training splits and writes a new `models/` directory. On our test machine all three generations reproduced the original weight files, tree indices and fit reports byte for byte. Hardware and library versions can affect exact bytes and floating-point results.

**What can be checked.** The [file checksums](checksums.json) cover data, results and research checkpoints. The [skill manifest](../../skills/balatro/scripts/r32/manifest.json) covers the selected model, reference files and examples. The [CSV](results/games.csv) uses anonymous group numbers to pair outcomes. Columns `cash`, `keep25` and `passed` total exit balances, exits with $25 or more and subsequent first-blind clears. Test decision files use zero-based `chosen` indices into `options`. Integer RNG seeds used to refit or resample are unrelated to game seeds.

The public files support fitting from encoded features, score checks and statistical comparisons. They leave out the live launcher, game seeds, saves and raw traces. A fresh Steam replay of these exact 600 runs and a frame-by-frame visibility audit are outside this package.

**复现范围**　这些文件支持从已编码的公开特征重新拟合、重算排名与核对统计。原始游戏种子、私人启动程序、存档和逐帧日志没有发布。无法只靠此仓库在 Steam 里重打相同的 600 局，也无法从匿名数据独立核验每一帧的可见性。整局成绩属于当时的实验控制器，截图版 Skill 另行使用。
