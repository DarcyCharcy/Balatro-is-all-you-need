"""Train the value of paying for one more shelf versus keeping the cash.

Only binary choices with recorded, non-degenerate randomization give feedback.
The target describes the whole subsequent run. There is no look at new cards
or at a private dealing order. The model changes neither legality nor fees.
"""

from engine import area, key, mod
from scoring import active
from outlook import PRODUCT, GROW
from market import FUND
from leases import OPTIONS
from policy import interest, price

from edge_terms import LABELS, PENALTY


def limit(x, low=0.0, high=1.0):
    return max(low, min(high, x))


def eligible(s, fee):
    if not s or fee <= 0 or s.get("money", 0) <= fee or not 2 <= s.get("ante_num", 0) <= 7:
        return False
    if s.get("state") != "SHOP" or not s.get("hands") or not s.get("blinds", {}).get("big"):
        return False
    if fee != s["round"]["reroll_cost"] or any(key(j) == "HIDDEN" for j in area(s, "jokers")):
        return False
    # Leaving could be overridden by a one-round lease or the sale of a free rental.
    return not any(mod(c).get("rental") and (key(c) in OPTIONS or price(c) == 0) for c in area(s, "shop"))


def features(s, e):
    """Small treatment model and a separate, richer predictor of the starting position."""
    a = s["ante_num"]
    fee = e["fee"]
    bal = s["money"] - fee
    js = area(s, "jokers")
    ks = {key(c) for c in js if active(c) and not mod(c).get("perishable")}
    stable = float(bool(ks & PRODUCT or {"j_photograph", "j_hanging_chad"} <= ks))
    blue = float(any(mod(c).get("seal") == "BLUE" for c in (s.get("composition") or [])))
    boss = float(s["blinds"]["big"]["status"] in ("DEFEATED", "SKIPPED"))
    p = e["p"]
    f = e["features"]
    x = [
        1.0,
        limit(fee - 5, -1.0, 2.0),
        limit((25 - bal) / 12),
        blue - 0.5,
        stable - 0.5,
        boss - 0.5,
        0.7 - p,
    ]
    depth = (a - 4.5) / 2.5
    quality = [
        *x,
        depth,
        depth**2,
        float(not boss and s["blinds"]["small"]["status"] in ("DEFEATED", "SKIPPED")),
        limit((bal - 25) / 20, -1.0, 2.0),
        limit((15 - bal) / 10),
        float(interest(s, s["money"]) - interest(s, bal)),
        len(js) / 5,
        float(len(js) < s["jokers"]["limit"]),
        p * p,
        min(1.0, sum(bool(mod(c).get("eternal")) for c in js) / 3),
        min(1.0, sum(bool(mod(c).get("rental")) for c in js) / 2),
        min(1.5, max(z["level"] for z in s["hands"].values()) / 8),
        float(bool(ks & FUND)),
        float(bool(ks & GROW)),
        float(bool(ks & {"j_bull", "j_bootstraps"})),
        float(
            bool(
                ks & {"j_space", "j_burnt", "j_certificate"}
                or "v_telescope" in (s.get("used_vouchers") or {})
            )
        ),
        f.get("weak", 0.0),
        f.get("fade", 0.0),
        f.get("hit", 0.4),
        f.get("impact", 0.12),
        f.get("again", 0.0),
    ]
    return x, quality + [v * depth for v in quality[1:]] + [v * (1 - p) for v in quality[1:]]


def outcome(q, r):
    w = int(r["won"])
    return 0.56 * w + 0.27 * int(w or r["ante"] >= q["a"] + 2) + 0.17 * int(w or r["rounds"] > q["r"] + 1)


def cases(trace, result):
    for q in trace:
        e = q.get("adapt") or {}
        if (
            q["phase"] != "SHOP"
            or e.get("choice") != "shop"
            or not e.get("explore")
            or q["method"] != e["chosen"]
            or set(e["pi"]) != {"reroll", "next_round"}
        ):
            continue
        pi = e["pi"]["reroll"]
        s = (q.get("visible_shop") or {}).get("state")
        if not 0.003 <= pi <= 0.997 or not eligible(s, e["fee"]):
            continue
        if q["method"] == "reroll" and q.get("after") != q["money"] - e["fee"]:
            continue
        x, c = features(s, e)
        yield x, c, pi, int(q["method"] == "reroll"), outcome(q, result)


def initial():
    from refresh_prior import HISTORY, INFO, GRAM, RHS

    return dict(
        prior=HISTORY,
        prior_information=INFO,
        precision=[list(z) for z in GRAM],
        rhs=list(RHS),
        games=0,
        observations=0,
        information=0.0,
        with_choice=0,
        scored=0,
        redirected=0,
        discouraged=0,
        encouraged=0,
        applied=0,
        squared=0.0,
        ref=0.0,
        gain=0.0,
        weight=0.0,
    )


def dot(x, y):
    assert len(x) == len(y)
    return sum(a * b for a, b in zip(x, y))


def solve(m):
    # Seven-dimensional positive-definite ridge system. No numerical library in workers.
    n = len(LABELS)
    a = [row[:] + [y] for row, y in zip(m["precision"], m["rhs"])]
    for i, u in enumerate(a):
        u[i] += PENALTY[i]
    for i in range(n):
        d = a[i][i]
        assert d > 0.0
        u = a[i] = [v / d for v in a[i]]
        for j, v in enumerate(a):
            if j != i:
                a[j] = [b - v[i] * c for b, c in zip(v, u)]
    return [round(z[-1], 9) for z in a]


def model(m):
    return dict(zip(LABELS, solve(m)))


def learn(m, trace, result):
    from refresh_prior import VALUE

    m["games"] += 1
    prior = solve(m)
    has = False
    for x, c, pi, t, y in cases(trace, result):
        has = True
        # A-E[A|context] has mean zero for a logged randomized decision.
        # Weight by its conditional variance, never by an inverse tiny probability.
        delta = t - pi
        residual = y - limit(dot(c, VALUE))
        v = pi * (1 - pi)
        for i, z in enumerate(x):
            row = m["precision"][i]
            for j, w in enumerate(x):
                row[j] += v * z * w
            m["rhs"][i] += delta * z * residual
        m["observations"] += 1
        m["information"] += v
        m["ref"] += residual**2
        m["squared"] += (residual - delta * dot(x, prior)) ** 2
    m["with_choice"] += int(has)
    for q in trace:
        rec = (q.get("adapt") or {}).get("edge")
        if not rec:
            continue
        m["scored"] += 1
        m["applied"] += int(rec["apply"])
        m["redirected"] += int(rec["base"] != rec["adjusted"])
        m["encouraged"] += int(rec["change"] > 0)
        m["discouraged"] += int(rec["change"] < 0)
        m["gain"] += rec["mu"]
        m["weight"] += abs(rec["change"])


def adjust(w, s, e, gap, scale=1.0):
    """Return an additive logit change, only where a paid roll competes with leaving."""
    net = w.get("_decisions", {}).get("edge")
    if not net or not eligible(s, e["fee"]):
        return None
    # Narrow the correction near the edge of the logged support.
    support = limit((5.8 - abs(gap)) / 2.3)
    if not support:
        return None
    x, _ = features(s, e)
    mu = dot(x, [net[k] for k in LABELS])
    # The first coefficient controls context, the second the dependence on fee,
    # the third sensitivity when interest-bearing funds would be consumed.
    raw = 0.0
    for name, z in zip(LABELS, x):
        which = {"price": "roll_price", "reserve": "roll_reserve"}.get(name, "roll_edge")
        raw += w.get(which, 1.0) * net[name] * z
    on = bool(w.get("_edge_trial"))
    change = limit(124 * raw, -2.3, 2.3) * support * scale if on else 0.0
    return dict(
        mu=round(mu, 8),
        support=round(support, 6),
        apply=on,
        gap=round(gap, 7),
        change=round(change, 7),
        base=int(gap > 0),
        adjusted=int(gap + change > 0),
    )
