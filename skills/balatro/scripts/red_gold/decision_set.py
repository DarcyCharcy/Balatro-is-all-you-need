"""Rank concrete shop actions, including alternative Joker purchases and exchanges.

All alternatives use the same visible position. A refresh is valued on prior paid
attempts without inspecting the replacement shelf. The logged score gradient
uses the actual sampling distribution. It is applied only after settlement.
"""

from collections import Counter, defaultdict
from math import exp, log, sqrt, asinh
from engine import key, area, mod
from policy import capacity, edition, interest, price, rent, selling, s_type, usable
from outlook import PRODUCT, GROW
from market import FUND, PILLARS
from market_value import value
from valuation import rel


def cap(x, lo=0.0, hi=1.0):
    return min(hi, max(lo, x))


def initial():
    return dict(
        games=0,
        selected=0,
        sets=0,
        multiple=0,
        expanded=0,
        swaps=0,
        redirected=0,
        extra=0,
        considered=0,
        learned=0,
        crucial=0,
        overturned=0,
        w={},
        acc={},
        moments={},
        rewards=0.0,
        planned={},
        executed=0,
        diagnostics={"n": 0, "brier": [0.0, 0.0, 0.0], "mean": [0.0, 0.0, 0.0], "observed": [0, 0, 0]},
    )


def model(m):
    return {k: round(v, 7) for k, v in m["w"].items()}


def report(m):
    return {k: v for k, v in m.items() if k not in ("moments", "acc")}


def enabled(actor, s):
    w = actor.w
    return bool(
        actor.adaptive
        and w.get("_market_trial")
        and 2 <= s["ante_num"] <= 7
        and "offers" in w.get("_decisions", {})
        and s.get("state") == "SHOP"
        and not any(key(c) == "HIDDEN" for c in area(s, "jokers"))
        and s.get("blinds", {}).get("small", {}).get("score")
        and s.get("hands")
    )


def horizons(pred):
    """A smoothed log-probability gain balances absolute and relative opportunity."""
    good, advance, win = pred
    return 0.85 * log(0.18 + good) + 0.65 * log(0.12 + advance) + 0.70 * log(0.035 + win) + 0.66 * win


def feature_group(c):
    k = key(c)
    return dict(
        power=k in PRODUCT,
        growth=k in GROW,
        funding=k in FUND,
        pillar=k in PILLARS,
        upgrade=k in {"j_burnt", "j_space", "j_certificate"},
        cashplay=k in {"j_bootstraps", "j_bull"},
        temporary=bool(mod(c).get("perishable")),
        permanent=bool(mod(c).get("eternal")),
        rental=bool(rent(c)),
        negative=edition(c) == "NEGATIVE",
        special=edition(c) in ("FOIL", "HOLO", "POLYCHROME"),
    )


def evaluate(actor, s, js, idx, c, sale, origin, base_pred, before, context):
    """Offer scoring. All changes are hypothetical, including the sell price."""
    a = s["ante_num"]
    remove = js[sale] if sale is not None else None
    fee = price(c)
    credit = selling(remove) if remove else 0
    money = s["money"]
    left = money + credit - fee
    row = [q for k, q in enumerate(js) if k != sale] + [c]
    limit = (
        s["jokers"]["limit"]
        + int(edition(c) == "NEGATIVE")
        - int(bool(remove and edition(remove) == "NEGATIVE"))
    )
    if len(row) > limit or (left < 0 and fee > 0):
        return
    if actor.keep_fee and left < 10 and key(c) not in ("j_luchador", "j_chicot"):
        return
    projected = dict(s, money=left, jokers=dict(s["jokers"], cards=row, limit=limit))
    forecast = actor.panel.sample(projected, row)
    after = value(projected, row, forecast)
    now = rel(actor.panel.upcoming(projected, row, forecast), before, 1.55)
    raw = actor.panel.observed_options.get((id(c), sale))
    inc = horizons(after) - horizons(base_pred)
    new = origin is None
    # A prior is valuable around familiar trades, but prices in old units cannot
    # impose a fixed lower bound on how much the new policy can change a choice.
    if origin is not None:
        old, params, _, meta = origin
        prior = old
        prior_bid = meta.copy()
    else:
        added_rent = rent(c) - (rent(remove) if remove else 0)
        lost = max(0, interest(s, money) - interest(s, left))
        temp = cap((25 - left) / 18)
        price_util = (0.62 + 0.4 * temp) * (fee - credit + 1.4 * lost + 1.3 * added_rent)
        gain = raw[0] if raw else 22 * now
        prior = gain - price_util - max(0, added_rent) * 1.8
        prior_bid = dict(
            item=key(c),
            before=money,
            after=left,
            interest_change=-lost,
            reason="alternative Joker",
            power=round(context["weakness"], 3),
            p_clear=round(context["p"], 5),
            cost=round(price_util, 4),
            utility=round(prior, 4),
            value_change=round(inc, 4),
        )
        params = {"card": idx}
    flags = feature_group(c)
    x = {
        "candidate": 1.0,
        "shelf/" + key(c): 0.60,
        "swap": float(bool(remove)),
        "alternative": float(new),
        "price": min(1.6, max(0, fee - credit) / 8),
        "loss": cap((25 - left) / 13),
        "cross25": float(left < 25 <= money),
        "buffer": cap((left - 25) / 20),
        "now": cap(now, -1.0, 1.0),
        "late": cap(inc, -1.0, 1.0),
        "prior": cap(prior / 20, -1.0, 1.0),
        "nextprob": cap(3 * (after[0] - base_pred[0]), -1.0, 1.0),
        "gain2": cap(3 * (after[1] - base_pred[1]), -1.0, 1.0),
        "gainwin": cap(4 * (after[2] - base_pred[2]), -1.0, 1.0),
        "early": (8 - a) / 6,
        "under": 1.0 - context["p"],
        "expiring": float(bool(remove and (mod(remove).get("perishable") or 10) <= 2)),
        "back": float(inc > 0 and now < 0),
        "defer": float(inc < 0 and now > 0),
        "income_low": float(flags["funding"]) * cap((25 - money) / 16),
        "rent_low": float(flags["rental"]) * cap((25 - left) / 16),
        "rent_lock": float(flags["rental"] and flags["permanent"]),
    }
    x.update({name: float(b) for name, b in flags.items()})
    if remove:
        x["sold/" + key(remove)] = 0.48
        x.update({"sold/" + name: float(b) for name, b in feature_group(remove).items()})
    # Keep severely underpowered alternatives visible but unappealing. No
    # combination of learned features is projected back to the former narrow cap.
    looming = cap((0.95 - context["p"]) / 0.35)
    score = 1.26 * asinh(prior / 7.0) + 2.15 * cap(inc, -1.8, 1.8) + 1.55 * min(0.65, now) * looming
    if new:
        score -= 0.75 + 0.45 * int(bool(remove))
    score -= max(0, base_pred[0] - after[0] - 0.07) * 4
    score -= 0.75 * flags["rental"] * flags["permanent"] * (1 + int(a <= 4))
    if key(c) == "j_madness" and len(row) > 1 and any(usable(q) for q in row[:-1]):
        score -= 2.3
    if key(c) == "j_ceremonial":
        score -= 2.8
    if remove and key(remove) in ("j_mr_bones", "j_luchador") and a >= 6:
        score -= 1.7
    return dict(
        action="buy",
        code="j" + str(idx) + "/" + str(sale),
        value=score,
        features=x,
        option=(prior, params, sale, prior_bid),
        prediction=after,
        extra=new,
        slot=idx,
    )


def groupkey(opt):
    return tuple(sorted(opt[1].items())), opt[2]


def add_jokers(actor, s, known, pred, initial, context):
    js = area(s, "jokers")
    for i, c in enumerate(area(s, "shop")):
        if s_type(c) != "JOKER" or key(c) in actor.invalid or key(c) in actor.sold or key(c) == "HIDDEN":
            continue
        free = capacity(s) > 0 or edition(c) == "NEGATIVE"
        if free and (price(c) <= s["money"] or price(c) == 0):
            sales = [None]
            # An available slot makes gratuitous sales undesirable. Include a
            # real burden the player might want to retire, plus existing offers.
            sales += [j for j, t in enumerate(js) if rent(t) or ((("card", i),), j) in known]
        else:
            sales = list(range(len(js)))
        for j in sales:
            if j is not None:
                drop = js[j]
                if (
                    not usable(drop)
                    or "sell" + key(drop) in actor.invalid
                    or edition(drop) == "NEGATIVE"
                    or key(drop) == "HIDDEN"
                ):
                    continue
                if not free and capacity(s) < 0:
                    continue
            origin = known.get(((("card", i),), j))
            q = evaluate(actor, s, js, i, c, j, origin, pred, initial, context)
            if q:
                yield q


def other_option(opt, front, ev, a):
    old, params, sale, q = opt
    item = q["item"]
    family = next(iter(params))
    benefit = ev["value"]["buy"] if front is opt else old
    kind = item[2:].split("_")[0] if item.startswith("p_") else item[:2]
    u = 1.45 * asinh(benefit / 6.7)
    x = {
        "other": 1.0,
        "offer/" + kind: 1.0,
        "action/" + family: 0.7,
        "strong": cap(benefit / 20),
        "spare": cap((q["after"] - 25) / 20),
        "gain/" + item: 0.32,
        "low": cap((25 - q["after"]) / 25),
        "paid": cap((q["before"] - q["after"]) / 10),
        "early": (8 - a) / 6,
    }
    if item.startswith("p_standard"):
        x["standard_cash"] = x["low"]
    return dict(
        action="buy", code=family + str(params[family]), value=u, features=x, option=opt, extra=False
    )


def choose(actor, s, opts, action, weak):
    """Retain every lawful competing offer once and score contextual trade-offs."""
    dec = actor.adaptive
    ev = dec.last
    if not ev or ev.get("choice") != "shop" or not enabled(actor, s):
        return action
    js = area(s, "jokers")
    est = actor.panel.sample(s, js)
    now = actor.panel.upcoming(s, js, est)
    pred = value(s, js, est)
    a = s["ante_num"]
    balance = s["money"]
    p = ev["p"]
    source = {"p": p, "weakness": weak}
    front = max(opts, key=lambda z: z[0]) if opts else None
    known = {groupkey(z): z for z in opts}
    candidates = [dict(action="next_round", code="leave", value=0.0, features={}, extra=False)]
    if "reroll" in ev["pi"]:
        rc = ev["fee"]
        f = ev["features"]
        score = 1.18 * asinh(ev["value"]["reroll"] / 3.45)
        if rc == 0:
            score = max(1.75, score)
        extra = {
            "seek": 1.0,
            "cost": cap(rc / 9.0),
            "access": cap((balance - rc - 5) / 18),
            "remaining": cap((25 - balance + rc) / 12),
            "poor": cap((16 - balance + rc) / 9),
            "fee_free": float(rc == 0),
            "refreshable": float(balance - rc >= 25),
            "decline": 1.0 - p,
            "rich": cap((balance - 30) / 23),
            "unprepared": 1.0 - pred[1],
            "early": (8 - a) / 6,
            "beforeboss": float(s["blinds"]["big"]["status"] in ("SKIPPED", "DEFEATED")),
        }
        for k in (
            "weak",
            "hit",
            "impact",
            "mult",
            "fade",
            "slot",
            "again",
            "gap",
            "power",
            "rent",
            "boss",
            "growth",
        ):
            extra["seek/" + k] = f.get(k, 0)
        candidates.append(dict(action="reroll", code="roll", value=score, features=extra, extra=False))
    # Include all pre-existing choices and all legal alternative Joker trades.
    jokers = list(add_jokers(actor, s, known, pred, now, source))
    ready = {groupkey(z["option"]) for z in jokers}
    candidates += jokers
    for signature, opt in known.items():
        if signature not in ready:
            candidates.append(other_option(opt, front, ev, a))
    if len(candidates) < 2:
        return action
    weights = actor.w["_decisions"]["offers"]
    # Normalize by alternative sale count so a mediocre shop card with five
    # ways to pay does not get five times as much probability by default.
    sizes = Counter(z["slot"] for z in candidates if "slot" in z)
    temperature = 0.50 if p > 0.64 else 0.37
    for z in candidates:
        x = z["features"]
        family = z["action"]
        if family == "buy":
            x["buy"] = 1.0
            x["buy/poor"] = cap((25 - balance) / 16)
            x["buy/danger"] = 1.0 - p
            x["buy/late"] = float(a >= 5)
        z["features"] = {k: round(xi, 6) for k, xi in x.items() if xi}
        update = sum(weights.get(k, 0) * v for k, v in z["features"].items())
        z["score0"] = z["value"] / temperature - 0.6 * log(max(1, sizes.get(z.get("slot"), 1)))
        z["score"] = z["score0"] + update
    leader = max(candidates, key=lambda q: q["score"])
    reference = max(candidates, key=lambda q: q["score0"])
    # Keep the most likely action deterministic in evaluation. During training
    # attach a gradient of the actual conditional choice probability.
    rate = [exp(max(-80.0, z["score"] - leader["score"])) for z in candidates]
    total = sum(rate)
    soft = [r / total for r in rate]
    # One exploratory draw per several choices, and fewer in danger. The
    # learned ranking applies even on the greedy component of the mixture.
    epsilon = (0.11 + 0.12 * cap((p - 0.5) / 0.45)) if dec.explore else 0.0
    probs = [epsilon * pi + (1.0 - epsilon) * (z is leader) for z, pi in zip(candidates, soft)]
    choice = dec.rng.choices(candidates, weights=probs, k=1)[0] if dec.explore else leader
    selected_idx = next(i for i, c in enumerate(candidates) if c is choice)
    # Between changes of leader, d log p(a) = eps * soft(a) / p(a) * d log soft(a).
    correction = epsilon * soft[selected_idx] / probs[selected_idx]
    grad = defaultdict(float)
    pi = Counter()
    summaries = []
    for z, pz, soft_p in zip(candidates, probs, soft):
        pi[z["action"]] += pz
        if dec.explore:
            for k, x in z["features"].items():
                grad[k] += correction * x * (int(z is choice) - soft_p)
        opt = z.get("option")
        summaries.append(
            [
                z["code"],
                z["action"],
                opt[3]["item"] if opt else None,
                opt[2] if opt else None,
                round(z["score"], 5),
                round(pz, 9),
                int(z["extra"]),
            ]
        )
    old = max(ev["pi"], key=ev["pi"].get)

    def differs(z):
        if old != z["action"]:
            return True
        return old == "buy" and (not front or groupkey(z["option"]) != groupkey(front))

    selected = choice["action"]
    opt = choice.get("option")
    # The engine carries out a sell first when the purchase needs a slot. Its
    # existing swap routine verifies that the same public item is still there.
    if opt is not None:
        opts[:] = [opt]
    compare = dict(
        n=len(candidates),
        epsilon=round(epsilon, 6),
        raw=len(known),
        extra=sum(z["extra"] for z in candidates),
        buy_count=sum(z["action"] == "buy" for z in candidates),
        code=choice["code"],
        leader=leader["code"],
        base=reference["code"],
        old=old,
        changed=bool(differs(leader)),
        different=bool(differs(choice)),
        alternative=choice["extra"],
        sale=opt[2] if opt else None,
        old_item=front[3]["item"] if front else None,
        picked=opt[3]["item"] if opt else None,
        pred=[round(p0, 7) for p0 in pred],
        projected=[round(p0, 7) for p0 in choice.get("prediction", ())],
        gradient={k: round(v, 7) for k, v in grad.items() if abs(v) > 1.0e-6},
        candidates=summaries,
    )
    ev.update(pi=dict(pi), chosen=selected, offer=compare["picked"], offers=compare)
    return selected


def success(t, index):
    q = t[index]
    ev = q["adapt"]
    if q["method"] != ev["chosen"]:
        if q["method"] != "sell" or ev["chosen"] != "buy":
            return False
        for j in t[index + 1 : index + 6]:
            if j["r"] != q["r"] or j["phase"] != "SHOP":
                return False
            if j["method"] == "rearrange":
                continue
            return j["method"] == "buy" and j.get("item") == ev["offers"]["picked"]
        return False
    return ev["chosen"] != "buy" or q.get("item") == ev["offers"]["picked"]


def learn(m, trace, r):
    from adaptive import step

    m["games"] += 1
    dx = Counter()
    n = 0
    for i, q in enumerate(trace):
        ev = q.get("adapt") or {}
        if "offers" not in ev:
            continue
        t = ev["offers"]
        m["sets"] += 1
        m["considered"] += t["n"]
        m["multiple"] += int(t["buy_count"] >= 2)
        m["expanded"] += int(t["extra"] > 0)
        m["extra"] += int(t["alternative"])
        m["redirected"] += int(t["changed"])
        m["swaps"] += int(t["sale"] is not None)
        m["overturned"] += int(t["leader"] != t["base"])
        m["crucial"] += int(q["a"] in (5, 6))
        m["planned"][ev["chosen"]] = m["planned"].get(ev["chosen"], 0) + 1
        if not success(trace, i):
            continue
        m["executed"] += 1
        if not ev["explore"]:
            continue
        counter = m["diagnostics"]
        counter["n"] += 1
        pred = t["pred"]
        a = q["a"]
        won = int(r["won"])
        labels = (int(won or r["rounds"] > q["r"] + 1), int(won or r["ante"] >= a + 2), won)
        for k, (p, y) in enumerate(zip(pred, labels)):
            counter["brier"][k] += (p - y) ** 2
            counter["observed"][k] += y
            counter["mean"][k] += p
        credit = 0.56 * labels[2] + 0.27 * labels[1] + 0.17 * labels[0]
        baseline = 0.56 * pred[2] + 0.27 * pred[1] + 0.17 * pred[0]
        # Slowly calibrate the value baseline by ante, without leaking the
        # current outcome into the prediction used for this decision.
        bucket = str(a) + "/" + str(int(min(0.99999, baseline) * 5))
        mem = m["moments"].setdefault(bucket, [0, 0.0])
        adv = credit - baseline - mem[1] / (18 + mem[0])
        mem[0] += 1
        mem[1] += credit - baseline
        m["rewards"] += credit
        for f, d in t["gradient"].items():
            dx[f] += adv * d
        n += 1
    if n:
        m["selected"] += 1
        m["learned"] += n
        for f in dx:
            dx[f] /= sqrt(n)
        step(m["w"], m["acc"], dx, 0.145, 2.0, 0.0045)
