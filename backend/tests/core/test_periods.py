"""A month that has just begun must not count as a bad month."""

import unittest
from unittest.mock import patch

from backend.adapters.databases.connector import Connector
from backend.adapters.databases.demo import DemoShop
from backend.core.analysis.periods import UnfinishedPeriods
from backend.core.data import DataSource
from backend.core.problems import QueryFailed
from backend.tests.helpers import MONTHS, connect


class TestPeriods(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo = DemoShop(Connector()).open()

    @classmethod
    def tearDownClass(cls):
        cls.demo.close()

    def finished(self, sql, source=None):
        source = source or self.demo
        rows = source.run(sql).rows
        kept, finding = UnfinishedPeriods().leave_out(rows, sql, source)
        return len(rows) - len(kept), finding

    def shop(self, days):
        return connect("Shop", "CREATE TABLE sales(date TEXT, region TEXT, revenue REAL);" + "".join(f"INSERT INTO sales VALUES ('{d}', '{r}', 10);" for d in days for r in ("North", "South")))

    def test_a_month_with_one_day_is_left_out_and_explained(self):
        dropped, finding = self.finished(MONTHS)
        self.assertEqual((dropped, finding.kind, finding.points), (1, "unfinished", ["2026-06"]))
        self.assertEqual(finding.title, "June 2026 is not over yet")
        self.assertEqual(finding.text, "The data ends on 1 June 2026, so this period is left out of findings and forecasts.")

    def test_all_rows_of_the_unfinished_month_go(self):
        self.assertGreater(self.finished("SELECT strftime('%Y-%m', date) AS month, category, SUM(revenue) AS revenue FROM sales GROUP BY 1, 2 ORDER BY 1")[0], 0)

    def test_the_filter_of_the_query_counts(self):
        self.assertEqual(self.finished("SELECT strftime('%Y-%m', date) AS month, SUM(revenue) AS revenue FROM sales WHERE date < '2026-01-01' GROUP BY month ORDER BY month DESC LIMIT 12"), (0, None))

    def test_an_unfinished_year(self):
        self.assertEqual(self.finished("SELECT strftime('%Y', date) AS year, SUM(revenue) AS revenue FROM sales GROUP BY year")[1].title, "2026 is not over yet")

    def test_one_value_a_month_is_always_finished(self):
        self.assertEqual(self.finished(MONTHS, self.shop([f"2025-{m:02}-01" for m in range(1, 13)])), (0, None))

    def test_a_weekend_at_the_end_does_not_matter(self):
        days = [f"2025-{m:02}-{d:02}" for m in range(1, 6) for d in range(1, 29)]
        self.assertEqual(self.finished(MONTHS, self.shop([d for d in days if d <= "2025-05-26"])), (0, None))
        self.assertEqual(self.finished(MONTHS, self.shop([d for d in days if d <= "2025-05-12"]))[0], 1)

    def test_days_and_results_without_time_need_no_extra_query(self):
        rows = {sql: self.demo.run(sql).rows for sql in ("SELECT date, SUM(revenue) AS revenue FROM sales GROUP BY date", "SELECT region, SUM(revenue) AS revenue FROM sales GROUP BY region")}
        with patch.object(DataSource, "run", side_effect=AssertionError("asked")):
            for sql, result in rows.items():
                self.assertEqual(len(UnfinishedPeriods().leave_out(result, sql, self.demo)[0]), len(result))

    def test_when_it_cannot_be_checked_nothing_is_left_out(self):
        rows = self.demo.run(MONTHS).rows
        with patch.object(DataSource, "run", side_effect=QueryFailed("x", "sql")):
            self.assertEqual(len(UnfinishedPeriods().leave_out(rows, MONTHS, self.demo)[0]), 30)
        inner = "WITH m AS (SELECT strftime('%Y-%m', date) AS month, SUM(revenue) AS revenue FROM sales GROUP BY month) SELECT month, revenue FROM m"
        self.assertEqual(self.finished(inner), (0, None))


if __name__ == "__main__":
    unittest.main()
