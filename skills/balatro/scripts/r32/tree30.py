"""R30: empirical chance nodes over public shop transitions, in R29 utility units.

Only the first action of a training row has an observed transition. Its
successor is another *decision* in the same episode, not necessarily a new
shop. Each retrieved successor retains its full legal Q vector. At inference
we take a max at each child, then a probability-weighted mean at the parent.
Neither seed nor future information from the game being played is a feature.
"""

import io
import json
import math
from pathlib import Path

import numpy as np

VERSION = 1
WIDTH = 62
K = 40
CHILD, TERMINAL, TRUNCATED = range(3)
N_BUCKETS = 7 * 3  # encoded ante (0..6), crossed with the three action families
MAX_MIX = 0.32
PRIOR_MASS = 16.0
CHUNK = 512

# Weights in squared distance. Exact matching on action and ante is handled
# separately. Downweight redundant cash encodings. Final eight dimensions are
# public score/target ratios and the gains from simulating this candidate.
_WEIGHTS = np.array(
    [
        0,
        0,
        0.40,
        0.32,
        1.8,
        2.6,
        0.62,
        0.14,
        0.12,
        0.12,
        0.16,
        0.22,  # shop
        0.08,
        0.06,
        0.30,
        0.10,
        0.02,
        0.08,
        0,  # resources
        0,
        0,
        0,  # action: exact
        0.25,
        0.10,
        0.20,
        0.12,
        0.10,
        0.20,
        0.18,
        0.32,
        0.25,
        0.25,  # budget and item
        0.10,
        0.12,
        0.10,
        0.14,
        0.12,
        0.20,
        0.16,
        0.10,
        0.12,
        0.10,
        0.22,  # offer / reroll
        0.40,
        0.14,
        0.10,
        0.10,
        0.35,
        0.44,
        0.13,
        0.02,
        0.08,
        0.08,
        0.06,  # post-action cash
        0.80,
        0.80,
        0.65,
        0.65,
        0.70,
        0.70,
        0.60,
        0.60,  # public simulator
    ],
    dtype=np.float32,
)
_COL = np.flatnonzero(_WEIGHTS)
_SCALE = np.sqrt(_WEIGHTS[_COL])


def _require(ok, msg):
    if not ok:
        raise ValueError(msg)


def _features(x):
    """Vectorized projection of only the current, public state-action features."""
    raw = np.asarray(x, dtype=np.float32)
    _require(
        raw.ndim == 2 and raw.shape[1] == WIDTH and np.isfinite(raw).all(),
        "R30 needs finite public feature vectors of width 62",
    )
    family = raw[:, 19:22]
    _require(
        np.all((family == 0) | (family == 1)) and np.all(family.sum(1) == 1),
        "invalid action family in columns 19:22",
    )
    ante = np.rint(6 * raw[:, 18]).astype(np.int32)
    _require(np.all((ante >= 0) & (ante <= 6)), "ante encoding outside [0,1]")
    bucket = 3 * ante + family.argmax(1)
    # Cap extreme feature magnitudes (e.g. an unusual rental delta).
    z = np.clip(raw[:, _COL], -1.0, 1.0) * _SCALE
    return bucket, np.ascontiguousarray(z)


def _queries(rows, base):
    _require(len(rows) == len(base), "R29 row count mismatch")
    counts = [len(row["x"]) for row in rows]
    _require(
        all(n in (2, 3) and len(q) == n for n, q in zip(counts, base)),
        "expected one R29 score per legal action",
    )
    q = np.asarray([v for scores in base for v in scores], dtype=np.float64)
    _require(q.ndim == 1 and np.all((0 <= q) & (q <= 1)), "R29 score outside [0,1]")
    buckets, z = _features([x for row in rows for x in row["x"]])
    return counts, q, buckets, z


def _index(arrays):
    """Build only transient caches on load. The NPZ contains no pickles."""
    length = len(arrays["kind"])
    _require(
        length > 0 and int(arrays["version"]) == VERSION and int(arrays["depth"]) in (2, 3),
        "unknown or empty R30 index",
    )
    _require(
        np.array_equal(arrays["metric"], _WEIGHTS)
        and np.array_equal(arrays["params"], [K, MAX_MIX, PRIOR_MASS]),
        "R30 search settings changed",
    )
    _require(
        arrays["features"].shape == (length, len(_COL))
        and arrays["values"].shape == (length, 3)
        and all(arrays[k].shape == (length,) for k in ("kind", "episode", "n_action"))
        and arrays["offset"].shape == (N_BUCKETS + 1,),
        "invalid R30 index shape",
    )
    off, n, kind, q = (arrays[k] for k in ("offset", "n_action", "kind", "values"))
    legal = np.arange(3)[None, :] < n[:, None]
    _require(
        off[0] == 0
        and off[-1] == length
        and np.all(off[1:] >= off[:-1])
        and np.isfinite(arrays["features"]).all()
        and np.all(arrays["episode"] >= 0)
        and np.all(np.isin(kind, [CHILD, TERMINAL, TRUNCATED]))
        and np.all(np.where(kind == CHILD, (n == 2) | (n == 3), n == 1))
        and np.all(np.where(legal, (q >= 0) & (q <= 1), q == -1))
        and np.all(np.isin(q[kind == TERMINAL, 0], [0, 1])),
        "invalid R30 transitions",
    )
    z = arrays["features"]
    model = dict(arrays, norm=np.einsum("ij,ij->i", z, z))
    for a in model.values():
        a.flags.writeable = False
    return model


def _save(path, arrays):
    if hasattr(path, "write"):
        np.savez_compressed(path, **arrays)
    else:
        with Path(path).open("wb") as f:
            np.savez_compressed(f, **arrays)


def load(path):
    """Load a frozen NumPy-only index. R29 is not needed to score the leaves."""
    with np.load(path, allow_pickle=False) as data:
        return _index({name: data[name] for name in data.files})


def _neighbors(distance, episodes, exclude):
    """Keep one nearest transition per episode. Expand shortlist if necessary."""
    size = len(distance)
    if exclude is not None:
        distance[episodes == exclude] = np.inf  # local distance workspace only
    take = min(size, 2 * K)
    while True:
        if take == size:
            candidates = np.arange(size)
        else:
            candidates = np.argpartition(distance, take - 1)[:take]
        candidates = candidates[np.isfinite(distance[candidates])]
        order = np.lexsort((candidates, distance[candidates]))
        candidates = candidates[order]
        _, first = np.unique(episodes[candidates], return_index=True)
        if len(first) >= K or take == size:
            return candidates[np.sort(first)[:K]]
        take = min(2 * take, size)


def _backup(model, start, stop, d2, prior, exclude, explain):
    take = _neighbors(d2, model["episode"][start:stop], exclude)
    if not len(take):
        return float(prior), None
    index = take + start
    delta = d2[take].astype(np.float64)
    # Gaussian over the selected transitions. Adapt to local density; the
    # minimum bandwidth limits single-example dominance for exact matches.
    bandwidth = max(0.12, float(delta[len(delta) // 2]))
    mass = np.exp(-0.5 * (delta - delta[0]) / bandwidth)
    prob = mass / mass.sum()
    ess = 1.0 / float(prob @ prob)

    # Each chance outcome has its own next decision and possibly a different
    # number of legal actions. A confirmed terminal or censored leaf has one
    # fixed return. Padded (illegal) actions are encoded as -1.
    q = model["values"][index]
    best = q.max(axis=1)
    mean = float(prob @ best)
    distance = float(prob @ delta)
    variance = float(prob @ ((best - mean) ** 2))
    # Shrink the backup towards the root R29 value when support is small,
    # distant or noisy. The cap also limits optimism from maximizing noisy Qs.
    mix = MAX_MIX * ess / (ess + PRIOR_MASS) * math.exp(-0.40 * distance) / (1 + 3 * variance)
    value = min(1.0, max(0.0, float(prior) + mix * (mean - float(prior))))
    if not explain:
        return value, None
    kinds = model["kind"][index]
    children = kinds == CHILD
    info = dict(
        branches=len(index),
        ess=round(ess, 5),
        max_prob=round(float(prob.max()), 6),
        distance2=round(distance, 6),
        mix=round(mix, 7),
        backup=round(mean, 7),
        child_nodes=int(children.sum()),
        child_actions=int(model["n_action"][index][children].sum()),
        terminals=int((kinds == TERMINAL).sum()),
        truncated=int((kinds == TRUNCATED).sum()),
        terminal_prob=round(float(prob[kinds == TERMINAL].sum()), 7),
        truncation_prob=round(float(prob[kinds == TRUNCATED].sum()), 7),
        child_max_gain=round(float(prob @ (best - q[:, 0])), 7),
    )
    return value, info


def _search(model, rows, base, *, exclude=None, explain=True):
    if not len(rows):
        _require(len(base) == 0, "extra base scores")
        return [], []
    counts, q, buckets, z = _queries(rows, base)
    if exclude is not None:
        exclude = np.repeat(exclude, counts)
    diagnostics = [None] * len(q)
    for bucket in np.unique(buckets):
        lo, hi = map(int, model["offset"][bucket : bucket + 2])
        if hi == lo:  # no evidence for this action and ante: preserve base
            continue
        pool = model["features"][lo:hi]
        ids = np.flatnonzero(buckets == bucket)
        # Bound temporary memory and keep the arithmetic the same in online
        # single-row calls and in larger validation/training batches.
        block = max(1, min(96, 1_000_000 // (hi - lo)))
        for begin in range(0, len(ids), block):
            idx = ids[begin : begin + block]
            query = z[idx]
            d2 = np.einsum("ij,kj->ik", query, pool, optimize=False)
            d2 *= -2.0
            d2 += model["norm"][None, lo:hi]
            d2 += np.einsum("ij,ij->i", query, query)[:, None]
            np.maximum(d2, 0.0, out=d2)
            for pos, i in enumerate(idx):
                omit = None if exclude is None else exclude[i]
                q[i], diagnostics[i] = _backup(model, lo, hi, d2[pos], q[i], omit, explain)
    scores, reports, offset = [], [], 0
    for n in counts:
        scores.append(q[offset : offset + n].tolist())
        if explain:
            actions = [
                d
                if d is not None
                else dict(
                    branches=0,
                    ess=0.0,
                    mix=0.0,
                    child_nodes=0,
                    child_actions=0,
                    terminals=0,
                    truncated=0,
                    backup=None,
                    max_prob=0.0,
                    distance2=None,
                    terminal_prob=0.0,
                    truncation_prob=0.0,
                    child_max_gain=0.0,
                )
                for d in diagnostics[offset : offset + n]
            ]
            reports.append(
                dict(
                    depth=int(model["depth"]),
                    actions=actions,
                    branches=[a["branches"] for a in actions],
                    ess=[a["ess"] for a in actions],
                    child_nodes=sum(a["child_nodes"] for a in actions),
                )
            )
        offset += n
    return scores, reports


def predict(model, rows, base):
    """Return bounded utilities and JSON-safe diagnostics in original action order.

    Reads only each row's x. Hold out entire evaluation episodes before train().
    No tree or network update is performed here.
    """
    return _search(model, rows, base)


def train(hist, path, qpredict, *, depth=2):
    """Freeze the transition index from the chronological development split.

    depth=3 additionally expands child actions offline, excluding that child's
    complete source episode from the second retrieval. The incremental online
    cost and checkpoint size are then the same as at the default depth=2.
    """
    count = len(hist)
    _require(count > 0 and depth in (2, 3), "need training rows and depth 2 or 3")
    _require(all(len(r["x"]) in (2, 3) for r in hist), "illegal candidate count")
    episodes = np.asarray([r["episode"] for r in hist], dtype=np.int64)
    starts = np.r_[True, episodes[1:] != episodes[:-1]]
    _require(len(np.unique(episodes)) == int(starts.sum()), "episodes must be contiguous")
    # Relabel training episodes by position. No seed or source ID is stored.
    codes = starts.cumsum(dtype=np.int32) - 1
    terminal = np.asarray([r["terminal"] for r in hist])
    _require(
        terminal.shape == (count,) and np.all(np.isin(terminal, [False, True])),
        "terminal flags must be explicit",
    )
    terminal = terminal.astype(bool)
    child = np.r_[~starts[1:], False]
    _require(not np.any(terminal & child), "same episode continues after declared terminal")
    kind = np.where(child, CHILD, np.where(terminal, TERMINAL, TRUNCATED)).astype(np.int8)
    bucket, features = _features([r["x"][0] for r in hist])
    order = np.argsort(bucket, kind="stable")
    values = np.full((count, 3), -1.0, dtype=np.float64)
    n_action = np.ones(count, dtype=np.int8)
    for i in np.flatnonzero(~child):
        # Never infer a loss from missing future rows. Only a true terminal
        # can access the binary result; censored leaves use the observed y.
        values[i, 0] = float(hist[i]["won"] if terminal[i] else hist[i]["y"][0])
    links = np.flatnonzero(child)
    for begin in range(0, len(links), CHUNK):
        hit = links[begin : begin + CHUNK]
        rows = [{"x": hist[i + 1]["x"]} for i in hit]
        next_q = qpredict(rows)
        _require(len(next_q) == len(hit), "R29 successor count mismatch")
        for i, row, q in zip(hit, rows, next_q):
            _require(len(row["x"]) == len(q), "R29 successor action count mismatch")
            values[i, : len(q)] = q
            n_action[i] = len(q)
    arrays = dict(
        version=np.array(VERSION),
        depth=np.array(2),
        metric=_WEIGHTS.copy(),
        params=np.array([K, MAX_MIX, PRIOR_MASS]),
        features=features[order],
        episode=codes[order],
        n_action=n_action[order],
        values=values[order],
        kind=kind[order],
        offset=np.r_[0, np.bincount(bucket, minlength=N_BUCKETS).cumsum()],
    )
    model = _index(arrays)
    if depth == 3:
        # Use one immutable two-layer snapshot for all children. Updating in
        # place would make the expanded depth depend on traversal order.
        for begin in range(0, len(links), CHUNK):
            hit = links[begin : begin + CHUNK]
            rows = [{"x": hist[i + 1]["x"]} for i in hit]
            raw = [values[i, : n_action[i]] for i in hit]
            backed, _ = _search(model, rows, raw, exclude=codes[hit], explain=False)
            for i, q in zip(hit, backed):
                values[i, : len(q)] = q
        arrays.update(values=values[order], depth=np.array(3))
        _index(arrays)
    _save(path, arrays)
    return dict(
        version=VERSION,
        depth=depth,
        transitions=count,
        episodes=int(starts.sum()),
        child_nodes=len(links),
        child_actions=int(n_action[child].sum()),
        terminals=int(terminal.sum()),
        truncated=int((kind == TRUNCATED).sum()),
        buckets=int(np.unique(bucket).size),
        max_branches=K,
        max_mix=MAX_MIX,
        prior_mass=PRIOR_MASS,
        per_episode_cap=1,
    )


def _selftest():
    """Synthetic, in memory. No game, checkpoint or real observations required."""

    def x(a):
        v = [0.0] * WIDTH
        v[18], v[19 + a] = 0.5, 1.0
        return v

    def step(ep, choices, terminal=False, reward=0.33):
        return dict(
            episode=ep,
            x=[x(a) for a in choices],
            terminal=terminal,
            y=[reward] + [None] * (len(choices) - 1),
        )

    def qpredict(rows):
        assert all(set(r) == {"x"} for r in rows)
        return [[0.2, 0.9, 0.4][: len(r["x"])] for r in rows]

    def fixture(hist, depth=2):
        buf = io.BytesIO()
        report = train(hist, buf, qpredict, depth=depth)
        json.dumps(report, allow_nan=False)
        buf.seek(0)
        return load(buf)

    a = step(10, [0, 1])
    b = dict(step(10, [1, 0, 2], True), won=0)
    c = dict(step(11, [0, 2], True), won=1)
    d = step(12, [1, 0], reward=0.64)
    model = fixture([a, b, c, d])
    row = dict(x=[x(0), x(1), x(2)])
    base = [[0.5, 0.5, 0.37]]
    result, logs = predict(model, [row], base)
    assert result[0][0] > 0.5 and result[0][1] < 0.5 and result[0][2] == 0.37
    assert logs[0]["branches"] == [2, 2, 0]
    left, right, _ = logs[0]["actions"]
    assert left["backup"] == 0.95 and left["child_actions"] == 3 and left["terminals"] == 1
    assert right["backup"] == 0.32 and right["truncated"] == 1
    # Identical public features give identical outputs regardless of labels.
    tagged = dict(row, episode=10, won=0, y=[0, 0, 0], terminal=True)
    assert predict(model, [tagged], base) == (result, logs)
    assert predict(model, [row, row], base * 2) == (result * 2, logs * 2)
    assert predict(model, [], []) == ([], [])
    rep = fixture([a] * 110 + [b, c, d])
    assert predict(rep, [row], base)[1][0]["branches"] == [2, 2, 0]
    three = fixture([a, b, c, d], depth=3)
    assert predict(three, [row], base)[0][0][0] > result[0][0]
    solo = fixture([a, b], depth=3)
    assert predict(solo, [row], base)[1][0]["actions"][0]["backup"] == 0.9
    json.dumps(logs, allow_nan=False)
    print("R30 in-memory synthetic tests passed")


if __name__ == "__main__":
    _selftest()
