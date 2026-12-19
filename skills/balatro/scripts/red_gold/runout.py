"""Compare only fixed legal first moves across shared random public-card draws.

The subsequent policy sees each simulated hand as it is dealt. Decisions
affected by hidden cards remain with the existing masked policy. A second
independent set of draws must confirm a sufficiently large change in the
probability of surviving the blind. This does not predict the game's RNG.
"""

import ctypes as C
from copy import copy
from hashlib import blake2b

from sampling import D, I, dp, ip, lib, mask, prep, sample, stock
from scoring import NAMES, Hand
from twohands import discard, play
from twohands import reconsider as two_move

lib.runout.argtypes = [ip, dp, dp, C.POINTER(dp), dp, I, I, I, I, I, C.c_uint64, D, I, I, I, D, dp]
lib.runout.restype = I

RESTRICTED = {"The Mouth": 1, "The Eye": 2}
EXCLUDE = {
    "The Hook",
    "The Wheel",
    "The Mark",
    "The Fish",
    "The Serpent",
    "The Arm",
    "Cerulean Bell",
    "Crimson Heart",
    "Amber Acorn",
    "The Ox",
    "The Tooth",
    "The House",
}
DYNAMIC = (
    "j_bloodstone",
    "j_obelisk",
    "j_yorick",
    "j_hit_the_road",
    "j_loyalty_card",
    "j_wee",
    "j_selzer",
    "j_seltzer",
)


def eligible(h, best):
    if (
        h.hl < 2
        or h.hl > 5
        or h.dl < 0
        or h.dl > 3
        or h.n < 5
        or h.n > 9
        or h.s["ante_num"] < 2
        or h.force
        or h.dark
        or h.minimum != 5
        or best[0]
        or h.gap <= 0
        or best[2] <= 0
        or h.remain < 5 * (h.hl - 1 + h.dl)
        or h.blind in EXCLUDE
        or any(h.k[j] for j in DYNAMIC)
        or any(j.get("key") == "HIDDEN" for j in h.jokers)
    ):
        return False
    if h.blind in RESTRICTED:
        return True
    return h.hl in (3, 4) and h.s["ante_num"] >= 3 and best[2] * h.hl < h.gap * 1.27


def build_table(h, used, last, repeated):
    t = copy(h)
    t.dl = h.dl - used
    t.hl = 1 if last else 2
    if repeated:
        t.levels = {k: dict(z, played_this_round=z["played_this_round"] + 1) for k, z in h.levels.items()}
    if used and h.k["j_ramen"]:
        t.j = [(c, j, max(1.0, v - 0.07 * used) if j == "j_ramen" else v, src) for c, j, v, src in h.j]
    return prep(t, [], after_play=True, linear=True)[2]


class Plan:
    def __init__(self, h, pool):
        self.h = h
        self.pool = len(pool)
        self.mode = RESTRICTED.get(h.blind, 0)
        self.cfg, self.cards, _ = prep(h, pool, after_play=True)
        self.last = self.cards
        if h.k["j_dusk"]:
            t = Hand(dict(h.s, round=dict(h.round, hands_left=1)), h.jokers)
            self.last = prep(t, pool, after_play=True)[1]

        def old(name):
            return max((v for _, j, v, _ in h.j if j == name), default=0.0)

        self.growth = (D * 7)(
            old("j_green_joker"),
            old("j_ride_the_bus"),
            h.k["j_square"],
            h.k["j_runner"],
            h.k["j_blue_joker"],
            h.k["j_ice_cream"],
            old("j_ice_cream"),
        )
        self.late = {}
        self.tables = (dp * (4 * (h.dl + 1)))()
        for i in range(len(self.tables)):
            spent = i // 4
            if not (h.k["j_ramen"] or h.k["j_banner"] or h.k["j_mystic_summit"]):
                spent = 0
            signature = spent, bool((i & 2) and h.k["j_acrobat"]), bool((i & 1) and h.k["j_card_sharp"])
            if signature not in self.late:
                self.late[signature] = build_table(h, *signature)
            self.tables[i] = self.late[signature]
        msg = repr((h.r, h.suit, h.hl, h.dl, h.gap, h.blind, sorted(h.prior)))
        self.seed = int.from_bytes(blake2b(msg.encode(), digest_size=8).digest(), "big")

    def estimate(self, move, samples=25, repeat=0):
        ix, k, face, now = move
        seed = self.seed ^ ((0xD1B54A32D192ED03 * repeat) & ((1 << 64) - 1))
        out = (D * 3)()
        n = lib.runout(
            self.cfg,
            self.cards,
            self.last,
            self.tables,
            self.growth,
            self.pool,
            self.h.hl,
            self.h.dl,
            self.mode,
            samples,
            seed,
            self.h.gap,
            mask(ix),
            k,
            face,
            now,
            out,
        )
        if n != samples:
            raise ValueError("unsupported public forecast")
        return tuple(out)


def cycle(h, seen):
    """When every allowed hand is absent and discards are exhausted, choose
    which cards to cycle for zero points with the unavoidable blocked play."""
    if (
        h.blind not in RESTRICTED
        or not h.prior
        or h.force
        or h.dark
        or h.dl
        or h.hl < 2
        or h.remain < 5
        or h.n > 9
        or h.minimum != 5
    ):
        return None
    f = copy(h)
    f.hl = h.hl - 1
    # Score the next move, without charging another discard to the forecast.
    # No value for the current blocked play is added.
    draws = sample(f, 0, seen, rounds=26, cycle=True)
    if not draws or draws[0][2] <= 0:
        return None
    ix = sorted(draws[0][0])
    order = sorted(ix, key=lambda i: h.special[i])
    return (
        "play",
        dict(cards=ix),
        dict(
            kind="obscured or blocked",
            order=order,
            score=0,
            special=any(any(h.special[i]) for i in ix),
            uncertain=True,
            cycle=True,
        ),
    )


def precise(h, q):
    ix = q[3]
    if len(ix) >= 4:
        q = (*q[:2], h.final(ix)["score"], ix, q[4])
    return play(h, q)


def candidates(h, best, actions, first):
    opts = {first: 0.0}
    kinds = set()
    ranked = sorted(actions, reverse=True)
    special = h.blind in RESTRICTED
    for q in [best, *ranked]:
        if q[4] in kinds or q[0] or q[2] <= 0:
            continue
        if not special and q[2] < best[2] * (0.22 if h.k["j_card_sharp"] else 0.46):
            continue
        kinds.add(q[4])
        m = precise(h, q)
        opts.setdefault(m, -0.003)
        if len(opts) >= 6:
            break
    # Vary the kickers, keeping a pair or retaining a valuable held card.
    for q in ranked:
        if len(opts) >= 8:
            break
        if q[2] < best[2] * 0.79 or q[0]:
            continue
        if not any(old[1] == q[4] and len(old[0]) == len(q[3]) and old[3] >= 0 for old in opts):
            opts.setdefault(precise(h, q), -0.009)
    if h.dl:

        def add(keep):
            spare = [
                i
                for i in h.all
                if i not in keep
                and h.ability[i] not in ("STEEL", "GLASS")
                and h.seal[i] != "BLUE"
                and not (h.k["j_shoot_the_moon"] and h.r[i] == 12)
                and not (h.k["j_baron"] and h.r[i] == 13)
            ]
            spare.sort(key=lambda i: (h.seal[i] != "PURPLE", h.ok[i], h.v[i] + 14 * bool(h.ed[i]), i))
            if spare:
                opts.setdefault(discard(spare[:5]), -0.014)

        add(h.classify(best[3])[1])
        add([i for i in h.all if h.r[i] and h.r.count(h.r[i]) > 1])
        for suit in "SHDC":
            hold = [i for i in h.all if suit in h.match[i]]
            if len(hold) >= 4:
                add(hold)
    for opt in list(opts)[1:]:
        if any(h.seal[i] == "BLUE" for i in opt[0]) and h.s["ante_num"] < 8:
            opts[opt] -= 0.032
        if opt[3] < 0 and h.k["j_green_joker"]:
            opts[opt] -= 0.018
    return opts


def reconsider(h, best, actions, seen, decision, trial=None):
    if not eligible(h, best):
        return two_move(h, best, actions, seen, decision)
    if h.blind == "The Mouth" and hasattr(h, "initial_lock") and h.prior != h.initial_lock:
        h = copy(h)
        h.prior = h.initial_lock
    name, kw, extra = decision
    if name == "discard":
        if extra.get("reason") not in ("sample", "set up repeat pair", "forced redraw", "repeat locked hand"):
            return decision
        initial = discard(kw["cards"])
    else:
        ix = tuple(kw["cards"])
        if "score" not in extra or extra["score"] >= h.gap:
            return decision
        k = h.classify(ix)[0]
        initial = play(h, (0, 0, extra["score"], ix, k))
    choices = candidates(h, best, actions, initial)
    if len(choices) < 2:
        return decision
    pool = stock(h, set(seen) | set(zip(h.r, h.suit)))
    if not 5 * (h.hl - 1 + h.dl) <= len(pool) <= 100:
        return decision
    plan = Plan(h, pool)

    def utility(p):
        return p[0] + 0.047 * p[1] + 0.009 * p[2]

    size = 38 if h.blind in RESTRICTED else 22
    scores = {m: utility(plan.estimate(m, size)) + cost for m, cost in choices.items()}
    top = max(scores, key=scores.get)
    if top == initial or scores[top] < scores[initial] + 0.083:
        return decision
    draw = 128 if h.blind in RESTRICTED else 88
    old = plan.estimate(initial, draw, 1)
    new = plan.estimate(top, draw, 1)
    if utility(new) + choices[top] < utility(old) + 0.053 or new[0] < old[0] + 0.045:
        return decision
    if trial is not None:
        trial.append((plan, initial, top))
    detail = dict(
        previous=name,
        previous_kind=NAMES[initial[1]] if initial[3] >= 0 else None,
        prior=round(old[0], 3),
        proposed=round(new[0], 3),
        sample=draw,
        blind=h.blind,
    )
    if top[3] < 0:
        return "discard", dict(cards=list(top[0])), dict(reason="blind forecast", runout=detail)
    return "play", dict(cards=list(top[0])), dict(h.final(top[0]), runout=detail)
