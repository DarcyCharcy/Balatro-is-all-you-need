"""Use visible consumables with an immediate, counterfactual scoring comparison."""

from itertools import combinations

from engine import area, current, flags, mod
from inventory import ENH, SUIT
from sampling import probe
from scoring import Hand, jnames, suit

PLAYABLE = {
    "c_justice",
    "c_chariot",
    "c_heirophant",
    "c_empress",
    "c_strength",
    "c_lovers",
    "c_tower",
    *SUIT,
}


def improve_targets(s, n, fallback, allowed=None):
    if s["state"] != "SELECTING_HAND" or n not in PLAYABLE or not fallback:
        return fallback
    hand = area(s, "hand")
    if len(hand) > 11 or "j_four_fingers" in jnames(s) or any(flags(c).get("hidden") for c in hand):
        return fallback
    h = Hand(s)
    if not h.gap:
        return []
    eligible = [i for i in h.all if h.ok[i] and not flags(hand[i]).get("forced") and h.r[i]]
    if allowed is not None:
        eligible = [i for i in eligible if i in allowed]
    max_n = 1
    if n in SUIT:
        max_n = 3
        eligible = [i for i in eligible if suit(hand[i]) != SUIT[n]]
    if n in ("c_empress", "c_strength", "c_heirophant"):
        max_n = 2
    if n in ENH:
        fresh = [i for i in eligible if not h.ability[i] or h.ability[i] in ("LUCKY", "WILD")]
        if fresh:
            eligible = fresh
        if n in ("c_chariot", "c_justice"):
            eligible = [i for i in eligible if h.ability[i] not in ("GLASS", "STEEL", "GOLD")]
    if not eligible:
        return []
    now = probe(h)
    boss = s["blinds"]["boss"]["name"]
    need = h.gap / max(1, h.hl)
    future = (
        boss in ("The Needle", "The Wall", "Violet Vessel", "The Flint", "Crimson Heart")
        and current(s).get("type") != "BOSS"
    )
    pressure = now / max(1, need)
    if n in ("c_justice", "c_chariot") and future and h.hl > 1 and pressure > 1.22 and s["ante_num"] >= 4:
        return []
    if n == "c_justice" and now >= h.gap and (s["ante_num"] < 8 or current(s).get("type") != "BOSS"):
        return []
    if (
        n == "c_justice"
        and h.hl >= 3
        and pressure >= 1.72
        and current(s).get("type") != "BOSS"
        and len(area(s, "consumables")) < 2
    ):
        return []
    if n in SUIT and h.dl > 0 and h.hl > 1 and now >= h.gap and s["ante_num"] >= 5:
        return []
    best = None
    for width in range(min(max_n, len(eligible)), 0, -1):
        for indices in combinations(eligible, width):
            pool = hand.copy()
            merit = 0.0
            for i in indices:
                c = hand[i]
                mood = dict(mod(c))
                v = dict(c["value"])
                if n in SUIT:
                    v["suit"] = SUIT[n]
                elif n == "c_strength":
                    ranks = "23456789TJQKA"
                    v["rank"] = ranks[(ranks.index(v["rank"]) + 1) % 13]
                else:
                    mood["enhancement"] = ENH[n]
                pool[i] = dict(c, value=v, modifier=mood)
                merit += 1.0 + 0.25 * (i in fallback) + 0.18 * h.face[i] + 0.60 * (h.seal[i] == "RED")
                if n == "c_chariot":
                    merit += 0.9 * ("S" in h.match[i] or "C" in h.match[i]) * h.k["j_blackboard"]
                if n == "c_justice" and h.k["j_photograph"] and h.face[i]:
                    merit += 1.0
            predicted = probe(Hand(dict(s, hand={"cards": pool})))
            obj = (
                int(predicted >= h.gap),
                min(h.gap, predicted) + merit * max(2.0, now * 0.005),
                predicted,
                indices,
            )
            if best is None or obj > best:
                best = obj
    if not best:
        return fallback
    raw = best[2]
    if n in SUIT and h.dl > 0 and raw < now * 1.20 and s["ante_num"] >= 3:
        return []
    if n in ("c_justice", "c_chariot") and h.hl == 1 and h.dl > 0 and raw < h.gap and now < h.gap:
        # Keep the actual consumable while looking for a stronger hand.
        # If an upgrade can clear the blind now it is still used immediately.
        return []
    if n == "c_justice" and h.hl > 1 and h.dl > 0 and raw < need * 0.78 and raw < h.gap:
        return []
    if n in ("c_justice", "c_chariot") and raw <= now and h.hl > 1 and s["ante_num"] >= 4:
        return []
    return list(best[3])
