"""Deciding whether to break Verdant Leaf with a legal Joker sale.

Disabled playing cards contribute their hand level but no scoring triggers.
Try an optimistic sequence of repeated hands before committing to the
disabled row. No cards in the drawing order are inspected.
"""

from copy import copy

from engine import area, key, mod
from sampling import prep
from scoring import NAMES

WIDTH = (1, 2, 4, 3, 5, 5, 5, 4, 5, 5, 5, 5)


def ceiling(h):
    """Upper estimate for a disabled row with no copy or random effects.

    Give each future hand the best hand type, already-repeated status and
    maximum possible growth separately. A shortfall points to an opportunity
    to sell. This score does not assert that the upper estimate is attainable.
    """
    if h.dark or any(h.ok) or h.n > 11 or h.minimum != 5 or h.blind != "Verdant Leaf":
        return
    if any(
        h.k[t]
        for t in (
            "j_mr_bones",
            "j_obelisk",
            "j_loyalty_card",
            "j_space",
        )
    ):
        return
    if any(key(c) in ("j_blueprint", "j_brainstorm") for c in h.jokers):
        return
    if area(h.s, "consumables"):
        neutral = {
            "c_star",
            "c_moon",
            "c_sun",
            "c_world",
            "c_lovers",
            "c_justice",
            "c_chariot",
            "c_strength",
            "c_heirophant",
            "c_devil",
            "c_empress",
            "c_tower",
            "c_magician",
        }
        if (
            h.k["j_fortune_teller"]
            or h.k["j_campfire"]
            or any(key(c) not in neutral for c in area(h.s, "consumables"))
        ):
            return
    total = 0.0
    for played in range(h.hl):
        t = copy(h)
        t.hl = h.hl - played
        t.levels = {
            n: dict(q, played_this_round=q["played_this_round"] + played, played=q["played"] + played)
            for n, q in h.levels.items()
        }
        t.misprints = {id(c): 23 for c, j, v, src in h.j if j == "j_misprint"}
        gain = {"j_green_joker": 1, "j_trousers": 2, "j_square": 4, "j_runner": 15, "j_ride_the_bus": 1}
        t.j = [(c, j, v + played * gain.get(j, 0), src) for c, j, v, src in h.j]
        cfg, _, late = prep(t)
        top = 0.0
        for k, name in enumerate(NAMES):
            for width in range(WIDTH[k], min(h.n, 5) + 1):
                conditional = 2 if h.k["j_flower_pot"] and WIDTH[k] >= 4 else 0
                a = conditional * 1440 + ((k * 6 + width) * 4 + 1) * 5
                chips, mult, c, x, m = late[a : a + 5]
                top = max(top, (chips + c) * (mult * x + m))
        total += top
    return total


def lower_without_sale(h):
    high = ceiling(h)
    return high is not None and high < h.gap * 0.9999


def shop(panel, s, row):
    normal = panel.sample(dict(s, _leaf=True), row)["proj"]
    options = [normal]
    for i, c in enumerate(row):
        if mod(c).get("eternal") or key(c) == "HIDDEN" or key(c) == "j_mr_bones":
            continue
        rest = [x for j, x in enumerate(row) if j != i]
        funds = s["money"] + c.get("cost", {}).get("sell", 0)
        options.append(panel.sample(dict(s, money=funds), rest)["proj"])
    return max(options)
