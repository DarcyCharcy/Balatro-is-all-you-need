"""Inspect a Red Deck, Gold Stake decision or run the frozen R32 policy offline."""

import argparse
import gzip
import hashlib
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CHECKPOINT = ROOT / "checkpoint"
ACTIONS = ("buy", "reroll", "next_round")
FILES = {"cases.json.gz", "table.json.gz", "example.json"} | {
    "checkpoint/" + name
    for name in (
        "duel.pt",
        "ensemble.pt",
        "joint.json",
        "r25.json",
        "tiny64.pt",
        "tree.npz",
        "vocab.json",
    )
}


def manifest():
    data = json.loads((ROOT / "manifest.json").read_bytes())
    if (
        set(data["sha256"]) != FILES
        or data["series"] != "R32"
        or data["generation"] != 1
        or data["config"] != [0.65, 0.20, 0.15, 0.010, 0.004]
    ):
        raise ValueError("Unexpected R32 manifest")
    for name in sorted(FILES):
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != data["sha256"][name]:
            raise ValueError(f"Digest mismatch for {name}. Restore the complete release.")
    return data


def cases():
    return json.loads(gzip.decompress((ROOT / "cases.json.gz").read_bytes()))


def load_model():
    if sys.version_info < (3, 11):
        raise ValueError("Use Python 3.11+ for neural inference. Recorded cases work on 3.9+.")
    try:
        import stack32
        import torch
    except ModuleNotFoundError as err:
        raise ValueError("Neural inference needs PyTorch and NumPy. See references/r32.md.") from err
    torch.set_num_threads(1)
    return stack32.load_group(CHECKPOINT, "r32")


def argmax(scores):
    return scores.index(max(scores))


def validate_features(x):
    if not isinstance(x, list) or len(x) not in (2, 3):
        raise ValueError("Provide two or three shortlisted actions.")
    names = []
    for f in x:
        if (
            not isinstance(f, list)
            or len(f) != 62
            or not all(type(y) in (float, int) and math.isfinite(y) for y in f)
        ):
            raise ValueError("Each candidate needs 62 finite numeric features.")
        if f[:19] != x[0][:19] or not all(y in (0, 1) for y in f[19:22]) or sum(f[19:22]) != 1:
            raise ValueError("Check shared state and action encoding.")
        names.append(ACTIONS[f[19:22].index(1)])
    if len(set(names)) != len(names):
        raise ValueError("Duplicate action family.")
    return names


def score(x, cfg):
    labels = validate_features(x)
    model = load_model()
    import stack32

    parts = stack32.components(model, [{"x": x}])[0]
    scores = stack32.combine(x, parts, cfg)
    return dict(
        action=labels[argmax(scores)],
        scores=dict(zip(labels, scores)),
        components={
            name: dict(zip(labels, parts[name])) for name in ("q", "tree", "set_net", "fields")
        },
    )


def question(n, t, lang):
    """Return the board and a neutral action order without the models' answers."""
    table = json.loads(gzip.decompress((ROOT / "table.json.gz").read_bytes()))
    scene = table["shops"][n - 1]
    column = int(lang == "zh")

    def label(key):
        return table["names"][key][column]

    options = dict(zip(t["candidates"], t["after"]))
    return dict(
        case=n,
        ante=t["a"],
        round=t["r"],
        cash=t["cash"],
        next_blind=label(scene["blind"]),
        target=scene["goal"],
        jokers=[label(k) for k in scene["jokers"]],
        offer=label(scene["offer"]) if scene["offer"] else None,
        immediate_cash={name: options[name] for name in ACTIONS if name in options},
    )


def review(n, cfg, rerun=False, features=False, prompt=None):
    rows = cases()
    if not 1 <= n <= len(rows):
        raise ValueError(f"Case must be between 1 and {len(rows)}.")
    row = rows[n - 1]
    if features:
        return {"x": row["x"]}
    t = row["t"]
    if prompt:
        return question(n, t, prompt)
    labels = t["candidates"]
    choices = {k: labels[argmax(v)] for k, v in row["predictions"].items()}
    if rerun:
        result = score(row["x"], cfg)
        if result["action"] != choices["r32"]:
            raise ValueError("Different R32 choice on this machine. Check the model and dependencies.")
    report = dict(
        case=n,
        ante=t["a"],
        round=t["r"],
        cash=t["cash"],
        offer=t.get("offer"),
        source="rescored R32" if rerun else "recorded model scores",
        r31=choices["r31"],
        r32=choices["r32"],
        routes=[
            dict(
                action=label,
                immediate_cash=t["after"][i],
                exit_cash=o["cash"],
                blinds_passed=o["passed"],
                r32_utility=result["scores"][label] if rerun else row["predictions"]["r32"][i],
            )
            for i, (label, o) in enumerate(zip(labels, row["outcomes"]))
        ],
        scope="One R26 continuation per first action, capped at four blinds. Utilities rank actions.",
    )
    if rerun:
        report["components"] = result["components"]
    return report


def validate_state(s):
    required = {
        "money",
        "ante_num",
        "round_num",
        "state",
        "used_vouchers",
        "round",
        "blinds",
        "hands",
        "jokers",
        "consumables",
        "shop",
        "packs",
        "vouchers",
        "composition",
    }
    if not isinstance(s, dict) or set(s) != required:
        raise ValueError("Use only the visible fields shown in example.json.")
    if s["state"] != "SHOP" or s["ante_num"] not in (3, 4, 5, 6):
        raise ValueError("Expected a fresh Ante 3–6 shop.")
    if (
        type(s["money"]) is not int
        or not 0 <= s["money"] <= 999
        or not 0 <= s["round"]["reroll_cost"] <= 999
    ):
        raise ValueError("Use a cash balance and reroll price from 0 to 999.")
    if set(s["blinds"]) != {"small", "big", "boss"} or len(s["hands"]) != 12:
        raise ValueError("Include the three visible blinds and all 12 hand levels.")
    for zone in ("jokers", "consumables", "shop", "packs", "vouchers", "composition"):
        cards = s[zone] if zone == "composition" else s[zone]["cards"]
        if not isinstance(cards, list) or len(cards) > (256 if zone == "composition" else 32):
            raise ValueError(f"Unsupported size for {zone}.")
        for c in cards:
            if c.get("key") in (None, "HIDDEN") or (c.get("state") or {}).get("hidden"):
                raise ValueError("Do not supply hidden cards.")
    # Only a player-visible deck multiset is accepted. Canonicalize its order.
    ranks = "23456789TJQKA"
    suits = "SHDC"

    def card_key(c):
        v = c["value"]
        return (
            suits.index(v["suit"]),
            ranks.index(v["rank"]),
            json.dumps(c.get("modifier", {}), sort_keys=True),
        )

    s["composition"].sort(key=card_key)


def shop(s, cfg):
    validate_state(s)
    sys.path.insert(0, str(ROOT.parent / "red_gold"))
    import native

    if not native.library().is_file():
        raise ValueError(
            "Build the local helper with python3 scripts/red_gold/advise.py build from the skill directory."
        )
    model = load_model()
    import baseline
    import bridge
    import public_shop

    p = bridge.factory(baseline.hybrid(), model, cfg)(baseline.weights())
    state = public_shop.restore({"state": s, "context": {}}, p)
    action, params, info = p.next(state)
    block = info.get("r32")
    report = dict(
        ante=s["ante_num"],
        cash=s["money"],
        controller="R32" if block else "R26 reference path",
        action=action,
        parameters=params,
    )
    if block:
        report.update(
            shortlist=block["candidates"],
            reference=block["ref"],
            choice=block["choice"],
            scores=dict(zip(block["candidates"], block["scores"])),
            offer=block.get("offer"),
            next_cash=dict(zip(block["candidates"], [b[0] for b in block["budget"]])),
        )
    else:
        report["reason"] = (
            "Override unavailable" if info.get("fallback_unavailable") else "No eligible R32 shortlist"
        )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("info", help="Check the bundled files without loading a neural network.")
    ex = sub.add_parser(
        "case", help="Compare recorded routes and model decisions for one held-out shop."
    )
    ex.add_argument("number", nargs="?", type=int, default=58)
    flags = ex.add_mutually_exclusive_group()
    flags.add_argument(
        "--rescore", action="store_true", help="Use PyTorch to recompute the R32 ranking."
    )
    flags.add_argument(
        "--features", action="store_true", help="Print just the 62-column input vectors."
    )
    flags.add_argument(
        "--prompt",
        choices=("en", "zh"),
        help="Show the situation and options before revealing results.",
    )
    raw = sub.add_parser("rank", help="Rank an encoded JSON shortlist using the frozen model.")
    raw.add_argument("file", type=Path)
    scene = sub.add_parser(
        "shop", help="Run a single offline decision on a visible shop. Requires the C++ helper."
    )
    scene.add_argument("--state", type=Path, default=ROOT / "example.json")
    scene.add_argument(
        "--cash", type=int, help="Override this shop's visible balance and recompute its shortlist."
    )
    args = parser.parse_args()
    try:
        meta = manifest()
        cfg = meta["config"]
        if args.command == "info":
            data = dict(
                series=meta["series"],
                generation=meta["generation"] + 1,
                verified_files=len(FILES),
                validation_cases=len(cases()),
                input_width=62,
                blend=dict(zip(("tree", "shop_set", "fields"), cfg)),
                reference_adjustment=cfg[3],
                liquidity_penalty=cfg[4],
            )
        elif args.command == "case":
            data = review(args.number, cfg, args.rescore, args.features, args.prompt)
        elif args.command == "rank":
            raw = json.loads(args.file.read_bytes())
            if not isinstance(raw, dict) or set(raw) != {"x"}:
                raise ValueError("Only the x matrix belongs in a ranking input.")
            data = score(raw["x"], cfg)
        else:
            s = json.loads(args.state.read_bytes())
            if args.cash is not None:
                s["money"] = args.cash
            data = shop(s, cfg)
        print(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False))
    except (
        OSError,
        ValueError,
        TypeError,
        RuntimeError,
        KeyError,
        IndexError,
        AttributeError,
        OverflowError,
        ZeroDivisionError,
    ) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
