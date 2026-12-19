# Balatro is all you need

[简体中文](README_CN.md) · [Installable skill](skills/balatro/SKILL.md) · [Red Deck model](skills/balatro/references/red-gold.md) · [Releases](https://github.com/DarcyCharcy/Balatro-is-all-you-need/releases) · [MIT](LICENSE)

A Codex skill for **playing and coaching Balatro from the screen**. Show it a hand, ask what clears the blind, or let it play through a supported desktop connection. The agent reads the game. Small Python tools check the math.

![A Glass Queen before a Jack scores 12,286. Moving her to the end scores 15,078 against a gap of 14,876.](docs/first-hand.svg)

That extra **2,792** wins the blind. Smiley Face adds +5 Mult for each face card. Playing the Jack first lets Glass double the Jack's bonus. The example uses 179 Chips, 6 starting Mult, two final multipliers of ×1.56 and ×2, and no Lucky bonus. [Inspect the exact inputs](skills/balatro/references/glass.json).

**New in v0.2.0** · Try an opening hand or a shop decision with the [Red Deck, Gold Stake policy](skills/balatro/references/red-gold.md). The release includes the [R22 weights](skills/balatro/scripts/red_gold/r22.json), inference code and results from 1,160 games. The [R23 and R24 experiments](research/preview) are available separately in the repository.

## Try it in Codex

Paste this into Codex to install the standalone skill from GitHub.

```text
$skill-installer install https://github.com/DarcyCharcy/Balatro-is-all-you-need/tree/main/skills/balatro
```

Start a new turn and mention `$balatro`. If it is missing from the skill picker, restart Codex. To pin this release, replace `main` with `v0.2.0`. A manual installation only needs the [balatro folder](skills/balatro) under `$CODEX_HOME/skills/`, normally `~/.codex/skills/`. Keep any existing personal version separate.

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
| Run the optional R22 decisions offline | Python 3.9+ and a C++17 compiler on macOS or Linux |
| Play, discard, shop or continue a run | A running copy of Balatro and a host that can inspect and control its window |
| Optional native gestures | macOS Balatro+ on Apple Arcade, Swift and existing screen capture and Accessibility access |
| Review wins, losses and progression | Optional local SQLite log, recorded on request |

The skill has no game mod, save editor, network client or bundled game assets. It does not install a background service. Live input depends on the host. The experimental Mac adapter sends one gesture to the game process at a time. Some background drags may be ignored. The agent must observe the actual order before scoring a move.

## Reproduce the example offline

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

## Try the Red Deck policy

Would you break up a pair of Kings to chase a Flush? With **K♠ K♦ 9♠ 7♠ 4♠ 3♦ 2♣ J♥** against the first Small Blind, R22 discards **3♦ 2♣ J♥**. It keeps both routes open. Replace the eight codes to try your own unmodified opening hand.

```sh
python3 skills/balatro/scripts/red_gold/advise.py info
python3 skills/balatro/scripts/red_gold/advise.py build
python3 skills/balatro/scripts/red_gold/advise.py opening KS KD 9S 7S 4S 3D 2C JH
python3 skills/balatro/scripts/red_gold/advise.py shop --cash 34
```

The shop is a fixed example. R22 spends $6 on Card Sharp. Change `34` to `5` and it leaves. The commands make one decision at a time without launching a game. The [model guide](skills/balatro/references/red-gold.md) covers assumptions, the alternative shop branch and the training process.

**Results.** The R22 series included 860 training games and 300 frozen evaluation games. Across three snapshots, the rule-based control won 19/150 and the adaptive policy won 17/150. The released update 53 has no separate frozen evaluation in this series. These figures measure the isolated experiment only. [View the grouped results](skills/balatro/references/r22-results.json).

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
