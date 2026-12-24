"""Numbers and dates as a person would write them in a sentence."""

import unittest

from backend.core.words import about, amount, listed, time_in_words


class TestWords(unittest.TestCase):
    def test_amounts(self):
        for value, unit, text in (
            (1953480.0, None, "1,953,480"),
            (1953480.4, "$", "$1,953,480"),
            (12.5, None, "12.5"),
            (12.0, "$", "$12"),
            (0.123456, None, "0.123"),
            (-1500, "$", "-$1,500"),
            (0, None, "0"),
        ):
            self.assertEqual(amount(value, unit), text)

    def test_round_numbers_for_estimates(self):
        for value, text in ((95.625, "95.6"), (104.625, "105"), (1543210, "1,540,000"), (-1543210, "-1,540,000"), (0, "0"), (0.12345, "0.123")):
            self.assertEqual(about(value), text)
        self.assertEqual(about(1234, "$"), "$1,230")

    def test_times(self):
        self.assertEqual(time_in_words("2026-03"), "March 2026")
        self.assertEqual(time_in_words("2026-03-09"), "9 March 2026")
        self.assertEqual(time_in_words("2026-03-01", whole_months=True), "March 2026")
        self.assertEqual(time_in_words("2026-03-09T10:30:00"), "9 March 2026")
        self.assertEqual(time_in_words("2026"), "2026")
        self.assertEqual(time_in_words("Q1 2026"), "Q1 2026")
        self.assertEqual(time_in_words("2026-99"), "2026-99")

    def test_lists(self):
        self.assertEqual(listed(["a"]), "a")
        self.assertEqual(listed(["a", "b"]), "a and b")
        self.assertEqual(listed(["a", "b", "c"]), "a, b and c")


if __name__ == "__main__":
    unittest.main()
