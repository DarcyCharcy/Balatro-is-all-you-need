"""Hold the R26 reference and allow a single R32 override per eligible store."""

import copy

import adaptive
import baseline
import public_shop
import stack32 as stack
import state_value
from engine import area, mod
from features import vectorize
from policy import interest, price, rent, selling


def dup(p):
    return copy.deepcopy(p, {id(p.w): p.w})


def clamp(x, a=-1, b=1):
    return min(b, max(a, x))


def compact(d):
    return [round(float(x), 7) for x in d]


class Offers(adaptive.Decisions):
    trial = None
    force = None

    def shop(self, s, info, opts, *args):
        res = super().shop(s, info, opts, *args)
        # The shadow R25 call always uses the original utility and action.
        if (
            state_value.probability is baseline.BASE_PROB
            or not self.last
            or self.last.get("eventual") is None
        ):
            return res
        if self.force is not None:
            if self.force not in self.last["value"]:
                raise ValueError("unavailable alternate")
            self.last["chosen"] = self.force
            return self.force
        if not getattr(self, "probe", False):
            return res
        ev = self.last
        vals = ev["value"]
        if len(vals) < 2 or res not in vals:
            return res
        if res == "reroll" and ev["fee"] == 0:
            return res
        best = max(opts, key=lambda c: c[0]) if opts else None
        viable = [res] + sorted(
            [
                k
                for k in vals
                if k != res and vals[res] - vals[k] <= 5.0 and not (k == "reroll" and ev["fee"] == 0)
            ],
            key=lambda k: -vals[k],
        )
        if len(viable) < 2:
            return res
        if "buy" in viable and not best:
            return res
        self.trial = design(s, ev, viable, best)
        return res


def design(s, ev, labels, best):
    js = area(s, "jokers")
    a = s["ante_num"]
    money = s["money"]
    risk = 1 - ev["p"]
    v = ev["eventual"]
    boss = float(s["blinds"]["big"]["status"] in ("DEFEATED", "SKIPPED"))
    fee = ev["fee"]
    f = ev["features"]
    ctx = [
        1.0,
        clamp((a - 4.5) / 1.5),
        boss,
        clamp((money - 25) / 20),
        clamp(risk * 2, 0, 1),
        clamp(v * 2, 0, 1),
        clamp((ev["weak"] - 0.8) * 1.25),
        clamp((ev["reserve"] - money) / 15),
        f.get("again", 0),
        f.get("fade", 0),
        float(len(js) >= s["jokers"]["limit"]),
        f.get("mult", 0),
    ]
    rows = []
    budget = []
    commands = []
    for label in labels:
        price_now = 0
        cashback = 0
        rent_delta = 0
        product = ""
        swap = False
        modifier = {}
        cmd = [label, {}]
        if label == "buy":
            _, kw, sale, meta = best
            category = next(iter(kw))
            i = kw[category]
            c = area(s, dict(card="shop", pack="packs", voucher="vouchers")[category])[i]
            product = c["key"]
            price_now = price(c)
            rent_delta = rent(c)
            modifier = mod(c)
            swap = sale is not None
            if swap:
                cashback = selling(js[sale])
                rent_delta -= rent(js[sale])
                cmd = ["sell", dict(joker=sale)]
            else:
                cmd = ["buy", dict(kw)]
        elif label == "reroll":
            price_now = fee
        else:
            assert label == "next_round"
        left = money + cashback - price_now
        change = interest(s, left) - interest(s, money)
        next_cash = left + interest(s, left) - sum(rent(j) for j in js) - rent_delta
        budget.append([left, change, rent_delta, next_cash])
        commands.append(cmd)
        b = float(label == "buy")
        r = float(label == "reroll")
        # Difference coding leaves the no-purchase transition as the reference.
        x = (
            [u * b for u in ctx]
            + [u * r for u in ctx]
            + [
                clamp((left - money) / 10),
                clamp(change / 2),
                clamp(
                    (
                        min(next_cash, 25)
                        - min(money + interest(s, money) - sum(rent(j) for j in js), 25)
                    )
                    / 8
                ),
                float(left < 25 <= money),
                float(left < 10 <= money),
                float(swap),
                rent_delta / 3,
                float(product.startswith("j_")),
                float(product.startswith("p_")),
                float(product.startswith("v_")),
                b * f.get("planet", 0),
                b * f.get("income", 0),
                b * f.get("carry", 0),
                float(bool(modifier.get("eternal"))),
                float(bool(modifier.get("perishable"))),
                b * clamp(ev.get("offer_change", 0) / 6),
                r * clamp(f.get("hit", 0) * 2),
                r * clamp(f.get("impact", 0) * 4),
                r * float("j_flash" in [j["key"] for j in js]),
                r * clamp(fee / 7),
                clamp(ev["value"][label] / 5),
                float(label == labels[0]),
            ]
        )
        rows.append(compact(x))
    return dict(
        x=rows,
        candidates=labels,
        commands=commands,
        budget=budget,
        ref=labels[0],
        offer=ev.get("offer"),
        a=a,
        r=s["round_num"],
        cash=money,
    )


def eligible(p, s):
    return (
        s.get("state") == "SHOP"
        and 3 <= s["ante_num"] <= 6
        and getattr(p, "considered", None) != s["round_num"]
        and not p.swap
        and not p.lease
        and not any(j.get("key") == "HIDDEN" for j in area(s, "jokers"))
    )


def attempt(actor, s, do_probe):
    actor.adaptive.probe = do_probe
    actor.adaptive.trial = None
    out = actor.vanilla(s)
    info = actor.adaptive.trial
    actor.adaptive.trial = None
    actor.adaptive.probe = False
    if not info or list(out[:2]) != info["commands"][0] or "tiny" not in out[2]:
        return out, None
    return out, info


def forced(actor, s, trial, index):
    actor.adaptive.force = trial["candidates"][index]
    actor.adaptive.probe = False
    try:
        out = actor.vanilla(s)
    finally:
        actor.adaptive.force = None
    if list(out[:2]) != trial["commands"][index]:
        return None
    return out


def factory(hybrid, model, cfg):
    role = "r32"

    class Player(hybrid):
        def __init__(self, w):
            super().__init__(w)
            self.adaptive.__class__ = Offers
            self.considered = None

        def vanilla(self, s):
            return super().next(s)

        def next(self, s):
            if not eligible(self, s):
                return self.vanilla(s)
            initial = dup(self)
            old = copy.deepcopy(s)
            regular, t = attempt(self, s, True)
            if not t:
                return regular
            self.considered = s["round_num"]
            state = public_shop.snapshot(old, initial)["state"]
            v = vectorize(t, state)
            stats = stack.components(model, [dict(x=v)])[0]
            scores = stack.combine(v, stats, cfg)
            idx = scores.index(max(scores))
            out = regular
            if idx:
                altered = forced(initial, old, t, idx)
                if altered is None:
                    return *regular[:2], dict(regular[2], fallback_unavailable=role)
                initial.considered = s["round_num"]
                self.__dict__ = initial.__dict__
                out = altered
            rec = dict(
                t,
                base=list(regular[:2]),
                chosen=list(out[:2]),
                changed=out[:2] != regular[:2],
                scores=scores,
                choice=t["candidates"][idx],
                x62=v,
                component=stats,
            )
            return *out[:2], dict(out[2], tiny=regular[2]["tiny"], **{role: rec})

    return Player
