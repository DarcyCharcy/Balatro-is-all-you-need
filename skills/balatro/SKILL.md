---
name: balatro
description: "Coach or play Balatro (小丑牌) from screenshots or a live desktop game, especially macOS Balatro+. Use for scoring, card and Joker order, shops, Ante 8 runs, stake progression, unlocks, run reviews and offline Red Deck Gold Stake (红牌金注) policy experiments, including R40 and R32 shop decisions. Supports English and Chinese. Use a phone-specific skill for iPhone mirroring."
---

# Balatro is all you need

Respond in the player's language. Treat the visible game as the source of truth. Commands below are relative to this skill directory, regardless of the current workspace. Core calculators use the Python standard library. Recorded R40 and R32 cases use the standard library. Neural scoring needs NumPy and PyTorch. R40 scoring, new R32 shortlists and R22 examples also need C++17.

## Pick the requested mode

- **Coach / 教练** — Read the supplied image or authorized game view. Give the exact cards, intended left-to-right order, estimated points, assumptions and one fallback. Never send inputs in this mode.
- **Play / 实战** — Use app-specific screenshot and gesture tools only when the player requests play. Read [controls](references/controls.md) first. A request to continue means resume the existing run. Starting over, repeated attempts, moving between decks and Endless mode each follow the user's actual goal.
- **Collect / 收藏** — Check the active profile and current collection against [unlock routes](references/collection.md). Separate a condition met, an item found, and a persistent collection entry. Preserve a viable winning line when collecting incidental items.
- **Review / 复盘** — Use the supplied evidence or [local run log](references/session.md). Separate confirmed results from hypotheses. Keep private history out of shared files.
- **R40 / 商店决策** — For R40, paired full-run results or a new Red Deck, Gold Stake shop, read the [R40 guide](references/r40.md) or [中文说明](references/r40-zh.md). For a quiz start with `python3 scripts/r40/shops.py case 91 --prompt en` (use `zh` for Chinese). Wait for the player's choice before revealing the case and its contrasting example 345. Distinguish a recorded decision, a rescore and a fresh shop. Compare final results by matched opening. A ranking utility is meaningful only within the current shop. Never supply hidden state or infer that one purchase caused the ending. This optional offline tool does not take over live play.
- **R32 / 商店复盘** — For R32 or its four-blind reroll comparisons, read the [R32 guide](references/r32.md) or [中文说明](references/r32-zh.md). For a quiz, show the requested case with `python3 scripts/r32/shops.py case 58 --prompt en` (use `zh` for Chinese) and wait for the player’s choice. Omit the prompt flag to reveal the routes. Distinguish the recorded continuation from a new score and report which controller acted. Never infer a whole-run win probability from four blinds or a model utility. Use a matching visible input for new inferences.
- **R22 / 开局** — For the older checkpoint, an opening hand or the synthetic shop, read the [R22 guide](references/red-gold.md). Start with `python3 scripts/red_gold/advise.py info`. State any experimental override.

If control is unavailable, say what is missing and continue with any available screenshot. Use only the normal game UI. Do not read or edit game saves, change cloud settings, inject code, install mods or take over the system pointer. Pause input immediately on a player takeover or stop request.

## Play one decision at a time

1. Read deck, stake, ante, blind and rule, round score, target, hands, discards, money, Joker row, consumables and remaining cards. Identify debuffs, face-down cards and any forced selection. For unlocks check that the run is standard and unseeded.
2. Compute the gap `max(0, target − round score)`. Compare a reliable line to a higher-risk draw. Use [the playbook](references/playbook.md) for deck, shop, boss and discard decisions.
3. For a close hand, use [the calculator guide](references/calculators.md). `scripts/hands.py` enumerates standard subsets. `scripts/score.py` models explicit scoring phases. Input only effects that actually apply. Check the preview when a Joker, challenge or boss changes the rules.
4. **Reassess every Joker change.** After a purchase, sale, debuff, expiry, scaling change or shuffle, put independent +Mult before active ×Mult greater than 1. Recompute copying, first-card triggers and positional effects before moving anything.
5. **按住拖动，核对后再出牌。** For Glass or Red Seal cards, hold and drag toward the right end of the selected play. Resolve additive retriggers before Glass when useful. Compare exceptions such as Photograph or Hanging Chad. If the order is already correct, leave it in place.
6. Read a fresh frame after moving. Identify the raised cards again by rank, suit, variant and physical copy. Compare their actual order and preview to the plan before Play or Discard. A submitted drag proves nothing about the outcome. If it failed, recompute using the observed order or choose a safer line. Never substitute a tap for a drag.
7. Wait for the next stable decision state. Re-read points, remaining actions, draws, consumables, money and Joker changes. On a timeout, inspect before retrying. At each shop, assess the next boss and the cost of losing an interest tier.

## End a run accurately

Confirm an Ante 8 victory on the actual win screen. A target reached on a small or big blind is insufficient. Report deck, stake, final boss score and any verified unlocks. Read [session tracking](references/session.md) for multi-run rotation and logging. If a higher stake disappears, record the discrepancy and follow the player's switch or retry policy. Never silently lower difficulty or start Gold when it was excluded.
