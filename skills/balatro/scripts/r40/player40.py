"""Frozen P0 inference using a visible shop and the original R25 reference.
The caller submits one state at a time. No game interface or save access.
"""

import time
from types import SimpleNamespace

import gate40
import numpy as np
import public_shop
from action33 import Anchor
from duel38 import q_values, read_duel
from engine import flags
from paths40 import MODELS, canonical, sha
from search39 import OP, ModelPair, Tree


def public_only(source):
    # Reapply the training allowlist even when invoked outside the normal game adapter.
    empty = SimpleNamespace(sold=(), invalid=(), prev_key="", refills=0, purchases=0, swap=None)
    s = public_shop.snapshot(source, empty)["state"]
    assert all(c.get("key") != "HIDDEN" and not flags(c).get("hidden") for c in s["composition"])
    return s


def one_input(raw, plans):
    data = {
        k: np.asarray([raw[k]], np.int32 if k in ("ids", "item", "old") else np.float32)
        for k in ("g", "ids", "j", "x", "item", "old", "stats", "prior")
    }
    data.update(
        action=np.array([[OP.index(a["op"]) for a in plans]], np.int8),
        legal=np.ones((1, len(plans)), np.int8),
        ante=np.array([round(raw["g"][0] * 8)], np.int32),
    )
    return data


class Solver:
    def __init__(self, folder=None):
        self.folder = folder or MODELS
        self.model = ModelPair()
        self.net = {}

    def load(self, spec):
        for i in spec["members"]:
            f = self.folder / f"g{i}.pt"
            if i not in self.net:
                self.net[i] = read_duel(f)

    def infer(self, s, plans, spec, debug=False):
        assert len(plans) > 1 and sum(a["op"] == "next_round" for a in plans) == 1
        self.load(spec)
        start = time.monotonic()
        s = public_only(s)
        tree = Tree(s, plans, self.model)
        raw = tree.run()
        assert np.isfinite(raw["x"]).all()
        z = one_input(raw, plans)
        q = sum(
            q_values(self.net[i], z) * w
            for i, w in zip(spec["members"], spec["weights"], strict=True)
        )
        ranks = gate40.rank(z, q, spec["policy"], spec["play"])[0]
        idx = int(ranks.argmax())
        rs = raw["stats"]
        # Unknown and approximate outcomes are auditable and cannot trigger
        # an immediate collapse that the current-row solver already detects.
        proposed = idx
        reason = ""
        if idx and rs[idx][3] < rs[0][3] - 0.48 and rs[idx][4] < rs[0][4] - 0.08:
            idx = 0
            reason = "safety"
        if idx and plans[idx]["name"] in ("v_hieroglyph", "v_petroglyph") and s["ante_num"] <= 1:
            # Ante 0 is outside the trained value support and the game's evaluation ledger.
            idx = 0
            reason = "support"
        data = dict(
            accepted=idx,
            unconstrained=proposed,
            guard=reason,
            changed=bool(idx),
            plans=plans,
            candidates=len(plans),
            root=sha(canonical(s)),
            ref=plans[0],
            plan=plans[idx],
            q=np.round(q[0].astype(float), 7).tolist(),
            scores=ranks.astype(float).tolist(),
            search=raw["counts"],
            summary=np.round(np.asarray(rs), 7).tolist(),
            f=sha(canonical(np.asarray(raw["x"], np.float32).tolist())),
            ms=round((time.monotonic() - start) * 1000, 3),
        )
        if debug:
            return data, raw
        return data


def factory(solver, spec):
    solver.load(spec)
    controls = spec["play"]
    if controls["packs"] or spec["members"] != [2]:
        raise ValueError("Only the frozen P0 controller is supported")

    class R40(Anchor):
        def __init__(self, w):
            super().__init__(w)
            self.market_round = -1
            self.used40 = 0
            self.changed40 = 0

        def next(self, s):
            phase = s["state"]
            a = s["ante_num"]
            if phase != "SHOP":
                return super().next(s)
            if s["round_num"] != self.market_round:
                self.market_round = s["round_num"]
                self.used40 = 0
                self.changed40 = 0
            self.record40 = (
                controls["low"] <= a <= controls["high"]
                and self.used40 < controls["visits"]
                and self.changed40 < controls["changes"]
                and not self.pending40
            )
            initial = public_shop.snapshot(s, self)["state"] if self.record40 else None
            old = super().next(s)
            if not self.point40 or not self.record40:
                return old
            self.used40 += 1
            prev, plans = self.point40
            info = solver.infer(initial, plans, spec)
            info["attempt"] = self.used40
            info["prior"] = list(old[:2])
            idx = info["accepted"]
            if idx:
                method, kw = self.replace40(s, plans[idx])
                self.changed40 += 1
            else:
                method, kw = old[:2]
            return method, kw, dict(old[2], r40=info)

    return R40
