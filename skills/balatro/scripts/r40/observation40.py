"""Validate the small, public shop format used for fresh R40 decisions."""

import json
import math
import re

from paths40 import ROOT, canonical, load

SHOPS = {
    "jokers": {"JOKER"},
    "consumables": {"TAROT", "PLANET", "SPECTRAL"},
    "shop": {"JOKER", "TAROT", "PLANET", "SPECTRAL"},
    "packs": {"BOOSTER"},
    "vouchers": {"VOUCHER"},
}
PREFIX = {"JOKER": "j", "BOOSTER": "p", "VOUCHER": "v", "TAROT": "c", "PLANET": "c", "SPECTRAL": "c"}
RANKS = "23456789TJQKA"
SUITS = "SHDC"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def fields(obj, allowed, *mandatory):
    require(
        isinstance(obj, dict) and obj.keys() <= set(allowed) and all(k in obj for k in mandatory),
        "Unsupported or missing fields. Use only the public fields in example.json.",
    )


def integer(x, low=0, high=100000):
    require(type(x) is int and low <= x <= high, f"Expected an integer in [{low}, {high}]")


def visible_string(s):
    require(
        isinstance(s, str) and 0 < len(s) <= 512 and s.upper() != "HIDDEN", "Expected visible text"
    )


def modifiers(c, owned=False):
    data = c.get("modifier", {})
    names = {"edition", "enhancement", "seal"}
    if not owned:
        names.update(("eternal", "perishable", "rental"))
    fields(data, names)
    for k, v in data.items():
        if k in ("eternal", "rental"):
            require(type(v) is bool, "Expected a sticker flag")
        elif k == "perishable":
            integer(v, 0, 5)
        elif not (k == "enhancement" and v == ""):
            visible_string(v)


def visible_item(c, area):
    fields(c, {"key", "set", "value", "rarity", "modifier", "state", "cost"}, "key", "set", "cost")
    kind = c["set"]
    require(
        kind in SHOPS[area] and re.fullmatch(PREFIX[kind] + r"_[a-z0-9_]+", c["key"]),
        "Unexpected shop item",
    )
    fields(c["cost"], {"buy", "sell"}, "buy", "sell")
    for v in c["cost"].values():
        integer(v)
    if "rarity" in c:
        integer(c["rarity"], 1, 4)
    fields(c.get("value", {}), {"effect"})
    if c.get("value"):
        visible_string(c["value"]["effect"])
    fields(c.get("state", {}), {"debuff"})
    require(type(c.get("state", {}).get("debuff", False)) is bool, "Invalid debuff")
    modifiers(c)


def normalize_deck(s):
    """Drop any incoming order while preserving which visible cards The Pillar marks."""
    cards, marks = s["composition"], s["pillar_marks"]
    require(isinstance(cards, list) and 5 <= len(cards) <= 95, "Provide 5 to 95 visible owned cards")
    require(isinstance(marks, list), "Expected a list of zero-based Pillar indices")
    for index in marks:
        integer(index, 0, len(cards) - 1)
    require(len(set(marks)) == len(marks), "Duplicate Pillar index")
    tagged = []
    for i, c in enumerate(cards):
        fields(c, {"key", "value", "modifier"}, "key", "value", "modifier")
        fields(c["value"], {"rank", "suit", "effect"}, "rank", "suit")
        if "effect" in c["value"]:
            require(
                re.fullmatch(r"\+[0-9]{1,6} extra chips", c["value"]["effect"]),
                "Use a compact bonus such as +30 extra chips",
            )
        rank, suit = c["value"]["rank"], c["value"]["suit"]
        require(
            rank in tuple(RANKS) and suit in tuple(SUITS) and c["key"] == f"{suit}_{rank}",
            "Unknown or inconsistent visible rank and suit",
        )
        modifiers(c, owned=True)
        tagged.append(
            ((SUITS.index(suit), RANKS.index(rank), canonical(c["modifier"]), i in marks), c)
        )
    tagged.sort(key=lambda entry: entry[0])
    s["composition"] = [c for _, c in tagged]
    s["pillar_marks"] = [i for i, (k, _) in enumerate(tagged) if k[-1]]


def read_state(path, cash=None):
    template = load(ROOT / "example.json")
    if path is None:
        state = template
    else:
        require(
            path.is_file() and path.stat().st_size <= 262144, "Choose a shop JSON of at most 256 KiB"
        )
        state = json.loads(path.read_bytes())
    require(
        isinstance(state, dict) and state.keys() == template.keys() and state["state"] == "SHOP",
        "Expected one visible SHOP, without any hidden data or extra fields",
    )
    if cash is not None:
        state["money"] = cash
    integer(state["money"], -20)
    integer(state["ante_num"], 1, 8)
    integer(state["round_num"], 1, 1000)
    fields(state["round"], {"reroll_cost"}, "reroll_cost")
    integer(state["round"]["reroll_cost"])
    vouchers = state["used_vouchers"]
    require(
        isinstance(vouchers, dict)
        and all(
            re.fullmatch(r"v_[a-z0-9_]+", k) and type(v) is int and v == 1
            for k, v in vouchers.items()
        ),
        "Expected a map of owned voucher keys to 1",
    )
    for name in ("blinds", "hands"):
        fields(state[name], template[name], *template[name])
        for key, item in state[name].items():
            spec = template[name][key]
            fields(item, spec, *spec)
            if name == "blinds":
                visible_string(item["name"])
                require(
                    item["type"] == key.upper()
                    and item["status"] in ("UPCOMING", "DEFEATED", "SKIPPED", "SELECT", "CURRENT"),
                    "Unexpected blind type or status",
                )
                integer(item["score"], 1, 100000000)
            else:
                require(item["order"] == spec["order"], "Invalid hand order")
                for field, x in item.items():
                    require(
                        type(x) in (int, float) and 0 <= x <= 1e9 and math.isfinite(x),
                        "Invalid hand statistic",
                    )
                    if field not in ("chips", "mult"):
                        integer(x)
    for name in SHOPS:
        block = state[name]
        fields(block, {"limit", "cards"}, "limit", "cards")
        integer(block["limit"], 0, 10)
        require(
            isinstance(block["cards"], list) and len(block["cards"]) <= block["limit"],
            "Invalid area size",
        )
        for c in block["cards"]:
            visible_item(c, name)
    normalize_deck(state)
    return state
