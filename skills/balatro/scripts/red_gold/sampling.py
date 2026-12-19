"""One-draw estimates, conditioned on public observations only.
The population starts as a normal Red deck. A seen rank/suit is taken out
within a round. Newly created cards and unseen enhancements are approximations.
"""

import ctypes as C
from ctypes import c_int as I
import hashlib
from copy import copy
from functools import lru_cache
from native import library

from engine import popcount, mod
from focus import finish_kind, slots
from scoring import NAMES, RANK, SUITS, Hand, named_rank, named_suit, rank, suit

D = C.c_double
lib = C.CDLL(str(library()))
ip, dp = C.POINTER(I), C.POINTER(D)
lib.drawcalc.argtypes = [ip, dp, dp, I, I, ip, I, D, D, D, dp, C.c_uint64]
lib.drawcalc.restype = I
lib.finish_draw.argtypes = lib.drawcalc.argtypes
lib.finish_draw.restype = I
lib.probe.argtypes = [ip, dp, dp, I]
lib.probe.restype = D
Y = {"S": 1, "H": 2, "C": 4, "D": 8}
RED = tuple((r, st) for st in SUITS for r in range(2, 15))


def mask(idx):
    return sum(1 << i for i in idx)


def indices(m):
    return [i for i in range(m.bit_length()) if m >> i & 1]


@lru_cache(maxsize=512)
def options(n, forced):
    return tuple(q for q in range(1, 1 << n) if popcount(q) <= 5 and q & forced == forced)


def stock(h, seen):
    pool = []
    kill = {"The Head": "H", "The Goad": "S", "The Club": "C", "The Window": "D"}.get(h.blind)
    leaf = h.blind == "Verdant Leaf" and not any(h.ok)
    remainder = h.s.get("unseen")
    if remainder and len(remainder) <= 100:
        for c, played in remainder:
            r = rank(c)
            st = suit(c)
            debuff = bool(
                leaf
                or (kill and (kill == st or mod(c).get("enhancement") == "WILD"))
                or (h.blind == "The Plant" and (r in (11, 12, 13) or h.k["j_pareidolia"]))
                or (played and h.blind == "The Pillar")
            )
            pool.append(dict(c, state={"debuff": True}) if debuff else c)
        return pool
    for r, st in RED:
        if (r, st) in seen:
            continue
        debuff = (
            leaf or kill == st or (h.blind == "The Plant" and (r in (11, 12, 13) or h.k["j_pareidolia"]))
        )
        pool.append(
            dict(
                key=st + "_" + RANK[r], value=dict(rank=RANK[r], suit=st), state={"debuff": bool(debuff)}
            )
        )
    return pool


def cards_for(h):
    data = []
    for i in h.all:
        hx = 1.0
        hm = 0.0
        if h.ok[i]:
            for _ in range(1 + (h.seal[i] == "RED") + h.k["j_mime"]):
                if h.ability[i] == "STEEL":
                    hx *= 1.5
                    hm *= 1.5
                if h.r[i] == 12:
                    hm += 13 * h.k["j_shoot_the_moon"]
                if h.r[i] == 13 and h.k["j_baron"]:
                    f = 1.5 ** h.k["j_baron"]
                    hx *= f
                    hm *= f
        rx = h.reacts.get(i, (0, 1, 0, 1, 1, 0))
        if h.r[i] == 2 and h.k["j_wee"]:
            rx = (rx[0] + 8 * h.k["j_wee"], *rx[1:])
        data.extend(
            (
                h.r[i],
                sum(Y[st] for st in h.match[i]),
                h.v[i],
                int(h.ok[i]),
                int(h.face[i]),
                *rx,
                hx,
                hm,
                int(h.scored_ability[i] == "WILD"),
            )
        )
    return data


def prep(h, population=None, after_play=False, linear=False):
    """Turn fixed late effects into scoring coefficients, including retriggers."""
    assert 1 <= h.n <= 11
    future = population is not None
    data = cards_for(h)
    if population:
        data.extend(cards_for(Hand(dict(h.s, hand={"cards": population}), h.jokers)))
    k = h.k
    allow = 0
    for i, name in enumerate(NAMES):
        if (h.blind == "The Mouth" and h.prior and name not in h.prior) or (
            h.blind == "The Eye" and name in h.prior
        ):
            continue
        allow |= 1 << i
    black = bool(k["j_blackboard"])
    held = (
        any(k[j] for j in ("j_raised_fist", "j_shoot_the_moon", "j_baron"))
        or "STEEL" in h.ability
        or any(mod(c).get("enhancement") == "STEEL" for c in (population or ()))
    )
    interact = black or bool(k["j_raised_fist"] or k["j_square"])
    cfg = (I * 13)(
        h.n,
        0 if future else mask(h.force),
        2 * k["j_hanging_chad"],
        k["j_photograph"],
        k["j_splash"],
        k["j_raised_fist"],
        int(h.blind == "The Psychic"),
        allow,
        int(interact),
        k["j_shortcut"],
        int(held),
        int(bool(k["j_seeing_double"])) + 2 * int(bool(k["j_flower_pot"])),
        int(black),
    )
    t = copy(h)
    if future and not after_play:
        t.dl = max(0, h.dl - 1)
        t.remain = max(0, h.remain - 4)
        t.j = [
            (
                obj,
                j,
                max(v - 1, 0) if j == "j_green_joker" else max(1, v - 0.07) if j == "j_ramen" else v,
                src,
            )
            for obj, j, v, src in h.j
        ]
    t.match = [{"D"}, {"S"}]
    t.r = [10, 10]
    t.ok = [True, True]
    t.held = lambda ix: ((colour,), 1.0, 0.0)
    late = []
    cache = {}
    if linear:
        # A unit change to an additive joker may itself be multiplied later.
        # Obtain the per-unit effect from the regular scorer in each situation.
        probes = []
        for name in ("j_green_joker", "j_ride_the_bus", "j_trousers", "j_supernova"):
            if not k[name]:
                probes.append(None)
                continue
            q = copy(t)
            if name == "j_supernova":
                q.levels = {n: dict(v, played=v["played"] + 1) for n, v in t.levels.items()}
            else:
                q.j = [(a, j, v + int(name == j), src) for a, j, v, src in t.j]
            probes.append(q)
    for pattern in range(1 + cfg[11]):
        t.forecast_pattern = pattern
        for kind in range(len(NAMES)):
            base = t.base(kind)
            for size in range(6):
                length = size if k["j_square"] or k["j_half"] or k["j_half_joker"] else 1
                for face in range(2):
                    t.face = [bool(face), False]
                    for colour in range(2):
                        key = (
                            kind,
                            length,
                            face if k["j_ride_the_bus"] else 0,
                            colour if black else 0,
                            pattern,
                        )
                        if key not in cache:
                            ix = tuple(range(length))
                            entry = (*base, *t.finish(ix, kind, (0,)))
                            if linear:
                                more = []
                                for q in probes:
                                    if q is None:
                                        more.append(0.0)
                                    else:
                                        q.face = t.face
                                        q.forecast_pattern = pattern
                                        more.append(q.finish(ix, kind, (0,))[2] - entry[4])
                                entry = (*entry, *more)
                            cache[key] = entry
                        late.extend(cache[key])
    assert len(data) == 14 * (h.n + len(population or [])) and len(late) == (2592 if linear else 1440) * (
        1 + cfg[11]
    )
    return cfg, (D * len(data))(*data), (D * len(late))(*late)


def probe(h, ix=()):
    return lib.probe(*prep(h), mask(ix))


def sample(h, now, seen=(), rounds=13, aim_clear=False, cycle=False):
    if h.minimum != 5 or h.n > 11 or not h.n or h.remain <= 0:
        return []
    visible = set(seen) | set(zip(h.r, h.suit))
    population = stock(h, visible)
    if not population:
        return []
    # Unknown cards stay completely masked. Estimate only plays after discarding
    # all unknowns, never using any hidden identity, rank, suit, or enhancement.
    required = mask(h.force) | mask(h.dark)
    opts = options(h.n, required)
    if (
        h.hl >= 2
        and h.s["ante_num"] < 8
        and slots(h.s)
        and "BLUE" in h.seal
        and (now * h.hl > 0.72 * h.gap or (h.dl >= 2 and h.hl >= 3))
    ):
        keep = mask(i for i in h.all if h.ok[i] and h.seal[i] == "BLUE") & ~required
        if keep and popcount(keep) <= 2:
            opts = tuple(v for v in opts if not v & keep) or opts
    if not opts:
        return []
    encoded = repr((h.r, h.suit, h.blind, h.dl, h.hl, h.gap, sorted(visible))).encode()
    seed = int.from_bytes(hashlib.blake2b(encoded, digest_size=8).digest(), "big")
    out = (D * 20)()
    final = bool(h.hl == 1 and h.dl == 1 and not aim_clear)
    effort = max(rounds, 36 if h.n <= 8 else 24) if final else rounds
    calculator = lib.finish_draw if final else lib.drawcalc
    result = calculator(
        *prep(h, population, after_play=cycle),
        len(population),
        len(opts),
        (I * len(opts))(*opts),
        effort,
        h.gap,
        h.gap if aim_clear else h.gap / max(1, h.hl),
        now,
        out,
        seed,
    )
    return [(indices(int(out[j])), *out[j + 1 : j + 5]) for j in range(0, 5 * result, 5)]


def advice(h, n, kind, w, seen, ix):
    if h.n > 11 or not h.dl or h.minimum != 5 or h.gap < 1:
        return None
    k = h.k
    need = h.gap / max(1, h.hl)
    ratio = n / max(1, need)
    last = h.hl == 1
    special = (
        any(
            k[j]
            for j in ("j_mystic_summit", "j_burnt", "j_castle", "j_mail", "j_yorick", "j_hit_the_road")
        )
        or "PURPLE" in h.seal
    )
    if (
        h.s["ante_num"] == 1
        and not h.jokers
        and h.hl >= 3
        and h.dl
        and h.gap <= 300
        and n < h.gap
        and not h.dark
    ):
        # The Red Deck earns only the unused hands on the first small blind.
        # Choose a draw for a one-play clear while at least two hands remain.
        plans = sample(h, n, seen, rounds=18, aim_clear=True)
        if plans:
            disc, u, avg, hit, better = max(plans, key=lambda p: (p[3], p[2]))
            if hit > 0.08 or (avg > n * 0.8 and h.dl > 1):
                return (
                    "discard",
                    dict(cards=sorted(disc)),
                    dict(reason="opening clear", expected=round(avg, 1), clear=round(hit, 3)),
                )
    if (
        h.blind not in ("The Serpent", "The Eye", "The Mouth", "The Hook")
        and not h.dark
        and not h.force
        and h.hl >= 2
        and h.dl >= 1
        and h.s["ante_num"] <= 4
        and n >= 0.52 * h.gap
        and n < h.gap
        and not any(
            k[j]
            for j in (
                "j_banner",
                "j_ramen",
                "j_green_joker",
                "j_card_sharp",
                "j_delayed_grat",
                "j_ride_the_bus",
                "j_square",
                "j_blue_joker",
                "j_supernova",
                "j_trousers",
                "j_yorick",
            )
        )
    ):
        finish = sample(h, n, seen, rounds=12, aim_clear=True)
        scoring = set(h.classify(ix)[1])
        for change, _, avg, hit, better in sorted(finish, key=lambda option: -option[3]):
            if any(h.seal[i] == "BLUE" or h.ability[i] in ("GOLD", "STEEL", "GLASS") for i in change):
                continue
            if (
                not scoring.intersection(change)
                and hit >= 0.12
                and avg >= n * 0.97
                or (h.dl > 1 and h.hl >= 3 and hit >= 0.32 and avg >= n * 0.9)
            ):
                return (
                    "discard",
                    dict(cards=sorted(change)),
                    dict(reason="spare hand", expected=round(avg, 1), clear=round(hit, 3)),
                )
    if not last and ratio > 1.67 and n > 260 and not special and not (h.blind == "The Eye" and kind < 2):
        return False
    choices = sample(h, n, seen, rounds=22 if last else (9 if h.n > 8 else 12))
    if not choices:
        return None
    mail = {named_rank(src) for _, j, v, src in h.j if j == "j_mail"}
    castle = {named_suit(src) for _, j, v, src in h.j if j == "j_castle"}

    def bonus(disc):
        keep = 0.0
        gain = 0.0
        for i in disc:
            if not h.ok[i]:
                continue
            if h.seal[i] == "BLUE":
                keep += 0.44
            if h.seal[i] == "PURPLE":
                gain += 0.22
            if h.ability[i] == "GOLD":
                keep += 0.15
            if h.r[i] in mail:
                gain += 0.44
            if k["j_hit_the_road"] and h.r[i] == 11:
                gain += 0.85
            if h.match[i] & castle:
                gain += 0.07
            if k["j_yorick"]:
                gain += 0.025
        return (gain - keep) * w["cash_hand"] * (0.06 if last else 0.44 if ratio < 0.62 else 1.0)

    plans = []
    for disc, utility, avg, hit, better in choices:
        u = utility + bonus(disc)
        plans.append((u, disc, avg, hit, better))
    u, disc, avg, hit, better = max(plans)
    cost = w["discard_cost"] * (
        (0.35 if h.s["ante_num"] < 5 else 0.17) * k["j_green_joker"]
        + 0.045 * k["j_ramen"]
        + 0.07 * k["j_banner"]
        + 0.13 * k["j_delayed_grat"]
    )
    scarcity = 0.04 if h.dl >= h.hl else 0.11 if h.dl >= h.hl * 0.66 else 0.22
    if h.blind == "The Mouth" and not h.prior and kind >= 3 and ratio < 2.1:
        cost -= 0.25
    if (
        h.s["ante_num"] <= 4
        and k["j_green_joker"]
        and h.hl >= 3
        and ratio > 1.10
        and h.blind not in ("The Mouth", "The Eye", "The Wall")
    ):
        return False
    if h.blind == "The Eye" and kind < 2 and h.hl > 1:
        cost -= 0.37
    setup = bool(
        k["j_card_sharp"]
        and kind <= 2
        and not h.levels[NAMES[kind]]["played_this_round"]
        and h.hl > 1
        and kind == finish_kind(h.s)
    )
    if setup:
        cost += 0.37 if ratio > 0.21 else 0.12
    if not setup and ratio < 0.33 and avg > 1.6 * n and h.dl >= min(2, h.hl) and not k["j_banner"]:
        cost -= 0.31
    if k["j_mystic_summit"] and h.dl > 1 and not k["j_banner"]:
        cost -= 0.21
    if h.dl == 1 and kind >= 4 and ratio > 0.9 and h.hl > 1:
        cost += 0.43
    baseline = 0.89 * min(2.6, ratio) + 0.26 * min(1.0, ratio)
    beneficial = u > (baseline + scarcity + cost) * max(0.68, min(1.35, 1 - 0.48 * (w["discard"] - 1)))
    if last and hit == 0 and better < 0.005 and all(t[3] == 0 for t in choices):
        # With no hits in this finite sample, seek a different high-ceiling outcome.
        if kind < 4 and not (k["j_baron"] or k["j_shoot_the_moon"]) and set(disc).isdisjoint(ix):
            return None
    if last or beneficial or (ratio < 0.63 and h.dl >= h.hl and avg >= n * 0.92 and not setup):
        return (
            "discard",
            dict(cards=sorted(disc)),
            dict(
                reason="sample",
                estimate=n,
                expected=round(avg, 1),
                clear=round(hit, 3),
                improve=round(better, 3),
            ),
        )
    return False
