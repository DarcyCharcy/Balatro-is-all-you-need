"""Estimate future interest foregone by paying for a Standard pack now.

Each completed training shop supplies a public exit balance and up to five later
cash-outs. A shadow balance holds other payments and income fixed and varies
only the initial debit and subsequent interest. This is a cost approximation.
The arm's evidence of effectiveness comes from newly assigned games.
"""

from engine import key, area
from scoring import active
from policy import interest
from packs import bucket

FEES = (2, 4, 6, 8)


def initial():
    return dict(
        games=0,
        history=0,
        positions=0,
        table={},
        checked=0,
        se=0.0,
        naive=0.0,
        considered=0,
        adjusted=0,
        changed=0,
    )


def group(cash):
    return max(0, min(8, int(cash) // 5))


def names(a, cash, fee, solid):
    base = str(fee)
    cash_band = base + "/" + str(group(cash))
    when = cash_band + "/" + str(a)
    return base, cash_band, when, when + "/" + str(int(solid))


def quote(table, a, cash, fee, solid):
    """Shrink each sparse context to its progressively broader parent cells."""
    if fee <= 0 or fee > cash:
        return 0.0
    unit = min(FEES, key=lambda k: abs(k - fee))
    estimate = 0.0
    for context, k in zip(names(a, cash, unit, solid), (0, 16, 32, 72)):
        n, total = table.get(context, (0, 0.0))
        if n:
            estimate = (total + k * estimate) / (k + n)
    return max(0.0, estimate * fee / unit)


def samples(trace):
    payments = []
    records = []
    for q in reversed(trace):
        if (
            q["method"] == "cash_out"
            and q.get("received") is not None
            and q["received"] == q.get("display")
        ):
            payments.insert(0, q)
        if q["method"] != "next_round" or q["a"] > 3 or not q.get("visible_shop"):
            continue
        s = q["visible_shop"]["state"]
        if q["money"] < 2:
            continue
        now = (q.get("p_clear") or 0.0) >= 0.9
        later = payments[:5]
        options = []
        for fee in FEES:
            if q["money"] < fee:
                continue
            shortfall = fee
            cost = 0.0
            for j, payment in enumerate(later):
                delta = interest(s, payment["money"]) - interest(s, payment["money"] - shortfall)
                shortfall += delta
                # First-payment interest is already priced by the base policy.
                if j:
                    cost += 0.91**j * delta
            options.append((fee, cost))
        records.append((q["a"], q["money"], now, options))
    return reversed(records)


def learn(s, trace, check=True):
    table = s["table"]
    s["games"] += 1
    for a, cash, solid, options in samples(trace):
        s["positions"] += 1
        for fee, cost in options:
            if check:
                pred = quote(table, a, cash, fee, solid)
                n, total = table.get(str(fee), (0, 0.0))
                s["checked"] += 1
                s["se"] += (pred - cost) ** 2
                s["naive"] += (total / max(1, n) - cost) ** 2
            for k in names(a, cash, fee, solid):
                rec = table.setdefault(k, [0, 0.0])
                rec[0] += 1
                rec[1] += cost
    if check:
        for q in trace:
            flag = q.get("adapt", {}).get("standard")
            if not flag:
                continue
            s["considered"] += 1
            s["adjusted"] += int(flag["penalty"] > 0)
            s["changed"] += int(flag["net"] > 0 and flag["penalty"] >= flag["net"])


def digest(s):
    return {k: [n, round(y, 5)] for k, (n, y) in s["table"].items()}


def cost(w, s, c, fee, p, net):
    if s["ante_num"] > 3 or fee <= 0 or fee > s["money"] or not key(c).startswith("p_standard"):
        return None
    prices = w.get("_decisions", {}).get("financing")
    if not prices:
        return None
    wait = quote(prices, s["ante_num"], s["money"], fee, p >= 0.9)
    js = {key(j) for j in area(s, "jokers") if active(j)}
    linked = bool(js & {"j_hologram", "j_red_card"})
    # Evidence of a blue seal on this pack type comes from previously opened
    # training packs. No contents from the pack being considered are read.
    sample = w.get("_packs", {}).get(bucket(key(c)), {})
    blue = (sample.get("blue", 0) + 3.0) / (sample.get("n", 0) + 20.0)
    left = s["money"] - fee
    scarcity = max(0.0, min(1.0, (25.0 - left) / 16.0))
    elastic = (0.16 if linked else 1.0) * max(0.6, min(1.35, 0.17 / max(0.05, blue)))
    shadow = elastic * max(0.0, w["deferred_cost"] * wait * 4.25 + w["pack_cash"] * fee * scarcity * 1.48)
    actual = shadow if w.get("_pack_profile", w.get("_approach", 0)) & 1 else 0.0
    return dict(
        fee=fee,
        delay=round(wait, 4),
        estimate=round(shadow, 4),
        penalty=round(actual, 4),
        net=round(net, 4),
        blue=round(blue, 4),
        linked=linked,
        item=key(c),
    )
