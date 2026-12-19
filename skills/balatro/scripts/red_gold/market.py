"""Estimate opportunity costs from legal, completed training shops.

The forecasts reprice an observed sequence of purchases. They cannot predict
the next shop. The aggregate stores only sums by ante and starting liquidity.
The per-offer rate describes what was visible, including offers left behind.
"""

from collections import Counter

from expert import clip
from policy import interest, price
from scoring import jnames
from valuation import distance

ACCESS = {"v_overstock_norm", "v_overstock_plus"}
DISCOUNT = {"v_clearance_sale", "v_liquidation"}
REROLL = {"v_reroll_surplus", "v_reroll_glut"}
ECON = ACCESS | DISCOUNT | REROLL
PILLARS = {
    "j_blueprint",
    "j_brainstorm",
    "j_blackboard",
    "j_card_sharp",
    "j_burnt",
    "j_hologram",
    "j_constellation",
    "j_hanging_chad",
    "j_photograph",
    "j_seeing_double",
    "j_duo",
    "j_baseball",
    "j_cavendish",
    "j_stuntman",
    "j_certificate",
    "j_burglar",
    "j_gros_michel",
}
DEFENSIVE = {"j_mr_bones", "j_luchador", "j_chicot"}
FUND = {
    "j_golden",
    "j_rocket",
    "j_mail",
    "j_trading",
    "j_business",
    "j_to_the_moon",
    "j_gift",
    "j_egg",
    "j_cloud_9",
    "j_cartomancer",
    "j_certificate",
    "j_chaos",
    "j_riff_raff",
    "j_satellite",
    "j_hallucination",
    "j_astronomer",
}
FEATURES = ("n", "discount", "slots", "refresh", "fees", "stores")


def discount(p):
    """Approximate first discount for a positive, undiscounted displayed price."""
    if p <= 1:
        return 0
    return p - max(1, (6 * p + 3) // 8)


def settle(trace):
    """Observed spending summary per shop. Avoid re-counting offers on reorders."""
    step = {}
    prices = Counter()
    reveal = True
    for q in trace:
        if q["phase"] != "SHOP":
            continue
        a = q["a"]
        r = q["r"]
        if r not in step:
            step[r] = {
                "a": a,
                "funded": q["money"] >= 24,
                "discount": 0.0,
                "refresh": 0,
                "fees": 0,
                "slots": 1,
            }
            reveal = True
        z = step[r]
        if reveal and "shop" in q:
            for name, fee, mods in q["shop"]:
                if name.startswith("p_"):
                    continue
                prices["offers"] += 1
                if name in PILLARS and not mods.get("rental"):
                    prices["engine"] += 1
                if name in ("c_hermit", "c_temperance", "c_mercury", "c_fool", "c_justice"):
                    prices["supply"] += 1
                if name in FUND and not mods.get("rental"):
                    prices["cash"] += 1
                if name in (
                    "j_green_joker",
                    "j_supernova",
                    "j_ride_the_bus",
                    "j_trousers",
                    "j_square",
                    "j_red_card",
                ) and not mods.get("rental"):
                    prices["growth"] += 1
            reveal = False
        if q["method"] == "buy" and not q.get("item", "").startswith("v_"):
            p = q["money"] - q.get("after", q["money"])
            if p > 0:
                z["fees"] += p
                z["discount"] += discount(p) * (0.75 if q["item"].startswith("j_") else 1.0)
        if q["method"] == "reroll":
            p = q["money"] - q.get("after", q["money"])
            z["slots"] += 1
            z["refresh"] += min(2, max(p, 0))
            reveal = True
        if q["method"] == "next_round":
            z["used"] = q.get("vouchers", [])
    return list(step.values()), prices


def initial():
    return {"games": 0, "offers": {}, "visits": {}}


def update(stats, trace):
    shops, prices = settle(trace)
    stats["games"] += 1
    for k, v in prices.items():
        stats["offers"][k] = stats["offers"].get(k, 0) + v
    for i, z in enumerate(shops):
        k = str(z["a"]) + ("+" if z["funded"] else "-")
        future = shops[i : i + 10]
        val = stats["visits"].setdefault(k, dict.fromkeys(FEATURES, 0))
        val["n"] += 1
        val["stores"] += len(future)
        for dr, store in enumerate(future):
            for field in ("discount", "refresh", "fees", "slots"):
                val[field] += store[field] * (0.965**dr)


def report(data):
    result = {}
    for k, v in data["visits"].items():
        result[k] = {f: round(n / max(1, v["n"]), 4) for f, n in v.items() if f != "n"}
        result[k]["n"] = int(v["n"])
    exposed = data["offers"]
    den = exposed.get("offers", 0) + 600
    for k, v in (("engine", 0.059), ("supply", 0.050), ("cash", 0.06), ("growth", 0.03)):
        result[k] = round((exposed.get(k, 0) + 600 * v) / den, 5)
    result["games"] = data["games"]
    result["offers"] = den - 600
    return result


def forecast(s, w, coverage):
    n = distance(s)
    a = s["ante_num"]
    profile = w.get("_market", {})
    rich = s["money"] >= 24
    obs = profile.get(str(a) + ("+" if rich else "-"), {})
    prior = min(n, 7.5 if rich else 5.55)
    mix = obs.get("n", 0) / (obs.get("n", 0) + 60)
    r = clip((coverage - 1) * 0.16, -0.15, 0.13)

    def blend(name, rate):
        return ((1 - mix) * prior * rate + mix * obs.get(name, 0)) * (1 + r)

    found = profile.get("engine", 0.059) + profile.get("supply", 0.05) * 0.6
    found += (profile.get("cash", 0.06) if a <= 3 else 0.015) * 0.5
    found += profile.get("growth", 0.03) * (0.73 if a <= 4 else 0.2)
    return dict(
        turns=n,
        rebate=blend("discount", 2.45),
        refresh=blend("refresh", 1.6),
        access=blend("slots", 1.86) * clip(10.7 * found, 0.98, 1.95),
        find=found,
    )


def quote(s, c, w, weak, danger, urgent):
    """Price each long-term voucher against fee plus lost interest."""
    name = c["key"]
    cost = price(c)
    funds = s["money"]
    left = funds - cost
    if cost <= 0:
        return 40.0, "free"
    if name not in ECON or left < 0 or danger:
        return 0.0, ""
    if s["ante_num"] >= 7:
        return 0.0, ""
    bonus = forecast(s, w, weak)
    if name in DISCOUNT:
        expected = bonus["rebate"] * (1 if name == "v_clearance_sale" else 0.87)
    elif name in REROLL:
        expected = bonus["refresh"] + 3.8 * int("j_flash" in jnames(s))
    else:
        expected = bonus["access"]
    erosion = max(0, interest(s, funds) - interest(s, left))
    price_all = cost + erosion * (1.35 if left >= 20 else 1.8)
    if urgent and (weak < 0.67 or left < 25):
        return 0.0, ""
    if left < 15 or left < 20 and (name not in DISCOUNT or weak < 1.22):
        return 0.0, ""
    if left < 25 and (weak < 0.95 or expected < price_all * 1.19):
        return 0.0, ""
    if expected < 0.90 * price_all and funds < 45:
        return 0.0, ""
    return w["economy"] * clip(expected * 0.98 + 2.8, 6.4, 24), ("income" if left < 25 else "")


def alternatives(s, w, weak, danger, urgent, missing, fade):
    """Hurdle for buying an optional upgrade versus keeping one more refresh."""
    if danger or s["ante_num"] < 3:
        return 0.0
    if s["money"] < 21:
        return 0.0
    fee = s["round"].get("reroll_cost", 5)
    width = s.get("shop", {}).get("limit", 2)
    hit = forecast(s, w, weak)["find"]
    prob = 1 - (1 - hit) ** max(2, width)
    value = prob * (15.5 + 4.2 * missing + 3 * fade) - 0.39 * fee
    if urgent:
        value *= 0.7
    if "j_flash" in jnames(s):
        value += 1.35
    if s["money"] > 43:
        value *= 0.5
    return clip(value * w["reroll"], 1.35, 6.25)
