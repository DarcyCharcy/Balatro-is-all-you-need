"""R33: enumerate independent visible shelf objects and legal sale/purchase pairs.
The anchor's proposal is retained even if it was not selected by our prior.
The shop is re-observed between a sale and its contingent purchase.
"""

import power
from engine import area, flags, mod
from policy import capacity, potential, price, rent, selling, usable
from scoring import active

AREAS = {"card": "shop", "voucher": "vouchers", "pack": "packs"}


def key(a):
    return (a["op"], a.get("slot", ""), a.get("index", -1), a.get("sell", -1))


def buy_id(a):
    return a.get("slot", ""), a.get("index", -1)


def what(s, a):
    return area(s, AREAS[a["slot"]])[a["index"]] if "slot" in a else {}


def past(s, a):
    return area(s, "jokers")[a["sell"]] if "sell" in a else {}


def command(a):
    if "sell" in a:
        return "sell", {"joker": a["sell"]}
    if "slot" in a:
        return "buy", {a["slot"]: a["index"]}
    return a["op"], {}


def legal(s, invalid=(), blocked=(), refills=0, cap=11):
    """No RNG, hidden-card data, order of stock or prefiltered R25 offer list."""
    js = area(s, "jokers")
    money = s["money"]
    space = capacity(s)
    out = [dict(op="next_round", name="leave", cost=0)]
    rc = s["round"].get("reroll_cost", 5)
    if 0 <= rc <= money and "reroll" not in invalid and refills < cap:
        out.append(dict(op="reroll", name="reroll", cost=rc))
    sales = [
        (n, c)
        for n, c in enumerate(js)
        if usable(c) and ("sell" + c["key"]) not in invalid and c["key"] not in blocked
    ]
    for slot, zone in AREAS.items():
        for i, c in enumerate(area(s, zone)):
            if c["key"] == "HIDDEN" or flags(c).get("hidden") or c["key"] in invalid:
                continue
            j = c["key"].startswith("j_")
            negative = mod(c).get("edition") == "NEGATIVE"
            cost = price(c)
            a = dict(op="buy", slot=slot, index=i, name=c["key"], cost=cost)
            if j:
                if (space > 0 or negative) and money >= cost:
                    out.append(a)
                if (space <= 0 and not negative) or money < cost:
                    for n, d in sales:
                        # A negative joker takes its slot with it. A charged Invisible Joker can replace itself.
                        if not negative and space + 1 - int(mod(d).get("edition") == "NEGATIVE") < 1:
                            continue
                        if d["key"] == "j_invisible" and power.currently(d) == 2:
                            continue
                        credit = selling(d)
                        if credit + money >= cost:
                            out.append(dict(a, op="swap", sell=n, sold=d["key"], credit=credit))
            elif cost <= money and (slot != "card" or capacity(s, "consumables") > 0 or negative):
                out.append(a)
    return out


def preliminary(s, a, w):
    """Only a sampling prior, never a label, purchase mask or forbidden joker list."""
    if a["op"] == "next_round":
        return 0.0
    if a["op"] == "reroll":
        return 3.0 - 0.4 * a["cost"]
    t = a["name"]
    c = what(s, a)
    if t.startswith("j_"):
        old = past(s, a)
        v = potential(c, s, w) - rent(c) * 0.7
        if old:
            v -= potential(old, s, w) * float(active(old)) - 0.7 * rent(old)
        return v - 0.22 * a["cost"]
    if t.startswith("p_"):
        return (5.0 if "buffoon" in t else 3.0) - 0.12 * a["cost"]
    if t.startswith("v_"):
        return 1.0
    return 2.0


def allowed(s):
    return (
        s.get("state") == "SHOP"
        and 1 <= s["ante_num"] <= 8
        and not any(
            c.get("key") == "HIDDEN" or flags(c).get("hidden")
            for z in ("jokers", "shop", "packs", "vouchers", "consumables")
            for c in area(s, z)
        )
    )


class Anchor(power.Actor):
    """Use the anchor policy once. Restore only transaction bookkeeping when substituting."""

    record40 = True
    pending40 = None
    point40 = None

    def _prepare40(self):
        return dict(
            refills=self.refills,
            purchases=self.purchases,
            sold=set(self.sold),
            cache=self.cache,
            tracecount=len(self.traces),
            swap=self.swap,
        )

    def shop(self, s):
        if self.pending40:
            alt = self.pending40
            self.pending40 = None
            market = area(s, "shop")
            i = alt["index"]
            if (
                i < len(market)
                and market[i]["key"] == alt["name"]
                and price(market[i]) <= s["money"]
                and (capacity(s) > 0 or mod(market[i]).get("edition") == "NEGATIVE")
                and alt["name"] not in self.invalid
            ):
                self.purchases += 1
                self.bought40 = True
                return "buy", {"card": i}
            self.stale40 = True
        if not self.record40 or not allowed(s) or self.swap or self.lease or self.purchases >= 15:
            return super().shop(s)
        prev = self._prepare40()
        out = super().shop(s)
        if self.lease or not (
            out[0] in ("buy", "reroll", "next_round") or (out[0] == "sell" and self.swap)
        ):
            return out
        candidates = legal(s, self.invalid, prev["sold"], prev["refills"])
        same = [
            i
            for i, a in enumerate(candidates)
            if command(a) == out and (out[0] != "sell" or a["index"] == self.swap[0])
        ]
        if len(same) != 1 or len(candidates) < 2:
            return out
        first = candidates.pop(same[0])
        candidates.insert(0, first)
        assert len(set(key(a) for a in candidates)) == len(candidates)
        self.point40 = (prev, candidates)
        return out

    def next(self, s):
        self.point40 = None
        self.bought40 = False
        self.stale40 = False
        regular = super().next(s)
        if self.point40 and tuple(regular[:2]) != command(self.point40[1][0]):
            self.point40 = None
        if self.bought40 or self.stale40:
            return *regular[:2], dict(regular[2], r40_swap_completed=self.bought40)
        return regular

    def replace40(self, s, a):
        prev, plans = self.point40
        if a == plans[0]:
            return command(a)
        assert a in plans
        for name in ("purchases", "refills", "sold", "swap", "cache"):
            setattr(self, name, prev[name])
        del self.traces[prev["tracecount"] :]
        if a["op"] == "buy":
            self.purchases += 1
        if a["op"] == "swap":
            self.pending40 = a
            self.sold.add(a["sold"])
        if a["op"] == "reroll":
            self.refills += 1
        if a["op"] == "next_round":
            self.cache = list(area(s, "jokers"))
        if self.adaptive:
            self.adaptive.last = None
        return command(a)
