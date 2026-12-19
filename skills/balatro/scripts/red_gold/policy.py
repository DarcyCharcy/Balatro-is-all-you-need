"""Red/Gold decision policy. All learned coefficients act on observations available before an action."""

import math
from collections import Counter, defaultdict

import chance
import heart
import holding
import hook
from continuation import continuation
from copyplay import applied_order
from engine import area, current, flags, mod
from focus import blue_in_stock, finish_kind, planet, slots
from growth import farm, mouth_choice, use_sides
from runout import cycle, reconsider
from sampling import advice, sample
from scoring import (
    FACES,
    NAMES,
    PLANETS,
    SCORE_SUITS,
    SUITS,
    Hand,
    active,
    currently,
    jnames,
    named_hand,
    rank,
    subsets,
    suit,
    val,
)
from seals import bank_planet, improve_finish, invest_seal, save_seals
from uncertain import fallback

# Center, perturbation scale, allowed min/max. Values are controls, not probabilities.
SPEC = {
    "discard": (1.0, 0.20, 0.36, 1.9),
    "flush": (1.0, 0.26, 0.36, 2.3),
    "straight": (1.0, 0.26, 0.28, 2.1),
    "pairs": (1.0, 0.24, 0.4, 2.2),
    "cash_hand": (1.0, 0.28, 0.1, 2.4),
    "growth": (1.0, 0.28, 0.2, 2.3),
    "play_speed": (1.0, 0.21, 0.25, 1.85),
    "discard_cost": (1.0, 0.23, 0.2, 2.3),
    "risk": (1.0, 0.18, 0.50, 1.85),
    "tag": (1.0, 0.25, 0.15, 2.45),
    "chips": (1.0, 0.21, 0.35, 2.5),
    "flat": (1.0, 0.18, 0.45, 2.1),
    "product": (1.0, 0.22, 0.48, 2.5),
    "scaling": (1.0, 0.23, 0.25, 2.4),
    "engine": (1.0, 0.22, 0.35, 2.4),
    "economy": (1.0, 0.26, 0.15, 2.25),
    "eternal": (1.0, 0.24, 0.25, 2.75),
    "rental": (1.0, 0.29, 0.2, 2.5),
    "temporary": (1.0, 0.23, 0.22, 2.1),
    "price": (1.0, 0.24, 0.18, 2.3),
    "upgrade": (1.0, 0.22, 0.22, 2.2),
    "reroll": (1.0, 0.28, 0.12, 2.55),
    "planets": (1.0, 0.25, 0.15, 2.4),
    "tarot": (1.0, 0.28, 0.1, 2.4),
    "buffoon": (1.0, 0.23, 0.25, 2.2),
    "planet_pair": (1.0, 0.2, 0.4, 2.5),
    "planet_flush": (1.0, 0.22, 0.38, 2.5),
    "faces": (1.0, 0.22, 0.35, 2.3),
    "steel": (1.0, 0.28, 0.17, 2.6),
    "glass": (1.0, 0.22, 0.32, 2.3),
}
SPEC.update(
    {
        "cash_floor": (1.0, 0.24, 0.30, 2.0),
        "skip_risk": (1.0, 0.30, 0.35, 2.2),
        "roll_search": (1.0, 0.30, 0.25, 2.2),
        "roll_fee": (1.0, 0.24, 0.38, 2.15),
        "hand_return": (1.0, 0.22, 0.40, 1.90),
        "roll_impact": (1.0, 0.34, 0.0, 2.50),
        "liquid_risk": (1.0, 0.35, 0.0, 2.40),
        "follow_roll": (1.0, 0.32, 0.0, 1.52),
        "future_cash": (1.0, 0.33, 0.0, 2.0),
        "future_hand": (1.0, 0.32, 0.0, 1.55),
        "value_buy": (1.0, 0.41, 0.0, 2.25),
        "value_search": (1.0, 0.46, 0.0, 2.4),
        "deferred_cost": (1.0, 0.42, 0.0, 2.65),
        "pack_cash": (1.0, 0.38, 0.0, 2.4),
        "level_response": (1.0, 0.43, 0.0, 1.8),
        "level_feedback": (1.0, 0.38, 0.0, 1.7),
        "stacked_levels": (1.0, 0.36, 0.0, 1.9),
        "seal_response": (1.0, 0.42, 0.0, 2.1),
    }
)
START = {k: v[0] for k, v in SPEC.items()}


def act(name, **p):
    return name, p


def cash(s):
    return int(s.get("money", 0))


def capacity(s, z="jokers"):
    return s[z]["limit"] - len(area(s, z))


def edition(c):
    return mod(c).get("edition")


def selling(c):
    return c.get("cost", {}).get("sell", 0)


def price(c):
    return c["cost"]["buy"]


def rent(c):
    return 3 if mod(c).get("rental") else 0


def critical(s):
    return s["ante_num"] == 8 and (
        s["blinds"]["big"]["status"] in ("DEFEATED", "SKIPPED")
        or (s.get("state") == "SHOP" and s.get("_closing_route") in ("boss_tag", "expires"))
    )


def interest(s, x):
    v = s.get("used_vouchers") or {}
    cap = 20 if "v_money_tree" in v else 10 if "v_seed_money" in v else 5
    return min(cap, max(0, x // 5))


def usable(c):
    return not mod(c).get("eternal") and c.get("key") != "HIDDEN"


def s_type(a):
    return a.get("set", "").upper()


def altkind(c):
    return c["key"].removeprefix("j_")


def target_score(s):
    for k in ("small", "big", "boss"):
        b = s["blinds"][k]
        if b["status"] not in ("DEFEATED", "SKIPPED"):
            return max(1, b["score"])
    return s["blinds"]["boss"]["score"]


def learn_weights(center, direction, scale):
    return {
        k: round(max(low, min(high, center[k] + direction[k] * step * scale)), 7)
        for k, (val0, step, low, high) in SPEC.items()
    }


# Priors for value beyond the raw card score, in comparable utility units.
CHIP = {
    "blue_joker": 9,
    "banner": 8,
    "odd_todd": 6,
    "scary_face": 6,
    "arrowhead": 7,
    "stuntman": 17,
    "stone": 2,
    "castle": 4,
    "ice_cream": 7,
    "bull": 8,
    "hiker": 5,
    "clever": 4,
    "sly": 5,
    "wily": 3,
    "crafty": 6,
    "devious": 4,
    "walkie_talkie": 4,
    "square": 5,
    "runner": 4,
    "wee": 5,
    "scholar": 4,
}
FLAT = {
    "joker": 4,
    "abstract": 10,
    "half": 10,
    "popcorn": 9,
    "gros_michel": 10,
    "mystic_summit": 7,
    "even_steven": 6,
    "fibonacci": 8,
    "ride_the_bus": 4,
    "smiley": 5,
    "scholar": 4,
    "walkie_talkie": 4,
    "lusty_joker": 5,
    "wrathful_joker": 5,
    "gluttenous_joker": 5,
    "greedy_joker": 5,
    "onyx_agate": 6,
    "jolly": 6,
    "mad": 6,
    "zany": 5,
    "crazy": 5,
    "droll": 7,
    "green_joker": 4,
    "trousers": 5,
    "supernova": 6,
    "swashbuckler": 7,
    "fortune_teller": 5,
    "raised_fist": 6,
    "shoot_the_moon": 6,
    "misprint": 6,
    "bootstraps": 6,
    "red_card": 4,
    "erosion": 2,
    "ceremonial": 1,
    "flash": 3,
}
PRODUCT = {
    "duo": 11,
    "trio": 6,
    "family": 2,
    "order": 5,
    "tribe": 8,
    "cavendish": 19,
    "card_sharp": 15,
    "blackboard": 14,
    "ramen": 11,
    "acrobat": 10,
    "stencil": 7,
    "seeing_double": 10,
    "throwback": 6,
    "bloodstone": 6,
    "ancient": 10,
    "photograph": 9,
    "baseball": 8,
    "baron": 7,
    "flower_pot": 2,
    "loyalty_card": 5,
    "idol": 2,
    "drivers_license": 1,
    "driver_license": 1,
    "campfire": 6,
    "constellation": 7,
    "hologram": 7,
    "steel_joker": 4,
    "glass": 3,
    "lucky_cat": 3,
    "vampire": 3,
    "caino": 4,
    "yorick": 10,
    "triboulet": 28,
    "madness": 1,
}
ECON = {
    "golden": 10,
    "mail": 10,
    "business": 8,
    "space": 13,
    "astronomer": 11,
    "8_ball": 4,
    "matador": 3,
    "todo_list": 6,
    "superposition": 2,
    "cloud_9": 8,
    "reserved_parking": 6,
    "ticket": 2,
    "faceless": 4,
    "to_the_moon": 9,
    "delayed_grat": 4,
    "satellite": 6,
    "rocket": 7,
    "egg": 3,
    "gift": 5,
    "chaos": 8,
    "vagabond": 5,
    "trading": 9,
    "cartomancer": 9,
    "rough_gem": 6,
    "hallucination": 6,
    "riff_raff": 9,
    "hallucination_joker": 5,
    "perkeo": 10,
    "marble": 3,
    "sixth_sense": 4,
    "burnt": 12,
}
ENGINE = {
    "hanging_chad": 10,
    "blueprint": 22,
    "brainstorm": 21,
    "sock_and_buskin": 7,
    "mime": 6,
    "hack": 5,
    "dna": 6,
    "seltzer": 7,
    "selzer": 8,
    "troubadour": 2,
    "ring_master": 2,
    "hit_the_road": 7,
    "merry_andy": 4,
    "drunkard": 3,
    "juggler": 5,
    "turtle_bean": 7,
    "smeared": 8,
    "four_fingers": 6,
    "shortcut": 7,
    "splash": 4,
    "chicot": 10,
    "oops": 4,
    "certificate": 5,
    "pareidolia": 1,
    "dusk": 6,
    "burglar": 9,
    "seance": 1,
    "chaos": 1,
    "invisible": 10,
    "luchador": 3,
    "mr_bones": 5,
}
SCALE = {
    "green_joker": 8,
    "ride_the_bus": 7,
    "trousers": 9,
    "supernova": 6,
    "fortune_teller": 6,
    "hologram": 12,
    "constellation": 11,
    "square": 7,
    "runner": 5,
    "castle": 9,
    "red_card": 8,
    "flash": 5,
    "wee": 10,
    "campfire": 7,
    "lucky_cat": 5,
    "vampire": 5,
    "steel_joker": 5,
    "hiker": 5,
    "caino": 8,
    "yorick": 9,
    "throwback": 4,
    "burnt": 6,
}


def potential(c, s, w):
    if not active(c):
        return -20.0
    name = altkind(c)
    k = Counter(jnames(s))
    a = s["ante_num"]
    v = currently(c)
    m = mod(c)
    late = a >= 6
    sy = 0.0
    if name == "madness" and a <= 4 and not m.get("perishable"):
        sy += 22 - 3 * a + 3 * sum(bool(mod(j).get("eternal")) for j in area(s, "jokers"))
    if k["j_madness"] and name != "madness":
        sy += 7 if m.get("eternal") else -4
    if name == "photograph" and k["j_hanging_chad"] or name == "hanging_chad" and k["j_photograph"]:
        sy += 20
    if name == "hanging_chad":
        sy += sum(
            k["j_" + j] * 4
            for j in (
                "smiley",
                "fibonacci",
                "scary_face",
                "triboulet",
                "wee",
                "ancient",
                "business",
                "scholar",
            )
        )
    if name in ("smiley", "scary_face", "photograph", "sock_and_buskin", "business"):
        sy += 2 * (w["faces"] - 1) + 2 * k["j_pareidolia"]
    if name == "baseball":
        sy += sum(5 for j in area(s, "jokers") if j.get("rarity") == 2)
    elif c.get("rarity") == 2:
        sy += 6 * k["j_baseball"]
    if name == "stencil":
        sy += 6 * max(-1, capacity(s) - 1)
    if name == "mime":
        sy += 5 * (k["j_baron"] + k["j_shoot_the_moon"] + k["j_raised_fist"] + k["j_midas_mask"])
    if name == "midas_mask":
        sy += 4 + 8 * k["j_vampire"] + 5 * k["j_mime"]
    if k["j_hologram"] and name in ("marble", "certificate", "dna"):
        sy += 13 if name in ("marble", "certificate") else 8
    if name == "hologram" and (k["j_marble"] or k["j_certificate"] or k["j_dna"]):
        sy += 16
    if name == "certificate" and a <= 5:
        sy += 9
    if name in ("astronomer", "space") and a <= 5:
        sy += 5 + 4 * k["j_constellation"] * (name == "astronomer") + 6 * k["j_oops"] * (name == "space")
    if name == "8_ball" and (k["j_hanging_chad"] or k["j_oops"]):
        sy += 5
    if name == "satellite":
        sy += min(8, sum(h["level"] > 1 for h in s["hands"].values()))
    if name == "hit_the_road" and not k["j_burglar"]:
        sy += 4 + 3 * k["j_merry_andy"]
    if name == "todo_list" and a <= 4:
        sy += 3
    if name == "mime" and any(
        mod(q).get("seal") == "BLUE" or mod(q).get("enhancement") in ("STEEL", "GOLD")
        for q in s.get("composition", [])
    ):
        sy += 5
    if name == "campfire" and a >= 4 and cash(s) > 19:
        sy += 10
    if name == "burglar" and (
        k["j_square"] or k["j_green_joker"] or k["j_supernova"] or k["j_card_sharp"]
    ):
        sy += 8
    if name == "vagabond" and a <= 3 and cash(s) <= 9:
        sy += 4
    if name == "lucky_cat" and any(
        mod(q).get("enhancement") == "LUCKY" for q in s.get("composition", [])
    ):
        sy += 5
    if name == "shoot_the_moon" and k["j_mime"]:
        sy += 6
    if name == "juggler" and k["j_stuntman"]:
        sy += 3
    if name == "merry_andy" and k["j_yorick"]:
        sy += 9
    if name == "trading" and k["j_erosion"]:
        sy += 5
    if name == "vampire":
        sy += 12 * k["j_midas_mask"]
    if name == "ticket":
        sy += 9 * k["j_midas_mask"]
    if name == "trousers":
        sy += 4 * k["j_square"] + 2 * k["j_mad"]
    if name == "square":
        sy += 5 * k["j_trousers"]
    if name in (
        "green_joker",
        "ride_the_bus",
        "trousers",
        "fortune_teller",
        "red_card",
        "flash",
        "erosion",
    ):
        sy += min(18, v * 0.5)
    if name in ("square", "wee", "runner", "castle", "stone"):
        sy += min(17, v * 0.135)
    if name in (
        "caino",
        "hologram",
        "lucky_cat",
        "glass",
        "campfire",
        "steel_joker",
        "yorick",
        "constellation",
        "vampire",
        "throwback",
    ):
        sy += min(26, 9 * (max(1, v) - 1))
    if name in ("red_card", "flash", "constellation", "campfire"):
        sy += min(max(cash(s) - 15, -15) / 4, 6)
    if (
        name
        in (
            "mail",
            "golden",
            "to_the_moon",
            "satellite",
            "cloud_9",
            "trading",
            "rocket",
        )
        and a >= 7
    ):
        sy -= 6
    if name == "stuntman" and k["j_stuntman"]:
        sy -= 10
    if name == "ramen" and v > 0:
        sy += (v - 2) * 8
    if name == "abstract":
        sy += max(0, len(area(s, "jokers")) - 3)
    if name == "bull":
        sy += (min(55, cash(s)) - 25) * 0.18
    if name in ("smeared", "four_fingers", "shortcut"):
        sy += min(
            7,
            (s["hands"]["Flush" if name != "shortcut" else "Straight"]["level"] - 1) * 1.8,
        )
    if name == "throwback" and v <= 1:
        sy -= 3
    if name == "green_joker" and k["j_merry_andy"]:
        sy -= 3
    if name == "oops":
        sy += 11 * k["j_bloodstone"] + 3 * k["j_lucky_cat"]
    if name == "bloodstone":
        sy += 10 * k["j_oops"]
    if name == "blackboard" and k["j_stuntman"]:
        sy += 4
    if name == "photograph" and k["j_sock_and_buskin"]:
        sy += 5
    if name in ("trio", "family", "order", "tribe", "duo"):
        need = {
            "trio": "Three of a Kind",
            "family": "Four of a Kind",
            "order": "Straight",
            "tribe": "Flush",
            "duo": "Pair",
        }[name]
        sy += min(6, s["hands"][need]["played"] * 0.5)
    if name in ("luchador", "chicot") and s["blinds"]["boss"]["name"] in (
        "The Needle",
        "Violet Vessel",
        "The Wall",
        "The Plant",
        "The Flint",
    ):
        sy += 7
    chips = CHIP.get(name, 0) + (6 if edition(c) == "FOIL" else 0)
    flat = FLAT.get(name, 0) + (7 if edition(c) == "HOLO" else 0)
    prod = PRODUCT.get(name, 0) + (7 if edition(c) == "POLYCHROME" else 0)
    # Avoid adding the fifth chip source to a row that has no Mult.
    owned = [altkind(z) for z in area(s, "jokers") if z.get("id") != c.get("id") and active(z)]
    nch = sum(bool(CHIP.get(j)) for j in owned)
    nfl = sum(bool(FLAT.get(j)) for j in owned)
    value = chips * w["chips"] * (1.28 if nch == 0 else 0.77 if nch == 1 else 0.5)
    value += flat * w["flat"] * (1.34 if nfl == 0 else 0.95 if nfl == 1 else 0.67)
    value += prod * w["product"] * (0.63 if a <= 2 and not nfl else 1.12 if late else 1.0)
    value += ENGINE.get(name, 0) * w["engine"] + ECON.get(name, 0) * w["economy"] * (
        0.50 if late else 1.0
    )
    value += SCALE.get(name, 0) * w["scaling"] * max(0.10, (9 - a) / 7)
    value += sy
    if name in (
        "blueprint",
        "brainstorm",
        "triboulet",
        "hanging_chad",
        "photograph",
        "card_sharp",
        "cavendish",
        "baseball",
        "blackboard",
        "hologram",
        "constellation",
        "duo",
        "sock_and_buskin",
    ):
        value += 1.5
    if m.get("eternal"):
        value -= (5 if value < 13 else 2.25 if value < 18 else 0.8) * w["eternal"]
        if m.get("rental"):
            value -= 7.0
    if m.get("perishable"):
        left = m["perishable"]
        value -= (1.2 + max(0, 4 - left) * 1.2) * w["temporary"]
        if name in SCALE:
            value -= 3
    if m.get("rental"):
        value -= (4.8 if cash(s) > 24 else 7.7) * w["rental"]
    if edition(c) == "NEGATIVE":
        value += 3
    return float(value)


def reorder(s, w):
    js = area(s, "jokers")
    if len(js) < 2 or any(flags(c).get("hidden") for c in js):
        return list(range(len(js)))
    k = jnames(s)
    if any(z in k for z in ("j_ceremonial", "j_sacrificial_dagger")):
        return list(range(len(js)))

    def priority(i):
        c = js[i]
        n = altkind(c)
        if not active(c):
            return 4.0 if "j_baseball" in k and c.get("rarity") == 2 else 0.0
        q = 1.0 if n in FLAT or edition(c) == "HOLO" else 2.0
        if (
            n in ("hanging_chad", "smiley", "scary_face", "sock_and_buskin", "fibonacci")
            and edition(c) != "POLYCHROME"
        ):
            q = 1.0
        if n in PRODUCT and n not in (
            "photograph",
            "baron",
            "ancient",
            "bloodstone",
            "triboulet",
            "idol",
        ):
            q = 4.0
        if n in ("photograph", "triboulet"):
            q = 3.0
        if "j_baseball" in k and c.get("rarity") == 2:
            q = 4.0 if n not in FLAT and edition(c) != "HOLO" else 3.5
        if edition(c) == "POLYCHROME":
            q = 4.5 if n not in FLAT and edition(c) != "HOLO" else 3.4
        return q

    cp = [i for i, c in enumerate(js) if active(c) and c["key"] == "j_blueprint"]
    normal = [i for i in range(len(js)) if i not in cp]
    order = sorted(normal, key=priority)
    if not order:
        return list(range(len(js)))
    bs = "j_brainstorm" in k
    if cp or bs:

        def copy(i):
            c = js[i]
            n = altkind(c)
            if not active(c) or n in ("brainstorm", "blueprint"):
                return -100.0
            if n == "photograph" and "j_hanging_chad" in k:
                return 60.0
            if n == "hanging_chad" and "j_photograph" in k:
                return 56.0
            if n in (
                "triboulet",
                "cavendish",
                "card_sharp",
                "blackboard",
                "hologram",
                "constellation",
                "baseball",
                "trio",
                "duo",
            ):
                return 23 + currently(c) * 2
            return potential(c, s, w) - 4 * (edition(c) is not None) - 6 * (n in ECON)

        t = max(order, key=copy)
        if bs and copy(t) > 0:
            order.remove(t)
            order.insert(0, t)
        ind = order.index(t)
        order[ind:ind] = cp
    return order


def draw_plan(h, w):
    """Generate practical draw candidates without ever looking at the order of remaining cards."""
    r = h.r
    k = h.k

    def keepval(i):
        if not h.ok[i]:
            return -1.0
        val0 = h.v[i] / 12
        if h.ability[i] == "GLASS":
            val0 += 1.6 * w["glass"]
        if h.ability[i] == "MULT":
            val0 += 1.1
        if h.ability[i] == "BONUS":
            val0 += 0.6
        if h.ability[i] == "STEEL":
            val0 += 0.9 * w["steel"]
        if h.ability[i] == "GOLD":
            val0 += 0.45 * w["cash_hand"]
        if h.seal[i] == "BLUE":
            val0 += 2.5
        if h.seal[i] == "PURPLE":
            val0 -= 1.4
        if h.seal[i] == "RED":
            val0 += 0.6
        if h.ed[i]:
            val0 += 1.5
        if h.face[i]:
            val0 += (
                0.9 * k["j_photograph"]
                + 0.4 * k["j_scary_face"]
                + 0.25 * k["j_smiley"]
                - 0.8 * k["j_ride_the_bus"]
            )
        if r[i] == 12:
            val0 += k["j_shoot_the_moon"]
        if r[i] == 13:
            val0 += k["j_baron"]
        return val0

    values = [keepval(i) for i in h.all]
    ok = [i for i in h.all if h.ok[i] and i not in h.force]
    rejected = set(h.force)
    if h.dark:
        d = list(dict.fromkeys(list(h.force) + list(h.dark[::-1]) + [i for i in h.all if not h.ok[i]]))[
            :5
        ]
        return d, 1.3, "hidden"
    options = []

    def add(hold, value, tag):
        hold = set(hold)
        if not hold:
            return
        if len(hold) == h.n:
            return
        avg = sum(values[i] for i in hold) / max(1, len(hold))
        options.append((value + 0.069 * avg, sorted(hold), tag))

    for st in SUITS:
        keep = sorted((i for i in ok if st in h.match[i]), key=lambda i: -values[i])[:5]
        if 2 <= len(keep) < 5:
            bonus = (
                0.15 * k["j_droll"]
                + 0.3 * k["j_tribe"]
                + 0.16 * k["j_crafty"]
                + 0.1 * h.levels["Flush"]["level"]
                - 0.1
            )
            bonus += sum(0.19 * k[t] for t, u in SCORE_SUITS.items() if u == st) + 0.28 * (
                k["j_arrowhead"] if st == "S" else k["j_bloodstone"] if st == "H" else 0
            )
            if k["j_smeared"]:
                bonus += 0.32
            add(keep, ((0.26, 0.67, 1.03)[len(keep) - 2] + bonus) * w["flush"], "flush")
    byrank = defaultdict(list)
    for i in ok:
        if r[i]:
            byrank[r[i]].append(i)
    for n in range(1, 11):
        ranks = [14 if a == 1 else a for a in range(n, n + 5)]
        hold = [max(byrank[a], key=lambda i: values[i]) for a in ranks if byrank.get(a)]
        if 3 <= len(hold) < 5:
            opened = (
                len(hold) == 4
                and (r[hold[0]] != ranks[0] or r[hold[-1]] != ranks[-1])
                and 2 <= min(r[i] for i in hold) <= 10
            )
            v = (
                (0.87 if opened else 0.52 if len(hold) == 4 else 0.29)
                + 0.16 * (h.levels["Straight"]["level"] - 1)
                + 0.24 * k["j_runner"]
                + 0.28 * k["j_shortcut"]
                + 0.28 * k["j_order"]
            )
            if max(r[i] for i in hold) <= 6 and 14 not in [r[i] for i in hold]:
                v *= 0.72
            add(hold, v * w["straight"], "straight")
    groups = sorted(
        (g for g in byrank.values() if len(g) >= 2),
        key=lambda g: (len(g), values[g[0]]),
        reverse=True,
    )
    if groups:
        add(
            groups[0],
            (
                0.58
                + 0.15 * (h.levels["Pair"]["level"] - 1)
                + 0.2 * k["j_trousers"]
                + 0.31 * (len(groups[0]) >= 3)
                + 0.16 * k["j_duo"]
                + 0.1 * (groups[0][0] in (0, 1))
            )
            * w["pairs"],
            "pair",
        )
        if len(groups) > 1:
            add(
                groups[0][:2] + groups[1][:2],
                (0.83 + 0.17 * (h.levels["Full House"]["level"] - 1) + 0.13 * k["j_trousers"])
                * w["pairs"],
                "house",
            )
    rich = sorted(ok, key=lambda i: -values[i])[:3]
    if rich:
        add(rich, 0.38 + 0.24 * k["j_photograph"] + 0.16 * k["j_hanging_chad"], "value")
    confidence, hold, tag = max(options, default=(0.1, [], "refresh"))
    can = sorted(
        (i for i in h.all if i not in hold),
        key=lambda i: -99 if i in rejected else values[i],
    )
    if not can:
        can = [min(h.all, key=lambda i: values[i])]
    return sorted(can[:5]), confidence, tag


def protect_finish(h):
    """Check if a fully visible last hand clears now, before discarding for bonuses.

    This is a forecast, never settlement. For random turn-order, obscured or
    uncertain effects use the full probability planner instead.
    """
    if (
        h.hl != 1
        or not h.dl
        or h.gap <= 0
        or h.dark
        or h.n > 11
        or h.blind == "The Hook"
        or h.k["j_misprint"]
    ):
        return None
    answers = []
    for ids in subsets(h.n):
        kind, sc = h.classify(ids)
        if not sc or not h.legal(ids, NAMES[kind]):
            continue
        points = h.best(ids, kind, sc)[0]
        if points < h.gap:
            continue
        # Retain blue seals and gold cards on a winning line. Prefer the
        # larger margin among similar choices without breaking extra glass.
        saved = sum(
            2 * (h.seal[i] == "BLUE") + int(h.ability[i] == "GOLD")
            for i in h.all
            if i not in ids and h.ok[i]
        )
        risk = sum(h.ability[i] == "GLASS" for i in sc if h.ok[i])
        answers.append((saved - risk, min(1.08, points / h.gap), points, -len(ids), ids))
    if not answers:
        return None
    ids = max(answers)[-1]
    extra = h.final(ids)
    if extra["score"] >= h.gap:
        extra["secured_before_discard"] = True
        return "play", dict(cards=list(ids)), extra
    return None


def choose_hand(s, w, masked_jokers=None, seen=()):
    h = Hand(s, masked_jokers)
    h.initial_lock = frozenset(h.prior)
    k = h.k
    h.arrange_held = bool(
        not masked_jokers and not h.dark and (k["j_raised_fist"] or k["j_shoot_the_moon"]) and h.n <= 11
    )
    if not h.n:
        raise ValueError("No cards")
    if not masked_jokers:
        finisher = protect_finish(h)
        if finisher:
            return finisher
    disc, odds, attempt = draw_plan(h, w)
    free = slots(s)
    todo = next((named_hand(j) for _, name, _, j in h.j if name == "j_todo_list"), None)
    has_blue = "BLUE" in h.seal and free and s["ante_num"] < 8
    focus = (
        finish_kind(s)
        if (
            has_blue
            or (2 <= s["ante_num"] <= 5 and not h.dark)
            or k["j_burnt"]
            or k["j_supernova"]
            or k["j_card_sharp"]
            or k["j_space"]
            or "v_telescope" in (s.get("used_vouchers") or {})
        )
        else -1
    )
    if (
        k["j_burnt"]
        and h.dl
        and not h.round["discards_used"]
        and not h.force
        and not h.dark
        and h.blind not in ("The Needle", "The Mouth")
    ):
        opts = []
        for subset in subsets(h.n):
            if len(subset) > 2 and not (s["hands"]["Two Pair"]["level"] >= 3 and len(subset) == 4):
                continue
            t, sc = h.classify(subset)
            if t > 2 or len(subset) != len(sc):
                continue
            if any(h.ability[i] in ("GLASS", "STEEL", "GOLD") or h.seal[i] == "BLUE" for i in subset):
                continue
            benefit = [5.1 if k["j_half"] or k["j_stuntman"] else 3.9, 6, 6.3][t]
            benefit += (
                0.6 * h.levels[NAMES[t]]["level"]
                - 0.052 * sum(h.v[i] for i in subset)
                + 2.8 * (focus == t)
            )
            opts.append((benefit, subset))
        if opts:
            return "discard", dict(cards=list(max(opts)[1])), dict(reason="burnt level")
    if (
        k["j_trading"]
        and h.dl > 0
        and not h.round["discards_used"]
        and not h.force
        and not h.dark
        and h.blind not in ("The Needle", "The Eye")
    ):
        pool = [
            i
            for i in h.all
            if not (h.ability[i] or h.seal[i] or h.ed[i]) and not (k["j_wee"] and h.r[i] == 2)
        ]
        if pool:
            i = min(
                pool,
                key=lambda i: (
                    h.v[i] + 4 * (h.r.count(h.r[i]) > 1) - 4 * bool(k["j_ride_the_bus"] and h.face[i])
                ),
            )
            if h.v[i] < 6 or (h.hl >= 3 and h.dl >= 2 and h.v[i] <= 9 and h.r.count(h.r[i]) == 1):
                return "discard", dict(cards=[i]), dict(reason="trading")
    if (
        k["j_dna"]
        and h.round["hands_played"] == 0
        and h.hl >= 3
        and not h.dark
        and not h.force
        and h.blind not in ("The Mouth", "The Psychic", "The Eye", "The Hook", "The Ox")
        and s["ante_num"] < 8
    ):

        def replicate(i):
            if not h.ok[i]:
                return -1
            value = (
                10 * (h.seal[i] == "BLUE")
                + 6 * (h.seal[i] == "RED")
                + 5 * (h.seal[i] == "PURPLE")
                + 5 * (h.ability[i] == "GOLD")
                + 4 * (h.ability[i] == "STEEL")
                + 6 * (h.ability[i] == "GLASS")
                + 5 * bool(h.ed[i])
                + 4 * (h.r[i] == 2 and k["j_wee"])
                + 6 * (h.r[i] == 13 and k["j_baron"])
                + 3 * (h.r[i] == 12 and k["j_shoot_the_moon"])
                + 1.6 * h.face[i]
                + h.v[i] / 15
            )
            return value

        i = max(h.all, key=replicate)
        if (
            h.hl >= 4
            and h.dl >= 2
            and h.remain > 14
            and h.s["ante_num"] <= 6
            and h.blind in ("Small Blind", "Big Blind")
            and blue_in_stock(s)
            and "BLUE" not in h.seal
            and replicate(i) < 6
            and not any(
                k[j]
                for j in (
                    "j_green_joker",
                    "j_burnt",
                    "j_banner",
                    "j_ramen",
                    "j_obelisk",
                    "j_blackboard",
                )
            )
        ):
            change = [
                i
                for i in h.all
                if not h.ability[i] and not h.ed[i] and h.seal[i] not in ("BLUE", "RED", "GOLD")
            ]
            if change:
                change.sort(key=lambda i: (h.seal[i] != "PURPLE", h.r.count(h.r[i]) > 1, h.v[i]))
                return (
                    "discard",
                    dict(cards=sorted(change[:5])),
                    dict(reason="DNA seal"),
                )
        if replicate(i) >= 6 or (k["j_hologram"] and replicate(i) > 0):
            estimated = h.final((i,))
            estimated["dna_play"] = True
            return "play", dict(cards=[i]), estimated
    facedown_faces = (
        h.blind == "The Mark"
        and h.dark
        and (
            k["j_photograph"]
            or k["j_smiley"]
            or k["j_scary_face"]
            or k["j_sock_and_buskin"]
            or len(h.dark) >= 3
        )
    )
    if h.dark and h.dl > 0 and len(h.dark) >= 5 and not facedown_faces:
        return "discard", dict(cards=disc), dict(reason=attempt)
    candidates = []
    improve = (
        k["j_square"] or k["j_blackboard"] or k["j_raised_fist"] or k["j_green_joker"] or k["j_splash"]
    )
    noforce = not h.force
    nd = set(h.dark)
    forbidden = h.blind == "The Psychic"
    target = h.gap
    for ix in subsets(h.n):
        if forbidden and len(ix) != 5:
            continue
        if not noforce and not all(i in ix for i in h.force):
            continue
        if nd and not nd.isdisjoint(ix) and len(nd) < h.n - 1 and not h.force:
            continue
        if (
            len(ix) in (2, 3, 4)
            and noforce
            and not improve
            and h.minimum == 5
            and not any(h.ability[i] == "STONE" for i in ix)
        ):
            if len(set(h.r[i] for i in ix)) == len(ix):
                continue
        kind, sc = h.classify(ix)
        if not sc and not nd:
            continue
        if not h.legal(ix, NAMES[kind]):
            continue
        if (
            len(ix) != len(sc)
            and not forbidden
            and noforce
            and not improve
            and not (len(ix) == 5 and h.hl > 1)
        ):
            continue
        if (
            len(ix) != len(sc)
            and noforce
            and not forbidden
            and improve
            and len(ix) not in (4, 5)
            and not k["j_blackboard"]
            and not k["j_raised_fist"]
        ):
            continue
        if not sc:
            continue
        n, _, _, _ = h.best(ix, kind, sc)
        covers = n >= target
        kept = [i for i in h.all if i not in ix]
        gold = sum(h.ability[i] == "GOLD" for i in kept) * (1 + k["j_mime"])
        blue = sum(h.seal[i] == "BLUE" and h.ok[i] for i in kept)
        played_face = any(h.face[i] and h.ok[i] for i in sc)
        creates_money = sum(h.seal[i] == "GOLD" or (k["j_ticket"] and h.ability[i] == "GOLD") for i in sc)
        cash_bonus = (
            gold * 0.72
            + (min(blue, free) * (1.7 + 1.4 * (kind == focus)) if has_blue else 0)
            + creates_money * 0.56
            + (1.3 if NAMES[kind] == todo else 0)
            + 0.16 * k["j_8_ball"] * sum(h.r[i] == 8 for i in sc) * bool(free)
            + int(k["j_business"]) * sum(h.face[i] for i in sc) * 0.21
        ) * w["cash_hand"]
        glass = sum(h.ability[i] == "GLASS" for i in sc)
        grow = (
            k["j_trousers"] * (kind in (2, 6, 10)) * 1.45
            + 0.82 * k["j_square"] * (len(ix) == 4)
            + 0.52 * k["j_runner"] * (kind in (4, 8))
            + k["j_wee"] * sum(h.r[i] == 2 for i in sc) * 0.86
            + int(k["j_hiker"]) * 0.18 * len(sc)
            + 0.75 * k["j_space"] * int(kind == focus)
        ) * w["growth"]
        bus_penalty = 0.0
        if k["j_ride_the_bus"] and played_face and s["ante_num"] < 8:
            bus_penalty = min(
                15.0,
                max([v for _, j, v, _ in h.j if j == "j_ride_the_bus"] + [0]) * 0.47 + 2.0,
            )
        debited = len(ix) * 0.34 if h.blind == "The Tooth" else 0.0
        if s.get("blinds", {}).get("boss", {}).get("name") == "The Pillar" and h.blind in (
            "Small Blind",
            "Big Blind",
        ):
            # Kicker cards also become disabled. Prefer minimal plays at
            # similar points, retaining special cards for the upcoming boss.
            debited += (
                0.35 * (len(ix) - len(sc))
                + 0.16 * len(sc)
                + 0.27 * sum(h.seal[i] == "RED" or h.ability[i] == "GLASS" for i in ix)
            )
        if h.blind == "The Ox" and NAMES[kind] == h.most:
            debited += min(7, h.money * 0.22)
        extra = len(ix) - len(sc)
        if covers:
            utility = (
                100.0
                + 2.3 * cash_bonus
                + (0.64 if focus == kind and s["ante_num"] < 8 else 0.0)
                + grow
                - 0.75 * glass
                - bus_penalty
                - debited
                - 0.035 * extra
                + 0.1 * math.log(1 + min(n / max(target, 1), 2))
            )
        else:
            utility = (
                6.5 * math.log(max(1, n)) + grow * 0.8 + cash_bonus * 0.16 - bus_penalty - 0.45 * debited
            )
            if h.hl == 1:
                utility = 6.5 * math.log(max(1, n))
            if h.blind == "The Eye" and kind <= 1 and h.hl > 1:
                utility -= 1.3 * (2 - kind)
            if h.blind == "The Mouth" and not h.prior and h.hl > 1 and kind > 2 and target > n * 1.15:
                utility -= 7 if kind in (6, 7, 8, 9, 10, 11) else 3.2 if kind in (4, 5) else 1.9
            if h.hl > 1:
                utility += 0.16 * extra * w["play_speed"] - 0.065 * sum(
                    h.v[i] / 10 + int(bool(h.ability[i] or h.seal[i])) for i in ix if i not in sc
                )
                utility += (1.38 if h.hl >= 3 else 0.63) * min(free, blue) if has_blue else 0.0
                if h.blind in ("The Fish", "The Serpent"):
                    # Fish turns replacements face-down. Serpent draws a fixed
                    # three, so throwing kickers away reduces the next options.
                    if h.blind == "The Fish":
                        utility -= (1.3 if h.dl == 0 else 0.8) * extra
                    elif not k["j_blackboard"]:
                        utility -= 0.92 * extra + 0.38 * max(0, len(ix) - 3)
                if (
                    k["j_card_sharp"]
                    and kind in (0, 1, 2)
                    and h.levels[NAMES[kind]]["played_this_round"] == 0
                ):
                    utility += 2.25 if kind == focus else 0.44
                if (
                    kind == 1
                    and k["j_supernova"]
                    and h.levels["Pair"]["played"] >= h.levels["High Card"]["played"]
                ):
                    utility += 0.9
                if kind == 2 and k["j_trousers"]:
                    utility += 0.7 * w["growth"]
                if len(ix) == 4 and k["j_square"]:
                    utility += 0.45 * w["growth"]
        if (
            h.blind == "The Arm"
            and h.levels[NAMES[kind]]["level"] > 1
            and h.hl >= 2
            and s["ante_num"] < 8
        ):
            # A lower-level clear avoids losing an investment in the main hand.
            # Do not sacrifice a definite clear just to avoid that penalty.
            utility -= 2.4 if covers else 1.0 if n * h.hl >= target * 0.84 else 0.3
        if not covers and n > 0:
            # Score estimates remain conservative. Chance triggers only bias
            # the choice when no deterministic hand is already a clear.
            variable = 0.0
            for p, i in enumerate(sc):
                if not h.ok[i]:
                    continue
                repeats = h.reacts[i][3] + (2 * k["j_hanging_chad"] if p == 0 else 0)
                if h.scored_ability[i] == "LUCKY":
                    variable += repeats * 0.46 * (1 + k["j_lucky_cat"] * 0.7)
                if k["j_bloodstone"] and "H" in h.scored_suits[i]:
                    variable += repeats * 0.9 * k["j_bloodstone"]
            if variable:
                utility += min(6.0, variable * (1 + min(1, k["j_oops"])))
        if (
            k["j_ride_the_bus"]
            and played_face
            and covers
            and h.hl > 1
            and n > target * 1.5
            and bus_penalty > 3
        ):
            # Let growth planning consider avoiding a costly reset.
            utility -= 6.0
        candidates.append((int(covers), utility, n, ix, kind))
    if h.dark and (not h.dl or facedown_faces) and not any(q[0] for q in candidates):
        rescue = fallback(h, seen, rounds=1024 if h.hl == 1 else 320)
        if rescue:
            expectation = rescue[2]["score"]
            visible_score = max((v[2] for v in candidates), default=0)
            if not h.dl:
                if h.hl == 1 or expectation >= visible_score * 0.9 or len(h.dark) >= h.n * 0.5:
                    return rescue
            elif facedown_faces and (
                rescue[2]["clear"] >= 0.70
                or h.hl >= 2
                and expectation >= max(h.gap / h.hl * 1.22, visible_score * 1.32)
            ):
                return rescue
    if not candidates:
        if h.dl and h.prior and h.blind in ("The Mouth", "The Eye"):
            attempt0 = sample(h, 0, seen, rounds=19)
            if attempt0 and attempt0[0][2] > 0:
                return (
                    "discard",
                    dict(cards=attempt0[0][0]),
                    dict(reason="repeat locked hand"),
                )
        if h.dl and disc:
            return "discard", dict(cards=disc), dict(reason="forced redraw")
        if not masked_jokers:
            blocked = cycle(h, seen)
            if blocked:
                return blocked
        # If all legal hands are neutralized, take the forced game's consequence.
        ix = tuple(sorted(set(h.force) | set(h.all[: max(1, 5 - len(h.force))])))
        ix = ix[:5]
        return (
            "play",
            dict(cards=list(ix)),
            dict(
                kind="obscured or blocked",
                order=list(ix),
                score=0,
                special=False,
                uncertain=True,
            ),
        )
    if k["j_ride_the_bus"] and h.hl > 1 and s["ante_num"] < 8 and h.blind not in ("The Eye", "The Mouth"):
        # Losing a long Bus streak can cost every subsequent hand. A face
        # kicker is harmless if it is not part of the scoring hand.
        streak = max([v for _, name, v, _ in h.j if name == "j_ride_the_bus"] or [0])
        if streak >= 3:
            safe = [t for t in candidates if not any(h.face[i] and h.ok[i] for i in h.classify(t[3])[1])]
            solid = bool(safe) and max(t[2] for t in safe) * max(1, h.hl) >= target * (
                1.07 if h.hl == 2 else 0.86
            )
            if safe and (
                solid
                or streak >= 6
                and h.dl > 0
                and h.hl >= 3
                and max(t[2] for t in safe) > target / h.hl * 0.46
            ):
                candidates = safe
    selected = max(candidates)
    best = mouth_choice(h, candidates, selected)
    if best == "seek_pair":
        h.prior = {"Pair"}
        turns = sample(h, 0, seen, rounds=16)
        if turns:
            decision = (
                "discard",
                dict(cards=turns[0][0]),
                dict(reason="set up repeat pair"),
            )
            return reconsider(h, selected, candidates, seen, decision) if not masked_jokers else decision
        h.prior = set()
    elif best:
        selected = best
    if has_blue:
        candidates, selected = save_seals(h, candidates, selected)
        side = improve_finish(h, selected, focus)
        if side:
            return (
                "discard",
                dict(cards=side),
                dict(reason="retain scoring cards for seal"),
            )
        split = bank_planet(h, candidates, selected, focus)
        if split:
            extra = h.final(split)
            extra["bank_planet"] = True
            return "play", dict(cards=list(split)), extra
    covers, utility, n, ix, kind = selected
    if k["j_hit_the_road"] and not covers and h.dl and not (h.force or h.dark or k["j_banner"]):
        jack = [
            i
            for i in h.all
            if h.r[i] == 11
            and h.ok[i]
            and h.seal[i] != "BLUE"
            and h.ability[i] not in ("GLASS", "STEEL", "GOLD")
            and i not in h.classify(ix)[1]
        ]
        if jack:
            return "discard", dict(cards=jack[:5]), dict(reason="Jack multiplier")
    if (
        not covers
        and k["j_mystic_summit"]
        and h.dl
        and not (k["j_banner"] or k["j_green_joker"] or k["j_ramen"] or h.dark or h.force)
        and h.blind != "The Serpent"
    ):
        # Activate Summit before the first scoring hand while retaining the
        # made hand, high-value seals and useful held effects.
        keep = set(h.classify(ix)[1])
        options = [
            i
            for i in h.all
            if i not in keep
            and h.seal[i] != "BLUE"
            and h.ability[i] not in ("GOLD", "GLASS", "STEEL")
            and not (k["j_shoot_the_moon"] and h.r[i] == 12)
            and not (k["j_baron"] and h.r[i] == 13)
        ]
        if options and n * h.hl >= target * 0.75 and not k["j_blackboard"]:
            options.sort(key=lambda i: (h.seal[i] != "PURPLE", h.ok[i], h.v[i]))
            return (
                "discard",
                dict(cards=sorted(options[: min(5, 1 if k["j_blue_joker"] else 4)])),
                dict(reason="activate summit"),
            )
    if covers or n > target / max(1, h.hl) * 1.25:
        sides = use_sides(h, ix, w, covers)
        if sides:
            return "discard", dict(cards=sides), dict(reason="income or growth")
    if not masked_jokers and (covers or has_blue):
        side = invest_seal(h, selected, focus)
        if side:
            return "discard", dict(cards=side), dict(reason="seal redraw")
    if covers:
        farmix = farm(h, candidates, w)
        if farmix:
            extra = h.final(farmix)
            extra["growth_play"] = True
            return "play", dict(cards=list(farmix)), extra
    if (
        h.hl == 1
        and not covers
        and k["j_mr_bones"]
        and not (masked_jokers or h.dark or k["j_misprint"] or k["j_vampire"])
    ):
        # On the final boss, a legal rescue counts. Avoid abandoning a
        # visible quarter score to chase an unnecessary higher one.
        if s["ante_num"] == 8 and current(s).get("type") == "BOSS":
            rescue = math.ceil(current(s)["score"] / 4) - h.round["chips"]
            if 0 < rescue <= n:
                detail = h.final(ix)
                return "play", dict(cards=list(ix)), dict(detail, rescue_line=rescue)
    if h.hl == 1 and not masked_jokers:
        alternative = chance.recommend(h, selected, candidates, seen)
        if alternative:
            return alternative
    if not covers and h.blind == "The Mouth" and not h.prior and kind in (0, 1, 2) and h.hl > 1:
        h.prior = {NAMES[kind]}
    selection = None
    if not covers and h.blind == "The Serpent" and h.dl and not (h.dark or h.force):
        # Each permitted discard refills exactly three. Keep the best made
        # hand, then retain pairs and enhancements while building hand size.
        if (
            h.n <= 11
            and not k["j_blackboard"]
            and h.remain >= 3
            and (not k["j_banner"] or n * h.hl < h.gap)
        ):
            avoid = set(h.classify(ix)[1])
            candidates0 = [
                i
                for i in h.all
                if i not in avoid and h.ability[i] not in ("GLASS", "STEEL") and h.seal[i] != "BLUE"
            ]

            def retain(i):
                return (
                    int(h.r.count(h.r[i]) > 1) * 4
                    + h.v[i] / 11
                    + int(bool(h.ability[i] or h.ed[i])) * 3
                    + int(h.r[i] == 13) * k["j_baron"] * 6
                    + int(h.r[i] == 12) * k["j_shoot_the_moon"] * 6
                    - int(h.seal[i] == "PURPLE") * 4
                )

            if candidates0 and (h.n <= 9 or n * h.hl < h.gap * 1.15):
                return (
                    "discard",
                    dict(cards=[min(candidates0, key=retain)]),
                    dict(reason="serpent draw"),
                )
        elif h.n > 11 and h.hl >= 2 and n * h.hl >= h.gap * 0.67:
            disc = []
    if not covers and h.dl > 0 and disc:
        selection = advice(h, n, kind, w, seen, ix)
        if selection and h.blind == "Crimson Heart" and not masked_jokers:
            redirect = heart.compare(h, selected, candidates, seen, w, reorder, selection)
            if redirect:
                return redirect
        if selection:
            return (
                reconsider(h, selected, candidates, seen, selection) if not masked_jokers else selection
            )
    if not covers and h.dl > 0 and disc and selection is None:
        sc = h.classify(ix)[1]
        need = target / max(1, h.hl)
        ratio = n / max(1, need)
        # One-hand clears pay more, but discard penalties and made hands matter.
        cost = w["discard_cost"] * (
            0.35 * k["j_green_joker"]
            + 0.16 * k["j_ramen"]
            + 0.48 * k["j_banner"]
            + 0.12 * k["j_delayed_grat"]
            + 0.1 * k["j_drunkard"]
        )
        boost = (
            0.19 * k["j_yorick"]
            + 0.12 * k["j_castle"]
            + 0.25 * k["j_burnt"] * (h.round["discards_used"] == 0)
        )
        threshold = (0.70 + 0.36 * min(1.5, odds) + boost) * w["discard"] - cost
        improve_early = (
            s["ante_num"] <= 2 and n < min(190, target * 0.7) and h.hl >= 3 and odds > 0.41 and not cost
        )
        if h.blind == "The Mouth" and not h.prior and n < need * 1.4:
            threshold += 0.3
        if h.blind == "The Eye" and h.hl >= 2:
            threshold += 0.2
        if k["j_card_sharp"] and h.hl >= 2 and kind in (0, 1, 2):
            threshold -= 0.42
        if (
            h.blind == "The Needle"
            or h.hl == 1
            or (ratio < threshold and (kind < 4 or n < need * 0.64 or h.hl == 1))
            or improve_early
        ):
            if kind >= 4 and n > 0 and h.hl <= 2 and h.dl <= 1 and ratio >= 0.88 and h.hl > 1:
                pass
            else:
                if h.hl == 1 and h.dl > 0 and kind in (1, 2, 3) and noforce and not h.dark:
                    # Preserve strong pairs and made triples when a one-hand Boss demands a full house.
                    ranked = sorted(
                        (i for i in sc if h.ok[i]),
                        key=lambda i: (h.r[i], h.v[i]),
                        reverse=True,
                    )
                    if ranked and (
                        kind > 1 or (h.r[ranked[0]] >= 9 and attempt not in ("flush", "straight"))
                    ):
                        hold = set(ranked)
                        remain = [i for i in h.all if i not in hold]
                        if len(remain) > 5:
                            remain.sort(key=lambda i: h.v[i] + 5 * (h.ability[i] == "STEEL"))
                        if remain:
                            disc = remain[:5]
                if (
                    kind >= 4
                    and n > 0
                    and len(ix) == 5
                    and h.hl == 1
                    and all(i not in h.force for i in ix)
                ):
                    # Preserve the made hand when drawing for a stronger edition or a new held card.
                    retain = [i for i in h.all if i not in ix and h.ability[i] != "STEEL"]
                    if (
                        retain
                        and not h.force
                        and (
                            any(h.ability[i] == "STEEL" for i in h.all)
                            or k["j_baron"]
                            or k["j_shoot_the_moon"]
                        )
                    ):
                        disc = retain[:5]
                if h.force and not all(i in disc for i in h.force):
                    disc = list(dict.fromkeys(list(h.force) + disc))[:5]
                return (
                    "discard",
                    dict(cards=sorted(disc)),
                    dict(reason=attempt, estimate=n),
                )
    look = None
    if not covers and h.blind == "Crimson Heart" and not masked_jokers:
        comparison = heart.compare(h, selected, candidates, seen, w, reorder)
        if comparison:
            return comparison
    if not covers:
        chosen, look = continuation(h, selected, candidates, w, seen)
        ix = chosen[3]
    result = h.final(ix)
    if not masked_jokers and h.hl > 1 and not covers:
        rest = holding.recover(h, ix, result)
        if rest:
            ix, result = rest
    if look:
        result["continuation"] = look
    if h.dark or masked_jokers:
        result["uncertain"] = True
    decision = ("play", dict(cards=list(ix)), result)
    if not masked_jokers and h.blind == "The Hook":
        return hook.adjust(h, candidates, decision)
    return reconsider(h, selected, candidates, seen, decision) if not masked_jokers else decision


class Policy:
    """State belongs to exactly one run. All decisions are functions of public observations."""

    def __init__(self, w):
        self.w = w
        self.last_round = -1
        self.refills = 0
        self.purchases = 0
        self.invalid = set()
        self.bad = 0
        self.highs = []
        self.boss = ""
        self.skips = 0
        self.cut = 0
        self.cache = None
        self.swap = None
        self.played = Counter()
        self.prev_key = ""
        self.prev_shop = None
        self.sold = set()
        self.traces = []
        self.negatives = 0
        self.reserves = 0
        self.used = 0
        self.reordered = 0
        self.seen = set()
        self.first_type = None
        self.treasures = set()

    def remember(self, cards):
        for c in cards:
            if flags(c).get("hidden"):
                continue
            if mod(c).get("seal") in ("BLUE", "PURPLE"):
                self.treasures.add(mod(c)["seal"])
            if mod(c).get("enhancement") == "GOLD":
                self.treasures.add("GOLD")

    def reject(self, z):
        self.invalid.add(z)

    def planet_value(self, s, name):
        h = next((name0 for name0, k in PLANETS.items() if "c_" + k == name), None)
        if not h:
            return -99
        w = self.w
        k = jnames(s)
        hl = s["hands"][h]
        n = hl["played"]
        v = 2 + min(5, 0.42 * n) + min(3, hl["level"] * 0.32)
        if h == "Flush":
            v = (v + 2 + 3 * k.count("j_droll") + 4 * k.count("j_smeared")) * w["planet_flush"]
        elif h == "Pair":
            v = (v + 1.8 + 3 * k.count("j_card_sharp") + 2 * k.count("j_duo")) * w["planet_pair"]
        elif h == "Two Pair":
            v += 1 + 4 * k.count("j_trousers") + 2 * k.count("j_square")
        elif h == "High Card":
            v += 2 * k.count("j_card_sharp") + 2 * k.count("j_half")
        elif h == "Straight":
            v += 1 + 4 * k.count("j_shortcut") + 2 * k.count("j_runner")
        elif h in ("Full House", "Three of a Kind"):
            v -= 0.3
        else:
            v -= 2
        if "j_constellation" in k:
            v += 5
        return v * w["planets"]

    def tarot_value(self, s, n):
        w = self.w
        ks = jnames(s)
        if n == "c_immolate" and s["ante_num"] < 8:
            return 21
        if (
            n == "c_ectoplasm"
            and len(area(s, "jokers")) >= 4
            and s["ante_num"] >= 3
            and not any(edition(c) == "NEGATIVE" for c in area(s, "jokers"))
            and "j_stuntman" not in ks
        ):
            return 12
        if n == "c_hermit":
            return min(cash(s) * 1.5, 23)
        if n == "c_temperance":
            return min(sum(selling(j) for j in area(s, "jokers")), 25)
        if n == "c_soul" and capacity(s) > 0:
            return 40
        if n == "c_judgement" and capacity(s) > 0:
            return 9
        if n == "c_emperor" and capacity(s, "consumables") > 0:
            return 9
        if n == "c_high_priestess" and capacity(s, "consumables") > 0:
            return 8
        if n == "c_wheel_of_fortune" and any(not edition(c) for c in area(s, "jokers")):
            return 5
        if n == "c_justice":
            return (10 if "j_hanging_chad" in ks else 6) * w["glass"]
        if n == "c_chariot":
            return (10 if "j_mime" in ks or "j_steel_joker" in ks else 7) * w["steel"]
        if n == "c_hanged_man":
            return 18 if "j_caino" in ks else 4
        if n == "c_devil":
            return 7 if s["ante_num"] < 7 else 3
        if n == "c_fool" and self.prev_key and self.prev_key != "c_fool":
            return max(
                2,
                self.tarot_value(s, self.prev_key) - 1,
                self.planet_value(s, self.prev_key),
            )
        return {
            "c_magician": 6,
            "c_empress": 6,
            "c_heirophant": 8,
            "c_strength": 3,
            "c_death": 8,
            "c_tower": 6,
            "c_lovers": 2,
            "c_moon": 5,
            "c_sun": 5,
            "c_world": 5,
            "c_star": 5,
            "c_trance": 13,
            "c_talisman": 9,
            "c_deja_vu": 12,
            "c_aura": 10,
            "c_medium": 10,
            "c_black_hole": 22,
            "c_cryptid": 9,
            "c_immolate": 12,
        }.get(n, -1)

    def targets(self, s, n):
        hand = area(s, "hand")
        visible = [
            i for i, c in enumerate(hand) if not flags(c).get("hidden") and not flags(c).get("forced")
        ]
        if not visible:
            return []

        def high(i):
            c = hand[i]
            m = mod(c)
            a = m.get("enhancement", "")
            return (
                val(rank(c))
                + 1.5 * int(rank(c) in FACES)
                + 5 * int(a in ("GLASS", "MULT", "BONUS", "STEEL"))
                + 6 * bool(m.get("edition"))
                + 6 * bool(m.get("seal"))
            )

        def fresh(i):
            return 1 if not mod(hand[i]).get("enhancement") else 0

        def safe(i):
            return int(rank(hand[i]) not in FACES or "j_midas_mask" not in jnames(s))

        hi = sorted(visible, key=lambda i: (fresh(i), safe(i), high(i)), reverse=True)
        low = sorted(visible, key=high)
        if n in ("c_chariot", "c_devil", "c_trance"):

            def holdscore(i):
                h = hand[i]
                m = mod(h)
                suitmatch = int(suit(h) in ("S", "C"))
                if n == "c_trance" and m.get("seal"):
                    return -500
                return (
                    6 * suitmatch * int("j_blackboard" in jnames(s))
                    + 8 * int(m.get("seal") == "RED")
                    + 4 * int(m.get("seal") == "BLUE")
                    + (
                        10 * int(m.get("enhancement") in ("GOLD", "STEEL"))
                        if n == "c_trance"
                        else 12 * fresh(i)
                    )
                    + 0.3 * (13 - high(i))
                )

            idx = max(visible, key=holdscore)
            return [idx] if holdscore(idx) > -100 else []
        if n in (
            "c_justice",
            "c_aura",
            "c_talisman",
            "c_deja_vu",
            "c_medium",
            "c_cryptid",
            "c_tower",
            "c_lovers",
        ):
            if n == "c_aura":
                return [i for i in hi if not edition(hand[i])][:1]
            if n in ("c_talisman", "c_deja_vu", "c_trance", "c_medium"):
                return [
                    i for i in sorted(visible, key=high, reverse=True) if not mod(hand[i]).get("seal")
                ][:1]
            if n in ("c_tower", "c_lovers"):
                return low[:1]
            if n == "c_cryptid":
                return [
                    max(
                        visible,
                        key=lambda i: high(i) + 45 * (mod(hand[i]).get("seal") == "BLUE"),
                    )
                ]
            return hi[:1]
        if n == "c_death":
            if len(hi) < 2:
                return []

            def copied(i):
                m = mod(hand[i])
                return (
                    high(i)
                    + 42 * (m.get("seal") == "BLUE")
                    + 6 * (m.get("seal") == "PURPLE")
                    + 3 * (m.get("enhancement") == "GOLD")
                    + 9 * (m.get("enhancement") == "GLASS" and "j_hanging_chad" in jnames(s))
                )

            src = max(visible, key=copied)
            weak = min((i for i in visible if i != src), key=copied)
            return [weak, src]
        if n == "c_hanged_man":
            if "j_caino" in jnames(s):
                return sorted(visible, key=lambda i: (rank(hand[i]) not in FACES, high(i)))[:2]
            return low[:2]
        if n == "c_strength":
            return sorted(visible, key=lambda i: (rank(hand[i]) != 10, high(i)))[:2]
        if n in ("c_empress", "c_heirophant", "c_magician"):
            return hi[:2]
        st = {"c_moon": "C", "c_sun": "H", "c_world": "S", "c_star": "D"}.get(n)
        if st:
            return [i for i in sorted(visible, key=high, reverse=True) if suit(hand[i]) != st][:3]
        return []

    def pack(self, s):
        options = []
        for i, c in enumerate(area(s, "pack")):
            n = c["key"]
            if "pack" + n in self.invalid:
                continue
            typ = s_type(c)
            tg = []
            if typ == "JOKER":
                if capacity(s) <= 0 and edition(c) != "NEGATIVE":
                    continue
                v = potential(c, s, self.w)
                if (
                    rent(c)
                    and (cash(s) < 23 or v < 12)
                    and not (not area(s, "jokers") and usable(c) and v >= 3.0)
                ):
                    continue
                if mod(c).get("eternal") and v < 6:
                    continue
            elif typ in ("DEFAULT", "ENHANCED"):
                m = mod(c)
                v = (
                    1.8 * ("j_hologram" in jnames(s))
                    + 4 * bool(edition(c))
                    + 4 * bool(m.get("seal"))
                    + 1 * bool(m.get("enhancement"))
                    + val(rank(c)) * 0.12
                )
                if "j_hologram" not in jnames(s) and v < 4:
                    continue
            elif typ == "PLANET":
                v = self.planet_value(s, n)
            else:
                v = self.tarot_value(s, n)
                tg = self.targets(s, n)
                if n in ("c_sigil", "c_ouija"):
                    continue
                if n in (
                    "c_familiar",
                    "c_grim",
                    "c_incantation",
                    "c_ankh",
                    "c_hex",
                    "c_wraith",
                ):
                    if n in ("c_ankh", "c_hex") and len(area(s, "jokers")) != 1:
                        continue
                    if v > 0:
                        options.append((v, i, [], n))
                    continue
                if n == "c_fool" and (not self.prev_key or capacity(s, "consumables") <= 0):
                    continue
                if n in ("c_emperor", "c_high_priestess") and capacity(s, "consumables") <= 0:
                    continue
                if not tg and n not in (
                    "c_fool",
                    "c_immolate",
                    "c_ectoplasm",
                    "c_black_hole",
                    "c_soul",
                    "c_hermit",
                    "c_temperance",
                    "c_judgement",
                    "c_high_priestess",
                    "c_emperor",
                    "c_wheel_of_fortune",
                ):
                    continue
            if v > 0:
                options.append((v, i, tg, n))
        if not options:
            return act("pack", skip=True)
        v, i, tg, n = max(options)
        if "j_red_card" in jnames(s) and v < 5 and (s.get("pack_choices") or 1) == 1:
            return act("pack", skip=True)
        return act("pack", card=i, **({"targets": tg} if tg else {}))

    def use(self, s):
        for i, c in enumerate(area(s, "consumables")):
            n = c["key"]
            if "use" + n in self.invalid:
                continue
            if s.get("state") in ("SELECTING_HAND", "SHOP"):
                owners = jnames(s)
                if (
                    "v_observatory" in (s.get("used_vouchers") or {})
                    and s_type(c) == "PLANET"
                    and n == planet(s)
                    and s["ante_num"] >= 6
                    and s["hands"][NAMES[finish_kind(s)]]["level"] >= 5
                ):
                    continue
                if (
                    "j_perkeo" in owners
                    and s["ante_num"] <= 6
                    and edition(c) != "NEGATIVE"
                    and n in ("c_hermit", "c_temperance", planet(s))
                    and cash(s) >= 20
                    and i
                    == next(
                        (
                            j
                            for j, x in enumerate(area(s, "consumables"))
                            if edition(x) != "NEGATIVE"
                            and x["key"] in ("c_hermit", "c_temperance", planet(s))
                        ),
                        -1,
                    )
                ):
                    continue
            if n == "c_hermit" and (
                (s["state"] == "SELECTING_HAND" and cash(s) < 18 and slots(s) > 0)
                or (
                    s["state"] == "SHOP"
                    and cash(s) < 11
                    and s["ante_num"] <= 3
                    and slots(s) > 0
                    and area(s, "jokers")
                    and not getattr(self, "must_cash", False)
                )
            ):
                continue
            if s_type(c) == "PLANET" or n in (
                "c_temperance",
                "c_hermit",
                "c_high_priestess",
                "c_emperor",
                "c_black_hole",
                "c_immolate",
            ):
                if n == "c_immolate":
                    continue
                return act("use", consumable=i)
            if n == "c_wheel_of_fortune" and not self.tarot_value(s, n) > 0:
                continue
            if n == "c_judgement" and capacity(s) <= 0:
                continue
            if n in ("c_wheel_of_fortune", "c_judgement") or (
                n == "c_fool" and self.prev_key and capacity(s, "consumables") >= 0
            ):
                return act("use", consumable=i)
            if s["state"] == "SELECTING_HAND":
                opts = self.targets(s, n)
                if opts:
                    return act("use", consumable=i, cards=opts)
        return None

    def next(self, s):
        phase = s["state"]
        if s["round_num"] != self.last_round:
            self.seen.clear()
            self.first_type = None
            self.last_round = s["round_num"]
            self.refills = 0
            self.purchases = 0
            self.invalid.clear()
            self.swap = None
            self.sold.clear()
            self.reordered = 0
            self.used = 0
        if phase == "BLIND_SELECT":
            if self.skip(s) and "skip" not in self.invalid:
                self.skips += 1
                return "skip", {}, {}
            if current(s)["type"] == "BOSS":
                self.boss = current(s)["name"]
            return "select", {}, {}
        if phase == "ROUND_EVAL":
            return "cash_out", {}, {}
        if phase == "SMODS_BOOSTER_OPENED":
            return (*self.pack(s), {})
        if phase in ("SELECTING_HAND", "SHOP"):
            js = area(s, "jokers")
            if self.reordered < 12 and "rearrange" not in self.invalid:
                order = applied_order(s, reorder(s, self.w))
                if order != list(range(len(js))):
                    self.reordered += 1
                    return "rearrange", dict(jokers=order), {}
            if phase == "SHOP":
                plan = self.shop(s)
                if plan[0] == "next_round":
                    self.cache = list(js)
                return *plan, {}
            if self.used < 5:
                plan = self.use(s)
                if plan:
                    self.used += 1
                    return *plan, {}
            if current(s).get("name") == "The Mouth" and self.first_type:
                s = dict(s, mouth_lock=self.first_type)
            self.remember(area(s, "hand"))
            s = dict(s, treasures=self.treasures)
            self.seen.update(
                (rank(c), suit(c)) for c in area(s, "hand") if not flags(c).get("hidden") and rank(c)
            )
            if (
                self.cache
                and current(s).get("name") == "Amber Acorn"
                and any(flags(j).get("hidden") for j in js)
            ):
                return choose_hand(s, self.w, self.cache, self.seen)
            return choose_hand(s, self.w, seen=self.seen)
        raise RuntimeError("Unsupported state " + str(phase))
