import hashlib
import io
import unittest

from deck import DECK, REGIONS
from game import Answer, play, number, trim
from rng import Mt19937, shuffle


class TrimTests(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(trim("  abc  "), "abc")
        self.assertEqual(trim(""), "")
        self.assertEqual(trim("   "), "")
        self.assertEqual(trim("\t\nx\r\n"), "x")


class NumberTests(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(number("42"), 42)
        self.assertEqual(number("  +7  "), 7)
        self.assertEqual(number("abc"), -1)
        self.assertEqual(number(""), -1)
        self.assertEqual(number("12a"), -1)
        self.assertEqual(number("+"), -1)
        self.assertEqual(number("2147483648"), -1)


class DeckTests(unittest.TestCase):
    def test_size_and_regions(self):
        self.assertEqual(len(DECK), 28)
        for card in DECK:
            self.assertLess(card.region, len(REGIONS))


class RandomTests(unittest.TestCase):
    def test_generator_matches_std_mt19937(self):
        random = Mt19937(12345)
        values = [random.next_u32() for _ in range(5)]
        self.assertEqual(
            values,
            [3992670690, 3823185381, 1358822685, 561383553, 789925284],
        )

    def test_shuffle_matches_std_shuffle(self):
        random = Mt19937(12345)
        for _ in range(5):
            random.next_u32()
        cards = list(range(28))
        shuffle(cards, random)
        self.assertEqual(
            cards,
            [
                5, 0, 3, 6, 8, 23, 13, 16, 21, 25, 1, 10, 18, 11, 14, 17,
                15, 26, 27, 20, 4, 19, 9, 2, 7, 24, 22, 12,
            ],
        )


class FailingHuman:
    def send(self, message, answer):
        return False


class PlayTests(unittest.TestCase):
    def test_four_bots_complete(self):
        log = io.StringIO()
        play(4, [], log, Mt19937(12345))
        output = log.getvalue()
        self.assertTrue(output)
        self.assertIn("winner", output)

    def test_seeded_log_matches_cpp_reference(self):
        log = io.StringIO()
        play(4, [], log, Mt19937(12345))
        digest = hashlib.sha256(log.getvalue().encode("utf-8")).hexdigest()
        self.assertEqual(
            digest,
            "40612f56ed65faab27f7d4c2ee41037ec197c52a5a8e45f31327b9757b96dc88",
        )

    def test_disconnected_human_is_replaced_by_bot(self):
        log = io.StringIO()
        play(3, [FailingHuman()], log, Mt19937(7))
        output = log.getvalue()
        self.assertIn("Player 0 disconnected. A bot takes over.", output)
        self.assertIn("The winner is", output)

    def test_rejects_invalid_player_counts(self):
        for bots in (1, 5):
            with self.assertRaises(ValueError):
                play(bots, [], io.StringIO(), Mt19937(1))


if __name__ == "__main__":
    unittest.main()
