"""Run by compare.py in each isolated policy directory."""

import sys
import json


def probe(label, cash):
    import advise
    from policy import START

    original, _ = advise.checkpoint()
    weights = {**START, **original}
    if label in ("R23", "R24"):
        import earnings

        weights["_yield_trial"] = 1
        weights["_decisions"]["payout"] = earnings.model(earnings.initial())
    if label == "R24":
        import refresh_edge

        weights["_edge_trial"] = 1
        weights["_decisions"]["edge"] = refresh_edge.model(refresh_edge.initial())
    out = advise.shop(weights, cash)
    out.pop("policy")
    return dict(
        code=label,
        checkpoint="R22 update 53",
        preview=label != "R22",
        defaulted_scalars=sorted(set(START) - set(original)),
        **out,
    )


if __name__ == "__main__":
    print(json.dumps(probe(sys.argv[1], int(sys.argv[2]))))
