#!/usr/bin/env python3
"""Evaluate a visible Balatro score as three ordered groups of triggers."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

PHASES = ("played", "held", "jokers")
EFFECT = re.compile(r"([cmx])([0-9]{1,12}(?:\.[0-9]{1,10})?)\Z")


def integer(value, name, low=0, high=10**30):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer between {low} and {high}")
    return value


def flag(item, key):
    value = item.get(key, False)
    if type(value) is not bool:
        raise ValueError(f"{key} must be true or false")
    return value


def check_keys(item, allowed, label):
    if not isinstance(item, dict):
        raise ValueError(f"{label} must be an object")
    bad = set(item).difference(allowed)
    if bad:
        raise ValueError(f"unknown {label} fields: {sorted(bad)}")


def effects(text: str) -> tuple[int, Fraction, Fraction]:
    """Compile cN, mN, xN into a chip increment and an affine Mult function."""
    if not isinstance(text, str) or len(text) > 512:
        raise ValueError("effects must be a short space-separated string")
    chips, factor, add = 0, Fraction(1), Fraction(0)
    for token in text.split():
        match = EFFECT.fullmatch(token)
        if not match:
            raise ValueError(f"invalid effect {token!r}, use c30 m4 x1.5")
        op, raw = match.groups()
        n = Fraction(raw)
        if op == "c":
            if n.denominator != 1:
                raise ValueError("chip increments must be integers")
            chips += int(n)
        elif op == "m":
            add += n
        else:
            if n < 1:
                raise ValueError("use x factors >= 1, omit inactive multipliers")
            factor *= n
            add *= n
    return chips, factor, add


@dataclass(frozen=True)
class Trigger:
    label: str
    chips: int
    factor: Fraction
    add: Fraction
    passes: int = 1
    red: bool = False
    glass: bool = False

    def apply(self, chips, mult):
        for _ in range(self.passes):
            chips += self.chips
            mult = mult * self.factor + self.add
        return chips, mult

    def priority(self):
        # A before B iff add_A*(factor_B-1) >= add_B*(factor_A-1).
        # Identical repeats preserve that ratio. A stable sort breaks ties.
        if self.factor == 1:
            return 0, 0, self.glass, self.red
        return 1, -self.add / (self.factor - 1), self.glass, self.red


def parse_trigger(obj, group):
    keys = {"id", "effects", "debuffed"}
    if group != "jokers":
        keys |= {"red", "extra"}
    if group == "played":
        keys.add("glass")
    if group == "held":
        keys.add("steel")
    check_keys(obj, keys, group)
    label = obj.get("id")
    if not isinstance(label, str) or not label.strip() or len(label) > 80:
        raise ValueError("each trigger needs a short id")
    red, glass, steel = (flag(obj, k) for k in ("red", "glass", "steel"))
    repeats = 1 + int(red) + integer(obj.get("extra", 0), "extra", 0, 50)
    prefix = "x2 " if glass else "x1.5 " if steel else ""
    tail = obj.get("effects", "")
    if not isinstance(tail, str):
        raise ValueError("effects must be a string")
    compiled = effects(prefix + tail)
    if flag(obj, "debuffed"):
        return Trigger(label, 0, Fraction(1), Fraction(0), 0)
    chips, factor, add = compiled
    return Trigger(label, chips, factor, add, repeats, red, glass)


def number(value):
    """Preserve exact non-integers in JSON, including long retrigger chains."""
    if not isinstance(value, Fraction) or value.denominator == 1:
        return int(value)
    whole, rem = divmod(value.numerator, value.denominator)
    digits: list[str] = []
    while rem and len(digits) < 24:
        digit, rem = divmod(10 * rem, value.denominator)
        digits.append(str(digit))
    return str(value) if rem else f"{whole}." + "".join(digits)


def final_score(chips, mult, plasma):
    if plasma:
        return ((chips + mult) // 2) ** 2
    return int(chips * mult)


def evaluate(chips, mult, groups, plasma=False, need=None, trace=False):
    order: dict[str, list[str]] = {}
    steps = []
    for phase in PHASES:
        order[phase] = []
        for item in groups[phase]:
            order[phase].append(item.label)
            chips, mult = item.apply(chips, mult)
            if trace:
                steps.append(
                    dict(
                        phase=phase,
                        id=item.label,
                        passes=item.passes,
                        chips=chips,
                        mult=number(mult),
                    )
                )
    result = dict(
        order=order, chips=chips, mult=number(mult), score=final_score(chips, mult, plasma)
    )
    if plasma:
        result["balanced"] = (chips + mult) // 2
    if need is not None:
        result.update(clears=result["score"] >= need, margin=result["score"] - need)
    if trace:
        result["trace"] = steps
    return result


def solve(state, optimize=(), trace=False):
    check_keys(
        state, set(PHASES) | {"chips", "mult", "target", "current", "plasma", "fixed"}, "state"
    )
    chips = integer(state.get("chips"), "chips")
    mult = integer(state.get("mult"), "mult", 1)
    plasma = flag(state, "plasma")
    need = None
    if "target" in state:
        need = max(
            0, integer(state["target"], "target", 1) - integer(state.get("current", 0), "current")
        )
    elif "current" in state:
        raise ValueError("current requires target")
    fixed = state.get("fixed", [])
    for modes in (fixed, optimize):
        if not isinstance(modes, (list, tuple)) or any(p not in PHASES for p in modes):
            raise ValueError("phases must be chosen from played, held, jokers")
    if set(fixed).intersection(optimize):
        raise ValueError(
            "cannot optimize a fixed phase, recompute position-dependent effects manually"
        )
    groups = {}
    for group in PHASES:
        items = state.get(group, [])
        if not isinstance(items, list) or len(items) > (5 if group == "played" else 32):
            raise ValueError(f"invalid size for {group}")
        parsed = [parse_trigger(item, group) for item in items]
        if len({t.label for t in parsed}) != len(parsed):
            raise ValueError(f"duplicate id in {group}")
        groups[group] = parsed
    shown = evaluate(chips, mult, groups, plasma, need, trace)
    result = {"as_shown": shown, "need": need}
    if optimize:
        rearranged = {
            p: sorted(seq, key=Trigger.priority) if p in optimize else seq
            for p, seq in groups.items()
        }
        candidate = evaluate(chips, mult, rearranged, plasma, need, trace)
        result.update(candidate=candidate, gain=candidate["score"] - shown["score"])
    return result


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "file", nargs="?", default="-", help="state JSON path, '-' for stdin, or 'demo'"
    )
    parser.add_argument(
        "--optimize", default="", help="comma-separated independent phases: played,held,jokers"
    )
    parser.add_argument("--trace", action="store_true", help="show running totals after each item")
    a = parser.parse_args()
    try:
        path = (
            Path(__file__).resolve().parents[1] / "references" / "glass.json"
            if a.file == "demo"
            else Path(a.file)
        )
        raw = sys.stdin.read() if a.file == "-" else path.read_text(encoding="utf-8")
        state = json.loads(raw, object_pairs_hook=unique_keys)
        result = solve(state, a.optimize.split(",") if a.optimize else [], a.trace)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
