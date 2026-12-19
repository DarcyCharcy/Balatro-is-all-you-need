"""Small, allowlisted shop snapshots for post-game policy comparisons.

Only include items in the current shop or already owned, and the unshuffled
inventory inferred from publicly visible changes. Never record the draw pile,
an unknown card, a run key or the random source.
"""

from engine import area, desc, flags, mod


def brief(c):
    if flags(c).get("hidden") or c.get("key") == "HIDDEN":
        return {"key": "HIDDEN", "set": "UNKNOWN", "state": {"hidden": True}}
    out = {k: c[k] for k in ("key", "set", "rarity") if k in c}
    if desc(c):
        out["value"] = {"effect": desc(c)}
    if c.get("cost"):
        out["cost"] = {k: v for k, v in c["cost"].items() if k in ("buy", "sell")}
    if mod(c):
        out["modifier"] = mod(c)
    if flags(c).get("debuff"):
        out["state"] = {"debuff": True}
    return out


def snapshot(s, p):
    state = {k: s[k] for k in ("money", "ante_num", "round_num", "state", "inv_revision") if k in s}
    state["used_vouchers"] = {k: 1 for k in (s.get("used_vouchers") or {})}
    state["round"] = {"reroll_cost": s["round"].get("reroll_cost", 5)}
    state["blinds"] = {
        k: {x: b.get(x) for x in ("type", "name", "score", "status")} for k, b in s["blinds"].items()
    }
    state["hands"] = {
        k: {f: r[f] for f in ("order", "chips", "mult", "level", "played", "played_this_round") if f in r}
        for k, r in s["hands"].items()
    }
    for name in ("jokers", "consumables", "shop", "packs", "vouchers"):
        state[name] = {
            "cards": [brief(c) for c in area(s, name)],
            "limit": (s.get(name) or {}).get("limit", 0),
        }
    state["composition"] = s.get("composition") or []
    state["pillar_marks"] = s.get("pillar_marks") or []
    flags0 = {
        "sold": sorted(p.sold),
        "invalid": sorted(p.invalid),
        "prev_key": p.prev_key,
        "refills": p.refills,
        "purchases": p.purchases,
        "swap": p.swap,
        "lease": getattr(p, "lease", None),
    }
    if s.get("ante_num") == 8 and getattr(p, "eighth_big_tag", ""):
        flags0["eighth_big_tag"] = p.eighth_big_tag
    return {"state": state, "context": flags0}


def restore(snap, actor):
    state = snap["state"]
    for name, value in snap["context"].items():
        if name == "sold" or name == "invalid":
            value = set(value)
        setattr(actor, name, value)
    # Surrogate labels distinguish visible offers from owned Jokers in a replay.
    for a, name in enumerate(("jokers", "consumables", "shop", "packs", "vouchers")):
        for i, c in enumerate(area(state, name)):
            if c["key"] != "HIDDEN":
                c["id"] = a * 100 + i
    return state
