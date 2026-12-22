"""R29: masked dueling Q regression on supplied, bounded multi-step returns.

Rows are groups of legal alternatives for one decision. Historical rows have
one observed return. The paired branch rows have a return for every action.
No seed, action position, rollout outcome or label mask enters either network.
"""

from __future__ import annotations

import math

import torch
from torch import nn

STATE, ACTION, MAX_ACTIONS = 19, 35 + 8, 3
WIDTH = STATE + ACTION
HIST_EPOCHS, PAIRED_EPOCHS = 5, 12
HIST_BATCH, PAIRED_BATCH = 512, 96
HIST_LR, PAIRED_LR = 0.0015, 0.00040
PAIR_WEIGHT = 1.5


class DuelingQ(nn.Module):
    """V(s) and shared A(s,a) in utility units. Invalid entries have Q=-inf."""

    def __init__(self):
        super().__init__()
        self.register_buffer("center", torch.zeros(WIDTH))
        self.register_buffer("scale", torch.ones(WIDTH))
        self.state = nn.Sequential(
            nn.Linear(STATE, 96), nn.SiLU(), nn.Linear(96, 64), nn.LayerNorm(64), nn.SiLU()
        )
        self.value = nn.Sequential(nn.Linear(64, 32), nn.SiLU(), nn.Linear(32, 1), nn.Sigmoid())
        self.advantage = nn.Sequential(
            nn.Linear(64 + ACTION, 128),
            nn.SiLU(),
            nn.Linear(128, 64),
            nn.SiLU(),
            nn.Linear(64, 1, bias=False),
        )

    def streams(self, x, legal):
        # The first 19 values agree across legal actions by construction.
        # Mask before normalization so even non-finite padding cannot enter V or A.
        z = x.masked_fill(~legal[..., None], 0.0)
        z = ((z - self.center) / self.scale).clamp(-6.0, 6.0)
        z = z.masked_fill(~legal[..., None], 0.0)
        count = legal.sum(1, keepdim=True).clamp_min(1)
        h = self.state(z[..., :STATE].sum(1) / count)
        v = self.value(h)
        joined = torch.cat((h[:, None].expand(-1, x.shape[1], -1), z[..., STATE:]), dim=-1)
        a = self.advantage(joined).squeeze(-1).masked_fill(~legal, 0.0)
        return v, a, count

    def forward(self, x, legal):
        v, a, count = self.streams(x, legal)
        q = v + (a - a.sum(1, keepdim=True) / count)
        return q.masked_fill(~legal, -torch.inf)


def _features(rows):
    """Build a fixed-width batch. The input need not contain any targets."""
    flat, sizes = [], []
    blank = [0.0] * WIDTH
    for i, row in enumerate(rows):
        xs = row["x"]
        n = len(xs)
        if n not in (2, 3) or any(len(x) != WIDTH for x in xs):
            raise ValueError(f"Row {i} must have 2 or 3 legal actions of width {WIDTH}")
        flat.extend(xs)
        if n == 2:
            flat.append(blank)
        sizes.append(n)
    x = torch.tensor(flat, dtype=torch.float32).reshape(len(rows), MAX_ACTIONS, WIDTH)
    legal = torch.arange(MAX_ACTIONS)[None, :] < torch.tensor(sizes)[:, None]
    if not torch.isfinite(x).all():
        raise ValueError("Non-finite input feature")
    if ((x[:, :, :STATE] - x[:, :1, :STATE]).abs().amax(2).gt(1e-6) & legal).any():
        raise ValueError("Inconsistent state across actions of a decision")
    return x, legal


def _dataset(rows, paired):
    if not rows:
        raise ValueError("Both historical and paired training data are required")
    x, legal = _features(rows)
    targets = []
    for i, row in enumerate(rows):
        ys = row["y"]
        n = len(row["x"])
        if len(ys) != n or sum(y is not None for y in ys) != (n if paired else 1):
            raise ValueError(f"Incorrect number of observed returns at row {i}")
        if any(y is not None and not 0.0 <= float(y) <= 1.0 for y in ys):
            raise ValueError(f"Invalid return at row {i}")
        targets.append([float(y) if y is not None else math.nan for y in ys] + [math.nan] * (3 - n))
    y = torch.tensor(targets, dtype=torch.float32)
    observed = torch.isfinite(y)
    # Both masks are kept: an unlabeled legal action contributes to the
    # advantage mean, while only the played action has a historical residual.
    return x, legal, y.nan_to_num(), observed


@torch.no_grad()
def _normalize(model, history, paired):
    # Learn normalization from training inputs only. A floor avoids exploding
    # rare sticker/ability indicators and constant dimensions.
    values = torch.cat([x[legal] for x, legal, _, _ in (history, paired)], 0)
    std, mean = torch.std_mean(values, dim=0, unbiased=False)
    model.center.copy_(mean)
    model.scale.copy_(std.clamp_min(0.15))


def _fit(model, data, *, paired, epochs, batch, rate, generator):
    model.train()
    optimizer = torch.optim.AdamW(model.parameters(), lr=rate, weight_decay=0.025)
    n = len(data[0])
    left, right = torch.triu_indices(MAX_ACTIONS, MAX_ACTIONS, offset=1)
    log = []
    for epoch in range(epochs):
        sums = torch.zeros(3, dtype=torch.float64)
        for perm in torch.randperm(n, generator=generator).split(batch):
            x, legal, y, observed = (part.index_select(0, perm) for part in data)
            q = model(x, legal)
            error = q.masked_fill(~observed, 0.0) - y
            # Equal weight per decision, whether it offers two or three actions.
            level = (error.square().sum(1) / observed.sum(1)).mean()
            gap = level.new_zeros(())
            if paired:
                both = observed[:, left] & observed[:, right]
                # Each residual is (Q_i-Q_j) - (return_i-return_j) for one
                # common starting state. For three actions average all 3 pairs.
                diff = error[:, left] - error[:, right]
                gap = ((diff.square() * both).sum(1) / both.sum(1)).mean()
            loss = level + PAIR_WEIGHT * gap
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
            optimizer.step()
            sums += torch.stack((loss, level, gap)).detach().double() * len(perm)
        total, mse, pair_mse = (sums / n).tolist()
        if not math.isfinite(total):
            raise FloatingPointError("Non-finite training loss")
        log.append(
            dict(
                epoch=epoch + 1, loss=total, return_mse=mse, pair_gap_mse=pair_mse if paired else None
            )
        )
    return log


def train(hist, train_rows, path, seed):
    """Fit once to fixed offline targets. No test-set selection or Bellman bootstrap."""
    old_threads = torch.get_num_threads()
    try:
        if old_threads > 2:
            torch.set_num_threads(2)
        with torch.random.fork_rng(devices=[]):
            torch.default_generator.manual_seed(int(seed))
            rng = torch.Generator(device="cpu").manual_seed(int(seed))
            history = _dataset(hist, False)
            paired = _dataset(train_rows, True)
            model = DuelingQ()
            _normalize(model, history, paired)
            before = _fit(
                model,
                history,
                paired=False,
                epochs=HIST_EPOCHS,
                batch=HIST_BATCH,
                rate=HIST_LR,
                generator=rng,
            )
            after = _fit(
                model,
                paired,
                paired=True,
                epochs=PAIRED_EPOCHS,
                batch=PAIRED_BATCH,
                rate=PAIRED_LR,
                generator=rng,
            )
            model.eval()
            if not all(torch.isfinite(p).all() for p in model.state_dict().values()):
                raise FloatingPointError("Non-finite weights")
            torch.save(model.state_dict(), path)
            num_three = int(paired[1][:, 2].sum().item())
            return dict(
                architecture="R29 masked dueling Q",
                target="supplied multi-step return",
                seed=int(seed),
                parameters=sum(p.numel() for p in model.parameters()),
                state_features=STATE,
                action_features=ACTION,
                historical_rows=len(hist),
                historical_labels=len(hist),
                paired_rows=len(train_rows),
                paired_labels=int(paired[3].sum().item()),
                pairs=len(train_rows) + 2 * num_three,
                paired_three_actions=num_three,
                pair_weight=PAIR_WEIGHT,
                batch_sizes=[HIST_BATCH, PAIRED_BATCH],
                learning_rates=[HIST_LR, PAIRED_LR],
                history={"pretrain": before, "paired": after},
                pretrain_loss=[e["loss"] for e in before],
                paired_loss=[e["loss"] for e in after],
            )
    finally:
        if old_threads > 2:
            torch.set_num_threads(old_threads)


def load(path):
    """Load only tensors, including frozen feature normalization, on the CPU."""
    with torch.random.fork_rng(devices=[]):
        model = DuelingQ()
    model.load_state_dict(torch.load(path, map_location="cpu", weights_only=True), strict=True)
    if (
        not all(torch.isfinite(t).all() for t in model.state_dict().values())
        or (model.scale <= 0).any()
    ):
        raise ValueError("Invalid dueling Q checkpoint")
    return model.eval()


@torch.inference_mode()
def predict(model, rows):
    """Return bounded utilities in the original legal-action order. Never inspect y."""
    scores = []
    for start in range(0, len(rows), 512):
        chunk = rows[start : start + 512]
        x, legal = _features(chunk)
        q = model(x, legal)
        if not torch.isfinite(q[legal]).all():
            raise FloatingPointError("Non-finite action score")
        # Regression runs in raw return units. Bound only the published scores.
        for row, vals in zip(chunk, q.clamp(0.0, 1.0).tolist()):
            scores.append(vals[: len(row["x"])])
    return scores
