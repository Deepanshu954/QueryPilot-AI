"""A month that has just begun must not count as a bad month."""

import unittest
from unittest.mock import patch

from backend import periods
from backend.data_sources import connect_source, demo_source
from backend.database import QueryFailed, run_query
from backend.tests.helpers import sqlite_address

MONTHS = "SELECT strftime('%Y-%m', date) AS month, SUM(revenue) AS revenue FROM sales GROUP BY month"


class TestPeriods(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo = demo_source()

    def finished(self, sql, source=None):
        source = source or self.demo
        rows = run_query(source.engine, sql).rows
        kept, note = periods.finished_periods(rows, sql, source)
        return len(rows) - len(kept), note

    def shop(self, days):
        return connect_source("Shop", "SQLite", sqlite_address("CREATE TABLE sales(date TEXT, region TEXT, revenue REAL);" + "".join(f"INSERT INTO sales VALUES ('{d}', '{r}', 10);" for d in days for r in ("North", "South"))))

    def test_a_month_with_one_day_is_left_out_and_explained(self):
        dropped, note = self.finished(MONTHS)
        self.assertEqual(dropped, 1)
        self.assertEqual(note, "The last period, 2026-06, only has data up to 2026-06-01. It was left out of findings and forecasts.")

    def test_all_rows_of_the_unfinished_month_go(self):
        self.assertEqual(self.finished("SELECT strftime('%Y-%m', date) AS month, category, SUM(revenue) AS revenue FROM sales GROUP BY 1, 2 ORDER BY 1")[0] > 0, True)

    def test_the_filter_of_the_query_counts(self):
        dropped, note = self.finished("SELECT strftime('%Y-%m', date) AS month, SUM(revenue) AS revenue FROM sales WHERE date < '2026-01-01' GROUP BY month ORDER BY month DESC LIMIT 12")
        self.assertEqual((dropped, note), (0, None))

    def test_an_unfinished_year(self):
        self.assertIn("2026", self.finished("SELECT strftime('%Y', date) AS year, SUM(revenue) AS revenue FROM sales GROUP BY year")[1])

    def test_one_value_a_month_is_always_finished(self):
        source = self.shop([f"2025-{m:02}-01" for m in range(1, 13)])
        self.assertEqual(self.finished(MONTHS, source), (0, None))

    def test_a_weekend_at_the_end_does_not_matter(self):
        days = [f"2025-{m:02}-{d:02}" for m in range(1, 6) for d in range(1, 29)]
        self.assertEqual(self.finished(MONTHS, self.shop([d for d in days if d <= "2025-05-26"])), (0, None))
        self.assertEqual(self.finished(MONTHS, self.shop([d for d in days if d <= "2025-05-12"]))[0], 1)

    def test_days_and_results_without_time_need_no_extra_query(self):
        rows = {sql: run_query(self.demo.engine, sql).rows for sql in ("SELECT date, SUM(revenue) AS revenue FROM sales GROUP BY date", "SELECT region, SUM(revenue) AS revenue FROM sales GROUP BY region")}
        with patch.object(periods, "run_query", side_effect=AssertionError("asked")):
            for sql, result in rows.items():
                self.assertEqual(len(periods.finished_periods(result, sql, self.demo)[0]), len(result))

    def test_when_it_cannot_be_checked_nothing_is_left_out(self):
        rows = run_query(self.demo.engine, MONTHS).rows
        with patch.object(periods, "run_query", side_effect=QueryFailed("sql", "x")):
            self.assertEqual(len(periods.finished_periods(rows, MONTHS, self.demo)[0]), 30)
        inner = "WITH m AS (SELECT strftime('%Y-%m', date) AS month, SUM(revenue) AS revenue FROM sales GROUP BY month) SELECT month, revenue FROM m"
        self.assertEqual(self.finished(inner), (0, None))


if __name__ == "__main__":
    unittest.main()
