"""Compare similarly scoring plays by the public cards left for the next hand."""

from hashlib import blake2b
from math import log

from sampling import D, I, lib, mask, prep, stock
from scoring import NAMES, Hand


def continuation(h, selected, actions, w, seen):
    """Estimate the next draw, never play out or inspect an actual future game."""
    if h.hl < 2 or h.dark or h.force or h.minimum < 5 or h.n > 11 or h.remain < 5 or selected[0]:
        return selected, None
    if h.blind in (
        "The Fish",
        "The House",
        "The Mark",
        "The Wheel",
        "The Serpent",
        "The Hook",
        "The Mouth",
        "Crimson Heart",
    ):
        return selected, None
    if h.hl > 2 and h.dl > 1 and h.gap < h.hl * selected[2] * 0.84:
        return selected, None
    candidates = sorted(actions, reverse=True)
    best = selected
    take = {best[3]: best}
    # Preserve width alternatives and whichever hand types actually activate a Joker.
    byclass = set()
    cutoff = best[2] * (0.28 if h.k["j_card_sharp"] or h.blind == "The Eye" else 0.54)
    for t in candidates:
        if t[2] < cutoff:
            continue
        sig = (t[4], len(t[3]))
        if sig not in byclass:
            byclass.add(sig)
            take[t[3]] = t
        if len(take) >= 6:
            break
    for t in candidates:
        if t[2] >= cutoff:
            take[t[3]] = t
        if len(take) >= 10:
            break
    if len(take) < 2:
        return best, None
    visible = set(seen) | set(zip(h.r, h.suit))
    pool = stock(h, visible)
    if len(pool) < 5 or len(pool) > 100:
        return best, None
    seed = int.from_bytes(
        blake2b(repr((h.r, h.suit, h.blind, h.hl, h.gap)).encode(), digest_size=8).digest(), "big"
    )
    # The same draw samples are used across plays to reduce variance.
    cache = {}

    def table(kind, width, face, twos):
        name = NAMES[kind]
        key = (
            kind
            if h.k["j_card_sharp"]
            or h.k["j_supernova"]
            or h.k["j_trousers"]
            or h.k["j_runner"]
            or h.blind == "The Eye"
            else 0,
            bool(h.k["j_ride_the_bus"] and face),
            bool(h.k["j_square"] and width == 4),
            twos if h.k["j_wee"] else 0,
        )
        if key in cache:
            return cache[key]
        prior = h.levels[name]
        levels = dict(h.levels)
        levels[name] = dict(
            prior, played=prior["played"] + 1, played_this_round=prior["played_this_round"] + 1
        )
        scene = dict(
            h.s,
            hands=levels,
            deck_left=max(0, h.remain - width),
            round=dict(h.round, hands_left=h.hl - 1, hands_played=h.round["hands_played"] + 1),
        )
        f = Hand(scene, h.jokers)

        def growth(j, v):
            if j == "j_green_joker":
                return v + 1
            if j == "j_ride_the_bus":
                return 0 if face else v + 1
            if j == "j_square":
                return v + 4 * (width == 4)
            if j == "j_runner":
                return v + 15 * (kind in (4, 8))
            if j == "j_trousers":
                return v + 2 * (kind in (2, 6, 10))
            if j == "j_wee":
                return v + 8 * twos
            if j == "j_ice_cream":
                return max(0, v - 5)
            return v

        f.j = [(obj, j, growth(j, v), q) for obj, j, v, q in f.j]
        cache[key] = prep(f, pool, after_play=True)
        return cache[key]

    scorebest = -1.0e12
    stat = None
    for t in take.values():
        _, util, now, ix, kind = t
        _, sc = h.classify(ix)
        face = any(h.face[i] and h.ok[i] for i in sc)
        twos = sum(h.r[i] == 2 for i in sc)
        gap = h.gap - now
        if gap <= 0:
            return t, None
        out = (D * 20)()
        cnt = lib.drawcalc(
            *table(kind, len(ix), face, twos),
            len(pool),
            1,
            (I * 1)(mask(ix)),
            18 if h.hl == 2 else 11,
            gap,
            gap / (h.hl - 1),
            now,
            out,
            seed,
        )
        if cnt != 1:
            continue
        exp = out[2]
        hit = out[3]
        scale = max(1, h.gap / h.hl)
        extension = (0.90 if h.hl == 2 else 0.66) * min(exp, scale * 2.3)
        progress = (now + extension) / scale
        gain = progress + (0.86 if h.hl == 2 and not h.dl else 0.24) * hit
        # Retain earlier priorities for growth, economy and avoiding resets.
        gain += 0.083 * (util - 6.5 * log(max(1, now)))
        if ix == selected[3]:
            gain += 0.04
        if gain > scorebest:
            best = t
            scorebest = gain
            stat = dict(
                original=selected[2],
                next_mean=round(exp, 2),
                clear=round(hit, 3),
                changed=best[3] != selected[3],
            )
    return best, stat
