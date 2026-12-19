"""Learn which scoring hands can contribute repeatedly over the next three rounds.

Only current information enters features. At training time a settled trace teaches
the fraction of a blind's target actually supplied by each category, so overkill on
one exceptional hand cannot dominate three consistent hands. Verified victories
and reaching later antes raise the importance of the example, not its feature set.
"""

from collections import Counter, defaultdict
from math import log, sqrt
from engine import area, mod, key
from scoring import active


def initial(w):
    return dict(
        w=dict(w),
        acc={},
        games=0,
        history=0,
        n=0,
        checked=0,
        loss=0.0,
        reference=0.0,
        top=0,
        base_top=0,
        winning=0,
        winloss=0.0,
        winbase=0.0,
    )


def rows(state, estimate, opts):
    blue = sum(mod(c).get("seal") == "BLUE" for c in state.get("composition", []))
    js = {key(j) for j in area(state, "jokers") if active(j)}
    source = min(
        1,
        blue
        + int("v_telescope" in (state.get("used_vouchers") or {}))
        + int(bool(js & {"j_burnt", "j_certificate", "j_space"})),
    )
    short = int(bool(js & {"j_burglar", "j_stuntman", "j_half"}))
    ahead = (8 - state["ante_num"]) / 7.0
    volume = max(1, sum(h.get("played", 0) for h in state["hands"].values()))
    peak = max([1] + [h.get("level", 1) for h in state["hands"].values()])
    result = []
    for n, b, features in opts:
        h = state["hands"][n]
        x = features.copy()
        portion = sqrt(h.get("played", 0) / volume)
        freq = sqrt(estimate.get("freq", {}).get(n, 0))
        late = h.get("level", 1) / peak
        x.update(
            {
                "support3/" + n: source,
                "restricted/" + n: short,
                "repeated/" + n: portion,
                "level3/" + n: late if peak > 1 else 0,
                "trend3": late * ahead,
                "played3": portion * ahead,
                "now3": freq * ahead,
                "near3": freq * (1 - ahead),
                "reward3": portion * source,
                "repeat3": portion * freq,
                "resources3": source * freq,
            }
        )
        result.append((n, b, {k: v for k, v in x.items() if v}))
    return result


def objectives(trace):
    got = defaultdict(Counter)
    for t in trace:
        if t["method"] != "play" or not t.get("target") or not t.get("kind") or t.get("actual", 0) <= 0:
            continue
        before = t["end_score"] - t["actual"]
        gain = min(t["actual"], max(0, t["target"] - before))
        got[t["r"]][t["kind"]] += gain / t["target"]
    for q in trace:
        if q["method"] != "next_round" or not q.get("visible_shop") or not q.get("estimated"):
            continue
        shares = Counter()
        for k, rate in ((1, 1.0), (2, 0.88), (3, 0.76)):
            for name, portion in got.get(q["r"] + k, {}).items():
                shares[name] += portion * rate
        total = sum(shares.values())
        if total > 0:
            yield q, {k: v / total for k, v in shares.items()}, total


def train(s, trace, result, reference=None, update=True):
    from adaptive import hand_rows, predict_hand, step

    for q, y, quality in objectives(trace):
        now = q["visible_shop"]["state"]
        opts = hand_rows(now["hands"], q["estimated"], q["jokers"], q["a"])
        if not opts:
            continue
        choices = rows(now, q["estimated"], opts)
        ps = predict_hand(choices, s["w"])
        if reference is not None:
            p0 = predict_hand(opts, reference)

            def check(probs):
                score = -sum(y.get(n, 0) * log(max(v, 1e-10)) for (n, _, _), v in zip(choices, probs))
                pick = choices[max(range(len(probs)), key=probs.__getitem__)][0]
                return score, int(y.get(pick, 0) == max(y.values()))

            ce, top = check(ps)
            ce0, ref = check(p0)
            s["checked"] += 1
            s["loss"] += ce
            s["reference"] += ce0
            s["top"] += top
            s["base_top"] += ref
            if result["won"]:
                s["winning"] += 1
                s["winloss"] += ce
                s["winbase"] += ce0
        if update:
            # Reward a direction with repeatable scores on completed runs.
            # A loss with a tiny fraction of the target remains a weak signal.
            wt = (
                0.48
                + 0.36 * min(1, quality / 1.7)
                + 0.30 * (result["ante"] > q["a"])
                + 0.85 * result["won"]
            )
            grad = Counter()
            for (name, _, x), p in zip(choices, ps):
                delta = (y.get(name, 0) - p) * wt
                for k, f in x.items():
                    grad[k] += f * delta
            step(s["w"], s["acc"], grad, 0.072, 4.5, 0.0019)
            s["n"] += 1
    if update:
        s["games"] += 1


def summary(s):
    n = max(1, s["checked"])
    g = max(1, s["winning"])
    return dict(
        games=s["games"],
        history=s["history"],
        samples=s["n"],
        tested=s["checked"],
        loss=s["loss"] / n,
        reference=s["reference"] / n,
        top=s["top"] / n,
        base_top=s["base_top"] / n,
        winning=s["winning"],
        win_loss=s["winloss"] / g,
        win_base=s["winbase"] / g,
    )
