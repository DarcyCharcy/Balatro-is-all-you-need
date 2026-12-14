#!/usr/bin/env python3
"""Rank playable subsets of a transcribed hand. All positions are one-based."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations, permutations
from typing import Any

from score import Trigger, effects, final_score, integer, parse_trigger

# chips, Mult, chips per level, Mult per level
BASE = {
    "high": (5, 1, 10, 1),
    "pair": (10, 2, 15, 1),
    "two_pair": (20, 2, 20, 1),
    "three": (30, 3, 20, 2),
    "straight": (30, 4, 30, 3),
    "flush": (35, 4, 15, 2),
    "full_house": (40, 4, 25, 2),
    "four": (60, 7, 30, 3),
    "straight_flush": (100, 8, 40, 4),
    "five": (120, 12, 35, 3),
    "flush_house": (140, 14, 40, 4),
    "flush_five": (160, 16, 50, 3),
}
RANKS = "23456789TJQKA"
SUITS = "SHDC"
GLYPHS = str.maketrans("♠♥♦♣", SUITS)


@dataclass(frozen=True)
class Card:
    position: int
    rank: str
    suit: str
    tags: str

    @property
    def wild(self):
        return "w" in self.tags and "d" not in self.tags

    def suit_matches(self, suit, smeared):
        if not self.rank:
            return False
        if self.wild or self.suit == suit:
            return True
        return smeared and (self.suit in "SC") == (suit in "SC")

    @property
    def face(self):
        return self.rank in ("J", "Q", "K")

    def trigger(self, held, rules, smeared, first=False, first_face=False):
        tags = self.tags
        item: dict[str, Any] = {
            "id": str(self.position),
            "red": "r" in tags,
            "debuffed": "d" in tags,
        }
        sequence = []
        if held:
            item["steel"] = "s" in tags
        else:
            chips = (
                50
                if not self.rank
                else 11
                if self.rank == "A"
                else min(10, RANKS.index(self.rank) + 2)
            )
            sequence.append(f"c{chips}")
            item["glass"] = "g" in tags
            for tag, op in (("b", "c30"), ("m", "m4"), ("f", "c50"), ("h", "m10"), ("p", "x1.5")):
                if tag in tags:
                    sequence.append(op)
        for selector, action in rules:
            if (
                selector == "all"
                or (selector == "face" and self.face)
                or (selector == "first" and first)
                or (selector == "first-face" and first_face)
                or (selector.startswith("rank:") and self.rank == selector[5:])
                or (selector.startswith("suit:") and self.suit_matches(selector[5:], smeared))
            ):
                if action == "again":
                    item["extra"] = item.get("extra", 0) + 1
                else:
                    sequence.append(action)
        item["effects"] = " ".join(sequence)
        return parse_trigger(item, "held" if held else "played")


def card(token, pos):
    raw, separator, mods = token.partition(":")
    if separator and not mods:
        raise ValueError("missing modifier after colon")
    raw = raw.upper().translate(GLYPHS).replace("10", "T")
    mods = mods.lower()
    if raw != "X" and not re.fullmatch(r"[2-9TJQKA][SHDC]", raw):
        raise ValueError(f"bad card {token!r}, use AS, 10H, QC:g, 3D:r or X")
    if not re.fullmatch(r"[gbmwslarfhpd]*", mods) or len(mods) != len(set(mods)):
        raise ValueError(f"bad or repeated modifiers in {token!r}")
    if sum(t in mods for t in "gbmwsla") + (raw == "X") > 1 or sum(t in mods for t in "fhp") > 1:
        raise ValueError(f"incompatible enhancements or editions in {token!r}")
    return Card(pos, "" if raw == "X" else raw[0], "" if raw == "X" else raw[1], mods)


def classify(cards, smeared=False):
    ranked = [c for c in cards if c.rank]
    counts = Counter(c.rank for c in ranked)
    pattern = sorted(counts.values(), reverse=True)
    values = sorted(RANKS.index(rank) for rank in counts)
    straight = len(values) == 5 and (values[-1] - values[0] == 4 or values == [0, 1, 2, 3, 12])
    flush = len(ranked) == 5 and any(
        all(c.suit_matches(suit, smeared) for c in ranked) for suit in SUITS
    )
    if pattern == [5]:
        name = "flush_five" if flush else "five"
    elif pattern == [3, 2]:
        name = "flush_house" if flush else "full_house"
    elif straight and flush:
        name = "straight_flush"
    elif pattern and pattern[0] == 4:
        name = "four"
    elif flush:
        name = "flush"
    elif straight:
        name = "straight"
    elif pattern and pattern[0] == 3:
        name = "three"
    elif pattern.count(2) == 2:
        name = "two_pair"
    elif 2 in pattern:
        name = "pair"
    else:
        name = "high"
    if name in ("four", "three", "two_pair", "pair"):
        scoring = {c.position for c in ranked if counts[c.rank] > 1}
    elif name == "high":
        scoring = {max(ranked, key=lambda c: RANKS.index(c.rank)).position} if ranked else set()
    else:
        scoring = {c.position for c in ranked}
    scoring.update(c.position for c in cards if not c.rank)
    return name, scoring


def rule(spec):
    selector, sep, action = spec.partition("=")
    if (
        not sep
        or not action.strip()
        or not re.fullmatch(r"(all|face|first|first-face|rank:[2-9TJQKA]|suit:[SHDC])", selector)
    ):
        raise ValueError("use a rule such as face=m5, rank:K=x1.5, suit:H=m3 or all=again")
    if action != "again":
        effects(action)
    return selector, action


def level_map(items):
    levels = {}
    for item in items:
        hand, sep, n = item.partition("=")
        if not sep or hand not in BASE or hand in levels:
            raise ValueError("use one hand=level per type, e.g. --level flush=3")
        levels[hand] = integer(int(n), "level", 1, 10000)
    return levels


def hand_base(name, levels, flint):
    c, m, dc, dm = BASE[name]
    extra = levels.get(name, 1) - 1
    c, m = c + extra * dc, m + extra * dm
    return ((c + 1) // 2, (m + 1) // 2) if flint else (c, m)


def points(base, played, held, jokers, plasma):
    chips, mult = base[0], Fraction(base[1])
    for seq in (played, held, jokers):
        for trigger in seq:
            chips, mult = trigger.apply(chips, mult)
    return final_score(chips, mult, plasma)


def rank_hands(
    tokens,
    levels=None,
    jokers=(),
    on_score=(),
    on_hold=(),
    *,
    only=None,
    exclude=(),
    size=None,
    require=(),
    plasma=False,
    flint=False,
    smeared=False,
    splash=False,
    optimize=False,
    need=None,
    top=5,
):
    integer(len(tokens), "hand size", 1, 16)
    integer(top, "top", 1, 100)
    if size is not None:
        integer(size, "size", 1, 5)
    if need is not None:
        integer(need, "need", 0)
    for index in require:
        integer(index, "required card", 1, len(tokens))
    if len(require) != len(set(require)) or len(require) > 5:
        raise ValueError("require one to five distinct positions")
    if only and only not in BASE or any(k not in BASE for k in exclude):
        raise ValueError("unknown hand type")
    cards = [card(token, i) for i, token in enumerate(tokens, 1)]
    score_rules, hold_rules = list(map(rule, on_score)), list(map(rule, on_hold))
    if any(key in ("first", "first-face") for key, _ in hold_rules):
        raise ValueError("first and first-face apply only to scoring cards")
    positional = any(key in ("first", "first-face") for key, _ in score_rules)
    if positional and any("d" in c.tags for c in cards):
        raise ValueError("verify debuffed first-card effects manually with score.py")
    played = {c.position: c.trigger(False, score_rules, smeared) for c in cards}
    variants = {}
    if positional:
        for c in cards:
            for first, first_face in ((True, True), (False, True), (True, False)):
                variants[c.position, first, first_face] = c.trigger(
                    False, score_rules, smeared, first, first_face
                )

    def resolve(order):
        if not positional:
            return [played[i] for i in order]
        first = order[0]
        face = next((i for i in order if cards[i - 1].face), None)
        return [variants.get((i, i == first, i == face), played[i]) for i in order]

    held = {c.position: c.trigger(True, hold_rules, smeared) for c in cards}
    late = [Trigger(str(i), *effects(s)) for i, s in enumerate(jokers, 1)]
    if len(late) > 32 or any(not j.strip() for j in jokers):
        raise ValueError("use up to 32 non-empty independent Joker effects")
    results = {}
    for k in [size] if size else range(1, min(5, len(cards)) + 1):
        for combo in combinations(cards, k):
            chosen = tuple(c.position for c in combo)
            if not set(require).issubset(chosen):
                continue
            kind, scoring = classify(combo, smeared)
            if (only and kind != only) or kind in exclude:
                continue
            if splash:
                scoring = set(chosen)
            base = hand_base(kind, levels or {}, flint)
            scoring_order = tuple(i for i in chosen if i in scoring)
            line = resolve(scoring_order)
            remaining = [
                t
                for i, t in held.items()
                if i not in chosen and (t.factor != 1 or t.add or t.chips)
            ]
            now = points(base, line, remaining, late, plasma)
            row = {
                "hand": kind,
                "select": list(chosen),
                "scoring": sorted(scoring),
                "as_shown": now,
            }
            value = now
            if optimize:
                preferred = tuple(sorted(scoring_order, key=lambda i: played[i].priority()))
                order = preferred
                value = points(base, resolve(order), remaining, late, plasma)
                if positional:
                    # The first card and first face can change on every move.
                    # At most five scoring cards means at most 120 orders.
                    for alternative in permutations(preferred):
                        total = points(base, resolve(alternative), remaining, late, plasma)
                        if total > value:
                            value, order = total, alternative
                # Leave unscored cards in place. Moving them cannot improve this model.
                moves = iter(order)
                row.update(
                    candidate=value,
                    play_order=[next(moves) if i in scoring else i for i in chosen],
                )
            if need is not None:
                row["clears_as_shown"] = now >= need
                if optimize:
                    row["clears_if_reordered"] = value >= need
            # Collapse equivalent off-hand kickers unless constrained by --size or --require.
            key = (kind, tuple(sorted(scoring)), value, now)
            if key not in results:
                results[key] = row
    return sorted(
        results.values(),
        key=lambda r: (
            -r.get("candidate", r["as_shown"]),
            -r["as_shown"],
            len(r["select"]),
            r["select"],
        ),
    )[:top]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cards", nargs="+", help="left to right, e.g. QS:g JS TS:r 9S 8S KH:s 4D AC")
    p.add_argument("--level", dest="levels", action="append", default=[], help="e.g. flush=3")
    p.add_argument(
        "--joker",
        dest="jokers",
        action="append",
        default=[],
        help="unconditional effect, e.g. m10 or x2",
    )
    p.add_argument("--on-score", action="append", default=[], help="ordered reaction, e.g. face=m5")
    p.add_argument(
        "--on-hold", action="append", default=[], help="ordered reaction, e.g. rank:K=x1.5"
    )
    p.add_argument("--only", choices=BASE)
    p.add_argument("--exclude", choices=BASE, action="append", default=[])
    p.add_argument("--size", type=int, help="require exactly N cards, e.g. 5 for The Psychic")
    p.add_argument(
        "--require", action="append", type=int, default=[], help="mandatory 1-based position"
    )
    p.add_argument("--need", type=int, help="points still needed")
    p.add_argument("--top", type=int, default=5)
    for option in ("flint", "plasma", "smeared", "splash", "optimize"):
        p.add_argument("--" + option, action="store_true")
    args = vars(p.parse_args())
    try:
        args["levels"] = level_map(args["levels"])
        tokens = args.pop("cards")
        rows = rank_hands(tokens, **args)
    except ValueError as exc:
        p.error(str(exc))
    print(json.dumps(rows, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
