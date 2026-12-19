"""Estimate spendable income on a clear from public shop information.

The label only uses a confirmed payout. Skips, cash consumables, sales and
unsettled transactions are omitted. The predictor never reads the next shop.
"""

from collections import Counter
from math import log, log1p
from engine import area, key, mod
from policy import interest, rent, target_score
from scoring import active


def bound(x, lo=0.0, hi=1.0):
    return min(hi, max(lo, x))


def stage(s):
    b = s["blinds"]
    return (
        "boss"
        if b["big"]["status"] in ("DEFEATED", "SKIPPED")
        else "big" if b["small"]["status"] in ("DEFEATED", "SKIPPED") else "small"
    )


def reward(p):
    return {"small": 0, "big": 4, "boss": 5}[p]


def features(s, js, board):
    """No item prices or future actions are needed to predict a settled round."""
    target = target_score(s)
    a = s["ante_num"]
    stage0 = stage(s)
    ratio = bound(log(max(1.0, board["proj"]) / max(1.0, target)), -2.0, 2.3)
    b = s["blinds"]["boss"]["name"]
    active_row = [c for c in js if active(c)]
    count = Counter(key(j) for j in active_row)
    p = Counter()
    p.update(
        bias=1.0,
        early=(5 - a) / 4,
        sufficient=bound(ratio),
        solid=bound(ratio - 0.65),
        wind=bound(ratio - 1.5),
        weak=bound(-ratio),
        tier=bound((a - 2.0) / 3.0),
    )
    p["blind/" + stage0] = 1.0
    if stage0 == "boss":
        p["boss/" + b] = 1.0
    p["a/" + str(a) + stage0] = 1.0
    for kind in ("pair", "two", "high", "normal", "floor", "peak", "robust", "straight", "flush"):
        val = float(board.get(kind, 0) or 0.0)
        p["hand/" + kind] = bound(log1p(val / max(1.0, target)), 0, 2.3)
    cs = s.get("composition", []) or []
    n = max(1, len(cs))
    for sel in ("GOLD", "LUCKY", "STEEL"):
        p["boost/" + sel] = min(2, sum(mod(c).get("enhancement") == sel for c in cs) * 26.0 / n)
    for sel in ("GOLD", "BLUE", "PURPLE"):
        p["seal/" + sel] = min(2, sum(mod(c).get("seal") == sel for c in cs) * 26.0 / n)
    for name in (
        "v_grabber",
        "v_nacho_tong",
        "v_wasteful",
        "v_recyclomancy",
        "v_paint_brush",
        "v_palette",
    ):
        if name in (s.get("used_vouchers") or {}):
            p[name] = 1.0
    for name, num in count.items():
        p[name] = min(2, num)
    p["cash"] = bound(s["money"] / 25.0)
    p["missing"] = bound((10.0 - s["money"]) / 10.0)
    p["jokers"] = len(active_row) / 5.0
    p["rented"] = sum(rent(j) > 0 for j in active_row)
    p["low_rent"] = p["rented"] * p["missing"]
    p["boosts"] = sum(mod(j).get("edition") in ("HOLO", "FOIL", "POLYCHROME") for j in active_row)
    p["moon"] = count["j_to_the_moon"] * interest(s, s["money"]) / 5.0
    p["rocket"] = count["j_rocket"] * (a - 1) / 3.0
    p["goldincome"] = count["j_ticket"] * p["boost/GOLD"]
    p["clouds"] = count["j_cloud_9"] * sum(key(c).endswith("_9") for c in cs) / 4.0
    if count["j_business"] and count["j_pareidolia"]:
        p["biz"] = 1.0
    if count["j_trading"] and count["j_burnt"]:
        p["tradeburn"] = 1.0
    if count["j_delayed_grat"] and count["j_green_joker"]:
        p["free_money"] = 1.0
    if count["j_mail"] and count["j_green_joker"]:
        p["mailgreen"] = 1.0
    return {k: v for k, v in p.items() if v}


def records(t):
    """Net of the blind reward, starting interest and rental. Includes saved hands."""
    bonus = set()
    prev = None
    for q in t:
        k = q["method"]
        if q["a"] > 5 and not (k == "cash_out" and prev):
            return
        if k == "skip" and q.get("tag") == "Investment Tag":
            bonus.add(q["a"])
        if k == "next_round":
            prev = q if q.get("visible_shop") and q.get("estimated") else None
            continue
        if not prev:
            continue
        if (
            k in ("skip", "sell", "reroll", "buy", "pack")
            or k == "use"
            and q.get("item") in ("c_hermit", "c_temperance", "c_fool", "c_wraith")
        ):
            prev = None
            continue
        if k != "cash_out":
            continue
        z = prev
        prev = None
        if q["r"] != z["r"] + 1 or q.get("received") is None or q["received"] != q.get("display"):
            continue
        s = z["visible_shop"]["state"]
        place = stage(s)
        if place == "boss" and z["a"] in bonus:
            continue
        js = area(s, "jokers")
        base = reward(place) + interest(s, z["money"]) - sum(rent(c) for c in js)
        actual = q["money"] + q["received"] - z["money"]
        y = actual - base
        if not -5 <= y <= 34:
            continue
        yield z["a"], place, features(s, js, z["estimated"]), min(y, 16), y


def initial():
    return dict(
        games=0,
        settled=0,
        mse=0.0,
        fixed=0.0,
        updated=0.0,
        numerator=0.0,
        denominator=0.0,
        reference=0.0,
        totals=0.0,
        adjusted=0,
        recovered=0,
        repriced=0,
        profiles={},
        w={},
    )


def blend(m):
    """Regularized error-minimizing mix learned on past, pre-update predictions."""
    return bound(m["numerator"] / (25.0 + m["denominator"]))


def model(m):
    alpha = blend(m)
    return {k: round(v * alpha, 7) for k, v in m["w"].items() if abs(v * alpha) > 1e-7}


def estimate(coeff, x):
    from pay_prior import THETA

    return bound(sum((THETA.get(k, 0.0) + coeff.get(k, 0.0)) * v for k, v in x.items()), -3.0, 16.0)


def learn(m, trace):
    from pay_prior import REFERENCE

    # Update the correction once per settled game. All predictions in a game
    # therefore use the same coefficients; evaluation games never get here.
    gradient = Counter()
    count = 0
    current = model(m)
    for a, where, x, y, raw in records(trace):
        p = estimate(m["w"], x)
        p0 = estimate({}, x)
        m["mse"] += (estimate(current, x) - y) ** 2
        m["updated"] += (p - y) ** 2
        m["numerator"] += (y - p0) * (p - p0)
        m["denominator"] += (p - p0) ** 2
        m["fixed"] += (p0 - y) ** 2
        m["reference"] += (REFERENCE.get(str(a) + where, 2.65) - y) ** 2
        m["totals"] += y
        count += 1
        error = bound(y - p, -5.0, 5.0)
        scale = 0.17 / (7 + sum(v * v for v in x.values()))
        for k, v in x.items():
            gradient[k] += scale * v * error
    m["games"] += 1
    m["settled"] += count
    if count:
        for k, delta in gradient.items():
            m["w"][k] = bound(m["w"].get(k, 0.0) * 0.997 + delta / (1 + 0.12 * count), -1.6, 1.6)
    for q in trace:
        inv = q.get("income_quotes")
        if not inv:
            continue
        m["adjusted"] += 1
        m["recovered"] += sum(x["added"] for x in inv)
        m["repriced"] += sum(abs(x["change"]) >= 1 for x in inv)
        kind = q["method"]
        m["profiles"][kind] = m["profiles"].get(kind, 0) + 1


def active_pricing(actor, s):
    return bool(
        actor.adaptive
        and actor.w.get("_yield_trial")
        and "payout" in actor.w.get("_decisions", {})
        and 1 <= s["ante_num"] <= 4
        and s.get("state") == "SHOP"
        and s.get("hands")
        and s.get("blinds", {}).get("small", {}).get("score")
        and not any(key(j) == "HIDDEN" for j in area(s, "jokers"))
    )


def cash_total(s, amount, net):
    """Project a three-payout comparison, without inventing future purchases."""
    order = ("small", "big", "boss")
    start = order.index(stage(s))
    money = float(amount)
    path = []
    for i in range(3):
        # Forecasts are conditional on surviving each round.
        rank = order[(start + i) % 3]
        money += reward(rank) + interest(s, money) + net
        path.append(money)
    return path


def situation(actor, s, js):
    from market_value import value

    board = actor.panel.sample(s, js)
    p = actor.panel.pass_chance(s, js, board)
    if actor.w.get("_shop"):
        from expert import forecast

        medium = forecast(actor.w["_shop"], s, js, board)
    else:
        medium = None
    pred = value(s, js, board)
    income = estimate(actor.w["_decisions"]["payout"], features(s, js, board))
    net = income - sum(rent(j) for j in js)
    safety = p if p is not None else pred[0]
    return dict(
        cash=s["money"],
        safety=safety,
        medium=medium if medium is not None else pred[1],
        eventual=pred[2],
        projection=board["proj"],
        income=net,
        balances=cash_total(s, s["money"], net),
    )


def adjust(actor, s, base, c, sale, prior, new=False):
    """Reprice the current purchase by both the posted blind and future cash."""
    from outlook import GROW, PRODUCT
    from market import PILLARS, FUND
    from policy import selling, price, edition

    js = area(s, "jokers")
    fee = price(c)
    credit = selling(js[sale]) if sale is not None else 0
    left = s["money"] - fee + credit
    if (left < 0 and fee > 0) or (fee <= 0 and not rent(c) and sale is None):
        return
    row = [j for k, j in enumerate(js) if k != sale] + [c]
    limit = (
        s["jokers"]["limit"]
        + int(edition(c) == "NEGATIVE")
        - int(sale is not None and edition(js[sale]) == "NEGATIVE")
    )
    if len(row) > limit:
        return
    updated = dict(s, money=left, jokers=dict(s["jokers"], cards=row, limit=limit))
    after = situation(actor, updated, row)
    # Bias-cancel by comparing the current row and the alternative on the
    # same schedule. Project only exposure to income and interest. No
    # information from a future shelf or unplayed hand is used.
    recovery = sum(
        (q - p) * u for p, q, u in zip(base["balances"], after["balances"], (0.21, 0.34, 0.45))
    )
    expense = fee - credit
    extra = after["income"] - base["income"]
    lift = after["safety"] - base["safety"]
    short = after["medium"] - base["medium"]
    finish = after["eventual"] - base["eventual"]
    strength = bound(log(max(1, after["projection"]) / max(1, base["projection"])), -1.0, 1.6)
    p = base["safety"]
    med = base["medium"]
    value = base["eventual"]
    local = actor.w
    stable = bound((p - 0.84) / 0.14) * bound((med - 0.38) / 0.48)
    insufficient = bound((25 - left) / 13.0, 0.0, 1.0)
    a = s["ante_num"]
    if new:
        if sale is not None or mod(c).get("eternal") or rent(c) or key(c) not in FUND or fee < 1:
            return
        if after["safety"] < 0.88 or lift < -0.04 or extra < 0.95 or recovery < -1.25 or strength < -0.1:
            return
    if actor.keep_fee and left < 10:
        return
    sensitive = key(c) in GROW | PRODUCT | PILLARS or (key(c) in FUND and not mod(c).get("perishable"))
    compounding = bound((med - 0.36) / 0.61) * bound((p - 0.82) / 0.16)
    # Richer shops are cheap opportunities to reinvest; pressure falls with
    # higher remaining balances and rises for weak or short-lived assets.
    payoff = bound(recovery + max(0.0, expense), -9.0, 9.0)
    persistent = not mod(c).get("perishable")
    loss = bound(-recovery, 0.0, 12.0)
    component = local.get("payback", 1.0) * bound(payoff, 0.0, 9.0) * (1.2 + 0.45 * insufficient)
    component *= bound((after["safety"] - 0.72) / 0.22)
    risk = (
        local.get("runway", 1.0)
        * compounding
        * (0.12 + 0.88 * insufficient)
        * (1.00 if a <= 2 else 0.8 if a == 3 else 0.4)
    )
    risk *= 0.18 if sensitive and persistent else 1.0
    if key(c) in ("j_mr_bones", "j_luchador", "j_chicot"):
        risk *= 0.22
    # An essential first source of score still counts. Diminishing returns
    # matter when passing this round already looks easy.
    saved = bound(4.0 * max(0, lift) + 1.7 * max(0, short) + 0.38 * max(0, strength), 0.0, 0.92)
    pressure = local.get("cash_quality", 1.0) * bound(125 * finish + 15 * short + 9 * lift, -5, 8)
    extra_cost = risk * (1 - saved) * max(0.0, 1.38 * loss + max(0.0, prior - 8) * 0.92)
    # A long-term score engine or sale value can still pay off after the
    # short projection horizon. Discount negative short-term signals for it.
    if pressure < 0 and sensitive and persistent and not rent(c):
        pressure *= 0.25
    benefit = component - extra_cost + pressure * (0.18 + 0.82 * stable)
    # Avoid creating a bonus for replacing a needed scoring card to make cash.
    if lift < -0.04 or short < -0.12:
        benefit = min(0.0, benefit)
    benefit = bound(benefit, -46.0, 18.0)
    score = prior + benefit
    if new:
        score += 3.5
    if new and score <= 0:
        return
    return dict(
        item=key(c),
        sale=sale,
        fee=fee,
        after=left,
        quoted=round(prior, 4),
        added=bool(new),
        gain=round(extra, 4),
        after_three=round(after["balances"][-1] - base["balances"][-1], 4),
        repayment=round(recovery, 4),
        safety=round(p, 5),
        medium=round(med, 5),
        now=round(lift, 5),
        near=round(short, 5),
        later=round(finish, 6),
        before_odds=round(value, 6),
        income=round(base["income"], 4),
        alternative=round(after["income"], 4),
        saved=round(saved, 4),
        cost=round(extra_cost, 4),
        change=round(score - prior, 4),
        score=round(score, 4),
    )


def price_options(actor, s, opts, weak):
    """Keep identical actions in the control arm. Do not sell in anticipation."""
    from policy import price, capacity, s_type, edition, interest

    s.pop("_income_quotes", None)
    if not active_pricing(actor, s):
        return
    goods = area(s, "shop")
    if not any(s_type(c) == "JOKER" for c in goods):
        return
    js = area(s, "jokers")
    base = situation(actor, s, js)
    quotes = []
    ids = set()

    def emit(i, obj):
        quotes.append(dict(obj, index=i))
        ids.add(i)

    out = []
    for opt in opts:
        old, params, sale, bid = opt
        idx = params.get("card")
        if idx is None or s_type(goods[idx]) != "JOKER":
            out.append(opt)
            continue
        ids.add(idx)
        row = adjust(actor, s, base, goods[idx], sale, old)
        if not row:
            out.append(opt)
            continue
        emit(idx, row)
        # Competing offers remain comparable even at negative scores. The
        # existing policy may leave, consider a reroll, or explore a purchase.
        out.append((row["score"], params, sale, dict(bid, utility=row["score"], payout=row)))
    if actor.purchases < 16:
        for idx, c in enumerate(goods):
            if idx in ids or s_type(c) != "JOKER" or key(c) in actor.sold or key(c) in actor.invalid:
                continue
            if capacity(s) <= 0 and edition(c) != "NEGATIVE":
                continue
            if not actor.admissible(s, c) or price(c) > s["money"]:
                continue
            if mod(c).get("eternal") or rent(c):
                continue
            item = adjust(actor, s, base, c, None, 0.0, True)
            if not item:
                continue
            emit(idx, item)
            bid = dict(
                item=key(c),
                before=s["money"],
                after=item["after"],
                reason="income",
                interest_change=interest(s, item["after"]) - interest(s, s["money"]),
                power=round(weak, 2),
                p_clear=item["safety"],
                utility=item["score"],
                cost=price(c),
                value_change=0.0,
                payout=item,
            )
            out.append((item["score"], {"card": idx}, None, bid))
    opts[:] = out
    if quotes:
        s["_income_quotes"] = quotes
