"""Receipt-based returns of developing each hand when a blue seal is available."""

from collections import Counter
from engine import area, key, mod
from scoring import PLANETS, active


def contexts(n, blue, ante, level, peak, m):
    group = str(min(2, blue))
    stage = "early" if ante <= 3 else "middle" if ante <= 5 else "late"
    relative = "ahead" if level >= 3 and level >= peak else "level" if level >= peak else "behind"
    base = group + "/" + n
    return (
        "*",
        group,
        base,
        base + "/" + relative,
        base + "/" + relative + "/" + stage,
        base + "/" + relative + "/" + stage + "/" + str(m),
    )


def available(s):
    tokens = sum(mod(c).get("seal") == "BLUE" for c in s.get("composition", ()))
    return tokens


def signature(s, n):
    vmax = max((q.get("level", 1) for q in s["hands"].values()), default=1)
    keys = {key(j) for j in area(s, "jokers") if active(j)}
    reduced = int(bool(keys & {"j_stuntman", "j_merry_andy", "j_burglar"}))
    return contexts(n, available(s), s["ante_num"], s["hands"][n].get("level", 1), vmax, reduced)


def receipts(trace):
    """Look only at the **next** played round and the first visible shop inventory.
    An opportunity ending in defeat receives zero. A planet already in inventory
    does not count without a measured increase. Blind or forced cards are not filled in.
    """
    last = {}
    check = {}
    for i, turn in enumerate(trace):
        r = turn["r"]
        if turn["method"] == "play":
            last[r] = turn
        if turn["phase"] == "SHOP" and r not in check:
            if "consumables" in turn:
                check[r] = Counter(turn["consumables"])
            elif turn.get("visible_shop"):
                inv = turn["visible_shop"]["state"].get("consumables", {})
                if "cards" in inv:
                    check[r] = Counter(j.get("key") for j in inv["cards"])
    for q in trace:
        if (
            q["method"] != "next_round"
            or q["a"] > 7
            or not q.get("visible_shop")
            or not q.get("blue_cards")
        ):
            continue
        r = q["r"] + 1
        if r not in last:
            continue
        z = last[r]
        n = q["focus"]
        if n not in PLANETS or "mods" not in z or "consumables" not in z:
            continue
        s = q["visible_shop"]["state"]
        if not available(s):
            continue
        exact = signature(s, n)
        if z["end_score"] < z["target"]:
            yield q, exact, 0, False
            continue
        if r not in check:
            continue
        expected = "c_" + PLANETS[n]
        known = z.get("blinded") or [False] * len(z["mods"])
        selected = z["kw"]["cards"]
        held = sum(
            c.get("seal") == "BLUE" and not known[j] and j not in selected
            for j, c in enumerate(z["mods"])
        )
        credited = check[r][expected] - z["consumables"].count(expected)
        obtained = held > 0 and z.get("kind") == n and credited > 0
        yield q, exact, int(obtained), bool(held)


def risk(data, which):
    p = 0.24
    for name, mass in zip(which, (20.0, 50.0, 36.0, 46.0, 64.0, 92.0)):
        total, positive = data.get(name, (0, 0))
        if total:
            p = (positive + mass * p) / (total + mass)
    return p


def update(data, which, y):
    for k in which:
        rec = data.setdefault(k, [0, 0])
        rec[0] += 1
        rec[1] += y


def estimate(data, s, base):
    if not available(s) or s["ante_num"] >= 8 or not data:
        return {}
    return {n: round(risk(data, signature(s, n)), 6) for n in base}


def merge(base, estimated, ante, scale):
    if not estimated or scale <= 0.0 or ante >= 8:
        return base
    total = sum(base.values())
    avg = sum(base[k] * p for k, p in estimated.items()) / max(1e-8, total)
    strength = min(2.2, max(0.0, 0.62 + (7 - ante) * 0.22) * scale)
    proposed = {
        k: x * max(0.34, min(2.9, ((estimated[k] + 0.075) / (avg + 0.075)) ** strength))
        for k, x in base.items()
    }
    norm = max(1e-8, sum(proposed.values()))
    return {k: round(x * total / norm, 7) for k, x in proposed.items()}
