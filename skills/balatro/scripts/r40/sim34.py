"""Paired, current-row, current-deck Monte Carlo blind simulations.
The scoring kernel is a fast approximation. Holdings are sampled without replacement.
The future identity of covered cards and the game's random state are never inputs.
"""

import ctypes as C
import functools
import math
from collections import Counter

import distribution
import policy
import power
import progression
import runout
import scoring
from engine import area, desc, flags, mod
from native40 import library
from paths40 import reference_weights
from policy import potential, usable
from sampling import D, I, dp, ip
from scoring import active

kernel = C.CDLL(str(library())).blind34
kernel.argtypes = [ip, dp, dp, C.POINTER(dp), dp, I, I, I, I, I, C.c_uint64, D, I, dp]
kernel.restype = I
SLOTS = ("small", "big", "boss")
VICTORY = (100, 300, 1000, 3200, 9000, 25000, 60000, 110000, 200000)


def next_slot(s):
    return next((k for k in SLOTS if s["blinds"][k]["status"] not in ("SKIPPED", "DEFEATED")), "boss")


def row_change(s, row):
    return dict(s, jokers=dict(s["jokers"], cards=row))


def composition(s):
    # Input is the reconstructed owned multiset, never the unplayed stock. Sorting
    # removes even the order in which new visible cards were registered.
    base = list(s.get("composition") or distribution.BASE)
    marked = set(s.get("pillar_marks") or ())
    data = [(c, i in marked) for i, c in enumerate(base)]
    return sorted(
        data, key=lambda x: (x[0].get("key", ""), str(sorted(mod(x[0]).items())), desc(x[0]), x[1])
    )


def money_sensitive(js):
    return any(j["key"] in ("j_bootstraps", "j_bull", "j_vagabond", "j_credit_card") for j in js)


@functools.lru_cache(None)
def weights34():
    return reference_weights()


def dimensions(s, js, name):
    v = s.get("used_vouchers") or {}
    ks = Counter(j["key"] for j in js if active(j))
    effective = Counter(j for _, j, _, __ in scoring.resolve(js) if j)
    hands = (
        4
        + int("v_grabber" in v)
        + int("v_nacho_tong" in v)
        - int("v_hieroglyph" in v)
        - ks["j_troubadour"]
    )
    disc = (
        3
        + int("v_wasteful" in v)
        + int("v_recyclomancy" in v)
        - int("v_petroglyph" in v)
        + 2 * ks["j_merry_andy"]
        + ks["j_drunkard"]
    )
    if name == "The Needle":
        hands = 1
    hands += 3 * effective["j_burglar"]
    if name == "The Water" or effective["j_burglar"]:
        disc = 0
    n = (
        8
        + int("v_paint_brush" in v)
        + int("v_palette" in v)
        - 2 * ks["j_stuntman"]
        + ks["j_juggler"]
        + 2 * ks["j_troubadour"]
        - ks["j_merry_andy"]
        - int(name == "The Manacle")
    )
    n += sum(
        max(1, min(5, int(scoring.currently(j, 3))))
        for j in js
        if j["key"] == "j_turtle_bean" and active(j)
    )
    return min(11, max(1, n)), min(14, max(1, hands)), min(9, max(0, disc))


def prep_scene(s, slot):
    b = s["blinds"][slot]
    js = area(s, "jokers")
    name = b["name"]
    target = max(1.0, float(b["score"]))
    if any(j["key"] == "j_chicot" and active(j) for j in js) and slot == "boss":
        name = "Big Blind"
        target = 2 * max(1, s["blinds"]["small"]["score"])
    ix = power.applied_order(s, policy.reorder(s, weights34()))
    js = [js[i] for i in ix]
    src = composition(s)
    assert len(src) <= 100 and all(
        c.get("key") != "HIDDEN" and not flags(c).get("hidden") for c, _ in src
    )
    base = [
        dict(c, state={"debuff": True}) if used and name == "The Pillar" else c for c, used in src
    ]
    n, h, d = dimensions(s, js, name)
    n = min(n, len(base))
    assert n >= 1
    ks = [j["key"] for j in js if active(j)]
    # For Verdant Leaf, use a visible, sellable low-priority Joker if there is one.
    if name == "Verdant Leaf" and any(usable(c) for c in js):
        k = min(
            (i for i, j in enumerate(js) if usable(j)), key=lambda i: potential(js[i], s, weights34())
        )
        js = js[:k] + js[k + 1 :]
        name = "Big Blind"
    stock = distribution.effects(base, name, ks)
    board = dict(
        s,
        jokers=dict(s["jokers"], cards=js),
        blinds=dict(current=dict(type=b["type"], status="CURRENT", score=target, name=name)),
        hand=dict(cards=stock[:n]),
        deck_left=len(stock) - n,
        hands={k: dict(v, played_this_round=0) for k, v in s["hands"].items()},
        round=dict(hands_left=h, hands_played=0, discards_left=d, discards_used=0, chips=0),
    )
    return scoring.Hand(board), stock[n:], name, target


def simulate(s, slot=None, reps=12, salt=418041):
    slot = slot or next_slot(s)
    h, rest, name, target = prep_scene(s, slot)
    plan = runout.Plan(h, rest)
    data = (D * (6 * reps))()
    status = kernel(
        plan.cfg,
        plan.cards,
        plan.last,
        plan.tables,
        plan.growth,
        h.n + len(rest),
        h.hl,
        h.dl,
        plan.mode,
        reps,
        salt,
        target,
        int(name == "The House"),
        data,
    )
    if status != reps:
        raise ValueError(("bad rollout", status, slot, h.hl, h.dl, h.n))
    total = list(data[0::6])
    unused = data[1::6]
    disc = data[2::6]
    first = data[3::6]
    kinds = data[4::6]
    # Extrapolate unused plays only in the strength estimate, never in the success label.
    ability = sorted(
        min(16.0, max(0.0, x / target) * h.hl / max(1, h.hl - v)) for x, v in zip(total, unused)
    )
    won = [v >= target for v in total]

    def avg(a):
        return sum(a) / reps

    sev = [min(1.0, x / target) for x in total]
    v = [
        avg(won),
        avg(sev),
        avg(math.log2(max(0.0625, z)) for z in ability) / 4,
        math.log2(max(0.0625, ability[reps // 4])) / 4,
        math.log2(max(0.0625, ability[3 * reps // 4])) / 4,
        avg(first[i] >= target for i in range(reps)),
        avg(v if ok else 0 for v, ok in zip(unused, won)) / h.hl,
        avg(disc) / max(h.dl, 1),
        avg(k <= 1 for k in kinds),
        avg(k in (4, 5, 8) for k in kinds),
    ]
    assert all(math.isfinite(x) for x in v)
    return tuple(round(x, 6) for x in v)


def for_boss(s):
    slot = next_slot(s)
    if slot == "boss":
        return s
    n = 2 - SLOTS.index(slot)
    fut, js = progression.projection(
        s, area(s, "jokers"), n, weights34().get("_rates", progression.PRIORS)
    )
    return row_change(fut, js)


def paired(s, reps=10):
    x = simulate(s, reps=reps)
    b = x if next_slot(s) == "boss" else simulate(for_boss(s), "boss", max(6, reps - 2))
    return x + b
