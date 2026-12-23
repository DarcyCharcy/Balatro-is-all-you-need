"""R35. Transitions for batches of synthetic offers, based on old public observations.
Random samples are conditional possibilities. The evaluator does not receive a game
handle, quest seed, save data, or any list of future items.
"""

import random
import re
from functools import lru_cache

import focus
import levels
import scoring
from action33 import AREAS, legal, preliminary, what
from engine import area, desc, mod
from inventory import ENH, SEAL, SUIT, plain
from paths40 import MODELS, canonical, load, sha
from policy import capacity, potential, price, rent, selling, usable
from scoring import active
from sim34 import VICTORY, row_change, weights34


def family(key):
    return key.split("_")[1] if key.startswith("p_") else "unknown"


@lru_cache(None)
def catalogue():
    return load(MODELS / "pools35.json.gz")


def remaining(s, zone, remove):
    return dict(s[zone], cards=[c for i, c in enumerate(area(s, zone)) if i != remove])


def scale(s, key, extra):
    old = area(s, "jokers")
    if not any(x["key"] == key for x in old):
        return s
    return row_change(
        s,
        [
            dict(x, forecast_scale=max(0.0, scoring.currently(x) + extra))
            if x["key"] == key and active(x)
            else x
            for x in old
        ],
    )


def pay(s, a):
    cash = s["money"] + a.get("credit", 0) - a.get("cost", 0)
    assert cash >= 0 or cash >= s["money"]
    y = dict(s, money=cash)
    if "sell" in a:
        y = dict(y, jokers=remaining(s, "jokers", a["sell"]))
        y = scale(y, "j_campfire", 0.25)
    if "slot" in a:
        z = AREAS[a["slot"]]
        y[z] = remaining(s, z, a["index"])
    if a["op"] == "reroll":
        v = s["used_vouchers"]
        base = max(1, 5 - 2 * ("v_reroll_surplus" in v) - 2 * ("v_reroll_glut" in v))
        y["round"] = dict(s["round"], reroll_cost=base if a["cost"] == 0 else a["cost"] + 1)
        y = scale(y, "j_flash", 2)
    return y


def add_joker(s, c, free=False):
    negative = mod(c).get("edition") == "NEGATIVE"
    if capacity(s) <= 0 and not negative:
        return None
    owned = dict(c, cost=dict(c.get("cost", {}), sell=max(1, price(c) // 2) if c.get("cost") else 1))
    return dict(
        s, jokers=dict(cards=area(s, "jokers") + [owned], limit=s["jokers"]["limit"] + int(negative))
    )


def redeem(s, k):
    st = dict(s, used_vouchers=dict(s.get("used_vouchers", {}), **{k: 1}))
    if k == "v_antimatter":
        st["jokers"] = dict(st["jokers"], limit=st["jokers"]["limit"] + 1)
    if k in ("v_reroll_surplus", "v_reroll_glut") and s["round"]["reroll_cost"]:
        st["round"] = dict(s["round"], reroll_cost=max(1, s["round"]["reroll_cost"] - 2))
    if k in ("v_hieroglyph", "v_petroglyph") and s["ante_num"] > 1:
        # Preserve displayed boss and which blinds are already gone.
        a = s["ante_num"]
        st["ante_num"] = a - 1
        ratio = VICTORY[a - 1] / VICTORY[a]
        st["blinds"] = {
            z: dict(b, score=max(1, round(b["score"] * ratio))) for z, b in st["blinds"].items()
        }
    if k == "v_crystal_ball":
        st["consumables"] = dict(s["consumables"], limit=s["consumables"]["limit"] + 1)
    return st


def apply_card(s, k, rng):
    if k in levels.BY_ITEM:
        hand = levels.BY_ITEM[k]
        new, row = levels.scenario(s, hand)
        return row_change(new, row)
    if k.startswith("v_"):
        return redeem(s, k)
    if k == "c_hermit":
        return dict(s, money=s["money"] + min(20, max(0, s["money"])))
    if k == "c_temperance":
        return dict(s, money=s["money"] + min(50, sum(selling(j) for j in area(s, "jokers"))))
    if k in ("c_judgement", "c_wraith") and capacity(s) > 0:
        eligible = [
            q
            for q in catalogue()["offers"]
            if q.startswith("j_")
            and q not in {z["key"] for z in area(s, "jokers")}
            and (k != "c_wraith" or catalogue()["offers"][q][0].get("rarity") == 3)
        ]
        if eligible:
            z = rng.choice(eligible)
            j = dict(rng.choice(catalogue()["offers"][z]), modifier={})
            st = add_joker(s, j)
            if st:
                return dict(st, money=0 if k == "c_wraith" else s["money"])
    if k == "c_black_hole":
        st = s
        for h in scoring.NAMES:
            st, _ = levels.scenario(st, h)
        return st
    if k in ENH or k in SEAL or k in SUIT or k in ("c_death", "c_hanged_man", "c_cryptid"):
        deck = list(s["composition"])
        if len(deck) < 8:
            return s
        # One draw of an unknown future hand, not the engine's draw pile.
        seen = rng.sample(range(len(deck)), min(8, len(deck)))

        def worth(i):
            c = deck[i]
            m = mod(c)
            return (
                10 * (m.get("seal") == "BLUE")
                + 3 * bool(m.get("seal"))
                + 4 * bool(m.get("enhancement"))
                + 5 * bool(m.get("edition"))
                + scoring.val(scoring.rank(c)) / 10
            )

        order = sorted(seen, key=worth)
        if k == "c_death":
            deck[order[0]] = deck[order[-1]]
        elif k == "c_hanged_man" and len(deck) > 18:
            deck = [c for i, c in enumerate(deck) if i not in order[:2]]
        elif k == "c_cryptid" and len(deck) <= 90:
            deck += 2 * [deck[order[-1]]]
        elif k in ENH or k in SEAL or k in SUIT:
            many = 3 if k in SUIT else 2 if k in ("c_empress", "c_heirophant", "c_magician") else 1
            for i in sorted(
                seen,
                key=lambda i: (-bool(mod(deck[i]).get("enhancement")), scoring.rank(deck[i])),
                reverse=True,
            )[:many]:
                c = deck[i]
                old = mod(c)
                if k in ENH:
                    deck[i] = dict(c, modifier=dict(old, enhancement=ENH[k]))
                if k in SEAL:
                    deck[i] = dict(c, modifier=dict(old, seal=SEAL[k]))
                if k in SUIT:
                    st = SUIT[k]
                    deck[i] = dict(
                        c, key=st + "_" + c["value"]["rank"], value=dict(c["value"], suit=st)
                    )
        return dict(s, composition=deck)
    # Effects which require unavailable choices or text stay neutral in the lookahead.
    return s


def settle(s, a, rng):
    if a["op"] == "next_round":
        return s
    y = pay(s, a)
    if a["name"].startswith("j_"):
        result = add_joker(y, what(s, a))
        if result is None:
            raise ValueError(("no slot", a))
        return result
    if a["name"].startswith("c_") or a["name"].startswith("v_"):
        return apply_card(y, a["name"], rng)
    return y


def update_shelf(s, rng):
    m = catalogue()["rolls"][str(max(0, min(3, (s["ante_num"] - 1) // 2)))]
    banned = {z["key"] for z in area(s, "jokers") + area(s, "consumables")}
    if "j_showman" in banned:
        banned = set()
    visible = []
    width = max(2, min(4, s["shop"].get("limit", 2)))
    for _ in range(8):
        for x in rng.choice(m):
            if x["key"] in banned:
                continue
            visible.append(x)
            if len(visible) >= width:
                break
            banned.add(x["key"])
        if len(visible) >= width:
            break
    return dict(s, shop=dict(s["shop"], cards=visible))


def booster(s, offer, rng):
    k = offer["key"]
    f = family(k)
    sel = re.search(r"Choose (\d+) of up to (\d+)", desc(offer))
    n = (2 if f in ("buffoon", "spectral") else 3) + 2 * int("jumbo" in k or "mega" in k)
    n = int(sel.group(2)) if sel else n
    count = int(sel.group(1)) if sel else 2 if "mega" in k else 1
    pools = catalogue()["packs"]
    g = f + ":" + str(n)
    if g not in pools:
        return [], 0
    picks = list(rng.choice(pools[g]))
    avoid = {z["key"] for z in area(s, "jokers") + area(s, "consumables")}
    if "j_showman" not in avoid:
        for _ in range(4):
            if all(t[0] not in avoid for t in picks):
                break
            picks = list(rng.choice(pools[g]))
        picks = [p for p in picks if p[0] not in avoid]
    if f == "celestial" and "v_telescope" in s["used_vouchers"]:
        most = max(scoring.NAMES, key=lambda h: (s["hands"][h]["played"], -s["hands"][h]["order"]))
        p = "c_" + scoring.PLANETS[most]
        if not any(t[0] == p for t in picks):
            picks = [(p, {})] + picks[1:]
    return picks, count


def standard_card(k, m):
    if len(k) != 3 or k[0] not in scoring.SUITS or k[-1] not in scoring.RANK[2:]:
        return None
    c = plain(k[-1], k[0])
    c["modifier"] = dict(m)
    return c


def pack_priority(s, k, m):
    if k.startswith("j_"):
        c = pack_joker(k, m)
        return potential(c, s, weights34()) - 0.65 * rent(c)
    if k in levels.BY_ITEM:
        h = levels.BY_ITEM[k]
        u = s["hands"][h]
        return 6 * (h == focus.favoured(s)) + 0.33 * min(10, u["played"]) + 0.07 * u["level"]
    if not k.startswith("c_"):
        return (
            12 * (m.get("seal") == "BLUE")
            + 4 * bool(m.get("edition"))
            + 3 * (m.get("seal") == "PURPLE")
            + int(bool(m.get("enhancement")))
        )
    if k in ("c_hermit", "c_temperance"):
        return 5
    if k in ("c_black_hole", "c_soul", "c_trance"):
        return 12
    if k == "c_judgement" and capacity(s) > 0:
        return 6
    return 2 if k in ENH or k in SEAL or k in ("c_death", "c_hanged_man") else 0.0


def pack_joker(k, m):
    q = catalogue()["offers"].get(k)
    return dict(
        q[0] if q else dict(key=k, set="JOKER", rarity=1, cost=dict(buy=4, sell=2)), modifier=dict(m)
    )


def pack_states(s, offer, rng, prune=2):
    choices, count = booster(s, offer, rng)

    # The pack is only observed in this chance child. A choice can now depend on it.
    def expand(y, k, m):
        if k.startswith("j_"):
            c = pack_joker(k, m)
            added = add_joker(y, c)
            if added:
                return [added]
            opts = []
            for j, z in enumerate(area(y, "jokers")):
                if (
                    not usable(z)
                    or mod(z).get("edition") == "NEGATIVE"
                    or z["key"] == "j_invisible"
                    and scoring.currently(z) == 2
                ):
                    continue
                q = dict(y, jokers=remaining(y, "jokers", j), money=y["money"] + selling(z))
                ns = add_joker(q, c)
                if ns:
                    opts.append((potential(z, y, weights34()) - rent(z), ns))
            return [r[1] for r in sorted(opts, key=lambda v: v[0])[:prune]]
        if k.startswith("c_"):
            return [apply_card(y, k, rng)]
        c = standard_card(k, m)
        if c and len(y["composition"]) < 95:
            return [scale(dict(y, composition=y["composition"] + [c]), "j_hologram", 0.25)]
        return []

    ranked = sorted(choices, key=lambda z: -pack_priority(s, *z))
    leaves = [scale(s, "j_red_card", 3)]
    for idx, (k, m) in enumerate(ranked[:prune]):
        for y in expand(s, k, m):
            if count > 1:
                extras = next((expand(y, *item) for j, item in enumerate(ranked) if j != idx), [])
                if extras:
                    leaves.extend(extras[:1])
            leaves.append(y)
    return leaves


def deterministic_buys(s, cap=2, used=()):
    plans = legal(s, blocked=used)
    good = [x for x in plans if x["op"] in ("buy", "swap") and x.get("slot") != "pack"]
    good.sort(key=lambda a: -preliminary(s, a, weights34()))
    return good[:cap]


def salt_for(s, depth=0):
    # Same public shop = same proposals even if runtime run IDs differ.
    x = [
        s["ante_num"],
        s["round_num"],
        s["blinds"]["boss"]["name"],
        s["round"]["reroll_cost"],
        sorted(j["key"] for j in area(s, "shop")),
        depth,
    ]
    return int(sha(canonical(x))[:15], 16)


def branches(s, a, count=6, depth=0, prune=2):
    uncertain = a["op"] == "reroll" or a.get("slot") == "pack"
    n = count if uncertain else 1
    seed = salt_for(s, depth)
    for i in range(n):
        rng = random.Random(seed + 7919 * i)
        paid = settle(s, a, rng)
        if a["op"] == "reroll":
            root = update_shelf(paid, rng)
            opts = deterministic_buys(root, prune)
            yield [root] + [settle(root, b, rng) for b in opts]
        elif a.get("slot") == "pack":
            yield pack_states(paid, what(s, a), rng, prune)
        else:
            yield [paid]
