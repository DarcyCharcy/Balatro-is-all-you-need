"""Estimate the realized value of a shop refresh, separate from its conversion rate.

Only the context *before* paying the fee is a predictor. The label is created from
closed training traces. It attributes a change to the first direct purchase only,
never to a subsequently opened booster or a voucher. The strength and survival
measurements are estimates from the same frozen policy, not counterfactual wins.
"""

from math import exp, log

from engine import area, key, mod
from scoring import active


def clip(v, low=0.0, high=1.0):
    return min(high, max(low, v))


def features(s, current, strength, repeats):
    from adaptive import roll_features, is_product
    from policy import interest

    x = roll_features(s, repeats)
    js = area(s, "jokers")
    keys = {key(c) for c in js if active(c)}
    fee = s["round"]["reroll_cost"]
    left = s["money"] - fee
    at_boss = s["blinds"]["big"]["status"] in ("DEFEATED", "SKIPPED")
    risk = 1 - current
    room = int(s["jokers"].get("limit", 5) > len(js))
    early = s["ante_num"] <= 3
    funds = clip((left - 8) / 11.0, -1, 1)
    x.update(
        risk=risk,
        pressure=clip(-log(max(0.06, strength)), -1.6, 2),
        mild=clip((0.995 - current) * 6.5),
        spend=clip(interest(s, s["money"]) - interest(s, left), 0, 2),
        early=early,
        last=s["ante_num"] == 8,
        small=s["blinds"]["small"]["status"] not in ("DEFEATED", "SKIPPED"),
        boss=at_boss,
        unwind=at_boss * risk,
        fade=any(mod(j).get("perishable") in (1, 2) for j in js),
        weak_early=early * risk,
        lowroom=risk * (1 - room),
        locked=sum(bool(mod(j).get("eternal")) for j in js) / 3,
        rented=sum(bool(mod(j).get("rental")) for j in js),
        flash=int("j_flash" in keys),
        constellation=int("j_constellation" in keys),
        financing=funds,
        funded_risk=funds * risk,
        shortage=clip((6 - left) / 4),
        width_risk=risk * x["width"],
        no_x=not is_product(js),
        second=risk * int(repeats > 0),
        late_short=clip((8 - left) / 5) * int(s["ante_num"] >= 6),
        cheap_risk=(fee <= 2) * risk,
        weak_free=room * risk,
    )
    return {k: float(v) for k, v in x.items() if v}


def new():
    return dict(
        w={},
        acc={},
        games=0,
        rows=0,
        gain=0.0,
        direct=0,
        scored=0,
        passed=0,
        checked=0,
        error=0.0,
        naive=0.0,
        prior_games=0,
    )


def forecast(w, x):
    # A conservative initial mean for an unseen, single refresh.
    return 1 / (1 + exp(-clip(-2.0 + sum(w.get(k, 0.0) * v for k, v in x.items()), -12, 12)))


def observations(trace, result):
    pending = None
    for t in trace:
        if t.get("phase") != "SHOP":
            continue
        m = t["method"]
        if m not in ("reroll", "next_round", "buy"):
            continue
        if m == "next_round":
            now, p = t.get("coverage"), t.get("p_clear")
        else:
            bd = t.get("budget", {})
            now, p = bd.get("power"), bd.get("p_clear")
        if pending and t["r"] != pending[0]:
            pending = None
        if pending:
            r, x, old, p0, hit, confounded = pending
            if hit:
                if now is not None and p is not None and not confounded:
                    lift = max(0, log(max(0.045, now) / max(0.045, old)))
                    change = 1 - exp(-2.1 * lift - 2.9 * max(0, p - p0))
                    cleared = int(result["won"] or result["rounds"] > r + 1)
                    y = 0.76 * change + 0.12 * cleared + 0.12 * int(result["won"])
                    yield x, y, 1, int(change > 0), cleared
                pending = None
            elif m == "buy":
                if "card" in t.get("kw", {}):
                    pending[4] = True
                else:
                    # A preceding pack or voucher changes the state. Do not credit its effects.
                    pending[5] = True
            elif m in ("reroll", "next_round"):
                yield x, 0.0, 0, 0, 0
                pending = None
        if m == "reroll" and now is not None and p is not None and t.get("visible_shop"):
            snap = t["visible_shop"]
            x = features(snap["state"], p, now, snap["context"].get("refills", 0))
            pending = [t["r"], x, now, p, False, False]


def learn(s, trace, result, update=True, validate=True):
    from adaptive import step

    for x, y, hit, scored, passed in observations(trace, result):
        pred = forecast(s["w"], x)
        if validate:
            s["checked"] += 1
            s["error"] += (pred - y) ** 2
            s["naive"] += ((s["gain"] + 1) / (s["rows"] + 8) - y) ** 2
        if update:
            step(
                s["w"],
                s["acc"],
                {k: v * (y - pred) for k, v in x.items()},
                0.097,
                2.35,
                0.0018,
            )
            s["rows"] += 1
            s["gain"] += y
            s["direct"] += hit
            s["scored"] += scored
            s["passed"] += passed
    if update:
        s["games"] += 1


def ready(s):
    return {k: round(v, 6) for k, v in s["w"].items()}


def report(s):
    d = {k: v for k, v in s.items() if k not in ("acc", "w")}
    d.update(
        mean=s["gain"] / max(1, s["rows"]),
        loss=s["error"] / max(1, s["checked"]),
        reference=s["naive"] / max(1, s["checked"]),
        w=ready(s),
    )
    return d
