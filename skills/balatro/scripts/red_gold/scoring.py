"""Value a proposed play from public observations; never reads the stock or the save file."""

import re
from collections import Counter
from copy import copy
from functools import lru_cache
from itertools import combinations, permutations

import holding
from engine import area, current, desc, flags, mod

RANK = "--23456789TJQKA"
SUITS = "SHDC"
NAMES = [
    "High Card",
    "Pair",
    "Two Pair",
    "Three of a Kind",
    "Straight",
    "Flush",
    "Full House",
    "Four of a Kind",
    "Straight Flush",
    "Five of a Kind",
    "Flush House",
    "Flush Five",
]
PLANETS = dict(
    zip(NAMES, "pluto mercury uranus venus saturn jupiter earth mars neptune planet_x ceres eris".split())
)
FACES = (11, 12, 13)
ED_ADV = {"FOIL": 50, "HOLO": 0}
SCORE_SUITS = {
    "j_greedy_joker": "D",
    "j_gluttenous_joker": "C",
    "j_gluttonous_joker": "C",
    "j_wrathful_joker": "S",
    "j_lusty_joker": "H",
}


def rank(c):
    if (c.get("value") or {}).get("rank") and mod(c).get("enhancement") != "STONE":
        return RANK.index(c["value"]["rank"])
    return 0


def suit(c):
    return (c.get("value") or {}).get("suit", "") if mod(c).get("enhancement") != "STONE" else ""


def active(c):
    return not (flags(c).get("debuff") or flags(c).get("hidden"))


def val(r):
    return 11 if r == 14 else min(r, 10)


def marker(c):
    m = mod(c)
    return (m.get("enhancement") == "GLASS", m.get("seal") == "RED")


def currently(c, default=0.0):
    if "forecast_scale" in c:
        return c["forecast_scale"]
    m = re.search(r"(?i)(?:currently|current)\s*[$+X×x ]*([0-9]+(?:\.[0-9]+)?)", desc(c).replace(",", ""))
    if m:
        return float(m[1])
    k = c.get("key")
    if k in (
        "j_popcorn",
        "j_ice_cream",
        "j_ramen",
        "j_stencil",
        "j_green_joker",
        "j_ride_the_bus",
        "j_trousers",
        "j_yorick",
        "j_steel_joker",
        "j_caino",
        "j_castle",
        "j_square",
    ):
        found = re.search(r"(?:[+Xx])([0-9]+(?:\.[0-9]+)?)", desc(c).replace(",", ""))
        if found:
            return float(found[1])
    return default


def named_suit(c):
    for suit_name, initial in [("Spade", "S"), ("Heart", "H"), ("Club", "C"), ("Diamond", "D")]:
        if suit_name in desc(c):
            return initial
    return ""


def named_hand(c):
    return next((n for n in sorted(NAMES, key=len, reverse=True) if n in desc(c)), None)


def named_rank(c):
    text = desc(c)
    if "discarded " in text:
        text = text.split("discarded ", 1)[1]
    match = re.search(r"\b(Ace|King|Queen|Jack|10|[2-9])s?\b", text)
    if not match:
        return -1
    return RANK.index(
        {"Ace": "A", "King": "K", "Queen": "Q", "Jack": "J", "10": "T"}.get(match[1], match[1])
    )


def jnames(s):
    return [c["key"] for c in area(s, "jokers") if active(c)]


def resolve(js):
    """Physical joker, copied scoring ability, effect scale."""
    out = []
    has_baseball = any(c.get("key") == "j_baseball" and active(c) for c in js)
    for i, c in enumerate(js):
        if not active(c):
            # Baseball is an effect of the other, active Joker. An uncommon
            # disabled by Crimson Heart still triggers it at its physical slot.
            if (
                has_baseball
                and c.get("rarity") == 2
                and flags(c).get("debuff")
                and not flags(c).get("hidden")
            ):
                out.append((dict(c, modifier={}), "", 0.0, {}))
            continue
        j = i
        seen = set()
        while (
            j < len(js)
            and j not in seen
            and active(js[j])
            and js[j]["key"] in ("j_blueprint", "j_brainstorm")
        ):
            seen.add(j)
            j = 0 if js[j]["key"] == "j_brainstorm" else j + 1
        k = js[j] if j < len(js) and j not in seen and active(js[j]) else {}
        out.append((c, k.get("key", ""), currently(k) if k else 0.0, k))
    return out


def _straight(ranks, minimum, skip):
    if len(ranks) < minimum:
        return ()
    values = set(ranks)
    if 14 in ranks:
        values.add(1)
    last = -3
    seq = []
    for r in sorted(values):
        if r - last > (2 if skip else 1):
            seq = []
        seq.append(r)
        last = r
        if len(seq) >= minimum:
            return {x if x != 1 else 14 for x in seq}
    return ()


@lru_cache(maxsize=32)
def subsets(n):
    return tuple(x for i in range(1, min(5, n) + 1) for x in combinations(range(n), i))


def contains_kind(kind):
    return (
        kind in (1, 2, 3, 6, 7, 9, 10, 11),
        kind in (2, 6, 10),
        kind in (3, 6, 7, 9, 10, 11),
        kind in (4, 8),
        kind in (5, 8, 10, 11),
    )


class Hand:
    def __init__(self, s, masked_jokers=None):
        self.s = s
        self.cards = cs = area(s, "hand")
        self.n = len(cs)
        self.all = tuple(range(self.n))
        self.r = [rank(c) for c in cs]
        self.v = [val(r) for r in self.r]
        self.suit = [suit(c) for c in cs]
        self.ok = [active(c) for c in cs]
        self.force = tuple(i for i, c in enumerate(cs) if flags(c).get("forced"))
        self.dark = [i for i, c in enumerate(cs) if flags(c).get("hidden")]
        self.jokers = area(s, "jokers") if masked_jokers is None else masked_jokers
        self.j = resolve(self.jokers)
        self.k = Counter(j[1] for j in self.j)
        self.blind = "" if s.get("lab_disabled") else current(s).get("name", "")
        self.round = ro = s["round"]
        self.gap = max(0, current(s).get("score", 0) - ro["chips"])
        self.hl = ro["hands_left"]
        self.dl = ro["discards_left"]
        self.money = s["money"]
        self.remain = s["deck_left"]
        self.ability = [mod(c).get("enhancement", "") if active(c) else "" for c in cs]
        self.ed = [mod(c).get("edition", "") if active(c) else "" for c in cs]
        self.seal = [mod(c).get("seal", "") if active(c) else "" for c in cs]
        self.special = [marker(c) for c in cs]
        self.match = [
            set(SUITS)
            if a == "WILD"
            else set(("SC" if st in ("S", "C") else "HD") if st and self.k["j_smeared"] else st)
            for st, a in zip(self.suit, self.ability)
        ]
        self.face = [bool(r and (r in FACES or self.k["j_pareidolia"])) for r in self.r]
        # Identify the hand *before* scoring. Vampire then consumes enhancements
        # on scoring cards only. Do not strip seals, editions or held-card effects.
        # A Stone card has no public rank or suit here; do not infer either.
        self.scored_ability = self.ability
        self.scored_suits = self.match
        self.feeds = ()
        if self.k["j_vampire"] or self.k["j_midas_mask"]:
            self.scored_ability = list(self.ability)
            self.scored_suits = list(self.match)
            self.feeds = [0] * self.n
            for i in self.all:
                if not self.ok[i]:
                    continue
                played = self.ability[i]
                for physical in self.jokers:
                    if not active(physical):
                        continue
                    if physical["key"] == "j_midas_mask" and self.face[i]:
                        played = "GOLD"
                    elif physical["key"] == "j_vampire" and played:
                        self.feeds[i] = 1
                        played = ""
                if self.ability[i] == "WILD" and played != "WILD":
                    native = self.suit[i]
                    self.scored_suits[i] = set(
                        ("SC" if native in ("S", "C") else "HD")
                        if native and self.k["j_smeared"]
                        else native
                    )
                self.scored_ability[i] = played
        self.chips = []
        for i, c in enumerate(cs):
            text = desc(c).replace(",", "")
            extra = sum(int(v) for v in re.findall(r"\+(\d+) extra [Cc]hips", text))
            if self.ability[i] == "BONUS":
                extra = max(extra, 30)
            self.chips.append(
                (self.v[i] if self.r[i] else (50 if self.ability[i] == "STONE" else 0))
                + extra
                + ED_ADV.get(self.ed[i], 0)
            )
        self.levels = s["hands"]
        self.most = max(NAMES, key=lambda h: (self.levels[h]["played"], -self.levels[h]["order"]))
        self.prior = {k for k, h in self.levels.items() if h["played_this_round"]}
        if self.blind == "The Mouth" and s.get("mouth_lock") in NAMES:
            self.prior = {s["mouth_lock"]}
        self.minimum = 4 if self.k["j_four_fingers"] else 5
        self.reacts = self._reactions()

    def classify(self, ix):
        r = self.r
        ranks = [r[i] for i in ix if r[i]]
        count = Counter(ranks)
        p = sorted(count.values(), reverse=True)
        straight = flush = ()
        if len(ranks) >= self.minimum:
            straight = _straight(count, self.minimum, self.k["j_shortcut"])
            for st in SUITS:
                z = [i for i in ix if st in self.match[i]]
                if len(z) >= self.minimum:
                    flush = z
                    break
        if p == [5]:
            kind = 11 if flush else 9
        elif p == [3, 2]:
            kind = 10 if flush else 6
        elif straight and flush:
            kind = 8
        elif p and p[0] == 4:
            kind = 7
        elif flush:
            kind = 5
        elif straight:
            kind = 4
        elif p and p[0] == 3:
            kind = 3
        elif p.count(2) == 2:
            kind = 2
        elif p and p[0] == 2:
            kind = 1
        else:
            kind = 0
        if self.k["j_splash"]:
            sc = tuple(ix)
        elif kind == 0:
            high = max(ranks, default=-1)
            sc = tuple(i for i in ix if r[i] == high or self.ability[i] == "STONE")
        elif kind in (1, 2, 3, 7):
            sc = tuple(i for i in ix if count[r[i]] >= 2 or self.ability[i] == "STONE")
        elif self.minimum == 4 and kind in (4, 5, 8):
            sc = tuple(i for i in ix if i in flush or r[i] in straight or self.ability[i] == "STONE")
        else:
            sc = tuple(ix)
        return kind, sc

    def _reactions(self):
        out = {}
        for i in self.all:
            if not self.ok[i]:
                continue
            r = self.r[i]
            a = self.scored_ability[i]
            st = self.scored_suits[i]
            f = self.face[i]
            c = self.chips[i]
            if a != self.ability[i]:
                if self.ability[i] == "BONUS":
                    c = max(0, c - 30)
                elif self.ability[i] == "STONE":
                    c = max(0, c - 50)
            m = 4 if a == "MULT" else 0
            x = 2 if a == "GLASS" else 1
            if self.ed[i] == "HOLO":
                m += 10
            if self.ed[i] == "POLYCHROME":
                x *= 1.5
                m *= 1.5
            n = 1 + (self.seal[i] == "RED")
            photo = []
            for obj, k, v, src in self.j:
                if k in SCORE_SUITS and SCORE_SUITS[k] in st:
                    m += 3
                elif k == "j_photograph" and f:
                    photo.append((m, x))
                elif k == "j_business" and f:
                    pass
                elif k == "j_sock_and_buskin" and f:
                    n += 1
                elif k == "j_hack" and r in (2, 3, 4, 5):
                    n += 1
                elif k == "j_dusk" and self.hl == 1:
                    n += 1
                elif k in ("j_selzer", "j_seltzer"):
                    n += 1
                elif k == "j_triboulet" and r in (12, 13):
                    m *= 2
                    x *= 2
                elif k == "j_smiley" and f:
                    m += 5
                elif k == "j_scary_face" and f:
                    c += 30
                elif k == "j_scholar" and r == 14:
                    c += 20
                    m += 4
                elif k == "j_even_steven" and r in (2, 4, 6, 8, 10):
                    m += 4
                elif k == "j_odd_todd" and r in (3, 5, 7, 9, 14):
                    c += 31
                elif k == "j_fibonacci" and r in (2, 3, 5, 8, 14):
                    m += 8
                elif k == "j_arrowhead" and "S" in st:
                    c += 50
                elif k == "j_onyx_agate" and "C" in st:
                    m += 7
                elif k == "j_ancient" and named_suit(src) in st:
                    m *= 1.5
                    x *= 1.5
                elif k == "j_idol" and named_rank(src) == r and named_suit(src) in st:
                    m *= 2
                    x *= 2
                elif k == "j_walkie_talkie" and r in (4, 10):
                    m += 4
                    c += 10
                elif k == "j_hiker":
                    # The permanent chip bonus is awarded after this trigger.
                    # Completed upgrades are read from the visible description.
                    pass
                elif k == "j_bloodstone" and "H" in st and id(obj) in getattr(self, "blood", ()):
                    m *= 1.5
                    x *= 1.5
                elif k == "j_ticket":
                    pass
            # Compute first-face variant including the true order of reactions.
            px = x
            pm = m
            for pm0, px0 in photo:
                pm += pm0 * (x / px0) + (pm - m)
                px *= 2
            out[i] = (c, x, m, n, px, pm)
        return out

    def legal(self, ix, h):
        if any(i not in ix for i in self.force):
            return False
        if self.blind == "The Psychic" and len(ix) < 5:
            return False
        if self.blind == "The Mouth" and self.prior and h not in self.prior:
            return False
        if self.blind == "The Eye" and h in self.prior:
            return False
        return True

    def base(self, kind):
        h = self.levels[NAMES[kind]]
        c = h["chips"]
        m = h["mult"]
        if self.blind == "The Arm" and h["level"] > 1:
            c -= [10, 15, 20, 20, 30, 15, 25, 30, 40, 35, 40, 50][kind]
            m -= [1, 1, 1, 2, 3, 2, 2, 3, 4, 3, 4, 3][kind]
        if self.blind == "The Flint":
            return (c + 1) // 2, (m + 1) // 2
        return c, m

    def held(self, ix):
        held = tuple(i for i in self.all if i not in ix)
        if getattr(self, "arrange_held", False):
            held = holding.order(self, held)
        low = min((self.r[i] for i in held if self.r[i]), default=-1)
        fist = next((i for i in reversed(held) if self.r[i] == low), -1)
        x = 1.0
        m = 0.0
        k = self.k
        for i in held:
            if not self.ok[i]:
                continue
            for repeat in range(1 + int(self.seal[i] == "RED") + k["j_mime"]):
                if self.ability[i] == "STEEL":
                    x *= 1.5
                    m *= 1.5
                if k["j_raised_fist"] and i == fist:
                    m += 2 * self.v[i] * k["j_raised_fist"]
                if k["j_shoot_the_moon"] and self.r[i] == 12:
                    m += 13 * k["j_shoot_the_moon"]
                if k["j_baron"] and self.r[i] == 13:
                    f = 1.5 ** k["j_baron"]
                    x *= f
                    m *= f
        return held, x, m

    def enough_suits(self, sc, double):
        # Seeing Double ignores disabled cards. Flower Pot still counts the
        # printed suit but each wild card can fill only one missing suit.
        seen = set()
        wild = 0
        for i in sc:
            if self.scored_ability[i] == "WILD":
                wild += self.ok[i]
            elif double:
                if self.ok[i]:
                    seen.update(self.scored_suits[i])
            else:
                choice = next(
                    (st for st in "HDSC" if st in self.scored_suits[i] and st not in seen), None
                )
                if choice:
                    seen.add(choice)
        if double:
            if "C" not in seen:
                wild -= 1
            if not (seen - {"C"}):
                wild -= 1
            return wild >= 0
        return len(seen) + wild >= 4

    def finish(self, ix, kind, sc):
        """Compile the fixed late phase as (chips, multiplier, additive)."""
        c = 0
        x = 1.0
        m = 0.0
        held, hx, hm = self.held(ix)
        pair, two, three, straight, flush = contains_kind(kind)
        hand = NAMES[kind]
        cs = self.levels[hand]
        trio = kind in (7, 9, 11)
        mults = {
            "j_jolly": (pair, 8),
            "j_zany": (three, 12),
            "j_mad": (two, 10),
            "j_crazy": (straight, 12),
            "j_droll": (flush, 10),
        }
        chipper = {
            "j_sly": (pair, 50),
            "j_wily": (three, 100),
            "j_clever": (two, 80),
            "j_devious": (straight, 100),
            "j_crafty": (flush, 80),
        }
        xs = {
            "j_duo": (pair, 2),
            "j_trio": (three, 3),
            "j_family": (trio, 4),
            "j_order": (straight, 3),
            "j_tribe": (flush, 2),
        }
        k = self.k
        for card, j, v, src in self.j:
            edition = mod(card).get("edition")
            if edition == "FOIL":
                c += 50
            elif edition == "HOLO":
                m += 10
            times = 1
            if j in mults:
                req, z = mults[j]
                if req:
                    m += z
            elif j in chipper:
                req, z = chipper[j]
                if req:
                    c += z
            elif j in xs:
                req, z = xs[j]
                if req:
                    times = z
            elif j == "j_joker":
                m += 4
            elif j == "j_half" and len(ix) <= 3:
                m += 20
            elif j == "j_banner":
                c += 30 * self.dl
            elif j == "j_blue_joker":
                c += 2 * self.remain
            elif j == "j_bull":
                c += 2 * max(0, self.money)
            elif j == "j_stuntman":
                c += 250
            elif j == "j_ice_cream":
                c += v
            elif j == "j_mystic_summit" and self.dl == 0:
                m += 15
            elif j == "j_gros_michel":
                m += 15
            elif j == "j_popcorn":
                m += v
            elif j == "j_abstract":
                m += 3 * len(self.jokers)
            elif j == "j_supernova":
                m += cs["played"] + 1
            elif j == "j_ride_the_bus":
                m += 0 if any(self.face[i] and self.ok[i] for i in sc) else v + 1
            elif j == "j_green_joker":
                m += v + 1
            elif j == "j_trousers":
                m += v + 2 * int(two)
            elif j == "j_flash":
                m += v
            elif j in (
                "j_erosion",
                "j_red_card",
                "j_fortune_teller",
                "j_swashbuckler",
                "j_bootstraps",
                "j_ceremonial",
            ):
                m += v
            elif j == "j_half_joker" and len(ix) <= 3:
                m += 20
            elif j == "j_acrobat" and self.hl == 1:
                times = 3
            elif j == "j_blackboard" and all({"S", "C"} & self.match[i] for i in held):
                times = 3
            elif j == "j_card_sharp" and cs["played_this_round"] > 0:
                times = 3
            elif j == "j_cavendish":
                times = 3
            elif j == "j_loyalty_card" and ("Active" in desc(src) or "active" in desc(src)):
                times = 4
            elif j == "j_ramen":
                times = v or 2
            elif j == "j_seeing_double":
                pattern = getattr(self, "forecast_pattern", None)
                if pattern & 1 if pattern is not None else self.enough_suits(sc, True):
                    times = 2
            elif j == "j_flower_pot":
                pattern = getattr(self, "forecast_pattern", None)
                if pattern & 2 if pattern is not None else len(sc) >= 4 and self.enough_suits(sc, False):
                    times = 3
            elif j == "j_stencil":
                times = max(
                    1,
                    self.s["jokers"]["limit"]
                    - len(self.jokers)
                    + sum(q.get("key") == "j_stencil" for q in self.jokers),
                )
            elif j == "j_dna":
                pass
            elif j in ("j_driver_license", "j_drivers_license"):
                times = 3 if v >= 16 else 1
            elif j == "j_duo":
                pass
            elif j in (
                "j_hologram",
                "j_constellation",
                "j_lucky_cat",
                "j_glass",
                "j_caino",
                "j_yorick",
                "j_throwback",
                "j_steel_joker",
                "j_campfire",
                "j_hit_the_road",
                "j_madness",
            ):
                times = max(1, v)
            elif j == "j_vampire":
                # The compressed draw model has no individual scored subset.
                # Only an explicit scoring line receives a growth increment.
                gain = (
                    sum(self.feeds[i] for i in sc)
                    if self.feeds and not hasattr(self, "forecast_pattern")
                    else 0
                )
                times = max(1.0, v) + 0.1 * gain
            elif j == "j_obelisk":
                others = max(z["played"] for z in self.levels.values())
                times = 1 if self.levels[hand]["played"] >= others else max(1, v) + 0.2
            elif j == "j_square":
                c += v + 4 * (len(ix) == 4)
            elif j == "j_runner":
                c += v + 15 * straight
            elif j == "j_wee":
                c += v + 8 * sum(
                    self.reacts[i][3] + (2 * k["j_hanging_chad"] if i == sc[0] else 0)
                    for i in sc
                    if self.ok[i] and self.r[i] == 2
                )
            elif j in ("j_castle", "j_stone", "j_odd_todd_fake"):
                c += v
            elif j == "j_scary_face":
                pass
            elif j == "j_vagabond":
                pass
            elif j == "j_misprint":
                m += getattr(self, "misprints", {}).get(id(card), 10)
            elif j == "j_joker_stencil":
                times = v or 1
            if card.get("rarity") == 2:
                times *= 1.5 ** k["j_baseball"]
            if edition == "POLYCHROME":
                times *= 1.5
            x *= times
            m *= times
        if "v_observatory" in (self.s.get("used_vouchers") or {}):
            qty = sum(a["key"] == "c_" + PLANETS[hand] for a in area(self.s, "consumables"))
            x *= 1.5**qty
            m *= 1.5**qty
        return c, x * hx, m + x * hm

    def best(self, ix, kind, sc, exact=False):
        bc, bm = self.base(kind)
        dc, mx, ma = self.finish(ix, kind, sc)
        chad = self.k["j_hanging_chad"] * 2
        photo = self.k["j_photograph"]

        def calc(order):
            c = bc + dc
            m = bm
            done = False
            for z, i in enumerate(order):
                if i not in self.reacts:
                    continue
                add, x, b, n, px, pm = self.reacts[i]
                if photo and self.face[i] and not done:
                    done = True
                    x, b = px, pm
                times = n + (chad if z == 0 else 0)
                c += add * times
                if times == 1:
                    m = m * x + b
                else:
                    for _ in range(times):
                        m = m * x + b
            return int(c * (m * mx + ma))

        shown = calc(sc)
        special = self.special
        risky = any(any(special[i]) or self.ed[i] == "POLYCHROME" for i in sc)
        if len(sc) <= 1:
            return shown, sc, shown, shown
        if risky or photo or self.k["j_ancient"] or self.k["j_triboulet"] or self.k["j_idol"]:
            if exact or len(sc) < 4:
                orders = permutations(sc)
            else:
                std = sorted(
                    sc, key=lambda i: (self.ability[i] == "GLASS", self.ed[i] == "POLYCHROME", special[i])
                )
                orders = ((a,) + tuple(x for x in std if x != a) for a in sc)
        elif chad:
            orders = ((a,) + tuple(x for x in sc if x != a) for a in sc)
        else:
            return shown, sc, shown, shown
        best = shown
        line = sc
        right = 0
        for o in orders:
            score = calc(o)
            if score > best or (
                risky
                and score == best
                and tuple(special[i] for i in o[::-1]) > tuple(special[i] for i in line[::-1])
            ):
                best = score
                line = o
            if exact and all(any(special[i]) <= any(special[j]) for i, j in zip(o, o[1:])):
                right = max(right, score)
        return best, line, shown, right or best

    def final(self, ix):
        ix = tuple(sorted(ix))
        kind, sc = self.classify(ix)
        score, order, shown, right = self.best(ix, kind, sc, True)
        it = iter(order)
        play = [next(it) if i in sc else i for i in ix]
        # A non-scoring kicker cannot use up a first-scoring trigger.
        if order and any(self.special[order[-1]]):
            k = len(order)
            while k and any(self.special[order[k - 1]]):
                k -= 1
            tail = order[k:]
            play = [v for v in play if v not in tail] + list(tail)
        special_kickers = [i for i in play if i not in order and any(self.special[i])]
        if special_kickers:
            play = [i for i in play if i not in special_kickers] + special_kickers
        additions = {}
        if getattr(self, "arrange_held", False):
            held, _, _ = self.held(ix)
            if held != tuple(sorted(held)):
                baseline = copy(self)
                baseline.arrange_held = False
                old = baseline.best(ix, kind, sc, True)[0]
                if score > old:
                    additions = dict(held_order=list(held), prior_held_score=old)
        return dict(
            **additions,
            score=score,
            kind=NAMES[kind],
            order=play,
            shown=shown,
            right=right,
            special=any(any(self.special[i]) for i in sc),
            scoring=list(order),
        )
