"""Questions that a database can answer, suggested by looking at its tables."""

import unittest

from backend.adapters.databases.connector import Connector
from backend.adapters.databases.demo import DemoShop
from backend.core.data import Column, DataSource, Table
from backend.core.ideas import QuestionIdeas
from backend.tests.helpers import MONTHS, OFFICE, REGIONS, connect


def source(name="Shop", **tables):
    made = {t: Table(t, [Column(*c.split(":")) for c in columns.split()]) for t, columns in tables.items()}
    return DataSource(name, "SQLite", None, made)


class TestStarters(unittest.TestCase):
    def texts(self, *sources):
        return [i.text for i in QuestionIdeas().starters(sources)]

    def test_the_demo_shop(self):
        ideas = QuestionIdeas().starters([DemoShop(Connector()).open()])
        self.assertEqual([(i.text, i.shows) for i in ideas][:5], [
            ("Show revenue by region", "bars"),
            ("Show revenue by month", "line"),
            ("Forecast next month's revenue", "forecast"),
            ("Show revenue by month for each category", "line"),
            ("Show the 10 sales with the highest revenue", "table"),
        ])

    def test_a_table_without_numbers(self):
        self.assertEqual(self.texts(connect("Office", OFFICE)), ["How many staff are there?", "Show the first 10 staff"])
        self.assertIn("How many staff members per city?", self.texts(source(staff_members="id:INTEGER city:TEXT")))

    def test_what_cannot_be_added_up_is_averaged(self):
        self.assertIn("Show average price by category", self.texts(source(products="id:INTEGER name:TEXT price:REAL category:TEXT")))

    def test_names_mails_and_ids_are_no_groups(self):
        texts = self.texts(source(customers="id:INTEGER customer_id:INTEGER full_name:TEXT email:TEXT amount:REAL"))
        self.assertFalse(any(" by " in t for t in texts), texts)

    def test_names_of_columns_become_words(self):
        self.assertEqual(self.texts(source(order_items="orderedAt:DATETIME net_amount:DECIMAL(10,2) sales_channel:VARCHAR(20)"))[0], "Show net amount by sales channel")

    def test_the_newest_database_comes_first_and_all_get_a_turn(self):
        texts = self.texts(source("Old", sales="date:DATE revenue:REAL region:TEXT"), source("New", visits="day:DATE visitors:INTEGER country:TEXT"))
        self.assertEqual(texts[0], "Show visitors by country")
        self.assertIn("Show revenue by region", texts)

    def test_a_database_without_tables_has_none(self):
        self.assertEqual(self.texts(source()), [])


class TestNext(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo = DemoShop(Connector()).open()

    def after(self, question, sql):
        return [i.text for i in QuestionIdeas().after(question, sql, self.demo)]

    def test_the_same_number_seen_from_other_sides(self):
        self.assertEqual(self.after("Show revenue by region", REGIONS), ["Show revenue by month", "Show revenue by category", "Show revenue by month for each region"])
        self.assertEqual(self.after("Show revenue by month", MONTHS), ["Show revenue by region", "Show revenue by month for each region", "Show revenue by category"])

    def test_the_number_is_the_one_that_was_asked_for(self):
        self.assertEqual(self.after("pieces?", "SELECT region, SUM(quantity) AS n FROM sales GROUP BY region")[0], "Show quantity by month")

    def test_after_records_or_a_strange_query_there_are_still_ideas(self):
        for sql in ("SELECT * FROM sales", "SELECT COUNT(*) FROM products", "not sql ("):
            self.assertEqual(len(self.after("x", sql)), 3, sql)

    def test_what_was_just_asked_is_not_suggested(self):
        self.assertNotIn("Show revenue by month", self.after("show revenue by month", "SELECT 1"))


if __name__ == "__main__":
    unittest.main()
