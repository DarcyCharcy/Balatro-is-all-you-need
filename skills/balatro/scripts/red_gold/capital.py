"""Move sellable resources into cash only when the visible position permits it."""

from engine import area, current, flags, key, mod
from market import DEFENSIVE, FUND, PILLARS
from policy import edition, interest, rent, selling, usable
from scoring import Hand, active, jnames

NO_TOUCH = (
    PILLARS
    | DEFENSIVE
    | FUND
    | {
        "j_hologram",
        "j_madness",
        "j_burglar",
        "j_dna",
        "j_invisible",
        "j_campfire",
        "j_constellation",
        "j_stuntman",
        "j_merry_andy",
        "j_troubadour",
        "j_juggler",
        "j_turtle_bean",
        "j_trading",
        "j_triboulet",
        "j_yorick",
        "j_caino",
        "j_ancient",
        "j_stencil",
        "j_diet_cola",
        "j_mime",
        "j_blueprint",
        "j_brainstorm",
        "j_credit_card",
        "j_ride_the_bus",
        "j_supernova",
        "j_green_joker",
    }
)
UNCERTAIN = {
    "j_obelisk",
    "j_vampire",
    "j_misprint",
    "j_bloodstone",
    "j_lucky_cat",
    "j_ceremonial",
    "j_8_ball",
    "j_blueprint",
    "j_brainstorm",
    "j_swashbuckler",
    "j_bull",
    "j_bootstraps",
    "j_matador",
    "j_ring_master",
}


def convert_egg(actor, s):
    js = area(s, "jokers")
    k = jnames(s)
    if "j_egg" not in k or "j_swashbuckler" in k or "sellj_egg" in actor.invalid:
        return
    if any(key(c) == "c_temperance" for c in area(s, "consumables") + area(s, "shop")):
        return
    for i, c in enumerate(js):
        if key(c) != "j_egg" or not usable(c) or edition(c):
            continue
        value = selling(c)
        cash = s["money"]
        if not (s["ante_num"] >= 7 or (value >= 9 and cash < 20) or (cash < 9 and value >= 6)):
            continue
        row = [j for j in js if j is not c]
        now = actor.panel.sample(s, js)["proj"]
        retained = actor.panel.sample(dict(s, money=cash + value), row)["proj"]
        if retained >= 0.91 * now:
            return i


def release(actor, s, action):
    """Before a confirmed closing play, avoid one avoidable rental or expiration.

    The comparison uses the same visible cards. Do not rely on a random payout,
    a replacement draw or an item in a future shop. Re-read after a normal sale.
    """
    method, kw, info = action
    if method != "play" or info.get("uncertain") or s["ante_num"] >= 8:
        return
    if current(s).get("type") not in ("SMALL", "BIG") or info.get("growth_play"):
        return
    if s["money"] >= 30 or info.get("score", 0) <= 0:
        return
    js = area(s, "jokers")
    ks = set(jnames(s))
    if ks & UNCERTAIN or any(flags(c).get("hidden") for c in area(s, "hand")):
        return
    gap = current(s)["score"] - s["round"]["chips"]
    if gap <= 0 or info["score"] < gap or len(js) < 2:
        return
    if any(mod(c).get("enhancement") == "LUCKY" for c in area(s, "hand")):
        return
    next_type = "big" if current(s)["type"] == "SMALL" else "boss"
    next_goal = s["blinds"].get(next_type, {}).get("score", 0)
    if not next_goal:
        return
    cash = s["money"]
    fees = sum(rent(c) for c in js)
    choices = []
    for i, c in enumerate(js):
        if (
            key(c) in NO_TOUCH
            or not usable(c)
            or edition(c) == "NEGATIVE"
            or "sell" + key(c) in actor.invalid
        ):
            continue
        expiring = mod(c).get("perishable") == 1
        if not rent(c) and not expiring:
            continue
        incoming = selling(c) + rent(c)
        extra = interest(s, cash - fees + incoming) - interest(s, cash - fees)
        if not rent(c) and extra <= 0:
            continue
        row = [j for j in js if j is not c]
        scene = dict(s, money=cash + selling(c), jokers=dict(s["jokers"], cards=row))
        # Require a comfortable margin using exactly the already available play.
        same = Hand(scene).final(tuple(kw["cards"]))["score"]
        if same < gap * 1.12:
            continue
        if not expiring:
            future = actor.panel.sample(scene, row)["proj"]
            if future < next_goal * 1.64:
                continue
        if not active(c) and not expiring:
            continue
        choices.append((extra + rent(c), same, i))
    if choices:
        extra, score, index = max(choices)
        return (
            "sell",
            dict(joker=index),
            dict(rule="before payout", reserve=int(score), gap=gap, expected_saving=extra),
        )
