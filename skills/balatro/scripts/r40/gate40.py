"""Utilities for evaluating only observable branches. Input tensors never include game keys."""

import math
from functools import lru_cache

import numpy as np
from paths40 import MODELS, load


@lru_cache(None)
def calibration():
    values = load(MODELS / "calibration34.json")
    return np.array(values["confidence"]), np.array(values["estimate"])


def survive(x):
    q = np.clip(x, 0.0, 1.0)
    return np.interp(q, *calibration())


# Distinct live intervention budgets. Margins use *ranking-score* units, not win probability.
ENVELOPES = [
    dict(low=2, high=7, visits=3, changes=1, packs=False, pack_gap=0.040, margin=0.027, prudence=1.0),
    dict(low=1, high=8, visits=4, changes=1, packs=True, pack_gap=0.039, margin=0.011, prudence=0.68),
    dict(low=1, high=8, visits=5, changes=2, packs=True, pack_gap=0.023, margin=0.003, prudence=0.20),
]


def parameters40():
    # Prespecified risk and uplift profiles. Keep the number of distinct choices bounded.
    for label, duel, gap, penalty, cash, risk, tree in [
        ("guard", 0.55, 0.027, 0.028, 0.009, 0.035, 0.90),
        ("balanced", 0.50, 0.015, 0.023, 0.006, 0.025, 0.94),
        ("broad", 0.57, 0.008, 0.018, 0.006, 0.018, 0.90),
        ("safety", 0.26, 0.015, 0.038, 0.012, 0.055, 1.0),
        ("deep", 0.22, 0.010, 0.028, 0.007, 0.025, 1.0),
        ("network", 0.79, 0.017, 0.02, 0.005, 0.02, 0.78),
        ("economy", 0.45, 0.017, 0.042, 0.020, 0.035, 0.98),
        ("explore", 0.39, 0.012, 0.015, 0.004, 0.01, 1.0),
    ]:
        yield dict(name=label, duel=duel, gap=gap, fee=penalty, cash=cash, risk=risk, tree=tree)


def rank(z, pred, config, play=None):
    """Shrink uncertain uplift and price additional refreshes. The base recommendation
    is always a candidate, even when it was rejected by the neural models."""
    v = z["stats"]
    # Leaving the shop is always legal and retains exactly the pre-action balance.
    unchanged = (z["action"] == 0) & (z["legal"] > 0)
    assert (unchanged.sum(1) == 1).all()
    bank = (v[:, :, 5] * unchanged).sum(1, keepdims=True)
    rr = z["action"] == 3
    act = z["action"]
    q = (
        0.50 * pred[:, :, 0]
        + 0.33 * pred[:, :, -1]
        + 0.07 * pred[:, :, 4]
        + 0.055 * pred[:, :, 2]
        + 0.045 * pred[:, :, 1]
    )
    raw = z["g"][:, -20:-19]
    base = survive(raw)
    gain = survive(raw + v[:, :, 3]) - base
    reliable = 0.105 * np.maximum(0.0, 0.85 - base) + 0.035 * (z["ante"][:, None] >= 7)
    risk = config["risk"] * v[:, :, 10] + 0.055 * v[:, :, 12]
    tree = v[:, :, 1] + 0.027 * gain + 0.015 * v[:, :, 4] + reliable * gain
    # Liquidity cost is lower when the blind is unsafe or there is little time left.
    reserve = np.clip((8 - z["ante"][:, None]) / 3, 0.0, 1.0) * np.clip(base + 0.1, 0.0, 1.0)
    drop = np.maximum(0.0, np.minimum(25, bank) - np.maximum(0.0, np.minimum(25, v[:, :, 5]))) / 5.0
    paid = rr & (v[:, :, 5] < bank - 0.01)
    fee = paid * (config["fee"] * (0.35 + 0.65 * reserve)) - 0.004 * (rr & ~paid)
    debt = config["cash"] * drop * reserve
    # A selling plan with a major loss in physics needs compensating longer-term evidence.
    sale = (act == 2) * 0.012 + (act == 2) * 0.045 * np.maximum(0.0, -v[:, :, 3])
    blended = (
        (1 - config["duel"]) * tree * config["tree"]
        + config["duel"] * (q - q[:, 0:1])
        - risk
        - debt
        - fee
        - sale
    )
    blended = blended + 0.0020 * np.clip(v[:, :, 21], -5, 10)
    blended[:, 0] += config["gap"]
    if play:
        # Dollar thresholds are discrete, so a $1 change may lose a whole turn of interest.
        # The action column is the interest difference from holding, including larger caps.
        interest = z["x"][:, :, 22]
        old_interest = interest[:, 0:1]
        lost = np.maximum(0.0, old_interest - interest)
        # Price a new rental across the next blinds when current scoring strength is adequate.
        rent = np.maximum(0.0, v[:, :, 6] - v[:, 0:1, 6]) / 3.0
        extra = np.maximum(0.0, v[:, 0:1, 5] - v[:, :, 5])
        tier = np.maximum(0.0, np.minimum(25, v[:, 0:1, 5]) - np.minimum(25, v[:, :, 5]))
        premium = 0.008 * lost + 0.016 * rent + 0.0013 * tier + 0.00038 * extra
        blended = blended - play["prudence"] * reserve * premium
        need = np.maximum(0.0, gain - gain[:, 0:1])
        # More decisive near a lethal blind if the alternative has a substantial simulated edge.
        urgency = np.minimum(0.7, 1.4 * need) * (1 - reserve)
        blended[:, 1:] -= play["margin"] * (1.0 - urgency[:, 1:])
        outside = (z["ante"] < play["low"]) | (z["ante"] > play["high"])
        blended[outside, 1:] = -1.0e8
    return np.where(z["legal"] > 0, blended, -1.0e8)


def pretty_prediction(z, p, config, observed=True, play=None):
    scores = rank(z, p, config, play)
    if observed:
        scores = np.where(z["seen"] > 0, scores, -1.0e8)
    return scores.argmax(1)


def compare(z, ix):
    rows = np.arange(len(ix))
    target = z["target"][rows, ix]
    assert z["seen"][rows, ix].all()
    ref = z["target"][:, 0]
    episode = z["episode"].astype(int)
    _, inv = np.unique(episode, return_inverse=True)
    freq = np.bincount(inv)

    def avg(x):
        return np.bincount(inv, weights=x) / freq

    d = target - ref
    # Honest whole-seed average of terminal wins, rescue and survival. Avoid one-shop domination.
    gain = 0.50 * d[:, 0] + 0.32 * d[:, -1] + 0.11 * d[:, 4] + 0.07 * d[:, 2]
    by = avg(gain)
    trim = np.clip(by, -0.45, 0.45)
    normal = float(by.mean())
    se = float(trim.std(ddof=1) / math.sqrt(max(len(trim), 1))) if len(trim) > 1 else 0.0
    robust = 0.5 * np.mean(gain) + 0.5 * trim.mean() - 0.38 * se
    return dict(
        episodes=len(freq),
        count=int(len(ix)),
        changes=int(np.sum(ix != 0)),
        wins=int(target[:, 0].sum()),
        four=int(target[:, 2].sum()),
        next=int(target[:, 1].sum()),
        rescues=int((d[:, 0] > 0).sum()),
        lost=int((d[:, 0] < 0).sum()),
        seven=int(target[:, 4].sum()),
        fee_actions=int((z["action"][rows, ix] == 3).sum()),
        objective=normal,
        utility=float(target[:, -1].mean()),
        robust=float(robust),
        dispersion=se,
        positive=int((by > 1e-7).sum()),
        negative=int((by < -1e-7).sum()),
    )
