# R23 and R24 policy previews

[Stable R22 model](../../skills/balatro/references/red-gold.md) · [R22 中文说明](../../skills/balatro/references/red-gold-zh.md)

**Experimental code only.** The previews reuse the R22 update 53 weights, initialize new controls at their defaults and enable the corresponding trials. There is no R23 or R24 game-series checkpoint or performance claim in this release. The [R32 shop model](../../skills/balatro/references/r32.md) is independent of these previews.

From the repository root with Python 3.9+, Git and a C++17 compiler on macOS or Linux, run

```sh
python3 research/preview/compare.py --cash 34
```

[compare.py](compare.py) copies the R22 model to a temporary directory, builds its sampler, applies the two source patches in order and runs [probe.py](probe.py) in a fresh process for each version. The JSON lists the active code, source checkpoint, defaulted scalars and action. All three can choose the same action. The test verifies integration on one synthetic shop. No live game, training or permanent source edits are involved.

| Code | Main changes | Source |
|---|---|---|
| R23 | Estimate early payouts and lost interest. Reserve a possible boss reroll against Violet Vessel. | [Income](earnings.py), [payout prior](pay_prior.py), [boss rule](vessel_guard.py), [integration](r23.patch) |
| R24 | Estimate the value of paying to reroll versus leaving, in situations supported by prior observations. | [Adjustment](refresh_edge.py), [feature order](edge_terms.py), [aggregate prior](refresh_prior.py), [integration](r24.patch) |

R23 uses historical payout coefficients with an empty online correction. R24 adds a regularized estimate initialized from aggregate statistics for 14,503 earlier training decisions. These figures count choices, including multiple ones per run. The patches include only policy changes. A private launcher, data collection and training scheduler are outside this example.

## 中文

在仓库根目录运行上面的命令，程序会在临时目录中按顺序加载 R22、R23、R24 的决策代码，比较同一家模拟商店。R23 试算前期收入、利息和面对 Violet Vessel 时更换首领的费用。R24 在此基础上，估算花钱刷新相对直接离店的收益。14,503 指早期训练中的刷新决策数，同一局可以有多次决策。

三个版本都使用 R22 第 53 次更新后的参数。新参数从各自的默认值起步，`defaulted_scalars` 会列出具体名称。后两版属于代码预览，尚无对应的独立实战成绩。程序不会改动已安装的 Skill。
