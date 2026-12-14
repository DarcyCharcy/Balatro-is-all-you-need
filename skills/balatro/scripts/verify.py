#!/usr/bin/env python3
"""Compare the intended play to an independent reading of the current preview."""

from __future__ import annotations

import argparse
import json
import sys


def check(plan, raised, expected, preview, points=None, need=None):
    if not 1 <= len(plan) <= 5 or len(set(plan)) != len(plan):
        raise ValueError("give one to five distinct card IDs, including kickers")
    if any(not x.strip() or "?" in x for x in plan):
        raise ValueError("the plan must identify every card")
    if not expected.strip() or "?" in expected:
        raise ValueError("specify the intended hand type")
    if (points is None) != (need is None):
        raise ValueError("--points and --need must be supplied together")
    problems = []
    if len(raised) != len(set(raised)) or set(raised) != set(plan):
        problems.append("selection_changed")
    elif list(raised) != list(plan):
        problems.append("order_changed")
    if expected != preview:
        problems.append("preview_changed")
    if points is not None:
        if min(points, need) < 0:
            raise ValueError("points and need must be nonnegative")
        if points < need:
            problems.append("below_required_score")
    return {"matches": not problems, "problems": problems}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", nargs="+", required=True)
    parser.add_argument("--raised", nargs="*", required=True)
    parser.add_argument("--expected", required=True)
    parser.add_argument("--preview", required=True)
    parser.add_argument("--points", type=int)
    parser.add_argument("--need", type=int)
    try:
        result = check(**vars(parser.parse_args()))
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result))
    sys.exit(0 if result["matches"] else 3)


if __name__ == "__main__":
    main()
