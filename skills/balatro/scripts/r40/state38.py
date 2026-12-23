"""Public feature schema for the exit value and set-valued action models."""

import math
from collections import Counter
from functools import lru_cache

import focus
import numpy as np
import policy
import scoring
import valuation
from engine import area, mod
from paths40 import MODELS, load
from policy import capacity, interest, potential, rent, selling, target_score, usable
from scoring import active
from sim34 import SLOTS, dimensions, next_slot, paired, weights34

JMAX = 10
BOSSES = (
    "Small Blind",
    "Big Blind",
    "The Hook",
    "The Ox",
    "The House",
    "The Wall",
    "The Wheel",
    "The Arm",
    "The Club",
    "The Fish",
    "The Psychic",
    "The Goad",
    "The Water",
    "The Window",
    "The Manacle",
    "The Eye",
    "The Mouth",
    "The Plant",
    "The Serpent",
    "The Pillar",
    "The Needle",
    "The Head",
    "The Tooth",
    "The Flint",
    "The Mark",
    "Amber Acorn",
    "Verdant Leaf",
    "Violet Vessel",
    "Crimson Heart",
    "Cerulean Bell",
)
VOUCHERS = "grabber nacho_tong wasteful recyclomancy paint_brush palette hieroglyph petroglyph seed_money money_tree director directors_cut retcon antimatter overstock_norm overstock_plus reroll_surplus reroll_glut telescope observatory clearance_sale liquidation blank crystal_ball omen_globe".split()


@lru_cache(None)
def vocab():
    keys = sorted(
        set(load(MODELS / "pools35.json.gz")["offers"])
        | {"j_perkeo", "j_yorick", "j_triboulet", "j_chicot", "j_caino"}
    )
    return {k: i for i, k in enumerate(keys, 2)}


def ci(name):
    return vocab().get(name, 1)


def bound(x, xmin=-2.0, xmax=2.0):
    return max(xmin, min(xmax, float(x)))


def lowlog(x):
    return bound(math.log1p(max(0, x)) / 4)


def style(s, j, position=0):
    k = j.get("key", "")
    t = k[2:]
    m = mod(j)
    p = m.get("perishable")
    return [
        float(x)
        for x in [
            position / 6,
            active(j),
            j.get("rarity", 0) / 4,
            lowlog(scoring.currently(j)),
            bound(selling(j) / 10),
            int(m.get("eternal", False)),
            p is not None,
            (p or 0) / 5,
            bool(m.get("rental")),
            *(m.get("edition") == e for e in ("FOIL", "HOLO", "POLYCHROME", "NEGATIVE")),
            *(
                t in pool
                for pool in (
                    policy.CHIP,
                    policy.FLAT,
                    policy.PRODUCT,
                    policy.ECON,
                    policy.ENGINE,
                    policy.SCALE,
                )
            ),
            valuation.GROW.get(t, 0) / 12,
            valuation.CASH.get(t, 0) / 5,
            valuation.ANCHOR.get(t, 0) / 15,
            bound(potential(j, s, weights34()) / 20) if k.startswith("j_") else 0.0,
        ]
    ]


STYLE = 23


def board(s):
    js = area(s, "jokers")
    active_js = [j for j in js if active(j)]
    costs = sum(rent(j) for j in js)
    cash = s["money"]
    bal = cash + interest(s, cash) - costs
    comp = s.get("composition") or []
    hs = s["hands"]
    v = s.get("used_vouchers") or {}
    slot = next_slot(s)
    cc = Counter(mod(z).get("seal") for z in comp)
    enh = Counter(mod(z).get("enhancement") for z in comp)
    sk = Counter(scoring.suit(z) for z in comp)
    rank = Counter(scoring.rank(z) for z in comp)
    name = s["blinds"]["boss"]["name"]
    st = s["ante_num"]
    n, h, d = dimensions(s, js, s["blinds"][slot]["name"])
    played = sum(z["played"] for z in hs.values())
    pri = focus.favoured(s)
    km = Counter(q["key"][2:] for q in active_js)
    fx = [
        st / 8,
        s["round_num"] / 22,
        bound(math.log1p(target_score(s)) / 12),
        bound(math.log1p(s["blinds"]["boss"]["score"]) / 12),
        *(slot == k for k in SLOTS),
        h / 5,
        d / 4,
        n / 8,
        bound(cash / 35),
        lowlog(cash),
        interest(s, cash) / 5,
        int(cash >= 25),
        int(cash < 10),
        costs / 6,
        bound(bal / 35),
        bound(sum(selling(c) for c in js if usable(c)) / 16),
        capacity(s) / 5,
        len(active_js) / 5,
        len(js) / 5,
        len(v) / 12,
        len(area(s, "consumables")) / 2,
        sum(int(bool(mod(j).get("eternal"))) for j in js) / 5,
        sum(int(mod(j).get("perishable", 8) <= 2) for j in js) / 5,
        sum(int(bool(mod(j).get("rental"))) for j in js) / 5,
        bound(sum(valuation.effective(k, km, s) * c for k, c in km.items()) / 8),
        bound(sum(valuation.GROW.get(k, 0) * c for k, c in km.items()) / 20),
        bound(sum(valuation.ANCHOR.get(k, 0) * c for k, c in km.items()) / 20),
        sum(k in policy.PRODUCT for k in km) / 3,
        sum(k in policy.CHIP for k in km) / 3,
        sum(k in policy.FLAT for k in km) / 3,
        (len(comp) - 52) / 12,
        *(bound(cc[k] / 2) for k in ("BLUE", "PURPLE", "GOLD", "RED")),
        *(
            bound(enh[k] / 3)
            for k in ("GLASS", "STEEL", "GOLD", "MULT", "BONUS", "WILD", "STONE", "LUCKY")
        ),
        bound((max(sk.values(), default=13) - 13) / 6),
        bound((max(rank.values(), default=4) - 4) / 4),
        sum(k.get("modifier", {}).get("edition") is not None for k in comp) / 6,
        sum(z["level"] - 1 for z in hs.values()) / 16,
        bound(max(z["level"] for z in hs.values()) / 10),
        bound(hs[pri]["level"] / 9),
        *(name == k for k in BOSSES),
        *(("v_" + k) in v for k in VOUCHERS),
    ]
    for k in scoring.NAMES:
        t = hs[k]
        fx.extend([lowlog(t["level"] - 1), bound(t["played"] / max(1, played)), int(pri == k)])
    f = [bound(x, -3, 3) for x in fx]
    ids = [ci(c["key"]) for c in js[:JMAX]]
    values = [style(s, q, i) for i, q in enumerate(js[:JMAX])]
    assert all(len(v) == STYLE for v in values)
    ids.extend([0] * (JMAX - len(ids)))
    values.extend([[0.0] * STYLE] * (JMAX - len(values)))
    return f, ids, values


def state_row(s, reps=10, simulation=None):
    f, j, t = board(s)
    sim = paired(s, reps) if simulation is None else simulation
    return f + list(sim), j, t


def state_batch(rows):
    return dict(
        g=np.asarray([z[0] for z in rows], dtype=np.float32),
        ids=np.asarray([z[1] for z in rows], dtype=np.int32),
        j=np.asarray([z[2] for z in rows], dtype=np.float32),
    )
