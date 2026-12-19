"""Calibrate one-blind survival on completed public shop exits.

Only use a trace if the actual next played blind matches the posted target.
Fit a small residual logistic model to correct an intercept-and-power baseline.
No still-open game contributes a loss label.
"""

import math
import random
from collections import Counter

from expert import clip, log, sigmoid
from policy import target_score
from scoring import active


def features(ante, keys, levels, goal, stage, row):
    a = clip(ante, 1, 8)
    names = Counter(keys)
    power = row["proj"] / max(goal, 1)
    q = clip(log(power), -2.5, 1.65)
    level = max(1, row["level"])
    freq = row.get("freq") or {}
    main = max(freq.values(), default=0)
    b = stage not in ("Small Blind", "Big Blind")
    rare = clip(log(max(1, row["best"]) / level), 0, 3)
    floor = clip(log(max(1, row["floor"]) / level), -2.5, 1.5)
    # None of these features use the result, future shop or remaining draw order.
    x = dict(
        b=1.0,
        r=q,
        a=(a - 4) / 3,
        empty=int(not keys),
        small=int(stage == "Small Blind"),
        boss=int(b),
        short=min(q, 0),
        n=(len(keys) - 3) / 3,
        weak=clip(log(max(1, row.get("normal", level)) / level), -1.6, 1.6),
        peak=rare,
        floor=floor,
        focus=main,
        ace=levels.get("High Card", 1) / 6,
        pairlevel=levels.get("Pair", 1) / 6,
        two=levels.get("Two Pair", 1) / 6,
        most=max(levels.values(), default=1) / 8,
        concentration=main * int(stage in ("The Eye", "The Arm", "The Mouth")),
        thin=rare * max(0, -q),
    )
    for n in ("pair", "two", "high", "straight", "flush"):
        x["p" + n] = clip(log(max(1, row[n]) / level), -2.2, 2.2) / 2
    for n, c in names.items():
        x[n] = c * 0.55
    if b:
        x["boss/" + stage] = 1.0
    x["early"] = int(a <= 2)
    x["late"] = int(a >= 6)
    return {k: float(clip(v, -3, 3)) for k, v in x.items() if v}


def base(x):
    # Marginal score odds from historical observations. Fit a slight
    # correction from new games to decouple score error from boss pressure.
    return 2.0 + 3.65 * x.get("r", 0) - 0.38 * x.get("boss", 0) - 0.5 * x.get("a", 0)


def probability(net, x):
    return sigmoid(base(x) + sum(net.get(k, 0) * v for k, v in x.items()))


def examples(trace, result):
    stores = []
    store = None
    for t in trace:
        if t["method"] == "next_round":
            store = t
        if t["method"] in ("skip",) or (t["method"] == "reroll" and t["phase"] == "BLIND_SELECT"):
            store = None
        if t["method"] != "play" or not store:
            continue
        q = store
        store = None
        if not q.get("estimated") or t["r"] != q["r"] + 1 or t["target"] != q["next"]:
            continue
        if t["blind"] not in ("Small Blind", "Big Blind", q["next_boss"]):
            continue
        y = int(result["won"] or result["rounds"] > t["r"])
        x = features(q["a"], q["jokers"], q["levels"], q["next"], t["blind"], q["estimated"])
        stores.append((x, y))
    return stores


def initial():
    return dict(w={}, acc={}, games=0, stores=0, tested=0, loss=0.0, base_loss=0.0)


def update(s, groups, passes=1, validate=True):
    entries = [v for g in groups for v in g]
    w = s["w"]
    acc = s["acc"]
    if validate:
        for x, y in entries:
            s["tested"] += 1
            s["loss"] += (probability(w, x) - y) ** 2
            s["base_loss"] += (sigmoid(base(x)) - y) ** 2
    if not passes:
        return
    s["games"] += len(groups)
    s["stores"] += len(entries)
    rng = random.Random(179 + s["games"])
    for _ in range(passes):
        rng.shuffle(entries)
        for x, y in entries:
            residual = probability(w, x) - y
            for k, v in x.items():
                penalty = 0.044 if k.startswith("boss/") else 0.15 if k.startswith("j_") else 0.009
                old = w.get(k, 0)
                g = residual * v + penalty * old
                acc[k] = acc.get(k, 1.0) + g * g
                w[k] = clip(old - 0.072 * g / math.sqrt(acc[k]), -1.6, 1.6)


def coeff(s):
    return {k: round(v, 5) for k, v in s["w"].items()}


def seed(groups):
    s = initial()
    update(s, list(groups), passes=5, validate=False)
    return s


def at_store(net, s, js, row):
    stage = next(
        (
            s["blinds"][i].get("name") or {"small": "Small Blind", "big": "Big Blind", "boss": "Boss"}[i]
            for i in ("small", "big", "boss")
            if s["blinds"][i]["status"] not in ("DEFEATED", "SKIPPED")
        ),
        s["blinds"]["boss"]["name"],
    )
    x = features(
        s["ante_num"],
        [j["key"] for j in js if active(j)],
        {k: t["level"] for k, t in s["hands"].items()},
        target_score(s),
        stage,
        row,
    )
    return probability(net, x)
