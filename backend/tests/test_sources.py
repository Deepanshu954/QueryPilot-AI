"""Connected databases, which one a query goes to, and what the AI is told about them."""

import os
import unittest
from unittest.mock import patch

from backend import data_sources as ds, vector_store as vs
from backend.database import DatabaseProblem, run_query
from backend.tests.helpers import NEW_SHOP, OFFICE, OLD_SHOP, sqlite_address


def shop(name, script):
    return ds.connect_source(name, "SQLite", sqlite_address(script))


class TestSources(unittest.TestCase):
    def test_connecting_reads_tables_and_columns(self):
        source = shop("Old shop", OLD_SHOP)
        self.assertEqual({t: [c.name for c in table.columns] for t, table in source.tables.items()}, {"orders": ["id", "amount"]})
        self.assertEqual((source.dialect, source.problem), ("sqlite", None))

    def test_a_database_without_tables_is_refused(self):
        with self.assertRaisesRegex(DatabaseProblem, "no tables"):
            shop("Empty", "PRAGMA user_version = 1; CREATE TABLE x(i); DROP TABLE x;")

    def test_the_demo_shop_is_the_same_every_time(self):
        demo = ds.demo_source()
        self.assertEqual(demo.name, "Demo Sales Warehouse")
        self.assertEqual(run_query(demo.engine, "SELECT COUNT(*) AS n, SUM(revenue) AS r FROM sales").rows.to_dict("records"), [{"n": 1244, "r": 32632140.0}])

    def test_settings_that_do_not_work_lead_to_the_demo_and_a_message(self):
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://nobody:x@127.0.0.1:9/none"}):
            source, problem = ds.first_source()
        self.assertEqual(source.name, "Demo Sales Warehouse")
        self.assertIn("does not answer", problem)

    def test_settings_that_work_are_used(self):
        with patch.dict(os.environ, {"DATABASE_URL": sqlite_address(OFFICE)}):
            source, problem = ds.first_source()
        self.assertEqual((source.name, list(source.tables), problem), ("Primary SQLite", ["staff"], None))


class TestChoosingADatabase(unittest.TestCase):
    def setUp(self):
        self.old, self.new, self.office = shop("Old shop", OLD_SHOP), shop("New shop", NEW_SHOP), shop("Office", OFFICE)
        self.all = [self.old, self.new, self.office]

    def test_the_named_database_is_used(self):
        self.assertIs(ds.pick_source(self.all, {"orders"}, "Old shop"), self.old)
        self.assertIs(ds.pick_source(self.all, {"orders"}, "“new shop”."), self.new)

    def test_without_a_name_the_tables_decide(self):
        self.assertIs(ds.pick_source(self.all, {"staff"}, None), self.office)
        self.assertIs(ds.pick_source(self.all, {"orders"}, None), self.new)  # the newer of two

    def test_a_wrong_name_is_corrected_by_the_tables(self):
        self.assertIs(ds.pick_source(self.all, {"staff"}, "Old shop"), self.office)

    def test_tables_from_two_databases_are_explained(self):
        with self.assertRaisesRegex(ds.NoSuchTable, "orders .*Old shop.*staff .*Office"):
            ds.pick_source(self.all, {"orders", "staff"}, None)

    def test_an_unknown_table_is_explained(self):
        with self.assertRaisesRegex(ds.NoSuchTable, "customers"):
            ds.pick_source(self.all, {"customers"}, None)


class TestWhatTheAiIsTold(unittest.TestCase):
    def test_two_tables_with_one_name_keep_their_own_columns(self):
        old, new = shop("Old shop", OLD_SHOP), shop("New shop", NEW_SHOP)
        told = vs.describe([old, new], "how much?")
        first, second = told.split('Database "New shop"')
        self.assertIn("- amount (REAL)", first)
        self.assertNotIn("- buyer", first)
        self.assertIn("- buyer (TEXT)", second)
        self.assertNotIn("- buyer", vs.describe([old], "how much?"))

    def test_only_connected_databases_are_mentioned(self):
        told = vs.describe([shop("Office", OFFICE)], "who?")
        self.assertIn("staff", told)
        self.assertNotIn("sales", told)
        self.assertNotIn("Revenue", told)  # the glossary belongs to the demo shop

    def test_the_demo_shop_has_real_descriptions(self):
        told = vs.describe([ds.demo_source()], "revenue?")
        self.assertIn("Asia-Pacific", told)
        self.assertNotIn("North India", told)
        self.assertNotIn("returns", told)

    def test_few_tables_never_touch_the_vector_database(self):
        with patch.object(vs, "_collection", side_effect=AssertionError("not needed")):
            vs.describe([shop("Office", OFFICE)], "who?")

    def many(self):
        filler = "".join(f"CREATE TABLE archive_{i}(id INTEGER, code TEXT);" for i in range(60))
        return shop("Large", filler + "CREATE TABLE employees(id INTEGER, full_name TEXT, salary REAL); CREATE TABLE invoices(id INTEGER, customer TEXT, amount_due REAL);")

    def test_many_tables_are_searched(self):
        told = vs.describe([self.many()], "What is the average salary of our staff?")
        self.assertIn("employees", told)
        self.assertLessEqual(told.count("Table: "), vs.TABLES_FOUND)
        self.assertIn("62 tables", told)  # the AI is told that it sees only a part

    def test_without_the_vector_database_words_decide(self):
        with patch.object(vs, "_collection", side_effect=RuntimeError("broken")):
            told = vs.describe([self.many()], "unpaid invoices per customer")
        self.assertIn("Table: invoices", told)


if __name__ == "__main__":
    unittest.main()
