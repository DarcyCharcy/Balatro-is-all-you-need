"""Inference only. The inputs are the visible action set and public simulation vectors."""

import math

import dueling29 as q
import ensemble31 as enc
import tree30 as tree

# (tree weight, Transformer weights, R26 preference, opportunity cost)
DEFAULT = {
    "r29": [0.0, 0.0, 0.0, 0.010, 0.004],
    "r30": [1.0, 0.0, 0.0, 0.010, 0.004],
    "r31": [0.50, 0.25, 0.25, 0.010, 0.004],
}


def paths(folder):
    return folder / "duel.pt", folder / "tree.npz", folder / "ensemble.pt"


def load_group(folder, stage):
    a, b, c = paths(folder)
    return (
        q.load(a),
        tree.load(b) if stage != "r29" else None,
        enc.load(c) if stage in ("r31", "r32") else None,
    )


def components(loaded, rows):
    # Deliberately strip all labels and metadata before invoking the learned components.
    x = [{"x": r["x"]} for r in rows]
    a, b, c = loaded
    base = q.predict(a, x)
    if b is not None:
        searched, info = tree.predict(b, x, base)
    else:
        searched = base
        info = [None] * len(rows)
    if c is not None:
        one, two = enc.predict(c, x)
    else:
        one = two = base
    return [
        dict(q=i, tree=j, set_net=k, fields=field, tree_info=m)
        for i, j, k, field, m in zip(base, searched, one, two, info, strict=True)
    ]


def combine(x, comp, cfg):
    t, first, second, prior, liquidity = cfg
    alpha = 1.0 - t - first - second
    assert min(t, first, second, alpha) >= -1e-7
    result = []
    for i, f in enumerate(x):
        qv = (
            alpha * comp["q"][i]
            + t * comp["tree"][i]
            + first * comp["set_net"][i]
            + second * comp["fields"][i]
        )
        # x[42] R26 score / 5, x[20] paid refresh. An increase in danger softens the fee.
        risk = min(1.0, f[4])
        penalty = (1 - risk) * (f[20] * (0.40 + max(0, f[48])) + max(0, -f[23]) + 0.5 * f[25])
        result.append(round(qv + prior * f[42] - liquidity * penalty, 8))
    assert all(math.isfinite(a) for a in result)
    return result


def select(rows, stats, cfg):
    result = []
    for row, stats1 in zip(rows, stats, strict=True):
        v = combine(row["x"], stats1, cfg)
        result.append(v.index(max(v)))
    return result
