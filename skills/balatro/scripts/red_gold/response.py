"""Features shared by offline fitting and prospective game-by-game updates."""

from math import sqrt, log1p, exp


def signals(choices, synthetic, ante, source):
    prep = []
    for name, base, observed in choices:
        available, top, first, third, gain1, gain3 = synthetic.get(name, (0.0,) * 6)
        lead = (8 - ante) / 7
        profile = {
            "legal": sqrt(available),
            "best": sqrt(top),
            "first": sqrt(first),
            "third": sqrt(third),
            "one": log1p(10 * gain1),
            "three": log1p(10 * gain3),
            "solid": sqrt(available) * (1 - lead),
            "enabled": source * sqrt(available),
            "extra": sqrt(third) * lead,
            "opened": gain1 * lead,
            "planets": gain3 * source,
            "repeat": sqrt(available) * observed.get("observed", 0),
            "stick": observed.get("level", 0) * source,
            "earlier": observed.get("observed", 0) * lead,
            "skill/" + name: sqrt(first),
            "reliable/" + name: sqrt(available),
            "source/" + name: float(source),
            "grow/" + name: log1p(6 * gain3),
        }
        profile.update(observed)
        prep.append((name, {k: x for k, x in profile.items() if x}))
    return prep


def predict(w, choices):
    logits = {n: sum(w.get(k, 0.0) * v for k, v in xs.items()) for n, xs in choices}
    best = max(logits.values())
    p = {n: exp(z - best) for n, z in logits.items()}
    total = sum(p.values())
    return {name: v / total for name, v in p.items()}


def mix(base, p, sim, ante, source, w):
    """Both margins and realised credit are compared on a common share scale."""
    cnt = sum(base.values())
    nrm = {n: v / max(1e-10, cnt) for n, v in base.items()}
    horizon = min(1.0, (8 - ante) / 4)
    stacks = min(0.92, max(0.08, (0.44 + 0.30 * int(source)) * horizon * w.get("stacked_levels", 1.0)))
    gain = {n: (1 - stacks) * vals[4] + stacks * vals[5] for n, vals in sim.items()}
    mass = sum(gain.values())
    if mass <= 0:
        return base.copy()
    share = min(0.92, max(0.0, (0.58 + 0.24 * horizon) * w.get("level_response", 1.0)))
    cred = min(1.0, max(0.0, 0.62 * w.get("level_feedback", 1.0)))
    r = {
        n: share * (cred * p.get(n, 0) + (1 - cred) * gain.get(n, 0) / mass) + (1 - share) * x
        for n, x in nrm.items()
    }
    return {n: round(v * cnt, 7) for n, v in r.items()}


def initial():
    from response_prior import COEFFICIENTS, PROFILE
    from credit_prior import COUNTS

    return dict(
        w=COEFFICIENTS.copy(),
        acc={},
        credit={k: v[:] for k, v in COUNTS.items()},
        warm=sum(PROFILE.values()),
        prior=COUNTS["*"][0],
        games=0,
        checked=0,
        boards=0,
        base=0.0,
        new=0.0,
        best=0.0,
        planned=0,
        compared=0,
        changes=0,
        blue=0,
        credited=0,
        risk=0.0,
        naive=0.0,
    )


def report(m):
    return {k: v for k, v in m.items() if k not in ("w", "acc", "credit")}


def study(w, s, choices, original):
    from engine import area, key
    from scoring import active
    import repeatability
    import planet_credit

    policy = w["_decisions"]
    profile = w.get("_approach", 0)
    if s["ante_num"] > 7 or not policy.get("returns"):
        return original, None
    synthetic = repeatability.features(s, w)
    ownership = planet_credit.available(s) > 0
    source = (
        ownership
        or "v_telescope" in (s.get("used_vouchers") or {})
        or any(active(j) and key(j) in {"j_burnt", "j_space", "j_certificate"} for j in area(s, "jokers"))
    )
    adjusted = original
    if synthetic:
        observed = signals(choices, synthetic, s["ante_num"], source)
        prediction = predict(policy["returns"], observed)
        adjusted = mix(original, prediction, synthetic, s["ante_num"], source, w)
    proposed = adjusted if profile & 1 else original
    credit = planet_credit.estimate(policy["credit"], s, original)
    if profile & 2 and credit:
        proposed = planet_credit.merge(proposed, credit, s["ante_num"], w["seal_response"])
    def take(x):
        return max(x, key=x.get)
    chosen = take(proposed)
    note = dict(
        baseline=take(original),
        growth=take(adjusted),
        chosen=chosen,
        profile=profile,
        synthetic=synthetic,
        source=source,
        credit=credit.get(chosen),
        base_credit=credit.get(take(original)),
    )
    return proposed, note


def learn(m, trace):
    """Feedback is joined only when a training game has ended."""
    from collections import defaultdict
    from adaptive import hand_rows, step
    from policy import START
    import planet_credit
    import repeatability

    m["games"] += 1
    dealt = defaultdict(list)
    for z in trace:
        if z["method"] == "play":
            dealt[z["r"]].append(z)
    for q in trace:
        info = q.get("level_study")
        if q["method"] != "next_round" or not info or not q.get("visible_shop"):
            continue
        m["planned"] += 1
        m["changes"] += int(info["baseline"] != info["chosen"])
        if not info.get("synthetic"):
            continue
        m["compared"] += 1
        s = q["visible_shop"]["state"]
        sample = repeatability.label(s, START, sum((dealt[q["r"] + j] for j in (1, 2, 3)), []))
        if not sample:
            continue
        n, targets = sample
        total = sum(targets.values())
        if not total:
            continue
        m["checked"] += 1
        m["boards"] += n
        m["base"] += targets.get(info["baseline"], 0.0)
        m["new"] += targets.get(info["growth"], 0.0)
        m["best"] += max(targets.values())
        choices = hand_rows(s["hands"], q["estimated"], q["jokers"], q["a"])
        if not choices:
            continue
        observed = signals(choices, info["synthetic"], q["a"], info["source"])
        pred = predict(m["w"], observed)
        grad = defaultdict(float)
        for name, x in observed:
            error = (targets.get(name, 0) / total - pred[name]) * sqrt(min(8, n) / 5)
            for k, feature in x.items():
                grad[k] += error * feature
        step(m["w"], m["acc"], grad, 0.029, 4.8, 0.00025)
    for q, ctx, y, held in planet_credit.receipts(trace):
        info = q.get("level_study") or {}
        pred = info.get("credit")
        if pred is None:
            continue
        ref = planet_credit.risk(m["credit"], ctx[:2])
        m["blue"] += 1
        m["credited"] += int(y)
        m["risk"] += (pred - y) ** 2
        m["naive"] += (ref - y) ** 2
        planet_credit.update(m["credit"], ctx, y)
