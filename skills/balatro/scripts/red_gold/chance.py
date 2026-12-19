"""Compare probability of a final-hand clear from visible effects alone.

Misprint is integrated over all displayed values. Lucky and Bloodstone
triggers are independent Bernoulli trials on each scoring activation. Money
triggers, Lucky Cat growth and the game's random stream are not used.
"""

from collections import defaultdict
from copy import copy
from itertools import product
from math import ceil, prod

from sampling import sample


def enabled(h):
    return (
        h.hl == 1
        and not h.dark
        and h.n <= 10
        and h.gap > 0
        and not h.k["j_lucky_cat"]
        and (h.k["j_misprint"] or "LUCKY" in h.scored_ability or h.k["j_bloodstone"])
        and h.k["j_bloodstone"] <= 2
        and h.k["j_misprint"] <= 2
    )


def transitions(h):
    oops = 2 ** sum(
        c.get("key") == "j_oops" and not (c.get("state") or {}).get("debuff") for c in h.jokers
    )
    luck = min(1.0, oops / 5)
    odds = min(1.0, oops / 2)
    blood = [id(c) for c, j, _, _ in h.j if j == "j_bloodstone"]
    steps = defaultdict(lambda: defaultdict(float))
    for roll in product((0, 1), repeat=len(blood)):
        p = prod(odds if k else 1.0 - odds for k in roll)
        if not p:
            continue
        f = copy(h)
        f.blood = {z for z, t in zip(blood, roll) if t}
        data = f._reactions() if f.blood else h.reacts
        for i, (c, x, b, t, px, pb) in data.items():
            chance = luck if h.scored_ability[i] == "LUCKY" else 0.0
            for m, prob in ((0, 1.0 - chance), (20, chance)):
                if not prob:
                    continue
                steps[i, False][x, b + m * x] += p * prob
                steps[i, True][px, pb + m * px] += p * prob
    return {k: [(x, b, p) for (x, b), p in v.items()] for k, v in steps.items()}


def contract(dist):
    if len(dist) <= 512:
        return dist
    # Bound a rare, very wide convolution without looking at the target.
    z = defaultdict(float)
    for v, p in dist.items():
        if p > 1e-9:
            z[round(v, 2)] += p
    if len(z) <= 512:
        return z
    stride = ceil(len(z) / 512)
    data = sorted(z.items())
    compact = {}
    for i in range(0, len(data), stride):
        cluster = data[i : i + stride]
        total = sum(p for _, p in cluster)
        if total:
            compact[sum(v * p for v, p in cluster) / total] = total
    return compact


def evaluate(h, ix, steps, detail=None):
    detail = detail or h.final(ix)
    kind, sc = h.classify(ix)
    chips, base = h.base(kind)
    f = copy(h)
    identifiers = [id(obj) for obj, k, _, _ in h.j if k == "j_misprint"]
    f.misprints = dict.fromkeys(identifiers, 0)
    dc, x, m = f.finish(ix, kind, sc)
    chips += dc
    values = {base: 1.0}
    face = False
    for j, i in enumerate(detail["scoring"]):
        if not h.ok[i]:
            continue
        photo = bool(h.face[i] and not face and h.k["j_photograph"])
        face = face or photo
        rounds = h.reacts[i][3] + (2 * h.k["j_hanging_chad"] if j == 0 else 0)
        chips += rounds * h.reacts[i][0]
        for _ in range(rounds):
            new = defaultdict(float)
            for a, b, p in steps[i, photo]:
                for v, q in values.items():
                    new[v * a + b] += p * q
            values = contract(new)
    if not chips:
        return 0.0, 0.0
    # A late random flat multiplier is amplified only by modifiers to its right.
    extra = {0.0: 1.0}
    for item in identifiers:
        f.misprints[item] = 1
        coefficient = f.finish(ix, kind, sc)[2] - m
        f.misprints[item] = 0
        add = defaultdict(float)
        for n, p in extra.items():
            for k in range(24):
                add[n + k * coefficient] += p / 24
        extra = add
    win = 0.0
    predicted = 0.0
    for v, p in values.items():
        subtotal = x * v + m
        for b, q in extra.items():
            pts = int((subtotal + b) * chips + 1e-8)
            win += (pts >= h.gap) * p * q
            predicted += min(h.gap, pts) * p * q
    return min(1.0, win), predicted


def recommend(h, selected, candidates, seen):
    if not enabled(h) or h.k["j_mr_bones"]:
        return
    if selected[0] and not h.k["j_misprint"]:
        return
    steps = transitions(h)
    choices = {}
    for t in [selected, *sorted(candidates, reverse=True)]:
        if t[3] in choices:
            continue
        _, _, n, ix, kind = t
        sc = h.classify(ix)[1]
        if (
            not h.k["j_misprint"]
            and t != selected
            and not any(
                h.scored_ability[i] == "LUCKY" or h.k["j_bloodstone"] and "H" in h.scored_suits[i]
                for i in sc
            )
        ):
            continue
        detail = h.final(ix)
        hit, avg = evaluate(h, ix, steps, detail)
        choices[ix] = (round(hit, 9), round(avg, 3), n, t, detail)
        if hit > 0.999999 and t == selected:
            return
        if len(choices) >= 128:
            break
    if not choices:
        return
    hit, avg, n, t, detail = max(choices.values())
    previous = choices[selected[3]][0]
    if hit <= 0.01:
        return
    change = t[3] != selected[3]
    if h.dl and h.minimum == 5 and h.remain >= 5 and hit < 0.999:
        draws = sample(h, n, seen, rounds=22)
        if draws:
            d = max(draws, key=lambda z: z[3])
            # Use a conservative threshold: the draw model does not price
            # random effects. Keep a credible shot if no reliable hit appears.
            hurdle = hit + (0.16 if h.k["j_misprint"] else 0.05)
            if d[3] > hurdle or (hit < 0.07 and d[3] >= hit):
                return (
                    "discard",
                    dict(cards=sorted(d[0])),
                    dict(reason="chance redraw", hand_hit=hit, redraw=round(d[3], 4)),
                )
            if hit < 0.13 and not selected[0]:
                return
    if not h.dl and not change:
        return
    if not h.dl and hit < previous + 0.005:
        return
    return (
        "play",
        dict(cards=list(t[3])),
        dict(detail, chance=dict(hit=round(hit, 4), prior=round(previous, 4), changed=change)),
    )
