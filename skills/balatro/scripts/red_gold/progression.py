"""Estimate changes to the current Joker row from finished training games.

Every training observation spans two consecutive public shop exits, requiring
the same physical effect on the row throughout. Replacements and ambiguous
duplicates are excluded. The forecast does not postulate any future shop stock.
"""

import re
from collections import Counter

from engine import desc, mod
from focus import favoured
from levels import INCREASE
from scoring import active, currently

# Prior change per completed round. Sparse cards shrink towards these estimates.
PRIORS = {
    "j_green_joker": 2.1,
    "j_square": 10.0,
    "j_runner": 6.5,
    "j_wee": 9.0,
    "j_trousers": 2.4,
    "j_ride_the_bus": 1.55,
    "j_castle": 8.5,
    "j_flash": 1.8,
    "j_red_card": 2.1,
    "j_constellation": 0.125,
    "j_hologram": 0.16,
    "j_vampire": 0.09,
    "j_steel_joker": 0.045,
    "j_lucky_cat": 0.07,
    "j_glass": 0.05,
    "j_yorick": 0.38,
    "j_fortune_teller": 1.05,
    "j_ramen": -0.078,
    "j_popcorn": -4.0,
    "j_ice_cream": -12.0,
    "j_madness": 0.32,
    "j_caino": 0.1,
    "j_throwback": 0.04,
}
PHYSICAL = {"j_popcorn", "j_ice_cream", "j_ramen"}
PRODUCTS = {
    "j_constellation",
    "j_hologram",
    "j_vampire",
    "j_steel_joker",
    "j_lucky_cat",
    "j_glass",
    "j_yorick",
    "j_ramen",
    "j_madness",
    "j_caino",
    "j_throwback",
}


def observation(t):
    keys = t.get("jokers", [])
    descriptions = t.get("jdescription", [])
    flags = t.get("jmods", [])
    out = {}
    for k, effect, m in zip(keys, descriptions, flags):
        if k not in PRIORS or keys.count(k) != 1:
            continue
        out[k] = (
            currently(dict(key=k, value=dict(effect=effect))),
            m.get("edition"),
            m.get("eternal", False),
        )
    return out


def empty():
    return {key: [0, 0.0] for key in PRIORS}


def accumulate(stats, trace):
    data = None
    last = -1
    changed = set()
    for e in trace:
        if e.get("method") in ("sell", "pack", "buy") and e.get("item", "").startswith("j_"):
            changed.add(e["item"])
        if e["method"] != "next_round":
            continue
        row = observation(e)
        if data and last == e["r"] - 1:
            for k, v in row.items():
                if k in changed or k not in data or v[1:] != data[k][1:]:
                    continue
                delta = v[0] - data[k][0]
                # Clip large reset effects independently of the final result.
                bound = max(0.4, abs(PRIORS[k]) * 4.0)
                delta = max(-bound, min(bound, delta))
                z = stats[k]
                z[0] += 1
                z[1] += delta
        changed.clear()
        data = row
        last = e["r"]


def rates(stats):
    return {k: round((16 * PRIORS[k] + total) / (n + 16), 5) for k, (n, total) in stats.items()}


def lifetime(c):
    if c["key"] not in ("j_turtle_bean", "j_selzer", "j_seltzer"):
        return None
    text = desc(c)
    take = re.search(r"(?:next |[+])(\d+)(?: hand|$)", text)
    if take:
        return int(take[1])
    return 10 if c["key"] != "j_turtle_bean" else 4


def picking_regular(s):
    return s["blinds"]["big"].get("status") not in ("DEFEATED", "SKIPPED")


def sacrifices(s, row):
    return [
        i for i, c in enumerate(row) if c["key"] not in ("j_madness", "HIDDEN") and not mod(c).get("eternal")
    ]


def madness_cases(s, row):
    if not picking_regular(s) or not any(c["key"] == "j_madness" and active(c) for c in row):
        return None
    targets = sacrifices(s, row)
    project = [
        dict(c, forecast_scale=max(1.0, currently(c)) + 0.5) if c["key"] == "j_madness" else c for c in row
    ]
    return [[c for i, c in enumerate(project) if i != victim] for victim in (targets or [None])]


def projection(s, row, duration, rates, with_levels=True):
    """Prepare an independent in-memory valuation scenario, with no calls to the game."""
    js = []
    keys = Counter(q["key"] for q in row if active(q))
    funds = min(1.4, max(0.52, (s["money"] + 15) / 38))
    for c in row:
        if not active(c):
            continue
        remaining = mod(c).get("perishable")
        if remaining is not None and remaining <= duration:
            continue
        k = c["key"]
        if k == "j_turtle_bean" and duration >= lifetime(c):
            continue
        if k in ("j_selzer", "j_seltzer") and duration * 2.75 >= lifetime(c):
            continue
        if duration >= 2 and keys["j_madness"] and k != "j_madness" and not mod(c).get("eternal"):
            continue
        if k not in rates:
            js.append(c)
            continue
        growth = rates[k]
        if k in ("j_hologram", "j_constellation", "j_red_card", "j_flash", "j_fortune_teller"):
            growth *= funds
        if k == "j_hologram":
            growth += 0.23 * (keys["j_certificate"] + keys["j_marble"] + keys["j_dna"])
        if k == "j_vampire" and keys["j_midas_mask"]:
            growth += 0.24
        if k in ("j_square", "j_green_joker", "j_trousers", "j_ride_the_bus") and keys["j_burglar"]:
            growth *= 1.5
        if k == "j_wee":
            growth *= 1 + 0.8 * keys["j_hanging_chad"] + 0.5 * keys["j_hack"]
        if k == "j_runner":
            growth *= 1 + 0.65 * keys["j_shortcut"] + 0.35 * keys["j_four_fingers"]
        if k == "j_ride_the_bus" and keys["j_pareidolia"]:
            growth = 0.0
        if k == "j_yorick" and keys["j_burglar"]:
            growth = 0.0
        if k == "j_castle" and keys["j_burglar"]:
            growth = 0.0
        if k == "j_ramen" and keys["j_green_joker"]:
            growth *= 0.57
        base = currently(c)
        if k in PRODUCTS:
            base = max(1.0, base)
        future = max(0.0, base + duration * growth)
        if k == "j_ramen" and future <= 1.0:
            continue
        if k in PHYSICAL and future <= 0:
            continue
        # This number belongs to the evaluator only. No game state is written.
        js.append(dict(c, forecast_scale=future))
    # Planned repetitions grow Supernova and Burnt Joker. Count only a
    # conservative fraction of the effect that could plausibly be earned.
    hands = {k: dict(v) for k, v in s["hands"].items()}
    if keys["j_supernova"]:
        for hand, added in [
            ("Pair", 1.4),
            ("High Card", 0.72),
            ("Two Pair", 0.72),
            ("Straight", 0.25),
            ("Flush", 0.25),
        ]:
            hands[hand]["played"] += duration * added
    if with_levels and (
        keys["j_burnt"]
        or keys["j_space"]
        or keys["j_certificate"]
        or keys["j_astronomer"]
        or any(mod(c).get("seal") == "BLUE" for c in s.get("composition", []))
    ):
        future_levels = round(
            duration
            * (
                0.76 * keys["j_burnt"]
                + 0.29 * keys["j_certificate"]
                + 0.34 * keys["j_astronomer"]
                + 0.44 * keys["j_space"] * (1 + keys["j_oops"])
                + 0.39 * int(any(mod(c).get("seal") == "BLUE" for c in s.get("composition", [])))
            )
        )
        selected = favoured(s, row)
        if keys["j_burnt"] and selected not in ("High Card", "Pair", "Two Pair"):
            selected = "Pair"
        h = hands[selected]
        cm, mm = INCREASE[selected]
        h["mult"] += mm * future_levels
        h["chips"] += cm * future_levels
        h["level"] += future_levels
    return dict(s, hands=hands), js
