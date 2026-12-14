import itertools
import json
import random
import sys
import unittest
from fractions import Fraction
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "balatro"
sys.path.insert(0, str(SKILL / "scripts"))
import score  # noqa: E402


class ScoreTests(unittest.TestCase):
    def test_lesson_reorders_before_claiming_win(self):
        state = json.loads((SKILL / "references/glass.json").read_text())
        answer = score.solve(state, ["played", "jokers"], trace=True)
        self.assertEqual(answer["need"], 14876)
        self.assertEqual(answer["as_shown"]["score"], 12286)
        self.assertFalse(answer["as_shown"]["clears"])
        self.assertTrue(answer["candidate"]["clears"])
        self.assertEqual(answer["candidate"]["score"], 15078)
        self.assertEqual(answer["candidate"]["margin"], 202)
        self.assertEqual(answer["candidate"]["order"]["played"][-2:], ["red lucky 10", "glass Q"])
        self.assertEqual(answer["as_shown"]["trace"][2]["passes"], 2)
        self.assertEqual(state["played"][0]["id"], "glass Q")

    def test_all_phases_in_order(self):
        state = {
            "chips": 10,
            "mult": 2,
            "played": [{"id": "Q", "effects": "c10 m5"}],
            "held": [{"id": "K", "steel": True}, {"id": "Q", "effects": "m13"}],
            "jokers": [{"id": "double", "effects": "x2"}, {"id": "flat", "effects": "m8"}],
        }
        result = score.solve(state, ["held", "jokers"])
        self.assertEqual(result["as_shown"]["score"], 20 * (2 * (7 * 1.5 + 13) + 8))
        self.assertEqual(result["candidate"]["score"], 20 * ((7 + 13) * 1.5 + 8) * 2)
        self.assertEqual(result["candidate"]["order"]["jokers"], ["flat", "double"])

    def test_red_and_extra_triggers_are_additive(self):
        state = {
            "chips": 10,
            "mult": 2,
            "played": [{"id": "a", "red": True, "extra": 2, "glass": True, "effects": "c10 m5"}],
        }
        # Per pass, Glass resolves before the Joker. Four passes turn 2 into 107.
        self.assertEqual(score.solve(state)["as_shown"]["score"], 50 * 107)
        state["played"][0]["debuffed"] = True
        self.assertEqual(score.solve(state)["as_shown"]["score"], 20)

    def test_red_steel_and_plasma(self):
        state = {"chips": 9, "mult": 2, "held": [{"id": "7", "red": True, "steel": True}]}
        self.assertEqual(score.solve(state)["as_shown"]["score"], 40)
        state["plasma"] = True
        self.assertEqual(score.solve(state)["as_shown"]["balanced"], 6)
        self.assertEqual(score.solve(state)["as_shown"]["score"], 36)

    def test_exact_fractions_and_rounding(self):
        self.assertEqual(score.number(Fraction(3, 8)), "0.375")
        self.assertEqual(score.number(Fraction(1, 3)), "1/3")
        self.assertEqual(score.effects("c5 x1.1 m4 x3"), (5, Fraction(33, 10), 12))
        self.assertEqual(score.final_score(100, Fraction(29, 100), False), 29)

    def test_position_sensitive_group(self):
        state = {"chips": 5, "mult": 1, "fixed": ["jokers"]}
        with self.assertRaisesRegex(ValueError, "fixed phase"):
            score.solve(state, ["jokers"])
        self.assertEqual(score.solve(state, ["played"])["candidate"]["score"], 5)

    def test_permutation_optimum_against_brute_force(self):
        rng = random.Random(74822)
        for _ in range(60):
            seq = [
                score.Trigger(
                    str(i),
                    rng.randrange(10),
                    rng.choice((Fraction(1), Fraction(3, 2), Fraction(2))),
                    Fraction(rng.randrange(8)),
                    rng.randrange(1, 4),
                )
                for i in range(5)
            ]

            def value(order):
                chips, mult = 5, Fraction(2)
                for t in order:
                    chips, mult = t.apply(chips, mult)
                return chips * mult

            self.assertEqual(
                value(sorted(seq, key=score.Trigger.priority)),
                max(map(value, itertools.permutations(seq))),
            )

    def test_invalid_data_fails_closed(self):
        for extra in [
            {"chips": True},
            {"mult": -1},
            {"current": 5},
            {"unmodeled": True},
            {"played": [{"id": "Q", "steel": True}]},
            {"played": [{"id": "Q"}, {"id": "Q"}]},
            {"jokers": [{"id": "J", "red": True}]},
            {"held": [{"id": "K", "red": "false"}]},
        ]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                score.solve({"chips": 1, "mult": 1, **extra})
        for text in ["m-2", "x0", "x0.9", "c0.5", "mNaN", "x2m5", "m5e8"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                score.effects(text)
        with self.assertRaises(ValueError):
            json.loads('{"mult": 1, "mult": 2}', object_pairs_hook=score.unique_keys)


if __name__ == "__main__":
    unittest.main()
