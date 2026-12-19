"""Synthetic, public inputs for single decisions. No connection to a game."""

from scoring import NAMES, RANK, SUITS

OPENING = "KS KD 9S 7S 4S 3D 2C JH".split()
LEVEL_ONE = (
    (5, 1),
    (10, 2),
    (20, 2),
    (30, 3),
    (30, 4),
    (35, 4),
    (40, 4),
    (60, 7),
    (100, 8),
    (120, 12),
    (140, 14),
    (160, 16),
)
OFFERS = (("j_card_sharp", 6), ("j_hologram", 7))


def base(ante, targets, cash, phase):
    levels = {
        hand: dict(chips=c, mult=m, order=12 - i, played=0, played_this_round=0, level=1)
        for i, (hand, (c, m)) in enumerate(zip(NAMES, LEVEL_ONE))
    }
    blinds = {}
    for key, name, target in zip(
        ("small", "big", "boss"), ("Small Blind", "Big Blind", "The Wheel"), targets
    ):
        blinds[key] = dict(type=key.upper(), name=name, score=target, status="UPCOMING")
    return dict(
        deck="RED",
        stake="GOLD",
        ante_num=ante,
        money=cash,
        state=phase,
        jokers=dict(cards=[], limit=5),
        consumables=dict(cards=[], limit=2),
        hands=levels,
        blinds=blinds,
        used_vouchers={},
    )


def opening(cards):
    if (
        len(cards) != 8
        or len(set(cards)) != 8
        or any(len(c) != 2 or c[0] not in RANK[2:] or c[1] not in SUITS for c in cards)
    ):
        raise ValueError("Use eight distinct cards. Rank 23456789TJQKA followed by suit SHDC, e.g. TS.")
    s = base(1, (300, 450, 600), 4, "SELECTING_HAND")
    s["blinds"]["small"]["status"] = "CURRENT"
    s.update(
        round_num=1,
        deck_left=44,
        round=dict(hands_left=4, discards_left=3, discards_used=0, hands_played=0, chips=0),
        hand=dict(
            cards=[
                dict(
                    id=i,
                    key=suit + "_" + rank,
                    value=dict(rank=rank, suit=suit),
                    modifier={},
                    state={},
                    set="DEFAULT",
                )
                for i, (rank, suit) in enumerate(cards)
            ]
        ),
    )
    return s


def shop(cash):
    """A fixed, deliberately sparse shelf before Ante 4. Only the cash varies."""
    if not 0 <= cash <= 999:
        raise ValueError("Use an integer cash balance between 0 and 999.")
    s = base(4, (9000, 13500, 18000), cash, "SHOP")
    s.update(
        round_num=9,
        composition=[],
        round=dict(reroll_cost=5),
        shop=dict(
            limit=2,
            cards=[
                dict(
                    id=300 + i,
                    key=name,
                    cost=dict(buy=cost, sell=cost // 2),
                    set="JOKER",
                    rarity=2,
                    modifier={},
                    value=dict(effect=""),
                )
                for i, (name, cost) in enumerate(OFFERS)
            ],
        ),
        packs=dict(cards=[]),
        vouchers=dict(cards=[]),
    )
    return s
