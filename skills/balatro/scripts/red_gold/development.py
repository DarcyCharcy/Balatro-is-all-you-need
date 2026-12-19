"""Calibrate main-hand level gain per shop with a ridge fit over completed games.

A transition needs a later observed shop. Early eliminations contribute no
made-up purchases. This is a conditional projection, not a survival predictor.
Inputs are limited to the first shop and never include the next drawn cards.
"""

from collections import Counter

from engine import mod
from expert import clip
from scoring import active

FEATURES = (
    "b",
    "early",
    "mid",
    "cash",
    "float",
    "blue",
    "second",
    "third",
    "space",
    "burnt",
    "astronomer",
    "certificate",
    "telescope",
    "copy",
    "mime",
    "room",
    "rent",
    "discount",
    "mult",
    "focus_pair",
    "focus_high",
    "level",
    "low",
    "burglar",
    "extra",
    "negative",
    "constellation",
)
START = {
    "b": 0.15,
    "early": -0.05,
    "blue": 0.31,
    "second": 0.15,
    "third": 0.1,
    "burnt": 0.72,
    "space": 0.32,
    "astronomer": 0.19,
    "telescope": 0.19,
    "certificate": 0.17,
    "copy": 0.27,
    "mime": 0.13,
    "burglar": -0.05,
    "low": -0.05,
}


def vector(a, funds, blue, focus, rank, keys, vouchers, rent=0):
    k = Counter(keys)
    burn = bool(k["j_burnt"] and not k["j_burglar"])
    space = bool(k["j_space"])
    certificate = bool(k["j_certificate"])
    copy = int(bool(k["j_blueprint"] or k["j_brainstorm"]))
    return {
        "b": 1.0,
        "early": float(a <= 2),
        "mid": float(a in (3, 4)),
        "cash": clip((funds - 20) / 20.0, -1, 1),
        "float": float(funds >= 26),
        "low": float(funds < 12),
        "blue": float(blue > 0),
        "second": float(blue > 1),
        "third": float(blue > 2),
        "space": float(space) * (1 + 0.65 * bool(k["j_oops"])),
        "burnt": float(burn),
        "astronomer": float(bool(k["j_astronomer"])),
        "certificate": float(certificate),
        "telescope": float("v_telescope" in vouchers),
        "copy": float(copy and (burn or space or certificate)),
        "mime": float(bool(k["j_mime"]) and blue > 0),
        "room": float("v_crystal_ball" in vouchers),
        "discount": float("v_clearance_sale" in vouchers),
        "rent": min(2, rent),
        "mult": float(blue > 0 and a >= 5),
        "focus_pair": float(focus == "Pair"),
        "focus_high": float(focus == "High Card"),
        "level": clip((rank - 1) / 6.0, 0.0, 2.0),
        "burglar": float(bool(k["j_burglar"]) and blue > 0),
        "extra": float("v_wasteful" in vouchers and blue > 0),
        "negative": float(k["j_stuntman"] and blue > 0),
        "constellation": float(bool(k["j_constellation"])),
    }


def examples(trace):
    shops = [q for q in trace if q["method"] == "next_round" and "blue_cards" in q and q.get("focus")]
    out = []
    for i, q in enumerate(shops[:-1]):
        distance = min(3, len(shops) - 1 - i)
        new = shops[i + distance]
        if new["r"] != q["r"] + distance:
            continue
        key = q["focus"]
        rank = q["levels"].get(key, 1)
        x = vector(
            q["a"],
            q["money"],
            q["blue_cards"],
            key,
            rank,
            q["jokers"],
            q.get("vouchers", ()),
            sum(bool(m.get("rental")) for m in q.get("jmods", ())),
        )
        y = clip((new["levels"].get(key, 1) - rank) / distance, 0.0, 2.5)
        out.append((x, y, distance))
    return out


def initial():
    n = len(FEATURES)
    mat = [[0.0] * (n + 1) for _ in range(n)]
    for i, k in enumerate(FEATURES):
        mat[i][i] = 10.0 if k in ("b", "early", "cash") else 42.0
        mat[i][n] = mat[i][i] * START.get(k, 0.0)
    return dict(gram=mat, w=START.copy(), games=0, stores=0, tested=0, loss=0.0, reference=0.0)


def solve(mat):
    m = [r.copy() for r in mat]
    n = len(m)
    for i in range(n):
        p = m[i][i]
        if p <= 0:
            raise ArithmeticError("ridge requires a positive diagonal")
        for j in range(i, n + 1):
            m[i][j] /= p
        for h in range(n):
            if h == i:
                continue
            c = m[h][i]
            if c:
                for j in range(i, n + 1):
                    m[h][j] -= c * m[i][j]
    return {k: round(m[i][n], 6) for i, k in enumerate(FEATURES)}


def predict(w, x):
    return clip(sum(w.get(k, 0) * v for k, v in x.items()), 0.025, 2.10)


def legacy(x):
    x = Counter(x)
    return (
        (0.18 if x["low"] else 0.35)
        + 0.76 * x["burnt"]
        + 0.29 * x["certificate"]
        + 0.34 * x["astronomer"]
        + 0.44 * x["space"]
        + 0.39 * x["blue"]
    )


def update(state, groups, fit=True, check=True):
    for entries in groups:
        if fit:
            state["games"] += 1
        for x, y, d in entries:
            if check:
                state["loss"] += (predict(state["w"], x) - y) ** 2
                state["reference"] += (legacy(x) - y) ** 2
                state["tested"] += 1
            if fit:
                state["stores"] += 1
                values = [(i, x[k]) for i, k in enumerate(FEATURES) if x.get(k)]
                wt = min(1.0, 0.32 + 0.23 * d)
                for i, v in values:
                    row = state["gram"][i]
                    for j, h in values:
                        row[j] += wt * v * h
                    row[-1] += wt * y * v
    if fit:
        state["w"] = solve(state["gram"])


def from_shop(w, s, row, key):
    blue = sum(mod(c).get("seal") == "BLUE" for c in s.get("composition", []))
    keys = [c["key"] for c in row if active(c)]
    x = vector(
        s["ante_num"],
        s["money"],
        blue,
        key,
        s["hands"][key]["level"],
        keys,
        s.get("used_vouchers") or {},
        sum(bool(mod(c).get("rental")) for c in row),
    )
    return predict(w, x)


def metrics(s):
    n = max(1, s["tested"])
    return dict(
        games=s["games"],
        stores=s["stores"],
        checked=s["tested"],
        error=s["loss"] / n,
        baseline=s["reference"] / n,
        coefficients=s["w"],
    )
