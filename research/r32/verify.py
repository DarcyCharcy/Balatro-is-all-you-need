"""Check the public result tables and action rankings using only standard Python."""

import argparse
import csv
import gzip
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1] / "skills/balatro/scripts/r32"))
import shops  # noqa: E402


def require(value, context):
    if not value:
        raise ValueError(f"Verification failed for {context}")


def verify_intervals(winners, report):
    """Use the original sequence of 50,000 paired draws across all six policies."""
    import numpy as np

    config = report["bootstrap"]
    rng = np.random.default_rng(config["resampling_seed"])
    n, reps = report["groups"], config["replicates"]
    labels = list(report["labels"])
    wins = np.array([[i in winners[k] for k in labels] for i in range(1, n + 1)], dtype=np.int8)
    samples = np.empty((reps, len(labels)), dtype=np.int32)
    for start in range(0, reps, 1000):
        ix = rng.integers(n, size=(min(reps - start, 1000), n))
        samples[start : start + len(ix)] = wins[ix].sum(axis=1)
    for name, pair in report["contrasts"].items():
        i, j = labels.index(pair["test"]), labels.index(pair["ref"])
        delta = (samples[:, i] - samples[:, j]) * (100.0 / n)
        ci = np.quantile(delta, [0.025, 0.975]).round(6).tolist()
        require(ci == pair["ci95"], f"{name} interval")


def check(bootstrap=False):
    shops.manifest()
    hashes = json.loads((ROOT / "checksums.json").read_bytes())
    for path, digest in hashes.items():
        require(hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == digest, path)
    report = json.loads((ROOT / "results/summary.json").read_bytes())
    with (ROOT / "results/games.csv").open(encoding="utf-8", newline="") as handle:
        games = [
            {k: v if k == "model" else int(v) for k, v in r.items()} for r in csv.DictReader(handle)
        ]
    labels = report["labels"]
    n = report["groups"]
    require(n == 100 and len(games) == report["verified"] == 600, "counts")
    require(
        {(g["group"], g["model"]) for g in games}
        == {(i, m) for i in range(1, n + 1) for m in labels.values()},
        "one result per group and model",
    )
    require(
        all(
            g["win"] in (0, 1)
            and 1 <= g["ante"] <= 8
            and g["win"] <= g["final_boss"] <= int(g["ante"] == 8)
            for g in games
        ),
        "end states",
    )
    winners = {}
    visits = actions = 0
    for code, version in labels.items():
        a = report["arms"][code]
        rows = [g for g in games if g["model"] == version]
        winners[code] = {r["group"] for r in rows if r["win"]}
        require(len(winners[code]) == a["wins"] and len(rows) == a["n"], version)
        require(sum(r["ante"] for r in rows) / n == a["ante"], f"{version} mean ante")
        require(
            [sum(r["ante"] >= level for r in rows) for level in range(1, 9)] == a["reach"],
            f"{version} reach",
        )
        for key in [
            "cash",
            "exits",
            "keep25",
            "paid",
            "passed",
            "rejected",
            "spend",
            "final_boss",
            "conflicting_flag",
        ]:
            ref = {"final_boss": "boss8", "conflicting_flag": "raw_flag"}.get(key, key)
            require(sum(r[key] for r in rows) == a[ref], f"{version} {key}")
        if code not in ("r29", "r30", "r31", "r32"):
            continue
        ds = json.loads(gzip.decompress((ROOT / "results" / f"{code}.json.gz").read_bytes()))
        require(
            len(ds) == a["decisions"] and len({(r["group"], r["round"]) for r in ds}) == len(ds),
            version,
        )
        require(sum(r["chosen"] != 0 for r in ds) == a["changes"], f"{version} overrides")
        for d in ds:
            require(shops.validate_features(d["x"]) == d["options"] and 3 <= d["ante"] <= 6, version)
            require(
                len(d["scores"]) == len(d["options"]) and shops.argmax(d["scores"]) == d["chosen"],
                version,
            )
            actions += len(d["options"])
        visits += len(ds)
    for name, c in report["contrasts"].items():
        one, two = winners[c["test"]], winners[c["ref"]]
        gain, loss = len(one - two), len(two - one)
        require(
            c["flipped"] == sorted(one ^ two)
            and (gain, loss, len(one & two), n - len(one | two))
            == (c["gains"], c["losses"], c["both"], c["neither"]),
            name,
        )
        k = gain + loss
        p = min(1.0, 2 * sum(math.comb(k, i) for i in range(min(gain, loss) + 1)) / (2**k))
        require(p == c["p"] and (gain - loss) * 100 / n == c["diff_pp"], f"{name} / exact test")
    if bootstrap:
        verify_intervals(winners, report)
    held = shops.cases()
    valid = json.loads((ROOT / "models/validation.json").read_bytes())
    for role in ("r31", "r32"):
        s = Counter()
        for row in held:
            labels0 = shops.validate_features(row["x"])
            require(labels0 == row["t"]["candidates"] and len(labels0) == len(row["outcomes"]), role)
            i = shops.argmax(row["predictions"][role])
            end = row["outcomes"][i]
            s[labels0[i]] += 1
            s["passed"] += end["first_pass"]
            s["four"] += int(end["passed"] == 4)
            s["keep"] += int(end["cash"] >= 25)
        require(all(valid[role][k] == v for k, v in s.items()), f"{role} validation")
    require(len(held) == 286 and len({r["episode"] for r in held}) == 46, "validation sample")
    return dict(
        games=len(games),
        paired_groups=n,
        wins={labels[k]: len(v) for k, v in winners.items()},
        pair_tests=len(report["contrasts"]),
        bootstrap_intervals=len(report["contrasts"]) if bootstrap else 0,
        validation_shops=len(held),
        test_decisions=visits,
        scored_options=actions,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--bootstrap", action="store_true", help="Also reproduce the intervals using NumPy.")
    args = cli.parse_args()
    try:
        print(json.dumps(check(args.bootstrap), indent=2))
    except ModuleNotFoundError as exc:
        cli.error(f"{exc}. Install NumPy or run without --bootstrap.")
