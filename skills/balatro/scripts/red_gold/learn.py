"""Mirrored episodic policy search and the smoothed scalar update."""

import hashlib
import json
import math
import random
import time

from policy import SPEC, START


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def iso(t=None):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t or time.time()))


def initial():
    return dict(
        w=START.copy(),
        avg=START.copy(),
        version=0,
        n=0,
        train_pairs=0,
        eval_pairs=0,
        epoch=0,
        updated=0,
        opt={k: [0.0, 0.0, 0.0] for k in SPEC},
        batch=0,
        signals=0,
        phase="train",
        offset=0,
        begin=time.time(),
        fails=0,
    )


def direction():
    rng = random.SystemRandom()
    return {k: float(rng.choice([-1, 1])) for k in SPEC}


def update(state, z, plus, minus, batch=8):
    """Bound the impact of a high-variance episode. Adam ascent with a small prior pull."""
    delta = plus - minus
    # Preserve the distinction between a deep loss and a full win. The
    # five-point victory bonus saturated the old transform well before A8.
    adv = math.tanh(delta / 4.25)
    state["train_pairs"] += 1
    for k in SPEC:
        state["opt"][k][2] += adv * z[k]
    state["batch"] += 1
    state["signals"] += int(abs(delta) > 0.000001)
    if state["batch"] < batch:
        return False
    if any(abs(state["opt"][k][2]) > 1e-8 for k in SPEC):
        state["version"] += 1
        t = state["version"]
        rate = 0.093 / (1 + t / 60) ** 0.40
        for k, (w0, sz, lo, hi) in SPEC.items():
            m, v, g = state["opt"][k]
            g /= batch
            m = 0.84 * m + 0.16 * g
            v = 0.96 * v + 0.04 * g * g
            step = (m / (1 - 0.84**t)) / (math.sqrt(v / (1 - 0.96**t)) + 0.05)
            old = state["w"][k]
            new = round(max(lo, min(hi, old + sz * rate * step - 0.018 * (old - w0))), 8)
            state["w"][k] = new
            a = max(0.13, 2 / (t + 1))
            state["avg"][k] = round(state["avg"][k] * (1 - a) + a * new, 8)
            state["opt"][k] = [m, v, 0.0]
        state["updated"] += 1
    state["batch"] = 0
    return True
