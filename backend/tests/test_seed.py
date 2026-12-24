"""The script that puts sample data into the database from the settings."""

import contextlib
import sqlite3
import unittest

from backend.core.problems import DatabaseProblem
from backend.seed_data import seed_database
from backend.settings import Settings
from backend.tests.helpers import sqlite_address


class TestSeed(unittest.TestCase):
    def rows(self, address, sql):
        with contextlib.closing(sqlite3.connect(address.removeprefix("sqlite:///"))) as file:
            return file.execute(sql).fetchall()

    def test_an_empty_database_is_filled(self):
        address = sqlite_address("PRAGMA user_version = 1;")
        self.assertIn("4 products", seed_database(Settings(database_url=address)))
        self.assertEqual(self.rows(address, "SELECT COUNT(*) FROM products"), [(4,)])
        self.assertGreater(self.rows(address, "SELECT COUNT(*) FROM sales")[0][0], 100_000)
        self.assertEqual(self.rows(address, "SELECT COUNT(*) FROM sales JOIN products USING (product_id) WHERE revenue <> quantity * price"), [(0,)])

    def test_existing_tables_are_never_replaced(self):
        address = sqlite_address("CREATE TABLE sales(mine TEXT); INSERT INTO sales VALUES ('keep me');")
        with self.assertRaisesRegex(DatabaseProblem, "already has: sales. Nothing was changed"):
            seed_database(Settings(database_url=address))
        self.assertEqual(self.rows(address, "SELECT mine FROM sales"), [("keep me",)])

    def test_without_a_database_it_says_what_to_do(self):
        with self.assertRaisesRegex(DatabaseProblem, "DATABASE_URL"):
            seed_database(Settings())


if __name__ == "__main__":
    unittest.main()
