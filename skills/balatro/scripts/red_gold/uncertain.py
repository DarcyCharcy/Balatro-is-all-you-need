"""Choose one fixed play before ambiguous cards turn over.
Use visible discard history, without asking the game to reveal a card.
"""

import ctypes as C
import hashlib

from engine import popcount
from sampling import D, I, dp, indices, ip, lib, mask, options, prep, stock
from scoring import FACES, rank

lib.uncertain_hand.argtypes = [ip, dp, dp, I, I, I, D, C.c_uint64, dp]
lib.uncertain_hand.restype = I


def fallback(h, seen, rounds=1024):
    if h.n > 11 or not h.dark or h.minimum != 5 or h.gap <= 0:
        return
    pool = stock(h, set(seen) | set(zip(h.r, h.suit)))
    if h.blind == "The Mark" and not h.k["j_pareidolia"]:
        pool = [c for c in pool if rank(c) in FACES]
    if not (len(h.dark) <= len(pool) <= 100):
        return
    cfg, data, late = prep(h, pool, after_play=True)
    cfg[1] = mask(h.force)
    hidden = mask(h.dark)
    out = (D * (3 << h.n))()
    reference = repr((h.r, h.suit, h.blind, h.gap, h.hl, h.dl)).encode()
    seed = int.from_bytes(hashlib.blake2b(reference, digest_size=8).digest(), "big")
    count = lib.uncertain_hand(cfg, data, late, len(pool), hidden, rounds, h.gap, seed, out)
    if count <= 0:
        return

    # Compare one plan across all hypothetical card draws rather than averaging
    # different best plays that could not be selected before the reveal.
    protect = mask(i for i in h.all if h.seal[i] == "BLUE" or h.ability[i] in ("GOLD", "STEEL"))

    def utility(m):
        hits, cap, score = out[3 * m : 3 * m + 3]
        if h.hl <= 1:
            return (hits, cap, score, -popcount(m))
        # On non-terminal plays seek points and free the unknown positions.
        # A play on the Fish also turns replacements over, reducing that bonus.
        release = (
            0.019 * popcount((m & hidden)) if h.blind != "The Fish" else -0.024 * popcount((m & ~hidden))
        )
        incentive = release - 0.13 * popcount((m & protect))
        gain = cap + 0.26 * h.gap * hits + incentive * count * h.gap / h.hl
        return (gain, hits, score, -popcount(m))

    feasible = [m for m in options(h.n, cfg[1]) if h.blind != "The Psychic" or popcount(m) == 5]
    if not feasible:
        return
    best = max(feasible, key=utility)
    if not best & hidden:
        return
    ix = indices(best)
    hits, _, score = out[3 * best : 3 * best + 3]
    return (
        "play",
        dict(cards=ix),
        dict(
            kind="unrevealed",
            score=round(score / count),
            order=ix,
            uncertain=True,
            special=any(any(h.special[i]) for i in ix),
            reason="public odds",
            clear=round(hits / count, 4),
            draws=count,
        ),
    )
