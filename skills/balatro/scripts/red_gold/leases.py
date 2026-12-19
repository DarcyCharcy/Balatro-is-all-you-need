"""One-round utility from an otherwise unused slot.

Only a visible non-eternal rental with an affordable, recoverable purchase
price qualifies. Never budget for an unconfirmed effect or a generated card.
All transactions are normal shop, discard, or sale actions.
"""

from engine import area, flags, key, mod
from focus import slots
from policy import act, capacity, price, selling
from scoring import active, jnames, named_rank, rank

START_BLIND = {"j_certificate", "j_cartomancer", "j_riff_raff", "j_marble"}
DISCARD = {"j_burnt", "j_trading", "j_mail", "j_faceless"}
STORE = {"j_chaos", "j_astronomer", "j_diet_cola"}
OPTIONS = START_BLIND | DISCARD | STORE


def available(s, c):
    name = key(c)
    return (
        name in OPTIONS
        and mod(c).get("rental")
        and not mod(c).get("eternal")
        and active(c)
        and price(c) <= s["money"]
        and price(c) <= selling(c)
        and capacity(s) > 0
        and not any(key(j) == name for j in area(s, "jokers"))
    )


def priority(s, c):
    if not available(s, c):
        return 0
    n = key(c)
    js = jnames(s)
    if n == "j_diet_cola":
        return 14 if s["ante_num"] <= 6 else 0
    if n == "j_chaos" and s["round"].get("reroll_cost", 0) > 0:
        return 12
    if n == "j_astronomer":
        return (
            16
            if (
                any(key(p).startswith("p_celestial") for p in area(s, "packs"))
                or slots(s)
                and any(q.get("set") == "PLANET" for q in area(s, "shop"))
            )
            else 0
        )
    if (
        s["ante_num"] >= 7
        or s["blinds"]["boss"]["name"] == "Amber Acorn"
        or set(js) & {"j_madness", "j_stencil", "j_ceremonial", "j_riff_raff"}
    ):
        return 0
    if n == "j_certificate":
        return 11
    if n == "j_cartomancer" and slots(s):
        return 8
    if n == "j_riff_raff" and capacity(s) >= 2:
        return 10
    if n == "j_marble" and set(js) & {"j_hologram", "j_stone"}:
        return 9
    if n not in DISCARD or set(js) & {
        "j_burglar",
        "j_green_joker",
        "j_banner",
        "j_ramen",
        "j_delayed_grat",
        "j_trading",
        "j_burnt",
    }:
        return 0
    if s["blinds"]["boss"]["name"] == "The Water" and s["blinds"]["big"]["status"] in ("SKIPPED", "DEFEATED"):
        return 0
    return {"j_burnt": 10, "j_trading": 6, "j_mail": 7, "j_faceless": 4}.get(n, 0)


def take(actor, s, immediate=False):
    if actor.lease or actor.purchases >= 12 or capacity(s) <= 0:
        return
    candidates = []
    for i, c in enumerate(area(s, "shop")):
        n = key(c)
        if n not in OPTIONS or n in actor.invalid or n in actor.sold or "sell" + n in actor.invalid:
            continue
        if immediate and n not in {"j_diet_cola", "j_astronomer"}:
            continue
        v = priority(s, c)
        if v > 0:
            candidates.append((v, i, c))
    if candidates:
        _, i, c = max(candidates)
        actor.lease = key(c)
        actor.purchases += 1
        actor.traces.append(
            dict(
                item=key(c),
                reason="one round",
                before=s["money"],
                after=s["money"] - price(c),
                interest_change=0,
            )
        )
        return act("buy", card=i)


def locate(actor, s):
    n = actor.lease
    if not n:
        return
    if any(flags(c).get("hidden") for c in area(s, "jokers")):
        actor.lease = None
        return
    owned = [
        i
        for i, c in enumerate(area(s, "jokers"))
        if key(c) == n and mod(c).get("rental") and not mod(c).get("eternal")
    ]
    if len(owned) != 1 or "sell" + n in actor.invalid:
        actor.lease = None
        return
    return owned[0]


def cash(actor, i):
    actor.sold.add(actor.lease)
    actor.lease = None
    return act("sell", joker=i)


def shop(actor, s):
    i = locate(actor, s)
    if i is None:
        return
    n = actor.lease
    if n in START_BLIND | DISCARD:
        return act("next_round")
    if (
        n == "j_chaos"
        and s["round"].get("reroll_cost") == 0
        and "reroll" not in actor.invalid
        and actor.refills < 11
    ):
        actor.refills += 1
        return act("reroll")
    if n == "j_astronomer" and actor.purchases < 15:
        for name, place in (("packs", "pack"), ("shop", "card")):
            for j, c in enumerate(area(s, name)):
                if key(c) in actor.invalid or price(c) != 0:
                    continue
                if key(c).startswith("p_celestial") or c.get("set") == "PLANET" and slots(s):
                    actor.purchases += 1
                    return act("buy", **{place: j})
        for j, c in enumerate(area(s, "consumables")):
            if (
                c.get("set") == "PLANET"
                and "use" + key(c) not in actor.invalid
                and "v_observatory" not in (s.get("used_vouchers") or {})
            ):
                return act("use", consumable=j)
    return cash(actor, i)


def release(actor, s, decision):
    i = locate(actor, s)
    if i is None:
        return
    n = actor.lease
    if n in DISCARD and not s["round"]["discards_used"] and decision[0] in ("rearrange", "use", "discard"):
        return
    if n == "j_mail" and decision[0] == "discard" and s["round"]["discards_left"] > 0:
        wanted = named_rank(area(s, "jokers")[i])
        if any(rank(area(s, "hand")[j]) == wanted for j in decision[1]["cards"]):
            return
    return *cash(actor, i), dict(rule="rental release", rental=n)
