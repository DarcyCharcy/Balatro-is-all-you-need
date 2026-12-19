"""Independent, blocked training interventions for early shops.

The first changes how a spare slot and the first $25 are used. The second
tests a limited investment in repeatable scoring. An immediate survival
purchase still has priority. No unseen stock is consulted.
"""

from engine import area, key, mod
from experiments import results as estimates
from focus import blue_in_stock, planet
from policy import capacity, interest, price, rent, selling
from scoring import jnames

EARNING = {
    "j_golden": 4,
    "j_mail": 4.1,
    "j_cloud_9": 3.65,
    "j_egg": 2.45,
    "j_trading": 2.9,
    "j_business": 2.6,
    "j_to_the_moon": 3.4,
    "j_gift": 2.65,
    "j_rocket": 2.1,
    "j_cartomancer": 3.4,
    "j_certificate": 4.4,
    "j_chaos": 3.75,
    "j_riff_raff": 2.2,
}
LIFETIME = {
    "j_hologram",
    "j_constellation",
    "j_card_sharp",
    "j_duo",
    "j_blackboard",
    "j_burnt",
    "j_certificate",
    "j_blueprint",
    "j_brainstorm",
    "j_cavendish",
    "j_seeing_double",
    "j_baseball",
    "j_triboulet",
    "j_yorick",
}
SCORING = LIFETIME | {
    "j_hanging_chad",
    "j_photograph",
    "j_green_joker",
    "j_supernova",
    "j_trousers",
    "j_square",
    "j_ride_the_bus",
    "j_chicot",
    "j_luchador",
    "j_stuntman",
    "j_gros_michel",
    "j_red_card",
    "j_mr_bones",
    "j_madness",
    "j_wee",
}


def report(s):
    d = estimates(s)
    return dict(zip(("first_25", "repeatable"), d.values()))


def income(s, c, weak):
    name = key(c)
    amount = EARNING.get(name)
    if not amount or s["ante_num"] > 4 or not capacity(s) or rent(c) or mod(c).get("eternal"):
        return 0.0
    money = s["money"]
    fee = price(c)
    if money < fee or weak < 0.90 or not jnames(s):
        return 0.0
    js = jnames(s)
    if "j_stencil" in js or "j_madness" in js:
        return 0.0
    if name == "j_riff_raff" and capacity(s) < 2:
        return 0.0
    if name == "j_gift" and len(js) < 2:
        return 0.0
    if name in ("j_mail", "j_trading") and ("j_burglar" in js or "j_green_joker" in js):
        return 0.0
    if name == "j_business" and "j_ride_the_bus" in js:
        return 0.0
    if name == "j_to_the_moon":
        amount = min(5, max(0, (money - fee + 5) // 5))
    if name == "j_egg" and s["ante_num"] >= 4:
        return 0.0
    if name == "j_business" and any(j in js for j in ("j_hanging_chad", "j_sock_and_buskin")):
        amount += 1.6
    lost = interest(s, money) - interest(s, money - fee)
    cost = fee + 1.5 * lost - 0.7 * selling(c)
    budget = amount * min(3, mod(c).get("perishable") or 3)
    if weak < 1.12:
        budget *= 0.78
    if budget < cost + 0.4:
        return 0.0
    return 9.0 + min(8.0, budget - cost)


def hold(s, c, weak, clear, sale, reason, v):
    """Defer small, replaceable purchases while building the reserve."""
    if (
        s["ante_num"] > 4
        or s["money"] - price(c) >= 25
        or price(c) <= 0
        or weak < 1.01
        or (clear is not None and clear < 0.93)
    ):
        return False
    name = key(c)
    if name in SCORING or name in EARNING or name == planet(s) or reason in ("income", "boss", "free"):
        return False
    js = jnames(s)
    if not js or mod(c).get("edition") in ("NEGATIVE", "POLYCHROME"):
        return False
    if name.startswith("p_"):
        if any(j in js for j in ("j_red_card", "j_hologram", "j_constellation")):
            return False
        if name.startswith("p_buffoon") and s["ante_num"] <= 3 and weak >= 1.22:
            return True
        if name.startswith("p_celestial_normal") and "v_telescope" not in (s.get("used_vouchers") or {}):
            return s["ante_num"] <= 3 and weak >= 1.08
        if name.startswith("p_standard") and blue_in_stock(s):
            return True
        return False
    if not name.startswith("j_"):
        return False
    if len(js) == 1 and weak < 1.28:
        return False
    if s["money"] >= 25 and v >= 14:
        return False
    if sale is not None:
        x = area(s, "jokers")[sale]
        if rent(x) or not mod(x).get("eternal") and selling(x) >= price(c):
            return False
    return v < 22 or (v < 31 and weak > 1.58 and len(js) >= 2)


def durable(s, c, sale, weak, gain):
    n = key(c)
    if n not in LIFETIME or s["ante_num"] > 5 or weak < 0.88 or gain < -0.11 or mod(c).get("perishable"):
        return 0.0
    js = area(s, "jokers")
    if sale is not None and key(js[sale]) in LIFETIME and not mod(js[sale]).get("perishable"):
        return 0.0
    if n == "j_burnt" and "j_burglar" in jnames(s):
        return 0.0
    if rent(c):
        if n not in {
            "j_hologram",
            "j_constellation",
            "j_burnt",
            "j_certificate",
            "j_blueprint",
            "j_brainstorm",
        }:
            return 0.0
        if mod(c).get("eternal") or any(rent(j) for j in js) or weak < 1.12:
            return 0.0
        if s["money"] < 26 and not (s["money"] >= 18 and set(jnames(s)) & EARNING.keys()):
            return 0.0
    if n in {"j_constellation", "j_hologram", "j_burnt", "j_certificate"}:
        return 14.0
    return 8.0


def build(s, c, weak, urgent, final):
    if final or s["ante_num"] > 5 or weak < 0.93 or urgent or s["money"] < 15:
        return 0.0, ""
    n = key(c)
    left = s["money"] - price(c)
    if left < 0:
        return 0.0, ""
    a = s["ante_num"]
    target = planet(s)
    if n == target and a >= 2 and left >= 14:
        return 5.5, "core"
    if n == "v_telescope" and a <= 4 and left >= 14 and weak >= 1.08:
        return 8.0, "core"
    if n.startswith("p_celestial"):
        if "v_telescope" in (s.get("used_vouchers") or {}):
            return 5.0, "core" if left >= 17 else ""
        if "jumbo" in n or "mega" in n:
            return 4.0, "core" if a >= 3 and left >= 21 else ""
    if n.startswith(("p_standard", "p_spectral")) and a <= 4 and left >= 19 and not blue_in_stock(s):
        return 6.5, "core"
    return 0.0, ""
