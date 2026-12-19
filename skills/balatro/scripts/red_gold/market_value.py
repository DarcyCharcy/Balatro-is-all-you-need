"""What different publicly affordable Joker rows could do over three horizons.

These are estimates from other games, not scores guaranteed by buying anything.
Only a settlement can provide a learning label. No shop or deck is generated.
"""

from math import exp, log, log1p
from collections import Counter
from engine import area, key, mod
from scoring import active, currently
from policy import target_score, interest, selling, usable, rent
from state_value import encode
from market import FUND
from outlook import PRODUCT, GROW


def features(s, js, board):
    a = s["ante_num"]
    goal = target_score(s)
    _, _, x = encode(s, js, board, goal)
    now = s["money"]
    b = s["blinds"]
    free = [c for c in js if active(c)]
    good = {key(c) for c in free if not mod(c).get("perishable")}
    row = {key(c) for c in free}
    boss = b["big"]["status"] in ("DEFEATED", "SKIPPED")
    stage = "boss" if boss else "big" if b["small"]["status"] in ("DEFEATED", "SKIPPED") else "small"
    style = "e" if a < 4 else "m" if a <= 5 else "l"
    square = {"j_photograph", "j_hanging_chad"} <= good
    hasx = bool(good & PRODUCT or square)
    source = bool(
        good & {"j_space", "j_burnt", "j_certificate"}
        or "v_telescope" in (s.get("used_vouchers") or {})
        or x.get("blue1")
    )
    cash = interest(s, now) / 5
    inv = Counter(mod(c).get("enhancement") for c in (s.get("composition") or []))
    left = (8 - a) / 7
    cold = max(0.0, min(1.0, (25 - now) / 20))
    gone = max(0.0, min(1.0, (12 - now) / 12))
    pwr = max(-2.3, min(2.3, log(max(0.001, board["proj"] / goal))))
    active_rent = sum(rent(j) for j in js)
    funding = sum(bool(key(j) in FUND and active(j)) for j in js)
    qty = len(js)
    sell = sum(max(0, selling(k)) for k in js if usable(k))
    fallback = min(1.0, max(0, board["floor"]) * 4 / goal)
    x.update(
        {
            "stage/" + stage: 1.0,
            "round/" + str(a) + stage: 1.0,
            "bossrisk": min(0, pwr) * boss,
            "smallrisk": min(0, pwr) * (stage == "small"),
            "floor_ratio": fallback,
            "floor_missing": max(0, 0.8 - fallback),
            "richrow": cash * (1 - cold),
            "gap": cold,
            "emergency": gone,
            "spare_funds": min(max(now - 30, 0) / 30, 2.0),
            "canfund": min(1.0, (max(0, now) + sell) / 30),
            "liquidation": log1p(sell) / 3,
            "interest": cash,
            "savings": cash * left,
            "income": min(2, funding),
            "needmoney": funding * cold,
            "fadeincome": funding * left,
            "expensiverow": active_rent / 6,
            "rentgap": min(3, active_rent / 3) * cold,
            "rentfuture": active_rent / 3 * left,
            "space": max(0, s["jokers"].get("limit", 5) - qty) / 3,
            "tired": sum(int(mod(j).get("perishable", 10) or 10) <= 2 for j in free) / 2,
            "extra": qty / 5,
            "permx": float(hasx),
            "permsource": float(source),
            "both_ready": int(hasx and source),
            "xflat": min(1, len(good & GROW)) * hasx,
            "bluebank": float(source) * cash,
            "permxgap": int(hasx) * gone,
            "growthincome": int(bool(good & GROW)) * cash,
            "balance_held": cash * bool(row & {"j_bull", "j_bootstraps"}),
            "seal_chips": x.get("blue1", 0) * fallback,
            "thick": min(1.0, max(0, len(s.get("composition", [])) - 52) / 12),
            "steel": min(3, inv["STEEL"]) * 0.4,
            "glass": min(3, inv["GLASS"]) * 0.4,
            "goldcards": min(3, inv["GOLD"]) * 0.4,
            "linked": int(square),
            "baron": int("j_baron" in row) * min(2, inv["STEEL"]),
            "photo_plant": int(square and b["boss"].get("name") == "The Plant"),
            "slot_stencil": max(0, 5 - qty) * int("j_stencil" in row),
            "cheap_early": left
            * int("j_chaos" in row or "v_reroll_surplus" in (s.get("used_vouchers") or {})),
            "flatx": int(
                bool(
                    good
                    & {
                        "j_trousers",
                        "j_green_joker",
                        "j_red_card",
                        "j_supernova",
                        "j_ride_the_bus",
                        "j_flash",
                        "j_fortune_teller",
                    }
                )
            )
            * int(hasx),
        }
    )
    for c in free:
        n = key(c)
        if n == "HIDDEN":
            continue
        expiry = mod(c).get("perishable")
        life = min(1.0, (expiry or 10) / (3 + 2 * left))
        x["kind/" + n] = x.get("kind/" + n, 0) + life
        x[style + "/" + n] = 0.52 * life
        if n in (
            "j_green_joker",
            "j_ride_the_bus",
            "j_trousers",
            "j_red_card",
            "j_flash",
            "j_fortune_teller",
        ):
            x["developed"] = x.get("developed", 0) + log1p(max(0, currently(c))) / 3
        if n in ("j_hologram", "j_constellation", "j_lucky_cat", "j_glass", "j_vampire", "j_madness"):
            x["enginelevel"] = x.get("enginelevel", 0) + log(max(1.0, currently(c)))
    for k in (
        "stage/" + stage,
        "permx",
        "permsource",
        "interest",
        "both_ready",
        "space",
        "emergency",
        "power",
    ):
        if x.get(k):
            x["phase/" + style + k] = 0.75 * x[k]
    return {k: float(max(-3.0, min(3.0, v))) for k, v in x.items() if v}


def labels(q, r):
    return (
        int(r["won"] or r["rounds"] > q["r"] + 1),
        int(r["won"] or r["ante"] >= q["a"] + 2),
        int(r["won"]),
    )


def examples(trace, result):
    q = [
        t
        for t in trace
        if t["method"] == "next_round" and t.get("visible_shop") and t.get("estimated") and t["a"] <= 7
    ]
    n = Counter(z["a"] for z in q)
    for t in q:
        s = t["visible_shop"]["state"]
        yield t["a"], features(s, area(s, "jokers"), t["estimated"]), labels(t, result), 1.0 / n[t["a"]]


def predict(x):
    from shop_prior import PARAMETERS

    return tuple(
        1.0 / (1.0 + exp(-min(15.0, max(-15.0, sum(head.get(k, 0.0) * v for k, v in x.items())))))
        for head in PARAMETERS
    )


def value(s, js, board):
    return predict(features(s, js, board))
