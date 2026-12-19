"""Counterfactual *valuation* using a fixed, synthetic panel of publicly possible plays.
No next-hand or shop prediction. No access to a LÖVE process.
"""

from functools import lru_cache
from statistics import mean

import blindrisk
import clearance
from distribution import assess, effects
from engine import area, desc, mod
from expert import forecast
from policy import (
    reorder,
    target_score,
)
from progression import PRIORS, lifetime, madness_cases, picking_regular, projection
from restructure import trim
from scoring import NAMES, PLANETS, Hand, active, jnames
from valuation import swap

# First five cards are the played subset unless specified otherwise. Trailing cards
# represent held cards that could be seen in a normal public hand.
PROBES = (
    ("KH KD 7D 7S 4D 9S AC 8C", 4),
    ("8C 8H 5C 5H JD QS TC 2C", 4),
    ("AD AS JD 4D 3C 2S 8H QC", 2),
    ("9C 9D 6C 4S 3D QS KD 5S", 2),
    ("AS JS 9S 7S 4S QD 5H 2C", 5),
    ("KH QH TH 8H 6H JS 6C 4S", 5),
    ("QC TC 8C 5C 3C AH 6S 2D", 5),
    ("AD TD 7D 6D 3D 8S KS QC", 5),
    ("AS KD QC JH TS 8C 4S 3H", 5),
    ("9H 8C 7S 6C 5D 9D AC 4S", 5),
    ("JS JD JH 7H 7S 9C QC 3S", 5),
    ("QC QD QS 8C 7C AS KH 4C", 3),
    ("AS 7H 5C 8D 6C TD 4C 2D", 1),
    ("JC 7H 5C 8D 6C TD 4C 2D", 1),
)


@lru_cache(None)
def fake(s):
    return [
        dict(id=i, key=t[1] + "_" + t[0], value={"rank": t[0], "suit": t[1]}, set="DEFAULT")
        for i, t in enumerate(s.split())
    ]


def plan_level(c):
    return c["level"] - 1


def view(s):
    masks = []
    for name, info in s["hands"].items():
        if name not in NAMES:
            continue
        masks.append((info["level"], info["played"]))
    return (
        s["money"] // 3,
        s.get("_price_cash"),
        s["ante_num"],
        s["round_num"],
        tuple(masks),
        s.get("_leaf", False),
        s.get("_situation", ""),
        tuple(s.get("pillar_marks", [])) if s.get("_situation") == "The Pillar" else (),
        tuple(sorted(s.get("used_vouchers") or {})),
    )


def row_key(js):
    return tuple(
        (j["key"], str(mod(j)), j.get("rarity"), active(j), desc(j), j.get("forecast_scale")) for j in js
    )


class Panel:
    def __init__(self, w):
        self.w = w
        self.cache = {}
        self.pressure = 1.0
        self.net = w.get("_shop")
        self.clearance = w.get("_clearance")
        self.horizon = w.get("_horizon")
        self.rates = w.get("_rates", PRIORS)

    def sample(self, s, js):
        keys0 = (view(s), row_key(js), s.get("inv_revision", 0))
        if keys0 in self.cache:
            return self.cache[keys0]
        if len(self.cache) > 350:
            self.cache = {}
        js = list(js)
        scene = dict(s, jokers={"cards": js, "limit": s["jokers"]["limit"]})
        js = [js[i] for i in reorder(scene, self.w)]
        scene.update(
            jokers={"cards": js, "limit": s["jokers"]["limit"]},
            blinds=dict(
                small=dict(name=s.get("_situation") or "Small Blind", status="CURRENT", score=5000)
            ),
        )
        vk = s.get("used_vouchers") or {}
        ks = jnames(scene)
        left = 4 + int("v_grabber" in vk) + int("v_nacho_tong" in vk) + 3 * ks.count("j_burglar")
        disc = 3 + int("v_wasteful" in vk) + int("v_recyclomancy" in vk)
        special = s.get("_situation")
        if special == "The Needle" and "j_burglar" not in ks:
            left = 1
        if special == "The Water":
            disc = 0
        t = s["hands"]
        hs = {k: dict(c, played_this_round=0) for k, c in t.items()}
        result = []
        for idx, (board, width) in enumerate(PROBES):
            cards = effects(fake(board), special, ks)
            if s.get("_leaf"):
                cards = [dict(c, state={"debuff": True}) for c in cards]
            if idx == 14:
                break
            scene.update(
                hand={"cards": cards},
                round=dict(
                    hands_left=max(1, left - 1),
                    hands_played=1,
                    discards_left=0
                    if "j_burglar" in ks or not disc
                    else (2 if "j_banner" in ks else min(1, disc)),
                    chips=0,
                ),
                deck_left=33,
                hands=hs,
            )
            h = Hand(scene)
            ix = tuple(range(width))
            kind, sc = h.classify(ix)
            if kind in (0, 1) and ("j_square" in ks or "j_blackboard" in ks or "j_raised_fist" in ks):
                # Kicker choice never changes named hand in these probes.
                ix = (0, 1, 2, 3)
                kind, sc = h.classify(ix)
            predicted = h.best(ix, kind, sc)[0]
            if "j_card_sharp" in ks and kind in (0, 1, 2):
                predicted *= 2.15 if kind != 2 else 1.48
            if "j_acrobat" in ks and left > 1:
                predicted *= 1.44
            if "j_mystic_summit" in ks and "j_burglar" not in ks:
                predicted *= 1.3
            if (
                "j_blackboard" in ks
                and h.k["j_blackboard"]
                and not all({"S", "C"} & h.match[i] for i in h.all if i not in ix)
            ):
                predicted *= 1.48
            if "j_bloodstone" in ks and idx == 5:
                predicted *= 2.9 if "j_oops" not in ks else 7.0
            if "j_misprint" in ks:
                predicted *= 0.99
            result.append(max(1.0, float(predicted)))
        two = mean(result[:2])
        pair = mean(result[2:4])
        flush = mean(result[4:8])
        straight = mean(result[8:10])
        high = mean(result[12:14])
        full = result[10]
        trips = result[11]
        floor = max(0.74 * pair, high, 0.48 * two)
        core = 0.19 * two + 0.25 * pair + 0.27 * flush + 0.14 * straight + 0.08 * full + 0.07 * trips
        aim = max(
            two * 0.81,
            pair,
            high,
            flush * (0.96 if "j_smeared" in ks else 0.73),
            straight * (0.86 if "j_shortcut" in ks else 0.5),
            full * 0.39,
            trips * 0.45,
        )
        robust = max(floor, 0.64 * core + 0.36 * aim, 0.85 * aim)
        if "j_stuntman" in ks:
            robust = max(robust * 0.82, floor)
        best = max(result)
        # Avoid valuing an intermittent effect at its peak every single hand.
        proxy = robust * 0.84 + min(2.2 * robust, best) * 0.16
        norm = assess(scene, js, left, disc, s.get("composition"))
        # The fixed hand panel contains made flushes/straights too often. Mix
        # it with genuine uniformly drawn synthetic hands as a counterweight.
        native = norm["normal"]
        level = 0.61 * native + 0.39 * min(2.45 * native, proxy)
        if "j_four_fingers" in ks:
            level = max(level, 0.98 * proxy)
        if "j_card_sharp" in ks:
            level *= 0.95
        if "j_madness" in ks and s["ante_num"] < 6:
            level *= 1.08
        proj = level * (left * 0.87) * (0.92 if left > 6 else 1)
        res = dict(
            **norm,
            level=level,
            proj=proj,
            best=best,
            robust=robust,
            pair=pair,
            two=two,
            high=high,
            flush=flush,
            straight=straight,
        )
        self.cache[keys0] = res
        return res

    def regular_score(self, s, js, normal):
        cases = madness_cases(s, js)
        if cases:
            values = [self.sample(s, c)["proj"] for c in cases]
            return 0.62 * mean(values) + 0.38 * min(values)
        fade = [c for c in js if c["key"] in ("j_selzer", "j_seltzer") and lifetime(c) < 4]
        if fade:
            value = self.sample(s, [c for c in js if c not in fade])["proj"]
            fraction = min(lifetime(c) for c in fade) / 4
            return (1 - fraction) * value + fraction * normal["proj"]
        return normal["proj"]

    def pass_chance(self, s, row, score):
        if self.clearance:
            if picking_regular(s):
                score = dict(score, proj=self.regular_score(s, row, score))
            p = clearance.at_store(self.clearance, s, row, score)
            return blindrisk.prudence(self, s, row, score, p)
        return None

    def upcoming(self, s, js, normal):
        if picking_regular(s):
            return self.regular_score(s, js, normal)
        blind = s["blinds"]["boss"]["name"]
        keys = {q["key"] for q in js if active(q)}
        # Express the reduced requirement as equivalent points at the posted
        # target. This value is only used to compare offers before the blind.
        relief = 1.0
        if blind in ("The Wall", "Violet Vessel"):
            posted = s["blinds"]["boss"]["score"]
            normal_goal = 2 * max(1, s["blinds"]["small"]["score"])
            relief = min(2 if blind == "The Wall" else 3, max(1, posted / normal_goal))
        if "j_chicot" in keys:
            return normal["proj"] * relief
        if "j_luchador" in keys and blind in blindrisk.INTERVENE:
            sale = next((q for q in js if q["key"] == "j_luchador" and not mod(q).get("eternal")), None)
            if sale is not None:
                return self.sample(s, [q for q in js if q is not sale])["proj"] * relief
        projected = blindrisk.stressed(self, s, js, normal, blind, keys)
        if projected is not None:
            return projected
        if blind not in (
            "The Plant",
            "The Head",
            "The Club",
            "The Goad",
            "The Window",
            "The Eye",
            "The Needle",
            "The Mouth",
            "The Water",
            "The Flint",
            "The Manacle",
            "The Psychic",
            "The Arm",
        ):
            return normal["proj"]
        if blind == "The Eye" or (blind == "The Needle" and "j_burglar" not in keys):
            js = [dict(j, key="unavailable") if j["key"] == "j_card_sharp" else j for j in js]
        result = self.sample(dict(s, _situation=blind), js)
        if blind == "The Eye":
            ordered = sorted(
                [result[k] for k in ("two", "straight", "flush", "high", "pair")], reverse=True
            )
            return max(0.32 * result["proj"], min(result["proj"], sum(ordered[:4]) * 0.88))
        if blind == "The Needle" and "j_burglar" not in keys:
            return max(result["level"], min(result["peak"] * 1.4, 2.2 * result["level"]))
        if blind == "The Mouth":
            return min(
                result["proj"],
                max(
                    result["pair"],
                    result["high"],
                    0.76 * result["two"],
                    0.61 * result["flush"],
                    0.48 * result["straight"],
                )
                * 4.1,
            )
        return result["proj"]

    def weakness(self, s):
        js = area(s, "jokers")
        a = s["ante_num"]
        prior = self.sample(s, js)
        req = target_score(s)
        b = s["blinds"].get("boss", {})
        boss = b.get("name", "")
        if s["blinds"]["big"]["status"] in ("DEFEATED", "SKIPPED"):
            factor = {
                "The Needle": 2.9,
                "The Flint": 1.5,
                "The Water": 1.3,
                "The Eye": 1.33,
                "The Mouth": 1.26,
                "The Plant": 1.25,
                "Crimson Heart": 1.35,
                "Amber Acorn": 1.3,
            }.get(boss, 1.12)
            req *= factor
        # Cover enough of the following blind to account for scarce early shop choices.
        if a <= 3:
            req = max(req, b["score"] * (0.51 if a > 1 else 0.90))
        # Project the next few rounds, not just one familiar target.
        if a == 1 and s["blinds"]["big"]["status"] in ("DEFEATED", "SKIPPED"):
            req = max(req, 800)
        if a == 2:
            req = max(req, 1550)
        if (
            a >= 4
            and b.get("name") == "The Wall"
            and s["blinds"]["big"]["status"] not in ("SKIPPED", "DEFEATED")
        ):
            req = max(req, b["score"] * 0.51)
        if a >= 3 and s["blinds"]["big"]["status"] not in ("DEFEATED", "SKIPPED"):
            req = max(req, s["blinds"]["big"]["score"] * 0.83)
        projection = self.regular_score(s, js, prior) if picking_regular(s) else prior["proj"]
        r = projection * 0.83 / max(1, req)
        if s["blinds"]["big"]["status"] in ("DEFEATED", "SKIPPED"):
            alternative = self.upcoming(s, js, prior) * 0.84 / max(1, target_score(s))
            r = 0.39 * r + 0.61 * alternative
        if self.net:
            p = forecast(self.net, s, js, prior)
            r *= max(0.86, min(1.15, 0.90 + 0.2 * p))
        if a == 1 and not js:
            r = min(r, 0.76)
        return r

    def future_score(self, s, js, steps):
        state, row = projection(s, js, steps, self.rates)
        return self.sample(state, row)["proj"]

    def replace(self, s, c, boost=False):
        primary = swap(self, s, c, boost)
        if c["key"] == "j_stencil":
            alt = trim(self, s, c, boost)
            if alt and alt[0] > primary[0]:
                return alt
        return primary


def better_planet(panel, s, n):
    h = next((h for h, x in PLANETS.items() if "c_" + x == n), None)
    if h is None:
        return 0.0
    item = s["hands"][h]
    item["mult"]
    c = item["chips"]
    value = panel.sample(s, area(s, "jokers"))
    typ = {
        "High Card": "high",
        "Pair": "pair",
        "Two Pair": "two",
        "Flush": "flush",
        "Straight": "straight",
    }.get(h)
    if typ is None:
        return 0
    delta = [10, 15, 20, 20, 30, 15][NAMES.index(h)]
    return min(5, value[typ] / max(1, value["level"]) * delta / (12.0 + 0.1 * c))
