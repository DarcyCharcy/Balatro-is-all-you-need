#!/usr/bin/env python3
"""Local, append-only results and an optional deck rotation policy."""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

DECKS = (
    "red",
    "blue",
    "yellow",
    "green",
    "black",
    "magic",
    "nebula",
    "ghost",
    "abandoned",
    "checkered",
    "zodiac",
    "painted",
    "anaglyph",
    "plasma",
    "erratic",
)
STAKES = ("white", "red", "green", "black", "blue", "purple", "orange", "gold")
OUTCOMES = ("win", "loss", "stopped")
PROGRESSION = ("unchecked", "advanced", "unchanged", "regressed", "complete")


def route(available, previous=None, result=None, skip_gold=False):
    """One step, scoped to the current deck's actual stake picker."""
    if not available or any(s not in STAKES for s in available):
        raise ValueError("supply the selectable stakes on this deck")
    if len(available) != len(set(available)):
        raise ValueError("duplicate stakes, check the picker again")
    if (previous is None) != (result is None) or (result and result not in ("win", "loss")):
        raise ValueError("supply previous stake and outcome together")
    if previous is not None and previous not in STAKES:
        raise ValueError("unknown previous stake")
    highest = max(available, key=STAKES.index)
    if skip_gold and highest == "gold":
        return {"action": "switch", "reason": "gold_available"}
    if result == "loss":
        return {"action": "switch", "reason": "loss"}
    if previous and STAKES.index(highest) <= STAKES.index(previous):
        return {"action": "switch", "reason": "no_visible_upgrade"}
    return {"action": "play", "stake": highest}


def validate(record):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", record["run_id"]):
        raise ValueError("use a short local run id made of letters, digits, - or _")
    if record["deck"] not in DECKS or record["stake"] not in STAKES:
        raise ValueError("unknown deck or stake")
    if record["outcome"] not in OUTCOMES or record["progress"] not in PROGRESSION:
        raise ValueError("unknown outcome or stake result")
    for key in ("ante", "round_no"):
        if type(record[key]) is not int or not 1 <= record[key] <= 100000:
            raise ValueError(f"invalid {key}")
    score, target = record["score"], record["target"]
    if type(score) is not int or type(target) is not int or score < 0 or target < 1:
        raise ValueError("enter nonnegative round points and a positive target")
    if record["outcome"] == "win":
        if record["ante"] != 8 or score < target or not record["victory_screen"]:
            raise ValueError("win requires the Ante 8 victory screen and enough points")
    elif record["progress"] != "unchecked" or record["victory_screen"]:
        raise ValueError("only a win can include a victory screen or post-win stake check")
    if record["progress"] == "complete" and record["stake"] != "gold":
        raise ValueError("only Gold can complete a deck")
    if record["progress"] == "advanced" and record["stake"] == "gold":
        raise ValueError("Gold is the highest stake")
    if len(record["note"]) > 300:
        raise ValueError("use a short note of at most 300 characters")


def open_log(path):
    path = Path(path).expanduser()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(str(path), timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS runs(
       run_id TEXT PRIMARY KEY, logged_utc TEXT DEFAULT CURRENT_TIMESTAMP,
       deck TEXT, stake TEXT, outcome TEXT, ante INTEGER, round_no INTEGER,
       score TEXT, target TEXT, progress TEXT, note TEXT)""")
    return db


def record_run(db, record):
    validate(record)
    stored = dict(record, score=str(record["score"]), target=str(record["target"]))
    with db:
        db.execute(
            """INSERT INTO runs
           (run_id,deck,stake,outcome,ante,round_no,score,target,progress,note)
           VALUES(:run_id,:deck,:stake,:outcome,:ante,:round_no,:score,:target,:progress,:note)""",
            stored,
        )


def summary(db):
    rows = db.execute("SELECT deck,stake,outcome,progress FROM runs").fetchall()
    wins = [r for r in rows if r["outcome"] == "win"]
    losses = sum(r["outcome"] == "loss" for r in rows)
    finished = len(wins) + losses
    best: dict[str, str] = {}
    for r in wins:
        deck, stake = r["deck"], r["stake"]
        if deck not in best or STAKES.index(stake) > STAKES.index(best[deck]):
            best[deck] = stake
    return {
        "wins": len(wins),
        "losses": losses,
        "stopped": len(rows) - finished,
        "logged_win_percent": round(100 * len(wins) / finished, 2) if finished else None,
        "decks_won": len(best),
        "decks_total": len(DECKS),
        "distinct_deck_stakes": len({(r["deck"], r["stake"]) for r in wins}),
        "highest_recorded_win": best,
        "no_logged_win": [d for d in DECKS if d not in best],
        "observed_after_win": {p: sum(r["progress"] == p for r in wins) for p in PROGRESSION},
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    default = Path.home() / ".local" / "share" / "balatro-skill" / "runs.sqlite3"
    p.add_argument("--db", type=Path, default=default, help="one local file per profile")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("summary")
    history = sub.add_parser("history")
    history.add_argument("--last", type=int, default=10)
    add = sub.add_parser("log", help="record one standard unseeded run")
    add.add_argument("--id", dest="run_id", required=True)
    add.add_argument("--deck", choices=DECKS, required=True)
    add.add_argument("--stake", choices=STAKES, required=True)
    add.add_argument("--outcome", choices=OUTCOMES, required=True)
    add.add_argument("--ante", type=int, required=True)
    add.add_argument("--round", dest="round_no", type=int, required=True)
    add.add_argument("--score", type=int, required=True)
    add.add_argument("--target", type=int, required=True)
    add.add_argument("--victory-screen", action="store_true")
    add.add_argument("--progress", choices=PROGRESSION, default="unchecked")
    add.add_argument("--note", default="")
    pick = sub.add_parser("route", help="switch after a loss or no further visible upgrade")
    pick.add_argument("--available", nargs="+", choices=STAKES, required=True)
    pick.add_argument("--previous", choices=STAKES)
    pick.add_argument("--result", choices=["win", "loss"])
    pick.add_argument("--skip-gold", action="store_true")
    args = vars(p.parse_args())
    cmd, path = args.pop("cmd"), args.pop("db")
    try:
        if cmd == "route":
            result = route(**args)
        else:
            os.umask(0o077)
            if cmd == "log":
                validate(args)
            with closing(open_log(path)) as db:
                if cmd == "history":
                    if not 1 <= args["last"] <= 1000:
                        raise ValueError("--last must be 1..1000")
                    result = [
                        dict(r)
                        for r in db.execute(
                            "SELECT * FROM runs ORDER BY rowid DESC LIMIT ?", (args["last"],)
                        )
                    ]
                else:
                    if cmd == "log":
                        record_run(db, args)
                    result = summary(db)
    except sqlite3.IntegrityError:
        p.error("this run id is already logged, check history before adding another record")
    except (ValueError, OSError, sqlite3.Error) as exc:
        p.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
