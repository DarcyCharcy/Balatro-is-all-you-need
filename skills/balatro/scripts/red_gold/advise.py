"""Run one R22 decision from visible inputs, offline and without a game."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

import native
import scenarios

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parents[1] / "references" / "r22-results.json"


def checkpoint():
    meta = json.loads(RESULTS.read_text(encoding="utf-8"))
    payload = (HERE / "r22.json").read_bytes()
    if hashlib.sha256(payload).hexdigest() != meta["file_sha256"]:
        raise ValueError("Checkpoint digest mismatch. Extract a fresh copy of the complete skill.")
    weights = json.loads(payload)
    if weights["_study"] or weights["_policy_noise"] != 0:
        raise ValueError("Expected a frozen checkpoint with exploration disabled.")
    return weights, meta


def predict(weights, state):
    if not native.library().is_file():
        raise RuntimeError(
            "Build the optional helper first with 'python3 advise.py build' in this directory."
        )
    from power import Actor

    actor = Actor(weights)
    method, params, detail = actor.next(state)
    return actor, method, params, detail


def opening(weights, cards):
    codes = [code.upper() for code in cards]
    state = scenarios.opening(codes)
    _, method, params, detail = predict(weights, state)
    chosen = params["cards"]
    result = dict(
        scenario="opening",
        target=state["blinds"]["small"]["score"],
        hand=codes,
        action=method,
        positions=[n + 1 for n in chosen],
        cards=[codes[n] for n in chosen],
        keep=[c for n, c in enumerate(codes) if n not in chosen],
    )
    if method == "play":
        result.update(hand_type=detail["kind"], estimated_score=detail["score"])
    elif method == "discard":
        if "reason" in detail:
            result["reason"] = detail["reason"]
        if detail.get("reason") == "opening clear":
            result["sample_mean_score"] = detail["expected"]
            result["sample_clear_fraction"] = detail["clear"]
    return result


def shop(weights, cash, all_offers=False):
    state = scenarios.shop(cash)
    if all_offers:
        weights = dict(weights, _market_trial=1)
    actor, method, params, _ = predict(weights, state)
    result = dict(
        scenario="shop",
        cash=cash,
        offers=dict(scenarios.OFFERS),
        reroll_cost=5,
        policy="all-offers override" if all_offers else "frozen",
        action=method,
    )
    if method == "buy":
        name, price = scenarios.OFFERS[params["card"]]
        result.update(item=name, cost=price, remaining=cash - price)
    if method == "reroll":
        result.update(cost=5, remaining=cash - 5)
    if actor.traces and actor.traces[-1].get("reason"):
        result["reason"] = actor.traces[-1]["reason"]
    decision = actor.adaptive.last or {}
    if decision.get("offers"):
        result["options_compared"] = decision["offers"]["n"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_subparsers(dest="command", required=True)
    command.add_parser("info", help="Verify the checkpoint and display its structure. No compiler needed.")
    command.add_parser("build", help="Build the C++17 sampler locally with c++.")
    hand = command.add_parser("opening", help="First Small Blind, standard Red Deck, Gold Stake.")
    hand.add_argument("cards", nargs="*", help="Eight unique rank+suit codes, or omit for the example.")
    store = command.add_parser("shop", help="Fixed synthetic Ante 4 shop.")
    store.add_argument("--cash", type=int, default=34)
    store.add_argument(
        "--all-offers", action="store_true", help="Opt into the alternative R22 shop branch."
    )
    args = parser.parse_args()
    try:
        if args.command == "build":
            print("Built", native.build().name)
            return
        weights, meta = checkpoint()
        data = dict(series=meta["series"], snapshot_update=meta["snapshot_update"])
        if args.command == "info":
            data.update(
                sha256=meta["file_sha256"],
                scalar_count=sum(not k.startswith("_") for k in weights),
                decision_entries={k: len(v) for k, v in weights["_decisions"].items()},
                market_trial=weights["_market_trial"],
                sampler_built=native.library().is_file(),
            )
        elif args.command == "opening":
            data.update(opening(weights, args.cards or scenarios.OPENING))
        else:
            data.update(shop(weights, args.cash, args.all_offers))
        print(json.dumps(data, indent=2, allow_nan=False))
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
