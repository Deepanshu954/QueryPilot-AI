"""What a column of a result means: may it be added up, and in which unit is it?"""

import unittest

from backend.adapters.databases.connector import Connector
from backend.adapters.databases.demo import DemoShop
from backend.core.sql.columns import describe_columns, lists_records
from backend.tests.helpers import connect


class TestColumns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo = DemoShop(Connector()).open()

    @classmethod
    def tearDownClass(cls):
        cls.demo.close()

    def columns(self, sql, more=False):
        result = self.demo.run(sql)
        result.more = more
        return {c.name: c for c in describe_columns(result, sql, self.demo)}

    def totals(self, sql, **more):
        return {name: c.total for name, c in self.columns(sql, **more).items() if c.total is not None}

    def test_kinds(self):
        kinds = {n: c.kind for n, c in self.columns("SELECT * FROM sales LIMIT 5").items()}
        self.assertEqual(kinds, {"id": "id", "date": "time", "product_id": "id", "region": "text", "quantity": "number", "revenue": "number", "category": "text"})

    def test_sums_and_counts_add_up(self):
        self.assertEqual(self.totals("SELECT region, SUM(revenue) AS revenue, COUNT(*) AS sales FROM sales GROUP BY region"), {"revenue": 32632140, "sales": 1244})

    def test_averages_and_the_like_do_not(self):
        for what in ("AVG(revenue) AS revenue", "MAX(revenue) AS revenue", "COUNT(DISTINCT product_id) AS products", "SUM(revenue) / SUM(quantity) AS revenue", "100.0 * SUM(revenue) / 32632140 AS share", "SUM(SUM(revenue)) OVER (ORDER BY region) AS running"):
            self.assertEqual(self.totals(f"SELECT region, {what} FROM sales GROUP BY region"), {}, what)

    def test_sums_in_a_wrapper_still_add_up(self):
        for what in ("ROUND(SUM(revenue), 0)", "COALESCE(SUM(revenue), 0)", "CAST(SUM(revenue) AS INTEGER)", "SUM(CASE WHEN quantity > 0 THEN revenue ELSE 0 END)"):
            self.assertEqual(self.totals(f"SELECT region, {what} AS revenue FROM sales GROUP BY region"), {"revenue": 32632140}, what)

    def test_a_column_from_an_inner_query_is_followed(self):
        inner = "WITH m AS (SELECT region, {} AS x FROM sales GROUP BY region) SELECT region, x FROM m"
        self.assertEqual(self.totals(inner.format("SUM(revenue)")), {"x": 32632140})
        self.assertEqual(self.totals(inner.format("AVG(revenue)")), {})

    def test_a_single_row_is_its_own_total(self):
        self.assertAlmostEqual(self.totals("SELECT AVG(price) AS average_price FROM products")["average_price"], 5105)

    def test_plain_records_and_cut_results_have_no_totals(self):
        self.assertEqual(self.totals("SELECT * FROM sales LIMIT 5"), {})
        self.assertEqual(self.totals("SELECT id, SUM(revenue) AS revenue FROM sales GROUP BY id", more=True), {})

    def test_the_unit_comes_from_the_description_of_the_table(self):
        columns = self.columns("SELECT region, SUM(revenue) AS money, SUM(quantity) AS items, COUNT(revenue) AS sales, AVG(revenue) AS average FROM sales GROUP BY region")
        self.assertEqual({n: c.unit for n, c in columns.items()}, {"region": None, "money": "$", "items": None, "sales": None, "average": "$"})

    def test_the_columns_of_a_star_are_known_too(self):
        columns = self.columns("SELECT * FROM sales LIMIT 5")
        self.assertEqual((columns["revenue"].unit, columns["quantity"].unit, columns["revenue"].adds_up), ("$", None, True))

    def test_a_large_number_without_a_unit_has_none(self):
        source = connect("Web", "CREATE TABLE visits(day TEXT, revenue INT); INSERT INTO visits VALUES ('2026-01-01', 5000000);")
        sql = "SELECT SUM(revenue) AS revenue FROM visits"
        self.assertIsNone(describe_columns(source.run(sql), sql, source)[0].unit)

    def test_single_records_are_told_from_totals(self):
        records = ["SELECT * FROM sales", "SELECT name, price FROM products ORDER BY price LIMIT 3", "SELECT p.name, s.revenue FROM sales s JOIN products p USING (product_id) WHERE s.revenue > 1000"]
        others = ["SELECT region, SUM(revenue) AS revenue FROM sales GROUP BY region", "SELECT COUNT(*) FROM sales", "SELECT DISTINCT region FROM sales", "WITH m AS (SELECT region, SUM(revenue) AS x FROM sales GROUP BY region) SELECT region, x FROM m", "no SQL at all"]
        self.assertEqual([lists_records(sql, self.demo) for sql in records], [True] * 3)
        self.assertEqual([lists_records(sql, self.demo) for sql in others], [False] * 5)


if __name__ == "__main__":
    unittest.main()
