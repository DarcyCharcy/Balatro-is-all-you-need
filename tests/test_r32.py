"""Exercise offline R32 from a standalone copy. No optional libraries required."""

import gzip
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/balatro"
PATH = SKILL / "scripts/r32/shops.py"


def run(path, *args, ok=True):
    result = subprocess.run(
        [sys.executable, "-B", "-S", str(path), *args],
        cwd=path.parent,
        text=True,
        capture_output=True,
        timeout=30,
    )
    if ok:
        if result.returncode:
            raise AssertionError(result.stderr)
        return json.loads(result.stdout)
    if result.returncode != 2 or "Traceback" in result.stderr:
        raise AssertionError(result.stderr)
    return result.stderr


class R32Tests(unittest.TestCase):
    def test_release_files(self):
        info = run(PATH, "info")
        self.assertEqual(info["generation"], 2)
        self.assertEqual(info["validation_cases"], 286)
        self.assertEqual(info["input_width"], 62)
        self.assertAlmostEqual(sum(info["blend"].values()), 1)

    def test_held_out_cases_and_distinct_routes(self):
        first = run(PATH, "case", "58")
        self.assertEqual(
            (first["ante"], first["cash"], first["r31"], first["r32"]), (4, 25, "next_round", "reroll")
        )
        self.assertEqual(
            [(r["action"], r["exit_cash"], r["blinds_passed"]) for r in first["routes"]],
            [("next_round", 25, 4), ("reroll", 20, 2)],
        )
        second = run(PATH, "case", "63")
        self.assertEqual(second["offer"], "p_arcana_normal_3")
        self.assertEqual([r["blinds_passed"] for r in second["routes"]], [0, 4])
        self.assertEqual(second["r32"], "reroll")

    def test_features_are_separate(self):
        row = run(PATH, "case", "58", "--features")
        self.assertEqual(set(row), {"x"})
        self.assertEqual([len(r) for r in row["x"]], [62, 62])
        self.assertEqual(row["x"][0][:19], row["x"][1][:19])
        self.assertEqual(row["x"][0][19:22], [0, 0, 1])
        self.assertEqual(row["x"][1][19:22], [0, 1, 0])

    def test_prompt_omits_outcomes(self):
        scene = run(PATH, "case", "58", "--prompt", "zh")
        self.assertEqual((scene["cash"], scene["target"], scene["next_blind"]), (25, 13500, "大盲注"))
        self.assertEqual(scene["immediate_cash"], {"reroll": 20, "next_round": 25})
        self.assertEqual(len(scene["jokers"]), 5)
        self.assertTrue(set(scene).isdisjoint({"r31", "r32", "routes", "scores", "outcomes"}))
        self.assertEqual(run(PATH, "case", "63", "--prompt", "en")["offer"], "Arcana Pack")

    def test_replay_matches_model_data(self):
        html = (ROOT / "docs/r32/shops.html").read_text(encoding="utf-8")
        match = re.search(r'<script id="cases-data" type="application/json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(match)
        viewer = json.loads(match.group(1))
        cases = json.loads(gzip.decompress(PATH.with_name("cases.json.gz").read_bytes()))
        table = json.loads(gzip.decompress(PATH.with_name("table.json.gz").read_bytes()))
        self.assertEqual(
            table["names"], json.loads(re.search(r"^const names=(.*);$", html, re.M).group(1))
        )
        self.assertEqual([len(viewer), len(cases), len(table["shops"])], [286] * 3)
        self.assertEqual(sum(r["left"] != r["right"] for r in viewer), 119)
        self.assertEqual(sum(r["cash"] == 25 for r in viewer), 12)
        self.assertEqual(sum(len({p[3] == 4 for p in r["plans"]}) > 1 for r in viewer), 32)
        for shown, row, context in zip(viewer, cases, table["shops"]):
            t = row["t"]
            self.assertEqual([shown[k] for k in ("ante", "round", "cash")], [t["a"], t["r"], t["cash"]])
            self.assertEqual({k: shown[k] for k in context}, context)
            for model, col in (("r31", "left"), ("r32", "right")):
                values = row["predictions"][model]
                self.assertEqual(shown[col], values.index(max(values)))
            self.assertEqual(
                shown["plans"],
                [
                    [
                        action,
                        t["after"][i],
                        outcome["cash"],
                        outcome["passed"],
                        row["predictions"]["r32"][i],
                    ]
                    for i, (action, outcome) in enumerate(zip(t["candidates"], row["outcomes"]))
                ],
            )

    def test_visible_state_only_and_bad_inputs(self):
        for number in ["0", "287"]:
            self.assertIn("between 1 and", run(PATH, "case", number, ok=False))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            s = json.loads(PATH.with_name("example.json").read_bytes())
            s["seed"] = "unwanted"
            path.write_text(json.dumps(s))
            self.assertIn("visible fields", run(PATH, "shop", "--state", str(path), ok=False))
            del s["seed"]
            s["jokers"]["cards"][0]["state"] = {"hidden": True}
            path.write_text(json.dumps(s))
            self.assertIn("hidden", run(PATH, "shop", "--state", str(path), ok=False))
            path.write_text('{"x":[],"y":[1]}')
            self.assertIn("Only the x matrix", run(PATH, "rank", str(path), ok=False))
            path.write_text('{"x":[[1],[2]]}')
            self.assertIn("62 finite", run(PATH, "rank", str(path), ok=False))

    def test_portable_and_detects_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "standalone copy" / "balatro"
            shutil.copytree(SKILL, target, ignore=shutil.ignore_patterns(".build", "__pycache__"))
            script = target / PATH.relative_to(SKILL)
            self.assertEqual(run(script, "case"), run(PATH, "case"))
            (script.parent / "checkpoint/duel.pt").write_bytes(b"incorrect")
            self.assertIn("Digest mismatch", run(script, "info", ok=False))
            self.assertFalse((target / "scripts/red_gold/.build").exists())

    def test_public_evaluation(self):
        report = run(ROOT / "research/r32/verify.py")
        self.assertEqual(
            (report["games"], report["paired_groups"], report["pair_tests"]), (600, 100, 15)
        )
        self.assertEqual(report["wins"], dict(R25=17, R28=14, R29=14, R30=16, R31=16, R32=14))
        self.assertEqual((report["test_decisions"], report["scored_options"]), (2428, 5163))


if __name__ == "__main__":
    unittest.main()
