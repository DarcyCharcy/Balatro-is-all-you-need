"""Keep a visible blue seal for a known planet without sacrificing a clear."""

from copy import copy

from focus import blue_in_stock, slots


def save_seals(h, options, selected):
    if (
        h.s["ante_num"] >= 8
        or not slots(h.s)
        or h.dark
        or h.force
        or h.hl < 2
        or h.blind
        in (
            "The Eye",
            "The Mouth",
            "The Needle",
            "The Arm",
            "The Hook",
            "The Manacle",
            "Crimson Heart",
            "The Serpent",
        )
    ):
        return options, selected
    visible = {i for i in h.all if h.seal[i] == "BLUE" and h.ok[i]}
    if not visible or not visible.intersection(selected[3]):
        return options, selected
    if selected[0]:
        retained = [v for v in options if v[0] and visible.difference(v[3]) and v[1] >= selected[1] - 1.0]
        if retained:
            return retained, max(retained)
        return options, selected
    if h.k["j_blackboard"] or h.k["j_raised_fist"]:
        if h.hl >= 3 and h.dl >= 1:
            same = [
                v
                for v in options
                if visible.difference(v[3]) and v[2] >= 0.91 * selected[2] and v[1] >= selected[1] - 1.0
            ]
            if same:
                return same, max(same)
        return options, selected
    # When a card must score this hand, retain the original option. Otherwise
    # compare equally legal lines with a similar score and at least one seal.
    goal = h.gap / max(1, h.hl)
    if selected[2] < goal * 0.83:
        return options, selected
    slack = 0.72 if h.hl >= 3 and h.dl >= 1 else 0.87
    lower = min(selected[2] * slack, goal * 1.20)
    lower = max(lower, goal * (0.85 if h.hl >= 3 else 1.02))
    if h.k["j_card_sharp"] and not h.levels["Pair"]["played_this_round"] and selected[4] == 1:
        retained = [v for v in options if v[4] == 1 and v[2] >= lower and visible.difference(v[3])]
    else:
        retained = [v for v in options if v[2] >= lower and visible.difference(v[3])]
    if retained:
        return retained, max(retained)
    return options, selected


def improve_finish(h, choice, focus):
    """Draw beside a made winner. The original winning cards must remain in hand."""
    covers, _, score, ix, kind = choice
    if not (covers and focus >= 0 and h.hl >= 2 and h.dl and h.remain >= 10 and h.s["ante_num"] <= 7):
        return []
    if h.force or h.dark or h.blind not in ("Small Blind", "Big Blind"):
        return []
    if not any(h.seal[i] == "BLUE" and h.ok[i] for i in h.all) or not slots(h.s):
        return []
    if kind == focus and all(h.seal[i] != "BLUE" for i in ix):
        return []
    if any(
        h.k[name]
        for name in (
            "j_green_joker",
            "j_ramen",
            "j_banner",
            "j_blue_joker",
            "j_raised_fist",
            "j_baron",
            "j_blackboard",
            "j_shoot_the_moon",
            "j_delayed_grat",
            "j_hit_the_road",
            "j_ancient",
            "j_obelisk",
            "j_castle",
        )
    ):
        return []
    if score < h.gap * 1.03:
        return []
    # A guaranteed finish is still available after a side discard. Do not
    # remove a held bonus, edition or the winning cards to chase a level.
    spare = [
        i
        for i in h.all
        if i not in ix
        and h.seal[i] != "BLUE"
        and h.ability[i] not in ("GOLD", "GLASS", "STEEL")
        and not h.ed[i]
    ]
    if not spare:
        return []
    return sorted(spare[:5])


def bank_planet(h, options, selected, focus):
    """Prefer two disjoint, fully visible hands that leave a blue seal.

    No prospective draw is credited. The second hand must remain independently
    available even if all replacements are unhelpful.
    """
    if not (h.hl >= 2 and h.s["ante_num"] < 8 and selected[0] and focus in (0, 1, 2) and h.money >= 12):
        return
    if h.force or h.dark or h.blind not in ("Small Blind", "Big Blind") or h.remain < 8:
        return
    if not slots(h.s):
        return
    safe = {i for i in h.all if h.seal[i] == "BLUE" and h.ok[i]}
    if not safe:
        return
    if selected[4] == focus and safe.difference(selected[3]):
        return
    if any(
        h.k[j]
        for j in (
            "j_ice_cream",
            "j_selzer",
            "j_seltzer",
            "j_baron",
            "j_shoot_the_moon",
            "j_raised_fist",
            "j_blackboard",
            "j_blue_joker",
            "j_obelisk",
            "j_misprint",
            "j_bloodstone",
            "j_loyalty_card",
            "j_vampire",
            "j_ride_the_bus",
            "j_ancient",
        )
    ):
        return
    plays = []
    finishes = []
    for cover, utility, n, ix, kind in options:
        if any(i in safe or h.ability[i] in ("GLASS", "GOLD", "STEEL", "LUCKY") for i in ix):
            continue
        if kind == focus and n > 0 and len(ix) <= 4:
            finishes.append((n, ix))
        if not cover and 0 < n < 0.95 * h.gap:
            plays.append((n, ix))
    if not plays or not finishes:
        return
    margin = 1.20 if h.hl == 2 else 1.083
    best = None
    for n, ix in sorted(plays, reverse=True)[:45]:
        for m, jx in sorted(finishes, reverse=True)[:24]:
            if n + m < margin * h.gap:
                break
            if set(ix).isdisjoint(jx):
                choice = (min((n + m) / h.gap, 1.52) + 0.025 * len(ix), ix)
                if best is None or choice > best:
                    best = choice
                break
    if best:
        return best[1]


def side_floor(h, ix, redraw):
    """Reprice an intact play after discarding other cards.

    Assume redraws have no helpful effects and break Blackboard and Raised
    Fist. Do not assume that any replacement carries a useful seal.
    """
    if not redraw or set(ix).intersection(redraw) or not h.dl:
        return 0
    f = copy(h)
    f.dl -= 1
    f.remain -= len(redraw)
    f.k = h.k.copy()
    f.k["j_raised_fist"] = 0
    f.j = [
        (obj, j, max(0, v - 1) if j == "j_green_joker" else max(1, v - 0.07) if j == "j_ramen" else v, src)
        for obj, j, v, src in h.j
        if j != "j_blackboard"
    ]
    f.ok = h.ok.copy()
    for i in redraw:
        f.ok[i] = False
    return f.final(ix)["score"]


def invest_seal(h, selected, focus):
    if not h.dl or h.remain < 10 or h.hl < 2 or h.dark or h.force or h.s["ante_num"] >= 8 or not slots(h.s):
        return
    if h.blind not in (
        "Small Blind",
        "Big Blind",
        "The Wall",
        "The Manacle",
        "The Plant",
        "The Window",
        "The Club",
        "The Head",
        "The Goad",
    ):
        return
    if any(
        h.k[k]
        for k in (
            "j_misprint",
            "j_loyalty_card",
            "j_ancient",
            "j_obelisk",
            "j_vampire",
            "j_delayed_grat",
            "j_trading",
        )
    ):
        return
    covers, _, score, ix, kind = selected
    blue = {i for i in h.all if h.seal[i] == "BLUE" and h.ok[i]}
    if not blue:
        if not covers or not blue_in_stock(h.s) or h.k["j_green_joker"] or h.k["j_ramen"]:
            return
    elif blue.difference(ix):
        if not covers or kind == focus or h.k["j_green_joker"] or h.k["j_ramen"]:
            return
    elif not covers:
        if h.hl < 3 or h.dl < 2 or score * h.hl < h.gap * 1.24 or h.k["j_green_joker"] or h.k["j_ramen"]:
            return
        if h.blind not in ("Small Blind", "Big Blind"):
            return
    if h.k["j_green_joker"] and (h.dl == 1 or h.s["ante_num"] >= 7):
        return
    spare = [
        i
        for i in h.all
        if i not in ix
        and i not in blue
        and h.ability[i] not in ("STEEL", "GOLD", "GLASS")
        and not h.ed[i]
        and not (h.k["j_baron"] and h.r[i] == 13)
        and not (h.k["j_shoot_the_moon"] and h.r[i] == 12)
    ]
    if not spare:
        return
    spare.sort(key=lambda i: (h.seal[i] != "PURPLE", h.ok[i], h.v[i]))
    side = spare[:5]
    floor = side_floor(h, ix, side)
    if covers:
        if floor < h.gap * 1.035:
            return
    elif floor < max(h.gap / h.hl * 1.15, score * 0.99):
        return
    return sorted(side)
