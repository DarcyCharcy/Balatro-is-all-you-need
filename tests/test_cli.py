"""End-to-end tests from outside the skill directory, with no account or game."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "balatro"


class CLITests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.cwd = Path(d.name)

    def cli(self, script, *args, data=None, code=0):
        result = subprocess.run(
            [
                sys.executable,
                "-I" if script == "score" else "-B",
                str(SKILL / "scripts" / (script + ".py")),
                *args,
            ],
            text=True,
            input=data,
            capture_output=True,
            timeout=10,
            env={**os.environ, "HOME": str(self.cwd)},
            cwd=self.cwd,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return json.loads(result.stdout) if result.stdout else result.stderr

    def test_demo_and_stdin(self):
        demo = self.cli("score", "demo", "--optimize", "played,jokers")
        self.assertEqual(demo["gain"], 2792)
        self.assertEqual(self.cli("score", data='{"chips":30,"mult":7}')["as_shown"]["score"], 210)
        self.cli("score", data='{"chips":30,"mult":7,"mult":9}', code=2)

    def test_choose_verify_then_recalculate(self):
        tokens = "QS:g JS TS:r 9S 7S KS:s 4D AC".split()
        args = ["--on-score", "face=m5", "--joker", "x2", "--need", "10000", "--top", "1"]
        row = self.cli("hands", *tokens, *args, "--optimize")[0]
        plan = [tokens[i - 1] for i in row["play_order"]]
        actual = [tokens[i - 1] for i in row["select"]]
        opts = ["--plan", *plan, "--expected", row["hand"], "--preview", "straight_flush"]
        self.assertFalse(self.cli("verify", *opts, "--raised", *actual, code=3)["matches"])
        after = plan + [card for card in tokens if card not in plan]
        verified = self.cli("hands", *after, *args)[0]
        self.assertEqual(row["candidate"], verified["as_shown"])
        self.assertTrue(
            self.cli(
                "verify",
                *opts,
                "--raised",
                *plan,
                "--points",
                str(verified["as_shown"]),
                "--need",
                "10000",
            )["matches"]
        )

    def test_local_only_log(self):
        self.assertEqual(self.cli("runs", "route", "--available", "white", "red")["stake"], "red")
        self.assertEqual(list(self.cwd.iterdir()), [])
        args = [
            "log",
            "--id",
            "first",
            "--deck",
            "plasma",
            "--stake",
            "white",
            "--ante",
            "8",
            "--round",
            "12",
            "--score",
            "330000",
            "--target",
            "200000",
            "--outcome",
            "win",
            "--victory-screen",
            "--progress",
            "advanced",
        ]
        self.assertEqual(self.cli("runs", *args)["wins"], 1)
        self.cli("runs", *args, code=2)
        self.assertEqual(self.cli("runs", "history")[0]["deck"], "plasma")
        self.assertEqual(self.cli("runs", "summary")["distinct_deck_stakes"], 1)

    def test_bad_inputs_show_errors(self):
        self.cli("hands", "unknown", code=2)
        self.cli("hands", "2H", "--level", "invalid=0", code=2)
        self.cli("score", data='{"chips":1,"mult":2,"played":[{"id":"A","red":"no"}]}', code=2)
        self.cli(
            "verify",
            "--plan",
            "J",
            "--raised",
            "J",
            "--expected",
            "high",
            "--preview",
            "high",
            "--points",
            "15",
            code=2,
        )
        self.cli("runs", "route", "--available", "white", "--previous", "white", code=2)


if __name__ == "__main__":
    unittest.main()
