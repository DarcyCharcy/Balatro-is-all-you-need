# Balatro is all you need

[简体中文](README_CN.md) · [Installable skill](skills/balatro/SKILL.md) · [R40 shop model](skills/balatro/references/r40.md) · [R32 shop model](skills/balatro/references/r32.md) · [Changelog](CHANGELOG.md) · [Releases](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases) · [MIT](LICENSE)

A Codex skill for **playing and coaching Balatro from the screen**. Show it a hand, ask what clears the blind, or let it play through a supported desktop connection. The agent reads the game. Small Python tools check the math.

## R40 · 75 wins in 500 Red Deck, Gold Stake runs

[![R40 won 75 of 500 starts. R32 won 57. Each square is one matched start. Download the offline results.](docs/r40/cover.svg)](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.4.0/r40-results.html)

At Ante 3 you have **$24**. Would you spend $10 on Hieroglyph for an extra Ante if it meant playing one fewer hand per round? R40 bought it in group 91 and won. R25 and R32 left the shop and both lost at Ante 6. In group 345, R40 bought the same voucher and lost. Both references won.

**[Download the interactive report](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.4.0/r40-results.html)** and open it in a browser. Filter 500 matched starts by outcome, inspect the first different action or play eight selected shops before revealing the choices.

Each frozen controller played all 500 starts in an isolated macOS Steam setup. R40 won **75/500 (15.0%)**, R32 won **57/500 (11.4%)** and R25 won **56/500 (11.2%)**. Against R32, R40 won 39 starts that R32 lost and lost 21 that R32 won. The difference was **+3.6 percentage points** with a 95% paired interval of +0.6 to +6.6 points. A full run includes later decisions and random events. An individual purchase cannot explain the entire difference.

[Get v0.4.0](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/tag/v0.4.0) · [Standalone skill ZIP](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.4.0/balatro-v0.4.0.zip) · [Run the R40 model](skills/balatro/references/r40.md) · [Reproduce the experiment](research/r40/README.md) · [1,500 outcomes](research/r40/results/games.csv)

## Earlier release · R32 · You have $25. Would you reroll?

[![R31 leaves with $25. R32 rerolls and leaves with $20. Compare both routes.](docs/r32/cover.svg)](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.3.0/r32-shops.html)

Ante 4. The Big Blind wants 13,500 points. You have Riff-Raff, Blueprint, Swashbuckler, Golden Joker and Hack, in that order. Would you protect your interest or spend five dollars to see a new shop row?

<details>
<summary>Reveal both routes for shop 58</summary>

R31 left with 25 dollars and the run cleared all four tracked blinds. R32 paid five to reroll, left with 20 and cleared two. In shop 63, the reroll route cleared four while the Arcana Pack route lost the next blind. We observed just one continuation per action, so either example in isolation can be misleading.

</details>

**[Download the interactive replay](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/download/v0.3.0/r32-shops.html)** and open the HTML file locally. Pick an action before revealing what happened. Explore 286 held-out shop decisions, including 119 where R31 and R32 disagree.

The [v0.3.0 release](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases/tag/v0.3.0) includes the frozen R32 weights, offline inference and a [reproducible comparison](research/r32/README.md). Across the same 100 new Red Deck, Gold Stake seeds per model, R32 won **14** runs and R25 won **17**. The paired difference was −3 percentage points, with a 95% interval of −10 to +3. The experiment did not establish a gain.

## Try it in Codex

Paste this into Codex to install the standalone skill from GitHub.

```text
$skill-installer install https://github.com/DarcyCharcy/Balatro-is-all-you-need/tree/main/skills/balatro
```

Start a new turn and mention `$balatro`. If it is missing from the skill picker, restart Codex. To pin this release, replace `main` with `v0.4.0`. A manual installation only needs the [balatro folder](skills/balatro) under `$CODEX_HOME/skills/`, normally `~/.codex/skills/`. Keep any existing personal version separate.

**Compare a shop decision**

> $balatro Show me R40 shop 91. Let me choose first. Then compare the outcome with group 345 and explain why the same voucher is interesting.

**Coach from an image**

> $balatro I need 14,876 more points. Which cards should I play, in what order, and what can go wrong? Explain only.

**Play on a supported desktop**

> $balatro Continue the current run through Ante 8. Use only game-window controls. Check each drag and stop on the win or loss screen.

**Review a collection**

> $balatro Check which Jokers in these collection pages are locked or simply undiscovered. Give me the shortest route to Merry Andy.

## What runs where

| Capability | Requirements |
|---|---|
| Read a hand or explain a shop | A vision-capable Codex session and an image or permitted game view |
| Compare plays, retriggers and Joker order | Python 3.9+ with the standard library |
| Inspect R40 shops and full runs | Python 3.9+ or the downloadable HTML report |
| Recompute R40 scores | Python 3.11+, NumPy, PyTorch and a C++17 compiler on macOS or Linux |
| Inspect R32 shop cases | Python 3.9+ or the downloadable HTML replay |
| Recompute R32 scores | Python 3.11+, NumPy and PyTorch. A new visible shop also needs the C++17 helper |
| Run the optional R22 decisions offline | Python 3.9+ and a C++17 compiler on macOS or Linux |
| Play, discard, shop or continue a run | A running copy of Balatro and a host that can inspect and control its window |
| Optional native gestures | macOS Balatro+ on Apple Arcade, Swift and existing screen capture and Accessibility access |
| Review wins, losses and progression | Optional local SQLite log, recorded on request |

The skill has no game mod, save editor, network client or bundled game assets. It does not install a background service. Live input depends on the host. The experimental Mac adapter sends one gesture to the game process at a time. Some background drags may be ignored. The agent must observe the actual order before scoring a move.

## Inspect the R40 decisions

From the full repository root, these commands use only Python 3.9+ and its standard library.

```sh
python3 skills/balatro/scripts/r40/shops.py case 91 --prompt en
python3 skills/balatro/scripts/r40/shops.py case 91
python3 skills/balatro/scripts/r40/shops.py case 345
python3 research/r40/verify.py --shops
```

R40 compares purchases, swaps, rerolls and leaving during Antes 2–7. It changes at most one decision per shop. Follow the [inference guide](skills/balatro/references/r40.md) to keep the group 91 board fixed and change the balance from $24 to $11. The [research directory](research/r40/README.md) covers the full experiment and reproduction steps.

## Inspect the R32 decisions

From the repository root, these commands use only standard Python.

```sh
python3 skills/balatro/scripts/r32/shops.py case 58 --prompt en
python3 skills/balatro/scripts/r32/shops.py case 58
python3 skills/balatro/scripts/r32/shops.py case 63
python3 research/r32/verify.py
```

The shop cases use one continuation per action. R26 plays on for up to four blinds after each first move. The separate [600-game table](research/r32/results/games.csv) records six frozen controllers playing full runs on macOS. These figures apply to the experiment, separate from screenshot coaching. See [run the model on your own shop](skills/balatro/references/r32.md) or [reproduce all three generations](research/r32/README.md).

## Reproduce a scoring example offline

![A Glass Queen before a Jack scores 12,286. Moving her to the end scores 15,078 against a gap of 14,876.](docs/first-hand.svg)

That extra **2,792** wins the blind. Smiley Face adds +5 Mult for each face card. Playing the Jack first lets Glass double the Jack's bonus. The example uses 179 Chips, 6 starting Mult, two final multipliers of ×1.56 and ×2, and no Lucky bonus. [Inspect the exact inputs](skills/balatro/references/glass.json).

From the repository root, no game, login or third-party Python package is needed.

```sh
python3 skills/balatro/scripts/score.py demo --optimize played,jokers --trace
```

The expected output includes `as_shown.score = 12286`, `candidate.score = 15078` and `gain = 2792`. The candidate is a proposed order. Its score only applies once that order is visible.

To search a different hand, type cards from left to right. Here `:g` marks Glass, `:r` marks a Red Seal, `:s` marks Steel and `face=m5` models a +5 reaction on each scoring face.

```sh
python3 skills/balatro/scripts/hands.py QS:g JS TS:r 9S 7S KS:s 4D AC \
  --on-score face=m5 --joker x2 --need 10000 --optimize --top 1
```

The best candidate selects positions **1, 2, 3, 4, 6** and proposes **2, 4, 6, 3, 1**. It scores 13,038 after reordering, compared with 9,858 as shown.

The enumerator recognizes 12 ordinary hand categories and accepts levels, selected card effects and explicit Joker reactions. It cannot infer hidden cards, inspect the game on its own or simulate every Joker. Explicit first-card effects can reverse the answer. Try the [Photograph and Hanging Chad example](skills/balatro/references/calculators.md#when-glass-belongs-first). Copy targets and changing boss rules need separate scenarios. See the [calculator guide](skills/balatro/references/calculators.md) for the exact limits.

## R22 · An opening hand and a fixed shop

Would you break up a pair of Kings to chase a Flush? With **K♠ K♦ 9♠ 7♠ 4♠ 3♦ 2♣ J♥** against the first Small Blind, R22 discards **3♦ 2♣ J♥**. It keeps both routes open. Replace the eight codes to try your own unmodified opening hand.

```sh
python3 skills/balatro/scripts/red_gold/advise.py info
python3 skills/balatro/scripts/red_gold/advise.py build
python3 skills/balatro/scripts/red_gold/advise.py opening KS KD 9S 7S 4S 3D 2C JH
python3 skills/balatro/scripts/red_gold/advise.py shop --cash 34
```

The shop is a fixed example. R22 spends $6 on Card Sharp. Change `34` to `5` and it leaves. The commands make one decision at a time without launching a game. The [model guide](skills/balatro/references/red-gold.md) covers assumptions, the alternative shop branch and the training process.

**Results.** The R22 series included 860 training games and 300 frozen evaluation games. Across three snapshots, the rule-based control won 19/150 and the adaptive policy won 17/150. The v0.2.0 update 53 has no separate frozen evaluation in this series. These figures measure the isolated experiment only. [View the grouped results](skills/balatro/references/r22-results.json).

The [R23 and R24 previews](research/preview) still use [R22 weights](skills/balatro/scripts/red_gold/r22.json).

## Inside the skill

- [Playbook](skills/balatro/references/playbook.md) covers the 15 decks, shop tradeoffs and boss decisions.
- [Controls](skills/balatro/references/controls.md) explains selection checks, held drags and the optional Mac adapter.
- [Collection routes](skills/balatro/references/collection.md) distinguish meeting a condition from finding an item.
- [Sessions](skills/balatro/references/session.md) keeps a win separate from a newly visible stake. Run data stays local.

## Test or contribute

```sh
python3 -m unittest discover -s tests -v
# Optional on macOS. Uses synthetic windows and sends no input.
swift skills/balatro/scripts/mac.swift self-test
```

Tests cover scoring, hand recognition, order comparisons, preview mismatches, progression, the checkpoint digest and isolated installation. With a C++ compiler they also exercise offline decisions. The preview comparison additionally uses Git. These tests do not establish a game win rate or confirm background drag behavior on your Mac.

To report a scoring discrepancy, include a minimal card list, hand level, ordered effects and observed score. Remove personal data. For a new effect, include one example where it applies and one where it must stay inactive.

The [MIT license](LICENSE) covers this project's code, model parameters, documentation and original diagram. This is an independent fan project, unaffiliated with LocalThunk, Playstack or OpenAI. Balatro belongs to its respective rights holders. See [Balatro's FAQ](https://www.playbalatro.com/faq) and [OpenAI's skill documentation](https://developers.openai.com/codex/skills/).
