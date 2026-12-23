"""R37: explicit reward allocation, based on genuine terminal data.
Win, progress and actual survival dominate. Cash is capped and survival gated.
"""

LABELS = ["win", "next", "four", "six", "seven", "eight", "progress", "liquidity", "utility"]
WEIGHT = dict(
    win=0.54, seven=0.12, eight=0.08, progress=0.11, four=0.07, next=0.04, six=0.025, liquidity=0.015
)
assert abs(sum(WEIGHT.values()) - 1) < 1e-8


def labels(r, start):
    won = int(r["won"])
    hit = int(r["peak"])
    passed = int(r["passed"])
    assert won in (0, 1) and (not won or hit == 8)
    step = {"Small Blind": 0, "Big Blind": 1}.get(r["blind"], 2)
    frac = min(1.0, max(0.0, float(r["score"]) / max(1, r["target"])))
    end = 8.0 if won else max(0.0, float(r["ante"]) - 1 + (step + frac) / 3)

    def reach(n):
        return float(bool(won or hit >= n))

    fast = float(bool(won or passed >= 1))
    deep = float(bool(won or passed >= 4))
    prog = max(0.0, min(1.0, (end - (start - 1)) / max(1, 9 - start)))
    money = min(1.0, max(0.0, float(r["cash"]) / 25))
    row = dict(
        win=won,
        next=fast,
        four=deep,
        six=reach(6),
        seven=reach(7),
        eight=reach(8),
        progress=prog,
        liquidity=money * deep,
    )
    row["utility"] = 1.0 if won else sum(row[n] * c for n, c in WEIGHT.items())
    assert all(0 <= x <= 1 for x in row.values())
    return [round(row[n], 7) for n in LABELS]


def paired_difference(ref, alternate):
    return round(alternate[-1] - ref[-1], 6)
