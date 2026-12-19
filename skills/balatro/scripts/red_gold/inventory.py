"""Approximate deck composition from visible history. This never reads the stock.

Indices and IDs are used for visible-card bookkeeping only. The synthetic
catalogue is initialized in rank/suit order and never uses a live deck order.
A face-down card cannot enter the index, even if a caller accidentally passed an ID.
"""

from engine import area, desc, flags, mod
from scoring import RANK, SUITS, jnames


def visible(c):
    value = c.get("value") or {}
    return (
        not flags(c).get("hidden")
        and c.get("key") != "HIDDEN"
        and c.get("id") is not None
        and (value.get("rank") in RANK[2:] if value.get("rank") else False)
        and (value.get("suit") in SUITS if value.get("suit") else False)
    )


def plain(r, st):
    return dict(value={"rank": r, "suit": st}, key=st + "_" + r, modifier={})


def card(c):
    v = c["value"]
    cp = plain(v["rank"], v["suit"])
    cp["modifier"] = {k: t for k, t in mod(c).items() if k in ("edition", "seal", "enhancement") and t}
    if "extra" in desc(c):
        cp["value"]["effect"] = desc(c)
    return cp


def identity(c):
    return (c["key"], tuple(sorted(mod(c).items())), desc(c))


SUIT = {"c_moon": "C", "c_sun": "H", "c_world": "S", "c_star": "D"}
ENH = {
    "c_chariot": "STEEL",
    "c_devil": "GOLD",
    "c_justice": "GLASS",
    "c_empress": "MULT",
    "c_magician": "LUCKY",
    "c_heirophant": "BONUS",
    "c_tower": "STONE",
    "c_lovers": "WILD",
}
SEAL = {"c_trance": "BLUE", "c_talisman": "GOLD", "c_medium": "PURPLE", "c_deja_vu": "RED"}


class PublicDeck:
    def __init__(self):
        self.slots = [plain(r, t) for t in SUITS for r in RANK[2:]]
        self.assigned = {}
        self.free = set(range(52))
        self.seen = set()
        self.played = set()
        self.removed = set()
        self.round = None
        self.ante = None
        self.version = 0

    def _set(self, i, c):
        if self.slots[i] != c:
            self.slots[i] = c
            self.version += 1
        if i in self.removed:
            self.removed.discard(i)
            self.version += 1

    def _acquire(self, c, new=False):
        if not visible(c):
            return None
        z = c["id"]
        candidate = card(c)
        i = self.assigned.get(z)
        if i is None:
            if not new:
                matches = [j for j in sorted(self.free) if self.slots[j]["key"] == candidate["key"]]
                if matches:
                    i = max(matches, key=lambda ix: identity(self.slots[ix]) == identity(candidate))
            if i is None:
                if len(self.slots) > 90:
                    return None
                i = len(self.slots)
                self.slots.append(candidate)
                self.version += 1
            self.free.discard(i)
            self.assigned[z] = i
        self._set(i, candidate)
        return i

    def observe(self, s):
        if s["ante_num"] != self.ante:
            self.ante = s["ante_num"]
            self.played.clear()
        if s["round_num"] != self.round:
            self.round = s["round_num"]
            self.seen.clear()
        if s["state"] not in ("SELECTING_HAND", "SMODS_BOOSTER_OPENED"):
            return
        for c in area(s, "hand"):
            i = self._acquire(c)
            if i is not None and s["state"] == "SELECTING_HAND":
                self.seen.add(i)

    def snapshot(self, s):
        self.observe(s)
        regular = [c for i, c in enumerate(self.slots) if i not in self.removed]
        stock = [
            (c, i in self.played)
            for i, c in enumerate(self.slots)
            if i not in self.seen and i not in self.removed
        ]
        positions = [i for i in range(len(self.slots)) if i not in self.removed]
        marks = [j for j, i in enumerate(positions) if i in self.played]
        return dict(s, composition=regular, unseen=stock, inv_revision=self.version, pillar_marks=marks)

    def record(self, old, method, kw, item, new):
        # Do not index other pack offerings; they were never owned.
        if method == "pack" and "card" in kw:
            selected = area(old, "pack")[kw["card"]]
            if selected.get("set", "").upper() in ("DEFAULT", "ENHANCED"):
                self._acquire(selected, True)
        if method not in ("pack", "use", "play", "discard"):
            return
        ids = kw.get("targets" if method == "pack" else "cards", [])
        if not ids:
            return
        oldhand = area(old, "hand")
        if any(i >= len(oldhand) or not visible(oldhand[i]) for i in ids):
            return
        slots = [self._acquire(oldhand[i]) for i in ids]
        if any(v is None for v in slots):
            return
        if method == "play":
            self.played.update(slots)
            return
        if (
            method == "discard"
            and "j_trading" in jnames(old)
            and len(slots) == 1
            and old["round"]["discards_used"] == 0
        ):
            self.removed.update(slots)
            self.version += 1
            return
        if item == "c_hanged_man":
            self.removed.update(slots)
            self.version += 1
            return
        if item == "c_death" and len(slots) == 2:
            self._set(slots[0], self.slots[slots[1]])
        if item == "c_cryptid" and len(slots) == 1 and len(self.slots) < 85:
            for _ in range(2):
                self.free.add(len(self.slots))
                self.slots.append(self.slots[slots[0]])
            self.version += 1
        if item not in SUIT and item not in ENH and item not in SEAL and item != "c_strength":
            return
        for i in slots:
            oldcard = self.slots[i]
            v = dict(oldcard["value"])
            md = dict(mod(oldcard))
            if item in SUIT:
                v["suit"] = SUIT[item]
            if item in ENH:
                md["enhancement"] = ENH[item]
            if item in SEAL:
                md["seal"] = SEAL[item]
            if item == "c_strength":
                v["rank"] = RANK[2 + (RANK.index(v["rank"]) - 1) % 13]
            self._set(i, dict(value=v, key=v["suit"] + "_" + v["rank"], modifier=md))


def notes(s):
    totals = {"gold": 0, "blue": 0, "purple": 0, "lucky": 0, "steel": 0, "glass": 0, "red": 0}
    for c in s.get("composition", ()):
        m = mod(c)
        for t in ("gold", "steel", "glass", "lucky"):
            totals[t] += int(m.get("enhancement") == t.upper())
        for t in ("red", "blue", "purple"):
            totals[t] += int(m.get("seal") == t.upper())
    return totals
