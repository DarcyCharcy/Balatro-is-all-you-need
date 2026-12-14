import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/balatro/scripts"))
import runs  # noqa: E402
import verify  # noqa: E402


def victory(run_id, **changes):
    row = dict(
        run_id=run_id,
        deck="blue",
        stake="purple",
        outcome="win",
        ante=8,
        round_no=18,
        score=450000,
        target=400000,
        victory_screen=True,
        progress="unchecked",
        note="",
    )
    return {**row, **changes}


class LogTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "runs.sqlite3"
        self.db = runs.open_log(self.path)
        self.addCleanup(self.db.close)

    def test_summary_preserves_win_without_persisted_upgrade(self):
        self.assertIsNone(runs.summary(self.db)["logged_win_percent"])
        for row in (
            victory("a", progress="unchanged"),
            victory("b", progress="regressed"),
            victory("c", deck="red", stake="orange", progress="advanced"),
            victory("d", outcome="loss", score=123, victory_screen=False),
            victory("e", outcome="stopped", ante=4, score=456, victory_screen=False),
        ):
            runs.record_run(self.db, row)
        summary = runs.summary(self.db)
        self.assertEqual(summary["decks_won"], 2)
        self.assertEqual(summary["distinct_deck_stakes"], 2)
        self.assertEqual(summary["wins"], 3)
        self.assertEqual(summary["logged_win_percent"], 75)
        self.assertEqual(summary["observed_after_win"]["advanced"], 1)
        self.assertEqual(summary["observed_after_win"]["regressed"], 1)
        self.assertEqual(summary["highest_recorded_win"]["blue"], "purple")
        self.assertIn("erratic", summary["no_logged_win"])
        self.assertEqual(summary["stopped"], 1)

    def test_missing_evidence_is_not_a_win(self):
        for extra in (
            {"ante": 7},
            {"target": 500000},
            {"victory_screen": False},
            {"round_no": 0},
            {"score": -1},
            {"progress": "complete"},
            {"stake": "gold", "progress": "advanced"},
            {"outcome": "loss"},
            {"deck": "unknown"},
        ):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                runs.record_run(self.db, victory("a", **extra))
        self.assertEqual(runs.summary(self.db)["wins"], 0)

    def test_idempotent_counting_and_large_scores(self):
        row = victory("test", score=10**45, note="quoted 'text' — 练习")
        runs.record_run(self.db, row)
        with self.assertRaises(sqlite3.IntegrityError):
            runs.record_run(self.db, row)
        self.assertEqual(self.db.execute("SELECT score FROM runs").fetchone()[0], str(10**45))
        self.assertEqual(runs.summary(self.db)["wins"], 1)

    def test_policy_uses_picker_not_prior_win_log(self):
        available = list(runs.STAKES[:6])
        self.assertEqual(
            runs.route(available, "blue", "win"), {"action": "play", "stake": "purple"}
        )
        self.assertEqual(runs.route(available, "purple", "win")["reason"], "no_visible_upgrade")
        self.assertEqual(runs.route(available, "purple", "loss")["reason"], "loss")
        self.assertEqual(runs.route(["white", "red"], "purple", "win")["action"], "switch")
        self.assertEqual(
            runs.route(["white", "orange", "gold"], skip_gold=True)["action"], "switch"
        )
        self.assertEqual(runs.route(["white", "orange", "gold"])["stake"], "gold")
        self.assertEqual(runs.route(["white"])["stake"], "white")

    def test_no_picker_guess(self):
        for available in ([], ["white", "white"], ["pink"]):
            with self.assertRaises(ValueError):
                runs.route(available)
        with self.assertRaises(ValueError):
            runs.route(["orange"], "orange")


class GuardTests(unittest.TestCase):
    def test_identity_and_order(self):
        plan = ["J", "10r", "Qg"]
        self.assertTrue(verify.check(plan, plan, "flush", "flush", 101, 100)["matches"])
        for seen, expected_problem in (
            ([], "selection_changed"),
            (["J", "10r", "Q2"], "selection_changed"),
            (["Qg", "J", "10r"], "order_changed"),
            (["J", "10r", "10r"], "selection_changed"),
        ):
            self.assertIn(expected_problem, verify.check(plan, seen, "flush", "flush")["problems"])

    def test_rejects_preview_or_shortfall(self):
        result = verify.check(["a", "b"], ["a", "b"], "pair", "high", 39, 40)
        self.assertEqual(result["problems"], ["preview_changed", "below_required_score"])
        self.assertFalse(result["matches"])
        for plan in ([], ["same", "same"], ["unknown?"]):
            with self.assertRaises(ValueError):
                verify.check(plan, [], "pair", "pair")
        with self.assertRaises(ValueError):
            verify.check(["ok"], ["ok"], "high", "high", 30)


if __name__ == "__main__":
    unittest.main()
