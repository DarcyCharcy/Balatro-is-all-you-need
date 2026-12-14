# Campaigns and local results

## Start and stop

Resume a saved game when asked to continue. If the user selected a new run, check deck name, stake label and the seed toggle immediately before Start. Never abandon an unrelated run based solely on an old screenshot. Recheck when the player changes a menu or alters the window.

A request for one run ends on its victory or loss screen. Continue past it only for an explicit retry, rotation, collection or Endless objective. Preserve player constraints such as “skip Gold”, “switch after losing”, “try until a win” or a maximum number of rounds. Evaluate the limit again before starting each new run. End immediately when asked to stop.

## Highest available stake and deck rotation

Treat the current deck's selector as authoritative. The name of the active deck may reset after New Game. Read each distinct selectable label, watch for wraparound or disabled arrows and skip locked choices. Use a new observation after changing decks. A win may be real even if the next stake is absent.

Only for a requested policy of **switch on loss or no upgrade**, the optional helper chooses one next step from visible stakes. Pass only the stakes actually observed. Add `--skip-gold` when reaching Gold means moving to the next deck. The helper never clicks.

```sh
python3 scripts/runs.py route --available white red green black blue purple \
  --previous purple --result win --skip-gold
```

This returns `switch` with `no_visible_upgrade`. For a new deck omit both `--previous` and `--result`. An explicit “keep retrying this stake” takes precedence over the rotation helper. If an entire rotation has no eligible decks, report the picker evidence and stop instead of cycling menus forever.

## Log only requested runs or reviews

The local log is optional. Use it when tracking was requested. Keep one database per profile and only record standard unseeded runs here. Note down the final round score and target, rather than the best single hand. Never infer a new unlock from the score. Use `--victory-screen` only after seeing it. An unlock before purchase is distinct from collection discovery.

Example with synthetic values. Choose an unused run ID and a private path outside the repository. The default path is `~/.local/share/balatro-skill/runs.sqlite3`.

```sh
python3 scripts/runs.py --db "$HOME/.local/share/balatro-skill/example.sqlite3" log \
  --id example-1 --deck red --stake white --outcome win --ante 8 --round 18 \
  --score 125000 --target 100000 --victory-screen --progress advanced
python3 scripts/runs.py --db "$HOME/.local/share/balatro-skill/example.sqlite3" summary
python3 scripts/runs.py --db "$HOME/.local/share/balatro-skill/example.sqlite3" history --last 5
```

- `win` requires an observed Ante 8 victory. `loss` is a game over. `stopped` is an interrupted attempt and does not enter the logged win rate. Keep one ID per run to avoid duplicates.
- `progress` records a separate observation. Use `unchecked` if the picker was not inspected, `advanced` if a new higher label appeared, `unchanged` if it did not advance, `regressed` if the highest available label fell and `complete` for a completed Gold run. Inspect the same profile and deck. Do not claim a permanent save based on a temporary popup.
- `summary` counts wins, losses, interruptions, distinct decks and unique deck-stake combinations. A personal log cannot prove the game's current save state. Wins divided by logged finished attempts is only representative if all attempts were logged.
- Use a short `--note` to describe a decision and observed result. Do not log credentials, account names or unrelated screenshots. A loss is evidence for a question to test, not proof that another play would have won.
