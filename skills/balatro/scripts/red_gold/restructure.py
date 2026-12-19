"""Compare visible multi-card Stencil trades and conversions of spare shop slots."""

from itertools import combinations
from math import log

from engine import area, key, mod
from policy import critical, edition, price, rent, selling, target_score, usable
from scoring import active

PROTECTED = set(
    "j_stencil j_madness j_mr_bones j_invisible j_luchador j_chicot j_blueprint j_brainstorm j_yorick j_hologram j_constellation j_burnt j_triboulet j_caino j_cavendish".split()
)


def trim(panel, s, c=None, free=False, forbid=()):
    """Find a stronger row with fewer occupied slots. Only commit one visible action."""
    from valuation import advance, distance, equity, rel

    js = area(s, "jokers")
    if c is None and not any(key(j) == "j_stencil" and active(j) for j in js):
        return
    addition = [] if c is None else [c]
    if c and (key(c) != "j_stencil" or (mod(c).get("perishable") and not critical(s))):
        return
    if (
        c is None
        and all(key(j) != "j_stencil" or mod(j).get("perishable") in (1, 2) for j in js)
        and not critical(s)
    ):
        return
    if c and rent(c) and s["ante_num"] < 5:
        return
    fee = 0 if c is None or free else price(c)
    targets = [
        i
        for i, j in enumerate(js)
        if usable(j)
        and edition(j) != "NEGATIVE"
        and key(j) not in PROTECTED
        and "sell" + key(j) not in forbid
    ]
    if not targets:
        return
    slots = s["jokers"]["limit"] - len(js)
    if c is None and slots >= 3:
        return
    goal = target_score(s)
    turns = distance(s)
    ahead = min(3, turns - 1)
    prior = panel.upcoming(s, js, panel.sample(s, js))
    future = advance(panel, s, js, ahead) if ahead else prior
    capital = equity(s, js, panel.w, turns)
    best = None
    for count in range(1, min(3, len(targets)) + 1):
        if len(js) + len(addition) - count < 2:
            continue
        for sel in combinations(targets, count):
            first = max(sel, key=lambda i: selling(js[i]) + 0.25 * rent(js[i]))
            if fee > 0 and s["money"] + selling(js[first]) < fee:
                continue
            row = [j for i, j in enumerate(js) if i not in sel] + addition
            funds = s["money"] - fee + sum(selling(js[i]) for i in sel)
            state = dict(s, money=funds)
            now = panel.upcoming(state, row, panel.sample(state, row))
            improvement = rel(now, prior)
            if improvement < (0.085 if turns > 3 else 0.035):
                continue
            later = advance(panel, state, row, ahead) if ahead else now
            delt = rel(later, future)
            weight = 0.92 if now < 1.15 * goal or turns <= 2 else 0.61 if turns <= 6 else 0.49
            benefit = improvement * weight + delt * (1 - weight)
            if benefit < 0.06 or (turns > 3 and delt < -0.16):
                continue
            value = 38 * benefit + 0.71 * (equity(state, row, panel.w, turns) - capital) - 1.25 * count
            if value <= 1.3:
                continue
            if best is None or value > best[0]:
                best = (value, first, benefit)
    return best


def resource_value(s, c, row, funds, turns, old_ratio, instant, net):
    """Extra value from actions that ordinary hand scores cannot represent."""
    k = key(c)
    if k == "j_campfire" and funds >= 13 and turns <= 12:
        # Allow for legal purchases and sales at the known shop price. No
        # assumptions about a particular item on a future refresh.
        affordable = sum(
            1
            for v in area(s, "shop")
            if v != c and v.get("set", "").upper() in ("TAROT", "PLANET") and price(v) <= funds
        )
        owned = sum(
            key(x) not in ("c_justice", "c_hermit", "c_fool", "c_temperance", "c_mercury")
            for x in area(s, "consumables")
        )
        current = owned + affordable
        reserve = 0 if turns <= 2 or old_ratio < 0.63 else 10 if turns <= 5 else 20
        sales = current + min(4, max(0, funds - reserve - 3 * affordable) / 7.0)
        if sales and (s["ante_num"] >= 6 or old_ratio < 0.92):
            benefit = log(1 + 0.225 * sales)
            if instant + benefit > 0.12:
                return 31 * benefit, benefit * 0.82
    if (
        k == "j_invisible"
        and not rent(c)
        and not mod(c).get("eternal")
        and turns >= 4
        and old_ratio >= 1.36
        and net > -0.095
    ):
        assets = [j for j in row if j != c and not mod(j).get("perishable") and not rent(j)]
        core = sum(
            key(j) in PROTECTED
            or key(j)
            in ("j_card_sharp", "j_blackboard", "j_duo", "j_baseball", "j_seeing_double", "j_stuntman")
            for j in assets
        )
        if core >= 1 and len(row) >= 2:
            return 14 * core / (len(row) - 1) + 5, 0.12
    if k == "j_astronomer" and turns >= 7 and old_ratio >= 1.2 and net > -0.08 and not rent(c):
        return 6 + 4 * int(any(key(j) == "j_constellation" for j in row)), 0.07
    return 0.0, 0.0
