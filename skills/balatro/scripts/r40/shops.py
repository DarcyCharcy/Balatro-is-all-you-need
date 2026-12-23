"""Inspect or score Red Deck, Gold Stake shops with the frozen R40 P0 model."""

import argparse
import json
import sys
from pathlib import Path

from observation40 import read_state
from paths40 import (
    MODELS,
    REFERENCE,
    ROOT,
    canonical,
    digest,
    load,
    reference_weights,
    sha,
    use_reference,
)

FILES = {"cases.json.gz", "example.json"} | {
    "checkpoint/" + name
    for name in (
        "p0.json",
        "g2.pt",
        "valueA.pt",
        "valueB.pt",
        "pools35.json.gz",
        "calibration34.json",
    )
}


def manifest():
    info = load(ROOT / "manifest.json")
    if info["series"] != "R40" or info["variant"] != "P0" or set(info["sha256"]) != FILES:
        raise ValueError("Incomplete R40 manifest")
    for name, expected in info["sha256"].items():
        if digest(ROOT / name) != expected:
            raise ValueError(f"Checksum mismatch for {name}")
    if digest(REFERENCE) != info["r25_sha256"]:
        raise ValueError("The R25 reference file changed")
    return info


def solver():
    import native40

    native40.check()
    if sys.version_info < (3, 11):
        raise ValueError("Use Python 3.11 or later for neural scoring")
    from backbone38 import deterministic
    from player40 import Solver

    deterministic(4040, 1)
    return Solver(), load(MODELS / "p0.json")


def report(cash, plans, scores, choice, counts, guard):
    def describe(i):
        p = plans[i]
        # A planned swap requires two steps. Recheck the offer after the sale.
        return dict(p, cash_after_plan=cash + p.get("credit", 0) - p["cost"], utility=scores[i])

    return dict(
        reference=plans[0],
        choice=describe(choice),
        changed=bool(choice),
        guard=guard or None,
        nodes=counts[0],
        simulations=counts[1],
        ranked=[describe(i) for i in sorted(range(len(plans)), key=scores.__getitem__, reverse=True)],
    )


def case(number, prompt=None, rescore=False):
    data = load(ROOT / "cases.json.gz")
    if str(number) not in data:
        raise ValueError("Try group " + ", ".join(sorted(data, key=int)))
    entry = data[str(number)]
    state, plans = entry["state"], entry["plans"]
    if prompt:
        # Remove candidate order as well as the answer and the final results.
        return dict(
            group=number,
            question=("你会选哪一步？" if prompt == "zh" else "What would you do next?"),
            state=state,
            options=sorted(plans, key=canonical),
        )
    details = report(
        state["money"], plans, entry["scores"], entry["accepted"], entry["counts"], entry["guard"]
    )
    output = dict(
        group=number,
        mode="recorded",
        ante=state["ante_num"],
        cash=state["money"],
        **details,
        final_results=entry["outcomes"],
    )
    if rescore:
        net, spec = solver()
        out = net.infer(state, plans, spec)
        error = max(abs(x - y) for x, y in zip(out["scores"], entry["scores"], strict=True))
        if (
            out["accepted"] != entry["accepted"]
            or out["search"] != entry["counts"]
            or out["guard"] != entry["guard"]
            or error > 1e-5
        ):
            raise ValueError("Rescored choice or utility differs from the recording")
        output.update(
            mode="rescored",
            max_error=error,
            feature_match=out["f"] == entry["features"],
            q_match=sha(canonical(out["q"])) == entry["q_digest"],
            summary_match=sha(canonical(out["summary"])) == entry["summary_digest"],
        )
    return output


def fresh(state):
    net, spec = solver()
    import player40
    import public_shop

    actor = player40.factory(net, spec)(reference_weights())
    state = public_shop.restore({"state": state, "context": {}}, actor)
    action, params, info = actor.next(state)
    block = info.get("r40")
    output = dict(
        mode="fresh",
        controller="R40" if block else "R25",
        action=action,
        parameters=params,
        ante=state["ante_num"],
        cash=state["money"],
    )
    if block:
        output.update(
            report(
                state["money"],
                block["plans"],
                block["scores"],
                block["accepted"],
                block["search"],
                block["guard"],
            )
        )
    return output


def run(args):
    info = manifest()
    if args.cmd == "info":
        return info
    use_reference()
    if args.cmd == "case":
        return case(args.group, args.prompt, args.rescore)
    if args.cmd == "shop":
        return fresh(read_state(args.state, args.cash))
    import native40

    if args.cmd == "build":
        return {"built": native40.build()}
    native40.check()
    from fixtures40 import check

    tests = check()
    return dict(passed=len(tests), tests=tests)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info", help="Check packaged data and show the benchmark")
    example = sub.add_parser("case", help="Inspect a recorded decision")
    example.add_argument("group", type=int, help="Group number from the list in info")
    mode = example.add_mutually_exclusive_group()
    mode.add_argument(
        "--prompt", choices=("en", "zh"), help="Show only the question, visible state and options"
    )
    mode.add_argument(
        "--rescore", action="store_true", help="Run the frozen models on the recorded candidate set"
    )
    sub.add_parser("build", help="Compile the C++17 helpers locally")
    sub.add_parser("self-test", help="Run nine score fixtures against the local build")
    shop = sub.add_parser("shop", help="Evaluate one visible shop with a fresh actor")
    shop.add_argument("--state", type=Path, help="Visible shop JSON, defaults to example.json")
    shop.add_argument("--cash", type=int, help="Change starting cash for this decision only")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run in normal Python mode with checks enabled")
    try:
        print(json.dumps(run(args), ensure_ascii=False, allow_nan=False, indent=2))
    except ModuleNotFoundError as ex:
        parser.error(
            f"{ex}. For neural scoring, install scripts/r40/requirements.txt in a Python 3.11+ environment."
        )
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, IndexError, RecursionError) as ex:
        parser.error(str(ex))


if __name__ == "__main__":
    main()
