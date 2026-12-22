"""Tiny64, the frozen R26 value estimator for the current visible shop."""

from math import log1p

import torch
from torch import nn


class TinyValue(nn.Module):
    """单个局面估值网络，宽度 64，4 个注意力头，2 层。"""

    def __init__(self, joker_count, boss_count):
        super().__init__()
        # 每个局面有一个汇总位置，以及资金和底注、Boss、各张小丑、各个牌型。
        self.summary = nn.Parameter(torch.randn(1, 1, 64) * 0.02)
        self.global_features = nn.Linear(4, 64)
        self.boss = nn.Embedding(boss_count + 2, 64, padding_idx=0)
        self.joker = nn.Embedding(joker_count + 2, 64, padding_idx=0)
        self.stickers = nn.Linear(4, 64)
        self.level = nn.Linear(2, 64)
        self.hand_type = nn.Embedding(12, 64)
        # 每一层独立初始化。每个输入位置都能结合其他位置的信息。
        self.layers = nn.ModuleList(
            [
                nn.TransformerEncoderLayer(
                    d_model=64,
                    nhead=4,
                    dim_feedforward=128,
                    dropout=0.10,
                    activation="gelu",
                    batch_first=True,
                    norm_first=True,
                )
                for _ in range(2)
            ]
        )
        self.readout = nn.Sequential(nn.LayerNorm(64), nn.Linear(64, 1))

    def forward(self, global_x, boss_id, joker_ids, stickers, hands):
        batch = global_x.shape[0]
        joker_tokens = self.joker(joker_ids) + self.stickers(stickers)
        hand_ids = torch.arange(12, device=hands.device)
        hand_tokens = self.hand_type(hand_ids)[None] + self.level(hands)
        tokens = torch.cat(
            [
                self.summary.expand(batch, -1, -1),
                self.global_features(global_x)[:, None],
                self.boss(boss_id)[:, None],
                joker_tokens,
                hand_tokens,
            ],
            dim=1,
        )
        # 0 表示补齐用的空位，1 表示未见过的身份。空位不能影响其他牌。
        padding = torch.zeros(tokens.shape[:2], device=tokens.device, dtype=torch.bool)
        padding[:, 3 : 3 + joker_ids.shape[1]] = joker_ids.eq(0)
        for layer in self.layers:
            tokens = layer(tokens, src_key_padding_mask=padding)
        # 训练用原始分数，展示已训练模型的概率时再调用 .sigmoid()。
        return self.readout(tokens[:, 0]).squeeze(-1)


HANDS = (
    "High Card",
    "Pair",
    "Two Pair",
    "Three of a Kind",
    "Straight",
    "Flush",
    "Full House",
    "Four of a Kind",
    "Straight Flush",
    "Five of a Kind",
    "Flush House",
    "Flush Five",
)


def encode(states, joker_vocab, boss_vocab):
    """接收 R25 的 visible_shop.state 列表。字典只从训练集建，编号从 2 开始。"""
    if not states:
        raise ValueError("需要至少一个离店局面")
    size = len(states)
    slots = max(1, max(len(s["jokers"]["cards"]) for s in states))
    global_x = torch.zeros(size, 4)
    boss_ids = torch.ones(size, dtype=torch.long)
    joker_ids = torch.zeros(size, slots, dtype=torch.long)
    stickers = torch.zeros(size, slots, 4)
    hands = torch.zeros(size, 12, 2)
    for n, s in enumerate(states):
        cards = s["jokers"]["cards"]
        global_x[n] = torch.tensor(
            [s["ante_num"] / 8, s["money"] / 25, len(cards) / 5, len(s.get("used_vouchers", {})) / 10]
        )
        name = s["blinds"].get("boss", {}).get("name")
        boss_ids[n] = boss_vocab.get(name, 1)
        for j, card in enumerate(cards):
            if card.get("state", {}).get("hidden") or card.get("key") == "HIDDEN":
                joker_ids[n, j] = 1
                continue
            joker_ids[n, j] = joker_vocab.get(card.get("key"), 1)
            mod = card.get("modifier") or {}
            stickers[n, j] = torch.tensor(
                [
                    bool(mod.get("rental")),
                    bool(mod.get("eternal")),
                    bool(mod.get("perishable")),
                    bool(card.get("state", {}).get("debuff")),
                ],
                dtype=torch.float32,
            )
        for i, kind in enumerate(HANDS):
            h = s["hands"].get(kind, {})
            hands[n, i] = torch.tensor([log1p(h.get("level", 1)), log1p(h.get("played", 0))])
    return global_x, boss_ids, joker_ids, stickers, hands
