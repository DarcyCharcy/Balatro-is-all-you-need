"""Estimate survival and the *incremental* benefit of an offer against the current row."""

import re

import amber
import adaptive
import capital
import closing
import decision_set
import leafrisk
import leases
import levels
import market
import opening
import outlook
import spectral
import supply
import tempo
import state_value
import financing
from blindrisk import INTERVENE
from copyplay import applied_order
from engine import area, current, flags, key, mod
from experiments import options as trial_options
from focus import blue_in_stock, planet, slots
from packs import bid as pack_bid
from panel import Panel, better_planet
from policy import (
    CHIP,
    FLAT,
    Policy,
    act,
    altkind,
    capacity,
    cash,
    critical,
    edition,
    interest,
    potential,
    price,
    rent,
    reorder,
    s_type,
    selling,
    target_score,
    usable,
)
from progression import picking_regular, sacrifices
from restructure import trim
from sampling import probe
from scoring import FACES, PLANETS, Hand, active, currently, jnames, rank, val
from tactics import improve_targets
from valuation import CASH, CORE, GROW


def early(s):
    return s["ante_num"] <= 2


class Actor(Policy):
    def __init__(self, w):
        super().__init__(w)
        self.panel = Panel(w)
        self.adaptive = adaptive.Decisions(w, self.panel) if w.get("_decisions") else None
        self.pack_swap = None
        self.lease = None
        self.pending = None
        self.blind_move = None
        self.trial = trial_options(w.get("_arm", 0))
        self.opening_tags = bool(w.get("_opening", 0) & 1)
        self.planet_comparison = bool(w.get("_opening", 0) & 2)
        self.income_priority = bool(w.get("_supply", 0) & 1)
        self.develop_priority = bool(w.get("_supply", 0) & 2)
        self.revenue = bool(w.get("_tempo", 0) & 1)
        self.link = bool(w.get("_tempo", 0) & 2)

        self.maxcash = 0
        self.boss_rolls = {}
        self.keep_fee = False
        self.eighth_big_tag = ""
        self.unused = 0

    def difficult_boss(self, s):
        name = s["blinds"]["boss"]["name"]
        a = s["ante_num"]
        js = jnames(s)
        if "j_chicot" in js or "j_luchador" in js:
            return False
        if name == "Violet Vessel":
            return True
        if a == 8 and name in ("Crimson Heart", "Verdant Leaf", "Amber Acorn") and "j_mr_bones" not in js:
            # Only price the public boss after the last regular shop.
            if s["blinds"]["big"].get("status") in ("DEFEATED", "SKIPPED"):
                row = area(s, "jokers")
                normal = self.panel.sample(s, row)
                expected = self.panel.upcoming(s, row, normal)
                goal = max(1, s["blinds"]["boss"]["score"])
                if name == "Crimson Heart" and expected < goal * 1.06 and expected < normal["proj"] * 0.80:
                    return True
                if name == "Verdant Leaf" and expected < goal * 0.87 and normal["proj"] > 1.22 * expected:
                    return True
                if name == "Amber Acorn" and expected < goal * 0.86 and expected < 0.76 * normal["proj"]:
                    return True
        if name == "The Plant" and any(
            q in js
            for q in (
                "j_photograph",
                "j_smiley",
                "j_pareidolia",
                "j_scary_face",
                "j_baron",
                "j_triboulet",
            )
        ):
            return True
        if name == "The Needle":
            return "j_burglar" not in js and a >= 3
        if name == "The Eye":
            return "j_card_sharp" in js or (a >= 5 and max(t["level"] for t in s["hands"].values()) >= 5)
        if name == "The Flint":
            return a >= 4 and max(t["level"] for t in s["hands"].values()) >= 4
        return (name == "The Wall" and a >= 4) or (
            name == "The Water" and ("j_banner" in js or "j_burnt" in js) and a >= 4
        )

    def can_roll(self, s):
        vk = s.get("used_vouchers") or {}
        n = self.boss_rolls.get(s["ante_num"], 0)
        return bool(
            ("v_retcon" in vk and n < 2)
            or ("v_directors_cut" in vk and not s.get("lab_boss_used") and not n)
        )

    def skip(self, s):
        original = self.legacy_skip(s)
        return self.adaptive.skip(s, original) if self.adaptive else original

    def legacy_skip(self, s):
        blind = current(s)
        small = blind["type"] == "SMALL"
        if not small and blind["type"] != "BIG":
            return False
        tag = blind.get("tag_name", "")
        a = s["ante_num"]
        k = jnames(s)
        w = self.w
        boss = s["blinds"]["boss"]["name"]
        if tag == "Boss Tag" and (
            boss in ("The Needle", "The Wall", "Violet Vessel")
            or (
                boss == "The Plant"
                and any(
                    j in k for j in ("j_photograph", "j_smiley", "j_baron", "j_scary_face", "j_pareidolia")
                )
            )
            or (boss in ("The Eye", "The Mouth", "The Flint", "Crimson Heart") and a >= 4)
        ):
            return True
        if closing.expiring_power(self, s):
            return True
        if a == 8 and any(
            mod(j).get("perishable") in ((1, 2) if small else (1,)) and potential(j, s, w) > 10
            for j in area(s, "jokers")
        ):
            return True
        if small and a == 1:
            return (
                tag in ("Investment Tag", "Coupon Tag", "Holographic Tag", "Foil Tag")
                or self.opening_tags
                and tag in opening.TAGS
            )
        if a == 1 and not small and tag == "Investment Tag":
            return bool(k) or (
                boss not in ("The Wall", "The Hook", "The Needle", "The Water", "The Flint")
                and cash(s) >= 3
            )
        if tag == "Orbital Tag" and a >= 2 and "j_madness" not in k:
            shown = blind.get("tag_effect", "")
            upgraded = next(
                (kind for kind in s["hands"] if shown == "Upgrade " + kind + " by 3 levels"), None
            )
            if upgraded:
                wanted = next((kind for kind, value in PLANETS.items() if "c_" + value == planet(s)), None)
                if upgraded == wanted or (a <= 3 and upgraded == "Pair"):
                    return (small or self.panel.weakness(s) > 0.91) and a < 8
        # Keep a shop before a dangerous boss unless the tag fixes that blind.
        if not small and boss in (
            "The Needle",
            "The Water",
            "The Mouth",
            "The Eye",
            "The Plant",
            "The Wall",
            "Violet Vessel",
            "The Flint",
        ):
            if (
                tag == "Juggle Tag"
                and boss in ("The Needle", "The Water", "The Eye")
                and "j_blackboard" not in k
            ):
                return True
            return False
        if a >= 2 and tag in (
            "Handy Tag",
            "Garbage Tag",
            "Skip Tag",
            "Economy Tag",
            "Investment Tag",
            "Standard Tag",
            "Ethereal Tag",
            "Buffoon Tag",
            "Meteor Tag",
            "Charm Tag",
            "D6 Tag",
            "Top-up Tag",
        ):
            js = area(s, "jokers")
            ongoing = any(
                j in k
                for j in (
                    "j_madness",
                    "j_rocket",
                    "j_burnt",
                    "j_certificate",
                    "j_cartomancer",
                    "j_green_joker",
                    "j_trousers",
                    "j_ride_the_bus",
                    "j_square",
                    "j_egg",
                    "j_golden",
                    "j_mail",
                )
            )
            raw = self.panel.sample(s, js)
            following = s["blinds"]["big" if small else "boss"]["score"]
            reach = raw["proj"] / max(1, following)
            # Read only the current tag amount. The fallback counts previously
            # observed plays/discards when the API omits the localized amount.
            amounts = [int(x) for x in re.findall(r"\$\s*(\d+)", blind.get("tag_effect") or "")]
            earnings = {
                "Handy Tag": sum(self.played.values()),
                "Garbage Tag": self.unused,
                "Skip Tag": 5 * (self.skips + 1),
                "Economy Tag": min(40, max(0, cash(s))),
                "Investment Tag": 25,
            }.get(tag, 0)
            if tag in ("Handy Tag", "Garbage Tag", "Skip Tag") and len(amounts) >= 2:
                earnings = amounts[-1]
            if not closing.skip_has_money_value(s, tag, small):
                earnings = 0
            req = (15 if small else 20) + (6 if ongoing else 0) + (5 if a >= 7 else 0)
            if (
                a <= 4
                and tag == "Economy Tag"
                and not ongoing
                and small
                and earnings >= 15
                and reach >= 0.78
            ):
                return True
            if (
                a <= 4
                and tag == "Investment Tag"
                and (small and reach > 0.68 or not small and reach > 1.11)
                and "j_madness" not in k
            ):
                return True
            if (
                earnings >= req
                and reach >= (0.87 if small else 1.22)
                and not (a >= 8 and not small and reach < 1.6)
            ):
                return True
            if small and a <= 5 and "j_madness" not in k:
                if tag == "Buffoon Tag" and (len(js) < 3 or (a >= 4 and reach < 0.78)) and cash(s) < 28:
                    return True
                if tag == "Top-up Tag" and len(js) <= 2 and cash(s) < 16 and a <= 3:
                    return True
                if tag == "Standard Tag" and "j_hologram" in k and reach > 0.64:
                    return True
                if (
                    tag in ("Standard Tag", "Ethereal Tag")
                    and not blue_in_stock(s)
                    and a <= 4
                    and reach >= 1.12
                    and not ongoing
                    and cash(s) < 27
                ):
                    return True
                if (
                    tag == "Meteor Tag"
                    and ("j_constellation" in k or "v_telescope" in (s.get("used_vouchers") or {}))
                    and reach > 0.86
                ):
                    return True
                if tag == "Charm Tag" and not ongoing and a <= 3 and reach > 1.1 and cash(s) >= 12:
                    return True
                if tag == "D6 Tag" and "j_flash" in k and reach > 1.18 and cash(s) > 25:
                    return True
        if tag == "Investment Tag" and a <= 4 and cash(s) < 25:
            if small:
                return self.panel.weakness(s) > 1.02 or a == 1
            return self.panel.weakness(s) > 1.52 and bool(k)
        if tag == "Economy Tag" and cash(s) >= 14 and a < 7 and self.panel.weakness(s) > 1.32:
            return True
        if "j_madness" in k or (
            a < 5
            and any(
                q in k
                for q in ("j_green_joker", "j_square", "j_ride_the_bus", "j_trousers", "j_supernova")
            )
        ):
            return False
        if (
            "j_throwback" in k
            and a <= 8
            and (cash(s) < 17 or a == 8)
            and self.panel.weakness(s) > 1.16
            and w["tag"] > 0.88
        ):
            return True
        if not small:
            return False
        if tag == "Coupon Tag" and cash(s) < 14 and a <= 5:
            return True
        if a >= 5 and tag in ("Negative Tag", "Polychrome Tag") and cash(s) <= 27 and w["tag"] > 0.94:
            return True
        return False

    def planet_value(self, s, name):
        if self.adaptive:
            estimate = self.adaptive.planet_value(s, name)
            if estimate is not None:
                return estimate
        v = super().planet_value(s, name)
        k = jnames(s)
        if name == "c_mercury":
            v += 3.9 * self.w["planet_pair"] + 1.7 * k.count("j_supernova")
        score = self.panel.sample(s, area(s, "jokers"))
        kind = next((k for k, p in PLANETS.items() if name == "c_" + p), None)
        if kind:
            rate = score["freq"].get(kind, 0)
            v += min(5.0, rate * 10)
            if (
                rate < 0.10
                and s["ante_num"] > 3
                and name not in ("c_mercury", "c_uranus")
                and "j_constellation" not in k
            ):
                v -= 2.75
        if name == "c_uranus":
            v += 1.6
        if name in ("c_jupiter", "c_saturn") and early(s):
            v += 1.0
        if name == "c_pluto" and ("j_burnt" in k or "j_card_sharp" in k):
            v += 2
        if planet(s) == name:
            v += 4.9 if s["ante_num"] < 6 else 3.2
        total = v + better_planet(self.panel, s, name)
        if self.planet_comparison and s.get("state") in ("SHOP", "SMODS_BOOSTER_OPENED"):
            return levels.price_value(self.panel, s, name, total)
        return total

    def tarot_value(self, s, n):
        v = super().tarot_value(s, n)
        k = jnames(s)
        if n == "c_heirophant" and "j_hanging_chad" in k:
            v += 4
        if n == "c_magician" and ("j_hanging_chad" in k or "j_oops" in k or "j_lucky_cat" in k):
            v += 4
        if n in ("c_moon", "c_world", "c_sun", "c_star") and closing.protect_blackboard(self, s):
            if n in ("c_moon", "c_world"):
                v += 7
            elif not set(k) & {
                "j_rough_gem",
                "j_bloodstone",
                "j_lusty_joker",
                "j_greedy_joker",
                "j_fortune_teller",
                "j_campfire",
                "j_flower_pot",
                "j_seeing_double",
                "j_tribe",
            } and planet(s) not in ("c_jupiter", "c_neptune", "c_ceres", "c_eris"):
                return -12.0
        if n == "c_world" and ("j_wrathful_joker" in k or "j_arrowhead" in k):
            v += 3
        if n == "c_death":
            if any(
                (mod(c).get("seal") or "") in ("BLUE", "RED", "PURPLE") or edition(c)
                for c in area(s, "hand")
            ):
                v += 6
            else:
                v -= 4
        if n == "c_devil" and s["ante_num"] <= 5:
            v += 3
        if n == "c_justice":
            v += 4.2 if s["ante_num"] >= 4 else 0.8
        if n == "c_temperance" and sum(selling(c) for c in area(s, "jokers")) >= 9:
            v += 10
        if n == "c_hermit" and s["money"] >= 9:
            v += 12
        if n == "c_immolate":
            v += 11
        if (
            n in ("c_incantation", "c_familiar", "c_grim")
            and "j_hologram" in k
            and not any(mod(c).get("seal") == "BLUE" for c in area(s, "hand"))
        ):
            v = {"c_incantation": 27, "c_familiar": 25, "c_grim": 18}[n]
        if n == "c_hex" and len(k) == 1 and not edition(area(s, "jokers")[0]):
            v = 22
        if (
            n == "c_ankh"
            and len(k) == 1
            and not rent(area(s, "jokers")[0])
            and not mod(area(s, "jokers")[0]).get("perishable")
        ):
            v = 19
        if n == "c_wraith" and cash(s) <= 6 and capacity(s) > 0:
            v = 16
        if n == "c_trance" and s["ante_num"] <= 6:
            v += 25 if not blue_in_stock(s) else 18
        if (
            n == "c_immolate"
            and any(mod(c).get("seal") == "BLUE" for c in area(s, "hand"))
            and cash(s) >= 15
        ):
            v -= 13
        if n == "c_deja_vu" and "j_photograph" in k:
            v += 5
        if n == "c_hanged_man" and "j_caino" in k:
            v = 35
        if n == "c_star" and "j_greedy_joker" not in k:
            v -= 2
        if n == "c_fool" and self.prev_key in (
            "c_hermit",
            "c_temperance",
            "c_mercury",
            "c_uranus",
            "c_justice",
            "c_chariot",
        ):
            v += 5
        if n == "c_wheel_of_fortune" and v > 0:
            v += 1.0
        if n in ("c_death", "c_cryptid"):
            if any(mod(c).get("seal") == "BLUE" for c in area(s, "hand")):
                v += 32
            elif s["state"] == "SHOP" and s["ante_num"] <= 6 and blue_in_stock(s):
                v += 15
        if n == "c_fool" and self.prev_key == planet(s):
            v += 12
        return v

    def use(self, s):
        # A late Campfire can turn unwanted consumables into a multiplicative
        # effect. Avoid selling an important planet, income or rescue tarot.
        if s["state"] == "SHOP" and "j_campfire" in jnames(s) and s["ante_num"] >= 4:
            for i, c in enumerate(area(s, "consumables")):
                n = c["key"]
                if "sell" + n in self.invalid:
                    continue
                if n in (
                    "c_hermit",
                    "c_temperance",
                    "c_soul",
                    "c_justice",
                    "c_chariot",
                    "c_black_hole",
                    "c_emperor",
                    "c_high_priestess",
                    "c_trance",
                ):
                    continue
                if s_type(c) == "PLANET" and (
                    self.planet_value(s, n) > 8 or "j_constellation" in jnames(s)
                ):
                    continue
                return act("sell", consumable=i)
        return super().use(s)

    def targets(self, s, n):
        board_choice = closing.suit_targets(self, s, n)
        if board_choice is not None:
            return board_choice
        if (
            n in ("c_death", "c_cryptid")
            and s["state"] == "SELECTING_HAND"
            and s["ante_num"] <= 6
            and slots(s)
            and blue_in_stock(s)
            and not any(mod(c).get("seal") == "BLUE" for c in area(s, "hand"))
        ):
            return []
        return improve_targets(s, n, super().targets(s, n))

    def admissible(self, s, c):
        name = altkind(c)
        if name == "ceremonial":
            return False
        if (
            name != "madness"
            and "j_madness" in jnames(s)
            and picking_regular(s)
            and not mod(c).get("eternal")
        ):
            # A sole unprotected Joker would be lost before scoring. Free offers may be sold.
            if s.get("state") == "SHOP" and price(c) > 0 and not sacrifices(s, area(s, "jokers")):
                return False
        if mod(c).get("eternal"):
            if name in ("egg", "diet_cola", "invisible", "luchador", "sell"):
                return False
            if rent(c) and not critical(s) and not (s["ante_num"] >= 6 and cash(s) >= 19):
                return False
        if name == "madness" and (s["ante_num"] > 3 or rent(c) or mod(c).get("perishable")):
            return False
        if name == "invisible" and s["ante_num"] >= 8:
            return False
        return True

    def prime_rental(self, s, c, gain, weak):
        if mod(c).get("eternal") or not rent(c) or any(rent(j) for j in area(s, "jokers")):
            return False
        name = altkind(c)
        if name not in (
            "card_sharp",
            "blackboard",
            "burnt",
            "certificate",
            "duo",
            "cavendish",
            "blueprint",
            "brainstorm",
            "hologram",
            "constellation",
            "stuntman",
        ):
            return False
        funded = any(altkind(j) in CASH and CASH[altkind(j)] >= 3 for j in area(s, "jokers"))
        if name == "certificate" and s["ante_num"] <= 4 and not blue_in_stock(s):
            return weak > 1.32 and (cash(s) >= 26 or funded) and gain > -0.07
        if name == "burnt" and s["ante_num"] <= 5 and "j_burglar" not in jnames(s):
            return (cash(s) >= 21 or funded) and weak >= 0.84
        if name in ("constellation", "hologram") and not funded:
            return False
        return (gain > 0.21 and (cash(s) >= 25 or (cash(s) >= 13 and funded))) or (
            gain > 0.43 and weak < 0.86
        )

    def accept_rent(self, s, c, value, gain, weak):
        a = s["ante_num"]
        return bool(
            self.prime_rental(s, c, gain, weak)
            or (gain > 0.52 and weak < 0.76 and not mod(c).get("eternal"))
            or (gain > 0.3 and a >= 4 and (cash(s) >= 20 or weak < 0.64))
            or (gain > 0.18 and a >= 6)
            or (gain > 0.19 and value > 15 and cash(s) >= 27 and altkind(c) in CORE)
            or (gain > 0.12 and a >= 7 and weak < 0.65)
        )

    def pack(self, s):
        group = area(s, "pack")
        js = area(s, "jokers")
        ks = jnames(s)
        w = self.w
        if self.pack_swap:
            want = self.pack_swap
            self.pack_swap = None
            for i, c in enumerate(group):
                if c["key"] == want and capacity(s) > 0:
                    return act("pack", card=i)
        if any(key(q) in spectral.PAIR for q in group):
            branch = spectral.follow(self, s)
            if branch:
                return branch
        else:
            self.pending = None
        if group and s_type(group[0]) == "JOKER":
            opts = []
            for i, c in enumerate(group):
                if "pack" + c["key"] in self.invalid:
                    continue
                if not self.admissible(s, c):
                    continue
                v, j, g = self.panel.replace(s, c, True)
                if j is not None and "sell" + js[j]["key"] in self.invalid:
                    continue
                prime = bool(rent(c) and self.prime_rental(s, c, g, self.panel.weakness(s)))
                if self.link:
                    premium = tempo.priority(s, c, self.panel.weakness(s), g, j, pack=True)
                    if premium:
                        v = max(v + premium * 0.72, premium)
                        prime = prime or bool(rent(c))
                if prime:
                    v = max(v, 9.0)
                if mod(c).get("eternal") and (
                    rent(c)
                    and s["ante_num"] < 5
                    or (v < 5.5 or v < 10 and g < 0.25)
                    and "j_madness" not in ks
                ):
                    continue
                if (
                    rent(c)
                    and not prime
                    and not (
                        (
                            not mod(c).get("eternal")
                            and not any(rent(j) for j in js)
                            and g > 0.37
                            and self.panel.weakness(s) < 0.78
                        )
                        or (g > 0.95 and v > 11 and cash(s) > 10)
                        or (s["ante_num"] >= 4 and g > 0.23 and cash(s) >= 15)
                        or (s["ante_num"] >= 5 and g > 0.16)
                        or (s["ante_num"] >= 6 and altkind(c) == "burglar" and g > 0.09)
                        or (v > 10 and cash(s) > 25)
                    )
                ):
                    continue
                if (
                    altkind(c) == "madness"
                    and s["ante_num"] > 3
                    and not any(mod(j).get("eternal") for j in js)
                ):
                    continue
                if "j_madness" in ks and mod(c).get("eternal") and not rent(c):
                    v += 6
                if j is None and not rent(c) and usable(c) and "j_red_card" not in ks:
                    v = max(v, 0.5)
                if "j_red_card" in ks and s.get("pack_choices", 1) == 1 and g < 0.13 and v < 13:
                    continue
                if v > 0:
                    opts.append((v, i, j))
            if opts:
                v, i, j = max(opts)
                if j is not None:
                    self.pack_swap = group[i]["key"]
                    return act("sell", joker=j)
                return act("pack", card=i)
            return act("pack", skip=True)
        if group and s_type(group[0]) in ("DEFAULT", "ENHANCED"):
            opts = []
            for i, c in enumerate(group):
                if "pack" + c["key"] in self.invalid:
                    continue
                m = mod(c)
                v = {"BLUE": (36 if s["ante_num"] <= 6 else 13), "PURPLE": 11, "RED": 5, "GOLD": 3}.get(
                    m.get("seal"), 0
                )
                v += {"FOIL": 7, "POLYCHROME": 7, "HOLO": 6}.get(edition(c), 0)
                v += {"BONUS": 4, "MULT": 3, "STEEL": 4, "GOLD": 5, "GLASS": 4, "LUCKY": 2}.get(
                    m.get("enhancement"), 0
                )
                if "j_hologram" in ks:
                    v += 10
                v += int(rank(c) in FACES) * w["faces"] + val(rank(c)) * 0.15
                skip_mult = "j_red_card" in ks and "j_hologram" not in ks and s.get("pack_choices", 1) == 1
                cutoff = (
                    16 if skip_mult else 3 if "j_hologram" in ks else 7.5 if s["ante_num"] <= 5 else 9.0
                )
                if v >= cutoff:
                    opts.append((v, i))
            if opts:
                return act("pack", card=max(opts)[1])
            return act("pack", skip=True)
        elif group and s_type(group[0]) in ("PLANET", "TAROT", "SPECTRAL"):
            if any(key(c) == "c_soul" for c in group) and capacity(s) <= 0:
                weakest = min(
                    (
                        (potential(c, s, w), i)
                        for i, c in enumerate(js)
                        if usable(c) and edition(c) != "NEGATIVE" and "sell" + key(c) not in self.invalid
                    ),
                    default=(99, None),
                )
                if weakest[0] < 12 and "packc_soul" not in self.invalid:
                    return act("sell", joker=weakest[1])
            if (
                "j_red_card" in ks
                and s.get("pack_choices", 1) == 1
                and not any(
                    c["key"]
                    in (
                        "c_soul",
                        "c_black_hole",
                        "c_temperance",
                        "c_hermit",
                        "c_justice",
                        "c_heirophant",
                        "c_mercury",
                        "c_trance",
                        planet(s),
                    )
                    for c in group
                )
            ):
                if "j_constellation" not in ks:
                    return act("pack", skip=True)
        return super().pack(s)

    def shop(self, s):
        if self.lease:
            bridge = leases.shop(self, s)
            if bridge:
                return bridge
        if not self.swap:
            bonus = leases.take(self, s, immediate=True)
            if bonus:
                return bonus
        w = self.w
        js = area(s, "jokers")
        ks = jnames(s)
        cap = capacity(s)
        cont = capacity(s, "consumables")
        a = s["ante_num"]
        money = cash(s)
        self.maxcash = max(self.maxcash, money)
        closing.plan_route(self, s)
        final = closing.last_visit(s, w)
        boss_shop = critical(s)
        self.keep_fee = bool(
            money >= 10
            and s.get("_closing_route") != "boss_tag"
            and self.can_roll(s)
            and self.difficult_boss(s)
            and (final or s["blinds"]["big"]["status"] in ("DEFEATED", "SKIPPED"))
        )
        weak = self.panel.weakness(s)
        if boss_shop:
            s["_terminal_market"] = closing.terminal_snapshot(self, s)
        risk = max(0.77, min(1.25, w["risk"]))
        boss_next = s["blinds"]["big"]["status"] in ("DEFEATED", "SKIPPED")
        # Observed R5/R6 pass rates from completed training shops: at coverage
        # 0.75..1.0 the next regular played blind was cleared about 9/10 times.
        # Preserve interest through a modest shortfall; save emergency rolls for
        # lower coverage and bosses on which a hand can be disabled.
        alert = 0.84 if a <= 2 else 0.76 if a < 7 else 0.87
        if boss_next:
            alert += 0.09
        urgent = weak < alert * risk
        early_short = (a == 2 and weak < 0.78 * risk and (len(js) <= 2 or boss_next)) or (
            a == 3 and weak < 0.64 * risk
        )
        in_danger = weak < (0.61 if a <= 2 or boss_next or a >= 7 else 0.54) * risk

        clear = self.panel.pass_chance(s, js, self.panel.sample(s, js))
        if clear is not None:
            urgent = (clear < 0.914 or (urgent and clear < 0.97)) if a < 7 else (urgent or clear < 0.94)
            in_danger = clear < (0.63 if a <= 4 else 0.71) or (in_danger and clear < 0.82)
            if a <= 3:
                early_short = (early_short and clear < 0.9) or clear < 0.68
        poor = money < 17 and a <= 4 and weak > 0.93

        has_flat = any((altkind(q) in FLAT or edition(q) == "HOLO") and active(q) for q in js)
        has_chips = any(altkind(q) in CHIP or edition(q) == "FOIL" for q in js)
        rent_now = sum(rent(c) for c in js)
        need_product = a >= 4 and not any(
            altkind(j)
            in (
                "cavendish",
                "blackboard",
                "photograph",
                "card_sharp",
                "hologram",
                "stencil",
                "constellation",
                "duo",
                "baseball",
                "madness",
                "ramen",
                "burglar",
                "ancient",
                "blueprint",
                "brainstorm",
                "seeing_double",
            )
            for j in js
        )
        endgame = a >= 7
        fading = any(mod(j).get("perishable") in (1, 2) and potential(j, s, w) > 5 for j in js)
        protected = (
            a <= 5
            and not in_danger
            and ((clear is not None and clear > 0.895) or (clear is None and weak > 1.04))
        )
        if self.swap:
            i, want = self.swap
            self.swap = None
            if (
                i < len(area(s, "shop"))
                and area(s, "shop")[i]["key"] == want
                and price(area(s, "shop")[i]) <= money
                and cap > 0
            ):
                return act("buy", card=i)
        if picking_regular(s) and any(key(j) == "j_madness" and active(j) for j in js):
            targets = sacrifices(s, js)
            if len(targets) == 1 and "sell" + key(js[targets[0]]) not in self.invalid:
                return act("sell", joker=targets[0])
        for i, c in enumerate(js):
            if "sell" + key(c) in self.invalid or not usable(c):
                continue
            if (
                not active(c)
                or (
                    key(c) == "j_diet_cola"
                    and not (boss_next and s["blinds"]["boss"]["name"] == "Verdant Leaf")
                )
                or (key(c) == "j_invisible" and currently(c) == 2)
                or (
                    rent(c)
                    and a < 6
                    and money < 25
                    and len(js) > 1
                    and self.panel.sample(s, [q for q in js if q != c])["proj"] > target_score(s) * 1.44
                    and (potential(c, s, w) < 9 or len(js) >= 4)
                    and not (
                        key(c) in market.PILLARS
                        and (
                            money >= 15
                            or key(c)
                            in ("j_burnt", "j_blueprint", "j_brainstorm", "j_hologram", "j_constellation")
                        )
                    )
                )
            ):
                return act("sell", joker=i)
        if "j_stencil" in ks:
            cleaner = trim(self.panel, s, forbid=self.invalid)
            if cleaner:
                self.sold.add(key(js[cleaner[1]]))
                return act("sell", joker=cleaner[1])
        egg = capital.convert_egg(self, s)
        if egg is not None:
            self.sold.add(key(js[egg]))
            return act("sell", joker=egg)
        self.must_cash = bool(urgent or in_danger or weak < 0.95)
        plan = self.use(s)
        if plan and (boss_shop or self.purchases < 16):
            self.purchases += 1
            return plan
        if self.purchases >= 16 and not boss_shop:
            return act("next_round")
        if cont == 0:
            if final:
                replace = closing.clear_slot(self, s)
                if replace is not None:
                    self.sold.add(key(area(s, "consumables")[replace]))
                    return act("sell", consumable=replace)
            for i, c in enumerate(area(s, "consumables")):
                if (
                    c["key"]
                    in (
                        "c_fool",
                        "c_judgement",
                        "c_wheel_of_fortune",
                        "c_hex",
                        "c_ankh",
                        "c_wraith",
                        "c_sigil",
                        "c_ouija",
                        "c_ectoplasm",
                        "c_familiar",
                        "c_incantation",
                        "c_emperor",
                        "c_high_priestess",
                        "c_grim",
                    )
                    and "sell" + c["key"] not in self.invalid
                ):
                    return act("sell", consumable=i)
        opts = []
        s.pop("_early_standard", None)
        self.panel.observed_options = {} if decision_set.enabled(self, s) else None
        budget = self.adaptive.budget(s, clear, weak, final, self.keep_fee) if self.adaptive else None
        hurdle = (
            market.alternatives(s, w, weak, in_danger, urgent, need_product, fading) if not final else 0.0
        )

        bank_opening = bool(
            self.trial["reserve_first"]
            and a == 1
            and not boss_next
            and money <= 9
            and s["blinds"]["small"]["status"] == "DEFEATED"
            and not in_danger
        )
        discovery = bool(
            self.trial["look_for_engine"]
            and 3 <= a <= 6
            and not in_danger
            and not final
            and not self.refills
            and money >= 25 + s["round"]["reroll_cost"]
            and (need_product or a == 3 or fading)
            and "j_bull" not in ks
        )

        def offer(v, c, idx, feature, reason="", sale=None, extra=0):
            name = c["key"]
            p = price(c)
            changed = getattr(self.panel, "last_value_change", 0.0) if name.startswith("j_") else 0.0
            if feature == "voucher" and name in market.ECON | {
                "v_telescope",
                "v_grabber",
                "v_nacho_tong",
                "v_wasteful",
                "v_paint_brush",
            }:
                changed = state_value.voucher(
                    w, s, js, self.panel.sample(s, js), target_score(s), name, clear
                )
                v += changed
            if name in self.invalid or name in self.sold:
                return
            if (
                protected
                and p > 0
                and name in ("v_directors_cut", "v_retcon")
                and money < 38
                and not self.difficult_boss(s)
            ):
                return
            if sale is not None and ("sell" + key(js[sale]) in self.invalid or not usable(js[sale])):
                return
            credit = selling(js[sale]) if sale is not None else 0
            remain = money + credit - p
            if p > 0 and remain < 0:
                return
            if (
                self.income_priority
                and not urgent
                and not in_danger
                and supply.hold(s, c, weak, clear, sale, reason, v)
            ):
                return
            if self.develop_priority and not in_danger and feature in ("card", "voucher", "pack"):
                delta, override = supply.build(s, c, weak, urgent, final)
                v += delta
                reason = reason or override
            if self.link and not final and not in_danger and not name.startswith("j_"):
                v, reason = tempo.offer(s, c, weak, urgent, clear, reason, v)
            if bank_opening and p > 0:
                if feature == "pack":
                    return
                if (
                    feature == "card"
                    and name not in market.PILLARS
                    and name not in market.FUND
                    and altkind(c) not in CORE
                    and edition(c) not in ("HOLO", "FOIL")
                    and (v < 24 or js)
                ):
                    return
            if discovery and p > credit and remain < 25 + s["round"]["reroll_cost"]:
                if feature == "pack" and not any(
                    k in ks for k in ("j_red_card", "j_constellation", "j_hologram")
                ):
                    if name.startswith("p_standard") and not blue_in_stock(s) and a <= 4:
                        pass
                    elif name.startswith("p_celestial") and "v_telescope" in (
                        s.get("used_vouchers") or {}
                    ):
                        pass
                    elif name.startswith("p_buffoon") or name.startswith("p_arcana") and v >= 11:
                        pass
                    elif v < 15 and weak > 0.78:
                        return
                if (
                    feature == "card"
                    and name not in market.PILLARS
                    and name not in market.FUND
                    and name not in ("c_hermit", "c_mercury", "c_temperance", "c_death", planet(s))
                    and not reason
                    and v < 12
                ):
                    return
            if (
                self.keep_fee
                and remain < 10
                and name not in ("c_temperance", "c_hermit", "j_luchador", "j_chicot")
                and not (name == "j_mr_bones" and money >= price(c) + 10)
            ):
                return
            carry = rent_now - (rent(js[sale]) if sale is not None else 0) + extra
            lost = 0 if boss_shop else interest(s, money - rent_now) - interest(s, remain - carry)
            full_price = max(0, p - credit) + max(0, lost) * 2.4
            below = remain - carry < 25
            if not self.adaptive and p + extra > credit and below and not (reason or final):
                return
            cost = (
                full_price
                * w["price"]
                * (0.17 if final else 0.47 if in_danger else 0.82 if below else 0.49)
            )
            if boss_shop:
                # No future interest or cash goal after a win. Price visible
                # score losses and the option of buying an alternative.
                cash_loss = closing.lost_strength(s, remain, self.panel, self.keep_fee)
                remaining_after = remain - 10 * int(self.keep_fee)
                other_cost = s["round"].get("reroll_cost", 5)
                cost = 42 * cash_loss + (
                    0.08 * max(0, p - credit) if remaining_after >= other_cost + 1 else 0.0
                )
            if self.adaptive:
                cost += self.adaptive.price(s, budget, remain - carry, p - credit, lost, reason, final)
                if feature == "pack" and name.startswith("p_standard"):
                    priced = financing.cost(w, s, c, p, budget[0], v - cost)
                    if priced:
                        cost += priced["penalty"]
                        prior = s.get("_early_standard")
                        if not prior or priced["net"] > prior["net"]:
                            s["_early_standard"] = priced
            v -= cost
            if (
                not self.adaptive
                and not reason
                and p > credit
                and not final
                and feature in ("card", "pack", "voucher")
            ):
                if v < hurdle and (name not in market.PILLARS or v < 1):
                    return
            if v > 0:
                opts.append(
                    (
                        v,
                        {feature: idx},
                        sale,
                        dict(
                            item=name,
                            before=money,
                            after=remain,
                            interest_change=-lost,
                            reason=reason or ("last shop" if final else "surplus"),
                            power=round(weak, 2),
                            p_clear=round(clear, 4) if clear is not None else None,
                            utility=round(v, 3),
                            cost=round(cost, 3),
                            hurdle=round(hurdle, 3),
                            value_change=round(changed, 4),
                        ),
                    )
                )

        for i, c in enumerate(area(s, "shop")):
            n = c["key"]
            p = price(c)
            typ = s_type(c)
            name = altkind(c)
            if n in self.invalid or n in self.sold:
                continue
            if typ == "JOKER":
                if p > money + max([selling(x) for x in js if usable(x)] + [0]) and p > 0:
                    continue
                if not self.admissible(s, c):
                    continue
                v, sale, gain = self.panel.replace(s, c)
                first_multiplier = name in (
                    "hologram",
                    "constellation",
                    "card_sharp",
                    "blackboard",
                    "duo",
                    "cavendish",
                    "baseball",
                    "seeing_double",
                ) and not any(
                    key(q)
                    in (
                        "j_hologram",
                        "j_constellation",
                        "j_card_sharp",
                        "j_blackboard",
                        "j_duo",
                        "j_cavendish",
                        "j_baseball",
                        "j_seeing_double",
                    )
                    and not mod(q).get("perishable")
                    for q in js
                )
                if (
                    first_multiplier
                    and not rent(c)
                    and not mod(c).get("perishable")
                    and a <= 5
                    and gain > -0.12
                ):
                    v += 5.5 * w["product"]
                earnings = (
                    supply.income(s, c, weak)
                    if self.income_priority and not urgent and not in_danger and sale is None
                    else 0.0
                )
                repeat = (
                    supply.durable(s, c, sale, weak, gain)
                    if self.develop_priority and not in_danger
                    else 0.0
                )
                if self.revenue and not in_danger and not urgent:
                    earnings = max(earnings, tempo.revenue(s, c, weak, sale))
                if self.link and not in_danger and not urgent:
                    premium = tempo.priority(s, c, weak, gain, sale)
                    if premium:
                        repeat = max(premium, repeat)
                        v += premium * 0.46
                if repeat:
                    v = max(v + repeat * 0.65, repeat)
                if earnings:
                    v = max(v + 4.0, earnings)
                prime = self.prime_rental(s, c, gain, weak)
                if prime:
                    v = max(v, 10 + 7 * max(0, gain))
                rescue = bool(
                    rent(c)
                    and not mod(c).get("eternal")
                    and gain >= 0.28
                    and (in_danger or weak < 0.81 or (clear is not None and clear < 0.8))
                    and (
                        not rent_now
                        or (sale is not None and rent(js[sale]))
                        or (
                            self.adaptive
                            and gain >= 0.28
                            and (in_danger or (clear is not None and clear < 0.70))
                        )
                    )
                )
                if rescue:
                    v = max(v, 8.8 + 5 * gain)
                if v < 0.1 and p > 0:
                    continue
                if sale is not None and gain < -0.18 and not (weak > 1.8 and v >= 8):
                    continue
                if rent(c) and not final:
                    if (
                        rent_now
                        and not (sale is not None and rent(js[sale]))
                        and a <= 5
                        and not (self.adaptive and rescue)
                    ):
                        continue
                    # A short, affordable rental may be worthwhile when the
                    # gain is mostly in future wins. Do not stack rental costs.
                    growing_lease = bool(
                        not rent_now
                        and not mod(c).get("eternal")
                        and getattr(self.panel, "last_value_change", 0.0) > 5.0
                        and gain > -0.06
                        and money - p >= 17
                        and weak >= 0.89
                    )
                    if (
                        not rescue
                        and not growing_lease
                        and not repeat
                        and not self.accept_rent(s, c, v, gain, weak)
                    ):
                        continue
                if mod(c).get("eternal") and not (
                    "j_madness" in ks or name in CORE or a >= 6 or gain >= 0.42 or edition(c) == "NEGATIVE"
                ):
                    if v < 11 or (a <= 4 and name in CASH and not edition(c)):
                        continue
                required = (
                    "survival" if rescue else "core" if prime or repeat else "income" if earnings else ""
                )
                if name in CORE and v > 7 and not rent(c) and (a <= 4 or gain >= 0.08 or weak > 1.1):
                    required = "core"
                if (
                    name in CASH
                    and v >= 6
                    and a <= 4
                    and not rent(c)
                    and not mod(c).get("eternal")
                    and sale is None
                    and (
                        weak > 0.89
                        or name in ("golden", "mail", "trading", "riff_raff", "rocket", "certificate")
                    )
                ):
                    required = "income"
                if (
                    not has_chips
                    and (name in CHIP or edition(c) == "FOIL")
                    and gain > 0.18
                    and not rent(c)
                    and a <= 4
                ):
                    v += 2.2 * w["chips"]
                    if a >= 2 and weak < 1.36:
                        required = "core"
                if gain >= (0.22 if a <= 3 else 0.17) and (weak < 1.26 or a >= 4):
                    required = "survival"
                if gain > 0.45 and (len(js) < 2 or a > 2):
                    required = "core"
                if urgent and (gain >= 0.095 or (in_danger and v > 5 and gain > 0.02)):
                    required = "survival"
                if (
                    name in ("campfire", "invisible", "astronomer")
                    and v > 12
                    and gain >= 0.07
                    and not rent(c)
                    and money >= 23
                ):
                    required = "core"
                if name in ("mr_bones", "luchador", "chicot") and gain > 0.12 and (a >= 7 or boss_next):
                    required = "boss"
                if (
                    a <= 2
                    and (not has_flat or len(js) <= 1)
                    and (
                        name in FLAT
                        or edition(c) == "HOLO"
                        or name in ("stuntman", "blue_joker", "banner", "ice_cream")
                    )
                    and gain > 0.16
                ):
                    required = "survival"
                    v += 2.7
                if (
                    a <= 3
                    and weak > 1.7
                    and not urgent
                    and gain < 0.24
                    and name not in CORE
                    and name not in CASH
                    and money < 25
                ):
                    required = ""
                if a <= 3 and weak > 1.5 and mod(c).get("perishable") and gain < 0.25:
                    required = ""
                if not js and name in GROW and gain < 0.10 and a <= 2 and money < 10 and not edition(c):
                    v *= 0.64
                if (
                    protected
                    and not rent(c)
                    and not mod(c).get("eternal")
                    and name in CASH
                    and a <= 4
                    and sale is None
                ):
                    if (
                        n in market.FUND
                        and weak > 0.96
                        and not (
                            name == "satellite" and sum(x["level"] > 1 for x in s["hands"].values()) < 3
                        )
                    ):
                        v += 3.5 * w["economy"]
                        required = "income"
                if (
                    protected
                    and len(js) >= 2
                    and name not in CORE
                    and n not in market.FUND
                    and n not in market.PILLARS
                    and n not in market.DEFENSIVE
                    and (gain < 0.335 or (weak > 1.5 and gain < 0.5))
                ):
                    required = ""
                if (
                    required == "survival"
                    and a <= 4
                    and not urgent
                    and weak > 1.16
                    and mod(c).get("perishable")
                    and len(js) >= 3
                    and gain < 0.38
                ):
                    required = ""
                if (
                    a <= 4
                    and rent(c)
                    and not in_danger
                    and n not in market.PILLARS
                    and (gain < 0.50 or weak > 0.92)
                    and money < 32
                ):
                    continue
                if (
                    a <= 4
                    and not in_danger
                    and mod(c).get("eternal")
                    and name not in CORE
                    and "j_madness" not in ks
                    and n not in market.PILLARS
                    and edition(c) != "NEGATIVE"
                ):
                    bound = 0.51 if any(mod(x).get("eternal") for x in js) else 0.35
                    if gain < bound or (weak > 1.24 and len(js) > 2):
                        continue
                if not rent(c) and not mod(c).get("eternal") and a <= 4 and gain > -0.12:
                    if (
                        n
                        in (
                            "j_golden",
                            "j_mail",
                            "j_trading",
                            "j_rocket",
                            "j_gift",
                            "j_cloud_9",
                            "j_riff_raff",
                            "j_to_the_moon",
                            "j_egg",
                        )
                        and sale is None
                        and weak >= 1.02
                        and not in_danger
                    ):
                        v += 3.8 * w["economy"]
                        required = "income"
                    if n == "j_vagabond" and money - p <= 4 and len(js) >= 1 and weak >= 1.1:
                        v += 11
                        required = "income"
                    if (
                        n in ("j_mime", "j_dna")
                        and blue_in_stock(s)
                        and weak > 1.21
                        and money >= 22
                        and v >= 8
                    ):
                        required = "core"
                if p == 0 and usable(c) and not rent(c) and sale is None:
                    v = max(v, 0.25)
                if v > 0:
                    offer(v, c, i, "card", required, sale, extra=rent(c))
            elif typ in ("TAROT", "PLANET") and cont > 0:
                v = self.planet_value(s, n) if typ == "PLANET" else self.tarot_value(s, n) * w["tarot"]
                if (
                    self.planet_comparison
                    and typ == "PLANET"
                    and n in levels.BY_ITEM
                    and (a >= 3 or in_danger)
                    and (in_danger or urgent or final or money - p >= 25)
                ):
                    lift = levels.lift(self.panel, s, n)
                    if lift >= (0.055 if final else 0.112 if urgent else 0.15):
                        offer(
                            max(v, 9.5 + lift * 20),
                            c,
                            i,
                            "card",
                            "survival" if urgent or in_danger else "",
                        )
                        continue
                earns = (n == "c_hermit" and money >= 9) or (
                    n == "c_temperance" and sum(selling(j) for j in js) >= 6
                )
                if (
                    n == "c_fool"
                    and self.prev_key in ("c_hermit", "c_temperance")
                    and (
                        (self.prev_key == "c_hermit" and money >= 11)
                        or (self.prev_key == "c_temperance" and sum(selling(j) for j in js) >= 7)
                    )
                ):
                    earns = True
                if n == "c_hermit" and a <= 3 and money >= p + 2 and weak > 1.12 and not urgent:
                    earns = True
                if earns:
                    v += 30
                if (
                    "j_campfire" in ks
                    and a >= 4
                    and (money >= 27 or urgent or final)
                    and not earns
                    and selling(c) + 2 >= p
                ):
                    offer(10 if urgent else 7, c, i, "card", "survival" if urgent else "")
                if n == "c_judgement" and cap <= 0:
                    continue
                if n == "c_fool" and not self.prev_key:
                    continue
                why = "income" if earns else ""
                if n == "c_hanged_man" and "j_caino" in ks:
                    why = "core"
                if (
                    urgent
                    and v >= 6
                    and (typ == "PLANET" or in_danger or (n == "c_justice" and "j_hanging_chad" in ks))
                    and (a >= 3 or n in ("c_jupiter", "c_saturn", "c_uranus", "c_mercury", "c_judgement"))
                ):
                    why = "survival"
                if "j_constellation" in ks and typ == "PLANET":
                    why = "core"
                if (
                    a <= 2
                    and money < 21
                    and not (
                        n == (planet(s) if self.adaptive else "c_mercury")
                        and a == 2
                        and money >= 18
                        and weak < 1.4
                    )
                    and not in_danger
                    and not earns
                    and not final
                    and not (self.develop_priority and n == planet(s) and money - p >= 14 and a == 2)
                    and "j_constellation" not in ks
                    and p > 0
                ):
                    continue
                if (
                    typ == "PLANET"
                    and not self.adaptive
                    and n not in ("c_uranus", "c_mercury", "c_jupiter", "c_saturn", "c_pluto")
                    and "j_constellation" not in ks
                    and p > 0
                    and v < 9
                ):
                    continue
                if "j_constellation" not in ks and not earns and not final:
                    if poor and (v < 8 or not in_danger):
                        why = ""
                    if (
                        a >= 4
                        and urgent
                        and v < 8
                        and n
                        not in (
                            "c_justice",
                            "c_chariot",
                            "c_hermit",
                            "c_temperance",
                            "c_mercury",
                            "c_uranus",
                            "c_heirophant",
                        )
                    ):
                        continue
                if (
                    n == (planet(s) if self.adaptive else "c_mercury")
                    and a == 2
                    and money >= 18
                    and weak < 1.4
                ):
                    why = "core"
                if n == "c_death" and blue_in_stock(s) and money >= 24 and a <= 5 and not urgent:
                    why = "core"
                if n in ("c_justice", "c_chariot") and s["blinds"]["boss"]["name"] in (
                    "The Needle",
                    "The Wall",
                    "Violet Vessel",
                    "The Flint",
                    "Crimson Heart",
                ):
                    v += 7 if n == "c_justice" else 4
                    if a >= 3 and (money >= 16 or boss_next):
                        why = "boss"
                if n == "c_justice" and a >= 5:
                    why = "survival"
                if n == "c_justice" and "j_hanging_chad" in ks:
                    why = "core"
                if (
                    not final
                    and not earns
                    and a >= 4
                    and "j_constellation" not in ks
                    and "j_fortune_teller" not in ks
                ):
                    if (
                        typ == "PLANET"
                        and v < 8
                        and n != (planet(s) if self.adaptive else "c_mercury")
                        and p > 0
                    ):
                        continue
                    if (
                        typ == "TAROT"
                        and n
                        not in (
                            "c_justice",
                            "c_chariot",
                            "c_death",
                            "c_emperor",
                            "c_hermit",
                            "c_temperance",
                            "c_high_priestess",
                            "c_fool",
                        )
                        and v < 8
                        and p > 0
                    ):
                        continue
                if (
                    a >= 3
                    and (money >= 22 or urgent)
                    and (n == planet(s) or (n == "c_fool" and self.prev_key == planet(s)))
                ):
                    why = "core"
                if (
                    typ == "PLANET"
                    and a >= 4
                    and n != planet(s)
                    and "j_constellation" not in ks
                    and not final
                    and p > 0
                ):
                    target = next((hn for hn, pn in PLANETS.items() if n == "c_" + pn), "")
                    if (
                        not self.adaptive
                        and money < 25 + p
                        and self.panel.sample(s, js)["freq"].get(target, 0) < 0.18
                    ):
                        continue
                if (
                    typ == "PLANET"
                    and a >= 3
                    and not (final or in_danger or "j_constellation" in ks)
                    and p >= 2
                    and n != planet(s)
                ):
                    tag = next((h for h, ps in PLANETS.items() if "c_" + ps == n), None)
                    frequency = self.panel.sample(s, js)["freq"].get(tag, 0)
                    if (
                        not self.adaptive
                        and frequency < 0.24
                        and (n != "c_mercury" or planet(s) == "c_uranus")
                    ):
                        continue
                if p == 0 and typ == "PLANET":
                    v = max(v, 5.0)
                if v > 3.0:
                    offer(v, c, i, "card", why)
        for i, c in enumerate(area(s, "vouchers")):
            n = c["key"]
            if n in ("v_wasteful", "v_recyclomancy") and "j_burglar" in ks:
                continue
            if (
                final
                and n == "v_wasteful"
                and money < price(c) + 2 * s["round"]["reroll_cost"]
                and not set(ks)
                & {"j_banner", "j_castle", "j_yorick", "j_blackboard", "j_ancient", "j_burnt"}
            ):
                continue
            if n in market.ECON:
                v, why = market.quote(s, c, w, weak, in_danger, urgent)
                if self.revenue and not in_danger and not urgent:
                    value = tempo.discount(s, c, weak, clear)
                    if value:
                        v, why = max(v, value), "income"
                if v > 0:
                    offer(v, c, i, "voucher", why)
                continue
            if (
                n == "v_crystal_ball"
                and money < 52
                and not ("j_perkeo" in ks or "v_antimatter" in (s.get("used_vouchers") or {}))
            ):
                continue
            if n in ("v_hone", "v_glow_up") and (a >= 5 or money < 39):
                continue
            if n in ("v_seed_money", "v_money_tree") and (a >= 5 or weak < 1.3 or money < 43):
                continue
            if (
                n == "v_wasteful"
                and a <= 5
                and money < 37
                and not any(k in ks for k in ("j_yorick", "j_castle", "j_banner", "j_mail"))
                and not blue_in_stock(s)
            ):
                continue
            v = {
                "v_grabber": 13,
                "v_nacho_tong": 12,
                "v_wasteful": 7,
                "v_recyclomancy": 5,
                "v_paint_brush": 11,
                "v_palette": 14,
                "v_hone": 7,
                "v_glow_up": 8,
                "v_seed_money": 9 if money >= 38 else 0,
                "v_money_tree": 7 if money > 55 else 0,
                "v_telescope": 17,
                "v_directors_cut": 10 if a <= 5 and money >= 35 else 0,
                "v_retcon": 7 if money > 50 and a <= 5 else 0,
                "v_observatory": 5,
                "v_crystal_ball": 4,
                "v_antimatter": 18,
            }.get(n, 0)
            if (
                n == "v_directors_cut"
                and self.difficult_boss(s)
                and money >= price(c) + 10
                and (a >= 6 or money >= 32)
            ):
                offer(22, c, i, "voucher", "boss")
                continue
            if (
                n == "v_directors_cut"
                and a in (6, 7)
                and money - price(c) >= 25
                and weak >= 1.05
                and not urgent
            ):
                offer(14, c, i, "voucher", "boss")
                continue
            if a >= 6 and n not in (
                "v_grabber",
                "v_nacho_tong",
                "v_wasteful",
                "v_paint_brush",
                "v_palette",
                "v_antimatter",
                "v_observatory",
            ):
                continue
            if (
                n in ("v_grabber", "v_nacho_tong")
                and a >= 3
                and money >= 20
                and (
                    weak < 1.75
                    or "j_green_joker" in ks
                    or "j_square" in ks
                    or "j_supernova" in ks
                    or "j_card_sharp" in ks
                )
            ):
                offer(v + 7, c, i, "voucher", "core")
                continue
            if n == "v_telescope" and a <= 5 and money >= 26 and weak > 1.08:
                offer(v, c, i, "voucher", "core")
                continue
            if v:
                offer(
                    v,
                    c,
                    i,
                    "voucher",
                    (
                        "survival"
                        if urgent and money >= 19 and n in ("v_grabber", "v_nacho_tong", "v_antimatter")
                        else ""
                    ),
                )
        window = w.get("_outlook") if 2 <= a <= 5 and not in_danger else None
        future_blue = 0.0
        if window:
            posted = target_score(s)
            proxy = self.panel.sample(s, js)
            possible = outlook.evaluate(window, s, js, posted, proxy, extra_seal=1)
            holding = outlook.evaluate(window, s, js, posted, proxy)
            future_blue = max(0.0, possible - holding)
        for i, c in enumerate(area(s, "packs")):
            v, why = pack_bid(
                s, c, w, self.prev_key, weak, urgent, in_danger, early_short, need_product, fading, final
            )
            if v > 0 and window and c["key"].startswith(("p_standard", "p_spectral")):
                v += min(8, 88 * future_blue)
                left = money - price(c)
                if (
                    not why
                    and not blue_in_stock(s)
                    and not urgent
                    and weak > 1.08
                    and a <= 4
                    and money >= 23
                    and left >= 19
                    and future_blue > 0.037
                ):
                    why = "core"
            if v > 0:
                offer(v, c, i, "pack", why)
        if self.adaptive:
            response = self.adaptive.shop(
                s,
                budget,
                opts,
                self.refills,
                self.invalid,
                final,
                self.keep_fee,
                weak,
                need_product,
                fading,
            )
            if self.panel.observed_options is not None:
                response = decision_set.choose(self, s, opts, response, weak)
                self.panel.observed_options = None
            if response == "reroll":
                rc = s["round"]["reroll_cost"]
                self.refills += 1
                self.traces.append(
                    dict(
                        item="reroll",
                        before=money,
                        after=money - rc,
                        reason="survival" if urgent else "search",
                        interest_change=0 if boss_shop else interest(s, money - rc) - interest(s, money),
                        power=round(weak, 2),
                        p_clear=round(budget[0], 4),
                        protected=protected,
                        reserve=round(budget[1], 2),
                    )
                )
                return act("reroll")
            if response == "next_round":
                extra = closing.funds(self, s, weak) if final else None
                extra = extra or leases.take(self, s) or opening.liquidate(self, s)
                if extra:
                    self.adaptive.last = None
                    return extra
                return act("next_round")
        if opts:
            _, params, sale, why = max(opts, key=lambda v: v[0])
            self.traces.append(why)
            if sale is not None:
                self.swap = (params["card"], why["item"])
                self.sold.add(js[sale]["key"])
                return act("sell", joker=sale)
            self.purchases += 1
            return act("buy", **params)
        rc = s["round"]["reroll_cost"]
        if (boss_shop or self.refills < 11) and "reroll" not in self.invalid:
            # A numeric reserve makes the decision depend on dollars left,
            # not an arbitrary cap of two refreshes even at $1 each.
            reserve = 25
            if final:
                reserve = 0
            elif endgame and (in_danger or fading):
                reserve = 3
            elif a >= 5 and in_danger:
                reserve = 6 if weak < 0.45 or boss_next else 12
            elif a >= 3 and in_danger:
                reserve = 9 if weak < 0.40 else 14
            elif a >= 4 and urgent and (need_product or fading):
                reserve = 16 if boss_next else 19
            elif a >= 2 and weak < 0.41:
                reserve = 5
            elif a >= 5 and urgent:
                reserve = 18
            if early_short and self.refills == 0 and money >= rc + 6:
                reserve = min(reserve, 10 if a == 2 else 15)
            if "j_flash" in ks and not urgent and money > 28 and weak < 1.7 and a >= 4:
                reserve = 22
            if "j_bull" in ks and not urgent and not final:
                reserve = max(reserve, 30)
            if a >= 3 and (weak < 0.39 or (clear is not None and clear < 0.58)):
                reserve = min(reserve, 4)
            elif a >= 4 and (weak < 0.56 or (clear is not None and clear < 0.74)):
                reserve = min(reserve, 8 if not boss_next else 6)
            elif a >= 5 and weak < 0.69 and urgent:
                reserve = min(reserve, 14)
            if a <= 5 and not in_danger:
                if protected or (weak >= 0.87 and not boss_next):
                    reserve = max(25, reserve)
                elif not boss_next and (clear is None or clear > 0.8):
                    reserve = max(19, reserve)
            if (
                self.income_priority
                and not in_danger
                and a <= 5
                and (clear is not None and clear >= 0.86)
                and weak >= 0.73
                and not fading
            ):
                reserve = max(reserve, 25)
            if self.keep_fee:
                reserve = max(10, reserve)
            free = max(0, money - reserve)
            need = 4 if a >= 5 or urgent else 5
            able = rc == 0 or (money >= rc + need and free >= rc and (final or rc <= 0.5 * max(12, money)))
            if final and closing.can_take_last_roll(s, rc, self.keep_fee):
                able = True
            if rc > 0 and a <= 2 and weak >= 0.65 and money < 34 and not early_short:
                able = False
            consider = (
                rc == 0
                or final
                or (discovery and free >= rc)
                or (early_short and self.refills == 0 and free >= rc)
                or (a >= 3 and weak < 0.62 and free >= rc)
                or (in_danger and free >= rc)
                or (urgent and free >= rc + 2)
                or (need_product and free >= rc + 3)
                or (money >= 25 + rc + 4 and self.refills < round(2.5 * w["reroll"]))
                or (money >= 38 + rc and rc <= 9)
                or (a >= 5 and fading and free >= rc)
            )
            if boss_shop:
                able = closing.final_roll(s, rc, self.keep_fee, weak)
                reserve = 10 if self.keep_fee else 0
            if able and consider:
                self.refills += 1
                self.traces.append(
                    dict(
                        item="reroll",
                        before=money,
                        after=money - rc,
                        reason="survival" if urgent else "surplus",
                        interest_change=0 if boss_shop else interest(s, money - rc) - interest(s, money),
                        power=round(weak, 2),
                        p_clear=round(clear, 4) if clear is not None else None,
                        protected=protected,
                        reserve=reserve,
                    )
                )
                return act("reroll")
        if final:
            balance = closing.funds(self, s, weak)
            if balance:
                return balance
        return leases.take(self, s) or opening.liquidate(self, s) or act("next_round")

    def leaf(self, s):
        # The Leaf can be beaten while the playing cards are disabled. In
        # particular, selling the only non-eternal multiplier can ruin the run.
        js = area(s, "jokers")
        hand = area(s, "hand")
        if not hand or any(flags(c).get("hidden") for c in hand):
            return
        usable_slots = [i for i, c in enumerate(js) if usable(c) and "sell" + key(c) not in self.invalid]
        if not usable_slots:
            return

        def merit(slot):
            row = [c for i, c in enumerate(js) if i != slot]
            full = slot is not None
            cards = [dict(c, state=dict(flags(c), debuff=False)) for c in hand] if full else hand
            scene = dict(s, _leaf=not full, hand={"cards": cards}, jokers=dict(s["jokers"], cards=row))
            estimate = self.panel.sample(scene, row)["proj"]
            if len(hand) <= 11:
                base = reorder(scene, self.w)
                order = applied_order(scene, base)
                h = Hand(scene, [row[i] for i in order])
                score = probe(h)
                future = estimate / 4
                if h.k["j_card_sharp"] and h.hl > 1 and h.levels["Pair"]["level"] >= 3:
                    # A first Pair can be a setup hand. Value the repeated
                    # effect from the current visible row before selling it.
                    pairs = [
                        h.final((i, j))["score"]
                        for i in h.all
                        for j in h.all
                        if i < j and h.r[i] == h.r[j] and h.r[i]
                    ]
                    if pairs:
                        repeated = max(pairs) * (
                            1 if h.levels["Pair"]["played_this_round"] else 3 ** h.k["j_card_sharp"]
                        )
                        future = max(future, 0.82 * repeated)
                estimate = score + max(0, h.hl - 1) * future
                if score >= h.gap:
                    estimate += h.gap * 30
            if "j_mr_bones" in jnames(scene):
                estimate *= 3.9
            if full and any(c["key"] == "c_justice" for c in area(s, "consumables")):
                estimate *= 1.14
            return estimate

        keep = merit(None)
        best, sale = max((merit(i), i) for i in usable_slots)
        if best > 1.035 * keep:
            return sale
        if leafrisk.lower_without_sale(Hand(s)) and best > 0:
            return sale

    def next(self, s):
        closing.remember_route(self, s)
        if self.adaptive:
            self.adaptive.last = None
            if s["state"] in ("BLIND_SELECT", "SELECTING_HAND", "SHOP", "SMODS_BOOSTER_OPENED"):
                self.adaptive.focus(s)
        if self.blind_move:
            info = self.blind_move
            self.blind_move = None
            if (
                amber.covered(s)
                and "rearrange" not in self.invalid
                and len(info["order"]) == len(area(s, "jokers"))
            ):
                return (
                    "rearrange",
                    dict(jokers=info["order"]),
                    dict(rule="public score inference", identity_verified=False, estimates=info),
                )
        if s["state"] == "BLIND_SELECT" and self.can_roll(s) and self.difficult_boss(s) and cash(s) >= 10:
            a = s["ante_num"]
            b = current(s)
            if b.get("tag_name") != "Boss Tag" and (b.get("type") == "BOSS" or a == 8 or cash(s) >= 35):
                self.boss_rolls[a] = self.boss_rolls.get(a, 0) + 1
                return "reroll", {}, dict(reason="paid boss reroll")
        if s["state"] == "SELECTING_HAND" and current(s)["type"] == "BOSS":
            if (
                current(s)["name"] in INTERVENE
                and not s.get("lab_disabled")
                and "j_chicot" not in jnames(s)
            ):
                for i, c in enumerate(area(s, "jokers")):
                    if key(c) == "j_luchador" and usable(c) and "sellj_luchador" not in self.invalid:
                        return "sell", dict(joker=i), dict(rule="boss")
            if current(s)["name"] == "Verdant Leaf" and all(not active(c) for c in area(s, "hand")):
                sale = self.leaf(s)
                if sale is not None:
                    return "sell", dict(joker=sale), dict(rule="leaf comparison")
        if self.lease and self.lease in leases.START_BLIND and s["state"] == "SELECTING_HAND":
            sale = leases.release(self, s, ("dealt", {}, {}))
            if sale:
                return sale
        plan = super().next(s)
        if self.lease and s["state"] == "SELECTING_HAND":
            sale = leases.release(self, s, plan)
            if sale:
                return sale
        if s["state"] == "SELECTING_HAND" and plan[0] == "play":
            sale = capital.release(self, s, plan)
            if sale:
                self.sold.add(key(area(s, "jokers")[sale[1]["joker"]]))
                return sale
        return plan
