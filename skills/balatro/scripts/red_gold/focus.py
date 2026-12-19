"""Pick a likely future scoring hand from the levels and Joker row in view."""

from engine import area, mod
from scoring import NAMES, PLANETS, jnames


def favoured(s, row=None):
    if s.get("_learned_focus") in NAMES:
        return s["_learned_focus"]
    js = set(jnames(s) if row is None else (q["key"] for q in row))
    scores = {
        "Pair": 4.2 + 2.1 * ("j_duo" in js) + 1.1 * ("j_half" in js) + 1.1 * ("j_card_sharp" in js),
        "Two Pair": 2.7
        + 3.5 * ("j_trousers" in js)
        + 0.8 * ("j_square" in js)
        - 3.6 * ("j_half" in js)
        - 2.4 * ("j_stuntman" in js),
        "High Card": 0.4
        + 1.2 * ("j_baron" in js)
        + 1.4 * ("j_stuntman" in js)
        + 1 * ("j_shoot_the_moon" in js),
        "Three of a Kind": 0.1 + 1.5 * ("j_trio" in js),
        "Straight": 1.0 + 2.6 * ("j_runner" in js) + 2.6 * ("j_shortcut" in js) + 1.5 * ("j_order" in js),
        "Flush": 1.25 + 2.1 * ("j_smeared" in js) + 2 * ("j_tribe" in js) + 1.35 * ("j_ancient" in js),
    }
    for name in scores:
        level = s["hands"][name]
        scores[name] += 0.92 * min(13, level["level"] - 1) + min(
            5.0, (0.36 if "j_supernova" in js else 0.17) * level["played"]
        )
        if name in ("Three of a Kind", "Straight", "Flush"):
            scores[name] -= 3.1 * ("j_stuntman" in js)
        if name in ("Straight", "Flush"):
            scores[name] += 1.45 * ("j_four_fingers" in js) - 2.5 * ("j_half" in js)
    return max(scores, key=scores.get)


def slots(s):
    return max(0, (s.get("consumables") or {}).get("limit", 2) - len(area(s, "consumables")))


def blue_in_stock(s):
    if s.get("unseen") is not None and s.get("state") == "SELECTING_HAND":
        return any(mod(c).get("seal") == "BLUE" for c, _ in s["unseen"])
    return any(mod(c).get("seal") == "BLUE" for c in s.get("composition", [])) or "BLUE" in s.get(
        "treasures", ()
    )


def planet(s):
    return "c_" + PLANETS[favoured(s)]


def finish_kind(s):
    return NAMES.index(favoured(s))
