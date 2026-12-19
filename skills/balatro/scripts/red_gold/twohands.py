"""Compare the chance of clearing with two hands left.

The same shuffled public inventory is used for alternative first moves.
Simulated later decisions see their own new hand, never the shuffled deck.
The selected alternative has to improve again on fresh random draws. A
simulated clear is never included in the game ledger or the learner.
"""

import ctypes as C
from copy import copy
from hashlib import blake2b
from math import log

from sampling import D, I, dp, ip, lib, mask, prep, stock
from scoring import NAMES, Hand

lib.two_hands.argtypes = [ip, dp, dp, dp, C.POINTER(dp), I, I, I, C.c_uint64, D, I, I, I, D, dp]
lib.two_hands.restype = I

SPECIAL = {
    "The Hook",
    "The Wheel",
    "The Eye",
    "The Mouth",
    "The Mark",
    "The Fish",
    "The Serpent",
    "The Arm",
    "Cerulean Bell",
    "Crimson Heart",
    "Amber Acorn",
}


def possible(h, best):
    return (
        h.hl == 2
        and 0 <= h.dl <= 3
        and h.s["ante_num"] >= 3
        and 5 <= h.n <= 9
        and not h.force
        and not h.dark
        and not best[0]
        and 0 < best[2] < h.gap * 0.80
        and h.blind not in SPECIAL
        and h.minimum == 5
        and h.remain >= 5 * (1 + h.dl)
        and not any(
            h.k[x]
            for x in ("j_bloodstone", "j_obelisk", "j_yorick", "j_hit_the_road", "j_loyalty_card", "j_wee")
        )
        and not any(c.get("key") == "HIDDEN" for c in h.jokers)
    )


def step(h, k, face, square, used):
    """Remaining late triggers after one play and 'used' discards."""
    f = copy(h)
    name = NAMES[k]
    f.levels = dict(h.levels)
    level = h.levels[name]
    f.levels[name] = dict(level, played=level["played"] + 1, played_this_round=level["played_this_round"] + 1)
    f.dl = h.dl - used
    f.hl = 1
    f.remain = max(0, h.remain - 4 * (1 + used))

    def value(j, v):
        if j == "j_square":
            return v + 4 * square
        if j == "j_ride_the_bus":
            return 0 if face else v + 1
        if j == "j_green_joker":
            return max(0, v + 1 - used)
        if j == "j_ice_cream":
            return max(0, v - 5)
        if j == "j_runner":
            return v + 15 * (k in (4, 8))
        if j == "j_trousers":
            return v + 2 * (k in (2, 6, 10))
        if j == "j_ramen":
            return max(1, v - 0.07 * used)
        return v

    f.j = [(obj, j, value(j, v), src) for obj, j, v, src in h.j]
    return f


class Forecast:
    def __init__(self, h, pool):
        self.h = h
        self.pool = pool
        self.cfg, self.cards, self.first = prep(h, pool)
        self.last = self.cards
        if h.k["j_dusk"]:
            f = Hand(dict(h.s, round=dict(h.round, hands_left=1)), h.jokers)
            self.last = prep(f, pool, after_play=True)[1]
        self.late = {}
        self.tables = (dp * (48 * (h.dl + 1)))()
        dependent = any(
            h.k[j] for j in ("j_blue_joker", "j_green_joker", "j_banner", "j_mystic_summit", "j_ramen")
        )
        for idx in range(len(self.tables)):
            used, k = divmod(idx // 4, 12)
            bus = bool(h.k["j_ride_the_bus"] and idx & 2)
            square = bool(h.k["j_square"] and idx & 1)
            group = (
                k
                if h.k["j_supernova"] or h.k["j_card_sharp"]
                else 2
                if h.k["j_trousers"] and k in (2, 6, 10)
                else 4
                if h.k["j_runner"] and k in (4, 8)
                else 0
            )
            signature = (group, bus, square, used if dependent else 0)
            if signature not in self.late:
                future = step(h, k, bus, square, used)
                self.late[signature] = prep(future, [], after_play=True)[2]
            self.tables[idx] = self.late[signature]
        public = (h.r, h.suit, h.hl, h.dl, h.gap, h.blind)
        self.seed = int.from_bytes(blake2b(repr(public).encode(), digest_size=8).digest(), "big")

    def estimate(self, move, samples=42, repeat=0):
        ixs, k, face, now = move
        out = (D * 3)()
        seed = self.seed ^ ((0x9E3779B97F4A7C15 * repeat) & ((1 << 64) - 1))
        n = lib.two_hands(
            self.cfg,
            self.cards,
            self.last,
            self.first,
            self.tables,
            len(self.pool),
            self.h.dl,
            samples,
            seed,
            self.h.gap,
            mask(ixs),
            k,
            face,
            now,
            out,
        )
        if n != samples:
            raise ValueError(("unsupported simulation", n))
        return tuple(out)


def play(h, action):
    _, _, score, idx, k = action
    _, sc = h.classify(idx)
    face = any(h.face[i] and h.ok[i] for i in sc)
    return tuple(idx), k, face, score


def discard(idx):
    return tuple(sorted(idx)), 0, False, -1


def choices(h, best, actions, initial):
    moves = {initial: 0.0}
    seen = set()
    threshold = best[2] * (0.28 if h.k["j_card_sharp"] else 0.56)
    # Include different hand types, widths and retained cards. Every play was
    # already checked for legality by the main hand solver.
    ranked = sorted(actions, reverse=True)
    for t in [best, *ranked]:
        if t[0] or t[2] < threshold:
            continue
        k = t[4]
        ix = t[3]
        kind = k, len(ix)
        if kind in seen:
            continue
        seen.add(kind)
        m = play(h, t)
        delta = t[1] - best[1] - 6.5 * log(max(1, t[2]) / max(1, best[2]))
        moves.setdefault(m, min(0.012, max(-0.12, delta * 0.011)))
        if len(moves) >= 6:
            break
    for t in ranked:
        if len(moves) >= 9:
            break
        if not t[0] and t[2] >= threshold:
            m = play(h, t)
            moves.setdefault(m, max(-0.1, min(0.0, 0.01 * (t[1] - best[1]))))
    if h.dl:
        sc = set(h.classify(best[3])[1])
        left = [
            i
            for i in h.all
            if i not in sc
            and h.seal[i] != "BLUE"
            and h.ability[i] not in ("STEEL", "GLASS")
            and not (h.k["j_shoot_the_moon"] and h.r[i] == 12)
            and not (h.k["j_baron"] and h.r[i] == 13)
        ]
        left.sort(key=lambda i: (h.ok[i], h.v[i] + 20 * bool(h.ed[i]), i))
        if left:
            moves.setdefault(discard(left[:5]), -0.018)
        if len(left) > 2 and h.dl > 1:
            moves.setdefault(discard(left[:2]), -0.018)
    return moves


def reconsider(h, best, actions, seen, decision, trial=None):
    if not possible(h, best):
        return decision
    name, params, extra = decision
    if name == "discard":
        if extra.get("reason") != "sample":
            return decision
        first = discard(params["cards"])
    else:
        ixs = tuple(params["cards"])
        candidate = next((q for q in actions if q[3] == ixs), None)
        if not candidate:
            return decision
        first = play(h, candidate)
    pool = stock(h, set(seen) | set(zip(h.r, h.suit)))
    if not 5 * (1 + h.dl) <= len(pool) <= 100:
        return decision
    opts = choices(h, best, actions, first)
    if len(opts) < 2:
        return decision
    calc = Forecast(h, pool)

    def value(z):
        win, progress, quick = z
        return win + 0.075 * progress + 0.012 * quick

    size = 30 if h.n == 9 else 44
    predictions = {m: calc.estimate(m, size) for m in opts}
    top = max(opts, key=lambda m: value(predictions[m]) + opts[m])
    if top == first or value(predictions[top]) + opts[top] < value(predictions[first]) + 0.061:
        return decision
    old = calc.estimate(first, 96, 1)
    new = calc.estimate(top, 96, 1)
    # A second fresh sample limits selection bias in the first search.
    if value(new) + opts[top] < value(old) + 0.043 or new[0] <= old[0] + 0.025:
        return decision
    if trial is not None:
        trial.append((calc, first, top))
    note = dict(previous=name, prior=round(old[0], 3), proposed=round(new[0], 3), sample=96)
    if top[3] < 0:
        return "discard", dict(cards=list(top[0])), dict(reason="two hands", two_hands=note)
    return "play", dict(cards=list(top[0])), dict(h.final(top[0]), two_hands=note)
