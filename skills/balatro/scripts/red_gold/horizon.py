"""Predict progress over two more antes from a real shop exit.

Only complete training games can teach the model. No post-shop information
is an input. The baseline learns from ante and coverage alone. Compare
by complete-game holdout or predict the current game before updating.
"""

import random
from collections import Counter
from math import exp, log, sqrt

from engine import mod
from expert import clip
from scoring import active


def vector(a, money, keys, mods, levels, boss, goal, row):
    a = max(1, min(8, a))
    k = Counter(keys)
    main = max(1, row["level"])
    ratio = clip(log(max(0.01, row["proj"] / max(1, goal))), -2.8, 2.3)
    cash = clip(money, 0, 60)
    scorelevel = sorted([1, 1, *levels.values()], reverse=True)
    perishable = sum(bool(q.get("perishable")) for q in mods)
    rental = sum(bool(q.get("rental")) for q in mods)
    strong = {
        "j_green_joker",
        "j_square",
        "j_trousers",
        "j_ride_the_bus",
        "j_supernova",
        "j_red_card",
        "j_castle",
        "j_runner",
        "j_wee",
        "j_flash",
        "j_burnt",
    }
    compound = {
        "j_hologram",
        "j_constellation",
        "j_steel_joker",
        "j_lucky_cat",
        "j_campfire",
        "j_yorick",
        "j_madness",
        "j_vampire",
    }
    income = {
        "j_golden",
        "j_mail",
        "j_trading",
        "j_midas_mask",
        "j_reserved_parking",
        "j_business",
        "j_rocket",
        "j_egg",
        "j_cloud_9",
        "j_to_the_moon",
        "j_gift",
        "j_delayed_grat",
        "j_chaos",
        "j_rough_gem",
        "j_ticket",
    }
    products = {
        "j_cavendish",
        "j_card_sharp",
        "j_blackboard",
        "j_duo",
        "j_burglar",
        "j_baseball",
        "j_seeing_double",
        "j_ancient",
        "j_photograph",
        "j_tribe",
        "j_triboulet",
        "j_bloodstone",
        "j_trio",
        "j_ramen",
        "j_drivers_license",
    }
    copies = {"j_blueprint", "j_brainstorm"}

    def amount(names):
        return sum((0.4 if m.get("perishable") else 1) for j, m in zip(keys, mods) if j in names)

    common = {
        "b": 1.0,
        f"ante{a}": 1.0,
        "a": (a - 4) / 3,
        "logCover": ratio,
        "tight": min(0, ratio),
        "mid": max(0, a - 4) / 4,
    }
    x = dict(common)
    x.update(
        cash=min(cash, 25) / 25.0,
        spare=(max(0, cash - 25)) / 25.0,
        low=max(0, 16 - cash) / 16.0,
        slots=(len(keys) - 3) / 2.0,
        eternal=sum(bool(m.get("eternal")) for m in mods) * 0.5,
        permanent=(len(keys) - perishable - rental - 2.0) * 0.5,
        rent=rental * 0.75,
        temp=perishable * 0.6,
        short=sum(m.get("perishable") in (1, 2) for m in mods) * 0.6,
        pair=(levels.get("Pair", 1) - 1) / 6.0,
        high=(levels.get("High Card", 1) - 1) / 6.0,
        most=(scorelevel[0] - 1) / 6.0,
        other=(scorelevel[1] - 1) / 5.0,
        planets=(sum(max(0, x - 1) for x in levels.values()) - 1) / 10.0,
        spread=min(2, log(max(1, row["best"] / main))),
        floor=clip(log(max(1, row["floor"]) / main), -2, 2),
        economy=amount(income) * max(0.2, (7 - a) / 5),
        copies=amount(copies),
        product=amount(products),
        scaler=amount(strong),
        compound=amount(compound),
        balanced=float(bool(amount(strong)) and bool(amount(products) + amount(compound))),
        has_bonus=int(k["j_photograph"] and k["j_hanging_chad"]),
        burger=int(k["j_burglar"] and bool(k["j_card_sharp"] or k["j_green_joker"] or amount(copies))),
        hologram=int(k["j_hologram"] and bool(k["j_dna"] or k["j_marble"] or k["j_certificate"])),
        bus=int(k["j_ride_the_bus"] and bool(k["j_photograph"] or k["j_smiley"] or k["j_pareidolia"])),
        joker_money=amount(income) * min(0, (cash - 25) / 25.0),
    )
    for name in ("pair", "two", "high", "flush", "straight"):
        x["p/" + name] = 0.43 * clip(log(max(1e-3, row[name] / main)), -2.8, 1.6)
    x["boss/" + boss] = 0.44
    for j, n in k.items():
        x[j] = 0.64 * n
    return {k: float(clip(v, -3, 3)) for k, v in x.items() if v}


def target(q, r):
    # For each horizon, reaching ante 9 means a verified win. Endpoints
    # deliberately become more dependent on terminal wins near the final boss.
    a = q["a"]
    end = 9 if r["won"] else r["ante"]
    return 0.23 * (end >= min(9, a + 1)) + 0.52 * (end >= min(9, a + 2)) + 0.25 * (end >= min(9, a + 3))


def examples(trace, result):
    return [
        (
            vector(
                q["a"],
                q["money"],
                q["jokers"],
                q["jmods"],
                q["levels"],
                q["next_boss"],
                q["next"],
                q["estimated"],
            ),
            target(q, result),
        )
        for q in trace
        if q["method"] == "next_round" and q.get("estimated")
    ]


def compact(x):
    return {k: v for k, v in x.items() if k in ("b", "a", "logCover", "tight", "mid") or k.startswith("ante")}


def initial():
    init = {"a": -1.0, "logCover": 0.7, "b": -0.4}
    return dict(
        w=init.copy(),
        counts={},
        simple=init.copy(),
        acc={},
        simple_acc={},
        games=0,
        stores=0,
        n=0,
        loss=0.0,
        reference=0.0,
    )


def predict(w, x):
    z = sum(v * w.get(k, 0) for k, v in x.items())
    return 1 / (1 + exp(-clip(z, -10, 10)))


def learn(w, acc, x, y):
    residual = predict(w, x) - y
    for name, value in x.items():
        rare = name.startswith(("j_", "boss/"))
        penalty = 0.15 if rare else 0.012
        old = w.get(name, 0.0)
        g = residual * value + penalty * old
        acc[name] = acc.get(name, 1.0) + g * g
        size = 0.042 if rare else 0.091
        bound = 0.7 if rare else 3
        w[name] = clip(old - size * g / sqrt(acc[name]), -bound, bound)


def update(s, groups, passes=1, validate=True):
    xys = [(x, compact(x), y) for group in groups for x, y in group]
    if validate:
        net = coeff(s)
        for x, b, y in xys:
            s["n"] += 1
            s["loss"] += (predict(net, x) - y) ** 2
            s["reference"] += (predict(s["simple"], b) - y) ** 2
    if not passes:
        return
    for group in groups:
        for k in {k for x, y in group for k in x if k.startswith("j_")}:
            s["counts"][k] = s["counts"].get(k, 0) + 1
    s["games"] += len(groups)
    s["stores"] += len(xys)
    rng = random.Random(2145 + s["games"])
    for i in range(passes):
        rng.shuffle(xys)
        for x, b, y in xys:
            learn(s["w"], s["acc"], x, y)
            learn(s["simple"], s["simple_acc"], b, y)


def seed(groups):
    s = initial()
    update(s, groups, passes=5, validate=False)
    return s


def coeff(s):
    # Shrink card-specific offsets according to independent games, not visits.
    # One lucky run with a rare Joker should not dominate an unseen decision.
    def steady(k):
        if not k.startswith("j_"):
            return 1.0
        n = s["counts"].get(k, 0)
        return n / (n + 20.0)

    return {k: round(v * steady(k), 6) for k, v in s["w"].items()}


def estimate(net, s, js, row, goal):
    levels = {k: v["level"] for k, v in s["hands"].items() if v["level"] > 1}
    x = vector(
        s["ante_num"],
        s["money"],
        [q["key"] if active(q) else "inactive" for q in js],
        [mod(q) for q in js],
        levels,
        s["blinds"]["boss"].get("name", ""),
        goal,
        row,
    )
    return predict(net, x)
