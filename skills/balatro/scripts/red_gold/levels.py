"""Marginal value of one public planet upgrade on exactly the same card panel."""

from math import log

from engine import area, key
from focus import favoured
from scoring import NAMES, PLANETS, active, currently, jnames

INCREASE = dict(
    zip(
        NAMES,
        [
            (10, 1),
            (15, 1),
            (20, 1),
            (20, 2),
            (30, 3),
            (15, 2),
            (25, 2),
            (30, 3),
            (40, 4),
            (35, 3),
            (40, 4),
            (50, 3),
        ],
    )
)
BY_ITEM = {"c_" + k: n for n, k in PLANETS.items()}
ROW = {"High Card": "high", "Pair": "pair", "Two Pair": "two", "Straight": "straight", "Flush": "flush"}


def scenario(s, hand):
    hands = s["hands"].copy()
    h = hands[hand]
    chips, m = INCREASE[hand]
    hands[hand] = dict(h, level=h["level"] + 1, chips=h["chips"] + chips, mult=h["mult"] + m)
    row = [
        dict(j, forecast_scale=max(1.0, currently(j)) + 0.1)
        if key(j) == "j_constellation" and active(j)
        else j
        for j in area(s, "jokers")
    ]
    return dict(s, hands=hands, jokers=dict(s["jokers"], cards=row)), row


def relative(a, b):
    return min(1.0, max(-0.4, log(max(1.0, a) / max(1.0, b))))


def lift(panel, s, name):
    hand = BY_ITEM.get(name)
    if hand is None or hand not in s["hands"]:
        return 0.0
    row = area(s, "jokers")
    before = panel.sample(s, row)
    future, js = scenario(s, hand)
    after = panel.sample(future, js)
    projected = relative(after["proj"], before["proj"])
    freq = after.get("freq", {}).get(hand, 0.0)
    floor = relative(after["floor"], before["floor"])
    typ = ROW.get(hand)
    repeat = relative(after[typ], before[typ]) if typ else projected
    direct = repeat * min(
        1.0, freq + 0.35 * int(hand == favoured(s)) + 0.16 * int(hand == "Pair" and "_learned_focus" not in s)
    )
    immediate = 0.65 * projected + 0.15 * floor + 0.20 * direct
    if s["state"] == "SHOP" and s["blinds"]["big"].get("status") in ("DEFEATED", "SKIPPED"):
        p0 = panel.upcoming(s, row, before)
        p1 = panel.upcoming(future, js, after)
        if p0 > 0:
            immediate = 0.54 * immediate + 0.46 * relative(p1, p0)
    return min(0.8, max(0.0, immediate))


def price_value(panel, s, name, old):
    if name not in BY_ITEM:
        return old
    benefit = lift(panel, s, name)
    delta = min(20.0, benefit * (55 if s["ante_num"] >= 5 else 45))
    if "j_constellation" in jnames(s):
        return 0.81 * old + delta
    retention = 0.68 if s["ante_num"] <= 3 else 0.53
    return old * retention + delta
