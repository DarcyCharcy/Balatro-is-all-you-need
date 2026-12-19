"""Select a legal Blueprint / Brainstorm target using only the currently visible hand."""

from engine import area, flags, mod
from sampling import probe
from scoring import Hand, active, jnames


def applied_order(s, regular):
    js = area(s, "jokers")
    names = jnames(s)
    if not ("j_brainstorm" in names or "j_blueprint" in names):
        return regular
    if any(flags(j).get("hidden") for j in js) or "j_ceremonial" in names:
        return regular
    copying = [i for i in regular if js[i]["key"] == "j_blueprint" and active(js[i])]
    bs = [i for i in regular if js[i]["key"] == "j_brainstorm" and active(js[i])]
    left = [i for i in regular if i not in copying + bs]
    targetable = [i for i in left if active(js[i])]
    if not targetable:
        return regular
    if s["state"] == "SHOP":
        # Switch back to a scoring ability after the blind has actually started.
        for k in ("j_burglar", "j_certificate", "j_cartomancer", "j_riff_raff", "j_marble"):
            if k not in names:
                continue
            if k == "j_riff_raff" and len(js) >= s["jokers"]["limit"] - 1:
                continue
            if k == "j_marble" and not ("j_hologram" in names or "j_stone" in names):
                continue
            if k == "j_cartomancer" and len(area(s, "consumables")) >= s["consumables"]["limit"] - 1:
                continue
            target = next(i for i in targetable if js[i]["key"] == k)
            return copying + [target] + [i for i in left if i != target] + bs
        return regular
    if (
        s["state"] != "SELECTING_HAND"
        or not 1 <= len(area(s, "hand")) <= 11
        or any(flags(c).get("hidden") for c in area(s, "hand"))
    ):
        return regular
    if (
        "j_burnt" in names
        and s["round"]["discards_left"] > 0
        and not s["round"]["discards_used"]
        and s["round"]["hands_left"] > 1
        and not any(flags(c).get("forced") for c in area(s, "hand"))
        and not s.get("mouth_lock")
        and not any(
            b.get("name") in ("The Mouth", "The Needle") and b.get("status") == "CURRENT"
            for b in s["blinds"].values()
        )
    ):
        target = next(i for i in targetable if js[i]["key"] == "j_burnt")
        return copying + [target] + [i for i in left if i != target] + bs
    if (
        "j_dna" in names
        and s["round"]["hands_played"] == 0
        and s["round"]["hands_left"] >= 3
        and s["ante_num"] <= 6
        and any(mod(c).get("seal") == "BLUE" and active(c) for c in area(s, "hand"))
        and not any(flags(c).get("forced") for c in area(s, "hand"))
    ):
        target = next(i for i in targetable if js[i]["key"] == "j_dna")
        return copying + [target] + [i for i in left if i != target] + bs
    if "j_four_fingers" in names:
        return regular

    def lines():
        yield tuple(regular)
        for target in targetable if bs else [None]:
            if target is None:
                base = list(left)
            else:
                base = [target] + [q for q in left if q != target]
                # Brainstorm resolves in its own slot; a duplicated additive effect
                # should resolve before ordinary multiplicative Jokers.
                if js[target]["key"] in (
                    "j_green_joker",
                    "j_half",
                    "j_abstract",
                    "j_supernova",
                    "j_trousers",
                    "j_gros_michel",
                    "j_smiley",
                    "j_square",
                    "j_ride_the_bus",
                    "j_red_card",
                    "j_flash",
                    "j_popcorn",
                    "j_fortune_teller",
                ):
                    base = base[:1] + bs + base[1:]
                else:
                    base += bs
            for right in targetable if copying else [None]:
                if right is None:
                    yield tuple(base)
                    continue
                i = base.index(right)
                yield tuple(base[:i] + copying + base[i:])

    best = -1.0
    order = regular
    for line in dict.fromkeys(lines()):
        candidates = [js[i] for i in line]
        h = Hand(s, candidates)
        score = probe(h)
        if score > best:
            order = list(line)
            best = score
    return order
