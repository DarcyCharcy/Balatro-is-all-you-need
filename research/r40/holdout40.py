"""Post-freeze diagnostics, restricted to branches with observed outcomes.
A fork joins on the full parent run. This module has no influence on selection.
"""

import numpy as np
from gate40 import rank, compare


def ranking(ds, scores):
    live = ds["seen"] > 0
    truth = ds["target"][:, :, 0]
    # Each within-shop unordered win/loss pair appears exactly once.
    mask = (truth[:, :, None] > truth[:, None, :]) & live[:, :, None] & live[:, None, :]
    diff = (scores[:, :, None] - scores[:, None, :])[mask]
    wins = int((diff > 0).sum())
    ties = int((diff == 0).sum())
    n = len(diff)
    return dict(n=n, correct=wins, ties=ties, concordance=(wins + 0.5 * ties) / n if n else None)


def apply_guard(ds, keys, ix):
    i = np.arange(len(ix))
    v = ds["stats"]
    poor = (v[i, ix, 3] < v[:, 0, 3] - 0.48) & (v[i, ix, 4] < v[:, 0, 4] - 0.08)
    unsupported = np.isin(
        ds["item"][i, ix], [keys.get("v_hieroglyph", -1), keys.get("v_petroglyph", -1)]
    ) & (ds["ante"] <= 1)
    return np.where(poor | unsupported, 0, ix)


def evaluate(ds, p, spec, keys):
    adjusted = rank(ds, p, spec["policy"], spec["play"])
    valid = ds["seen"] > 0

    def choose(z):
        return np.where(valid, z, -1.0e8).argmax(1)

    anchor = np.zeros(len(adjusted), np.int64)
    raw = apply_guard(ds, keys, adjusted.argmax(1))
    official = apply_guard(ds, keys, choose(adjusted))
    # Diagnostic comparisons are not additional agents and were not played on final seeds.
    estimates = {
        "value_tree": ds["stats"][:, :, 0],
        "predicted_win": p[:, :, 0],
        "composite_return": p[:, :, -1],
        "deployed_score": adjusted,
    }
    picks = {k: compare(ds, choose(z)) for k, z in estimates.items()}
    picks["r25"] = compare(ds, anchor)
    picks["with_limits"] = compare(ds, official)
    ix = np.arange(len(raw))
    supported = valid[ix, raw]
    changed = raw != 0
    both = int((supported & changed).sum())
    support = dict(
        all=int(supported.sum()),
        changed=int(changed.sum()),
        changed_observed=both,
        changed_unobserved=int((changed & ~supported).sum()),
    )
    return dict(
        conditional=picks,
        coverage=support,
        ordering={k: ranking(ds, z) for k, z in estimates.items()},
    )
