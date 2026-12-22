"""R26 shop reference: R25 with a calibrated Tiny64 value estimate.

Use this in a single-threaded policy process. The temporary probability override
also lets the candidate adapter distinguish the R25 shadow from R26.
"""

import copy
import json
import math
from pathlib import Path

import power
import public_shop
import state_value
import torch
from tiny_value import TinyValue, encode

BASE_PROB = state_value.probability
CK = Path(__file__).resolve().parent / "checkpoint"


def weights():
    data = json.loads((CK / "r25.json").read_bytes())
    if data["_study"] or data["_policy_noise"] != 0 or not data["_midgame"]:
        raise ValueError("Expected the frozen R25 policy with no exploration.")
    return data


def hybrid():
    names = json.loads((CK / "vocab.json").read_bytes())
    j, b = ({k: i + 2 for i, k in enumerate(names[t])} for t in ("jokers", "bosses"))
    m = TinyValue(len(j), len(b))
    m.load_state_dict(torch.load(CK / "tiny64.pt", weights_only=True, map_location="cpu"))
    m.eval()
    c0, c1, c2 = json.loads((CK / "joint.json").read_bytes())

    @torch.inference_mode()
    def raw(s, js):
        f = dict(
            s,
            jokers={"cards": [public_shop.brief(t) for t in js]},
            used_vouchers=s.get("used_vouchers") or {},
        )
        return float(m(*encode([f], j, b)).item())

    def combine(r, z):
        p = max(1e-7, min(1 - 1e-7, round(r, 6)))
        return 1 / (1 + math.exp(-(c0 + c1 * math.log(p / (1 - p)) + c2 * z)))

    class Hybrid(power.Actor):
        def next(self, s):
            if s.get("state") != "SHOP" or not 3 <= s.get("ante_num", 0) <= 6:
                return super().next(s)
            old = copy.deepcopy(self, {id(self.w): self.w})
            shadow = copy.deepcopy(s)
            scores = []

            def joint(w, st, js, goal, row):
                r = BASE_PROB(w, st, js, goal, row)
                if st.get("state") != "SHOP" or not 3 <= st["ante_num"] <= 6:
                    return r
                z = raw(st, js)
                v = combine(r, z)
                if not math.isfinite(v):
                    raise ValueError("Non-finite reference probability")
                scores.append([round(r, 6), round(z, 7), round(v, 7)])
                return v

            if state_value.probability is not BASE_PROB:
                raise RuntimeError("Run each controller in its own process.")
            state_value.probability = joint
            try:
                actual = super().next(s)
            finally:
                state_value.probability = BASE_PROB
            if not scores:
                return actual
            alt = power.Actor.next(old, shadow)
            record = dict(
                n=len(scores),
                scores=scores,
                base=list(alt[:2]),
                chosen=list(actual[:2]),
                changed=actual[:2] != alt[:2],
            )
            return (*actual[:2], dict(actual[2], tiny=record))

    return Hybrid
