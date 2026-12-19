"""Marginal scoring potential of a level on a shared, public synthetic deck.

No generated row is the live draw. This advises development and purchases;
it never overrides the scored legal plays available on the live hand.
"""

import ctypes as C
from collections import Counter
from functools import lru_cache
from math import log1p
from native import library
import random
from distribution import BASE
from engine import area, mod, key
from scoring import Hand, NAMES, active
from policy import reorder
from levels import INCREASE
from sampling import I, D, ip, dp, prep, cards_for

lib = C.CDLL(str(library()))
lib.study_levels.argtypes = [ip, dp, dp, ip, ip, ip, I, I, dp]
lib.study_levels.restype = I
STEP = (I * 24)(*(v for name in NAMES for v in INCREASE[name]))


@lru_cache(maxsize=384)
def draws(width, n, number, hold):
    gen = random.Random(711436 + width)
    rows = []
    marks = []
    for i in range(number):
        if hold and i % 3 == 0:
            seal = gen.choice(hold)
            pats = gen.sample(range(n - 1), width - 1)
            ids = [j + (j >= seal) for j in pats] + [seal]
            ids.sort(key=lambda j: -(j % 13))
            marks.append(1 << ids.index(seal))
        else:
            ids = gen.sample(range(n), width)
            ids.sort(key=lambda j: -(j % 13))
            marks.append(0)
        rows.extend(ids)
    return (I * len(rows))(*rows), (I * len(marks))(*marks)


def study(s, w, number=128):
    js = area(s, "jokers")
    if any(key(j) == "HIDDEN" for j in js) or set(NAMES) - set(s["hands"]):
        return None
    row = [js[i] for i in reorder(s, w)]
    keys = Counter(key(j) for j in row if active(j))
    # Four Fingers changes hand classification inside the game's score table.
    # The fast estimator does not model its four-card straight flush.
    if keys["j_four_fingers"]:
        return None
    bank = s.get("composition") or BASE
    if not 14 <= len(bank) <= 100:
        return None
    vouchers = s.get("used_vouchers") or {}
    width = max(
        4,
        min(
            10,
            8
            + int("v_paint_brush" in vouchers)
            + int("v_palette" in vouchers)
            - 2 * keys["j_stuntman"]
            + keys["j_juggler"]
            + 2 * keys["j_troubadour"]
            - keys["j_merry_andy"]
            + min(2, 2 * keys["j_turtle_bean"]),
        ),
    )
    left = max(
        1,
        4
        + int("v_grabber" in vouchers)
        + int("v_nacho_tong" in vouchers)
        + 3 * keys["j_burglar"]
        - keys["j_troubadour"],
    )
    disc = 3 + int("v_wasteful" in vouchers) + int("v_recyclomancy" in vouchers)
    d = 0 if keys["j_burglar"] or keys["j_mystic_summit"] else (min(3, disc) if keys["j_banner"] else 1)
    scene = dict(
        s,
        hand={"cards": bank[:width]},
        jokers=dict(s["jokers"], cards=row),
        deck_left=33,
        blinds=dict(small=dict(name="Small Blind", status="CURRENT", score=5000)),
        round=dict(
            hands_left=max(1, left - 1), hands_played=1, discards_left=d, discards_used=disc - d, chips=0
        ),
        hands={k: dict(v, played_this_round=0) for k, v in s["hands"].items()},
    )
    h = Hand(scene)
    cfg, _, late = prep(h)
    poolhand = Hand(dict(scene, hand={"cards": bank}), row)
    cfg[10] = int(cfg[10] or "STEEL" in poolhand.ability)
    feats = cards_for(poolhand)
    hold = tuple(i for i, c in enumerate(bank) if mod(c).get("seal") == "BLUE")
    table, reserve = draws(width, len(bank), number, hold)
    values = (D * (number * 36))()
    code = lib.study_levels(
        cfg, (D * len(feats))(*feats), late, table, reserve, STEP, len(bank), number, values
    )
    if code != number:
        raise RuntimeError("invalid level scenario")
    return values, number, left, len(hold)


def features(s, w, number=128):
    got = study(s, w, number)
    if got is None:
        return {}
    values, num, left, nblue = got
    # A median-limited ceiling prevents rare glass or retrigger hands from
    # determining the entire development plan. The base floor remains visible.
    daily = [max(values[i : i + 12]) for i in range(0, 36 * num, 36)]
    central = max(1.0, sorted(daily)[num // 2])
    table = [[0.0] * 6 for _ in NAMES]
    for i in range(num):
        base = daily[i]
        inv = 1.0 / max(base, 0.35 * central)
        for k, z in enumerate(table):
            at = 36 * i + k
            if values[at + 24] <= 0:
                continue
            z[0] += 1
            z[1] += int(values[at] >= base)
            z[2] += int(values[at + 12] >= base)
            z[3] += int(values[at + 24] >= base)
            z[4] += log1p(min(3.0, max(0.0, (values[at + 12] - base) * inv)))
            z[5] += log1p(min(7.0, max(0.0, (values[at + 24] - base) * inv))) / 3
    return {name: tuple(round(v / num, 6) for v in z) for name, z in zip(NAMES, table) if z[0]}


def played_boards(s, w, hands):
    """Only for retrospective learning. Hold prior public shop inventory fixed.
    No hidden/debuffed boss hands, new purchases or predicted future cards.
    Return incremental scores for identical fully visible ordinary blind hands.
    """
    if not hands:
        return None
    js = area(s, "jokers")
    if any(key(j) == "HIDDEN" for j in js) or set(NAMES) - set(s["hands"]):
        return None
    row = [js[i] for i in reorder(s, w)]
    keys = Counter(key(j) for j in row if active(j))
    if keys["j_four_fingers"]:
        return None
    boards = []
    for q in hands:
        if q["blind"] not in ("Small Blind", "Big Blind") or any(q.get("blinded", [])):
            continue
        if len(q["hand"]) != len(q["mods"]) or not 4 <= len(q["hand"]) <= 11:
            continue
        cards = []
        for name, m in zip(q["hand"], q["mods"]):
            if not name or len(name) != 3 or name[0] not in "HSCD" or name[2] not in "A23456789TJQK":
                break
            cards.append(dict(key=name, value={"rank": name[2], "suit": name[0]}, modifier=m))
        if len(cards) == len(q["hand"]):
            boards.append(cards)
    if not boards:
        return None
    size = Counter(map(len, boards)).most_common(1)[0][0]
    boards = [q for q in boards if len(q) == size][: 100 // size]
    num = len(boards)
    bank = sum(boards, [])
    left = max(
        1,
        4
        + int("v_grabber" in (s.get("used_vouchers") or {}))
        + 3 * keys["j_burglar"]
        - keys["j_troubadour"],
    )
    d = 0 if keys["j_burglar"] or keys["j_mystic_summit"] else (3 if keys["j_banner"] else 1)
    scene = dict(
        s,
        hand={"cards": boards[0]},
        jokers=dict(s["jokers"], cards=row),
        deck_left=33,
        blinds=dict(small=dict(name="Small Blind", status="CURRENT", score=5000)),
        round=dict(
            hands_left=max(1, left - 1), hands_played=1, discards_left=d, discards_used=3 - d, chips=0
        ),
        hands={k: dict(v, played_this_round=0) for k, v in s["hands"].items()},
    )
    cfg, _, late = prep(Hand(scene))
    allcards = Hand(dict(scene, hand={"cards": bank}), row)
    cfg[10] = int(cfg[10] or "STEEL" in allcards.ability)
    feats = cards_for(allcards)
    table = (I * len(bank))(*range(len(bank)))
    reserve = (I * num)()
    values = (D * (num * 36))()
    code = lib.study_levels(
        cfg, (D * len(feats))(*feats), late, table, reserve, STEP, len(bank), num, values
    )
    if code != num:
        raise RuntimeError("invalid history")
    return values, num


def label(s, w, hands):
    v = played_boards(s, w, hands)
    if not v:
        return
    scores, n = v
    gains = [0.0] * 12
    for i in range(n):
        base = max(1.0, max(scores[i * 36 : i * 36 + 12]))
        for k in range(12):
            for advance, weight in ((12, 0.60), (24, 0.40 / 3)):
                after = max(base, scores[i * 36 + k + advance])
                gains[k] += weight * min(2.0, log1p((after - base) / base)) / n
    if sum(gains) <= 0:
        return
    return n, {name: round(float(value), 7) for name, value in zip(NAMES, gains) if value > 1e-7}
