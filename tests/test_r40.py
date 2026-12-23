"""Offline R40 distribution tests, with no network, game, NumPy or PyTorch required."""

import csv
import gzip
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/balatro"
R40 = SKILL / "scripts/r40"
REPORT = ROOT / "research/r40"
DOCS = ROOT / "docs/r40"


def run(*args, fail=False):
    result = subprocess.run(
        [sys.executable, "-B", *map(str, args)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        encoding="utf-8",
    )
    if fail:
        if result.returncode == 0 or "Traceback" in result.stderr:
            raise AssertionError(result.stdout + result.stderr)
        return result.stderr
    if result.returncode:
        raise AssertionError(result.stdout + result.stderr)
    return result.stdout


def cli(*args):
    return json.loads(run(R40 / "shops.py", *args))


class ShopTests(unittest.TestCase):
    def test_manifest_and_receipts(self):
        m = cli("info")
        self.assertEqual(
            (m["series"], m["variant"], m["members"]), ("R40", "P0", ["valueA", "valueB", "g2"])
        )
        self.assertEqual(m["paired"]["wins"], {"R25": 56, "R32": 57, "R40": 75})
        self.assertEqual(m["cases"], [38, 50, 73, 91, 94, 278, 312, 345])
        self.assertEqual(
            m["sha256"]["checkpoint/g2.pt"],
            "2c4260ab06e8831064edeb349b607566f5de81a64c49a22df2167c0f172138e4",
        )
        self.assertEqual(
            m["r25_sha256"],
            hashlib.sha256((R40.parent / "r32/checkpoint/r25.json").read_bytes()).hexdigest(),
        )

    def test_same_voucher_different_endings(self):
        for group, cash, won in [(91, 24, 1), (345, 20, 0)]:
            r = cli("case", group)
            self.assertEqual(r["choice"]["name"], "v_hieroglyph")
            self.assertEqual(r["choice"]["cash_after_plan"], cash - 10)
            self.assertEqual(r["reference"]["op"], "next_round")
            self.assertEqual(r["final_results"]["R40"]["won"], won)
            self.assertEqual(r["final_results"]["R32"]["won"], 1 - won)
            self.assertEqual(r["ranked"][0], r["choice"])
            self.assertEqual(r["mode"], "recorded")

    def test_quiz_hides_answer_and_rank(self):
        for lang in ("zh", "en"):
            quiz = cli("case", "91", "--prompt", lang)
            self.assertEqual(set(quiz), {"group", "question", "state", "options"})
            self.assertEqual(quiz["state"], json.loads((R40 / "example.json").read_bytes()))
            self.assertEqual(len(quiz["options"]), 6)
            self.assertEqual(
                quiz["options"],
                sorted(
                    quiz["options"],
                    key=lambda p: json.dumps(p, sort_keys=True, separators=(",", ":")),
                ),
            )
            for private in (
                "seed",
                "accepted",
                "scores",
                "q_digest",
                "outcomes",
                "features",
                "inv_revision",
                "hidden",
                "utility",
            ):
                self.assertNotIn('"' + private + '"', json.dumps(quiz))
        self.assertIn("Try group", run(R40 / "shops.py", "case", 0, fail=True))

    def test_all_examples_are_first_changes(self):
        data = json.loads(gzip.decompress((R40 / "cases.json.gz").read_bytes()))
        with (REPORT / "results/first-differences.csv").open(encoding="utf-8") as f:
            diffs = {r["group"]: r for r in csv.DictReader(f) if r["pair"] == "r40-r25"}
        ops = Counter()
        for key, row in data.items():
            self.assertGreater(row["accepted"], 0)
            t = diffs[key]
            self.assertEqual((t["phase"], t["same_shop"]), ("SHOP", "True"))
            s = row["state"]
            self.assertEqual(
                [s["money"], s["round_num"], s["ante_num"]],
                [int(t[k]) for k in ("balance", "round", "ante")],
            )
            ops[row["plans"][row["accepted"]]["op"]] += 1
            for side, j in [("a", row["accepted"]), ("b", 0)]:
                p = row["plans"][j]
                self.assertEqual(t[side], "sell" if p["op"] == "swap" else p["op"])
                if t["item_" + side]:
                    self.assertEqual(t["item_" + side], p.get("sold", p["name"]))
        self.assertEqual(ops, dict(next_round=2, swap=2, buy=2, reroll=2))

    def test_input_rejects_hidden_and_invalid_data_before_scoring(self):
        def bad_value(s):
            s["hands"]["Flush"]["chips"] = float("nan")

        cases = [
            lambda s: s.update(seed="test"),
            lambda s: s["composition"][0].update(key="HIDDEN"),
            lambda s: s["shop"]["cards"][0].update(state={"hidden": True}),
            lambda s: s["hands"].pop("Pair"),
            lambda s: s["blinds"].update(future={}),
            lambda s: s["jokers"]["cards"][0].update(id=906),
            lambda s: s["pillar_marks"].append(999),
            lambda s: s.update(composition=s["composition"] * 2),
            lambda s: s.update(state="SELECTING_HAND"),
            bad_value,
        ]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "invalid.json"
            for change in cases:
                s = json.loads((R40 / "example.json").read_bytes())
                change(s)
                path.write_text(json.dumps(s), encoding="utf-8")
                error = run(R40 / "shops.py", "shop", "--state", path, fail=True)
                self.assertNotIn("Build the local", error)
                self.assertNotIn("No module", error)

    def test_deck_order_is_discarded_and_pillar_follows_the_card(self):
        code = """
import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from observation40 import read_state
from paths40 import load
from tempfile import TemporaryDirectory
import json
with TemporaryDirectory() as d:
    original=read_state(None)
    alt=load(Path(sys.argv[1])/"example.json")
    alt["composition"].reverse()
    alt["pillar_marks"]=[len(alt["composition"])-1-i for i in alt["pillar_marks"]]
    path=Path(d)/"reverse.json"
    path.write_text(json.dumps(alt))
    assert read_state(path)==original
    assert read_state(path,11)["money"]==11
    print("ok")
"""
        self.assertEqual(run("-c", code, R40).strip(), "ok")

    def test_standalone_and_corrupt_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "isolated skill" / "balatro"
            shutil.copytree(SKILL, dest, ignore=shutil.ignore_patterns(".build", "__pycache__"))
            cmd = dest / "scripts/r40/shops.py"
            self.assertEqual(json.loads(run(cmd, "case", 50))["choice"]["sold"], "j_even_steven")
            self.assertIn("Build the local", run(cmd, "shop", fail=True))
            (cmd.parent / "checkpoint/p0.json").write_bytes(b"{}")
            self.assertIn("Checksum mismatch", run(cmd, "info", fail=True))

    @unittest.skipUnless(shutil.which("c++") and sys.platform in ("linux", "darwin"), "needs C++17")
    def test_score_fixtures_in_clean_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "clean build" / "balatro"
            shutil.copytree(SKILL, dest, ignore=shutil.ignore_patterns(".build", "__pycache__"))
            cmd = dest / "scripts/r40/shops.py"
            self.assertEqual(len(json.loads(run(cmd, "build"))["built"]), 2)
            check = json.loads(run(cmd, "self-test"))
            self.assertEqual(check["passed"], 9)
            rows = {r["test"]: r["scores"] for r in check["tests"]}
            self.assertEqual(rows["ordered"], [64 * 16])
            self.assertEqual(rows["red_glass"], [74 * 32])
            self.assertEqual(rows["add_then_product"], [64 * 24])


class ReportTests(unittest.TestCase):
    def test_paired_results_and_recording_counts(self):
        report = json.loads(run(REPORT / "verify.py", "--shops"))
        self.assertEqual(report["groups"], 500)
        self.assertEqual(report["runs"], 1500)
        self.assertEqual(report["shops"]["r40"], 12840)
        self.assertEqual(report["shops"]["r32"], 2789)
        self.assertEqual(sum(report["shops"]["changes"].values()), 1570)

    def test_viewer_and_cover_come_from_the_same_groups(self):
        self.assertIn("500 groups", run(REPORT / "viewer.py"))
        html = (DOCS / "results.html").read_text(encoding="utf-8")
        raw = html.split('<script type="application/json" id="benchmark">')[1].split("</script>")[0]
        self.assertNotIn('"seed"', raw)
        data = json.loads(raw)
        self.assertEqual(len(data["groups"]), 500)
        self.assertEqual(len(data["cases"]), 8)
        colors = {2: "#CBF48A", 1: "#FFAE85", 3: "#95CFFF", 0: "#486570"}
        expected = [colors[2 * g["40"]["won"] + g["32"]["won"]] for g in data["groups"]]
        for name in ("cover.svg", "cover-zh.svg"):
            cells = ET.parse(DOCS / name).findall(".//{http://www.w3.org/2000/svg}rect")
            self.assertEqual([x.attrib["fill"] for x in cells if x.get("height") == "9.4"], expected)


if __name__ == "__main__":
    unittest.main()
