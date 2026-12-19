"""Estimate two discontinuous policy choices from balanced training games.

Each block contains both choices for the first small blind and both choices
for planet comparisons. Assignment is outside the player. Determine exposure
from the first already displayed tag, never from later game results.
"""

import experiments
from engine import area, key, mod
from policy import capacity, price, selling, usable
from scoring import jnames

FREE_RARITY = {"Rare Tag", "Uncommon Tag", "Polychrome Tag"}
FUND = {"Skip Tag", "Economy Tag"}
PACK = {"Charm Tag", "D6 Tag"}
TAGS = FREE_RARITY | FUND | PACK


def initial():
    return dict(
        all=experiments.initial(),
        eligible=experiments.initial(),
        categories={k: experiments.initial() for k in ("joker", "money", "pack")},
    )


def assign(z, rng):
    return experiments.assign(z["all"], rng)


def record(z, arm, r, t):
    experiments.record(z["all"], arm, r, t)
    first = next((q for q in t if q["method"] in ("skip", "select")), None)
    if first and first.get("blind_name") == "Small Blind" and first.get("tag") in TAGS:
        name = first["tag"]
        which = "joker" if name in FREE_RARITY else "money" if name in FUND else "pack"
        experiments.record(z["eligible"], arm, r, t)
        experiments.record(z["categories"][which], arm, r, t)


def report(z):
    alltags, planet = experiments.results(z["all"]).values()
    eligible = next(iter(experiments.results(z["eligible"]).values()))
    return dict(opening_all=alltags, opening_tags=eligible, planet_delta=planet)


def greedy(z):
    r = report(z)
    # Conditioning is only on the initial visible tag. All outcomes,
    # including opening losses, enter the full trial and the rolling window.
    accept = r["opening_tags"]["adopt"] and r["opening_all"]["advantage"] > -0.02
    return int(accept) + 2 * int(r["planet_delta"]["adopt"])


def liquidate(actor, s):
    """Redeem a free, non-eternal rental only on an unused shop slot."""
    if capacity(s) < 1 or actor.purchases >= 14 or actor.lease or actor.swap:
        return
    js = jnames(s)
    for i, c in enumerate(area(s, "shop")):
        name = key(c)
        if name in actor.invalid or name in actor.sold or "sell" + name in actor.invalid:
            continue
        if price(c) != 0 or not mod(c).get("rental") or not usable(c) or selling(c) < 1:
            continue
        if name in js or name == "j_ceremonial" or c.get("set") != "JOKER":
            continue
        actor.lease = name
        actor.purchases += 1
        actor.traces.append(
            dict(item=name, reason="free sale", before=s["money"], after=s["money"], interest_change=0)
        )
        return "buy", {"card": i}
