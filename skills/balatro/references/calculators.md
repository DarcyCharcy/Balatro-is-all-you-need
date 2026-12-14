# Calculators

Read the hand from left to right. Copy the current hand levels, special cards and active effects from the game. These programs accept observations. They do not perform OCR, predict random rolls or evaluate arbitrary Joker text. Python 3.9+ is sufficient.

## Compare subsets with hands.py

```sh
python3 scripts/hands.py QS:g JS TS:r 9S 7S KS:s 4D AC \
  --on-score face=m5 --joker x2 --need 10000 --optimize --top 1
```

Here positions 1, 2, 3, 4 and 6 make a straight flush. The displayed order scores **9,858**. The candidate order **2, 4, 6, 3, 1** scores **13,038**. That second score is conditional on the new order being visible. The King is being played, so its Steel effect cannot trigger. The King and Jack each add 5 Mult before the Glass Queen doubles it. The Queen then gets its own +5.

Use `select` to locate cards in the original frame. Only `scoring` contributes card effects. `--optimize` changes the proposed play order and keeps the supplied Joker and held order fixed. Equivalent non-scoring kickers are collapsed. Use `--size` and `--require` for forced plays or to shed particular cards. The tool ranks points. Consider survival, cash, leveling, destruction risk and future draws separately.

| Input | Meaning |
|---|---|
| `AS 10H TD Q♣` | Rank then suit. Use 2–9, T or 10, J, Q, K, A and S/H/D/C or the four suit glyphs. |
| `X` | Stone, no rank or suit. `X:r` has a Red Seal. |
| `:g :m :b :w :s :l :a` | Glass, Mult, Bonus, Wild, Steel, Lucky, Gold. One enhancement per card. |
| `:r :d` | Red Seal and visibly debuffed. Read debuffs from the current screen. |
| `:f :h :p` | Foil, Holographic, Polychrome. One edition per card. |
| `QS:grp` | Queen of Spades with Glass, Red Seal and Polychrome. |
| `--level flush=3` | Repeat for every upgraded type that could matter. All others begin at level 1. |
| `--joker m10 --joker x2` | Independent final effects in actual order. Include only effects that apply to **all** candidate hands in this call. |
| `--on-score face=m5 --on-score face=again` | Give each scoring face card +5 Mult on each pass and one extra pass. |
| `--on-hold rank:K=x1.5` | Apply a held King reaction, such as Baron. Held Steel resolves before held Joker reactions. |
| `--on-score suit:H=m3` | Heart reaction. Other selectors are `all`, `face` and `rank:T`, etc. Quote compound rules such as `'rank:A=c20 m4'`. |
| `--size 5 --require 3` | Exactly five selected cards, including position 3. Repeat `--require` as needed. |
| `--only pair` or `--exclude flush` | Restrict the **named** hand. Repeat exclusions as needed. |
| `--plasma --flint --splash --smeared` | Flags for Plasma balance, halved base, all played cards scoring and same-color suits. Use only applicable flags. |
| `--need 2000` | Gap to the target. Compare `clears_as_shown` with `clears_if_reordered`. |

Hand names, in increasing classification priority, are `high`, `pair`, `two_pair`, `three`, `straight`, `flush`, `full_house`, `four`, `straight_flush`, `five`, `flush_house` and `flush_five`. A royal flush uses the straight-flush level. Aces can be high or low. Run `python3 scripts/hands.py --help` for the CLI.

Use the preview for exceptions such as Four Fingers or Shortcut. This classifier assumes ordinary hand recognition, a visible hand of up to 16 cards and at most five played. It does not model every challenge, hand-changing Joker, permanent chip upgrade, card transformation, copy chain or random effect. If only one hand activates a conditional Joker, compare separate calls and model its condition explicitly. A hand that **contains** a pair can have a different name.

### When Glass belongs first

Model Hanging Chad with two additional passes of the first scoring card, then Photograph with ×2 on every pass of the first scoring face. Supply other reactions in the actual Joker order.

```sh
python3 scripts/hands.py AS QS:g JS TS KS --size 5 --on-score first=again \
  --on-score first=again --on-score first-face=x2 --optimize --top 1
```

Here the Ace is first. The visible hand scores **5,536**. Moving the Glass Queen to the first scoring position gives **87,552** because Glass and Photograph both trigger on each of three passes. The enumerator checks every permutation when either position-dependent selector is used. It rejects combining these two selectors with debuffs, which require manual verification. The independent trigger calculator below does not attach these reactions automatically.

## Enter the exact trigger sequence with score.py

Start with hand Chips and Mult after any base adjustment. Enter only scoring cards in `played`, held reactions in `held`, and independent effects in `jokers`. Supply `current` and `target` as separate round totals. Apply plasma balancing only if active.

```sh
python3 scripts/score.py demo --optimize played,jokers --trace
```

The [worked example](glass.json) has 179 Chips after all card passes, 6 starting Mult, +5 for each scoring face, two late multipliers and a Red Seal Lucky 10 with no random bonus. This level 2 flush starts with 50 Chips. The 6 and 3 each include a +30 Bonus and +10 permanent chips. The two face cards produce different results.

| Visible order | Mult before the last two Jokers | Points | Margin against 14,876 |
|---|---:|---:|---:|
| Glass Q then J | 6 × 2 + 5 + 5 = 22 | 12,286 | −2,590 |
| J then Glass Q | (6 + 5) × 2 + 5 = 27 | 15,078 | +202 |

The Red Seal Lucky card goes before Glass to preserve upside. With a plain Glass card and no additions between triggers, moving it might change nothing. Do not risk a misclick for an imaginary gain.

For an exact current hand, pass a JSON path or supply JSON on stdin.

```sh
python3 scripts/score.py - --optimize held,jokers --trace <<'JSON'
{
  "chips": 10, "mult": 2, "current": 0, "target": 2500,
  "played": [{"id":"AH","effects":"c11"},{"id":"AC","effects":"c11"}],
  "held": [{"id":"steel 8","steel":true},{"id":"Q","effects":"m13"}],
  "jokers": [{"id":"double","effects":"x2"},{"id":"flat","effects":"m30"}]
}
JSON
```

- `cN` adds integer Chips, `mN` adds Mult and `xN` multiplies Mult by a factor of at least 1. Put space-separated effects in exact trigger order. The script does not infer any effect from a label.
- `glass: true` prepends ×2 to a played card's effects. `steel: true` prepends ×1.5 to a held card's effects. Add rank chips, bonuses, editions and ordered Joker reactions yourself. Use these booleans only once, avoiding double counting.
- `red: true` adds one full pass. `extra: 2` adds two more passes. `debuffed: true` skips the item. Different reactions on different passes must be calculated manually. Do not apply a scoring-card reaction a second time in the final Joker group.
- `"fixed": ["jokers"]` marks a group as position-dependent. Optimizing it is rejected. If swapping cards changes a copy target, the first face, a retrigger, a debuff or any input, evaluate separate fixed scenarios. Compare the actual sequence after the swap.
- Every independent item acts on Mult as `a × M + b` with nonnegative increments. A comes before B when `bA × (aB − 1) ≥ bB × (aA − 1)`. This places +Mult before pure ×Mult and handles mixed items. Equal-value card orders prefer Red Seals late and Glass last where the tie permits. Reordering does not cross phases.
- `as_shown` always uses the given order. `candidate` reports an alternative if requested. Arithmetic uses exact fractions and floors the final product, or squares the floored average on Plasma. A particular game build may round differently near a boundary. Verify the live result.

For both tools, zero Lucky gains are the default. Positive random effects, debuffs that change during the hand, economy triggers and post-score breakage are outside that estimate. Call it a guaranteed clear only when all relevant rules and identities are known.

## Discard odds

For a known remaining draw pile of N cards with K eligible outs and d draws without replacement, the chance of at least one hit is `1 − C(N−K,d)/C(N,d)`. Count the remaining pile, excluding cards already in hand and cards already played or discarded. If there are several outs but two or more hits are required, use the hypergeometric tail. Compare a missed draw against the score an immediate safe hand leaves. Do not count a random roll twice.
