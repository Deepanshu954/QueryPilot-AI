"""The script that puts sample data into the database from the settings."""

import contextlib
import io
import os
import sqlite3
import unittest
from unittest.mock import patch

from backend import seed_data
from backend.tests.helpers import sqlite_address


class TestSeed(unittest.TestCase):
    def seed(self, script):
        address = sqlite_address(script)
        with patch.dict(os.environ, {"DATABASE_URL": address}), contextlib.redirect_stdout(io.StringIO()) as said:
            try:
                seed_data.seed_database()
            except SystemExit as stop:
                return str(stop), address
        return said.getvalue(), address

    def rows(self, address, sql):
        with contextlib.closing(sqlite3.connect(address.removeprefix("sqlite:///"))) as file:
            return file.execute(sql).fetchall()

    def test_an_empty_database_is_filled(self):
        _, address = self.seed("PRAGMA user_version = 1;")
        self.assertEqual(self.rows(address, "SELECT COUNT(*) FROM products"), [(4,)])
        self.assertGreater(self.rows(address, "SELECT COUNT(*) FROM sales")[0][0], 80_000)

    def test_existing_tables_are_never_replaced(self):
        said, address = self.seed("CREATE TABLE sales(mine TEXT); INSERT INTO sales VALUES ('keep me');")
        self.assertIn("already", said)
        self.assertEqual(self.rows(address, "SELECT mine FROM sales"), [("keep me",)])


if __name__ == "__main__":
    unittest.main()
