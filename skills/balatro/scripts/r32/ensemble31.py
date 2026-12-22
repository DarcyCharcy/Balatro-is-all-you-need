"""Two independently fitted action-value Transformers. No game or file lookups on inference.

Each public row supplies two or three candidate vectors. The 62 inputs are
19 shared state features, 24 action features, 11 budget features and 8
simulated scoring features. Training labels never enter the forward pass.
"""

import math
from collections import Counter

import torch
from torch import nn
from torch.nn import functional as F

FORMAT = "R31-shop-set-and-action-fields-1"
WIDTH = 62
MAX_ACTIONS = 3


def _attention(width, heads):
    return nn.TransformerEncoderLayer(
        d_model=width,
        nhead=heads,
        dim_feedforward=2 * width,
        activation="gelu",
        dropout=0.04,
        batch_first=True,
        norm_first=True,
    )


class ShopSet(nn.Module):
    """Compare all legal alternatives. No slot embeddings or action-order features."""

    def __init__(self):
        super().__init__()
        self.state = nn.Linear(19, 48)
        self.action = nn.Linear(43, 48)
        self.layers = nn.ModuleList([_attention(48, 4) for _ in range(2)])
        self.readout = nn.Sequential(nn.LayerNorm(48), nn.Linear(48, 1))

    def forward(self, x, valid):
        # Pool shared inputs symmetrically. Mask padding in every attention layer.
        common = (x[:, :, :19] * valid.unsqueeze(-1)).sum(1) / valid.sum(1, keepdim=True)
        state = self.state(common).unsqueeze(1)
        tokens = torch.cat([state, self.action(x[:, :, 19:]) + state], dim=1)
        pad = torch.cat([torch.zeros_like(valid[:, :1]), ~valid], dim=1)
        for layer in self.layers:
            tokens = layer(tokens, src_key_padding_mask=pad)
        return self.readout(tokens[:, 1:]).squeeze(-1)


class ActionFields(nn.Module):
    """Each action attends over four semantically distinct feature groups."""

    def __init__(self):
        super().__init__()
        self.fields = nn.ModuleList([nn.Linear(k, 32) for k in (19, 24, 11, 8)])
        self.attention = _attention(32, 2)
        self.readout = nn.Sequential(
            nn.LayerNorm(128),
            nn.Linear(128, 32),
            nn.GELU(),
            nn.Linear(32, 1),
        )

    def forward(self, x, valid):
        # Different actions have separate sequences. Padding cannot reach a real token.
        fields = x.reshape(-1, WIDTH).split((19, 24, 11, 8), dim=-1)
        tokens = torch.stack([layer(v) for layer, v in zip(self.fields, fields)], dim=1)
        return self.readout(self.attention(tokens).flatten(1)).reshape(valid.shape)


def _inputs(rows):
    lengths = [len(row["x"]) for row in rows]
    if not lengths or any(n not in (2, 3) for n in lengths):
        raise ValueError("R31 expects two or three legal alternatives at each shop")
    zero = [0.0] * WIDTH
    x = torch.tensor(
        [list(row["x"]) + [zero] * (MAX_ACTIONS - n) for row, n in zip(rows, lengths)],
        dtype=torch.float32,
    )
    if x.shape != (len(rows), MAX_ACTIONS, WIDTH) or not torch.isfinite(x).all():
        raise ValueError("Each R31 candidate needs 62 finite public features")
    valid = torch.arange(MAX_ACTIONS)[None, :] < torch.tensor(lengths)[:, None]
    return x, valid, lengths


def _examples(rows, paired):
    x, valid, lengths = _inputs(rows)
    values, masks = [], []
    for row, n in zip(rows, lengths):
        targets = list(row["y"])
        observed = [y is not None for y in targets]
        if len(targets) != n or sum(observed) != (n if paired else 1):
            raise ValueError("Expected all branch labels or one observed historical action")
        if any(not 0.0 <= float(y) <= 1.0 for y in targets if y is not None):
            raise ValueError("Expected finite multi-blind returns in [0,1]")
        values.append([0.0 if y is None else float(y) for y in targets] + [0.0] * (MAX_ACTIONS - n))
        masks.append(observed + [False] * (MAX_ACTIONS - n))
    # Limit the influence of unusually long historical runs without feeding
    # identifiers, outcomes or trajectory lengths into either network.
    weights = torch.ones(len(rows))
    if not paired and all("episode" in r for r in rows):
        counts = Counter(r["episode"] for r in rows)
        weights = torch.tensor([1.0 / math.sqrt(max(6, counts[r["episode"]])) for r in rows])
    return x, valid, torch.tensor(values, dtype=torch.float32), torch.tensor(masks), weights


def _fit(net, data, paired, epochs, lr):
    x, valid, y, obs, weights = data
    if not paired and isinstance(net, ActionFields):
        # The field model scores actions independently. Skip the unlabelled ones.
        x, y = x[obs].unsqueeze(1), y[obs].unsqueeze(1)
        valid = obs = torch.ones_like(y, dtype=torch.bool)
    opt = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=0.025)
    net.train()
    logs = []
    for _ in range(epochs):
        total, pair_total = 0.0, 0.0
        for ids in torch.randperm(len(x)).split(96 if paired else 512):
            label, mask, w = y[ids], obs[ids], weights[ids]
            logits = net(x[ids], valid[ids])
            pred = logits.sigmoid()
            if isinstance(net, ShopSet):
                error = F.binary_cross_entropy_with_logits(logits, label, reduction="none")
            else:
                error = (pred - label).square()
            per_shop = (error * mask).sum(1) / mask.sum(1)
            if paired:
                # Regress within-shop differences. Each shop has total weight one
                # whether there is one legal pair or three.
                residual = pred - label
                gap = residual.unsqueeze(2) - residual.unsqueeze(1)
                pairs = (mask.unsqueeze(2) & mask.unsqueeze(1)).triu(1)
                diff = F.smooth_l1_loss(gap, torch.zeros_like(gap), beta=0.10, reduction="none")
                per_pair = (diff * pairs).sum((1, 2)) / pairs.sum((1, 2))
                pair_total += per_pair.detach().sum().item()
                per_shop = per_shop + (2.5 if isinstance(net, ShopSet) else 1.5) * per_pair
            loss = (per_shop * w).sum() / w.sum()
            opt.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1.0, error_if_nonfinite=True)
            opt.step()
            total += loss.item() * len(ids)
        entry = dict(loss=total / len(x))
        if paired:
            entry["mean_pair_huber"] = pair_total / len(x)
        if not all(math.isfinite(v) for v in entry.values()):
            raise FloatingPointError("Nonfinite R31 training loss")
        logs.append(entry)
    net.eval()
    return logs


def train(hist, train_rows, path, seed):
    """Pretrain on observed actions, then fit paired four-blind trajectories."""
    history = _examples(hist, paired=False)
    branches = _examples(train_rows, paired=True)
    members, states = {}, {}
    for cls, offset, lr in ((ShopSet, 3101, 0.0012), (ActionFields, 3127, 0.0015)):
        run_seed = int(seed) + offset
        with torch.random.fork_rng(devices=[]):
            torch.random.default_generator.manual_seed(run_seed)
            net = cls()
            pre = _fit(net, history, paired=False, epochs=4, lr=lr)
            fine = _fit(net, branches, paired=True, epochs=10, lr=0.00035)
        members[cls.__name__] = dict(
            seed=run_seed,
            parameters=sum(p.numel() for p in net.parameters()),
            history=pre,
            paired=fine,
        )
        states[cls.__name__] = net.state_dict()
    torch.save(dict(format=FORMAT, weights=states), path)
    return dict(
        format=FORMAT,
        parameters=sum(m["parameters"] for m in members.values()),
        history_rows=len(hist),
        paired_rows=len(train_rows),
        paired_actions=int(branches[3].sum()),
        members=members,
    )


def load(path):
    saved = torch.load(path, map_location="cpu", weights_only=True)
    if saved.get("format") != FORMAT:
        raise ValueError("Incompatible R31 weights")
    with torch.random.fork_rng(devices=[]):
        models = nn.ModuleList([ShopSet(), ActionFields()])
    for net in models:
        net.load_state_dict(saved["weights"][type(net).__name__], strict=True)
    return models.eval()


@torch.inference_mode()
def predict(model, rows):
    """Return separate scores in ShopSet, ActionFields order. Fusion is external."""
    if len(model) != 2 or any(net.training for net in model):
        raise ValueError("Use both frozen R31 networks in evaluation mode")
    outputs = ([], [])
    for k in range(0, len(rows), 512):
        x, valid, lengths = _inputs(rows[k : k + 512])
        for net, out in zip(model, outputs):
            logits = net(x, valid)
            if not torch.isfinite(logits).all():
                raise FloatingPointError("Nonfinite R31 score")
            out.extend(p[:n] for p, n in zip(logits.sigmoid().tolist(), lengths))
    return outputs


@torch.inference_mode()
def self_check(model):
    """Synthetic checks of masking, label isolation, and order equivariance."""
    a = [[0.25] * 19 + [((i + 1) * (j + 3) % 17) / 17.0 for j in range(43)] for i in range(3)]
    rows = [dict(x=a[:2]), dict(x=a)]
    reverse = [dict(x=r["x"][::-1], y=[0.1] * len(r["x"]), won=0) for r in rows]
    main, rev = predict(model, rows), predict(model, reverse)
    single = predict(model, [dict(x=a[:2], won=1)])
    x, valid, _ = _inputs(rows)
    noisy = x.masked_fill(~valid.unsqueeze(-1), 9.0)
    for net, p, q, s in zip(model, main, rev, single):
        torch.testing.assert_close(
            net(x, valid)[valid], net(noisy, valid)[valid], rtol=1e-5, atol=1e-5
        )
        assert [len(r) for r in p] == [2, 3]
        assert all(0.0 <= v <= 1.0 for row in p for v in row)
        for r, u in zip(p, q):
            torch.testing.assert_close(torch.tensor(r), torch.tensor(u[::-1]), rtol=1e-5, atol=1e-5)
        torch.testing.assert_close(torch.tensor(p[0]), torch.tensor(s[0]), rtol=1e-5, atol=1e-5)
    return True
