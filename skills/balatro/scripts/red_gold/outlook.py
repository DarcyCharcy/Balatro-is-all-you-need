"""Estimate eventual verified victory from information visible at shop exit.

Predict an entire game before training on it. Each ante contributes at most
one unit of weight, even if all three shops were visited. The small reference
net is fit on the same training data with only stage and power information.
"""

import math
import random
from collections import Counter

from engine import key, mod
from expert import clip, sigmoid
from scoring import active

PRODUCT = set(
    "j_hologram j_constellation j_cavendish j_card_sharp j_blackboard j_duo j_seeing_double j_baseball j_madness j_triboulet j_yorick j_caino j_ancient j_glass j_lucky_cat j_vampire".split()
)
GROW = set(
    "j_green_joker j_supernova j_red_card j_trousers j_ride_the_bus j_wee j_castle j_square j_flash j_fortune_teller".split()
)
CASH = set(
    "j_golden j_mail j_gift j_egg j_satellite j_business j_rocket j_to_the_moon j_chaos j_cloud_9 j_cartomancer j_riff_raff j_trading j_certificate".split()
)
TEMP = set("j_ice_cream j_ramen j_selzer j_popcorn j_turtle_bean".split())
BASE = (0.044, 0.048, 0.062, 0.082, 0.12, 0.18, 0.28, 0.46)


def factors(a, money, keys, mods, level, blue, vouchers, goal, proxy):
    a = max(1, min(8, a))
    names = Counter(keys)
    d = (8 - a) / 7.0
    cash = clip(money, 0, 55)
    row = max(1, proxy["level"])
    power = clip(math.log(max(0.005, proxy["proj"] / max(1, goal))), -2.5, 1.7)
    pair = level.get("Pair", 1) - 1
    main = max([1, *level.values()]) - 1
    primary = clip(math.log(max(0.015, proxy["pair"] / row)), -2, 1)
    floor = clip(math.log(max(0.015, proxy["floor"] / row)), -2, 1)

    def amount(keys0):
        return sum((0.4 if m.get("perishable") else 1.0) for k, m in zip(keys, mods) if k in keys0)

    chad = names["j_hanging_chad"]
    photograph = names["j_photograph"]
    photo = int(bool(photograph and chad))
    xx = amount(PRODUCT) + photo
    hard = amount({"j_hologram", "j_constellation", "j_madness", "j_yorick", "j_caino"})
    productive = amount({"j_burnt", "j_certificate"}) + min(1, blue) + 0.65 * int("v_telescope" in vouchers)
    seal = int(blue > 0)
    cashbonus = amount(CASH)
    rent = sum(int(m.get("rental", False)) for m in mods)
    fade = sum(int(bool(m.get("perishable"))) for m in mods)
    eternal = sum(int(m.get("eternal", False)) for m in mods)
    weak = clip((0.10 - power) / 0.70, 0.0, 1.0)
    x = {
        "bias": 1.0,
        f"stage{a}": 1.0,
        "pace": d,
        "power": power,
        "fall": min(0, power),
        "press": weak,
        "slope": power * d,
        "late": float(a >= 7),
    }
    base = {k: v for k, v in x.items() if v}
    x.update(
        money=min(cash, 25) / 25.0,
        low=max(0, 18 - cash) / 18.0,
        spare=max(0, cash - 25) / 25.0,
        rent=rent * 0.7,
        fading=0.5 * fade,
        slot=0.4 * (len(keys) - 3),
        eternal=0.44 * eternal,
        pair=pair / 6.0,
        main=main / 6.0,
        high=(level.get("High Card", 1) - 1) / 6.0,
        primary=primary,
        floor=floor,
        seal=seal * (0.3 + 0.88 * d),
        many=min(2, max(0, blue - 1)) * (0.25 + 0.65 * d),
        levelers=min(1, productive) * (0.25 + d),
        product=min(1, xx),
        more=min(2, max(0, xx - 1)),
        growing=hard * 0.68,
        short=amount(TEMP) * 0.75,
        active=amount(GROW) * 0.55,
        both=min(1, xx) * min(1, productive),
        cashflow=cashbonus * (0.3 + 0.5 * d),
        foil=sum(m.get("edition") == "FOIL" for m in mods) * 0.4,
        poly=sum(m.get("edition") == "POLYCHROME" for m in mods) * 0.6,
        half=amount({"j_half", "j_stuntman", "j_burglar"}) * 0.5,
        refund=float("v_reroll_surplus" in vouchers),
        grabber=float("v_grabber" in vouchers),
        telescope=float("v_telescope" in vouchers),
        extra=float("v_overstock_norm" in vouchers),
        discount=float("v_clearance_sale" in vouchers),
        rerun=amount({"j_triboulet", "j_ancient", "j_sock_and_buskin", "j_hanging_chad"}) * 0.5,
        photograph=0.4 * photograph,
        photo=photo,
        copy=amount({"j_brainstorm", "j_blueprint"}) * 0.84,
        protect=int("j_mr_bones" in keys and a >= 7),
    )
    x = {k: float(clip(v, -2.5, 2.5)) for k, v in x.items() if v}
    return math.log(BASE[a - 1] / (1 - BASE[a - 1])), base, x


def examples(trace, result):
    rows = [q for q in trace if q["method"] == "next_round" and q.get("estimated") and "blue_cards" in q]
    count = Counter(q["a"] for q in rows)
    out = []
    for q in rows:
        offset, b, x = factors(
            q["a"],
            q["money"],
            q["jokers"],
            q["jmods"],
            q["levels"],
            q["blue_cards"],
            q.get("vouchers", ()),
            q["next"],
            q["estimated"],
        )
        out.append((offset, b, x, int(bool(result["won"])), 1 / count[q["a"]]))
    return out


def initial():
    return dict(
        full={},
        small={},
        total={},
        ref_total={},
        games=0,
        stores=0,
        checked=0,
        tests=0,
        loss=0.0,
        base=0.0,
        ll=0.0,
        ll0=0.0,
    )


def score(w, x, offset):
    return sigmoid(offset + sum(w.get(k, 0) * v for k, v in x.items()))


def fit(w, g, offset, x, y, wt):
    err = score(w, x, offset) - y
    for k, t in x.items():
        value = w.get(k, 0.0)
        penalty = 0.0015 if k == "bias" or k.startswith("stage") else 0.012
        gradient = wt * (err * t + penalty * value)
        g[k] = g.get(k, 1.0) + gradient**2
        w[k] = clip(value - 0.068 * gradient / math.sqrt(g[k]), -1.25, 1.25)


def update(s, groups, passes=1, validate=True):
    samples = [q for group in groups for q in group]
    if validate:
        s["tests"] += len(groups)
        for offset, b, x, y, wt in samples:
            s["checked"] += wt
            p = score(s["full"], x, offset)
            p0 = score(s["small"], b, offset)
            s["loss"] += wt * (p - y) ** 2
            s["base"] += wt * (p0 - y) ** 2
            s["ll"] -= wt * math.log(max(1e-9, p if y else 1 - p))
            s["ll0"] -= wt * math.log(max(1e-9, p0 if y else 1 - p0))
    if not passes:
        return
    s["games"] += len(groups)
    s["stores"] += len(samples)
    gen = random.Random(347 + s["games"])
    for _ in range(passes):
        gen.shuffle(samples)
        for offset, b, x, y, wt in samples:
            fit(s["full"], s["total"], offset, x, y, wt)
            fit(s["small"], s["ref_total"], offset, b, y, wt)


def coeff(s):
    return {k: round(t, 6) for k, t in s["full"].items()}


def metrics(s):
    n = max(1, s["checked"])
    return dict(
        games=s["games"],
        stores=s["stores"],
        checked=round(s["checked"]),
        tests=s["tests"],
        loss=s["loss"] / n,
        baseline=s["base"] / n,
        log_loss=s["ll"] / n,
        reference=s["ll0"] / n,
        coefficients=coeff(s),
    )


def evaluate(w, s, js, goal, proxy, extra_seal=0):
    valid = [j for j in js if active(j)]
    lvl = {name: v["level"] for name, v in s["hands"].items() if v["level"] > 1}
    blue = sum(mod(c).get("seal") == "BLUE" for c in s.get("composition", [])) + extra_seal
    offset, _, x = factors(
        s["ante_num"],
        s["money"],
        [key(j) for j in valid],
        [mod(j) for j in valid],
        lvl,
        blue,
        s.get("used_vouchers") or {},
        goal,
        proxy,
    )
    return score(w, x, offset)
