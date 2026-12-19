"""Public inference on Amber Acorn from the *completed* play and visible total.

An order change here is a blind bet. The only candidates are permutations of
the Joker row the player last saw in the shop. No card ID, face-down modifier,
animation sequence, debug event or hidden game object is used as evidence.
"""

from itertools import permutations
from math import exp, factorial, log

from engine import area, current, flags, key, mod
from scoring import Hand, active


def covered(s):
    row = area(s, "jokers")
    return (
        s.get("state") == "SELECTING_HAND"
        and current(s).get("name") == "Amber Acorn"
        and not s.get("lab_disabled")
        and 2 <= len(row) <= 6
        and all(flags(c).get("hidden") and key(c) == "HIDDEN" for c in row)
    )


def plan(s, known, played, total, forecast):
    if not known or not covered(s) or len(known) != len(area(s, "jokers")):
        return
    if not all(active(c) for c in known) or s["round"]["hands_left"] <= 1:
        return
    if total <= 0 or total >= 0.82 * forecast:
        return
    if any(key(c) in ("j_bloodstone", "j_misprint", "j_obelisk", "j_loyalty_card") for c in known):
        return
    if any(flags(c).get("hidden") for c in area(s, "hand")):
        return
    n = len(known)
    ix = tuple(sorted(played))
    base = tuple(range(n))
    # Evaluate the *same* revealed play against every possible position of
    # the remembered abilities. Rank a few symmetric transformations by the
    # relative improvement across layouts compatible with the observed loss.
    scores = {}
    for p in permutations(base):
        js = [known[j] for j in p]
        hand = Hand(s, js)
        kind, scoring = hand.classify(ix)
        scores[p] = hand.best(ix, kind, scoring)[2]
    if max(scores.values()) <= 1.18 * total:
        return
    err = {p: abs(log(max(1, v) / total)) for p, v in scores.items()}
    if min(err.values()) > 0.26:
        return
    scale = 0.15 if any(mod(area(s, "hand")[i]).get("enhancement") == "LUCKY" for i in ix) else 0.075
    support = [
        (p, exp(-0.5 * (z / scale) ** 2)) for p, z in err.items() if z <= min(err.values()) + 2.5 * scale
    ]
    mass = sum(w for _, w in support)
    if not mass:
        return
    actions = [base, base[::-1]]
    actions.extend(base[i:] + base[:i] for i in range(1, n))
    actions.extend(p[::-1] for p in actions[2:])

    def utility(order):
        return sum(w * scores[tuple(p[j] for j in order)] for p, w in support) / mass

    best = max(actions, key=utility)
    old = utility(base)
    alternative = utility(best)
    if best != base and alternative > max(old * 1.17, total * 1.09):
        return dict(
            order=list(best),
            support=len(support),
            compared=factorial(n),
            current_estimate=round(old),
            alternative_estimate=round(alternative),
        )
