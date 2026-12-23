# R40 · A paired shop-policy experiment

[English skill guide](../../skills/balatro/references/r40.md) · [中文使用说明](../../skills/balatro/references/r40-zh.md) · [Offline viewer](../../docs/r40/results.html) · [Run table](results/games.csv) · [First differences](results/first-differences.csv) · [Statistics](results/summary.json)

**R40 won 75 of 500 Red Deck, Gold Stake runs.** Each of the 500 starts was also played by R25 and R32. R40 won 18 more runs than R32 and 19 more than R25. All three controllers were frozen before this test.

**中文摘要**　三个策略分别打相同的 500 个新开局，共 1,500 局。R40 通关率 15.0%，R32 为 11.4%，R25 为 11.2%。R40 对 R32 净多赢 18 局，配对差为 +3.6 个百分点，95% 区间为 +0.6 至 +6.6。发布的 P0 仅改变购物选择。中期少重掷、更多保留 $25 和购买降低底注礼券都值得研究，单项贡献还需要单独的对照实验。此处可复核逐局统计、重算商店分数，并从编码后的开发数据重新拟合权重。正式游戏种子、个人存档和游戏控制程序均未公开，无法从这些文件重打原局。

## Start with one shop

Use a checkout of the **whole repository** for the commands on this page. The standalone skill ZIP contains the inference tools and the eight selected examples. All commands below run from the repository root.

```sh
python3 skills/balatro/scripts/r40/shops.py case 91 --prompt en
python3 skills/balatro/scripts/r40/shops.py case 91
python3 skills/balatro/scripts/r40/shops.py case 345
python3 research/r40/verify.py --shops
python3 research/r40/viewer.py
```

These commands require only Python 3.9+ and its standard library. Try `--prompt zh` for Chinese. Group 91 and group 345 illustrate the same $10 Hieroglyph purchase with opposite outcomes. Choose **Try a shop** in the [downloadable HTML](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.4.0/r40-results.html) to try all eight cases without a terminal. The page contains its own data and works offline. `viewer.py` checks those data against the CSVs and skill recordings. Pass `--write` to regenerate its embedded JSON.

## What counts as a win?

The three versions played in an isolated macOS Steam environment on December 23, 2026. The original audit checked the same opening and first hand across versions within every group. It retained all 1,500 completed games. Each win required the Ante 8 boss and the victory screen. A midgame score estimate or a win flag by itself was insufficient.

| Policy | Wins | Rate | 95% Wilson interval | Mean final Ante | Reached Ante 8 | Faced its boss |
|---|---:|---:|---:|---:|---:|---:|
| R25 | 56 | 11.2% | 8.7–14.3% | 5.292 | 83 | 80 |
| R32 | 57 | 11.4% | 8.9–14.5% | 5.208 | 86 | 81 |
| **R40 P0** | **75** | **15.0%** | **12.1–18.4%** | **5.332** | **99** | **92** |

**The 500 groups are the sampling units.** R32’s earlier [100-group test](../r32/README.md) used a different panel. Mixing that result into this comparison would break the pairing. The 12,840 R40 decisions within the current panel are correlated observations.

| Pair A vs B | A alone won | B alone won | Both won | Both lost | Net wins | Difference | Paired 95% interval | Holm p |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| R40 vs R32 | 39 | 21 | 36 | 404 | +18 | +3.6 pp | +0.6 to +6.6 pp | 0.0289 |
| R40 vs R25 | 37 | 18 | 38 | 407 | +19 | +3.8 pp | +1.0 to +6.8 pp | 0.0289 |

The two planned comparisons use two-sided exact McNemar tests on discordant pairs and Holm adjustment across both tests. Raw p-values were 0.02734 against R32 and 0.01445 against R25. The intervals use 50,000 paired percentile bootstrap draws with a common draw of group indices across all three versions. Each interval is marginal. The resampling seed 400500 in [summary.json](results/summary.json) controls the statistical calculation. No game seed is supplied to inference. These intervals describe variation across starts under the tested conditions. Training variation, other unlock pools, platforms, decks and stakes may change the results.

### Accounting for exceptions

- The result screen overruled 65 internal win flags on losing runs. Five below-target victories had a confirmed Mr. Bones rescue, one for R25 and two each for R32 and R40.
- The game rejected 14 commands across 11 groups, split 1, 2 and 11 by policy in the order above. Each run continued in place. In group 327 a rejected R40 sale preceded the only first departure from the references during hand selection. All three lost. Restricting the table to the 489 groups without rejections gives 53, 52 and 71 wins respectively. The primary results include all 500 groups.
- The first differing recorded action against R25 occurred at the same visible shop in 428 groups. Another 71 had identical recorded action sequences. The corresponding counts against R32 were 458 and 41. Group 327 accounts for the remaining comparison in each case.
- For progression, `peak` records the highest Ante attained. Hieroglyph and Petroglyph can lower `ante`. Use the latter for the mean final Ante and the former for reach counts.

### What changed in the middle game?

| Metric | R25 | R32 | R40 |
|---|---:|---:|---:|
| Reached Ante 6 | 227 | 208 | 235 |
| Lost on Antes 5–6 | 225 | 213 | 203 |
| Reroll expense on Antes 3–6 per starting run | $31.26 | $29.69 | $27.23 |
| Exits on Antes 3–6 with at least $25 | 1,342 / 3,921 | 1,331 / 3,801 | 1,674 / 4,040 |
| Paid rerolls crossing below $25 on Antes 3–6 | 446 | 583 | 303 |
| Runs with an Ante-lowering voucher at any point | 0 | 0 | 87 |

R40 bought 96 Ante-lowering vouchers in 87 runs. It won 25 of those runs. Shops, funds and survival determine who gets this opportunity, so that subgroup is selected. The same problem applies to post-purchase outcomes. These patterns motivate controlled tests. They do not identify what fraction of the 18 additional wins was caused by a particular change. R40 still lost 203 of its 425 unsuccessful runs at Antes 5–6.

## What R40 learned

The deployed configuration is [P0](../../skills/balatro/scripts/r40/checkpoint/p0.json). It combines two Transformer value networks with a dueling action-value network and a shallow search over possible shop outcomes. The three networks are fitted offline using observed continuations. R25 remains the underlying player. No language model or PPO optimizer runs in this scoring path.

1. **Enumerate.** [R33](../../skills/balatro/scripts/r40/action33.py) keeps R25’s proposed plan at index zero, then compares legal purchases, rerolls, leaving and conditional sell-then-buy plans. A later purchase must be checked again after the sale.
2. **Simulate.** [R34](../../skills/balatro/scripts/r40/sim34.py) samples cards without replacement from the reconstructed owned multiset. The [C++17 helper](../../skills/balatro/scripts/r40/roll34.cpp) estimates blind strength. [R35](../../skills/balatro/scripts/r40/chance35.py) samples possible shelves and pack contents from compact historical observations. Search uses no actual future offer, draw order, face-down identity or game seed. Special Jokers, bosses and growth effects can be approximate.
3. **Observe different first moves.** During collection, alternative actions from a common shop were followed to a terminal outcome by R25. Several labels can share an ending. Unobserved actions carry no outcome supervision. The training, tuning and diagnostic partitions are disjoint by source game.
4. **Learn several targets.** [R37](../../skills/balatro/scripts/r40/reward37.py) includes victory, progress, survival and a small liquidity term. The liquidity component is capped at $25 and requires four more blinds survived or a win. Winning sets the composite target to 1. [R38](../../skills/balatro/scripts/r40/duel38.py) scores masked action sets using 196 features per candidate. The later generations place more weight on difficult training cases.
5. **Look ahead.** [R39](../../skills/balatro/scripts/r40/search39.py) evaluates feasible replies *within* each simulated reveal and averages over reveals. Subsequent rerolls incur their own fees. [R40](../../skills/balatro/scripts/r40/gate40.py) blends G2’s relative score with the search estimate and accounts for fees, risk, rent and lost interest. A utility is a within-shop ranking score.
6. **Limit interventions.** P0 evaluates up to three eligible decisions per shop in Antes 2–7 and changes at most one. It may choose to buy a pack. After the pack opens, R25 selects its contents. R25 also handles hands, discards and Joker order.

The deployed networks store 1,277,444 distinct parameters after counting the shared value encoder once. G2 disables its item-identity path, leaving 41,856 of those parameters unused and 1,235,588 in the active architecture. These figures exclude the R25 rules and weights.

### Keep selection separate from testing

Two value networks were fitted from 25,779 shop exits in 2,027 older R19–R21 runs, with 1,782 runs for fitting and 245 for validation. The three action networks G0, G1 and G2 used these separate development partitions.

| Partition | Allocated starts | Starts with usable decisions | Shop positions | Legal options | Options with outcomes |
|---|---:|---:|---:|---:|---:|
| Train | 768 | 742 | 3,382 | 26,655 | 12,227 |
| Tune | 128 | 128 | 604 | 4,818 | 2,207 |
| Diagnostic holdout | 128 | 126 | 584 | 4,568 | 2,125 |

The training pipeline compared 96 configurations and shortlisted three. A 132-group screen selected two new finalists for a 120-group confirmation. Across the 252 development groups, P0 won 32 games and P1 won 31. R25 won 31, R32 won 35. P0 advanced as the leading new candidate. In confirmation alone, P0 tied R25 at 15 and trailed R32 at 19. The project's stricter rule for changing the default required outperforming both references in confirmation, pooled development and the independent test. The [selection record](models/selection.json) preserves the decision to keep the existing default. None of those 252 groups contributes to the 500-group headline.

The separate [holdout diagnostic](models/diagnostic.json) was computed after selecting the model. The Q win head had Brier score 0.1172 against 0.1478 for a constant predictor. Across 325 observed win/loss action pairs within a shop, that head ordered 190 correctly, while the value search ordered 215 correctly. The diagnostic concerns observed branches with R25 continuations. It cannot estimate whole-game performance under repeated R40 interventions.

## Recompute the scores

The local build supports macOS and Linux with `c++` on PATH. Neural commands use Python 3.11+, NumPy 2+ and PyTorch 2.6+. The reference CPU environment used Python 3.13.15, NumPy 2.5.5 and PyTorch 2.16.0 on Apple Silicon. Use a clean environment. Keep Python assertions enabled.

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r skills/balatro/scripts/r40/requirements.txt
export PYTHONHASHSEED=0 OMP_NUM_THREADS=2 VECLIB_MAXIMUM_THREADS=2 OPENBLAS_NUM_THREADS=1
python skills/balatro/scripts/r40/shops.py build
python skills/balatro/scripts/r40/shops.py self-test
python skills/balatro/scripts/r40/shops.py case 91 --rescore
python skills/balatro/scripts/r40/shops.py shop --cash 11
python research/r40/verify.py --bootstrap --shops
python research/r40/reproduce.py
python research/r40/replay.py --group 91
```

- `verify.py` validates the packaged data hashes, triplets, recorded result exceptions, stage totals, Wilson intervals, discordant pairs, exact tests and Holm adjustment. `--shops` additionally checks all recorded candidate rankings and per-run accounting. `--bootstrap` recomputes the paired intervals with NumPy.
- `reproduce.py` checks all five checkpoints, computes the shortlist and reproduces the held-out action diagnostics. It verifies that removing outcome labels and episode IDs leaves the Q predictions unchanged.
- `replay.py` recomputes scores on the recorded candidate sets. Omit `--group 91` for the entire benchmark. This invokes many local blind simulations and can take much longer than the table checks. It checks decisions, proposed indices, guards and search counts, with a score tolerance of 0.00001. Add `--strict` to require matching feature, rounded Q and search-summary fingerprints. Some hardware and library combinations may produce different rounding.
- `shops.py shop` starts a fresh actor with an empty transaction history. A replay uses the original candidate list for the decision, which can reflect purchases or rerolls earlier in the same shop.

To fit two value networks and three action networks again, choose a **new** directory outside the skill and research inputs. The example writes into the ignored `.local` directory. This step needs the Python dependencies, with no game or compiler.

```sh
python research/r40/reproduce.py --fit .local/r40-refit
```

The command compares the refitted tensors, metrics and selection with the released files and writes `replication.json` in the new directory. It reports byte equality separately from numerical agreement. Reuse a different new path on each invocation.

## Files and scope

| File | Interpretation |
|---|---|
| [games.csv](results/games.csv) | One result per group and controller. `position` is execution order in the triplet. `won` uses the verified result, `boss8` marks a final boss encounter, and `score` / `target` refer to the terminal blind. `raw_flag` counts a losing run with an internal win flag. `rescued` identifies a confirmed below-target win. |
| [first-differences.csv](results/first-differences.csv) | One row per group and pair in A–B order. `step=0` means identical recorded actions. `phase` and `same_shop` distinguish the common shop from a hand-stage difference. `item_a` / `item_b` identify the immediate buy or sale where applicable. |
| [r40.json.gz](results/r40.json.gz) | A compressed JSON array with one record per line. [recordings.py](recordings.py) streams it. Each record has a public observation, candidate plans, scores, checks and zero-based proposal and acceptance indices. The first plan is the R25 proposal. `visit` is the one-based R40 decision number within that run. |
| [r32.json.gz](results/r32.json.gz) | The 62-feature rows and scores for the **2,789** R32 decisions on these same starts. The scorer uses the existing [R32 checkpoints](../../skills/balatro/scripts/r32/checkpoint). |
| [data](data) | Numeric NPZ arrays with JSON metadata. `g`, `ids` and `j` encode the public board. `x` encodes candidates, `legal` masks padding, `seen` identifies measured continuations, and `target` contains supervised outcomes. `episode` groups rows for data processing only. |
| [models](models) | G0 and G1 weights, five training records, configuration scores, selection results and diagnostics. The [skill checkpoints](../../skills/balatro/scripts/r40/checkpoint) hold both deployed value networks, G2, P0, the calibration and the empirical offer pools. |

In `games.csv` the fields `spend_all` and `rerolls_all` cover the full run. The midgame fields `exits`, `cash`, `keep25`, `passed`, `paid`, `free`, `spend`, `paid_below25` and `cross25` cover Antes 3–6. `cash` sums cash across shop exits. `keep25` counts exits with at least $25. `cross25` counts a paid reroll starting at or above $25 and ending below it. `minus_ante` counts voucher purchases across the full run.

Across 487 runs with eligible R40 decisions, the scorer evaluated **12,840 shops or decision points**, **104,309 candidate plans**, **830,380 nodes** and **713,591 simulation evaluations**. Some shops were evaluated multiple times. R40 changed the reference proposal 1,570 times in 429 runs, with 993 buys, 272 exits, 181 swaps and 124 rerolls. These are changes relative to the local R25 proposal at the same point, including decisions after the policies had already diverged.

[Research checksums](checksums.json) and the [skill manifest](../../skills/balatro/scripts/r40/manifest.json) cover the data and weights. The public files omit raw logs, game seeds, proprietary game assets, save files and the live experiment runner. They support auditing these results and refitting from the released features. Generating new in-game continuations or independently verifying the original result screens requires a separate game setup and evidence.
