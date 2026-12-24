"""Which of several databases gets a query."""

import unittest

from backend.core.data import Column, DataSource, SqlLanguage, Table
from backend.core.ports import Database
from backend.core.problems import Refused
from backend.core.sql.router import QueryRouter


class NoDatabase(Database):
    """Knows its language and nothing else: choosing a database must not ask one."""

    def __init__(self, grammar="sqlite"):
        self.language = SqlLanguage(grammar, grammar, "")

    def read_tables(self):
        raise AssertionError("asked")

    def run(self, sql, most, seconds):
        raise AssertionError("asked")

    def quote(self, name):
        return name

    def close(self):
        pass


def source(name, tables, grammar="sqlite"):
    return DataSource(name, "SQLite", NoDatabase(grammar), {t: Table(t, [Column("id", "INTEGER")]) for t in tables})


class TestChoosingADatabase(unittest.TestCase):
    def setUp(self):
        self.old, self.new, self.office = source("Old shop", ["orders"]), source("New shop", ["orders"]), source("Office", ["staff"])
        self.router = QueryRouter()

    def route(self, sql, named=None, sources=None):
        return self.router.route(sql, sources or [self.old, self.new, self.office], named)

    def test_the_named_database_is_used(self):
        self.assertIs(self.route("SELECT * FROM orders", "Old shop"), self.old)
        self.assertIs(self.route("SELECT * FROM orders", "“new shop”."), self.new)

    def test_without_a_name_the_tables_decide(self):
        self.assertIs(self.route("SELECT * FROM staff"), self.office)
        self.assertIs(self.route("SELECT * FROM orders"), self.new)  # the newer of two

    def test_a_wrong_name_is_corrected_by_the_tables(self):
        self.assertIs(self.route("SELECT * FROM staff", "Old shop"), self.office)

    def test_tables_from_two_databases_are_explained(self):
        with self.assertRaisesRegex(Refused, "orders .*Old shop.*staff .*Office.*one database only"):
            self.route("SELECT * FROM orders, staff")

    def test_an_unknown_table_is_explained(self):
        with self.assertRaisesRegex(Refused, "customers") as caught:
            self.route("SELECT * FROM customers")
        self.assertEqual(caught.exception.kind, "sql")

    def test_a_harmful_statement_is_refused_before_anything_else(self):
        with self.assertRaises(Refused) as caught:
            self.route("DELETE FROM customers")
        self.assertEqual(caught.exception.kind, "security")

    def test_the_last_word_is_spoken_in_the_language_of_the_chosen_database(self):
        shop = source("Shop", ["orders"], "mysql")
        with self.assertRaises(Refused):  # a comment for SQLite, a command for MySQL
            self.route("SELECT 1 /*!50000 , SLEEP(5) */ FROM orders", sources=[shop, self.office])

    def test_without_any_database(self):
        with self.assertRaisesRegex(Refused, "No database"):
            self.router.route("SELECT 1", [], None)


if __name__ == "__main__":
    unittest.main()
