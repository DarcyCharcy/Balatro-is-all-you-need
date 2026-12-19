"""Compare shops using the same set of surrogate hands for every prospective Joker.
The table is fixed synthetic input. No access to the game's RNG, deck sequence,
game files or game process. Scores are not treated as guaranteed.
"""

import random
from collections import Counter
from functools import lru_cache
from statistics import mean

from engine import mod
from sampling import RED, D, I, cards_for, dp, ip, lib, prep
from scoring import FACES, NAMES, RANK, Hand, jnames, rank, suit

lib.panel_eval.argtypes = [ip, dp, dp, ip, I, I, dp]
lib.panel_eval.restype = I
BASE = [dict(key=s + "_" + RANK[r], value=dict(rank=RANK[r], suit=s)) for r, s in RED]


@lru_cache(None)
def samples(n, num, m):
    rng = random.Random(7000723)
    table = []
    for _ in range(num):
        row = rng.sample(range(m), n)
        row.sort(key=lambda x: -(x % 13))
        table.extend(row)
    return (I * len(table))(*table)


def effects(cards, blind, keys):
    if not blind:
        return cards
    debuffed = {"The Head": "H", "The Club": "C", "The Goad": "S", "The Window": "D"}.get(blind)
    if not (debuffed or blind in ("The Plant", "Verdant Leaf")):
        return cards

    def disabled(c):
        if debuffed:
            return suit(c) == debuffed or mod(c).get("enhancement") == "WILD"
        if blind == "The Plant":
            return rank(c) in FACES or "j_pareidolia" in keys
        return True

    return [dict(c, state={"debuff": True}) if disabled(c) else c for c in cards]


def assess(scene, js, left, disc, stock=None):
    scene = dict(scene)
    stock = stock if stock and len(stock) >= 14 else BASE
    if scene.get("_leaf"):
        stock = [dict(c, state={"debuff": True}) for c in stock]
    js = list(js)
    ks = Counter(jnames(scene))
    vk = scene.get("used_vouchers") or {}
    blind = scene.get("_situation")
    stock = effects(stock, blind, ks)
    n = (
        8
        + int("v_paint_brush" in vk)
        + int("v_palette" in vk)
        - 2 * ks["j_stuntman"]
        + ks["j_juggler"]
        + 2 * ks["j_troubadour"]
        - ks["j_merry_andy"]
    )
    n += min(2, 2 * ks["j_turtle_bean"]) - int(blind == "The Manacle")
    if ks["j_four_fingers"]:
        n += 1
    n = min(10, max(4, n))
    num = 56 if n <= 8 else 40
    d = (
        0
        if ks["j_burglar"] or blind == "The Water"
        else min(3, disc)
        if ks["j_banner"]
        else 0
        if ks["j_mystic_summit"]
        else 1
    )
    scene.update(
        hand={"cards": stock[:n]},
        jokers=dict(scene["jokers"], cards=js),
        deck_left=32,
        round=dict(
            hands_left=max(1, left - 1), hands_played=1, discards_left=d, discards_used=disc - d, chips=0
        ),
    )
    h = Hand(scene)
    if ks["j_mystic_summit"] and not ks["j_burglar"]:
        h.j = [
            (c, "j_joker", v, source) if j == "j_mystic_summit" and ks["j_banner"] else (c, j, v, source)
            for c, j, v, source in h.j
        ]
    cfg, _, late = prep(h)
    features = cards_for(Hand(dict(scene, hand={"cards": stock}), js))
    table = samples(n, num, len(stock))
    out = (D * (2 * num))()
    code = lib.panel_eval(cfg, (D * len(features))(*features), late, table, len(stock), num, out)
    if code != num:
        raise RuntimeError("Invalid synthetic row")
    histogram = Counter()
    values = []
    for i in range(num):
        score = out[2 * i]
        kind = int(out[2 * i + 1])
        histogram[kind] += 1
        # Scores are observed for the first hand. Repeated hands activate Card Sharp.
        if h.k["j_card_sharp"]:
            boost = {0: 0.64, 1: 0.67, 2: 0.43, 3: 0.25, 4: 0.21, 5: 0.33}.get(kind, 0.05)
            score *= 1 + (3 ** h.k["j_card_sharp"] - 1) * boost
        values.append(score)
    values.sort()
    typical = values[int(num * 0.6)]
    trimmed = mean(values[int(num * 0.15) : int(num * 0.9)])
    high = values[int(num * 0.87)]
    floor = values[int(num * 0.28)]
    if ks["j_burglar"]:
        effective = 0.71 * trimmed + 0.29 * typical
    else:
        effective = 0.36 * trimmed + 0.19 * typical + 0.32 * high + 0.13 * floor
    if h.k["j_acrobat"] and left > 1:
        effective *= 1 + (3 ** h.k["j_acrobat"] - 1) / left
    if h.k["j_mystic_summit"] and not ks["j_burglar"] and not ks["j_banner"]:
        effective *= 0.91
    if h.k["j_banner"]:
        effective *= 0.83
    if ks["j_shortcut"] or ks["j_smeared"]:
        effective *= 1.045
    if ks["j_bloodstone"]:
        effective *= 1.48 if ks["j_oops"] else 1.21
    if ks["j_four_fingers"]:
        effective *= 1.13
    if ks["j_troubadour"]:
        effective *= max(0.25, 1 - 1 / max(1, left))
    if n < 7 and not ks["j_half"]:
        effective *= 0.95
    return dict(
        normal=max(1.0, effective),
        floor=floor,
        peak=high,
        freq={NAMES[i]: round(n / num, 4) for i, n in histogram.items()},
    )
