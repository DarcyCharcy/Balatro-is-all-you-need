"""Audit the R40 paired benchmark from its public files without opening Balatro."""

import argparse
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path

from recordings import RESULTS, shops as recorded_shops

ROOT = Path(__file__).resolve().parent
SKILL = ROOT.parents[1] / "skills/balatro/scripts/r40"
sys.path.insert(0, str(SKILL))
from paths40 import digest, load  # noqa: E402
from shops import manifest  # noqa: E402

ARMS = ("r25", "r32", "r40")
CONTRASTS = ("r40-r25", "r40-r32", "r32-r25")
N = 500
BLINDS = ("Small Blind", "Big Blind")


def check(ok, name):
    if not ok:
        raise ValueError(f"R40 verification failed for {name}")


def check_files():
    info = manifest()
    files = load(ROOT / "checksums.json")
    expected = {
        f"{folder}/{p.name}"
        for folder in ("data", "models", "results")
        for p in (ROOT / folder).iterdir()
        if p.is_file() and not p.name.startswith(".")
    }
    check(len(files) == 23 and set(files) == expected, "research file list")
    for name, code in files.items():
        check(digest(ROOT / name) == code, name)
    for name in ("train", "tune", "holdout", "old"):
        check(
            load(ROOT / "data" / (name + "38.json"))["sha"] == files["data/" + name + "38.npz"], name
        )
    return info


def table(name):
    with (RESULTS / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def runs():
    groups = [{} for i in range(N)]
    for raw in table("games.csv"):
        row = {k: int(v) if k not in ("model", "blind") else v for k, v in raw.items()}
        i, tag = row["group"], row["model"].lower()
        check(1 <= i <= N and tag in ARMS and tag not in groups[i - 1], "matched run")
        check(1 <= row["ante"] <= row["peak"] <= 8 and row["won"] in (0, 1), "progress")
        check(row["boss8"] == int(row["ante"] == 8 and row["blind"] not in BLINDS), "final boss")
        # The confirmation overlay can count a Mr. Bones rescue. A raw flag alone is insufficient.
        check(
            row["won"] == int(row["boss8"] and (row["score"] >= row["target"] or row["rescued"])),
            "ending",
        )
        check(
            not row["rescued"]
            or row["won"]
            and row["target"] <= 4 * row["score"] < 4 * row["target"],
            "rescue",
        )
        check(not row["raw_flag"] or not row["won"], "unconfirmed flag")
        check(
            0 <= row["keep25"] <= row["exits"]
            and row["cross25"] + row["paid_below25"] <= row["paid"],
            "shop cash",
        )
        groups[i - 1][tag] = row
    for group in groups:
        check(
            set(group) == set(ARMS) and {r["position"] for r in group.values()} == {1, 2, 3},
            "run order",
        )
    flat = [r for g in groups for r in g.values()]
    check(
        [sum(r[k] for r in flat) for k in ("rescued", "raw_flag", "rejected")] == [5, 65, 14],
        "exceptions",
    )
    check(sum(any(r["rejected"] for r in g.values()) for g in groups) == 11, "groups with retries")
    return groups


def wilson(wins):
    z = 1.959963984540054
    p = wins / N
    mid = (p + z * z / (2 * N)) / (1 + z * z / N)
    half = z * math.sqrt((p * (1 - p) + z * z / (4 * N)) / N) / (1 + z * z / N)
    return [mid - half, mid + half]


def compare(got, expected, name):
    if isinstance(expected, dict):
        check(got.keys() == expected.keys(), name)
        for k, v in expected.items():
            compare(got[k], v, name + "/" + k)
    elif isinstance(expected, list):
        check(len(got) == len(expected), name)
        for a, b in zip(got, expected):
            compare(a, b, name)
    elif isinstance(expected, float):
        check(math.isclose(got, expected, rel_tol=1e-12, abs_tol=1e-12), name)
    else:
        check(got == expected, name)


def stages(rows):
    wins = sum(r["won"] for r in rows)
    losses = [r for r in rows if not r["won"]]
    middle = [r for r in losses if r["ante"] in (5, 6)]
    by_ante = {}
    for k in range(1, 9):
        enter = sum(r["peak"] >= k for r in rows)
        advance = sum(r["peak"] > k for r in rows) if k < 8 else wins
        end = [r for r in losses if r["ante"] == k]
        by_ante[str(k)] = dict(
            enter=enter,
            advance=advance,
            end=len(end),
            survive=advance / enter,
            boss_losses=sum(r["blind"] not in BLINDS for r in end),
        )
    return dict(
        by_ante=by_ante,
        won_interval=wilson(wins),
        end56=len(middle),
        near_56=sum(10 * r["score"] >= 9 * r["target"] for r in middle),
        severe_56=sum(2 * r["score"] < r["target"] for r in middle),
        losses56=Counter(r["blind"] for r in middle),
        losses_by_blind=Counter(r["blind"] for r in losses),
    )


def statistics(groups, saved, bootstrap):
    check(saved["n"] == N and saved["primary"] == list(CONTRASTS[:2]), "test plan")
    for tag in ARMS:
        compare(stages([g[tag] for g in groups]), saved["by_stage"][tag], tag)
    stats = {}
    for label in CONTRASTS:
        a, b = label.split("-")
        tally = Counter((g[a]["won"], g[b]["won"]) for g in groups)
        x, y = tally[1, 0], tally[0, 1]
        n = x + y
        p = min(1.0, 2 * sum(math.comb(n, k) for k in range(min(x, y) + 1)) / (1 << n))
        ante = [g[a]["ante"] - g[b]["ante"] for g in groups]
        delta = {
            str(k): sum((g[a]["peak"] >= k) - (g[b]["peak"] >= k) for g in groups)
            for k in range(2, 9)
        }
        stats[label] = dict(
            a=a,
            b=b,
            n=N,
            wins_a=x + tally[1, 1],
            wins_b=y + tally[1, 1],
            a_only=x,
            b_only=y,
            both=tally[1, 1],
            neither=tally[0, 0],
            net=x - y,
            pp=(x - y) * 100 / N,
            mcnemar_p=p,
            delta_ante=sum(ante) / N,
            ante_up=sum(v > 0 for v in ante),
            ante_down=sum(v < 0 for v in ante),
            reach_delta=delta,
        )
    previous = 0.0
    for rank, label in enumerate(sorted(saved["primary"], key=lambda k: stats[k]["mcnemar_p"])):
        previous = max(previous, min(1.0, stats[label]["mcnemar_p"] * (2 - rank)))
        stats[label].update(holm_p=previous, significant=previous < 0.05)
    expected = {k: dict(v) for k, v in saved["contrasts"].items()}
    if bootstrap:
        import numpy as np

        pairs = [key.split("-") for key in CONTRASTS]
        deltas = np.array(
            [
                [g[a][field] - g[b][field] for field in ("won", "ante") for a, b in pairs]
                for g in groups
            ],
            dtype=np.int16,
        )
        rng = np.random.default_rng(400500)
        draws = np.empty((50000, 6), np.int32)
        for start in range(0, len(draws), 512):
            block = draws[start : start + 512]
            ids = rng.integers(N, size=(len(block), N), dtype=np.int32)
            block[:] = deltas[ids].sum(axis=1, dtype=np.int32)
        ranges = np.quantile(draws, [0.025, 0.975], axis=0) / N
        for i, label in enumerate(CONTRASTS):
            stats[label].update(
                ci95_pp=(100 * ranges[:, i]).tolist(), ci95_ante=ranges[:, i + 3].tolist()
            )
    else:
        for row in expected.values():
            del row["ci95_ante"], row["ci95_pp"]
    compare(stats, expected, "paired contrasts")


def differences(groups):
    seen = set()
    for t in table("first-differences.csv"):
        i, k, step = int(t["group"]), t["pair"], int(t["step"])
        check(k in CONTRASTS and 1 <= i <= N and (i, k) not in seen, "first difference")
        seen.add((i, k))
        a, b = k.split("-")
        x, y = groups[i - 1][a], groups[i - 1][b]
        if step == 0:
            check(t["phase"] == "identical" and not t["a"] and not t["b"], "identical actions")
            check(
                all(x[f] == y[f] for f in ("ante", "blind", "won", "score", "target")),
                "identical outcome",
            )
        else:
            check(
                step > 0
                and t["phase"] in ("SHOP", "SELECTING_HAND")
                and (t["same_shop"] == "True") == (t["phase"] == "SHOP"),
                "first action",
            )
    check(len(seen) == N * 3, "three comparisons per group")


def recordings(groups):
    r32 = Counter()
    for row in load(RESULTS / "r32.json.gz"):
        check(
            2 <= len(row["x"]) == len(row["scores"]) <= 3 and all(len(x) == 62 for x in row["x"]),
            "R32 input",
        )
        r32[row["group"]] += 1
    seen = Counter()
    totals = Counter()
    moves = Counter()
    visits = Counter()
    changes = Counter()
    examples = load(SKILL / "cases.json.gz")
    matched = set()
    for row in recorded_shops():
        i = row["group"]
        state = row["state"]
        check(1 <= i <= N and 2 <= state["ante_num"] <= 7 and state["state"] == "SHOP", "R40 scope")
        key = (i, state["round_num"])
        visits[key] += 1
        seen[i] += 1
        choice = row["accepted"]
        plans = row["plans"]
        scores = row["scores"]
        check(
            2 <= len(plans) == len(scores) and sum(p["op"] == "next_round" for p in plans) == 1,
            "candidates",
        )
        check(
            row["visit"] == seen[i]
            and not row["guard"]
            and choice == row["proposed"] == scores.index(max(scores)),
            "ranking",
        )
        if choice:
            changes[key] += 1
            moves[plans[choice]["op"]] += 1
        check(visits[key] <= 3 and changes[key] <= 1, "shop budget")
        for field, v in zip(
            ("changes", "candidates", "nodes", "sims"),
            (int(bool(choice)), len(plans), *row["counts"][:2]),
        ):
            totals[i, field] += v
        if str(i) in examples and examples[str(i)]["visit"] == row["visit"]:
            sample = examples[str(i)]
            check(row == {k: v for k, v in sample.items() if k != "outcomes"}, "skill recording")
            for model, result in sample["outcomes"].items():
                check(
                    all(groups[i - 1][model.lower()][k] == v for k, v in result.items()),
                    "case outcomes",
                )
            matched.add(str(i))
    check(matched == examples.keys(), "included case set")
    for i, g in enumerate(groups, 1):
        check(
            g["r32"]["decisions"] == r32[i] and g["r40"]["decisions"] == seen[i], "recording counts"
        )
        for field in ("changes", "candidates", "nodes", "sims"):
            check(g["r40"][field] == totals[i, field], f"group {i} {field}")
    check(sum(r32.values()) == 2789 and sum(seen.values()) == 12840, "total recordings")
    check(moves == dict(buy=993, next_round=272, swap=181, reroll=124), "change mix")
    return dict(r32=sum(r32.values()), r40=sum(seen.values()), changes=moves)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bootstrap", action="store_true", help="Also recompute the 50,000 paired draws using NumPy"
    )
    parser.add_argument(
        "--shops", action="store_true", help="Also stream all recordings and verify their accounting"
    )
    args = parser.parse_args()
    info = check_files()
    groups = runs()
    statistics(groups, load(RESULTS / "summary.json"), args.bootstrap)
    differences(groups)
    wins = {a.upper(): sum(g[a]["won"] for g in groups) for a in ARMS}
    check(info["paired"]["wins"] == wins, "release totals")
    output = dict(groups=N, runs=N * 3, wins=wins, bootstrap_draws=50000 if args.bootstrap else 0)
    if args.shops:
        output["shops"] = recordings(groups)
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
