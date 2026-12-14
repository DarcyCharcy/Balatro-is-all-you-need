import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/balatro/scripts"))
import hands  # noqa: E402


def classify(text, **kwargs):
    return hands.classify([hands.card(c, i + 1) for i, c in enumerate(text.split())], **kwargs)


def best(text, **kwargs):
    return hands.rank_hands(text.split(), **kwargs)[0]


class HandTests(unittest.TestCase):
    def test_hand_categories_and_scoring_cards(self):
        rows = [
            ("AS 7D 2C", "high", {1}),
            ("KS 4D KH AH", "pair", {1, 3}),
            ("2H QD QH 2S 4C", "two_pair", {1, 2, 3, 4}),
            ("JH JC AS JS 2D", "three", {1, 2, 4}),
            ("AS 2H 3H 4D 5S", "straight", {1, 2, 3, 4, 5}),
            ("KH 3H JH 5H 2H", "flush", {1, 2, 3, 4, 5}),
            ("KS KC JS JD JC", "full_house", {1, 2, 3, 4, 5}),
            ("AS AC AH AD JC", "four", {1, 2, 3, 4}),
            ("T♣ J♣ Q♣ K♣ A♣", "straight_flush", {1, 2, 3, 4, 5}),
            ("7C 7H 7D 7C 7C", "five", {1, 2, 3, 4, 5}),
            ("7C 7C AC AC AC", "flush_house", {1, 2, 3, 4, 5}),
            ("AC AC AC AC AC", "flush_five", {1, 2, 3, 4, 5}),
        ]
        self.assertEqual({name for _, name, _ in rows}, set(hands.BASE))
        for text, name, scoring in rows:
            with self.subTest(text=text):
                self.assertEqual(classify(text), (name, scoring))

    def test_wraparound_is_illegal(self):
        self.assertEqual(classify("QH KD AC 2S 3S")[0], "high")
        self.assertEqual(classify("2H 3S 4S 5D 5D")[0], "pair")

    def test_stone_and_splash(self):
        self.assertEqual(classify("X X"), ("high", {1, 2}))
        self.assertEqual(classify("AC AH X 4H"), ("pair", {1, 2, 3}))
        self.assertEqual(best("AC AH X 4H", size=4)["as_shown"], (10 + 22 + 50) * 2)
        self.assertEqual(
            best("AC AH X 4H", size=4, splash=True)["as_shown"], (10 + 22 + 50 + 4) * 2
        )

    def test_suits_and_wilds(self):
        self.assertEqual(classify("2H 7H 8H JH AC:w")[0], "flush")
        self.assertEqual(classify("2H 7H 8H JH AC:wd")[0], "high")
        self.assertEqual(classify("2C 7S 8C JC AS", smeared=True)[0], "flush")
        self.assertEqual(classify("2H 7S 8C JC AS", smeared=True)[0], "high")
        self.assertEqual(best("2H:w", on_score=["suit:S=m3"])["as_shown"], 28)

    def test_flint_levels_and_steel(self):
        self.assertEqual(hands.hand_base("high", {}, True), (3, 1))
        self.assertEqual(hands.hand_base("flush", {"flush": 3}, False), (65, 8))
        self.assertEqual(best("QS QH KD:rs", on_hold=["rank:K=x1.5"], only="pair")["as_shown"], 303)
        self.assertEqual(best("QS QH KD:d", on_hold=["rank:K=x1.5"], only="pair")["as_shown"], 60)

    def test_extra_effects(self):
        self.assertEqual(
            best("AS:bh", jokers=["c10", "x2"])["as_shown"], (5 + 11 + 30 + 10) * 11 * 2
        )
        self.assertEqual(best("10S:gf")["as_shown"], (5 + 10 + 50) * 2)
        self.assertEqual(best("10S:rp")["as_shown"], 56)
        self.assertEqual(best("10S:d", on_score=["all=x3"])["as_shown"], 5)
        self.assertEqual(best("AS:l")["as_shown"], best("AS")["as_shown"])
        self.assertEqual(
            best("JS:r", on_score=["face=again", "face=m5"])["as_shown"], (5 + 30) * (1 + 15)
        )
        self.assertEqual(best("AS:m", plasma=True)["as_shown"], 100)

    def test_actual_and_candidate_scores_differ(self):
        row = best(
            "QS:g JS TS:r 9S 7S KS:s 4D AC",
            on_score=["face=m5"],
            jokers=["x2"],
            need=10000,
            optimize=True,
        )
        self.assertEqual(row["hand"], "straight_flush")
        self.assertEqual(row["select"], [1, 2, 3, 4, 6])
        self.assertEqual(row["play_order"][-2:], [3, 1])
        self.assertFalse(row["clears_as_shown"])
        self.assertTrue(row["clears_if_reordered"])
        self.assertEqual((row["as_shown"], row["candidate"]), (9858, 13038))

    def test_photograph_and_hanging_chad_override_glass_last(self):
        row = best(
            "AS QS:g JS TS KS",
            size=5,
            on_score=["first=again", "first=again", "first-face=x2"],
            optimize=True,
        )
        self.assertEqual(row["as_shown"], 173 * 8 * 4)
        self.assertEqual(row["play_order"][0], 2)
        self.assertEqual(row["candidate"], 171 * 8 * 4**3)
        self.assertEqual(row["candidate"], 87552)

    def test_first_means_first_scoring_card(self):
        row = best("2C QH QS", size=3, on_score=["first=again", "first-face=x2"], optimize=True)
        self.assertEqual(row["as_shown"], (10 + 3 * 10) * 2 * 4)
        self.assertEqual(row["scoring"], [2, 3])
        self.assertEqual(row["play_order"][0], 1)
        with self.assertRaises(ValueError):
            best("KS:d KD", on_score=["first-face=x2"])
        with self.assertRaises(ValueError):
            best("KS KD", on_hold=["first=again"])

    def test_position_dependent_order_matches_individual_rescoring(self):
        from itertools import permutations

        tokens = ["7H", "8H:m", "9H:g", "TH", "JH:r"]
        rules = ["first=again", "face=m5", "first-face=x2"]
        row = hands.rank_hands(tokens, size=5, on_score=rules, optimize=True)[0]
        oracle = max(
            hands.rank_hands(seq, size=5, on_score=rules)[0]["as_shown"]
            for seq in permutations(tokens)
        )
        self.assertEqual(row["candidate"], oracle)
        arranged = [tokens[i - 1] for i in row["play_order"]]
        self.assertEqual(hands.rank_hands(arranged, size=5, on_score=rules)[0]["as_shown"], oracle)

    def test_boss_restrictions(self):
        tokens = "KS KH QS QH JD 3D 2S 4S".split()
        rows = hands.rank_hands(tokens, size=5, require=[7], exclude=["two_pair"])
        self.assertTrue(rows)
        self.assertTrue(all(7 in row["select"] and len(row["select"]) == 5 for row in rows))
        self.assertTrue(all(row["hand"] != "two_pair" for row in rows))
        self.assertEqual(hands.rank_hands(tokens, only="straight_flush"), [])

    def test_invalid_transcription(self):
        for text in ["1S", "11H", "AD:gm", "2S:fp", "X:w", "3D:rr", "9H:unknown", "?"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                hands.card(text, 1)
        for pattern in ["suit:K=m3", "face=", "all=+2", "missing"]:
            with self.subTest(pattern=pattern), self.assertRaises(ValueError):
                hands.rule(pattern)
        with self.assertRaises(ValueError):
            hands.level_map(["flush=2", "flush=3"])
        with self.assertRaises(ValueError):
            hands.rank_hands(["AH"], require=[4])


if __name__ == "__main__":
    unittest.main()
