"""Everything that is calculated about a result, put together."""

import unittest
from unittest.mock import patch

from backend.adapters.databases.connector import Connector
from backend.adapters.databases.demo import DemoShop
from backend.core.analysis.analyst import Analyst
from backend.core.analysis.findings import Findings
from backend.core.problems import NotPossible, QueryFailed
from backend.core.sql.columns import describe_columns
from backend.core.sql.records import records_behind
from backend.tests.helpers import MONTHS, REGIONS, connect


class AnalystTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo = DemoShop(Connector()).open()
        cls.analyst = Analyst()

    @classmethod
    def tearDownClass(cls):
        cls.demo.close()

    def study(self, sql, source=None, **more):
        source = source or self.demo
        result = source.run(sql)
        return self.analyst.study(result, sql, source, describe_columns(result, sql, source), **more)


class TestStudy(AnalystTest):
    def test_the_unfinished_month_comes_first_and_does_not_spoil_the_rest(self):
        study = self.study(MONTHS)
        self.assertEqual(study.findings[0].kind, "unfinished")
        self.assertEqual([f.points for f in study.findings if f.kind == "unusual"], [["2026-03"]])
        self.assertIn("$1,991,060", study.findings[1].text)

    def test_what_can_be_done_next(self):
        self.assertEqual([(s.can_forecast, s.can_find_drivers) for s in (self.study(MONTHS), self.study(REGIONS), self.study("SELECT date, category, revenue FROM sales"), self.study("SELECT name, price FROM products"))], [(True, True), (False, True), (True, True), (False, False)])

    def test_a_forecast_is_made_when_it_is_asked_for(self):
        self.assertIsNone(self.study(MONTHS).forecast)
        forecast = self.study(MONTHS, with_forecast=True).forecast
        self.assertEqual((forecast.horizon, forecast.unit), ("next month (June 2026)", "$"))  # June has only begun
        self.assertTrue(400_000 < forecast.expected < 2_500_000)

    def test_a_forecast_uses_all_rows_and_not_only_the_ones_shown(self):
        study = self.study("SELECT date, revenue FROM sales ORDER BY date", with_forecast=True)
        self.assertEqual(study.forecast.past[-1].label, "2026-06-01")

    def test_when_the_other_rows_cannot_be_read_the_shown_ones_have_to_do(self):
        sql = "SELECT date, revenue FROM sales ORDER BY date"
        result = self.demo.run(sql)
        with patch.object(type(self.demo.database), "run", side_effect=QueryFailed("x", "timeout")):
            self.assertTrue(self.analyst.study(result, sql, self.demo, describe_columns(result, sql, self.demo)).can_forecast)


class TestOnDemand(AnalystTest):
    def test_the_next_month_is_about_a_month_however_it_is_asked(self):
        for sql in (MONTHS, "SELECT date, SUM(revenue) AS revenue FROM sales GROUP BY date", "SELECT date, revenue FROM sales"):
            self.assertTrue(400_000 < self.analyst.forecast(sql, self.demo).expected < 2_500_000, sql)

    def test_drivers_of_records(self):
        report = self.analyst.drivers("SELECT * FROM sales", self.demo)
        self.assertEqual((report.rows, report.metric, report.unit, report.drivers[0].column), (1244, "revenue", "$", "category"))

    def test_drivers_of_totals_come_from_the_records_behind_them(self):
        report = self.analyst.drivers(REGIONS.replace("AS revenue", "AS total"), self.demo)
        self.assertEqual((report.rows, report.metric), (1244, "revenue"))
        only_europe = self.analyst.drivers("SELECT category, SUM(revenue) AS r FROM sales WHERE region = 'Europe' GROUP BY category", self.demo)
        self.assertEqual(only_europe.rows, 382)

    def test_a_joined_table_can_be_a_driver(self):
        sql = "SELECT p.name, SUM(s.quantity) AS pieces FROM sales s JOIN products p ON p.product_id = s.product_id GROUP BY p.name"
        self.assertEqual(records_behind(sql, self.demo.language), ("SELECT * FROM sales AS s JOIN products AS p ON p.product_id = s.product_id", "quantity"))

    def test_what_cannot_be_explained_says_so(self):
        for sql in ("SELECT region, COUNT(*) AS sales FROM sales GROUP BY region", "SELECT name, price FROM products"):
            with self.assertRaises(NotPossible):
                self.analyst.drivers(sql, self.demo)


class TestRecordsBehind(AnalystTest):
    def records(self, sql):
        return records_behind(sql, self.demo.language)

    def test_groups_order_and_limits_go_and_filters_stay(self):
        self.assertEqual(self.records("SELECT region, AVG(revenue) AS x FROM sales WHERE quantity > 2 GROUP BY region HAVING COUNT(*) > 1 ORDER BY 2 DESC LIMIT 3"), ("SELECT * FROM sales WHERE quantity > 2", "revenue"))

    def test_what_has_no_records_behind_it(self):
        for sql in ("SELECT * FROM sales", "SELECT COUNT(*) FROM sales", "SELECT region FROM sales UNION SELECT category FROM products", "not sql ("):
            self.assertIsNone(self.records(sql), sql)

    def test_inner_queries_are_left_alone(self):
        self.assertIsNone(self.records("WITH m AS (SELECT region, SUM(revenue) AS x FROM sales GROUP BY region) SELECT region, SUM(x) FROM m GROUP BY region"))


class TestUnusualData(unittest.TestCase):
    def test_a_calculation_that_fails_costs_only_itself(self):
        source = connect("Shop", "CREATE TABLE t(month TEXT, revenue REAL); INSERT INTO t VALUES ('2026-01', 1), ('2026-02', 2), ('2026-03', 3);")
        sql = "SELECT * FROM t"
        result = source.run(sql)
        with patch.object(Findings, "look", side_effect=ZeroDivisionError("x")):
            study = Analyst().study(result, sql, source, describe_columns(result, sql, source), with_forecast=True)
        self.assertEqual(study.findings, [])
        self.assertTrue(study.can_forecast)
        self.assertIsNotNone(study.forecast)


if __name__ == "__main__":
    unittest.main()
