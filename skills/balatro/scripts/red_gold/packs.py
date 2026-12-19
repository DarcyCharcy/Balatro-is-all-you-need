"""Price booster alternatives with historical frequencies from opened training packs.
No offer's contents are known before an actual purchase. Counts are grouped by
public pack type and size. Mega and jumbo packs keep separate denominators.
"""


from engine import area, mod
from expert import clip
from focus import blue_in_stock, planet
from policy import price, selling
from scoring import jnames
from valuation import CORE


def bucket(k):
    parts = k.split("_")
    if (
        len(parts) < 3
        or parts[0] != "p"
        or parts[1] not in ("buffoon", "celestial", "standard", "spectral", "arcana")
    ):
        return None
    return parts[1] + "_" + parts[2]


def update(counts, trace):
    wait = None
    for q in trace:
        if q["method"] == "buy":
            wait = bucket(q.get("item", ""))
            continue
        if not wait or not q.get("pack_options"):
            continue
        record = counts.setdefault(wait, {"n": 0})
        ops = q["pack_options"]
        record["n"] += 1
        keys = set(c for c, m in ops)
        terms = {
            "blue": ("c_trance" in keys or any(m.get("seal") == "BLUE" for c, m in ops)),
            "purple": ("c_medium" in keys or any(m.get("seal") == "PURPLE" for c, m in ops)),
            "core": any(c.startswith("j_") and c[2:] in CORE and not m.get("rental") for c, m in ops),
            "special": any(
                m.get("edition") in ("HOLO", "FOIL", "POLYCHROME")
                or m.get("enhancement") in ("GLASS", "GOLD", "STEEL")
                for c, m in ops
            ),
        }
        for c in (
            "c_mercury",
            "c_uranus",
            "c_pluto",
            "c_jupiter",
            "c_saturn",
            "c_justice",
            "c_death",
            "c_hermit",
            "c_temperance",
            "c_immolate",
            "c_fool",
            "c_soul",
        ):
            terms[c] = c in keys
        for k, ok in terms.items():
            if ok:
                record[k] = record.get(k, 0) + 1
        wait = None


def digest(counts):
    return {k: dict(v) for k, v in counts.items()}


def bid(s, c, w, prev, weak, urgent, danger, early_short, need_product, fading, final):
    """Expected utility prior to purchase. Extra dollars below $25 require a reason."""
    cat = bucket(c["key"])
    if cat is None:
        return 0, ""
    typ, size = cat.split("_")
    fee = price(c)
    money = s["money"]
    left = money - fee
    if left < 0 and fee > 0:
        return 0, ""
    a = s["ante_num"]
    keys = jnames(s)
    js = area(s, "jokers")
    cap = s["jokers"]["limit"] - len(js)
    stat = w.get("_packs", {}).get(cat, {})
    width = 1 if size == "normal" else 1.6
    multi = size == "mega"

    def prob(k, prior):
        return (stat.get(k, 0) + min(0.98, prior * width) * 44) / (44 + stat.get("n", 0))

    focus = planet(s)
    blue = blue_in_stock(s)
    open_reason = ""
    v = 0.0
    if typ == "buffoon":
        v = (
            5.9 + prob("core", 0.23) * 21 + (3 if cap > 0 else 0) + (2.6 if need_product or fading else 0)
        ) * w["buffoon"]
        if not js:
            v += 7
        if a == 1 and len(js) == 1 and weak > 1.38 and money <= 12:
            v -= 4
        if (
            urgent
            or (a <= 3 and len(js) < 2 and weak < 1.62)
            or (a >= 5 and weak < 1.17 and (fading or need_product))
        ):
            open_reason = "survival"
        if cap <= 0 and not any(
            not mod(j).get("eternal") and mod(j).get("edition") != "NEGATIVE" for j in js
        ):
            v *= 0.15
    elif typ == "arcana":
        # Estimate post-purchase cash. The Fool can copy an income card only
        # if that last used consumable is already publicly known.
        hermit = max(0, min(20, left))
        temp = min(50, sum(selling(j) for j in js))
        income = hermit * prob("c_hermit", 0.135) + temp * prob("c_temperance", 0.135)
        if prev == "c_hermit":
            income += 0.83 * hermit * prob("c_fool", 0.135)
        if prev == "c_temperance":
            income += 0.83 * temp * prob("c_fool", 0.135)
        v = (
            4.4
            + income * 1.4
            + prob("c_justice", 0.135) * (14 if "j_hanging_chad" in keys else 7)
            + prob("c_death", 0.135) * (15 if blue else 3)
        ) * w["tarot"]
        if a >= 7 and not final and income < 2:
            v -= 2
        if danger and money >= 12 and a >= 2:
            open_reason = "survival"
        if left >= 20 and income >= fee + 1.8 and (left >= 23 or a >= 4):
            open_reason = "income"
        if "j_caino" in keys:
            v += 5
            open_reason = "core"
        if "j_fortune_teller" in keys:
            v += 2
    elif typ == "celestial":
        telescope = "v_telescope" in (s.get("used_vouchers") or {})
        pick = prob(focus, 0.345)
        if telescope:
            most = max(s["hands"], key=lambda n: s["hands"][n]["played"])
            from scoring import PLANETS

            if "c_" + PLANETS.get(most, "") == focus and s["hands"][most]["played"] > 0:
                pick = 0.99
        v = (4.3 + 12.5 * pick) * w["planets"]
        if telescope:
            v += 2.8
        if weak < 0.7 and need_product and not telescope:
            v *= 0.56
        if "j_constellation" in keys:
            v += 11
            if left >= 6 or urgent:
                open_reason = "core"
        if (urgent and left >= 10 and not need_product) or (telescope and a >= 3 and left >= 21):
            open_reason = "core"
        if fee == 0:
            v = max(v, 24)
    elif typ in ("standard", "spectral"):
        spectral = typ == "spectral"
        horizon = clip((8 - a) / 4, 0, 1)
        v = 2.3 + (26 if not blue else 14) * prob("blue", 0.135) * horizon
        v += 9 * prob("purple", 0.145) * horizon + 5 * prob("special", 0.1 if spectral else 0.51)
        if spectral:
            v += 4.1 + prob("c_immolate", 0.1) * 17
            if "j_hologram" in keys:
                v += 8
            if danger and a >= 3 and money >= 12:
                open_reason = "survival"
            v *= w["tarot"]
        else:
            v *= w["engine"]
            if "j_hologram" in keys:
                v += 17
                if left >= 5 or urgent:
                    open_reason = "core"
            elif "j_red_card" not in keys:
                if weak < 0.75 or a >= 7 or (a >= 6 and blue and money < 36):
                    return 0, ""
                if not blue and a <= 4 and weak >= 1.2:
                    v += 3.5
                if blue and "j_certificate" in keys:
                    v *= 0.5
                if not blue and a <= 4 and weak > 1.5 and left >= 23 and size != "normal":
                    open_reason = "core"
        if not blue and a <= 5:
            v += 3.0
            if a <= 4 and weak >= 0.92 and not urgent:
                v += 3.2 * w["engine"]
                if left >= 23 and weak > 1.12 and money >= 26 and (size != "normal" or a == 3 or spectral):
                    open_reason = "core"
        elif blue and a <= 5 and not urgent and weak >= 1.15:
            # A second seal increases the chance of seeing at least one per round.
            held = sum(mod(x).get("seal") == "BLUE" for x in s.get("composition", []))
            if held == 1:
                v += 2.6

    if early_short and left >= 7 and typ in ("celestial", "arcana"):
        v = max(v, 9)
        open_reason = "survival"
    if multi:
        v *= 1.25
    if "j_red_card" in keys:
        v = max(v, 11.0 if fee <= 4 else 8.2)
        if left >= 21 or urgent or a >= 6:
            open_reason = "core"
    if "j_hallucination" in keys:
        v += 1.5
    return v, open_reason
