"""R39. Public stochastic shopping tree with neural leaf evaluation.

Each playable shelf choice gets post-purchase states. Only inside a sampled
reveal may the solver select a card or perform another transaction. At a
chance node it averages the best feasible reply to EACH reveal, never the
best over hypothetical draws. Refreshing again consumes a second fee.
"""

import random

import focus
import levels
import numpy as np
import scoring
from action33 import past, preliminary, what
from backbone38 import load_value, value_predictions
from chance35 import (
    ENH,
    SEAL,
    SUIT,
    branches,
    deterministic_buys,
    family,
    salt_for,
    settle,
)
from engine import area, desc, mod
from paths40 import MODELS
from policy import interest, rent, selling
from scoring import active
from sim34 import money_sensitive, paired, weights34
from state38 import STYLE, bound, ci, state_batch, state_row, style

OP = ("next_round", "buy", "swap", "reroll")
FAMILIES = ("buffoon", "celestial", "arcana", "standard", "spectral")
# Select defined fields for the reusable action summaries.
STAT_NAMES = (
    "mean",
    "relative",
    "ahead",
    "phys",
    "boss",
    "cash",
    "rent",
    "gain",
    "q10",
    "q90",
    "sigma",
    "up",
    "down",
    "second",
    "repeat",
    "raw",
    "vwin",
    "v4",
    "improve",
    "loss",
    "bank",
    "prior",
)


def state_key(s):
    # Search scope has one root. Shelf contents are only relevant when expanding.
    return (
        s["money"],
        s["ante_num"],
        tuple(sorted(s["used_vouchers"])),
        s["jokers"]["limit"],
        tuple(
            (
                c.get("key"),
                desc(c),
                tuple(sorted(mod(c).items())),
                c.get("forecast_scale"),
                selling(c),
                active(c),
            )
            for c in area(s, "jokers")
        ),
        tuple((s["hands"][k]["level"], s["hands"][k]["played"]) for k in scoring.NAMES),
        tuple(
            (c.get("key"), tuple(sorted(mod(c).items())), desc(c)) for c in s.get("composition", ())
        ),
    )


def term_value(y, sim, wide):
    # The nine calibrated heads are learned under historical continuation policies.
    # Valuing upside also at the visible boss gives development time a small voice.
    return (
        0.46 * y[0]
        + 0.27 * y[8]
        + 0.078 * y[4]
        + 0.042 * y[5]
        + 0.055 * y[2]
        + 0.037 * y[1]
        + 0.019 * sim[0]
        + 0.017 * sim[10]
        + 0.010 * sim[1]
        + 0.012 * sim[11]
        + 0.012 * sim[2]
        + 0.009 * sim[12]
        + 0.005 * wide
    )


def features(s, a, original):
    prev = past(s, a)
    c = what(s, a)
    money = s["money"]
    cost = a["cost"] - a.get("credit", 0)
    left = money - cost
    k = a["name"]
    ph = levels.BY_ITEM.get(k)
    f = [float(a["op"] == v) for v in OP] + [float(k.startswith(v)) for v in ("j_", "c_", "v_", "p_")]
    f += [float(family(k) == v) for v in FAMILIES]
    f.extend(
        [
            int("mega" in k),
            int("jumbo" in k),
            float(original),
            bound(a.get("credit", 0) / 7),
            bound(cost / 8),
            bound(left / 30),
            bound((left - money) / 10),
            int(left < 25 <= money),
            int(left < 10 <= money),
            bound(interest(s, left) - interest(s, money)),
            (rent(c) - rent(prev)) / 3,
            int(ph is not None),
            int(ph == focus.favoured(s)),
            (s["hands"][ph]["level"] / 10 if ph else 0.0),
            bound(preliminary(s, a, weights34()) / 15),
            int(a["cost"] == 0),
            int(a["op"] == "reroll" and a["cost"] > 0),
            bound((s["round"]["reroll_cost"] - 5) / 4),
            int(k in ("v_hieroglyph", "v_petroglyph")),
            int("v_telescope" in s["used_vouchers"]),
            int(k in ("c_hermit", "c_temperance")),
            int(k in ENH or k in SUIT or k in SEAL),
        ]
    )
    f += style(s, c) if c else [0.0] * STYLE
    f += style(s, prev) if prev else [0.0] * STYLE
    return f


class ModelPair:
    def __init__(self, modeldir=MODELS):
        self.models = []
        for nam in ("valueA", "valueB"):
            checkpoint = modeldir / (nam + ".pt")
            self.models.append(load_value(checkpoint))

    def __call__(self, rows):
        obj = state_batch(rows)
        a, b = [value_predictions(m, obj) for m in self.models]
        return (a + b) * 0.5, abs(a - b)


class Tree:
    def __init__(self, s, plans, models, count=6, reps=10, extra=3):
        self.s = s
        self.plans = plans
        self.model = models
        self.count = count
        self.reps = reps
        self.extra = extra
        self.nodes = []
        self.positions = {}
        self.encoded = []
        self.forecasts = []
        self.aux = []
        self.rolls = 0
        self.second = 0
        self.third = 0
        self.rr_cache = {}
        self.num_groups = 0
        self.boost = 0
        self.sim_cache = {}
        self.first = self.add(s)

    def add(self, s):
        kk = state_key(s)
        if kk in self.positions:
            return self.positions[kk]
        p = len(self.nodes)
        self.positions[kk] = p
        self.nodes.append(s)
        return p

    def forecast(self):
        start = len(self.forecasts)
        if start == len(self.nodes):
            return
        rows = []
        for s in self.nodes[start:]:
            kk = state_key(s)
            if not money_sensitive(area(s, "jokers")):
                kk = kk[1:]
            # Next-blind physical simulation is invariant to cash without cash Jokers.
            # Keep cash in boss projection when it changes forecasted growth.
            if any(
                x["key"]
                in ("j_flash", "j_hologram", "j_constellation", "j_red_card", "j_fortune_teller")
                for x in area(s, "jokers")
            ):
                kk = (s["money"],) + kk
            if kk not in self.sim_cache:
                self.sim_cache[kk] = paired(s, self.reps)
            rows.append(state_row(s, simulation=self.sim_cache[kk]))
        y, spread = self.model(rows)
        self.encoded += rows
        for i, (pr, z) in enumerate(zip(y, spread, strict=True)):
            v = list(map(float, pr))
            sim = rows[i][0][-20:]
            wide = max(-2, min(2, sim[3] + sim[13]))
            self.forecasts.append(term_value(v, sim, wide))
            self.aux.append(np.array(v + list(sim) + [float(z[0]), float(z[-1])], dtype=float))

    def after_buys(self, y, rng, limit, used=()):
        ids = [self.add(y)]
        for b in deterministic_buys(y, limit, used):
            # This deterministic follow-up does not get a peek at any next refresh.
            ids.append(self.add(settle(y, b, rng)))
            self.second += 1
        return ids

    def one_more_roll(self, s):
        # Deduplicated terminal states ignore the shelf. Chance expansion must
        # retain the correct fee *and* offers of the freshly rolled shelf.
        fee = s["round"]["reroll_cost"]
        at = (state_key(s), fee, salt_for(s, 2))
        if self.extra <= 0 or s["money"] < max(1, fee + 1) or fee <= 0:
            return []
        if at in self.rr_cache:
            return self.rr_cache[at]
        nexts = []
        a = dict(op="reroll", name="reroll", cost=fee)
        for options in branches(s, a, count=self.extra, depth=2, prune=1):
            nexts.append([self.add(z) for z in options])
            self.third += 1
        self.rr_cache[at] = nexts
        return nexts

    def expand(self):
        allchildren = []
        for j, a in enumerate(self.plans):
            kids = []
            if a["op"] == "next_round":
                kids = [([0], [])]
            elif a["op"] == "reroll" or a.get("slot") == "pack":
                for options in branches(self.s, a, count=self.count, prune=2):
                    ids = list(dict.fromkeys(self.add(z) for z in options))
                    if a["op"] == "reroll":
                        rr = self.one_more_roll(options[0])
                        self.rolls += 1
                    else:
                        rr = []
                        self.boost += 1
                    self.second += len(ids) - 1
                    kids.append((ids, rr))
            else:
                rng = random.Random(salt_for(self.s))
                child = settle(self.s, a, rng)
                ids = self.after_buys(child, rng, 2, ([a["sold"]] if "sold" in a else []))
                nexts = (
                    self.one_more_roll(child)
                    if self.s["ante_num"] >= 3 and child["money"] >= 12
                    else []
                )
                kids = [(ids, nexts)]
            self.num_groups += len(kids)
            allchildren.append(kids)
        return allchildren

    def fold(self, positions):
        score = self.forecasts
        rows = []
        summary = []
        p0 = score[0]
        f0 = self.aux[0]
        s = self.s
        for j, (a, kids) in enumerate(zip(self.plans, positions, strict=True)):
            vals = []
            raw = []
            post = []
            gain = []
            rr_lift = []
            follow = []
            ending = []
            for ids, rr in kids:
                # Decision nodes may compare post-reveal choices, chance nodes are expectations.
                best = max(ids, key=score.__getitem__)
                is_reveal = a["op"] == "reroll" or a.get("slot") == "pack"
                # Deterministic direct buys keep full immediate value. Later optional purchases are discounted.
                local = score[ids[0]]
                value = local + (score[best] - local) * (0.91 if is_reveal else 0.66)
                second = 0.0
                if rr:
                    rr_value = sum(max(score[q] for q in leaf) for leaf in rr) / len(rr)
                    second = max(0.0, rr_value - value) * 0.6
                rr_lift.append(second)
                vals.append(value + second)
                raw.append(local)
                mix = 0.95 if is_reveal else 0.42
                post.append((1 - mix) * self.aux[ids[0]] + mix * self.aux[best])
                ending.append(self.nodes[best]["money"])
                gain.append(value - local)
                follow.append(int(best != ids[0]))
            m = sum(vals) / len(vals)
            mu = np.mean(post, axis=0)
            sigma = float(np.std(vals))
            q10 = min(vals)
            q90 = max(vals)
            below = sum(max(0.0, p0 - v) for v in vals) / len(vals)
            up = sum(max(0.0, v - p0) for v in vals) / len(vals)
            after = s["money"] + a.get("credit", 0) - a["cost"]
            change = mu - f0
            stats = [
                m,
                m - p0,
                float(change[-1]),
                float(change[9]),
                float(change[19]),
                after,
                rent(what(s, a)) - rent(past(s, a)),
                sum(gain) / len(gain),
                q10,
                q90,
                sigma,
                up,
                below,
                sum(follow) / len(follow),
                sum(rr_lift) / len(rr_lift),
                sum(raw) / len(raw) - p0,
                float(change[0]),
                float(change[2]),
                float(change[8]),
                float(change[1]),
                sum(ending) / len(ending),
                preliminary(s, a, weights34()),
            ]
            assert len(stats) == len(STAT_NAMES)
            z = features(s, a, j == 0) + [
                stats[i] / (35 if i in (5, 20) else 18 if i == 21 else 1) for i in range(len(stats))
            ]
            z += list(mu) + list(change) + list(f0)
            rows.append([bound(x, -4, 4) for x in z])
            summary.append(stats)
        return rows, summary

    def run(self):
        links = self.expand()
        self.forecast()
        x, stats = self.fold(links)
        g, ids, j = self.encoded[0]
        ans = dict(
            g=g,
            ids=ids,
            j=j,
            x=x,
            item=[ci(a["name"]) if "slot" in a else 0 for a in self.plans],
            old=[ci(a["sold"]) if "sold" in a else 0 for a in self.plans],
            stats=stats,
            prior=self.forecasts[0],
            counts=[
                len(self.nodes),
                len(self.sim_cache),
                self.rolls,
                self.boost,
                self.second,
                self.third,
            ],
        )
        assert len(ans["x"]) == len(self.plans)
        return ans
