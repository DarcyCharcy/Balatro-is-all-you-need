"""Nine deterministic R34 score fixtures, independent of any game session."""

import copy

import runout
from chance35 import pack_joker
from inventory import plain
from scenarios import base
from sim34 import D, kernel, prep_scene


def score_fixture(s):
    h, rest, name, target = prep_scene(s, "boss")
    plan = runout.Plan(h, rest)
    reps = 24
    buf = (D * (6 * reps))()
    result = kernel(
        plan.cfg,
        plan.cards,
        plan.last,
        plan.tables,
        plan.growth,
        h.n + len(rest),
        h.hl,
        h.dl,
        plan.mode,
        reps,
        107,
        target,
        0,
        buf,
    )
    assert result == reps
    return set(buf[3::6]), set(buf[4::6])


def check():
    start = base(1, (300, 450, 600), 5, "SHOP")
    start["hands"] = {
        k: dict(v, level=1, played=0, played_this_round=0) for k, v in start["hands"].items()
    }
    start["ante_num"] = 1
    start["round_num"] = 1

    def example(name="Big Blind", joker=(), glass=False, mult=False, red=False):
        st = copy.deepcopy(start)
        st["jokers"] = dict(limit=5, cards=[pack_joker(k, {}) for k in joker])
        st["used_vouchers"] = {}
        cards = [plain(k, "H") for k in "2458K"]
        if glass:
            cards[4]["modifier"]["enhancement"] = "GLASS"
        if mult:
            cards[0]["modifier"]["enhancement"] = "MULT"
        if red:
            cards[4]["modifier"]["seal"] = "RED"
        st["composition"] = cards
        st["pillar_marks"] = []
        st["blinds"]["boss"] = dict(score=1000000, name=name, status="UPCOMING", type="BOSS")
        return st

    checks = [
        ("flush", {}, 64 * 4),
        ("multi", dict(mult=True), 64 * 8),
        ("glass", dict(glass=True), 64 * 8),
        ("ordered", dict(glass=True, mult=True), 64 * 16),
        ("red_glass", dict(glass=True, mult=True, red=True), 74 * 32),
        ("add_then_product", dict(joker=("j_cavendish", "j_joker")), 64 * 24),
        ("all", dict(joker=("j_cavendish", "j_joker"), glass=True, mult=True, red=True), 74 * 108),
        ("debuff", dict(name="The Head", glass=True, mult=True, red=True), 35 * 4),
        ("flint", dict(name="The Flint"), 47 * 2),
    ]
    results = []
    for label, kw, expected in checks:
        scores, kinds = score_fixture(example(**kw))
        results.append(
            dict(
                test=label,
                scores=sorted(scores),
                expected=expected,
                success=scores == {expected} and kinds == {5},
            )
        )
    assert all(q["success"] for q in results)
    return results
