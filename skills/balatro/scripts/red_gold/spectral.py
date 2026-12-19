"""Evaluate Ankh and Hex using the rows left by each possible random target.

Selling a Joker in an already-open pack is a normal action. We never request
a preview, a selected result, or information about a future pack.
"""

from itertools import combinations
from statistics import mean

from engine import area, key, mod
from focus import blue_in_stock
from market import FUND, PILLARS
from policy import act, edition, rent, selling, target_score, usable
from scoring import active
from valuation import advance, distance, equity, rel

PAIR = {"c_ankh", "c_hex"}
HOLD = {"j_invisible", "j_mr_bones", "j_luchador", "j_chicot", "j_credit_card", "j_madness"}


def images(remaining, which, slots):
    if not remaining or which not in PAIR or len(remaining) >= slots and which == "c_ankh":
        return []
    out = []
    for i, target in enumerate(remaining):
        if which == "c_hex" and edition(target):
            continue
        kept = [c for j, c in enumerate(remaining) if i == j or mod(c).get("eternal")]
        if which == "c_ankh":
            mood = dict(mod(target))
            if mood.get("edition") == "NEGATIVE":
                mood.pop("edition")
            duplicate = dict(target, modifier=mood)
            kept.append(duplicate)
        else:
            coated = dict(target, modifier=dict(mod(target), edition="POLYCHROME"))
            kept = [coated if c is target else c for c in kept]
        out.append(kept)
    return out


def proposal(player, s):
    pack = area(s, "pack")
    js = area(s, "jokers")
    if not 2 <= len(js) <= 6 or not all(active(c) for c in js):
        return
    if any(edition(j) == "NEGATIVE" or key(j) == "j_invisible" for j in js):
        return
    if any(key(j) in HOLD and usable(j) for j in js):
        return
    choices = {key(c) for c in pack}
    if not choices & PAIR:
        return
    if "c_soul" in choices:
        return
    if s["ante_num"] <= 6 and not blue_in_stock(s) and "c_trance" in choices:
        return
    if "c_immolate" in choices and s["money"] < 16:
        return
    panel = player.panel
    slots = s["jokers"]["limit"]
    turns = distance(s)
    before = panel.upcoming(s, js, panel.sample(s, js))
    steps = min(4, turns - 1)
    base = advance(panel, s, js, steps) if steps else before
    capital = equity(s, js, panel.w, turns)
    goal = max(1, target_score(s))
    indices = [i for i in range(len(js)) if usable(js[i]) and "sell" + key(js[i]) not in player.invalid]
    best = None
    for n in range(min(len(indices), 3) + 1):
        for sel in combinations(indices, n):
            row = [j for i, j in enumerate(js) if i not in sel]
            if not row:
                continue
            if turns > 4 and any(
                key(js[i]) in (PILLARS | FUND) and not rent(js[i]) and not mod(js[i]).get("perishable")
                for i in sel
            ):
                continue
            if (
                turns > 6
                and len(sel) >= 2
                and not any(
                    key(q) in PILLARS or key(q) in ("j_stencil", "j_stuntman", "j_yorick", "j_triboulet")
                    for q in row
                )
            ):
                continue
            if any(rent(j) for j in row) and turns > 3:
                continue
            funds = s["money"] + sum(selling(js[i]) for i in sel)
            scene = dict(s, money=funds)
            for k in ("c_ankh", "c_hex"):
                if k not in choices or "pack" + k in player.invalid:
                    continue
                if (
                    k == "c_ankh"
                    and turns > 4
                    and any(
                        mod(c).get("perishable")
                        or key(c) in ("j_ice_cream", "j_popcorn", "j_selzer", "j_turtle_bean")
                        for c in row
                    )
                ):
                    continue
                possible = images(row, k, slots)
                if not possible:
                    continue
                vals = []
                for case in possible:
                    score = panel.upcoming(scene, case, panel.sample(scene, case))
                    if score < min(0.84 * before, 1.21 * goal) or score < 0.58 * before:
                        break
                    later = advance(panel, scene, case, steps) if steps else score
                    immediate = 0.92 if turns <= 2 or before < goal else 0.62 if turns <= 5 else 0.49
                    gain = immediate * rel(score, before) + (1 - immediate) * rel(later, base)
                    funds_gained = min(15, funds - s["money"])
                    vals.append(
                        41 * gain
                        + 0.65 * (equity(scene, case, panel.w, turns) - capital)
                        + 0.55 * funds_gained
                    )
                if len(vals) != len(possible) or min(vals) < -1.0:
                    continue
                merit = 0.6 * mean(vals) + 0.4 * min(vals) - n
                threshold = 13 if "c_immolate" in choices or "c_trance" in choices else 6.5
                if merit > threshold and (not best or merit > best[0]):
                    best = merit, k, [js[i].get("id") for i in sel]
    if best and all(i is not None for i in best[2]):
        return best[1], best[2]


def follow(player, s):
    pack = area(s, "pack")
    js = area(s, "jokers")
    if player.pending is None:
        player.pending = proposal(player, s)
    if player.pending is None:
        return
    name, ids = player.pending
    index = next((i for i, c in enumerate(pack) if key(c) == name), None)
    if index is None or "pack" + name in player.invalid:
        player.pending = None
        return
    for card in ids:
        i = next((i for i, c in enumerate(js) if c.get("id") == card), None)
        if i is None:
            continue
        if not usable(js[i]) or "sell" + key(js[i]) in player.invalid:
            player.pending = None
            return
        return act("sell", joker=i)
    player.pending = None
    if images(js, name, s["jokers"]["limit"]):
        return act("pack", card=index)
