"""Compare full visible shop options with the previous one-offer decision.

Randomize before seeing the opening, initially balanced. After the first balanced cohort of
assignments, sample on a beta-posterior scale using settlement and partial progress.
Frozen comparisons always use the same posterior-mean choice in both arms.
"""

from math import log
from policy import interest


def initial(packs=False, levels=False, market=False):
    return dict(
        block=[],
        assigned=0,
        balanced=1024 if levels or market else 512 if packs else 128,
        market=market,
        levels=levels,
        packs=packs,
        cells={
            str(k): dict(n=0, wins=0, ante=0, reward=0.0, a5=0, a7=0)
            for k in range(2 if packs or market else 4)
        },
    )


def posterior(q):
    return 2.0 + q["reward"], 8.0 + q["n"] - q["reward"]


def average(q):
    a, b = posterior(q)
    return a / (a + b)


def recommended(s):
    return int(max(s["cells"], key=lambda k: average(s["cells"][k])))


def draw(s, rng):
    if s["block"]:
        k = s["block"].pop()
    elif s["assigned"] < s.get("balanced", 128):
        s["block"] = list(range(len(s["cells"])))
        rng.shuffle(s["block"])
        k = s["block"].pop()
    else:
        k = int(max(s["cells"], key=lambda i: rng.betavariate(*posterior(s["cells"][i]))))
    s["assigned"] += 1
    return k


def cancel(s, k):
    s["assigned"] -= 1
    if s["assigned"] < s.get("balanced", 128):
        s["block"].append(k)


def record(s, k, result, trace=None):
    q = s["cells"][str(k)]
    q["n"] += 1
    q["wins"] += int(result["won"])
    a = int(result["ante"])
    q["ante"] += a
    q["a5"] += int(a >= 5)
    q["a7"] += int(a >= 7)
    q["reward"] += 0.78 * int(result["won"]) + 0.22 * min(1, max(0, (a - 1) / 7))
    if (s.get("packs") or s.get("levels") or s.get("market")) and trace is not None:
        exit3 = next((z for z in trace if z["method"] == "next_round" and z["a"] == 3), None)
        paid = sum(
            z["money"] - z["after"]
            for z in trace
            if z["a"] <= 3
            and z["phase"] == "SHOP"
            and z["method"] == "buy"
            and z.get("item", "").startswith("p_standard")
        )
        for name, value in (
            ("paid", paid),
            ("present", int(exit3 is not None)),
            ("cash", exit3["money"] if exit3 else 0),
            ("blue", int(bool(exit3 and exit3.get("blue_cards")))),
            ("rich", int(bool(exit3 and exit3["money"] >= 25))),
        ):
            q[name] = q.get(name, 0) + value
        if s.get("levels") or s.get("market"):
            import planet_credit

            exposures = list(planet_credit.receipts(trace))
            first5 = next((t for t in trace if t["method"] == "next_round" and t["a"] == 5), None)
            for name, value in (
                ("offers", len(exposures)),
                ("earned", sum(y for t, ctx, y, held in exposures)),
                ("found", sum(int(held) for t, ctx, y, held in exposures)),
                ("present5", int(bool(first5))),
                ("level5", first5["levels"].get(first5["focus"], 1) if first5 else 0),
                ("pairs5", int(bool(first5 and first5["focus"] == "Pair"))),
                (
                    "changes",
                    sum(
                        int(bool(t.get("level_study") and t["level_study"]["baseline"] != t["focus"]))
                        for t in trace
                    ),
                ),
            ):
                q[name] = q.get(name, 0) + value
        if s.get("market"):
            market = [t["adapt"]["offers"] for t in trace if t.get("adapt", {}).get("offers")]
            for name, val in (
                ("sets", len(market)),
                ("expanded", sum(x["extra"] > 0 for x in market)),
                ("alternative", sum(x["alternative"] for x in market)),
                ("changed", sum(x["changed"] for x in market)),
                ("swaps", sum(x["sale"] is not None for x in market)),
            ):
                q[name] = q.get(name, 0) + int(val)
        if sum(row["n"] for row in s["cells"].values()) == s["balanced"]:
            s["fixed"] = {k: v.copy() for k, v in s["cells"].items()}


def summary(s):
    if s.get("market"):
        return dict(
            assigned=s["assigned"],
            balanced=s["balanced"],
            recommended=recommended(s),
            fixed=s.get("fixed"),
            cells=[
                dict(q, mode=int(k), expected_reward=average(q), market=bool(int(k)))
                for k, q in s["cells"].items()
            ],
        )
    if s.get("levels"):
        return dict(
            assigned=s["assigned"],
            balanced=s["balanced"],
            recommended=recommended(s),
            fixed=s.get("fixed"),
            cells=[
                dict(
                    q,
                    mode=int(k),
                    expected_reward=average(q),
                    level_value=bool(int(k) & 1),
                    match_planet=bool(int(k) & 2),
                )
                for k, q in s["cells"].items()
            ],
        )
    if s.get("packs"):
        return dict(
            assigned=s["assigned"],
            balanced=s["balanced"],
            recommended=recommended(s),
            cells=[
                dict(q, mode=int(k), expected_reward=average(q), interest=bool(int(k)))
                for k, q in s["cells"].items()
            ],
        )
    return dict(
        assigned=s["assigned"],
        recommended=recommended(s),
        cells=[
            dict(
                q,
                mode=int(k),
                expected_reward=average(q),
                strong_inventory=bool(int(k) & 1),
                future_search=bool(int(k) & 2),
            )
            for k, q in s["cells"].items()
        ],
    )


def cash_price(w, s, left, p, final):
    """Price the loss of future flexibility, separate from a purchase's score gain.

    Compare the cash terms in the learned victory model, with everything else
    held constant. The result is a shrinkable estimate, not a causal effect.
    """
    if not w.get("_cash_profile", w.get("_approach", 0)) & 1 or final or p <= 0 or s["money"] <= left:
        return 0.0
    coeff = w.get("_outlook") or {}
    stage = s["ante_num"]
    cash = s["money"]
    if not coeff or stage >= 8:
        return 0.0

    def price(x):
        x = min(55, max(0, x))
        return (
            min(x, 25) / 25 * coeff.get("money", 0.0)
            + max(0, 18 - x) / 18 * coeff.get("low", 0.0)
            + max(0, x - 25) / 25 * coeff.get("spare", 0.0)
        )

    change = max(0, price(cash) - price(left))
    # Model skips the foregone interest beyond the base bank. Keep that value
    # visible even with Seed Money, Money Tree, or a voucher discount.
    lost = max(0, interest(s, cash) - interest(s, left))
    horizon = (8 - stage) / 7
    space = max(0, min(1.0, (p - 0.55) / 0.43))
    carry = (0.34 + 0.95 * horizon) * space * w.get("future_cash", 1.0)
    return min(3.7, carry * (10.5 * change + 0.5 * lost + 0.12 * log(1 + max(0, cash - left))))
