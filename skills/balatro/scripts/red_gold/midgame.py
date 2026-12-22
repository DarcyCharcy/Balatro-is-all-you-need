"""Visible Ante 5 and 6 scoring features enabled only by the R25 checkpoint."""

from math import log, tanh

POSTS = {5: 50000, 6: 120000}


def target(s, stage):
    if stage == s["ante_num"]:
        shown = (s.get("blinds") or {}).get("boss", {}).get("score")
        if shown and shown > 0:
            return shown
    return POSTS[stage]


def coverage(projected, required):
    # Most sensitive around a clear. Large scores cannot swamp price or survival.
    return tanh(0.85 * log(max(1.0, projected) / max(1.0, required)))


def gain(w, s, current, immediate, goal, ahead, soon, future, later):
    """Valuation only. No simulation may add to the recorded training reward."""
    a = s["ante_num"]
    if not w.get("_midgame") or not 3 <= a <= 6:
        return 0.0

    def delta(stage, x, y):
        t = target(s, stage)
        return coverage(y, t) - coverage(x, t)

    if a == 3:
        value = 0.75 * delta(5, future, later)
    elif a == 4:
        value = 0.60 * delta(5, ahead, soon) + 0.40 * delta(6, future, later)
    elif a == 5:
        value = 0.50 * delta(5, current, immediate) + 0.50 * delta(6, ahead, soon)
    else:
        value = delta(6, current, immediate)
    if immediate < current and immediate < goal * 1.15:
        value = min(value, 0.0)
    return max(-8.0, min(8.0, 11.0 * w["gate_power"] * value))


def features(w, s, panel, js, p):
    """Stage-specific context for the logged shop and skip policy gradients."""
    a = s["ante_num"]
    if not w.get("_midgame") or a < 3 or a > 6:
        return {}
    estimate = panel.sample(s, js)
    mark = 5 if a <= 5 else 6
    needed = target(s, mark)
    under = (1 - coverage(estimate["proj"], needed)) / 2
    return {
        "prepare5": float(a in (3, 4)),
        "boss5": float(a == 5),
        "boss6": float(a == 6),
        "gap5": under * (a <= 5),
        "gap6": under * (a == 6),
        "low_margin": under * (1 - p),
        "spare_cash": under * min(1.0, max(0, s["money"] - 25) / 10),
        "weak_floor": under * max(0.0, 1 - estimate["floor"] / max(1, estimate["level"])),
    }
