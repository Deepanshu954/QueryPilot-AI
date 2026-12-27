"""What the page gets of a result."""

import json
import unittest

import pandas as pd

from backend.core.data import QueryResult
from backend.services.parts import table_part


def rows_for_the_page(frame, more=False):
    return table_part(QueryResult(frame, more), [])


class TestTablePart(unittest.TestCase):
    def test_a_normal_result_travels_as_it_is(self):
        part = rows_for_the_page(pd.DataFrame({"region": ["Europe", None], "n": [1, 2]}))
        self.assertEqual((part["rows"], part["more"]), ([["Europe", 1], [None, 2]], False))

    def test_a_very_long_text_is_shortened(self):
        text = rows_for_the_page(pd.DataFrame({"log": ["x" * 100_000]}))["rows"][0][0]
        self.assertLess(len(text), 25_000)
        self.assertTrue(text.endswith("…"))

    def test_only_as_much_as_can_be_sent(self):
        # Some hosts refuse an answer of more than 4.5 MB.
        for frame in (pd.DataFrame({"log": ["ä" * 15_000] * 1000}), pd.DataFrame({f"c{i}": range(1000) for i in range(1500)})):
            part = rows_for_the_page(frame)
            self.assertTrue(part["more"])
            self.assertGreater(len(part["rows"]), 50)
            self.assertLess(len(json.dumps(part["rows"], ensure_ascii=False).encode()), 4_500_000)


if __name__ == "__main__":
    unittest.main()
