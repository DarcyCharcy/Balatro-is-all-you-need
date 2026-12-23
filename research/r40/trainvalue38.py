"""Train on pre-existing development positions. Validate by complete run."""

import copy
import math
import time
import numpy as np
import torch
from pathlib import Path
from paths40 import sha, load, store, digest
from backbone38 import (
    Value38,
    deterministic,
    as_tensors,
    val_inputs,
    F,
    nn,
    parameters,
    artifact,
    load_value,
)
from reward37 import LABELS

DATA = Path(__file__).resolve().parent / "data"


def validate(model, x, idx):
    model.eval()
    with torch.inference_mode():
        pred = torch.cat([model(*val_inputs(x, b)) for b in idx.split(256)])
        prob = pred.sigmoid()
        labels = x["y"][idx]
        metrics = dict(
            logloss=F.binary_cross_entropy_with_logits(pred, labels, reduction="none")
            .mean(0)
            .tolist(),
            brier=((prob - labels) ** 2).mean(0).tolist(),
            mean=prob.mean(0).tolist(),
            actual=labels.mean(0).tolist(),
        )
        metrics["criterion"] = sum(
            a * b
            for a, b in zip(
                metrics["logloss"], (0.39, 0.18, 0.10, 0.04, 0.07, 0.05, 0.01, 0.01, 0.15)
            )
        )
    return metrics


def run(tag, width, depth, heads, seed, epochs, dest):
    meta = load(DATA / "old38.json")
    assert meta["sha"] == digest(DATA / "old38.npz") and meta["labels"] == LABELS
    deterministic(seed)
    with np.load(DATA / "old38.npz", allow_pickle=False) as b:
        rows = {k: b[k] for k in b}
    ep = rows["episode"]
    # Multi-task survival heads use the actual first challenge. Hold entire games out.
    split = np.array(
        [int(sha(("old38/" + str(i)).encode())[:8], 16) % 9 == 0 for i in range(int(ep.max()) + 1)]
    )[ep]
    val = torch.from_numpy(np.where(split)[0])
    fit = torch.from_numpy(np.where(~split)[0])
    assert not set(ep[split]) & set(ep[~split])
    cfg = dict(width=width, depth=depth, heads=heads, vocab=max(meta["keys"].values()) + 1, drop=0.10)
    z = as_tensors(rows)
    m = Value38(**cfg)
    m.encoder.normalize(*val_inputs(z, fit))
    decay = torch.optim.AdamW(m.parameters(), lr=0.00053, weight_decay=0.028)
    schedule = torch.optim.lr_scheduler.OneCycleLR(
        decay,
        max_lr=0.00053,
        epochs=epochs,
        steps_per_epoch=math.ceil(len(fit) / 192),
        pct_start=0.10,
        div_factor=8,
        final_div_factor=8,
    )
    loss_w = torch.tensor([1.5, 1.0, 0.8, 0.40, 0.7, 0.6, 0.3, 0.14, 1.0])
    t = time.time()
    winner = 100
    record = []
    best = None
    for it in range(epochs):
        m.train()
        hist = []
        for idx in fit[torch.randperm(len(fit))].split(192):
            pred = m(*val_inputs(z, idx))
            y = z["y"][idx]
            v = F.binary_cross_entropy_with_logits(pred, y, reduction="none") * loss_w
            # Softer weight on next-blind supervision where the game later chose a skip.
            v[:, 1] *= 0.45 + 0.55 * z["direct"][idx]
            loss = v.mean()
            decay.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(m.parameters(), 1.5)
            decay.step()
            schedule.step()
            hist.append(float(loss.detach()))
        metrics = validate(m, z, val)
        record.append(dict(epoch=it + 1, loss=float(np.mean(hist)), **metrics))
        if metrics["criterion"] < winner:
            winner = metrics["criterion"]
            best = copy.deepcopy(m.state_dict())
            best_epoch = it + 1
        print(
            tag,
            it + 1,
            "metric",
            round(metrics["criterion"], 5),
            "win Brier",
            round(metrics["brier"][0], 5),
            "seconds",
            round(time.time() - t, 1),
            flush=True,
        )
    m.load_state_dict(best)
    m.eval()
    baserate = z["y"][fit].mean(0)
    report = dict(
        rows=len(fit),
        validation=len(val),
        games=len(set(ep[~split])),
        valid_games=len(set(ep[split])),
        constant_brier=((z["y"][val] - baserate) ** 2).mean(0).tolist(),
        data=meta["sha"],
        seed=seed,
        best_epoch=best_epoch,
        config=cfg,
        parameters=parameters(m),
        logs=record,
    )
    artifact(dest / (tag + ".pt"), m, cfg)
    reloaded = load_value(dest / (tag + ".pt"))
    assert validate(reloaded, z, val)["brier"] == record[best_epoch - 1]["brier"]
    report["weights"] = digest(dest / (tag + ".pt"))
    store(dest / (tag + ".json"), report)
    print(tag, "chosen", best_epoch, parameters(m), report["weights"], flush=True)
