"""R38 and R40. Paired, masked Monte Carlo action returns with three generations,
hard-example replay on fitting episodes only and disjoint model selection.
"""

import copy
import math
import numpy as np
import torch
from paths40 import digest, load, store, MODELS
from backbone38 import as_tensors, deterministic, load_value, artifact, parameters, nn
from duel38 import build_net, q_values, qargs, cost, validate_symmetry, read_duel
from gate40 import compare, parameters40, pretty_prediction, ENVELOPES
import time


def get_data(path):
    with np.load(path, allow_pickle=False) as f:
        data = {k: f[k] for k in f}
    assert digest(path) == load(path.with_suffix(".json"))["sha"]
    assert np.all(data["seen"] <= data["legal"]) and np.all(data["seen"][:, 0] == 1)
    assert np.all(data["seen"].sum(1) >= 2) and np.isfinite(data["target"]).all()
    return data


def epoch_metric(pred, dev):
    truth = dev["target"]
    valid = dev["seen"] > 0
    diff = (pred - truth) ** 2
    brier = diff[valid].mean(0)
    # Pair error is measured even when several actions tie on the binary win label.
    v = (0.5 * pred[:, :, 0] + 0.5 * pred[:, :, -1]) - (0.5 * truth[:, :, 0] + 0.5 * truth[:, :, -1])
    dev_delta = ((v - v[:, 0:1]) ** 2)[valid].mean()
    metric = 0.36 * brier[0] + 0.14 * brier[4] + 0.16 * brier[2] + 0.19 * brier[-1] + 0.15 * dev_delta
    return dict(brier=[float(x) for x in brier], delta_error=float(dev_delta), metric=float(metric))


def generational(cfg_tuple, train, dev, seed, weights, folder, epochs, gen, leaves):
    width, depth, heads, base, identity, prior, drop = cfg_tuple
    deterministic(seed)
    leaf = load(leaves / (base + ".json"))["config"]
    cfg = dict(
        leaf=leaf,
        features=train["x"].shape[-1],
        width=width,
        depth=depth,
        heads=heads,
        identity=identity,
        prior=prior,
        drop=drop,
    )
    model = build_net(cfg)
    z = as_tensors(train)
    model.init(load_value(leaves / (base + ".pt")), z["x"], z["legal"].bool())
    fit_count = len(train["episode"])
    idx = torch.arange(fit_count)
    eps, counts = np.unique(train["episode"], return_counts=True)
    size = {int(e): int(c) for e, c in zip(eps, counts)}
    # Temper within-run correlation rather than giving one early single-shop run a full game's weight.
    wgame = np.asarray([1.0 / math.sqrt(size[int(e)]) for e in train["episode"]])
    weights = weights * wgame
    weights = weights / np.mean(weights)
    priority = torch.tensor(weights, dtype=torch.float32)
    optim = torch.optim.AdamW(
        [p for p in model.parameters() if p.requires_grad], lr=0.0006, weight_decay=0.045
    )
    batch = 72
    sch = torch.optim.lr_scheduler.OneCycleLR(
        optim,
        max_lr=0.00052,
        epochs=epochs,
        steps_per_epoch=max(1, math.ceil(fit_count / batch)),
        pct_start=0.18,
        div_factor=7,
        final_div_factor=10,
    )
    best = None
    records = []
    minimum = math.inf
    winner = 0
    task_w = torch.tensor([2.2, 0.75, 0.92, 0.28, 0.95, 0.56, 0.34, 0.12, 1.25])
    for epoch in range(epochs):
        model.train()
        losses = []
        for part in idx[torch.randperm(fit_count)].split(batch):
            pred = model(*qargs(z, part))
            loss = cost(pred, z["target"][part], z["seen"][part], task_w, priority[part])
            optim.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optim.step()
            sch.step()
            losses.append(loss.item())
        p = q_values(model, dev)
        metrics = epoch_metric(p, dev)
        records.append(dict(epoch=epoch + 1, fit=float(np.mean(losses)), **metrics))
        if metrics["metric"] < minimum:
            best = copy.deepcopy(model.state_dict())
            minimum = metrics["metric"]
            winner = epoch + 1
        if epoch % 3 == 0:
            print(
                "generation",
                gen,
                "epoch",
                epoch + 1,
                "validation loss",
                round(metrics["metric"], 6),
                flush=True,
            )
    model.load_state_dict(best)
    model.eval()
    checks = validate_symmetry(model, z, idx[: min(32, fit_count)])
    file = folder / f"g{gen}.pt"
    artifact(file, model, cfg)
    re = read_duel(file)
    p = q_values(re, dev)
    assert np.array_equal(p, q_values(model, dev))
    summary = dict(
        generation=gen,
        chosen=winner,
        seed=seed,
        config=cfg,
        hash=digest(file),
        epochs=records,
        tests=checks,
        total=parameters(model),
        trained=sum(t.numel() for t in model.parameters() if t.requires_grad),
    )
    store(folder / f"g{gen}.json", summary)
    return summary, p, q_values(re, train)


def shortlist(data, probs, generations):
    # Each mixture must actually use a fitted Dueling head plus neural leaf values.
    trials = []
    active = []
    sets = [([g], [1.0]) for g in range(generations)]
    if generations > 1:
        sets += [(list(range(generations)), [1.0 / generations] * generations)]
    # One finalist in each predeclared risk category. Use the same cash, rental
    # and score thresholds on paired development choices and in actual play.
    for slot, play in enumerate(ENVELOPES):
        stage = []
        for members, coefs in sets:
            mix = sum(probs[i] * w for i, w in zip(members, coefs))
            for policy in parameters40():
                picks = pretty_prediction(data, mix, policy, play=play)
                performance = compare(data, picks)
                desc = dict(members=members, weights=coefs, policy=policy, play=play)
                stage.append(len(trials))
                trials.append(dict(config=desc, metrics=performance, slot=slot))

        def metric(i):
            r = trials[i]["metrics"]
            return r["robust"], r["wins"], r["four"], -r["fee_actions"]

        # Reject degenerate combinations that always copy the anchor, if there is a usable option.
        admissible = [
            i for i in stage if trials[i]["metrics"]["changes"] >= max(1, int(0.009 * len(data["g"])))
        ]
        active.append(max(admissible or stage, key=metric))
    return trials, active


def train_loop(fit, dev, folder, leaves=MODELS):
    configs = [
        (112, 2, 4, "valueA", True, True, 0.18),
        (128, 3, 8, "valueB", True, False, 0.20),
        (96, 3, 4, "valueA", False, True, 0.15),
    ]
    settings = []
    train_preds = []
    tune_preds = []
    w = np.ones(len(fit["g"]))
    loop = []
    t0 = time.time()
    for i, hyper in enumerate(configs):
        info, p, new = generational(
            hyper, fit, dev, 38071 + 997 * i, w, folder, (18, 16, 18)[i], i, leaves
        )
        settings.append(info)
        train_preds.append(new)
        tune_preds.append(p)
        trials, active = shortlist(dev, tune_preds, i + 1)
        best = max(active, key=lambda k: trials[k]["metrics"]["robust"])
        selected = trials[best]["config"]
        mix = sum(train_preds[m] * k for m, k in zip(selected["members"], selected["weights"]))
        ix = pretty_prediction(fit, mix, selected["policy"], play=selected["play"])
        truth = fit["target"][:, :, -1]
        regret = (
            np.max(np.where(fit["seen"], truth, -1), axis=1) - truth[np.arange(len(ix)), ix]
        ).clip(0, 1)
        replay = 1.0 + np.minimum(1.6, regret * 2.5)
        print(
            "selected",
            i,
            selected,
            "tune",
            trials[best]["metrics"],
            "elapsed",
            round(time.time() - t0, 1),
            flush=True,
        )
        loop.append(
            dict(
                generation=i,
                hard_seen=int((w > 1.15).sum()),
                chosen_epoch=info["chosen"],
                best=trials[best],
                new_hard=int((replay > 1.15).sum()),
            )
        )
        w = replay
    info = dict(
        preview=False,
        loop=loop,
        finalists=[trials[i] for i in active],
        trials=trials,
        anchor=compare(dev, np.zeros(len(dev["g"]), np.int64)),
        seconds=round(time.time() - t0, 3),
    )
    store(folder / "shortlist.json", info)
    return info
