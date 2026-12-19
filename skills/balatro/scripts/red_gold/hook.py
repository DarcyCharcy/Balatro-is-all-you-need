"""Evaluate a fixed end-of-hand selection against The Hook's public rule.

The two discarded cards are not known when playing. For every scoring
selection, keep its chosen order fixed through the full enumeration.
Do not credit future draws, random income, or a change to the remaining order.
"""

from copy import copy
from itertools import combinations

from scoring import named_rank, named_suit

STOCHASTIC = {"j_bloodstone", "j_misprint", "j_lucky_cat", "j_yorick", "j_space", "j_vampire", "j_trading"}
SENSITIVE = {
    "j_mime",
    "j_raised_fist",
    "j_shoot_the_moon",
    "j_baron",
    "j_blackboard",
    "j_green_joker",
    "j_ramen",
    "j_castle",
    "j_hit_the_road",
    "j_mail",
}


def supported(h):
    return (
        h.blind == "The Hook"
        and h.n <= 10
        and not h.force
        and not h.dark
        and h.gap > 0
        and "LUCKY" not in h.ability
        and not any(h.k[k] for k in STOCHASTIC)
        and ("STEEL" in h.ability or any(h.k[k] for k in SENSITIVE))
    )


def projected(h, removed):
    f = copy(h)
    f.all = tuple(i for i in h.all if i not in removed)
    f.arrange_held = False
    f.j = []
    for physical, j, v, src in h.j:
        if removed:
            if j == "j_green_joker":
                v = max(0, v - 1)
            if j == "j_ramen":
                v = max(1, v - 0.01 * len(removed))
            if j == "j_hit_the_road":
                v = max(1, v) + 0.5 * sum(h.r[i] == 11 for i in removed)
            if j == "j_castle":
                suit = named_suit(src)
                v += 3 * sum(suit in h.match[i] and h.ok[i] for i in removed)
            if j == "j_mail":
                target = named_rank(src)
                f.money += 5 * sum(h.r[i] == target for i in removed)
        f.j.append((physical, j, v, src))
    return f


def points(h, ix, order):
    k, sc = h.classify(ix)
    base, m = h.base(k)
    used = False
    for pos, i in enumerate(order):
        if i not in h.reacts:
            continue
        delta, x, b, n, px, pm = h.reacts[i]
        if not used and h.k["j_photograph"] and h.face[i]:
            used = True
            x, b = px, pm
        repeats = n + (2 * h.k["j_hanging_chad"] if pos == 0 else 0)
        base += delta * repeats
        for _ in range(repeats):
            m = m * x + b
    held = [i for i in h.all if i not in ix]
    result = []
    for removed in combinations(held, min(2, len(held))):
        f = projected(h, removed)
        dc, mx, ma = f.finish(ix, k, sc)
        result.append(int((base + dc) * (m * mx + ma)))
    return result


def profile(h, ix, detail):
    values = points(h, ix, detail["scoring"])
    count = len(values)
    return dict(
        low=min(values),
        high=max(values),
        cases=count,
        average=sum(values) / count,
        hit=sum(z >= h.gap for z in values) / count,
        capped=sum(min(z, h.gap) for z in values) / count,
    )


def adjust(h, choices, decision):
    if not supported(h) or decision[0] != "play" or h.k["j_mr_bones"]:
        return decision
    _, args, initial = decision
    first = tuple(args["cards"])
    start = profile(h, first, initial)
    if start["low"] >= h.gap or h.hl > 1 and h.dl and start["high"] < h.gap:
        return decision
    best = start
    pick = first
    detail = initial

    def value(p):
        return p["hit"] + 0.45 * p["capped"] / h.gap

    score = value(best)
    prior_utility = next((q[1] for q in choices if q[3] == first), max(choices)[1])
    for q in sorted(choices, reverse=True):
        ix = q[3]
        if ix == first or h.hl > 1 and q[2] < 0.46 * initial["score"] and not h.k["j_blackboard"]:
            continue
        card = h.final(ix)
        p = profile(h, ix, card)
        if p["hit"] == 0 and h.hl == 1:
            continue
        bonus = 0.01 * min(4, max(-3, q[1] - prior_utility)) if h.hl > 1 else 0.0
        if value(p) + bonus > score:
            score = value(p) + bonus
            best, pick, detail = p, ix, card
    change = best["hit"] >= start["hit"] + 0.06 or (
        h.hl >= 2 and start["hit"] == 0 and best["capped"] >= 1.18 * start["capped"]
    )
    if pick == first or not change:
        best, pick, detail = start, first, initial
    meta = {k: round(v, 5) for k, v in best.items()}
    meta.update(prior=round(start["hit"], 5), changed=pick != first)
    return "play", dict(cards=list(pick)), dict(detail, hook=meta)
