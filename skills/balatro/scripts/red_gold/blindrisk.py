"""Stress tests from an already-posted boss and the player's own visible card history."""

from math import log
from statistics import mean

import leafrisk
from engine import area, key
from expert import sigmoid
from policy import target_score
from scoring import active

INTERVENE = {
    "The Wall",
    "Violet Vessel",
    "The Water",
    "The Needle",
    "The Flint",
    "The Eye",
    "The Mouth",
    "The Arm",
    "The Pillar",
    "The Plant",
    "The Mark",
    "The Fish",
    "The Manacle",
    "Crimson Heart",
    "Verdant Leaf",
    "The House",
}
FOG = {"The Fish", "The Wheel", "The House", "The Mark"}
GUARD = FOG | {
    "The Plant",
    "The Head",
    "The Club",
    "The Goad",
    "The Window",
    "The Water",
    "The Manacle",
    "The Arm",
    "The Psychic",
    "Crimson Heart",
    "Verdant Leaf",
    "The Needle",
    "The Mouth",
    "The Pillar",
    "Amber Acorn",
    "The Flint",
    "The Eye",
}


def stressed(panel, s, row, score, blind, keys):
    if blind == "Verdant Leaf" and row:
        return leafrisk.shop(panel, s, row)
    if blind == "Crimson Heart" and row:
        # Simulate one joker being disabled at a time. The position actually
        # disabled is unknown until the game visibly marks it on a later hand.
        points = []
        for i, j in enumerate(row):
            if not active(j):
                continue
            js = list(row)
            js[i] = dict(j, state={"debuff": True})
            points.append(panel.sample(s, js)["proj"])
        if points:
            return mean(points) * 0.88 + min(points) * 0.12
    if blind == "Amber Acorn":
        copy = sum(v in keys for v in ("j_blueprint", "j_brainstorm"))
        flat = sum(
            v in keys
            for v in (
                "j_green_joker",
                "j_half",
                "j_supernova",
                "j_abstract",
                "j_ride_the_bus",
                "j_red_card",
                "j_mystic_summit",
                "j_trousers",
                "j_fortune_teller",
            )
        )
        product = sum(
            v in keys
            for v in (
                "j_hologram",
                "j_constellation",
                "j_blackboard",
                "j_duo",
                "j_seeing_double",
                "j_card_sharp",
                "j_cavendish",
                "j_baseball",
            )
        )
        return score["proj"] * (0.83**copy) * (0.83 if flat and product else 1.0)
    if blind == "The Pillar":
        disabled = s.get("pillar_marks", [])
        full = s.get("composition", [])
        if full and disabled:
            marks = set(disabled)
            stock = [dict(c, state={"debuff": True}) if i in marks else c for i, c in enumerate(full)]
            scene = dict(s, _situation=blind, composition=stock)
            return panel.sample(scene, row)["proj"]
    if blind in FOG:
        face = sum(
            v in keys
            for v in (
                "j_photograph",
                "j_scholar",
                "j_smiley",
                "j_scary_face",
                "j_sock_and_buskin",
                "j_triboulet",
                "j_baron",
            )
        )
        factor = {
            "The House": 0.92,
            "The Fish": 0.84,
            "The Wheel": 0.93,
            "The Mark": 0.88,
        }[blind]
        if blind == "The Mark":
            factor *= 0.87 ** min(2, face)
        if "j_burglar" in keys and blind != "The Mark":
            factor *= 0.85
        return score["proj"] * factor
    return None


def prudence(panel, s, row, normal, p):
    if s["blinds"]["big"].get("status") not in ("DEFEATED", "SKIPPED"):
        return p
    b = s["blinds"]["boss"]["name"]
    if b not in GUARD or any(
        active(c)
        and (
            key(c) == "j_chicot"
            or (
                key(c) == "j_luchador" and b in INTERVENE and not (c.get("modifier") or {}).get("eternal")
            )
        )
        for c in row
    ):
        return p
    ratio = panel.upcoming(s, row, normal) / max(1, target_score(s))
    arms = {key(c) for c in area(s, "consumables")}
    if "c_justice" in arms:
        ratio *= 1.53 if b == "The Needle" else 1.2
    if "c_chariot" in arms:
        ratio *= 1.23
    if any(key(c) == "j_mr_bones" and active(c) for c in row):
        ratio *= 3.65
    baseline = (
        0.12
        if b == "The Needle"
        else 1.36
        if b in ("The Mark", "The Fish", "The Mouth", "Crimson Heart")
        else 1.68
    )
    lower = sigmoid(baseline + 3.85 * log(max(0.04, ratio)))
    return min(p, 0.14 * p + 0.86 * lower)
