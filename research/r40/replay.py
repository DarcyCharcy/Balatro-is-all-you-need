"""Recompute the frozen shop scores on recorded public inputs, without a game."""

import argparse
import gzip
import json
import sys
from collections import Counter
from pathlib import Path

from recordings import RESULTS, shops

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT.parents[1] / "skills/balatro/scripts"
sys.path.insert(0, str(SCRIPTS / "r40"))
from paths40 import MODELS, canonical, load, sha, use_reference  # noqa: E402


def build_solver():
    import native40

    native40.check()
    use_reference()
    from backbone38 import deterministic
    from player40 import Solver

    deterministic(4040, 1)
    return Solver(), load(MODELS / "p0.json")


def check_r40(solver, spec, entry):
    """Only public observations and current candidate plans reach the solver."""
    got = solver.infer(entry["state"], entry["plans"], spec)
    error = max(abs(x - y) for x, y in zip(got["scores"], entry["scores"], strict=True))
    same = (
        got["accepted"] == entry["accepted"]
        and got["unconstrained"] == entry["proposed"]
        and got["guard"] == entry["guard"]
        and got["search"] == entry["counts"]
    )
    exact = (
        got["f"] == entry["features"]
        and sha(canonical(got["q"])) == entry["q_digest"]
        and sha(canonical(got["summary"])) == entry["summary_digest"]
    )
    return same, error, exact


def check_r32(group=None):
    sys.path.insert(0, str(SCRIPTS / "r32"))
    import stack32

    path = SCRIPTS / "r32"
    model = stack32.load_group(path / "checkpoint", "r32")
    cfg = load(path / "manifest.json")["config"]
    count = 0
    worst = 0.0
    for r in json.loads(gzip.decompress((RESULTS / "r32.json.gz").read_bytes())):
        if group and r["group"] != group:
            continue
        vals = stack32.components(model, [{"x": r["x"]}])[0]
        got = stack32.combine(r["x"], vals, cfg)
        expected = r["scores"]
        error = max(abs(x - y) for x, y in zip(got, expected, strict=True))
        if got.index(max(got)) != expected.index(max(expected)) or error > 1e-5:
            raise ValueError(f"Different R32 scores in group {r['group']}")
        count += 1
        worst = max(worst, error)
    return count, worst


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", type=int, help="Only a single group, 1 to 500")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Also require the exact feature, Q and search fingerprints from the evaluation machine",
    )
    args = parser.parse_args()
    if args.group is not None and not 1 <= args.group <= 500:
        parser.error("Select a group between 1 and 500")
    if not __debug__:
        parser.error("Use standard Python mode with model checks enabled")
    from verify import check_files

    check_files()
    try:
        solver, cfg = build_solver()
    except (OSError, ValueError, ModuleNotFoundError) as exc:
        parser.error(str(exc))
    stats = Counter(
        r40=0, r32=0, candidates=0, nodes=0, simulations=0, changes=0, fingerprint_differences=0
    )
    worst = 0.0
    for case in shops():
        if args.group and case["group"] != args.group:
            if case["group"] > args.group:
                break
            continue
        correct, error, exact = check_r40(solver, cfg, case)
        if not correct or error > 1e-5 or args.strict and not exact:
            raise ValueError(f"R40 mismatch in group {case['group']}, decision {case['visit']}")
        stats.update(
            r40=1,
            candidates=len(case["plans"]),
            nodes=case["counts"][0],
            simulations=case["counts"][1],
            changes=int(case["accepted"] != 0),
            fingerprint_differences=int(not exact),
        )
        worst = max(worst, error)
        if stats["r40"] % 500 == 0:
            print("Checked", stats["r40"], "R40 decisions", flush=True)
    stats["r32"], base_error = check_r32(args.group)
    if not args.group and (
        stats["r32"],
        stats["r40"],
        stats["candidates"],
        stats["nodes"],
        stats["simulations"],
        stats["changes"],
    ) != (2789, 12840, 104309, 830380, 713591, 1570):
        raise ValueError("Incomplete replay")
    print(
        json.dumps(
            dict(stats, group=args.group, max_r40_error=worst, max_r32_error=base_error), indent=2
        )
    )


if __name__ == "__main__":
    main()
