"""Reproduce the R40 holdout checks and optionally refit five models on CPU.
All inputs are encoded development data. No live games or game seeds are needed.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import torch

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
DETAILS = HERE / "models"
SKILL = HERE.parents[1] / "skills/balatro/scripts/r40"
sys.path.insert(0, str(SKILL))

from paths40 import MODELS, load, digest, store  # noqa: E402
from backbone38 import deterministic  # noqa: E402
from duel38 import read_duel, q_values  # noqa: E402
from learn38 import get_data, train_loop, shortlist  # noqa: E402
from trainvalue38 import run as refit_value  # noqa: E402
from holdout40 import evaluate  # noqa: E402


def checkpoint(name):
    base = DETAILS if name in ("g0", "g1") else MODELS
    path = base / (name + ".pt")
    meta = load(DETAILS / (name + ".json"))
    if digest(path) != meta.get("weights", meta.get("hash")):
        raise ValueError(f"Unexpected {name} checkpoint")
    return path


def close(a, b):
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(close(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(close(i, j) for i, j in zip(a, b))
    return abs(a - b) < 1e-5 if isinstance(a, float) else a == b


def verify():
    deterministic(8040, 1)
    for name in ["valueA", "valueB", "g0", "g1", "g2"]:
        checkpoint(name)
    tuning = get_data(DATA / "tune38.npz")
    candidates = [read_duel(checkpoint(f"g{i}")) for i in range(3)]
    predictions = [q_values(net, tuning) for net in candidates]
    trials, active = shortlist(tuning, predictions, 3)
    expected = load(DETAILS / "shortlist.json")
    if not close(trials, expected["trials"]) or not close(
        [trials[j] for j in active], expected["finalists"]
    ):
        raise ValueError("The tuning scores or finalist order differ from the published run")
    selection = load(DETAILS / "selection.json")
    spec = load(MODELS / "p0.json")
    if spec != selection["finalists"][selection["selected"]] or spec != trials[active[0]]["config"]:
        raise ValueError("Incorrect P0 configuration")
    ds = get_data(DATA / "holdout38.npz")
    q = q_values(candidates[2], ds)
    # Remove all training labels and episode IDs. Action scores must be unaffected.
    inputs = {k: ds[k] for k in ("g", "ids", "j", "x", "item", "old", "legal")}
    if not np.array_equal(q, q_values(candidates[2], inputs)):
        raise ValueError("Predictions changed when labels were omitted")
    actual = evaluate(ds, q, spec, load(DATA / "old38.json")["keys"])
    saved = load(DETAILS / "diagnostic.json")
    if not close(actual, saved["conditional_checks"]):
        raise ValueError("Holdout metrics differ from the published run")
    print(
        f"Verified {len(trials)} configurations, {len(active)} finalists and {len(q)} held-out shops."
    )
    print(
        "Labelled actions:", int(ds["seen"].sum()), "Q ordering:", actual["ordering"]["predicted_win"]
    )


def compare_fit(path):
    name = path.stem
    previous = checkpoint(name)
    original = torch.load(previous, map_location="cpu", weights_only=True)
    fresh = torch.load(path, map_location="cpu", weights_only=True)
    if original["cfg"] != fresh["cfg"] or original["state"].keys() != fresh["state"].keys():
        raise ValueError(f"{name} architecture mismatch")
    delta = max((fresh["state"][k] - v).abs().max().item() for k, v in original["state"].items())

    def clean(d):
        return {k: v for k, v in d.items() if k not in ("hash", "weights")}

    metrics = close(clean(load(DETAILS / (name + ".json"))), clean(load(path.with_suffix(".json"))))
    summary = dict(
        identical_bytes=digest(previous) == digest(path), max_error=delta, metrics_match=metrics
    )
    print(name, summary, flush=True)
    return summary


def fit(dest):
    dest = dest.resolve()
    if dest.exists() or any(dest.is_relative_to(p) for p in (SKILL, HERE)):
        raise ValueError("Select a new directory outside the skill and research inputs")
    dest.mkdir(parents=True, exist_ok=False)
    report = {}
    for name in ("valueA", "valueB"):
        meta = load(DETAILS / (name + ".json"))
        refit_value(
            name,
            **{k: meta["config"][k] for k in ("width", "depth", "heads")},
            seed=meta["seed"],
            epochs=len(meta["logs"]),
            dest=dest,
        )
        report[name] = compare_fit(dest / (name + ".pt"))
    fit_rows, dev = [get_data(DATA / (name + "38.npz")) for name in ("train", "tune")]
    current = train_loop(fit_rows, dev, dest, leaves=dest)
    for i in range(3):
        report[f"g{i}"] = compare_fit(dest / f"g{i}.pt")
    original = load(DETAILS / "shortlist.json")
    matches = all(close(original[k], current[k]) for k in ("finalists", "loop", "trials", "anchor"))
    store(dest / "replication.json", dict(checkpoints=report, selection_matches=matches))
    print("Candidate scores and selection match:", matches)
    if not matches or not all(
        r["metrics_match"] and r["max_error"] < 1.0e-5 for r in report.values()
    ):
        raise ValueError("Refit differs. See replication.json and check library versions and CPU.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fit", type=Path, help="Refit both values and all three action models in a new directory"
    )
    args = parser.parse_args()
    if not __debug__:
        parser.error("Keep Python checks enabled for reproducibility")
    if args.fit is None:
        verify()
    else:
        fit(args.fit)


if __name__ == "__main__":
    main()
