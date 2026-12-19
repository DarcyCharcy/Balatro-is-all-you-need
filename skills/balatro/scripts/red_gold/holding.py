"""Exact ordering of visible *unplayed* cards for held-in-hand effects.

Every card applies a positive affine transform to the incoming multiplier.
The slope for a fixed subset is independent of its order. Thus retaining
the largest accumulated additive term per subset gives an optimal order.
Raised Fist triggers on the rightmost occurrence of the lowest rank.
"""

from functools import lru_cache


def operation(h, i, lowest):
    power = 1.0
    add = 0.0
    if not h.ok[i]:
        return power, add
    k = h.k
    for _ in range(1 + (h.seal[i] == "RED") + k["j_mime"]):
        if h.ability[i] == "STEEL":
            power *= 1.5
            add *= 1.5
        if lowest:
            add += 2 * h.v[i] * k["j_raised_fist"]
        if h.r[i] == 12:
            add += 13 * k["j_shoot_the_moon"]
        if h.r[i] == 13 and k["j_baron"]:
            factor = 1.5 ** k["j_baron"]
            power *= factor
            add *= factor
    return power, add


def order(h, held):
    k = h.k
    if (
        len(held) < 2
        or h.dark
        or h.blind in ("The Hook", "Amber Acorn")
        or not (k["j_raised_fist"] or k["j_shoot_the_moon"])
    ):
        return held
    low = min((h.r[i] for i in held if h.r[i]), default=-1) if k["j_raised_fist"] else -1
    use = [
        i
        for i in held
        if (
            h.r[i] == low
            or h.ok[i]
            and (
                h.ability[i] == "STEEL"
                or h.r[i] == 13
                and k["j_baron"]
                or h.r[i] == 12
                and k["j_shoot_the_moon"]
            )
        )
    ]
    if len(use) < 2 or len(use) > 10:
        return held
    lows = sum(1 << i for i in use if h.r[i] == low)
    if not lows & (lows - 1) and not any(
        h.ability[i] == "STEEL" or h.r[i] == 13 and k["j_baron"] for i in use
    ):
        return held
    ops = {i: [operation(h, i, False), operation(h, i, True)] for i in use}

    @lru_cache(None)
    def solve(mask):
        if not mask:
            return 0.0, ()
        high = -1.0
        winner = ()
        for i in reversed(use):
            b = 1 << i
            if not mask & b:
                continue
            previous, seq = solve(mask ^ b)
            fist = int(bool(b & lows) and (mask & lows) == lows)
            x, amount = ops[i][fist]
            total = previous * x + amount
            if total > high + 1e-8:
                high = total
                winner = seq + (i,)
        return high, winner

    best, seq = solve(sum(1 << i for i in use))
    solve.cache_clear()
    if tuple(use) == seq:
        return held
    original = 0.0
    last = max((i for i in use if lows >> i & 1), default=-1)
    for i in use:
        x, v = ops[i][int(i == last)]
        original = original * x + v
    if best <= original + 1e-8:
        return held
    iterator = iter(seq)
    return tuple(next(iterator) if i in ops else i for i in held)


def keep(h, i):
    return h.ok[i] and (
        h.ability[i] in ("GLASS", "STEEL")
        or (h.seal[i] == "BLUE" or h.ability[i] == "GOLD")
        and h.s["ante_num"] < 8
        or h.seal[i] == "RED"
        and (h.v[i] >= 9 or bool(h.ed[i]) or bool(h.ability[i]))
        or h.k["j_baron"]
        and h.r[i] == 13
        or h.k["j_shoot_the_moon"]
        and h.r[i] == 12
        or h.face[i]
        and h.k["j_photograph"]
        and h.k["j_hanging_chad"]
    )


def recover(h, ix, info):
    """Omit a valuable kicker only when the same scoring cards stay legal."""
    if (
        h.hl < 2
        or h.force
        or h.dark
        or info["score"] >= h.gap
        or h.blind in ("The Psychic", "The Hook", "The Fish", "The Mouth")
        or h.k["j_square"]
        and len(ix) == 4
    ):
        return
    sc = set(info["scoring"])
    if len(ix) <= len(sc):
        return
    removed = [i for i in ix if i not in sc and keep(h, i)]
    if not removed:
        return
    smaller = tuple(i for i in ix if i not in removed)
    if not smaller:
        return
    after = h.final(smaller)
    if after["kind"] != info["kind"] or set(after["scoring"]) != sc:
        return
    if after["score"] < info["score"]:
        return
    if (
        h.hl == 2
        and after["score"] == info["score"]
        and not any(
            h.ability[i] == "GLASS" or h.k["j_hanging_chad"] and h.k["j_photograph"] and h.face[i]
            for i in removed
        )
    ):
        return
    return smaller, dict(after, retained=removed)
