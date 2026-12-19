"""Late-game purchases and blind decisions using visible resources only."""

from engine import area, key, mod
from focus import planet
from policy import critical, potential, price, selling, usable
from scoring import PLANETS, active, jnames


def remember_route(actor, s):
    """Remember a tag name shown on the current Ante 8 blind menu only."""
    from engine import current

    if s.get("ante_num") != 8 or s.get("state") != "BLIND_SELECT":
        return
    if current(s).get("type") == "SMALL":
        actor.eighth_big_tag = s["blinds"]["big"].get("tag_name", "")


def expiring_power(actor, s):
    """Estimate lost synergy when a one-round card turns off in its slot."""
    if s.get("ante_num") != 8:
        return False
    js = area(s, "jokers")
    fading = [j for j in js if active(j) and mod(j).get("perishable") == 1]
    if not fading:
        return False
    if any(potential(j, s, actor.w) > 10 for j in fading):
        return True
    off = [dict(j, state=dict(j.get("state") or {}, debuff=True)) if j in fading else j for j in js]
    power = actor.panel.sample(s, js)["proj"]
    disabled = dict(s, jokers=dict(s["jokers"], cards=off))
    return power > 0 and actor.panel.sample(disabled, off)["proj"] < 0.80 * power


def plan_route(actor, s):
    """Estimate the last shopping opportunity, without fixing future skip choices."""
    s.pop("_closing_route", None)
    s.pop("_terminal_market", None)
    if s.get("ante_num") != 8 or s.get("state") != "SHOP":
        return
    if critical(s):
        s["_closing_route"] = "boss"
        return
    # A boss tag is relevant after we have actually selected and beaten the
    # small blind. No tag information is taken from the unrevealed next menu.
    if (
        s["blinds"]["small"].get("status") == "DEFEATED"
        and s["blinds"]["big"].get("status") == "UPCOMING"
        and getattr(actor, "eighth_big_tag", "") == "Boss Tag"
        and s["blinds"]["boss"].get("name") in ("Violet Vessel", "Crimson Heart")
        and "skip" not in actor.invalid
    ):
        s["_closing_route"] = "boss_tag"
        return
    if "skip" not in actor.invalid and expiring_power(actor, s):
        s["_closing_route"] = "expires"


def last_visit(s, w):
    if critical(s):
        return True
    if s["ante_num"] != 8:
        return False
    # The current skip policy keeps a strong Joker showing one round left
    # through the boss. Treat this as the last shopping opportunity.
    return any(
        active(c) and mod(c).get("perishable") == 1 and potential(c, s, w) > 10 for c in area(s, "jokers")
    )


def skip_has_money_value(s, tag, small):
    """A cash-only tag has no remaining shop after skipping the eighth big blind."""
    if s.get("ante_num") != 8:
        return True
    if tag == "Investment Tag":
        return False
    if small:
        # The big tag is known only from this visible menu. If using the Boss
        # Tag is already likely, taking cash and then skipping both removes
        # the shop in which those dollars would otherwise have been used.
        from engine import current

        if not (
            s.get("state") == "BLIND_SELECT"
            and current(s).get("type") == "SMALL"
            and s["blinds"]["big"].get("tag_name") == "Boss Tag"
            and s["blinds"]["boss"].get("name") in ("Violet Vessel", "Crimson Heart")
        ):
            return True
    return payout_sensitive(s)


def protect_blackboard(actor, s):
    """Use a visible row or the recorded row immediately before Amber Acorn."""
    from engine import current

    if s.get("ante_num") != 8:
        return False
    if "j_blackboard" in jnames(s):
        return True
    return bool(
        s.get("state") == "SELECTING_HAND"
        and current(s).get("name") == "Amber Acorn"
        and any(key(j) == "HIDDEN" for j in area(s, "jokers"))
        and any(key(j) == "j_blackboard" and active(j) for j in (actor.cache or ()))
    )


def suit_targets(actor, s, n):
    """Preserve black cards. Only consider red replacements with an actual use."""
    from engine import flags
    from inventory import SUIT
    from scoring import suit

    if n not in SUIT or not protect_blackboard(actor, s):
        return None
    red = SUIT[n] in ("D", "H")
    keys = set(jnames(s))
    if red:
        related = {"j_fortune_teller", "j_flower_pot", "j_seeing_double", "j_tribe"}
        if SUIT[n] == "D":
            related.update(("j_greedy_joker", "j_rough_gem"))
        else:
            related.update(("j_bloodstone", "j_lusty_joker"))
        if not keys & related and planet(s) not in ("c_neptune", "c_jupiter", "c_eris", "c_ceres"):
            return []
    # A Moon or World can add up to three black cards. Avoid reusing a
    # target already turned black by an earlier Tarot in the same hand.
    ids = [
        i
        for i, c in enumerate(area(s, "hand"))
        if key(c) != "HIDDEN"
        and not flags(c).get("hidden")
        and not flags(c).get("forced")
        and not flags(c).get("debuff")
        and mod(c).get("enhancement") not in ("WILD", "STONE")
        and suit(c) in ("D", "H")
        and suit(c) != SUIT[n]
    ]
    if not ids:
        return []
    if s.get("state") == "SELECTING_HAND" and not any(key(j) == "HIDDEN" for j in area(s, "jokers")):
        from tactics import improve_targets

        return improve_targets(s, n, ids[:3], allowed=ids)
    return ids[:3]


def tradeable_suits(s, keys, selected):
    """Prefer an on-plan score increase to an otherwise unused suit conversion."""
    if not critical(s) or selected in ("c_jupiter", "c_neptune", "c_ceres", "c_eris"):
        return set()
    held = set(keys)
    if held & {
        "j_ancient",
        "j_flower_pot",
        "j_seeing_double",
        "j_castle",
        "j_tribe",
        "j_smeared",
        "j_four_fingers",
        "j_droll",
        "j_crafty",
    }:
        return set()
    linked = {
        "c_world": {"j_blackboard", "j_wrathful_joker", "j_arrowhead"},
        "c_moon": {"j_blackboard", "j_gluttenous_joker", "j_gluttonous_joker", "j_onyx_agate"},
        "c_sun": {"j_bloodstone", "j_lusty_joker"},
        "c_star": {"j_greedy_joker", "j_rough_gem", "j_ancient"},
    }
    return {item for item, requirements in linked.items() if not held & requirements}


def clear_slot(actor, s):
    cs = area(s, "consumables")
    if not cs:
        return
    ks = jnames(s)
    money = s["money"]
    selected = planet(s)
    ranks = {
        "c_justice": 38 + (12 if "j_hanging_chad" in ks else 0),
        "c_chariot": 27,
        "c_heirophant": 21,
        "c_empress": 16,
        "c_strength": 11,
        "c_death": 11,
        "c_magician": 9,
        "c_lovers": 5,
        "c_devil": 1,
        "c_tower": 3,
        "c_hanged_man": 3,
    }
    if "j_caino" in ks:
        ranks["c_hanged_man"] = 36
    if "j_hologram" in ks:
        ranks["c_cryptid"] = 29
    if not payout_sensitive(s):
        for item in tradeable_suits(s, ks, selected):
            ranks[item] = 3
    eligible = [
        (ranks.get(key(c), 6), i)
        for i, c in enumerate(cs)
        if key(c) in ranks and "sell" + key(c) not in actor.invalid
    ]
    if not eligible:
        return
    score, idx = min(eligible)
    available = money + selling(cs[idx]) - 10 * int(bool(actor.keep_fee))
    for c in area(s, "shop"):
        name = key(c)
        if price(c) > available or name in actor.invalid or name in actor.sold:
            continue
        v = ranks.get(name, 0)
        if name == selected:
            v = 24
        if name == "c_fool" and actor.prev_key in (selected, "c_hermit", "c_temperance", "c_justice"):
            v = 23
        if "j_constellation" in ks and name in ("c_" + n for n in PLANETS.values()):
            v = max(v, 15)
        if name == "c_hermit" and available - price(c) >= 9:
            v = 21
        if name == "c_temperance" and sum(selling(j) for j in area(s, "jokers")) >= 10:
            v = 21
        if v > score + 4:
            return idx


def can_take_last_roll(s, rc, keep_fee):
    if keep_fee or rc <= 0 or s["money"] < rc:
        return False
    k = jnames(s)
    if "j_bull" in k or "j_bootstraps" in k:
        return False
    if "j_flash" in k:
        return True
    # Legal sales can fund a swap after a refresh. Never count locked
    # cards as cash or assume that a card for sale is actually worth buying.
    credit = max(
        [0]
        + [
            selling(c)
            for c in area(s, "jokers")
            if usable(c) and key(c) not in ("j_mr_bones", "j_luchador")
        ]
    )
    return s["money"] - rc + credit >= 3


def funds(actor, s, weak):
    """Bridge a known gap in a final purchase using only low-impact sales."""
    if not critical(s) or actor.keep_fee or weak > 1.38:
        return
    cash = s["money"]
    if cash < 0:
        return
    js = area(s, "jokers")
    names = set(jnames(s))
    if names & {"j_bull", "j_bootstraps", "j_obelisk"}:
        return
    boss = s["blinds"]["boss"]["name"]
    scene = s["round"].get("reroll_cost", 5)
    goal = None
    for c in area(s, "shop"):
        n = key(c)
        if n in actor.sold or n in actor.invalid or price(c) <= cash:
            continue
        useful = (
            n in (planet(s), "c_justice", "c_chariot", "c_temperance")
            or n == "j_mr_bones"
            or n == "j_luchador"
            and boss in ("Crimson Heart", "Violet Vessel", "Verdant Leaf", "Amber Acorn")
            and not mod(c).get("eternal")
        )
        if useful:
            goal = min(goal or price(c), price(c))
    if goal is None and scene > cash and "reroll" not in actor.invalid:
        goal = scene
    if not goal:
        return
    weak_tarots = {"c_devil", "c_lovers", "c_hanged_man"} | tradeable_suits(s, names, planet(s))
    if "j_caino" in names:
        weak_tarots.discard("c_hanged_man")
    if names & {"j_vampire", "j_ticket"}:
        weak_tarots.discard("c_devil")
    if (
        names & {"j_flower_pot", "j_seeing_double", "j_ancient", "j_bloodstone", "j_blackboard", "j_tribe"}
        or planet(s) == "c_jupiter"
    ):
        weak_tarots -= {"c_moon", "c_world", "c_sun", "c_star", "c_lovers"}
    sale = []
    for i, c in enumerate(area(s, "consumables")):
        if key(c) in weak_tarots and "sell" + key(c) not in actor.invalid and selling(c) > 0:
            sale.append((0, selling(c), "consumable", i))
    if boss != "Verdant Leaf" and not names & {
        "j_abstract",
        "j_swashbuckler",
        "j_baseball",
        "j_stencil",
        "j_ceremonial",
    }:
        quiet = {
            "j_egg",
            "j_gift",
            "j_rocket",
            "j_golden",
            "j_chaos",
            "j_to_the_moon",
            "j_satellite",
            "j_cloud_9",
            "j_mail",
            "j_business",
            "j_reserved_parking",
        }
        if any(key(c) == "c_temperance" for c in area(s, "shop") + area(s, "consumables")):
            quiet = set()
        for i, c in enumerate(js):
            if key(c) not in quiet or not usable(c) or "sell" + key(c) in actor.invalid or selling(c) <= 0:
                continue
            if mod(c).get("edition") not in (None, "", "NEGATIVE"):
                continue
            if boss == "Crimson Heart":
                continue
            previous = actor.panel.sample(s, js)["proj"]
            if actor.panel.sample(s, [j for j in js if j is not c])["proj"] >= previous * 0.998:
                sale.append((1, selling(c), "joker", i))
    total = sum(x[1] for x in sale) + cash
    if total < goal:
        return
    if goal == scene and "j_flash" not in names:
        removed = {v[3] for v in sale if v[2] == "joker"}
        credit = max(
            [0]
            + [
                selling(c)
                for j, c in enumerate(js)
                if usable(c) and j not in removed and key(c) not in ("j_luchador", "j_mr_bones")
            ]
        )
        if total - goal + credit < 1:
            return
    _, _, type_, idx = min(sale, key=lambda x: (x[0], -x[1]))
    if type_ == "joker":
        actor.sold.add(key(js[idx]))
    return "sell", {type_: idx}


def payout_sensitive(s):
    return bool({"j_bootstraps", "j_bull"}.intersection(jnames(s)))


def lost_strength(s, left, panel, keep=False):
    """Cost of spending in the final shop through actual score effects, not interest."""
    if not critical(s) or left >= s["money"] or not payout_sensitive(s):
        return 0.0
    from math import log
    from scoring import currently

    a = max(0, s["money"] - 10 * int(bool(keep)))
    b = max(0, left - 10 * int(bool(keep)))
    if b >= a:
        return 0.0

    def projected(cash):
        js = [
            (
                dict(
                    j,
                    forecast_scale=max(
                        0.0, currently(j, 2 * (s["money"] // 5)) + 2 * (cash // 5 - s["money"] // 5)
                    ),
                )
                if key(j) == "j_bootstraps"
                else j
            )
            for j in area(s, "jokers")
        ]
        clone = dict(s, money=cash, jokers=dict(s["jokers"], cards=js))
        # The regular panel uses grouped balances away from the final shop.
        clone["_price_cash"] = cash
        return max(1.0, panel.sample(clone, js)["proj"])

    return max(0.0, log(projected(a) / projected(b)))


def final_roll(s, cost, keep, weak):
    """Turn unneeded final-shop cash into chances, subject to real purchasing power."""
    if not critical(s) or cost < 0:
        return False
    if cost == 0:
        return True
    spare = s["money"] - cost - 10 * int(bool(keep))
    if spare < 0:
        return False
    keys = set(jnames(s))
    if payout_sensitive(s) and weak >= 0.70:
        a = max(0, s["money"] - 10 * int(bool(keep)))
        if "j_bull" in keys or spare // 5 < a // 5:
            return False
    # Flash Card gains on the refresh itself. A non-locked, exchangeable Joker
    # may fund a useful replacement. In gold stake a rental can cost $1.
    # A sale is considered separately, only after seeing the replacement.
    if spare >= 1 or "j_flash" in keys:
        return True
    return any(
        usable(c) and key(c) not in ("j_luchador", "j_mr_bones") and selling(c) >= 1
        for c in area(s, "jokers")
    )


def terminal_snapshot(actor, s):
    if not critical(s):
        return None
    fee = s["round"].get("reroll_cost", 5)
    hold = actor.keep_fee
    return dict(
        cost=fee,
        route=s.get("_closing_route", "boss"),
        reserve=10 if hold else 0,
        amount=s["money"],
        depends=payout_sensitive(s),
        refills=actor.refills,
        purchases=actor.purchases,
        invalid="reroll" in actor.invalid,
    )
