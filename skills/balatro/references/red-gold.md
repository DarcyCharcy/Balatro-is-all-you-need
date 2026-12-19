# Red Deck, Gold Stake · R22

[中文说明](red-gold-zh.md) · [Checkpoint](../scripts/red_gold/r22.json) · [Results](r22-results.json)

**Task.** Choose one action from a visible position. The release contains the R22 policy with its 53rd smoothed scalar update, the decision models at the end of that run series and the source for the draw sampler. It is a hybrid of hand evaluation, sampling, rules and learned weights. The skill's screenshot workflow and exact effect calculators remain independent.

## Run a decision

From the installed `balatro/` directory, use Python 3.9+ with the standard library. The first command verifies the checkpoint and prints model sizes without a compiler. The second uses `c++` (C++17, macOS or Linux) to compile [drawcalc.cpp](../scripts/red_gold/drawcalc.cpp) locally into `scripts/red_gold/.build/`. Use a writable copy. No package installation, game, login or network connection is needed.

```sh
python3 scripts/red_gold/advise.py info
python3 scripts/red_gold/advise.py build
python3 scripts/red_gold/advise.py opening
python3 scripts/red_gold/advise.py opening AS KS QS JS TS 3H 4D 5C
python3 scripts/red_gold/advise.py shop --cash 34
python3 scripts/red_gold/advise.py shop --cash 5
python3 scripts/red_gold/advise.py shop --cash 34 --all-offers
```

**Opening.** Use exactly eight distinct, ordinary cards. Enter the rank (`23456789TJQKA`) followed by the suit (`SHDC`). Positions start at 1 from the left. This fixture fixes the first Small Blind at 300, four hands, three discards, $4, level-one hands, an unmodified Red Deck, no Jokers or consumables and The Wheel as the scheduled boss. Check these assumptions before using it to coach a real hand. If the deck, modifiers or situation differ, use the [calculators](calculators.md) and [playbook](playbook.md).

| Visible hand | R22 action | Interpretation |
|---|---|---|
| K♠ K♦ 9♠ 7♠ 4♠ 3♦ 2♣ J♥ | Discard 6, 7, 8 | Keep both Kings and all four spades. A spade can complete a Flush. |
| A♠ K♠ Q♠ J♠ 10♠ 3♥ 4♦ 5♣ | Play 1–5 | The Straight Flush scores (100 + 51) × 8 = 1,208. |

When present, `sample_mean_score` and `sample_clear_fraction` summarize a simulated draw for the proposed discard. The sampler builds a surrogate stock from visible information. The fraction estimates how often the next play clears the current gap in that sample. It says nothing about winning the run.

**Shop.** The synthetic Ante 4 shop has no owned Jokers, a $6 Card Sharp, a $7 Hologram and a $5 reroll. With $34, the frozen policy buys Card Sharp and keeps $28. With $5, it leaves. Only the balance varies. The checkpoint selects `_market_trial = 0`, which shortlists a purchase before comparing it with a reroll or departure. The explicit `--all-offers` override evaluates both buys, reroll and departure together at $34. It changes the in-memory profile for this call only. A real shop has additional context. Inspect [scenarios.py](../scripts/red_gold/scenarios.py) before designing another experiment.

## What is learned

1. [policy.py](../scripts/red_gold/policy.py) defines the 48 bounded controls. [learn.py](../scripts/red_gold/learn.py) implements the scalar optimizer. Training uses opposing perturbations on independent starts, a bounded reward difference, adaptive steps and a smoothed estimate.
2. [power.py](../scripts/red_gold/power.py) dispatches a visible state to the action logic. [sampling.py](../scripts/red_gold/sampling.py) and [scoring.py](../scripts/red_gold/scoring.py) compare playing now with drawing. The evaluator approximates some interactions. Always recheck the game preview.
3. [adaptive.py](../scripts/red_gold/adaptive.py) uses nine groups of decision parameters. They cover hand choice, rerolls, action ranking, reroll impact, planning, offers, upgrade returns, Blue Seal credit and financing. Entries include grouped data as well as numeric weights. [decision_set.py](../scripts/red_gold/decision_set.py) gives shop credit for a verified win (56%), advancing two antes or winning sooner (27%) and clearing the next blind or winning sooner (17%). These are reward weights.
4. [advise.py](../scripts/red_gold/advise.py) checks SHA-256 against [the manifest](r22-results.json) and loads the evaluation profile with exploration disabled. The series ended after 860 training games. The first 848 supplied 53 complete batches of 16. Twelve games remained in the next scalar batch. The decision models also learn from settled training games between scalar updates.

## How to read the results

The original Red Deck Gold Stake experiment used an isolated local game runner. In each block, 256 training games preceded a frozen evaluation of 50 independent starts per arm. Both arms used the same smoothed scalar snapshot. The control used the earlier rule path. The adaptive arm enabled the learned decisions. Evaluation games did not update weights. The arms used different openings.

| Frozen scalar update | Earlier rules | Adaptive decisions |
|---|---:|---:|
| 16 | 10 / 50 | 7 / 50 |
| 32 | 4 / 50 | 8 / 50 |
| 48 | 5 / 50 | 2 / 50 |
| **Across blocks** | **19 / 150** | **17 / 150** |

There were **82 wins in 860 training games** and **36 in 300 evaluation games**. All 118 counted wins had confirmation at the Ante 8 boss. The mixed total of 1,160 includes exploration and changing policies. The adaptive arm finished two wins behind the control across the three evaluation blocks. These results do not establish an improvement. The series contains no separate frozen evaluation of update 53 and no measurement of the screen-based Codex skill.

The [aggregate JSON](r22-results.json) groups wins, games and the final ante histogram (`ante_counts` in Ante 1–8 order) by arm and update. `before` denotes the earlier rules, `after` the adaptive path. The release reproduces offline inference. Rebuilding the exact training history would require the original private traces and game environment. The archive omits them, along with start keys, game assets, saves, launchers and compiled libraries.
