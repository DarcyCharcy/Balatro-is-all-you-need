"""Rebuild or check the data embedded in the offline results page."""

import argparse
import json
import sys

from verify import CONTRASTS, ROOT, SKILL, RESULTS, check_files, runs, table

sys.path.insert(0, str(SKILL))
from paths40 import canonical, load  # noqa: E402

TARGET = ROOT.parents[1] / "docs/r40/results.html"
START = '<script type="application/json" id="benchmark">'
END = "</script>"


def embedded():
    groups = runs()
    fields = "won ante peak blind score target rounds minus_ante spend exits keep25 rescued changes rejected raw_flag".split()
    differences = {(int(r["group"]), r["pair"]): r for r in table("first-differences.csv")}

    def point(r):
        if not int(r["step"]):
            return None
        return dict(
            step=int(r["step"]),
            ante=int(r["ante"]),
            round=int(r["round"]),
            cash=int(r["balance"]),
            phase=r["phase"],
            a=[r["a"], r["item_a"]],
            b=[r["b"], r["item_b"]],
        )

    entries = []
    for i, group in enumerate(groups, 1):
        item = {k[1:]: {f: v[f] for f in fields} for k, v in group.items()}
        item["first"] = {k[-2:]: point(differences[i, k]) for k in CONTRASTS[:2]}
        entries.append(item)
    cases = {}
    for key, row in load(SKILL / "cases.json.gz").items():
        st = row["state"]
        upcoming = [
            st["blinds"][k]
            for k in ("small", "big", "boss")
            if st["blinds"][k]["status"] not in ("DEFEATED", "SKIPPED")
        ]
        order = sorted(range(len(row["plans"])), key=lambda i: canonical(row["plans"][i]))
        cases[key] = dict(
            cash=st["money"],
            ante=st["ante_num"],
            jokers=[c["key"] for c in st["jokers"]["cards"]],
            next=upcoming[0]["name"],
            target=upcoming[0]["score"],
            options=[row["plans"][i] for i in order],
            utilities=[row["scores"][i] for i in order],
            base=order.index(0),
            choice=order.index(row["accepted"]),
        )
    comparison = load(RESULTS / "summary.json")["contrasts"]
    return dict(
        groups=entries,
        cases=cases,
        intervals={k[-2:]: comparison[k]["ci95_pp"] for k in CONTRASTS[:2]},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Update the embedded JSON only")
    args = parser.parse_args()
    check_files()
    page = TARGET.read_text(encoding="utf-8")
    head, payload = page.split(START)
    old, tail = payload.split(END, 1)
    data = canonical(embedded()).decode().replace("<", r"\u003c")
    if args.write:
        TARGET.write_text(head + START + data + END + tail, encoding="utf-8")
    elif data != old or json.loads(old) != embedded():
        parser.error("Embedded data differs. Rebuild with --write to update it.")
    print("Viewer verified against 500 groups, two comparisons and eight recorded shops.")


if __name__ == "__main__":
    main()
