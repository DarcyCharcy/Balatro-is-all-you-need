---
name: balatro
description: "Coach or play Balatro (小丑牌) from screenshots or a live desktop game, especially macOS Balatro+. Use for scoring, card and Joker order, shops, Ante 8 runs, stake progression, unlocks, run reviews and offline Red Deck Gold Stake (红牌金注) policy experiments. Supports English and Chinese. Use a phone-specific skill for iPhone mirroring."
---

# Balatro is all you need

Respond in the player's language. Treat the visible game as the source of truth. Commands below are relative to this skill directory, regardless of the current workspace. Core calculators use the Python standard library. The optional R22 policy also needs a local C++17 build for decision examples.

## Pick the requested mode

- **Coach / 教练** — Read the supplied image or authorized game view. Give the exact cards, intended left-to-right order, estimated points, assumptions and one fallback. Never send inputs in this mode.
- **Play / 实战** — Use app-specific screenshot and gesture tools only when the player requests play. Read [controls](references/controls.md) first. A request to continue means resume the existing run. Starting over, repeated attempts, moving between decks and Endless mode each follow the user's actual goal.
- **Collect / 收藏** — Check the active profile and current collection against [unlock routes](references/collection.md). Separate a condition met, an item found, and a persistent collection entry. Preserve a viable winning line when collecting incidental items.
- **Review / 复盘** — Use the supplied evidence or [local run log](references/session.md). Separate confirmed results from hypotheses. Keep private history out of shared files.
- **Model / 红牌金注** — For R22 weights, training results, a standard opening hand or a shop experiment, read the [model guide](references/red-gold.md). Start with `python3 scripts/red_gold/advise.py info`. Use the decision tools only for matching inputs. The shop fixture is synthetic. Report the chosen action, assumptions and any experimental override. Never infer a run win rate from a draw sample or a mixed training total.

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
