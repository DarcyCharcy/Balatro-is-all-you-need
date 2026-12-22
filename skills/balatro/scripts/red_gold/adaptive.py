"""Online strategy learning from completed games only.

A hand-share model, a refresh conversion model and a small contextual policy.
The action log records only visible, pre-action features and choices. The trainer
attaches delayed rewards later. No game session, private deck or RNG access.
"""

from collections import Counter, defaultdict
from math import exp, sqrt, log, log1p
import random
from engine import area, current, mod, key
from scoring import NAMES, PLANETS, active
import clearance
import impact
import planning
import portfolio
import state_value
import financing
import response
import midgame

SCHEMA = 1
SEED_GROUPS = ("R12", "R13", "R14", "R15")
SUPPORT = {
    "High Card": "half stuntman baron shoot_the_moon burnt",
    "Pair": "duo half card_sharp supernova jolly sly",
    "Two Pair": "trousers square mad clever",
    "Three of a Kind": "trio zany wily",
    "Straight": "order runner shortcut four_fingers crazy devious",
    "Flush": "tribe smeared four_fingers droll crafty ancient",
    "Full House": "trio trousers mad",
    "Four of a Kind": "family dna",
    "Straight Flush": "order tribe four_fingers shortcut",
    "Five of a Kind": "family dna",
    "Flush House": "tribe trio trousers",
    "Flush Five": "family tribe dna",
}
SUPPORT = {k: {"j_" + t for t in v.split()} for k, v in SUPPORT.items()}
MULT = set(
    "j_duo j_blackboard j_card_sharp j_seeing_double j_hologram j_constellation j_cavendish j_madness j_ancient j_triboulet j_vampire j_baseball j_lucky_cat j_yorick j_caino j_glass".split()
)
DEVEL = set("j_burnt j_certificate j_space".split())
OFFSET = {
    "High Card": "high",
    "Pair": "pair",
    "Two Pair": "two",
    "Straight": "straight",
    "Flush": "flush",
}
UP = list(
    zip(
        (10, 15, 20, 20, 30, 15, 25, 30, 40, 35, 40, 50),
        (1, 1, 1, 2, 3, 2, 2, 3, 4, 3, 4, 3),
    )
)


def clip(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def dot(w, x):
    return sum(w.get(k, 0.0) * v for k, v in x.items())


def logistic(x):
    return 1 / (1 + exp(-clip(x, -16, 16)))


def soft(v, temp=1.0):
    m = max(v)
    z = [exp(max(-60, (i - m) / temp)) for i in v]
    s = sum(z)
    return [x / s for x in z]


def initial():
    return dict(
        schema=SCHEMA,
        games=0,
        history=0,
        hand_n=0,
        roll_n=0,
        roll_hits=0,
        hand={},
        roll={},
        ha={},
        ra={},
        actor={},
        aa={},
        rewards={},
        counts={},
        observe={},
        decisions=0,
        eval_frozen=True,
        hand_checked=0,
        hand_ce=0.0,
        roll_checked=0,
        roll_error=0.0,
        roll_reference=0.0,
        roll_pre=0.0,
    )


def model(s):
    out = {k: {j: round(v, 6) for j, v in s[k].items()} for k in ("hand", "roll", "actor")}
    if "impact" in s:
        out["impact"] = impact.ready(s["impact"])
    if "plan" in s:
        z = s["plan"]
        out["plan"] = {k: round(v, 6) for k, v in z["w"].items()}
        out["plan"]["base_blend"] = 0.54 if z["checked"] < 500 or z["loss"] <= z["reference"] else 0.12
    if "offers" in s:
        import decision_set

        out["offers"] = decision_set.model(s["offers"])
    if "response" in s:
        out["returns"] = {name: round(value, 7) for name, value in s["response"]["w"].items()}
        out["credit"] = {k: v[:] for k, v in s["response"]["credit"].items()}
    if "financing" in s:
        out["financing"] = financing.digest(s["financing"])
    return out


def inherit(parent):
    # Do not use the evaluation arms to initialize any model. The accumulated
    # optimizer statistics are kept, while this series gets its own counters.
    s = initial()
    for k in (
        "hand",
        "roll",
        "actor",
        "ha",
        "ra",
        "aa",
        "hand_n",
        "roll_n",
        "roll_hits",
        "rewards",
    ):
        s[k] = parent[k]
    s["history"] = parent["history"] + parent["games"]
    from copy import deepcopy

    s["impact"] = deepcopy(parent["impact"])
    s["impact"].update(prior_games=s["impact"]["games"], checked=0, naive=0.0, error=0.0)
    s["plan"] = deepcopy(parent["plan"])
    s["plan"].update(
        history=s["plan"]["games"],
        checked=0,
        loss=0.0,
        reference=0.0,
        top=0,
        base_top=0,
        winning=0,
        winloss=0.0,
        winbase=0.0,
    )
    s["carry_eval"] = dict(n=0, ready=0, new=0.0, base=0.0, demand=0, move=0, price=0)
    s["financing"] = deepcopy(parent["financing"])
    s["financing"].update(
        history=s["financing"]["games"], checked=0, se=0.0, naive=0.0, considered=0, adjusted=0, changed=0
    )
    import decision_set

    s["offers"] = decision_set.initial()
    s["response"] = response.initial()
    prior = deepcopy(parent["response"])
    for name in ("w", "acc", "credit"):
        s["response"][name] = prior[name]
    s["response"]["warm"] = prior["warm"] + prior["checked"]
    s["response"]["prior"] = prior["credit"]["*"][0]
    if s["financing"]["games"] != s["history"]:
        raise ValueError("Missing cost training games")
    if s["plan"]["history"] != s["history"]:
        raise ValueError("Missing plan training games")
    if s["impact"]["games"] != s["history"]:
        raise ValueError("Incomplete recovery of the training partition")
    return s


def report(s):
    return dict(
        schema=SCHEMA,
        prior_training_games=s["history"],
        new_training_games=s["games"],
        share_samples=s["hand_n"],
        roll_samples=s["roll_n"],
        roll_conversions=s["roll_hits"],
        decisions=s["decisions"],
        taken=s["counts"],
        focus=s["observe"],
        learned=model(s),
        checked_rolls=s["roll_checked"],
        refresh_brier=s["roll_error"] / max(1, s["roll_checked"]),
        refresh_reference=s["roll_reference"] / max(1, s["roll_checked"]),
        checked_focus=s["hand_checked"],
        hand_logloss=s["hand_ce"] / max(1, s["hand_checked"]),
    )


def step(w, acc, g, rate, limit=3.0, decay=0.003):
    for k, v in g.items():
        if not v:
            continue
        a = w.get(k, 0.0)
        delta = v - decay * a
        acc[k] = acc.get(k, 1) + delta * delta
        w[k] = clip(a + rate * delta / sqrt(acc[k]), -limit, limit)


def hand_rows(hands, est, keys, ante):
    """Every named hand competes. Projected frequency uses synthetic public draws."""
    names = set(keys)
    freq = est.get("freq", {})
    total = max(1, sum(h.get("played", 0) for h in hands.values()))
    z = []
    for i, n in enumerate(NAMES):
        if n not in hands:
            continue
        h = hands[n]
        played = h.get("played", 0)
        prob = freq.get(n, 0)
        level = h.get("level", 1)
        support = len(names & SUPPORT.get(n, set()))
        ratio = est.get(OFFSET.get(n, ""), 0) / max(1.0, est.get("level", 1))
        v = {
            "bias/" + n: 1.0,
            "observed": sqrt(played / total),
            "freq": sqrt(prob),
            "made": min(1.0, played),
            "playcount": log1p(played) * 0.45,
            "level": log(level),
            "fit": float(min(2, support)),
            "expected": min(2.0, ratio),
            "frequency/" + n: sqrt(prob),
            "level/" + n: log(level) * 0.5,
            "late/" + n: (ante - 4) / 5.0,
            "fit/" + n: min(1, support),
            "pressure": int("j_stuntman" in names and i >= 2),
            "compatible": int("j_half" in names and i in (0, 1, 3)),
        }
        # Exchangeable prior, independent of category name. A learned per-hand intercept corrects it.
        base = 1.40 * sqrt(prob) + 0.55 * log(level) + 0.84 * sqrt(played / total) + 0.32 * support
        z.append((n, base, {k: f for k, f in v.items() if f}))
    return z


def predict_hand(rows, w):
    return soft([base + dot(w, x) for name, base, x in rows])


def train_hands(s, trace, validate=True):
    plays = defaultdict(Counter)
    for t in trace:
        if t["method"] == "play" and t.get("kind") in NAMES and t.get("actual", 0) > 0:
            plays[t["r"]][t["kind"]] += t["actual"]
    for q in trace:
        if q["method"] != "next_round" or not q.get("estimated"):
            continue
        hands = q.get("visible_shop", {}).get("state", {}).get("hands")
        if not hands:
            continue
        played = plays.get(q["r"] + 1)
        if not played:
            continue
        opts = hand_rows(hands, q["estimated"], q["jokers"], q["a"])
        if not opts:
            continue
        p = predict_hand(opts, s["hand"])
        grad = Counter()
        tot = sum(played.values())
        for (n, b, x), v in zip(opts, p):
            y = played.get(n, 0) / tot
            if validate and y:
                s["hand_ce"] -= y * log(max(v, 1e-12))
            for k, f in x.items():
                grad[k] += (y - v) * f
        if validate:
            s["hand_checked"] += 1
        step(s["hand"], s["ha"], grad, 0.091, 4.5, 0.001)
        s["hand_n"] += 1


def roll_features(st, refills):
    cash = st["money"]
    r = st["round"]["reroll_cost"]
    js = area(st, "jokers")
    keys = {key(q) for q in js if active(q)}
    return {
        "bias": 1.0,
        "ante": (st["ante_num"] - 4) / 4.0,
        "fee": clip((r - 5) / 4, -1, 2),
        "again": min(1.0, refills * 0.5),
        "width": st["shop"].get("limit", 2) - 2,
        "short": clip((12 - cash + r) / 10),
        "wealth": clip((cash - r - 18) / 20, -1, 1),
        "free_slot": float(st["jokers"].get("limit", 5) > len(js)),
        "no_mult": float(not keys & MULT),
        "discount": float("v_clearance_sale" in (st.get("used_vouchers") or {})),
        "cashJ": float(bool(keys & {"j_bull", "j_bootstraps"})),
        "cheap": float(r <= 2),
    }


def train_rolls(s, trace, validate=True):
    """A hit is a purchase from that refreshed row before the next reroll or exit."""
    pending = None

    def commit(x, y):
        p = logistic(dot(s["roll"], x))
        if validate:
            rate = (s["roll_hits"] + 1) / (s["roll_n"] + 2)
            s["roll_checked"] += 1
            s["roll_reference"] += (y - rate) ** 2
            s["roll_error"] += (y - p) ** 2
        step(s["roll"], s["ra"], {k: (y - p) * v for k, v in x.items()}, 0.096)
        s["roll_n"] += 1
        s["roll_hits"] += y

    for q in trace:
        if q.get("phase") != "SHOP":
            continue
        m = q["method"]
        if pending and (m in ("reroll", "next_round") or m == "buy" and "card" in q.get("kw", {})):
            commit(pending, int(m == "buy"))
            pending = None
        if m == "reroll" and q.get("visible_shop"):
            v = q["visible_shop"]
            pending = roll_features(v["state"], v["context"].get("refills", 0))


def remember(state, trace, result):
    """Update only after a settled training run. Frozen before/after games never enter here."""
    if "plan" in state:
        planning.train(state["plan"], trace, result, state["hand"])
    train_hands(state, trace)
    train_rolls(state, trace)
    if "impact" in state:
        impact.learn(state["impact"], trace, result)
    if "carry_eval" in state:
        ce = state["carry_eval"]
        for q in trace:
            e = q.get("adapt") or {}
            if e.get("eventual") is None:
                continue
            ce["n"] += 1
            ce["demand"] += int(abs(e.get("invest", 0.0)) > 0.00001)
            ce["move"] += int(q["method"] == "reroll")
            ce["price"] += int(abs(e.get("offer_change", 0.0)) > 0.00001)
            if q["method"] == "next_round" and e.get("reference") is not None:
                ce["ready"] += 1
                ce["new"] += (e["eventual"] - int(result["won"])) ** 2
                ce["base"] += (e["reference"] - int(result["won"])) ** 2
    if "financing" in state:
        financing.learn(state["financing"], trace)
    if "response" in state:
        response.learn(state["response"], trace)
    if "offers" in state:
        import decision_set

        decision_set.learn(state["offers"], trace, result)
    state["games"] += 1
    updates = Counter()
    seen = Counter()
    for q in trace:
        if q["method"] == "next_round" and q.get("focus"):
            k = q["focus"]
            state["observe"][k] = state["observe"].get(k, 0) + 1
        ev = q.get("adapt")
        if not ev or ev["chosen"] != q["method"] and not (ev["chosen"] == "buy" and q["method"] == "sell"):
            continue
        typ = ev["choice"]
        act = ev["chosen"]
        state["decisions"] += 1
        state["counts"][act] = state["counts"].get(act, 0) + 1
        if len(ev["pi"]) < 2 or ev.get("offers"):
            continue
        end = 9 if result["won"] else result["ante"]
        survived = result["won"] or result["rounds"] > q["r"] + 1
        y = (
            0.48 * result["won"]
            + 0.27 * (end >= min(9, q["a"] + 2))
            + 0.15 * (end > q["a"])
            + 0.10 * survived
        )
        bucket = typ + "/" + str(q["a"]) + "/" + str(int(ev["p"] * 4))
        stats = state["rewards"].setdefault(bucket, [0, 0.0])
        mean = (stats[1] + 2 * ev["p"]) / (stats[0] + 5)
        stats[0] += 1
        stats[1] += y
        # On-policy gradient of the logged softmax. Group per family to bound a long run's weight.
        if not ev["explore"]:
            continue
        for name, prob in ev["pi"].items():
            advantage = (y - mean) * (float(name == act) - prob)
            for k, v in ev["features"].items():
                updates[name + "/" + k] += advantage * v
        seen[typ] += 1
    for k in updates:
        updates[k] /= max(
            1.0,
            sqrt(seen["blind" if k.split("/")[0] in ("skip", "select") else "shop"]),
        )
    step(state["actor"], state["aa"], updates, 0.18, 1.4, 0.004)


def rollout_probability(net, s, est, name, target):
    levels = {k: q["level"] for k, q in s["hands"].items()}
    feats = clearance.features(
        s["ante_num"],
        [key(j) for j in area(s, "jokers") if active(j)],
        levels,
        target,
        name,
        est,
    )
    return clearance.probability(net or {}, feats)


def is_product(js):
    keys = {key(c) for c in js if active(c) and not mod(c).get("perishable")}
    return bool(MULT & keys or {"j_photograph", "j_hanging_chad"} <= keys)


def roundstats(s, p, js):
    cash = s["money"]
    return {
        "base": 1.0,
        "risk": 1 - p,
        "a": (s["ante_num"] - 4) / 4,
        "poor": clip((25 - cash) / 18),
        "wealth": clip((cash - 25) / 18),
        "mult": float(not is_product(js)),
        "early": float(s["ante_num"] <= 3),
        "boss": float(s["blinds"]["big"].get("status") in ("SKIPPED", "DEFEATED")),
        "slot": float(s["jokers"]["limit"] > len(js)),
        "rent": float(any(mod(j).get("rental") for j in js)),
    }


class Decisions:
    def __init__(self, w, panel):
        self.w = w
        self.net = w["_decisions"]
        self.panel = panel
        self.explore = w.get("_study", False)
        self.rng = random.Random(w.get("_policy_noise", 0))
        self.cache = None
        self.last = None
        self.focus_info = {}
        self.plan_pick = None
        self.level_note = None
        self.approach = w.get("_approach", 2)
        self.inventory_profile = w.get("_inventory_profile", self.approach)

    def focus(self, s):
        # The board, inventory and public levels are sampled without the draw order.
        js = area(s, "jokers")
        if not s.get("hands") or any(j.get("key") == "HIDDEN" for j in js):
            return
        sig = (
            s["ante_num"],
            s["round_num"],
            s.get("inv_revision", 0),
            s.get("state") == "SHOP",
            tuple((key(j), active(j)) for j in js),
            tuple(s["hands"][n]["level"] for n in NAMES if n in s["hands"]),
        )
        if self.cache != sig:
            estimate = self.panel.sample(s, js)
            choices = hand_rows(s["hands"], estimate, [key(j) for j in js if active(j)], s["ante_num"])
            if not choices:
                return
            shares = predict_hand(choices, self.net["hand"])
            if self.net.get("plan"):
                net = self.net["plan"]
                long = predict_hand(planning.rows(s, estimate, choices), net)
                blend = min(
                    0.85,
                    net.get("base_blend", 0.54)
                    * self.w["future_hand"]
                    * min(1.0, (9 - s["ante_num"]) / 2),
                )
                self.plan_pick = dict(
                    near=choices[shares.index(max(shares))][0],
                    extended=choices[long.index(max(long))][0],
                    mix=round(blend, 4),
                )
                shares = [(1 - blend) * x + blend * y for x, y in zip(shares, long)]
            scores = {}
            for (n, _, _), share in zip(choices, shares):
                h = s["hands"][n]
                dc, dm = UP[NAMES.index(n)]
                gain = log1p(dc / max(1.0, h.get("chips", 1) + 40)) + log1p(
                    dm / max(1.0, h.get("mult", 1) + 10)
                )
                freq = estimate.get("freq", {}).get(n, 0)
                # Blend the learned next-round contribution with an upgrade's marginal value.
                score = (0.78 * share + 0.22 * freq) * (0.6 + gain * self.w["hand_return"])
                scores[n] = round(score, 7)
            scores, self.level_note = response.study(self.w, s, choices, scores)
            self.cache = sig
            self.focus_info = scores
        if self.plan_pick:
            s["_plan_pick"] = self.plan_pick
        if self.level_note:
            s["_level_study"] = self.level_note
        s["_priorities"] = self.focus_info
        s["_learned_focus"] = max(self.focus_info, key=self.focus_info.get)

    def planet_value(self, s, item):
        chosen = next((n for n, k in PLANETS.items() if "c_" + k == item), None)
        if chosen not in s.get("_priorities", {}):
            return None
        import levels

        val = s["_priorities"][chosen]
        top = max(s["_priorities"].values())
        alignment = val / max(0.001, top)
        benefit = (
            levels.lift(self.panel, s, item) if s.get("state") in ("SHOP", "SMODS_BOOSTER_OPENED") else 0
        )
        constellation = any(key(j) == "j_constellation" and active(j) for j in area(s, "jokers"))
        return self.w["planets"] * (
            1.45 + alignment * 8.6 + min(14, 42 * benefit) + 5.5 * constellation + min(3, 5 * val)
        )

    def choose(self, typ, utilities, features, p, temperature, **extra):
        values = {
            k: u
            + clip(
                dot(self.net["actor"], {k + "/" + f: v for f, v in features.items()}),
                -1.7,
                1.7,
            )
            * temperature
            for k, u in utilities.items()
        }
        commit = bool(extra.get("terminal_shop"))
        if commit:
            # Choose a productive action deterministically. Training noise never
            # sends the player out with a usable reroll or a positive offer.
            options = [k for k in values if k != "next_round"] or ["next_round"]
            chosen = max(options, key=values.get)
            pi = {k: float(k == chosen) for k in values}
        else:
            pi = dict(zip(values, soft(list(values.values()), temperature)))
            chosen = (
                self.rng.choices(list(pi), weights=list(pi.values()), k=1)[0]
                if self.explore
                else max(values, key=values.get)
            )
        self.last = dict(
            choice=typ,
            chosen=chosen,
            pi=pi,
            p=p,
            explore=self.explore and not commit,
            features=features,
            value={k: round(v, 4) for k, v in values.items()},
            **extra,
        )
        return chosen

    def skip(self, s, legacy):
        b = current(s)
        typ = b.get("type")
        if typ not in ("SMALL", "BIG"):
            return False
        js = area(s, "jokers")
        a = s["ante_num"]
        name = b.get("tag_name", "")
        # Change only the status of a currently visible blind. Use the displayed next goal.
        nxt = "big" if typ == "SMALL" else "boss"
        target = s["blinds"][nxt]
        stage = target.get("name") or ("Big Blind" if nxt == "big" else "Boss")
        nextgoal = target["score"]
        future = dict(
            s,
            blinds={k: (dict(v, status="SKIPPED") if v is b else v) for k, v in s["blinds"].items()},
        )
        now = self.panel.sample(s, js)
        probability = rollout_probability(self.w.get("_clearance"), s, now, stage, nextgoal)
        projected = self.panel.upcoming(future, js, now)
        # A known adverse boss can require fewer effective hands. Avoid double-counting beneficial modifiers.
        cover = projected / max(1, nextgoal)
        if nxt == "boss":
            chance = self.panel.pass_chance(future, js, now)
            if chance is not None:
                probability = min(chance, probability)
        p = 0.76 * probability + 0.24 * logistic(4.6 * (cover - 0.62))
        q = rollout_probability(self.w.get("_clearance"), s, now, b.get("name", "Small Blind"), b["score"])
        latent = name in (
            "Polychrome Tag",
            "Negative Tag",
            "Rare Tag",
            "Uncommon Tag",
            "Holographic Tag",
            "Foil Tag",
            "Coupon Tag",
            "D6 Tag",
        )
        cash_tag = name in ("Investment Tag", "Economy Tag", "Skip Tag", "Handy Tag", "Garbage Tag")
        if cash_tag and a == 8:
            import closing

            cash_tag = closing.skip_has_money_value(s, name, typ == "SMALL")
        special = name == "Boss Tag" and legacy
        expires = a == 8 and any(
            mod(j).get("perishable") in ((1, 2) if typ == "SMALL" else (1,)) for j in js
        )
        f = roundstats(s, p, js)
        f.update(midgame.features(self.w, s, self.panel, js, p))
        f.update(
            deferred=float(latent),
            small=float(typ == "SMALL"),
            gap=clip(q - p),
            cash_tag=float(cash_tag),
            **{"tag/" + name: 1.0},
        )
        # A first-ante unbuilt hand has no prior shop. Compare opening tags separately.
        if a == 1 and typ == "SMALL":
            edge = (
                1.65
                if legacy
                else (
                    -0.66
                    if name in ("Rare Tag", "Polychrome Tag", "Uncommon Tag", "Economy Tag")
                    else -2.1
                )
            )
            edge -= 0.45 * (1 - p)
        else:
            price = (0.54 if nxt == "big" else 1.12) + (0.38 if latent else 0.0)
            danger = (1 - p) * 3.75 + max(0, q - p) * 2.15 + max(0, 0.91 - cover) * 2.60
            value = 0.34 if latent else 0.04
            if legacy:
                value = 1.55
            if a >= 4 and latent and not legacy and p > 0.96:
                value = 0.62
            if special:
                value = 3.50
            if expires:
                value += 1.2
            if name in ("Orbital Tag", "Juggle Tag") and legacy:
                value += 0.8
            if a < 5 and cash_tag and legacy:
                value += 0.45
            if not legacy and not latent and not cash_tag:
                value -= 1.10
            edge = (
                value * self.w["tag"]
                - price
                - self.w["skip_risk"]
                * danger
                * (0.12 if special or expires else 0.60 if cash_tag else 1.0)
            )
            if latent and a >= 3:
                edge -= 0.38 * float(not is_product(js))
            if not legacy and a <= 2:
                edge -= 1.45
        return (
            self.choose(
                "blind",
                dict(select=0.0, skip=edge),
                f,
                p,
                0.30,
                after=stage,
                need=nextgoal,
                projection=round(projected),
                tag=name,
                prior=bool(legacy),
                covered=round(cover, 3),
            )
            == "skip"
        )

    def budget(self, s, clear, weak, final, keep):
        js = area(s, "jokers")
        if clear is None:
            est = self.panel.sample(s, js)
            p = clearance.at_store(self.w.get("_clearance", {}), s, js, est)
        else:
            p = clear
        a = s["ante_num"]
        risk = clip(1 - p + 0.26 * max(0, 0.95 - weak))
        protected = clip((p - 0.51) / 0.46) * clip(0.39 + 0.72 * weak)
        # Continuous price of liquidity; no binary purchase veto at $25.
        amount = 25 * protected * self.w["cash_floor"] * (1 - 0.13 * max(0, a - 5))
        if final:
            amount = 0.0
        reserve = clip(amount, 0, 30)
        if keep:
            reserve = max(10.0, reserve)
        return p, reserve, risk

    def price(self, s, info, remaining, fee, lost, reason, final):
        p, reserve, risk = info
        if final:
            return 0.0
        # Penalize the incremental shortfall, including the value of lower interest.
        cash = s["money"]
        erosion = max(0.0, reserve - remaining) - max(0.0, reserve - cash)
        liquidity = max(0.0, erosion) + 0.50 * clip((25 - remaining) / 5) * max(0.0, fee)
        cost = (1.25 * liquidity + max(0, lost) * 1.65) * (0.3 + 0.70 * p) * self.w["cash_floor"]
        cost += portfolio.cash_price(self.w, s, remaining, p, final)
        if reason:
            cost *= 0.23 if reason in ("survival", "boss", "income", "free") else 0.40
        return max(0.0, cost)

    def shop(self, s, info, opts, refills, invalid, final, keep, weak, missing, fading):
        from policy import interest, critical
        import closing

        terminal_shop = critical(s)

        p, reserve, risk = info
        cash = s["money"]
        fee = s["round"]["reroll_cost"]
        left = cash - fee
        js = area(s, "jokers")
        a = s["ante_num"]
        f = roundstats(s, p, js)
        stage = midgame.features(self.w, s, self.panel, js, p)
        f.update(stage)
        roll_x = roll_features(s, refills)
        hit = logistic(dot(self.net["roll"], roll_x))
        effect = None
        if self.net.get("impact"):
            effect = impact.forecast(self.net["impact"], impact.features(s, p, weak, refills))
            f.update(
                impact=effect,
                across=clip((25 - left) / 6) * float(cash >= 25),
                emergency=(1 - p) ** 2,
                capacity=clip((left - 5) / 12) * (1 - p),
                free=float(fee == 0),
                rich_safe=p * clip((cash - 30) / 20),
                bargain_only=float(0 < left < 3),
            )
        lost = 0 if terminal_shop else interest(s, cash) - interest(s, left)
        best = max(opts, key=lambda c: c[0]) if opts else None
        utilities = {"next_round": 0.0}
        if best is not None:
            # Originating shop utility is already net of price, interest and rental.
            value = best[0]
            crucial = best[3]["reason"] in (
                "survival",
                "boss",
                "core",
                "income",
                "free",
                "last shop",
            )
            utilities["buy"] = value + (0.85 if crucial else -0.5)
            if effect is not None:
                import market

                item = best[3]["item"]
                f.update(
                    income=float(item in market.FUND),
                    carry=float(item in market.PILLARS),
                    planet=float(item in {"c_" + k for k in PLANETS.values()}),
                    pack=float(item.startswith("p_")),
                    stock=float(item.startswith("j_")),
                    voucher=float(item.startswith("v_")),
                    critical=float(crucial) * (1 - p),
                )
        f.update(
            fee=clip(fee / 9),
            again=clip(refills / 3),
            hit=hit,
            gap=clip((reserve - left) / 12),
            weak=clip(1 - weak),
            fade=float(fading),
            gain=clip((best[0] if best else 0) / 15),
        )
        # Spending the refresh fee must leave a feasible purchase. Free refreshes stay valid.
        # Gold stake rentals and discounted goods can cost just one dollar.
        # Let the policy price a nearly empty wallet rather than ruling it out.
        minimum = 1 if final or effect is not None else 3
        afford = fee == 0 or (left >= max(minimum, 10 if keep else 0))
        follow = 0.0
        price_ahead = 0.0
        response = 1.0 if self.w.get("_cash_profile", self.approach) & 2 else 0.18
        eventual = reference = None
        invest = 0.0
        if state_value.enabled(self.w, s):
            from policy import target_score
            import outlook

            board = self.panel.sample(s, js)
            posted = target_score(s)
            eventual = state_value.probability(self.w, s, js, posted, board)
            if self.w.get("_outlook"):
                reference = outlook.evaluate(self.w["_outlook"], s, js, posted, board)
            f.update(
                trajectory=eventual,
                low_future=clip(0.3 - eventual) * 3,
                will_buy=float(self.inventory_profile & 1),
                future_roll=float(bool(self.inventory_profile & 2)),
            )
        if terminal_shop:
            afford = closing.final_roll(s, fee, keep, weak)
        if (terminal_shop or refills < 11) and "reroll" not in invalid and afford:
            flash = any(key(j) == "j_flash" and active(j) for j in js)
            pressure = clip(1.23 * (1 - p) + 0.49 * max(0.0, 0.95 - weak))
            desire = (
                0.7
                + 5.0 * pressure
                + 1.4 * missing * (a >= 3)
                + 0.9 * fading
                + 0.98 * (a >= 5)
                + 1.7 * flash
            )
            # A hit predicts a purchase, not a win. Survival and future outcome rewards adjust its utility.
            search = (0.30 + 1.80 * hit) * desire * self.w["roll_search"] * self.w["reroll"]
            premium = 0.0 if final else max(0.0, reserve - left) - max(0.0, reserve - cash)
            fee_value = (0.57 * fee + 1.13 * max(0, lost)) * (0.95 - 0.5 * pressure) * self.w["roll_fee"]
            score = search - fee_value - max(0.0, premium) * (0.75 + 0.75 * p) - 0.31 * refills
            score -= 2.25 * clip((9 - left) / 6) * (1 - pressure)
            score += (1.4 if cash >= 34 + fee else 0) + (0.84 if cash >= 29 + fee else 0)
            if a <= 2 and not final and fee > 0:
                score -= 2.4 * clip(1.0 - pressure)
            if effect is not None:
                # The regressor predicts bounded outcome-weighted improvement,
                # not just a purchase. Center against its historical mean.
                delta = clip((effect - 0.1391) * 13.0, -1.45, 3.25)
                score += response * self.w["roll_impact"] * delta
                price_ahead = portfolio.cash_price(self.w, s, left, p, final)
                score -= price_ahead
                f.update(opportunity=price_ahead / 3.7, response=response)
                if 0 < left < 3 and not final:
                    score -= self.w["roll_fee"] * (3 - left) * (0.5 + 1.2 * p)
                # A fee that still leaves interest intact should not dominate
                # estimated survival when the impending blind is dangerous.
                score += response * self.w["liquid_risk"] * (1 - p) * clip((left - 8) / 11) * 2.0
            invest = state_value.demand(self.w, s, eventual, p, fee, left)
            score += invest
            if fee == 0:
                score = max(score, 2.55)
            if final:
                score = max(score, 2.4 if left >= 4 else 0.8)
            if terminal_shop:
                score -= 42 * closing.lost_strength(s, left, self.panel, keep)
            if stage and fee > 0:
                extra = 1.35 * stage["spare_cash"] + 1.80 * stage["low_margin"]
                score += self.w["gate_search"] * extra / (1 + 0.65 * refills)
            utilities["reroll"] = score
            # A refresh replaces the displayed cards. Buying first can preserve
            # a good offer and the option to search again. Discount this option:
            # performing the purchase may change the need to refresh entirely.
            # Vouchers and unopened boosters survive the refresh.
            if effect is not None and best and "card" in best[1] and "after" in best[3]:
                after_fee = best[3]["after"] - fee
                surplus = after_fee - max(minimum, 10 if keep else 0)
                both = clip((surplus + 1) / max(5.0, fee + 2.0))
                solid = clip(best[0] / 10.0)
                f.update(followup=both, replaces=solid * both)
                follow = 0.62 * self.w["follow_roll"] * max(0.0, score) * both * solid
                utilities["buy"] += follow
        action = self.choose(
            "shop",
            utilities,
            f,
            p,
            0.46,
            cash=cash,
            reserve=round(reserve, 2),
            terminal_shop=terminal_shop,
            fee=fee,
            hit=round(hit, 4),
            impact=round(effect, 5) if effect is not None else None,
            weak=round(weak, 5),
            follow=round(follow, 4),
            eventual=round(eventual, 6) if eventual is not None else None,
            reference=round(reference, 6) if reference is not None else None,
            invest=round(invest, 5),
            offer_change=best[3].get("value_change", 0.0) if best else 0.0,
            price_ahead=round(price_ahead, 4),
            profile=self.approach,
            standard=s.get("_early_standard"),
            lost=lost,
            offer=best[3]["item"] if best else None,
        )
        return action
