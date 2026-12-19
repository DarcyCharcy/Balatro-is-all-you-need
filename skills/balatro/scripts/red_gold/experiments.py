"""Small blocked trials for choices with a discontinuous change in policy.

All assigned outcomes count even if no suitable store was seen. The two
decision rules are assigned with equal probability, separately from the
opening and the perturbations of continuous weights. Holdout games never
change these counts.
"""

from math import sqrt

OPTIONS = ("reserve_first", "look_for_engine")


def initial():
    return dict(
        block=[],
        cells={
            str(i): dict(n=0, reward=0.0, squared=0.0, ante=0, wins=0, a3=0, cash=0.0, rich=0)
            for i in range(4)
        },
    )


def assign(s, rng):
    if not s["block"]:
        s["block"] = [0, 1, 2, 3]
        rng.shuffle(s["block"])
    return s["block"].pop()


def options(index):
    return {key: bool(index & (1 << i)) for i, key in enumerate(OPTIONS)}


def record(s, index, result, trace):
    first = next((q for q in trace if q["method"] == "next_round" and q["a"] == 3), None)
    funds = first["money"] if first else 0
    wealth = max(0, min(1, funds / 25))
    # Win has the largest contribution. Blind progress is informative even
    # when early wins are sparse. There is no reward for cycling attempts.
    progress = max(0, min(1, (result["ante"] - 1) / 7))
    win = int(bool(result["won"]))
    value = 0.51 * win + 0.41 * progress + 0.08 * wealth
    row = s["cells"][str(index)]
    for k, v in dict(
        n=1,
        reward=value,
        squared=value**2,
        ante=result["ante"],
        wins=win,
        a3=int(first is not None),
        cash=funds,
        rich=int(funds >= 25),
    ).items():
        row[k] += v


def summarise(rows):
    c = {k: sum(r[k] for r in rows) for k in rows[0]}
    n = max(1, c["n"])
    avg = c["reward"] / n
    return dict(
        n=c["n"],
        wins=c["wins"],
        ante=c["ante"] / n,
        rich=c["rich"],
        reached=c["a3"],
        cash=c["cash"] / max(c["a3"], 1),
        reward=avg,
        variance=max(0, c["squared"] - n * avg**2) / max(1, n - 1),
    )


def results(s):
    data = {}
    for name in OPTIONS:
        off, on = [
            summarise([r for i, r in s["cells"].items() if options(int(i))[name] == b]) for b in (False, True)
        ]
        sd = sqrt(on["variance"] / max(1, on["n"]) + off["variance"] / max(1, off["n"]))
        advantage = on["reward"] - off["reward"]
        # Avoid adopting a change from a handful of lucky early runs.
        adopt = (
            min(on["n"], off["n"]) >= 64 and advantage > max(0.01, 0.8 * sd) and on["wins"] + 1 >= off["wins"]
        )
        data[name] = dict(control=off, trial=on, advantage=advantage, se=sd, adopt=adopt)
    return data


def greedy(s):
    d = results(s)
    return sum((1 << i) for i, k in enumerate(OPTIONS) if d[k]["adopt"])
