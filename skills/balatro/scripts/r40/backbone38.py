"""R38. Tokenized Joker row, economic context, known boss, levels and sampled scores.
No episode id, seed, slot of a hidden card, or outcome is exposed to forward().
"""

import numpy as np
import torch
from paths40 import store
from reward37 import LABELS
from torch import nn
from torch.nn import functional as F


def deterministic(seed, threads=2):
    import random

    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.set_num_threads(threads)
    try:
        torch.set_num_interop_threads(1)
    except RuntimeError:
        pass
    torch.use_deterministic_algorithms(True)


def attention(width, depth, heads, ff=3, drop=0.1):
    block = nn.TransformerEncoderLayer(
        width, heads, width * ff, dropout=drop, activation="gelu", batch_first=True, norm_first=True
    )
    stack = nn.TransformerEncoder(block, depth, norm=nn.LayerNorm(width), enable_nested_tensor=False)
    for param in stack.parameters():
        if param.dim() > 1:
            nn.init.xavier_uniform_(param)
    return stack


class RowEncoder(nn.Module):
    def __init__(self, width, depth, heads, vocab, features=162, jstyle=23, drop=0.09):
        super().__init__()
        self.width = width
        self.groups = [features - 30 - 25 - 36 - 20, 30, 25, 36, 20]
        self.ctx = nn.ModuleList(nn.Linear(n, width) for n in self.groups)
        self.card = nn.Embedding(vocab, width, padding_idx=0)
        self.stat = nn.Linear(jstyle, width)
        self.token_type = nn.Parameter(torch.randn(1, len(self.groups) + 1, width) * 0.10)
        self.pos = nn.Parameter(torch.randn(1, 10, width) * 0.04)
        self.cls = nn.Parameter(torch.randn(1, 1, width) * 0.08)
        self.transform = attention(width, depth, heads, drop=drop)
        self.register_buffer("center", torch.zeros(features))
        self.register_buffer("sigma", torch.ones(features))
        self.register_buffer("jsigma", torch.ones(jstyle))
        self.register_buffer("jcenter", torch.zeros(jstyle))
        nn.init.normal_(self.card.weight, std=0.27)
        with torch.no_grad():
            self.card.weight[0].zero_()

    @torch.no_grad()
    def normalize(self, g, ids, j):
        self.center.copy_(g.mean(0))
        self.sigma.copy_(g.std(0).clamp_min(0.14))
        alive = j[ids != 0]
        self.jcenter.copy_(alive.mean(0))
        self.jsigma.copy_(alive.std(0).clamp_min(0.18))

    def forward(self, g, ids, j):
        scalar = ((g - self.center) / self.sigma).clamp(-4, 4)
        first = torch.stack(
            [op(x) for op, x in zip(self.ctx, torch.split(scalar, self.groups, 1))], dim=1
        )
        prefix = torch.cat((self.cls.expand(len(g), -1, -1), first), dim=1) + self.token_type
        cards = (
            self.card(ids)
            + self.stat(((j - self.jcenter) / self.jsigma).clamp(-4, 4))
            + self.pos[:, : ids.size(1)]
        )
        mask = F.pad(ids.eq(0), (prefix.size(1), 0), value=False)
        merged = torch.cat((prefix, cards), dim=1)
        return self.transform(merged, src_key_padding_mask=mask)[:, 0]


class Value38(nn.Module):
    def __init__(self, **cfg):
        super().__init__()
        self.encoder = RowEncoder(**cfg)
        self.head = nn.Sequential(
            nn.Linear(cfg["width"], cfg["width"]),
            nn.GELU(),
            nn.Dropout(0.08),
            nn.Linear(cfg["width"], len(LABELS)),
        )

    def forward(self, g, ids, j):
        return self.head(self.encoder(g, ids, j))


def parameters(model):
    return sum(x.numel() for x in model.parameters())


def as_tensors(batch):
    return {
        k: torch.as_tensor(
            batch[k], dtype=torch.long if k in ("ids", "item", "old") else torch.float32
        )
        for k in batch
    }


def val_inputs(batch, ids):
    return tuple(batch[k][ids] for k in ("g", "ids", "j"))


def load_value(p):
    w = torch.load(p, map_location="cpu", weights_only=True)
    m = Value38(**w["cfg"])
    m.load_state_dict(w["state"])
    return m.eval()


@torch.inference_mode()
def value_predictions(model, batch, bs=256):
    n = len(batch["g"])
    if not n:
        raise ValueError("no observations")
    batch = as_tensors({k: batch[k] for k in ("g", "ids", "j")})
    return torch.cat(
        [torch.sigmoid(model(*val_inputs(batch, slice(i, i + bs)))) for i in range(0, n, bs)]
    ).numpy()


def artifact(path, model, cfg, **fields):
    import io

    target = io.BytesIO()
    torch.save(dict(cfg=cfg, state=model.state_dict(), **fields), target)
    store(path, target.getvalue())
