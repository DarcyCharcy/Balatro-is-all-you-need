"""Assess a Joker swap against keeping the current row over several horizons.

The hand evaluator sees invented comparison hands, not the order of a live deck.
The three scenarios price a confirmed next blind, development through the next
ante, and a capped seven-round projection. An offer is compared against the same
player position and future assumptions, including development of kept Jokers.
"""

from collections import Counter
from math import log

import outlook
import midgame
import state_value
from development import from_shop
from engine import area, mod
from expert import clip, forecast
from focus import favoured
from levels import INCREASE
from horizon import estimate
from inventory import notes
from policy import (
    altkind,
    capacity,
    edition,
    price,
    rent,
    selling,
    target_score,
    usable,
)
from progression import projection
from restructure import resource_value
from scoring import active

CASH = {
    "golden": 4.0,
    "mail": 4.8,
    "trading": 3.1,
    "business": 2.5,
    "to_the_moon": 3.4,
    "reserved_parking": 1.2,
    "rocket": 2.5,
    "cloud_9": 3.9,
    "egg": 2.4,
    "gift": 2.2,
    "cartomancer": 3.8,
    "certificate": 4.0,
    "hallucination": 1.8,
    "rough_gem": 2.0,
    "chaos": 3.1,
    "satellite": 2.3,
    "delayed_grat": 1.5,
    "todo_list": 1.45,
    "faceless": 1.2,
    "riff_raff": 3.1,
    "astronomer": 3.0,
    "midas_mask": 1.9,
    "ticket": 0.3,
    "8_ball": 0.6,
    "superposition": 0.25,
    "vagabond": 0.45,
    "invisible": 2.0,
    "sixth_sense": 0.8,
    "matador": 0.6,
    "burglar": 1.9,
    "seance": 0.2,
    "perkeo": 3.6,
}
GROW = {
    "hologram": 11,
    "constellation": 10,
    "burnt": 14,
    "supernova": 7,
    "green_joker": 8,
    "trousers": 10,
    "square": 7,
    "ride_the_bus": 6,
    "red_card": 6,
    "flash": 6,
    "space": 8,
    "castle": 5.5,
    "wee": 6.5,
    "runner": 4,
    "fortune_teller": 4,
    "vampire": 3,
    "steel_joker": 3,
    "lucky_cat": 2,
    "glass": 2,
    "campfire": 3,
    "madness": 6,
    "yorick": 16,
}
ANCHOR = {
    "blueprint": 18,
    "brainstorm": 17,
    "hanging_chad": 8,
    "photograph": 7,
    "sock_and_buskin": 4,
    "blackboard": 9,
    "card_sharp": 9,
    "seeing_double": 5,
    "cavendish": 12,
    "duo": 7,
    "baseball": 8,
    "stuntman": 7,
    "gros_michel": 3,
    "acrobat": 3,
    "ancient": 4,
    "burglar": 4,
    "blue_joker": 4,
    "bull": 2,
    "half": 3,
    "abstract": 3,
    "triboulet": 14,
    "caino": 9,
    "yorick": 7,
    "perkeo": 9,
    "chicot": 7,
    "mime": 2,
    "trio": 1,
    "banner": 2,
    "fibonacci": 3,
    "invisible": 4,
    "certificate": 10,
    "juggler": 1,
    "troubadour": 0.25,
    "chaos": 0.8,
    "bloodstone": 3,
    "luchador": 0.2,
    "drivers_license": 2,
    "madness": 1,
    "selzer": 2,
    "turtle_bean": 1,
}
CORE = {k for k, v in ANCHOR.items() if v >= 5} | {k for k, v in GROW.items() if v >= 6}
HARD = {
    "Violet Vessel",
    "The Needle",
    "The Wall",
    "The Flint",
    "The Eye",
    "The Plant",
    "The Water",
    "Crimson Heart",
    "Verdant Leaf",
    "The Mark",
    "The Fish",
    "The Pillar",
    "The Arm",
    "The Manacle",
    "The House",
}


def distance(s):
    return max(
        1,
        3 * (8 - s["ante_num"])
        + 1
        + sum(s["blinds"][i].get("status") not in ("DEFEATED", "SKIPPED") for i in ("small", "big")),
    )


def effective(name, keys, s):
    if name == "satellite":
        return min(7, sum(h["level"] > 1 for h in s["hands"].values()) * 0.9)
    if name == "to_the_moon":
        return min(5, max(1, (s["money"] + 6) // 5))
    if name == "business":
        return 2.1 + 1.5 * (keys["hanging_chad"] + keys["sock_and_buskin"])
    if name == "gift":
        return min(4.65, 1.75 + 0.62 * len(keys)) + 3 * keys["swashbuckler"]
    if name == "egg":
        return 2.45 + 2.5 * keys["swashbuckler"]
    if name == "ticket":
        return 0.3 + 5 * keys["midas_mask"]
    if name == "riff_raff":
        return 3.55 if len(keys) < 4 else 1.4
    if name == "8_ball":
        return 0.6 + keys["hanging_chad"] * 1.4
    if name in ("trading", "mail", "faceless") and keys["burglar"]:
        return 0.0
    return CASH.get(name, 0.0)


def equity(s, row, w, remaining):
    """Utilities are incremental. Avoid counting the full starting row twice."""
    cards = [c for c in row if active(c)]
    keys = Counter(altkind(q) for q in cards)
    v = 0.0
    long = clip((remaining - 1) / 9, 0, 1)
    tempo = clip((remaining - 1) / 4, 0, 1)
    for j in cards:
        n = altkind(j)
        m = mod(j)
        per = m.get("perishable")
        rental = rent(j)
        eternal = m.get("eternal")
        lifetime = min(1.0, (per or 9) / max(1, min(8, remaining)))
        earned = effective(n, keys, s)
        if eternal and n in ("gift", "egg"):
            earned = 0
        if per is not None and per <= 1:
            earned *= 0.15
        v += earned * (1 + 2 * long) * lifetime * tempo * w["economy"]
        v -= rental * min(4.8, remaining - 1, per or 8) * w["rental"] * (1.3 if eternal else 0.88)
        v += GROW.get(n, 0.0) * long * lifetime * w["scaling"]
        v += ANCHOR.get(n, 0.0) * (0.18 + 0.82 * tempo) * lifetime * w["engine"]
        if eternal:
            attr = 1.6 if n in CORE else 4.0 if n in ANCHOR or n in GROW else 8.5
            if n in CASH and n not in CORE:
                attr += 4.5
            v -= long * attr * w["eternal"]
        else:
            v += min(6, selling(j)) * 0.52 * tempo
        if per and per < remaining:
            v -= min(4, 1.6 + max(0, 3 - per) * 0.85) * w["temporary"] * tempo
        if edition(j) == "NEGATIVE":
            v += 3.2 * tempo
        if n == "gros_michel" and remaining >= 8:
            v += 2.5
        if n == "burnt" and keys["burglar"]:
            v -= 19.0
        if n == "red_card" and s["money"] < 14:
            v -= 3.0
        if n == "ride_the_bus" and any(
            keys[k] for k in ("pareidolia", "photograph", "smiley", "scary_face")
        ):
            v -= 7.0
        if n == "green_joker" and keys["yorick"]:
            v -= 4.0
        if n == "lucky_cat" and not keys["hanging_chad"]:
            v -= 1.2
        if (
            n
            in (
                "runner",
                "castle",
                "trousers",
                "green_joker",
                "supernova",
                "wee",
                "square",
                "ride_the_bus",
                "flash",
                "red_card",
            )
            and per
        ):
            v -= 2 * long
        if n == "madness":
            v += long * (
                sum(bool(mod(c).get("eternal")) for c in cards) * 3.7
                - 3.8 * max(0, sum(not mod(c).get("eternal") for c in cards) - 1)
            )
        if n in ("mime", "dna"):
            inventory = notes(s)
            if n == "mime":
                v += long * (min(6.0, inventory["gold"] * 1.8) + min(8.0, inventory["blue"] * 5.5))
            elif n == "dna":
                v += long * min(
                    14.0,
                    8 * bool(inventory["blue"])
                    + 3 * bool(inventory["purple"])
                    + 4 * bool(inventory["steel"] or inventory["glass"] or inventory["red"]),
                )
        if n == "vagabond" and s["money"] <= 4 and s["ante_num"] <= 4:
            v += 9.5 * long * tempo
        if n == "certificate":
            v += (
                3.6
                if s["ante_num"] <= 4
                and not any(mod(x).get("seal") == "BLUE" for x in s.get("composition", ()))
                else -3.5
                if s["ante_num"] >= 6
                else 0.0
            ) * tempo
            if keys["blueprint"] or keys["brainstorm"]:
                v += 3.8 * long
        if n == "midas_mask" and s["ante_num"] <= 4:
            v += 4.7 * long
        if n == "hologram":
            v += 5.7 * tempo * sum(keys[k] for k in ("certificate", "dna", "marble"))
        if n == "vampire" and keys["midas_mask"]:
            v += 10 * tempo
        if n == "photograph" and keys["hanging_chad"]:
            v += 5.5 * tempo
        if n == "burglar" and (keys["brainstorm"] or keys["blueprint"]):
            v += 9 * tempo
        if n == "campfire" and s["money"] >= 22 and s["ante_num"] >= 4:
            v += 6.5
        if n == "vampire" and not keys["midas_mask"] and len(cards) >= 4:
            v -= 3
    return v


def advance(panel, s, js, steps):
    model = panel.w.get("_development")
    state, row = projection(s, js, steps, panel.rates, with_levels=not model)
    key = favoured(s, js)
    chip, mult = INCREASE[key]
    if model:
        # Expected level growth conditional on reaching the future shop. Only
        # synthetic comparisons use fractional levels. No gameplay state is touched.
        n = steps * from_shop(model, s, js, key)
        if steps > 3:
            n = (n + from_shop(model, s, row, key) * steps) * 0.5
        n = round(n * 4) / 4
    else:
        n = int(steps * (0.18 if s["money"] < 13 else 0.35) + 0.4)
    state["hands"][key]["level"] += n
    state["hands"][key]["chips"] += chip * n
    state["hands"][key]["mult"] += mult * n
    return panel.sample(state, row)["proj"]


def rel(x, y, bound=1.25):
    return clip(log(max(0.01, x) / max(0.01, y)), -bound, bound)


def swap(panel, s, c, boost=False):
    w = panel.w
    js = area(s, "jokers")
    a = s["ante_num"]
    goal = max(1, target_score(s))
    name = altkind(c)
    turns = distance(s)
    old = panel.sample(s, js)
    current = panel.upcoming(s, js, old)
    rating = current / goal
    short = forecast(panel.net, s, js, old) if panel.net else None
    long = estimate(panel.horizon, s, js, old, goal) if panel.horizon else None
    path = w.get("_outlook") if a <= 6 else None
    p_old = outlook.evaluate(path, s, js, goal, old) if path else None
    long_base = state_value.probability(w, s, js, goal, old) if state_value.enabled(w, s) else None
    eq = equity(s, js, w, turns)
    safe = panel.pass_chance(s, js, old)
    near = min(3, turns - 1)
    far = min(7, turns - 1)
    ahead = advance(panel, s, js, near) if near else old["proj"]
    future = advance(panel, s, js, far) if far > near else ahead
    boss = s["blinds"]["boss"]["name"]
    vs_boss = s["blinds"]["big"].get("status") in ("SKIPPED", "DEFEATED")
    urgent = clip((1.75 - rating) / 0.95, 0.0, 1.0)
    danger = rating < 0.89
    free = capacity(s) > 0 or edition(c) == "NEGATIVE"
    choices = [None] if free else [i for i, j in enumerate(js) if usable(j) and edition(j) != "NEGATIVE"]
    if free and not boost:
        for i, j in enumerate(js):
            if not usable(j) or edition(j) == "NEGATIVE":
                continue
            if rent(j) or s["money"] < price(c) <= s["money"] + selling(j):
                choices.append(i)
    best = (-1e6, None, 0.0)
    best_change = 0.0
    for i in choices:
        if i is not None and altkind(js[i]) == "mr_bones" and vs_boss and a >= 7:
            continue
        if i is not None and altkind(js[i]) == "luchador" and vs_boss and boss in HARD:
            continue
        row = [j for t, j in enumerate(js) if t != i] + [c]
        funds = s["money"] + (selling(js[i]) if i is not None else 0) - (0 if boost else price(c))
        if funds < 0 and not boost and price(c) > 0:
            continue
        state = dict(s, money=funds)
        new = panel.sample(state, row)
        immediate = panel.upcoming(state, row, new)
        now = rel(immediate, current, 1.6)
        base = rel(new["floor"], old["floor"], 0.8)
        soon = advance(panel, state, row, near) if near else new["proj"]
        later = advance(panel, state, row, far) if far > near else soon
        mid = rel(soon, ahead)
        late = rel(later, future)
        if turns <= 2:
            urgent = 1.0
        importance = 0.32 + 0.62 * urgent
        if immediate < 1.2 * goal and now < 0:
            importance = 0.95
        composite = now * importance + (1 - importance) * (0.49 * mid + 0.51 * late)
        value = (24 if a <= 3 else 36) * composite + base * (1.5 if a < 4 else 3.0)
        # Do not pay repeatedly for surplus points. A row that can already
        # cover this blind can invest more in leveling and cash generation.
        if rating > 2 and now > 0 and a <= 4:
            value -= min(value * 0.50 if value > 0 else 0, 7.0 * now)
        value += midgame.gain(w, s, current, immediate, goal, ahead, soon, future, later)
        identity = equity(state, row, w, turns) - eq
        value += identity * (0.66 if danger else 0.92)
        if i is not None:
            value -= 1.55 * w["upgrade"]
            if rating < 1.08 and now < -0.04:
                value -= 9
            if now < -0.25 and immediate < goal * 1.5:
                value -= 14
        if safe is not None:
            predicted = panel.pass_chance(state, row, new)
            value += clip(33 * (predicted - safe), -13, 13)
            if predicted < 0.77 and predicted < safe - 0.09:
                value -= 6
        if panel.net:
            p = forecast(panel.net, state, row, new)
            value += clip(18 * (p - short), -5.0, 5.0)
        if panel.horizon:
            p = estimate(panel.horizon, state, row, new, goal)
            value += clip((33 if danger else 54) * (p - long), -7.0, 7.0)
        if path:
            p_new = outlook.evaluate(path, state, row, goal, new)
            # Positions that score similarly can have different access to
            # sustainable multipliers and levels. Cap an extrapolated gain.
            ratio = log((0.015 + p_new) / (0.015 + p_old))
            delta = 5.75 * ratio + 34 * (p_new - p_old)
            ceiling = 3.2 if urgent > 0.85 else 8.1 if a <= 4 else 6.3
            value += clip(delta, -ceiling, ceiling)
        change = 0.0
        if long_base is not None:
            # Hold cash fixed in the learned comparison; price, rent and
            # interest are already charged in the explicit budget. The sampled
            # score still reflects money-sensitive effects after the purchase.
            future_win = state_value.probability(w, s, row, goal, new)
            change = state_value.improvement(w, long_base, future_win, safe)
            value += change
        if name in ("campfire", "invisible", "astronomer"):
            up, increase = resource_value(s, c, row, funds, turns, rating, now, composite)
            value += up
            composite += increase
        if name == "mr_bones":
            if vs_boss and a == 8:
                # The rescue needs one quarter of the posted target. Compare
                # the remaining scoring row after the sale to that threshold.
                # The actual win is accepted only after normal settlement.
                rescue = immediate / goal * (2.65 if boss == "Crimson Heart" else 3.75)
                if rescue > max(0.64, min(1.6, rating) * 1.06):
                    value = max(value, 25 + 10 * min(2.0, rescue) + min(5.0, new["floor"] * 3 / goal))
                    composite = max(0.55, composite)
                elif immediate > 0.14 * goal:
                    value += 22
                    composite = max(0.26, composite)
            elif a >= 7 and (
                immediate >= goal * 1.06 and now >= -0.19 or immediate >= goal * 0.75 and now >= -0.045
            ):
                if not mod(c).get("perishable") or mod(c)["perishable"] >= turns:
                    value = max(value + 12.0, 15.0)
                    composite = max(0.22, composite)
            elif (a == 8 or vs_boss and rating < 1.1) and new["proj"] > 0.17 * goal:
                value += 16
                composite = max(0.42, composite)
        if name == "luchador" and vs_boss and boss in HARD and not mod(c).get("eternal"):
            if now > 0.025:
                value += 23 if boss in ("Violet Vessel", "The Needle", "The Wall", "The Flint") else 13
                composite = max(0.24, composite)
            elif now < -0.11:
                value -= 14
        if (
            name == "luchador"
            and not vs_boss
            and a == 8
            and boss in HARD
            and not mod(c).get("eternal")
            and immediate >= goal * 1.07
            and now > -0.15
        ):
            if not any(q["key"] in ("j_chicot", "j_mr_bones") for q in js):
                value = max(17, value + 12.0)
                composite = max(0.25, composite)
        if name == "burglar" and vs_boss and boss == "The Needle":
            value += 18
            composite = max(0.55, composite)
        if name == "invisible" and (len(row) < 2 or turns <= 2):
            value -= 13
        if name == "madness" and (a > 3 or rent(c) or mod(c).get("perishable")):
            continue
        if (
            name == "madness"
            and a >= 2
            and len(row) > 2
            and not any(mod(q).get("eternal") for q in row if q != c)
        ):
            value -= 19
        if name in ("hanging_chad", "photograph") and all(
            any(key["key"] == z for key in row) for z in ("j_hanging_chad", "j_photograph")
        ):
            if s["blinds"]["boss"]["name"] != "The Plant" or not vs_boss:
                value += 6.5

        if name == "ceremonial":
            continue
        if not boost and getattr(panel, "observed_options", None) is not None:
            panel.observed_options[(id(c), i)] = (value, composite, change)
        if value > best[0]:
            best = (value, i, composite)
            best_change = change
    panel.last_value_change = best_change
    return best
