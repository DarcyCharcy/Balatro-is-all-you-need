"""Dueling action transformer with transferred state encoder. Q logits are V(s)
plus A(s,a) minus its mean over all legal actions, including unlabelled ones.
Only compared routes receive supervised returns or pair-ranking loss.
"""

from backbone38 import F, Value38, as_tensors, attention, nn, torch
from reward37 import LABELS


class Dueling38(nn.Module):
    def __init__(
        self, leaf, features, width=112, depth=2, heads=4, drop=0.18, identity=True, prior=True
    ):
        super().__init__()
        self.leaf = Value38(**leaf)
        self.leaf.requires_grad_(False)
        self.prior = prior
        self.identity = identity
        self.features = features
        self.register_buffer("avg", torch.zeros(features))
        self.register_buffer("std", torch.ones(features))
        self.embed = nn.Embedding(leaf["vocab"], width, padding_idx=0)
        nn.init.normal_(self.embed.weight, std=0.1)
        with torch.no_grad():
            self.embed.weight[0].zero_()
        self.action = nn.Sequential(
            nn.Linear(features, width), nn.LayerNorm(width), nn.GELU(), nn.Dropout(drop)
        )
        self.pair = nn.Linear(width * 2, width, bias=False)
        self.ctx = nn.Sequential(nn.Linear(leaf["width"] + len(LABELS), width), nn.LayerNorm(width))
        self.stack = attention(width, depth, heads, ff=3, drop=drop)
        self.value = nn.Sequential(
            nn.Linear(width, width), nn.GELU(), nn.Dropout(drop), nn.Linear(width, len(LABELS))
        )
        self.adv = nn.Sequential(
            nn.Linear(width, width), nn.GELU(), nn.Dropout(drop), nn.Linear(width, len(LABELS))
        )

    def train(self, mode=True):
        super().train(mode)
        self.leaf.eval()
        return self

    @torch.no_grad()
    def init(self, model, x, mask):
        self.leaf.load_state_dict(model.state_dict())
        raw = x[mask]
        self.avg.copy_(raw.mean(0))
        self.std.copy_(raw.std(0).clamp_min(0.035))

    def parts(self, g, ids, j, x, item, old, legal):
        alive = legal.bool()
        with torch.no_grad():
            context = self.leaf.encoder(g, ids, j)
            prior = self.leaf.head(context)
        view = self.ctx(torch.cat((context, prior.sigmoid()), dim=-1))
        z = ((x - self.avg) / self.std).clamp(-4, 4)
        if not self.prior:
            z = z.clone()
            z[:, :, 15] = 0
        acts = self.action(z)
        if self.identity:
            acts = acts + self.pair(torch.cat((self.embed(item), self.embed(old)), dim=-1))
        both = torch.cat((view[:, None, :], acts), dim=1)
        encoded = self.stack(both, src_key_padding_mask=F.pad(~alive, (1, 0), value=False))
        # Frozen leaf prior is for leaving now. Learn a state residual and within-shop advantages.
        value = prior + self.value(encoded[:, 0])
        unmasked = self.adv(encoded[:, 1:])
        mean = (unmasked * alive.unsqueeze(-1)).sum(1) / alive.sum(1, keepdim=True).clamp_min(1)
        return value, unmasked - mean[:, None, :]

    def forward(self, *args):
        v, a = self.parts(*args)
        return v[:, None] + a


def build_net(cfg):
    return Dueling38(**cfg)


def read_duel(p):
    save = torch.load(p, map_location="cpu", weights_only=True)
    m = build_net(save["cfg"])
    m.load_state_dict(save["state"])
    return m.eval()


QKEYS = ("g", "ids", "j", "x", "item", "old", "legal")


def qargs(z, idx):
    return tuple(z[k][idx] for k in QKEYS)


@torch.inference_mode()
def q_values(m, x, batch_size=128):
    m.eval()
    z = as_tensors({k: x[k] for k in QKEYS})
    n = len(x["g"])
    return torch.cat(
        [m(*qargs(z, slice(i, i + batch_size))).sigmoid() for i in range(0, n, batch_size)]
    ).numpy()


def cost(pred, y, seen, w, priority):
    alive = seen.bool()
    valid = alive.float()
    bce = F.binary_cross_entropy_with_logits(pred, y, reduction="none")
    fit = (bce * w).sum(2) / w.sum()
    per = (valid * fit).sum(1) / valid.sum(1).clamp_min(1.0)
    # Pair expectations are compared only with actual siblings. Ties have no ranking target.
    prob = pred.sigmoid()
    rank = 0.52 * prob[:, :, 0] + 0.33 * prob[:, :, -1] + 0.1 * prob[:, :, 4] + 0.05 * prob[:, :, 2]
    margin = y[:, :, -1, None] - y[:, None, :, -1]
    mask = (alive[:, :, None] & alive[:, None, :] & (margin > 0.0005)).float()
    diff = rank[:, :, None] - rank[:, None, :]
    strength = margin.abs().sqrt().clamp(0.08, 1.0)
    weighted = F.softplus(-diff * 7.0) * mask * strength
    order = weighted.sum((1, 2)) / mask.sum((1, 2)).clamp_min(1.0)
    return ((per + 0.54 * order) * priority).mean()


@torch.inference_mode()
def validate_symmetry(m, z, idx):
    m.eval()
    args = qargs(z, idx)
    pred = m(*args)
    v, adv = m.parts(*args)
    legal = args[-1].bool()
    assert torch.isfinite(pred).all()
    drift = ((adv * legal.unsqueeze(-1)).sum(1) / legal.sum(1, keepdim=True)).abs().max().item()
    assert drift < 0.00002
    assert torch.allclose(pred, v[:, None, :] + adv, atol=1e-6, rtol=1e-6)
    rev = args[:3] + tuple(torch.flip(q, (1,)) for q in args[3:])
    perm = (torch.flip(m(*rev), (1,)) - pred).abs()[legal].max().item()
    assert perm < 5e-5, (perm, drift)
    polluted = args[3].clone()
    polluted[~legal] = 987.0
    noise = (m(*args[:3], polluted, *args[4:]) - pred).abs()[legal].max().item()
    assert noise < 1e-5
    return dict(center=drift, permutation=perm, padding=noise)
