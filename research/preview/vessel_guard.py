"""Keep an available, public escape from the large last boss affordable."""

from engine import area, key
from policy import critical, price, selling, usable, interest
from scoring import active


def prepare(actor, s, weak, clear):
    """Only the posted blind is known. A replacement and its restrictions are unknown."""
    if (
        s.get("ante_num") != 8
        or s.get("state") != "SHOP"
        or s["blinds"]["boss"].get("name") != "Violet Vessel"
        or s.get("_closing_route") == "boss_tag"
        or "reroll" in actor.invalid
        or s["money"] < 0
    ):
        return
    if not critical(s) and not (clear is not None and clear >= 0.90 or weak >= 1.17):
        return
    js = area(s, "jokers")
    if any(active(j) and key(j) in {"j_mr_bones", "j_luchador", "j_chicot"} for j in js):
        return
    if not actor.difficult_boss(s):
        return
    # Respect an available charge and an earlier paid reroll this ante.
    held = actor.can_roll(s)
    vc = None
    if not held:
        bought = s.get("used_vouchers") or {}
        if actor.boss_rolls.get(8, 0) or s.get("lab_boss_used") or "v_directors_cut" in bought:
            return
        vc = next(
            (
                (i, c)
                for i, c in enumerate(area(s, "vouchers"))
                if key(c) == "v_directors_cut" and key(c) not in actor.invalid and key(c) not in actor.sold
            ),
            None,
        )
        if vc is None:
            return
    current = actor.panel.sample(s, js)["proj"]
    target = s["blinds"]["boss"]["score"]
    if current >= target * 0.94:
        return
    cost = 0 if held else price(vc[1])
    fee = 10
    if held and s["money"] >= fee:
        actor.keep_fee = True
    return dict(
        owned=held,
        fee=fee,
        price=cost,
        total=fee + cost,
        index=None if held else vc[0],
        projection=round(current),
        target=target,
    )


def secure(actor, s, plan):
    """One verified action at a time. Reassess the price and row after the sale."""
    if not plan:
        return
    cash = s["money"]
    if plan["owned"] and cash >= plan["fee"]:
        return
    if any(
        key(c) in {"j_mr_bones", "j_luchador", "j_chicot"}
        and usable(c)
        and price(c) <= cash
        and key(c) not in actor.invalid
        for c in area(s, "shop")
    ):
        return
    if cash >= plan["total"]:
        actor.purchases += 1
        actor.traces.append(
            dict(
                item="v_directors_cut",
                before=cash,
                after=cash - plan["price"],
                reason="boss",
                interest_change=0 if critical(s) else interest(s, cash - plan["price"]) - interest(s, cash),
            )
        )
        return "buy", dict(voucher=plan["index"])
    # Only bridge the shortfall at the last shop. Avoid changing a strong
    # position or depending on an unknown future income or offer.
    if not critical(s) or plan["projection"] > 0.65 * plan["target"]:
        return
    gap = plan["total"] - cash
    if gap > 5 or gap <= 0:
        return
    js = area(s, "jokers")
    if any(key(c) in {"j_bull", "j_bootstraps", "j_obelisk", "j_ceremonial"} for c in js):
        return
    options = []
    for i, j in enumerate(js):
        if not usable(j) or key(j) in actor.sold or "sell" + key(j) in actor.invalid or selling(j) < gap:
            continue
        if key(j) in {"j_blueprint", "j_brainstorm", "j_mr_bones", "j_chicot", "j_luchador", "j_invisible"}:
            continue
        remain = js[:i] + js[i + 1 :]
        view = dict(s, jokers=dict(s["jokers"], cards=remain))
        after = actor.panel.sample(view, remain)["proj"]
        if after >= 0.82 * max(1, plan["projection"]):
            options.append((after, selling(j), i))
    if options:
        _, _, i = max(options)
        actor.sold.add(key(js[i]))
        return "sell", dict(joker=i)
