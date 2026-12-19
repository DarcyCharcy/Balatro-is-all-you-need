"""Learn a calibrated, short-horizon shop value from real completed training traces.

Each store visit contributes one target. Neither a future shop nor the stock,
the opaque run key, or an evaluation outcome is ever an input to a decision.
The target is still playing after three more non-skipped rounds or a win.
"""

import math
import random
from collections import Counter

from engine import mod


def clip(z, lo, hi):
    return max(lo, min(hi, z))


def log(z):
    return math.log(max(0.001, z))


def features(a, money, keys, mods, levels, boss, goal, record):
    a = min(8, max(1, a))
    lower = max(1, goal)
    cash = max(-12, min(70, money))
    z = record["level"]
    k = Counter(keys)
    x = {
        "intercept": 1.0,
        "ante": (a - 3) / 2,
        "late": max(0, a - 4) / 3,
        "money": cash / 25.0,
        "above25": max(0, cash - 25.0) / 25.0,
        "low": min(0, cash - 10) / 10.0,
        "slots": (len(keys) - 3) / 2.0,
        "empty": float(not keys),
        "reach": clip(log(record["proj"] / lower), -3.0, 3.0),
        "max": clip(log(record["best"] / z), 0, 3),
        "rent": sum(bool(m.get("rental")) for m in mods),
        "expiring": sum(int(m.get("perishable") in (1, 2)) for m in mods),
        "perishable": sum(int(m.get("perishable", 0) > 0) for m in mods),
        "eternal": sum(int(m.get("eternal", False)) for m in mods) / 2,
        "foil": sum(m.get("edition") == "FOIL" for m in mods),
        "negative": sum(m.get("edition") == "NEGATIVE" for m in mods),
        "planets": min(3, sum(max(0, v - 1) for v in levels.values()) / 7.0),
        "bestlevel": min(3, max(levels.values(), default=1) / 4),
        "pairlevel": min(3, (levels.get("Pair", 1) - 1) / 4.0),
        "sharp": k["j_hanging_chad"] * k["j_photograph"],
        "b:" + boss: 0.47,
    }
    for typ in ["high", "pair", "two", "straight", "flush"]:
        x["pow:" + typ] = clip(log(record[typ] / z), -3.0, 2.0) * 0.5
    for name, c in k.items():
        x[name] = 0.8 * c
    return {k: float(v) for k, v in x.items() if v}


def examples(trace, result):
    out = []
    for t in trace:
        if t["method"] != "next_round" or not t.get("estimated"):
            continue
        x = features(
            t["a"],
            t["money"],
            t["jokers"],
            t["jmods"],
            t["levels"],
            t["next_boss"],
            t["next"],
            t["estimated"],
        )
        y = int(result["won"] or result["rounds"] > t["r"] + 3)
        out.append((x, y))
    return out


PRIOR = {"intercept": -0.15, "reach": 1.44, "ante": -0.28}


def initial_state():
    return dict(theta=PRIOR.copy(), acc={}, games=0, observations=0, seen=0, loss=0.0, naive_loss=0.0)


def coefficients(state):
    return {k: round(v, 6) for k, v in sorted(state["theta"].items())}


def sigmoid(z):
    return 1 / (1 + math.exp(-clip(z, -18, 18)))


def score(w, x):
    return sum(w.get(k, 0) * v for k, v in x.items())


def baseline(x):
    return -0.15 + 1.44 * x.get("reach", 0) - 0.28 * x.get("ante", 0)


def update_model(state, groups, passes=1, validate=True):
    rng = random.Random(157 + state["games"])
    flat = [z for g in groups for z in g]
    w = state["theta"]
    acc = state["acc"]
    if validate:
        for x, y in flat:
            state["loss"] += (sigmoid(score(w, x)) - y) ** 2
            state["naive_loss"] += (sigmoid(baseline(x)) - y) ** 2
            state["seen"] += 1
    state["games"] += len(groups)
    state["observations"] += len(flat)
    for i in range(passes):
        rng.shuffle(flat)
        for x, y in flat:
            error = sigmoid(score(w, x)) - y
            for k, v in x.items():
                old = w.get(k, 0.0)
                card = k.startswith(("j_", "b:"))
                regularize = 0.28 if card else 0.019
                grad = error * v + regularize * (old - PRIOR.get(k, 0.0))
                acc[k] = acc.get(k, 1.0) + grad * grad
                w[k] = clip(
                    old - (0.022 if card else 0.074) * grad / math.sqrt(acc[k]),
                    -1.0 if card else -4.0,
                    1.0 if card else 4.0,
                )


def evaluate(groups):
    split = round(0.73 * len(groups))
    state = initial_state()
    update_model(state, groups[:split], passes=4, validate=False)
    update_model(state, groups[split:], passes=0)
    n = max(1, state["seen"])
    return dict(
        first_games=split,
        last_games=len(groups) - split,
        heldout_visits=state["seen"],
        brier=state["loss"] / n,
        handcrafted=state["naive_loss"] / n,
    )


def forecast(net, s, js, row):
    level = {k: v["level"] for k, v in s["hands"].items() if v["level"] > 1}
    target = next(
        (
            s["blinds"][k]["score"]
            for k in ("small", "big", "boss")
            if s["blinds"][k]["status"] not in ("DEFEATED", "SKIPPED")
        ),
        s["blinds"]["boss"]["score"],
    )
    x = features(
        s["ante_num"],
        s["money"],
        [q["key"] for q in js],
        [mod(q) for q in js],
        level,
        s["blinds"]["boss"]["name"],
        target,
        row,
    )
    return sigmoid(score(net, x))
