"""Estimate downstream performance from current visible inventory and shop state only."""

from math import log
from collections import Counter
from scoring import active
from engine import key, mod
import outlook


def ratio(x, y):
    return max(-2.3, min(2.0, log(max(1, x) / max(1, y))))


def encode(s, js, row, goal, blue_extra=0):
    good = [q for q in js if active(q)]
    a = s["ante_num"]
    cash = s["money"]
    keys = [key(j) for j in good]
    md = [mod(j) for j in good]
    vk = s.get("used_vouchers") or {}
    lvl = {n: v["level"] for n, v in s["hands"].items() if v["level"] > 1}
    count = Counter(mod(t).get("seal") for t in (s.get("composition") or ()))
    blue = count["BLUE"] + blue_extra
    b, _, x = outlook.factors(a, cash, keys, md, lvl, blue, vk, goal, row)
    # All available before a purchase. The unmodified terms reproduce the earlier reference.
    f = dict(x)
    future = (8 - a) / 7.0
    names = set(keys)
    anchor = s["blinds"]["small"]["score"]
    p = max(0.001, row["level"])
    def flag(text):
        return float(bool(names.intersection(text.split())))

    def alive(m):
        return min(1, max(0, m.get("perishable") or 99) / (2.5 + future * 4))

    def qty(group):
        return sum(alive(m) for k, m in zip(keys, md) if k in group)

    interest = min(20 if "v_money_tree" in vk else 10 if "v_seed_money" in vk else 5, max(0, cash) // 5)
    bs = s["blinds"]["big"]["status"] in ("DEFEATED", "SKIPPED")
    sw = s["blinds"]["small"]["status"] in ("DEFEATED", "SKIPPED")
    bc = s["blinds"]["boss"]["name"]
    freq = row.get("freq", {})
    levels = sorted(lvl.values(), reverse=True)
    xcount = qty(outlook.PRODUCT)
    grow = qty(outlook.GROW)
    revenue = qty(outlook.CASH)
    compound = qty({"j_constellation", "j_hologram", "j_caino", "j_yorick", "j_madness"})
    money = max(0, cash)
    f.update(
        vsSmall=ratio(row["proj"], anchor),
        vsBoss=ratio(row["proj"], s["blinds"]["boss"]["score"]),
        cheap=ratio(row["normal"], p),
        peak=ratio(row["peak"], p),
        lucky=ratio(row["best"], p),
        safe=ratio(row["floor"], goal / 4),
        adjust=min(2, row["level"] / max(1, goal / 4)),
        weak0=ratio(row["floor"], p) * future,
        highcard=ratio(row["high"], p),
        two_power=ratio(row["two"], p),
        straight_power=ratio(row["straight"], p),
        flush_power=ratio(row["flush"], p),
        concentrated=max(freq.values(), default=0),
        pair_frequency=freq.get("Pair", 0),
        tw_frequency=freq.get("Two Pair", 0),
        hi_frequency=freq.get("High Card", 0),
        diversity=min(2, len(lvl) / 4.0),
        second=((levels[1] - 1) / 8 if len(levels) > 1 else 0.0),
        two_level=(lvl.get("Two Pair", 1) - 1) / 6,
        straight_level=(lvl.get("Straight", 1) - 1) / 6,
        flush_level=(lvl.get("Flush", 1) - 1) / 6,
        blue1=min(1, blue),
        blue2=min(1, max(0, blue - 1)),
        blueX=min(1, blue) * min(1, xcount),
        red=min(3, count["RED"]) * 0.65,
        purple=min(3, count["PURPLE"]) * 0.65,
        gold=min(3, count["GOLD"]) * 0.65,
        cash_future=interest / 5 * future,
        cashB=(money >= 25) * future,
        reserve=log(1 + money) / 3.0,
        rich=min(1.8, max(0, money - 32) / 20),
        scarce=max(0, 12 - money) / 10.0,
        overdue=min(2, max(0, -cash) / 6.0),
        growingX=compound,
        growingFlat=grow,
        threat=bs,
        first=not sw,
        mid=sw and not bs,
        stagesmooth=sw * future,
        lateBoss=bs * float(a >= 6),
        xcount=xcount,
        development=compound * future,
        engine=flag("j_blueprint j_brainstorm") * min(1, xcount),
        inc1=revenue * future,
        inc2=revenue,
        foundation=grow * min(1, xcount),
        deadline=sum((q.get("perishable") or 10) <= 2 for q in md) * 0.65,
        perish=sum(max(0, 1 - alive(q)) for q in md),
        expiring=sum(1 - alive(m) for k, m in zip(keys, md) if k in outlook.PRODUCT),
        rentearly=sum(bool(q.get("rental")) for q in md) * future,
        etearly=sum(bool(q.get("eternal")) for q in md) * future,
        unchange=sum(bool(q.get("eternal")) and q.get("edition") != "NEGATIVE" for q in md) * 0.4,
        neg=sum(q.get("edition") == "NEGATIVE" for q in md) * 0.55,
        more_slots=s["jokers"].get("limit", 5) - 5,
        permanent=sum(q.get("rental", False) and q.get("eternal", False) for q in md),
        vulnerable=flag("j_photograph j_hanging_chad j_scary_face j_smiley j_sock_and_buskin")
        * (bc == "The Plant"),
        pressure_boss=bs
        and bc
        in (
            "The Wall",
            "The Plant",
            "Violet Vessel",
            "The Needle",
            "The Flint",
            "Crimson Heart",
            "The Eye",
        ),
        voucher_count=0.22 * len(vk),
        bigger=flag("j_juggler j_turtle_bean j_troubadour") + int("v_paint_brush" in vk),
        cheaproll=float("v_reroll_surplus" in vk or "v_reroll_glut" in vk or "j_chaos" in names),
        market_access=any(s in vk for s in ("v_overstock_norm", "v_clearance_sale", "v_reroll_surplus")),
        pairx=flag("j_card_sharp j_duo j_half j_blackboard") * min(2, (lvl.get("Pair", 1) - 1) / 4),
        basemult=flag("j_green_joker j_trousers j_red_card j_abstract j_ride_the_bus j_half j_supernova"),
        chad=flag("j_hanging_chad"),
        mix=flag("j_hanging_chad") * flag("j_triboulet j_arrowhead j_onyx_agate j_smiley"),
        moneyX=compound * interest / 5.0,
        shoprich=interest / 5.0 * min(1, xcount),
        fade2=sum(q.get("perishable") == 1 for q in md) * 0.8,
        removal=flag("j_madness") * sum(not q.get("eternal") for q in md) * 0.3,
        numcopies=flag("j_blueprint j_brainstorm") * future,
        shape=a >= 4 and a <= 6,
    )
    f["ante_boss/" + str(a)] = int(bs) * 0.55
    for k, m in zip(keys, md):
        f["joker/" + str(k)] = f.get("joker/" + str(k), 0) + 0.54 * alive(m)
    for k in vk:
        f["voucher/" + k] = 0.47
    f["boss/" + bc] = 0.45 if bs else 0.25
    return b, x, {k: float(min(3, max(-3, v))) for k, v in f.items() if v}


def probability(w, s, js, goal, row):
    """A blended log-odds forecast. The online component has no holdout updates."""
    from inventory_prior import WEIGHTS
    from math import exp

    b, x, z = encode(s, js, row, goal)
    inventory_logit = b + sum(WEIGHTS.get(k, 0.0) * v for k, v in z.items())
    net = w.get("_outlook")
    if net:
        regular_logit = b + sum(net.get(k, 0.0) * v for k, v in x.items())
        inventory_logit = 0.62 * inventory_logit + 0.38 * regular_logit
    return 1.0 / (1.0 + exp(-max(-12.0, min(12.0, inventory_logit))))


def enabled(w, s):
    return bool(
        w.get("_decisions")
        and "_cash_profile" in w
        and 3 <= s["ante_num"] <= 6
        and s.get("blinds", {}).get("small", {}).get("score")
        and s.get("blinds", {}).get("boss", {}).get("score")
    )


def improvement(w, prior, new, clear):
    # Treat close comparisons cautiously and discount them when the current
    # blind needs an immediate solution. Existing survival priorities still apply.
    if prior is None or new is None:
        return 0.0
    price = 86 * (new - prior) + 8.25 * log((0.025 + new) / (0.025 + prior))
    response = 1.0 if w.get("_inventory_profile", w.get("_approach", 0)) & 1 else 0.16
    alive = max(0.18, min(1.0, ((clear if clear is not None else 0.87) - 0.46) * 2.0))
    return w["value_buy"] * response * alive * max(-14.0, min(14.0, price))


def demand(w, s, prob, clear, fee, left):
    """Value of continued search when survival now hides weak future prospects."""
    if prob is None or not w.get("_inventory_profile", w.get("_approach", 0)) & 2 or fee <= 0 or left < 1:
        return 0.0
    from inventory_prior import STAGES

    risk = max(-0.55, min(1.0, (STAGES[s["ante_num"]] - prob) / (STAGES[s["ante_num"]] + 0.01)))
    access = max(0.0, min(1.0, (left - 5) / 14))
    stable = max(0.0, min(1.0, (clear - 0.55) / 0.35))
    return w["value_search"] * risk * stable * access * 3.8


def voucher(w, s, row, proxy, goal, item, clear):
    """Evaluate a visible voucher while holding the cash terms fixed.

    No unopened goods, rebuilt shop, hidden card or future boss is queried.
    """
    if not enabled(w, s):
        return 0.0
    vk = dict.fromkeys(s.get("used_vouchers") or {}, 1)
    if item in vk:
        return 0.0
    base = probability(w, s, row, goal, proxy)
    vk[item] = 1
    alt = probability(w, dict(s, used_vouchers=vk), row, goal, proxy)
    return max(-3.0, min(6.0, improvement(w, base, alt, clear)))
