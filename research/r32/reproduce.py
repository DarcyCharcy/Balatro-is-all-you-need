"""Offline training loop. Challenge the incumbent on withheld development seeds.
Only after freezing emit diagnostics on the independent branch validation set.
"""

import argparse
import gzip
import json
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

import numpy as np
import torch

FOLDER = Path(__file__).resolve().parent
SKILL = FOLDER.parents[1] / "skills/balatro/scripts/r32"
sys.path.insert(0, str(SKILL))
import shops  # noqa: E402
import stack32 as stack  # noqa: E402
from stack32 import enc, q, tree  # noqa: E402

MODELS = FOLDER / "models"


def get(p):
    return json.loads(p.read_bytes())


def put(p, value):
    with p.open("x", encoding="utf-8") as dest:
        json.dump(value, dest, indent=1, ensure_ascii=False, allow_nan=False)


def filehash(f):
    return sha256(f.read_bytes()).hexdigest()


def load_for(stage):
    selection = get(MODELS / "selection.json")
    gen = selection["generation"] if stage == "r32" else 0
    config = selection["config"] if stage == "r32" else stack.DEFAULT[stage]
    folder = SKILL / "checkpoint" if gen == 1 and MODELS == FOLDER / "models" else MODELS / f"g{gen}"
    return stack.load_group(folder, stage), config


SEED = 32221226
GENERATIONS = 3
GATE = 0.001


def dataset(split):
    f = SKILL / "cases.json.gz" if split == "holdout" else FOLDER / "data" / (split + ".json.gz")
    if filehash(f) != get(FOLDER / "models/inputs.json")["digest"][split]:
        raise ValueError(f"Changed {split} data")
    return json.loads(gzip.decompress(f.read_bytes()))


def check(model, rows):
    a, b, c = model
    assert enc.self_check(c)
    test = [next(r for r in rows if len(r["x"]) == k) for k in (2, 3)]
    orig = stack.components(model, test)
    rev = stack.components(model, [dict(x=t["x"][::-1]) for t in test])
    diffs = []
    for r, v in zip(orig, rev):
        for key in ["q", "tree", "set_net", "fields"]:
            diffs.extend(abs(x - y) for x, y in zip(r[key], v[key][::-1], strict=True))
    assert max(diffs) < 1.0e-5, max(diffs)
    x, legal = q._features(test)
    with torch.inference_mode():
        mean = a(x, legal).masked_fill(~legal, 0).sum(1) / legal.sum(1)
        torch.testing.assert_close(mean, a.streams(x, legal)[0][:, 0], rtol=1e-5, atol=1e-5)
    return max(diffs)


def evaluate(rows, idxs):
    total = defaultdict(list)
    s = Counter()
    selected = []
    balance = 0
    gap = 0
    for r, j in zip(rows, idxs, strict=True):
        y = r["y"][j]
        e = r["outcomes"][j]
        s["passed"] += e["first_pass"]
        s["four"] += int(e["passed"] == 4)
        s["keep"] += int(e["cash"] >= 25)
        s[r["t"]["candidates"][j]] += 1
        s["changed"] += int(j != 0)
        # Seed-level objective. Utility first, controlled exposure to near-term failure and low cash.
        goal = (
            y
            + 0.035 * e["first_pass"]
            + 0.010 * min(1, max(0, e["cash"] / 25))
            - 0.005 * min(1, e["fee"] / 30)
        )
        total[r["episode"]].append(goal)
        selected.append(y)
        gap += max(r["y"]) - y
        balance += e["cash"]
    return dict(
        s,
        n=len(rows),
        seeds=len(total),
        objective=statistics.mean(statistics.mean(v) for v in total.values()),
        utility=statistics.mean(selected),
        regret=gap / len(rows),
        mean_cash=balance / len(rows),
    )


def generations():
    for mix in ((0.5, 0.25, 0.25), (0.25, 0.45, 0.30), (0.25, 0.25, 0.25), (0.65, 0.20, 0.15)):
        for prior, budget in ((0.010, 0.004), (0.02, 0.002), (0.032, 0.001), (0.014, 0.0)):
            yield list(mix) + [prior, budget]


def train():
    t0 = time.time()
    assert not (MODELS / "selection.json").exists()
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    hist = dataset("history")
    fit = dataset("train")
    tune = dataset("tune")
    assert not set(e["episode"] for e in fit) & set(e["episode"] for e in tune)
    incumbent = None
    hard = []
    logs = []
    for gen in range(GENERATIONS):
        folder = MODELS / f"g{gen}"
        folder.mkdir(exist_ok=True)
        seed = SEED + gen * 101
        torch.manual_seed(seed)
        random.seed(seed)
        np.random.seed(seed)
        rows = fit + hard
        a, b, c = stack.paths(folder)
        print("fit generation", gen, "paired", len(rows), flush=True)
        m = q.train(hist, rows, a, seed)
        print("duel", m["parameters"], round(time.time() - t0, 2), flush=True)
        qa = q.load(a)
        tm = tree.train(hist, b, lambda z: q.predict(qa, z))
        print("tree", round(time.time() - t0, 2), flush=True)
        tr = enc.train(hist, rows, c, seed + 53)
        print("transformers", tr["parameters"], round(time.time() - t0, 2), flush=True)
        models = stack.load_group(folder, "r32")
        validation = check(models, tune)
        values = stack.components(models, tune)
        trials = []
        for cfg in generations():
            metric = evaluate(tune, stack.select(tune, values, cfg))
            trials.append(dict(generation=gen, config=cfg, metrics=metric))
        if incumbent is None:
            incumbent = trials[0]
        before = incumbent

        def obj(t):
            return t["metrics"]["objective"]

        best = max(trials, key=obj)
        if (
            obj(best) >= obj(incumbent) + GATE
            and best["metrics"]["passed"] >= incumbent["metrics"]["passed"] - 2
        ):
            incumbent = best
        stat = dict(
            generation=gen,
            seed=seed,
            hard=len(hard),
            q=m,
            tree=tm,
            transformers=tr,
            trials=trials,
            before=before,
            best=best,
            incumbent=incumbent,
            permutation_max_error=validation,
        )
        put(folder / "fit.json", stat)
        logs.append(
            dict(
                generation=gen,
                hard=len(hard),
                before=before,
                best=best,
                incumbent=incumbent,
                promoted=incumbent != before,
                permutation_max_error=validation,
            )
        )
        print("gate", gen, "kept", incumbent, flush=True)
        # Reweight costly mistakes only on the training split. No validation row is copied into fitting.
        training_choices = stack.select(fit, stack.components(models, fit), best["config"])
        examples = [r for r, i in zip(fit, training_choices) if max(r["y"]) - r["y"][i] > 0.025]
        hard = examples * (gen + 1)
    decision = dict(
        incumbent,
        loop=logs,
        threshold=GATE,
        generations=GENERATIONS,
        seed=SEED,
        seconds=round(time.time() - t0, 2),
        train_input_hash=filehash(FOLDER / "models/inputs.json"),
    )
    put(MODELS / "selection.json", decision)
    report()


def report():
    validation = dataset("holdout")
    result = {"r26": evaluate(validation, [0] * len(validation))}
    for stage in stack.DEFAULT.keys() | {"r32"}:
        model, cfg = load_for(stage)
        values = stack.components(model, validation)
        result[stage] = evaluate(validation, stack.select(validation, values, cfg))
    put(MODELS / "validation.json", result)
    print(
        "verification", {k: (v["passed"], round(v["utility"], 5)) for k, v in sorted(result.items())}
    )


def verify_frozen():
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    rows = dataset("holdout")
    expected = get(MODELS / "validation.json")
    summary = get(FOLDER / "results/summary.json")
    if get(MODELS / "selection.json")["config"] != shops.manifest()["config"]:
        raise ValueError("The selected policy differs from the packaged model")
    for role in ("r29", "r30", "r31", "r32"):
        model, cfg = load_for(role)
        comps = stack.components(model, rows)
        idx = stack.select(rows, comps, cfg)
        metrics = evaluate(rows, idx)
        if metrics != expected[role]:
            raise ValueError(f"Validation choices differ for {role}: {metrics}")
        if role in ("r31", "r32"):
            for row, chosen in zip(rows, idx, strict=True):
                if chosen != shops.argmax(row["predictions"][role]):
                    raise ValueError(f"Recorded branch decision differs for {role}")
        # Official test data are read only in verification, never during fitting.
        cases = json.loads(gzip.decompress((FOLDER / "results" / f"{role}.json.gz").read_bytes()))
        if len(cases) != summary["arms"][role]["decisions"]:
            raise ValueError(f"Incomplete decision set: {role}")
        worst = 0.0
        for case in cases:
            # Score one shop at a time, as the original policy did.
            if shops.validate_features(case["x"]) != case["options"]:
                raise ValueError("Mismatched action names")
            comp = stack.components(model, [{"x": case["x"]}])[0]
            values = stack.combine(case["x"], comp, cfg)
            error = max(abs(a - b) for a, b in zip(values, case["scores"], strict=True))
            worst = max(worst, error)
            if error > 1e-5 or shops.argmax(values) != case["chosen"]:
                raise ValueError(
                    f"Score mismatch: {role}, group {case['group']}, round {case['round']}"
                )
        print(
            f"{role.upper()}  {len(rows)} validation shops  {len(cases)} test decisions  "
            f"{sum(len(r['x']) for r in cases)} candidates  max error {worst:.2g}",
            flush=True,
        )


def main():
    global MODELS
    cli = argparse.ArgumentParser(
        description="Reproduce recorded decisions or fit a new three-generation experiment."
    )
    cli.add_argument(
        "--fit", type=Path, help="Create a new output directory without changing the release."
    )
    args = cli.parse_args()
    if not __debug__:
        cli.error("Use standard Python mode to keep training checks active.")
    shops.manifest()
    hashes = get(FOLDER / "checksums.json")
    for path, expected in hashes.items():
        if filehash(FOLDER / path) != expected:
            cli.error(f"Checksum mismatch: {path}")
    if args.fit is None:
        verify_frozen()
        return
    dest = args.fit.resolve()
    if dest.exists() or any(dest.is_relative_to(p) for p in (FOLDER, SKILL)):
        cli.error("Choose a new, unused directory outside the packaged model and research files.")
    dest.mkdir(parents=True, exist_ok=False)
    MODELS = dest / "models"
    MODELS.mkdir()
    train()
    old = get(FOLDER / "models/selection.json")
    fresh = get(MODELS / "selection.json")
    print(
        "Same generation and configuration:", all(old[k] == fresh[k] for k in ("generation", "config"))
    )
    print(
        "Same validation metrics:",
        get(MODELS / "validation.json") == get(FOLDER / "models/validation.json"),
    )


if __name__ == "__main__":
    main()
