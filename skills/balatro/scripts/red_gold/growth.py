"""Use spare hands for permanent scaling when a second legal line covers the blind."""

from engine import area
from focus import blue_in_stock, finish_kind, slots
from scoring import NAMES, named_hand, named_rank, named_suit


def farm(h, options, w):
    k = h.k
    if (
        h.hl <= 1
        or h.dark
        or h.force
        or h.s["ante_num"] >= 8
        or h.blind
        in (
            "The Hook",
            "The Tooth",
            "The Ox",
            "The Eye",
            "The Arm",
            "The Mouth",
            "The Flint",
            "The Fish",
            "The Mark",
            "The Serpent",
            "Cerulean Bell",
            "Crimson Heart",
            "The Wheel",
            "The Needle",
        )
    ):
        return
    if k["j_ice_cream"] and h.s["ante_num"] < 3 and not k["j_square"]:
        return
    if k["j_selzer"] or k["j_seltzer"] or k["j_obelisk"]:
        return
    money = h.money
    a = h.s["ante_num"]
    earning = bool(
        k["j_business"] or k["j_rough_gem"] or k["j_ticket"] or "GOLD" in h.seal or k["j_vagabond"]
    )
    anygrowth = any(
        k[j]
        for j in (
            "j_square",
            "j_green_joker",
            "j_ride_the_bus",
            "j_trousers",
            "j_supernova",
            "j_wee",
            "j_runner",
            "j_hiker",
            "j_space",
            "j_todo_list",
        )
    )
    # A spare hand can also search for a known seal. Only spend it when
    # a disjoint scoring line is retained, with headroom for held effects.
    find_blue = bool(
        a <= 6
        and slots(h.s)
        and "BLUE" not in h.seal
        and blue_in_stock(h.s)
        and h.remain > 11
        and money >= 13
        and not k["j_blackboard"]
        and not k["j_raised_fist"]
        and not k["j_ice_cream"]
    )
    if not anygrowth and not earning and not find_blue:
        return
    if a >= 7 and not earning:
        return
    # Extra draws can turn off these held-card abilities. Only trust substantial headroom.
    margin = 1.06 + (1.8 if k["j_blackboard"] else 0) + (0.6 if k["j_raised_fist"] else 0)
    main = finish_kind(h.s) if k["j_supernova"] or k["j_space"] else -1
    good = []
    weak = []
    for covers, utility, n, ix, kind in options:
        if covers:
            good.append((n, ix))
            continue
        if n < 1:
            continue
        if any(
            h.ability[i] in ("GOLD", "STEEL", "GLASS")
            or h.seal[i] in ("BLUE", "PURPLE")
            or (k["j_baron"] and h.r[i] == 13)
            or (k["j_shoot_the_moon"] and h.r[i] == 12)
            for i in ix
        ):
            continue
        _, sc = h.classify(ix)
        face = sum(h.face[i] and h.ok[i] for i in sc)
        if face and k["j_ride_the_bus"]:
            continue
        g = (
            1.55 * (len(ix) == 4) * k["j_square"]
            + 1.45 * (kind in (2, 6, 10)) * k["j_trousers"]
            + 1.4 * (kind in (4, 8)) * k["j_runner"]
        )
        g += 1.0 * k["j_green_joker"] + 1.1 * k["j_ride_the_bus"]
        g += (
            (1.3 if kind == main else 0.36)
            * k["j_supernova"]
            * (kind in (0, 1, 2) or h.levels[NAMES[kind]]["played"] > 3)
        )
        g += sum((1.5 * (h.r[i] == 2) * k["j_wee"] + 0.17 * k["j_hiker"]) for i in sc)
        if k["j_space"] and (kind == 1 or h.levels[NAMES[kind]]["level"] > 2):
            g += (0.95 if main == kind else 0.48) * k["j_space"] * (1 + k["j_oops"])
        if find_blue:
            g += 0.38 * len(ix)
        g *= w["growth"]
        e = 0.0
        if k["j_todo_list"] and any(
            named_hand(j) == NAMES[kind] for _, name, _, j in h.j if name == "j_todo_list"
        ):
            e += 3.8
        if k["j_vagabond"] and money <= 4 and len(area(h.s, "consumables")) < h.s["consumables"]["limit"]:
            e += 2.0
        for pos, i in enumerate(sc):
            if not h.ok[i]:
                continue
            times = h.reacts[i][3] + (2 * k["j_hanging_chad"] if pos == 0 else 0)
            e += times * (
                3 * (h.seal[i] == "GOLD")
                + k["j_business"] * h.face[i]
                + k["j_rough_gem"] * ("D" in h.match[i])
            )
        if g + e < 0.5:
            continue
        gain = (
            g * (1.0 if a <= 5 else 0.72)
            + e * 0.67 * w["cash_hand"]
            - (0.95 if money < 10 else 0.73 if money < 20 else 0.52)
        )
        if gain <= 0:
            continue
        weak.append((gain + 0.1 * n / max(1, h.gap), n, ix))
    if not weak:
        return
    good.sort(reverse=True)
    weak.sort(reverse=True)
    for value, n, ix in weak:
        hold = set(ix)
        for big, jx in good:
            if n + big / margin < h.gap:
                break
            if hold.isdisjoint(jx):
                return ix
    return None


def use_sides(h, ix, w, win):
    k = h.k
    if (
        h.dl <= 0
        or h.dark
        or h.force
        or h.blind
        in (
            "The Mouth",
            "The Eye",
            "The Needle",
            "The Hook",
            "The Mark",
            "The House",
            "The Wheel",
            "The Serpent",
        )
    ):
        return
    if h.s["ante_num"] >= 8:
        return
    blue = bool("BLUE" not in h.seal and slots(h.s) and blue_in_stock(h.s))
    if (
        k["j_green_joker"]
        or k["j_banner"]
        or k["j_ramen"]
        or k["j_delayed_grat"]
        or k["j_raised_fist"]
        or k["j_blackboard"]
        or k["j_baron"]
        or k["j_shoot_the_moon"]
    ):
        if not (blue and win and h.hl >= 2 and h.remain > 10) or (k["j_green_joker"] and h.dl < 2):
            return
        margin = (
            1.15
            + 2.0 * bool(k["j_blackboard"])
            + 0.7 * bool(k["j_raised_fist"])
            + 0.5 * bool(k["j_banner"])
            + 0.25 * bool(k["j_green_joker"])
        )
        if h.final(ix)["score"] < h.gap * margin:
            return
    wanted = {named_rank(j) for _, name, v, j in h.j if name == "j_mail"}
    castle = {named_suit(j) for _, name, v, j in h.j if name == "j_castle"}
    stash = h.s.get("treasures") or set()
    chase = bool(blue or "PURPLE" in stash or "GOLD" in stash and "GOLD" not in h.ability)
    interested = castle or wanted or k["j_yorick"] or k["j_faceless"] or chase or k["j_hit_the_road"]
    keep = set(ix)
    if (
        blue
        and not win
        and h.dl >= 2
        and h.hl >= 2
        and h.remain >= 15
        and h.blind in ("Big Blind", "Small Blind")
        and not any(
            k[j]
            for j in (
                "j_square",
                "j_green_joker",
                "j_banner",
                "j_raised_fist",
                "j_blackboard",
                "j_baron",
                "j_ramen",
                "j_blue_joker",
                "j_shoot_the_moon",
                "j_delayed_grat",
                "j_obelisk",
            )
        )
    ):
        # Draw around the intact scoring cards while there is a spare
        # discard. The full winning play is re-evaluated after every draw.
        scoring = set(h.classify(ix)[1])
        eligible = [
            i
            for i in h.all
            if i not in scoring
            and h.seal[i] != "BLUE"
            and h.ability[i] not in ("GOLD", "STEEL", "GLASS")
            and not h.ed[i]
        ]
        if eligible:
            eligible.sort(key=lambda i: (h.seal[i] != "PURPLE", h.r[i] not in wanted, h.v[i]))
            return sorted(eligible[:5])

    def value(i):
        if (
            i in keep
            or not h.ok[i]
            or h.ability[i] in ("STEEL", "GOLD", "GLASS")
            or h.seal[i] == "BLUE"
            or (k["j_baron"] and h.r[i] == 13)
            or (k["j_shoot_the_moon"] and h.r[i] == 12)
        ):
            return -1
        return (
            8 * int(h.r[i] in wanted)
            + 5 * int(h.seal[i] == "PURPLE")
            + 6 * k["j_hit_the_road"] * (h.r[i] == 11)
            + 2 * bool(h.match[i] & castle)
            + k["j_yorick"]
            + k["j_faceless"] * h.face[i]
            + 0.1 * (not bool(h.ability[i] or h.ed[i] or h.seal[i]))
        )

    eligible = sorted((i for i in h.all if value(i) > 0), key=value, reverse=True)[:5]
    result = [i for i in eligible if value(i) > 0.5]
    if k["j_faceless"] and sum(h.face[i] for i in result) < 3 and not any(value(i) > 1.5 for i in result):
        result = []
    if (
        win
        and interested
        and not result
        and (wanted or castle or k["j_yorick"] or chase)
        and (h.dl >= 2 or chase)
        and h.remain > 13
    ):
        result = eligible
    if result:
        return sorted(result)


def mouth_choice(h, candidates, selected):
    """Prefer an attainable repeated hand when the boss locks in the first type."""
    covers, utility, n, ix, kind = selected
    if covers or h.hl == 1 or h.blind != "The Mouth" or h.prior:
        return None
    if h.hl == 2 and kind >= 3 and n >= h.gap * 0.86:
        return None
    rows = {}
    for t in candidates:
        if t[4] not in rows or t > rows[t[4]]:
            rows[t[4]] = t
    # Lower probabilities correspond to expending more draws to make the same type.
    rates = [1.0, 0.96, 0.66, 0.34, 0.37, 0.50, 0.10, 0.03, 0.01, 0.01, 0.01, 0.01]
    if h.k["j_smeared"] or h.k["j_four_fingers"]:
        rates[5] = 0.87
    if h.k["j_shortcut"] or h.k["j_four_fingers"]:
        rates[4] = 0.72
    if h.n <= 6:
        rates[1] = 0.78
        rates[2] = 0.42
        rates[5] = 0.22
        rates[4] = 0.22

    def projected(t):
        c, u, n, ix, k = t
        factor = 1 + rates[k] * (h.hl - 1) * (2.6 if h.k["j_card_sharp"] else 1.0)
        return n * factor * (1.1 if k <= 1 else 1.0)

    best = max(rows.values(), key=projected)
    if (
        not rows.get(1)
        and h.dl > 0
        and projected(best) < h.gap * 0.95
        and (
            best[4] >= 3
            or h.k["j_duo"]
            or h.k["j_jolly"]
            or h.levels["Pair"]["level"] > h.levels["High Card"]["level"]
            or projected(best) < h.gap * 0.58
        )
    ):
        return "seek_pair"
    return best
