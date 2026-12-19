"""Check the public model as it would run from an isolated skill installation."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "balatro"
MODEL = SKILL / "scripts" / "red_gold"
RESULTS = SKILL / "references" / "r22-results.json"
CAN_BUILD = sys.platform in ("linux", "darwin") and shutil.which("c++") is not None


def invoke(script, *args, cwd=None, success=True):
    p = subprocess.run(
        [sys.executable, "-B", "-S", str(script), *args],
        text=True,
        capture_output=True,
        timeout=90,
        cwd=cwd,
    )
    if success:
        if p.returncode:
            raise AssertionError(p.stderr)
        return p.stdout
    if p.returncode != 2 or "Traceback" in p.stderr:
        raise AssertionError((p.returncode, p.stderr))
    return p.stderr


def install(folder):
    dst = Path(folder) / "custom dir" / "balatro"
    shutil.copytree(SKILL, dst, ignore=shutil.ignore_patterns(".build", "__pycache__", ".*_cache"))
    return dst / "scripts" / "red_gold" / "advise.py"


class SnapshotTests(unittest.TestCase):
    def test_digest_and_profile(self):
        info = json.loads(invoke(MODEL / "advise.py", "info"))
        data = (MODEL / "r22.json").read_bytes()
        meta = json.loads(RESULTS.read_text(encoding="utf-8"))
        self.assertEqual(info["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(info["sha256"], meta["file_sha256"])
        self.assertEqual(info["snapshot_update"], 53)
        self.assertEqual(info["scalar_count"], 48)
        self.assertEqual(info["market_trial"], 0)
        self.assertEqual(len(info["decision_entries"]), 9)
        self.assertEqual(info["decision_entries"]["offers"], 448)
        w = json.loads(data)
        self.assertFalse(w["_study"])
        self.assertEqual(w["_policy_noise"], 0)

    def test_results_keep_training_and_evaluations_separate(self):
        groups = json.loads(RESULTS.read_text(encoding="utf-8"))["groups"]
        self.assertEqual(len(groups), 7)
        for g in groups:
            self.assertEqual(len(g["ante_counts"]), 8)
            self.assertEqual(sum(g["ante_counts"]), g["games"])
            self.assertLessEqual(g["wins"], g["ante_counts"][-1])
        for arm, expected in [("training", (860, 82)), ("before", (150, 19)), ("after", (150, 17))]:
            rows = [row for row in groups if row["arm"] == arm]
            self.assertEqual(tuple(sum(r[field] for r in rows) for field in ("games", "wins")), expected)
            if arm != "training":
                self.assertEqual(sorted(r["update"] for r in rows), [16, 32, 48])
                self.assertTrue(all(r["games"] == 50 for r in rows))

    def test_no_implicit_build_and_no_corrupt_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            script = install(folder)
            self.assertFalse(json.loads(invoke(script, "info"))["sampler_built"])
            self.assertIn("build", invoke(script, "opening", success=False))
            self.assertFalse((script.parent / ".build").exists())
            script.with_name("r22.json").write_bytes(b"{}")
            self.assertIn("digest mismatch", invoke(script, "info", success=False))

    def test_invalid_cards_and_cash(self):
        for hand in ("AS KS QS", "AS AS QS JS TS 3H 4D 5C", "AS KS QS JS 10S 3H 4D 5C"):
            self.assertIn(
                "eight distinct", invoke(MODEL / "advise.py", "opening", *hand.split(), success=False)
            )
        self.assertIn("cash balance", invoke(MODEL / "advise.py", "shop", "--cash", "-1", success=False))


@unittest.skipUnless(CAN_BUILD, "Optional R22 examples require a macOS or Linux C++17 compiler")
class DecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.cwd = Path(tmp.name)
        cls.script = install(cls.cwd)
        invoke(cls.script, "build", cwd=cls.cwd)

    def run_case(self, *args):
        return json.loads(invoke(self.script, *args, cwd=self.cwd))

    def test_opening_discard(self):
        res = self.run_case("opening")
        self.assertEqual(res["action"], "discard")
        self.assertEqual(res["positions"], [6, 7, 8])
        self.assertEqual(res["cards"], ["3D", "2C", "JH"])
        self.assertEqual(res["keep"], ["KS", "KD", "9S", "7S", "4S"])
        self.assertTrue(0 < res["sample_clear_fraction"] < 1)
        self.assertEqual(self.run_case("opening", *res["hand"]), res)

    def test_straight_flush(self):
        res = self.run_case("opening", *"as ks qs js ts 3h 4d 5c".split())
        self.assertEqual(res["action"], "play")
        self.assertEqual(res["positions"], [1, 2, 3, 4, 5])
        self.assertEqual(res["hand_type"], "Straight Flush")
        self.assertEqual(res["estimated_score"], 1208)

    def test_shop_budget(self):
        self.assertEqual(self.run_case("shop", "--cash", "5")["action"], "next_round")
        result = self.run_case("shop", "--cash", "34")
        self.assertEqual(result["policy"], "frozen")
        self.assertEqual(result["item"], "j_card_sharp")
        self.assertEqual(result["remaining"], 28)
        self.assertEqual(result["remaining"] + result["cost"], result["cash"])

    def test_alternative_does_not_change_checkpoint(self):
        before = self.run_case("info")
        result = self.run_case("shop", "--all-offers")
        self.assertEqual(result["policy"], "all-offers override")
        self.assertEqual(result["options_compared"], 4)
        self.assertEqual(self.run_case("info"), before)
        self.assertEqual(self.run_case("shop")["policy"], "frozen")

    @unittest.skipUnless(shutil.which("git"), "Preview patches require Git")
    def test_previews_use_only_r22_checkpoint(self):
        rows = json.loads(invoke(ROOT / "research/preview/compare.py", cwd=self.cwd))
        self.assertEqual([r["code"] for r in rows], ["R22", "R23", "R24"])
        self.assertEqual([r["preview"] for r in rows], [False, True, True])
        self.assertEqual([len(r["defaulted_scalars"]) for r in rows], [0, 3, 6])
        self.assertTrue(all(r["checkpoint"] == "R22 update 53" for r in rows))


if __name__ == "__main__":
    unittest.main()
