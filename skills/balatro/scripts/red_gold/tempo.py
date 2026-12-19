"""Two independent choices made before the random run is opened.

An early income option prices future shop access. A second option tries to
assemble one source of upgrades plus a lasting multiplier before ante five.
Evaluate both on all outcomes, including the runs that miss every offer.
"""

import experiments
import supply
from engine import area, key, mod
from focus import blue_in_stock, planet
from policy import capacity, interest, price, rent, selling
from scoring import active, jnames

SOURCE = {"j_certificate", "j_burnt", "j_space"}
COMPOUND = {"j_hologram", "j_constellation", "j_yorick", "j_caino", "j_triboulet", "j_madness"}
MULT = COMPOUND | {"j_duo", "j_card_sharp", "j_blackboard", "j_seeing_double", "j_baseball", "j_cavendish"}
PAIR = {"j_photograph", "j_hanging_chad"}
INCOME = {
    "j_mail",
    "j_trading",
    "j_chaos",
    "j_golden",
    "j_cloud_9",
    "j_to_the_moon",
    "j_egg",
    "j_rocket",
    "j_business",
    "j_gift",
    "j_cartomancer",
    "j_riff_raff",
}
CATEGORY = ("earn_early", "link_upgrades")


def profile(keys, blue, vouchers):
    return (bool(blue or keys & SOURCE or "v_telescope" in vouchers), bool(keys & MULT or PAIR <= keys))


def initial():
    x = experiments.initial()
    for c in x["cells"].values():
        c.update(a4=0, source=0, product=0, both=0, liquid=0)
    return x


def record(s, index, result, trace):
    experiments.record(s, index, result, trace)
    q = next((p for p in trace if p["method"] == "next_round" and p["a"] == 4), None)
    if q:
        names = {k for k, m in zip(q["jokers"], q["jmods"]) if not m.get("perishable")}
        source, product = profile(names, q.get("blue_cards", 0), q.get("vouchers", []))
        item = s["cells"][str(index)]
        item["a4"] += 1
        item["source"] += int(source)
        item["product"] += int(product)
        item["both"] += int(source and product)
        item["liquid"] += int(q["money"] >= 25)


def report(x):
    info = dict(zip(CATEGORY, experiments.results(x).values()))
    for j, key_ in enumerate(CATEGORY):
        for active_, arm in enumerate(("control", "trial")):
            cells = [cell for k, cell in x["cells"].items() if int(k) >> j & 1 == active_]
            info[key_][arm].update(
                {k: sum(c[k] for c in cells) for k in ("a4", "source", "product", "both", "liquid")}
            )
    return info


def revenue(s, c, weak, sale):
    # Secure the current blind first. Avoid converting a locked capacity,
    # needed scoring slot or a permanent rental into speculative income.
    n = key(c)
    if n not in INCOME or sale is not None or capacity(s) < 1 or weak < 1.01:
        return 0.0
    v = supply.income(s, c, weak)
    if not v:
        return 0.0
    if n == "j_egg" and s["money"] > 21 and "j_swashbuckler" not in jnames(s):
        return 0.0
    if n == "j_gift" and "j_swashbuckler" not in jnames(s) and len(jnames(s)) < 3:
        return 0.0
    return max(v, 17.0 if n in {"j_golden", "j_chaos", "j_cartomancer", "j_mail", "j_cloud_9"} else 13.0)


def discount(s, c, weak, clear):
    n = key(c)
    if (
        n not in ("v_clearance_sale", "v_overstock_norm", "v_reroll_surplus")
        or s["ante_num"] > 4
        or price(c) <= 0
    ):
        return 0.0
    left = s["money"] - price(c)
    if weak < 1.16 or (clear is not None and clear < 0.935) or left < 13:
        return 0.0
    if n == "v_clearance_sale":
        if left < 18 and (weak < 1.48 or s["ante_num"] > 3):
            return 0.0
        return 24
    if left < 21 or s["ante_num"] >= 4 and left < 25:
        return 0.0
    return 17.0 if n == "v_overstock_norm" else 15.0


def priority(s, c, weak, gain, sale, pack=False):
    if s["ante_num"] > 5 or weak < 0.86 or gain < -0.16 or mod(c).get("perishable"):
        return 0.0
    row = area(s, "jokers")
    keys = {key(j) for j in row if active(j) and not mod(j).get("perishable")}
    source, mult = profile(keys, blue_in_stock(s), s.get("used_vouchers") or {})
    n = key(c)
    if "j_madness" in keys or n in keys or n == "j_burnt" and "j_burglar" in keys:
        return 0.0
    if n == "j_seeing_double" and "j_smeared" in keys and gain < 0.04:
        return 0.0
    if n in PAIR and not (keys & PAIR):
        return 0.0
    if n not in SOURCE | MULT | PAIR or n == "j_madness" or n == "j_baseball" and gain < 0.10:
        return 0.0
    if sale is not None:
        old = row[sale]
        if key(old) in SOURCE | MULT | PAIR and active(old) and not mod(old).get("perishable"):
            return 0.0
        if weak < 1.22 and gain < -0.035:
            return 0.0
    if rent(c):
        if mod(c).get("eternal") or any(rent(j) for i, j in enumerate(row) if i != sale):
            return 0.0
        # Pay for one rental only when the visible income can cover it or
        # there are funds above the banked interest threshold.
        if n not in {"j_certificate", "j_hologram", "j_constellation", "j_burnt"} | PAIR:
            return 0.0
        spare = s["money"] + (selling(row[sale]) if sale is not None else 0) - (0 if pack else price(c))
        funded = bool(keys & {"j_golden", "j_cloud_9", "j_mail", "j_to_the_moon", "j_rocket"})
        if spare < 20 or (not funded and spare < 29) or weak < 1.12 or gain < -0.045:
            return 0.0
    if n in SOURCE:
        if s["ante_num"] > 4 and n != "j_certificate" and weak < 1.2:
            return 0.0
        if source and n != "j_certificate":
            return 0.0
        if n == "j_space" and weak < 1.35:
            return 0.0
        return (15 if n == "j_certificate" else 10 if n == "j_burnt" else 6) + int(mult) * 5.0
    if n in PAIR:
        return 13.0
    if mult and n not in COMPOUND:
        return 0.0
    return (13 if n in COMPOUND else 9) + int(source) * 5.0


def offer(s, c, weak, urgent, clear, reason, v):
    if s["ante_num"] > 5 or urgent or weak < 0.94 or clear is not None and clear < 0.84:
        return v, reason
    n = key(c)
    keys = {key(j) for j in area(s, "jokers") if active(j) and not mod(j).get("perishable")}
    source, mult = profile(keys, blue_in_stock(s), s.get("used_vouchers") or {})
    a = s["ante_num"]
    left = s["money"] - price(c)
    if left < 0 or "j_madness" in keys:
        return v, reason
    loss = max(0, interest(s, s["money"]) - interest(s, left))
    inc = 0.0
    if not source and a <= 4:
        if n == "v_telescope" and left >= 14 and weak >= 1.1:
            inc = 12
        elif n.startswith(("p_standard", "p_spectral")) and left >= 17 and weak >= 1.09:
            if left >= 21 or mult or "mega" in n or "jumbo" in n:
                inc = 5
    if n == planet(s) and a >= 2 and left >= 14 and (mult or n == "c_mercury"):
        inc = 6
    if (
        n.startswith("p_celestial")
        and ("j_constellation" in keys or "v_telescope" in (s.get("used_vouchers") or {}))
        and left >= 14
    ):
        inc = 7
    if not mult and n.startswith("p_buffoon") and a >= 3 and left >= 22 and weak >= 1.05:
        inc = 3.5 + 2 * source
    if inc:
        return v + inc - loss * 0.5, reason or "core"
    return v, reason
