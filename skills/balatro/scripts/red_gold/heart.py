"""Compare two consecutive plays on Crimson Heart, using the current debuff.

The next disabled Joker is unknown. A different visible Joker is disabled
in each scenario and all scores are averaged. Only the current play is
executed. The actual next hand is evaluated again when it arrives.
"""

from hashlib import blake2b
from math import log
from statistics import mean

from engine import flags, key, mod
from sampling import D, I, lib, mask, prep, stock
from scoring import NAMES, Hand, active


def rotations(js):
    disabled = [q for q in js if flags(q).get("debuff")]
    if len(disabled) != 1 or len(js) < 2 or any(flags(j).get("hidden") or key(j) == "HIDDEN" for j in js):
        return []
    if any(mod(j).get("perishable") == 0 for j in js):
        return []
    return [
        [dict(c, state=dict(flags(c), debuff=i == j)) for j, c in enumerate(js)]
        for i, q in enumerate(js)
        if active(q)
    ]


def next_table(h, row, k, face, width, twos, stock0, regular, w):
    hands = dict(h.levels)
    n = NAMES[k]
    level = hands[n]
    hands[n] = dict(level, played=level["played"] + 1, played_this_round=level["played_this_round"] + 1)
    scene = dict(
        h.s,
        jokers=dict(h.s["jokers"], cards=row),
        hands=hands,
        deck_left=max(0, h.remain - width),
        round=dict(h.round, hands_left=h.hl - 1, hands_played=h.round["hands_played"] + 1),
    )
    arranged = [row[i] for i in regular(scene, w)]
    f = Hand(scene, arranged)

    def add(j, v):
        if not h.k[j]:
            return v
        if j == "j_green_joker":
            return v + 1
        if j == "j_ride_the_bus":
            return 0 if face else v + 1
        if j == "j_square":
            return v + 4 * (width == 4)
        if j == "j_runner":
            return v + 15 * (k in (4, 8))
        if j == "j_trousers":
            return v + 2 * (k in (2, 6, 10))
        if j == "j_wee":
            return v + 8 * twos
        if j == "j_ice_cream":
            return max(0, v - 5)
        return v

    f.j = [(c, j, add(j, v), src) for c, j, v, src in f.j]
    return prep(f, stock0, after_play=True)


def compare(h, best, actions, seen, w, regular, redraw=None, repeat=0):
    if (
        h.blind != "Crimson Heart"
        or h.hl < 2
        or best[0]
        or h.n > 10
        or h.force
        or h.dark
        or h.minimum < 5
        or h.remain < 5
    ):
        return
    rows = rotations(h.jokers)
    if not rows:
        return
    if redraw and redraw[2].get("reason") != "sample":
        return
    pool = stock(h, set(seen) | set(zip(h.r, h.suit)))
    if not 5 <= len(pool) <= 100:
        return
    js = {key(c) for c in h.jokers}
    take = {best[3]: best}
    signatures = set()
    ranked = sorted(actions, reverse=True)
    for t in ranked:
        if t[2] < best[2] * 0.38:
            continue
        group = t[4], len(t[3])
        if group in signatures:
            continue
        signatures.add(group)
        take[t[3]] = t
        if len(take) >= 7:
            break
    for t in ranked:
        if t[2] >= best[2] * 0.72:
            take[t[3]] = t
        if len(take) >= 11:
            break
    if len(take) == 1 and not redraw:
        return
    seed = int.from_bytes(
        blake2b(repr((h.r, h.suit, h.gap, h.hl, h.dl, repeat)).encode(), digest_size=8).digest(), "big"
    )
    quota = max(1, h.gap / h.hl)
    estimates = {}
    tables = {}
    for ix, t in take.items():
        _, util, now, _, k = t
        _, sc = h.classify(ix)
        face = bool("j_ride_the_bus" in js and any(h.ok[i] and h.face[i] for i in sc))
        twos = sum(h.r[i] == 2 for i in sc) if "j_wee" in js else 0
        width = len(ix)
        tag = (
            k if js & {"j_supernova", "j_card_sharp", "j_trousers", "j_runner"} else 0,
            width if "j_blue_joker" in js else int(width == 4 and "j_square" in js),
            face,
            twos,
        )
        gap = h.gap - now
        if gap <= 0:
            return
        outcomes = []
        if tag not in tables:
            tables[tag] = [next_table(h, row, k, face, width, twos, pool, regular, w) for row in rows]
        for table in tables[tag]:
            out = (D * 20)()
            draws = (80 if h.hl == 2 else 34) if h.n < 9 else (38 if h.hl == 2 else 17)
            n = lib.drawcalc(
                *table, len(pool), 1, (I * 1)(mask(ix)), draws, gap, gap / (h.hl - 1), now, out, seed
            )
            if n != 1:
                return
            outcomes.append((out[2], out[3]))
        future = mean(z[0] for z in outcomes)
        finish = mean(z[1] for z in outcomes)
        gain = (now + (0.96 if h.hl == 2 else 0.74) * future) / quota
        gain += (1.84 if h.hl == 2 and not h.dl else 0.52 if h.hl == 2 else 0.10) * finish
        gain += 0.032 * (util - 6.5 * log(max(1, now))) + 0.048 * (ix == best[3])
        estimates[ix] = (gain, now, future, finish)
    ix = max(estimates, key=estimates.get)
    gain, now, future, finish = estimates[ix]
    if redraw:
        # Save a scarce discard when the current disabling effect is much
        # worse than the average next one and cycling already makes progress.
        improvement = redraw[2].get("expected", 0) - now
        if h.dl > 1 or future < 1.36 * max(1, now) or improvement > 0.21 * future or now < 0.19 * quota:
            return
        if h.hl == 2 and finish < 0.25:
            return
    elif ix == best[3]:
        return
    note = dict(
        scenarios=len(rows),
        original=best[2],
        expected_next=round(future, 2),
        chance_two=round(finish, 4),
        saved_discard=bool(redraw),
    )
    return "play", dict(cards=list(ix)), dict(h.final(ix), heart=note)
