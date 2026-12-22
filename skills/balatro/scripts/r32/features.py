"""Compute 62 public features per shortlisted action, including four scoring probes."""

import functools
import math

import distribution
import engine
import panel
import policy
import scoring
from baseline import weights


def clip(u, lo=-1, hi=1):
    return min(hi, max(lo, float(u)))


def context(t):
    vec = next((x[:12] if x[0] else x[12:24] for x in t["x"] if x[0] or x[12]), None)
    assert vec and len(vec) == 12
    money = t["cash"]
    return [
        *vec,
        clip((money - 25) / 10),
        float(money >= 25),
        clip(money / 50),
        float(money <= 10),
        float(money % 5) / 4,
        clip(t["r"] / 18),
        clip(t["a"] / 6),
    ]


def encode(t, i):
    x = t["x"][i]
    opt = t["candidates"][i]
    m = t["cash"]
    after, ic, rent, carry = t["budget"][i]
    # Neither outcomes, seeds nor the identity of the reference action are used as inputs.
    s = context(t)
    a = (
        [float(opt == q) for q in ("buy", "reroll", "next_round")]
        + x[24:45]
        + [
            clip(after / 50),
            clip((after - 25) / 10),
            float(after >= 25),
            float(after < 10),
            clip(carry / 40),
            clip((m - after) / 8),
            clip((min(m, 25) - min(after, 25)) / 8),
            clip((after % 5) / 4),
            clip(ic / 3),
            clip(rent / 3),
            float(m >= 25 and after < 25 and opt == "reroll"),
        ]
    )
    assert len(s) == 19 and len(a) == 35 and all(math.isfinite(x) for x in s + a)
    return [round(float(z), 7) for z in s + a]


PROBES = [panel.PROBES[i] for i in (2, 0, 4, 8)]


@functools.lru_cache(None)
def frozen():
    return weights()


def scores(state, jokers, money):
    blind = next(
        (
            state["blinds"][i]
            for i in ("small", "big", "boss")
            if state["blinds"][i]["status"] not in ("DEFEATED", "SKIPPED")
        ),
        state["blinds"]["boss"],
    )
    target = max(1, blind["score"])
    name = blind["name"]
    scene = dict(state, money=money, jokers=dict(cards=jokers, limit=state["jokers"]["limit"]))
    order = policy.reorder(scene, frozen())
    scene.update(
        jokers=dict(cards=[jokers[i] for i in order], limit=state["jokers"]["limit"]),
        blinds=dict(small=dict(score=target, name=name, status="CURRENT")),
        hands={k: dict(d, played_this_round=0) for k, d in state["hands"].items()},
    )
    ks = scoring.jnames(scene)
    vk = scene.get("used_vouchers") or {}
    hands = (
        1 if name == "The Needle" else 4 + int("v_grabber" in vk) + int("v_nacho_tong" in vk)
    ) + ks.count("j_burglar") * 3
    scene.update(
        round=dict(
            hands_left=hands,
            hands_played=0,
            discards_left=0 if name == "The Water" or "j_burglar" in ks else 2,
            chips=0,
        ),
        deck_left=44,
    )
    result = []
    for board, width in PROBES:
        cs = distribution.effects(panel.fake(board), name, ks)
        scene.update(hand={"cards": cs})
        h = scoring.Hand(scene)
        ix = tuple(range(width))
        kind, sc = h.classify(ix)
        value = h.best(ix, kind, sc)[0] if h.legal(ix, kind) else 0
        result.append(max(1.0, float(value) * hands) / target)
    return result


def vectorize(t, state):
    js = engine.area(state, "jokers")
    assert all(c["key"] != "HIDDEN" for c in js) and state["money"] == t["cash"]
    baseline = scores(state, js, t["cash"])
    out = []
    for i, (key, cmd) in enumerate(zip(t["candidates"], t["commands"], strict=True)):
        money = t["budget"][i][0]
        after = list(js)
        if key == "buy":
            if cmd[0] == "sell":
                after.pop(cmd[1]["joker"])
            choices = engine.area(state, "shop")
            if "card" in cmd[1]:
                item = choices[cmd[1]["card"]]
                assert item["key"] == t["offer"]
            else:
                item = next((c for c in choices if c["key"] == t["offer"]), None)
            if item and item["key"].startswith("j_") and item["key"] != "HIDDEN":
                after.append(item)
        b = baseline if after == js and money == t["cash"] else scores(state, after, money)
        extra = [clip(math.log2(u) / 4) for u in b] + [
            clip(math.log2(u / v) / 2) for u, v in zip(b, baseline)
        ]
        x = encode(t, i) + [round(v, 7) for v in extra]
        assert len(x) == 62 and all(math.isfinite(v) for v in x)
        out.append(x)
    return out
