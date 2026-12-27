"""Connections and queries with SQLite files. test_servers.py does the same with real servers."""

import os
import sqlite3
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from backend.adapters.databases.connector import Connector
from backend.adapters.databases.drivers import Sqlite
from backend.core.problems import DatabaseProblem, QueryFailed


class TestSqlite(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = os.path.join(self.folder.name, "shop.db")
        with sqlite3.connect(self.path) as file:
            file.executescript("CREATE TABLE logs(id INTEGER, error TEXT); INSERT INTO logs VALUES (1,'timeout'),(2,'timeout'),(3,'disk full');")
        file.close()
        self.source = Connector().connect("Logs", "SQLite", f"sqlite:///{self.path}")
        self.addCleanup(self.source.close)

    def run_sql(self, sql, **limits):
        return self.source.run(sql, **limits)

    def test_connecting_reads_tables_and_columns(self):
        self.assertEqual({t: [(c.name, c.type) for c in table.columns] for t, table in self.source.tables.items()}, {"logs": [("id", "INTEGER"), ("error", "TEXT")]})
        self.assertEqual((self.source.language.title, self.source.problem), ("SQLite", None))

    def test_a_missing_file_is_refused_and_not_created(self):
        missing = os.path.join(self.folder.name, "slaes.db")
        with self.assertRaisesRegex(DatabaseProblem, "slaes.db"):
            Connector().connect("x", "", f"sqlite:///{missing}")
        self.assertFalse(os.path.exists(missing))

    def test_a_database_without_tables_is_refused(self):
        empty = os.path.join(self.folder.name, "empty.db")
        sqlite3.connect(empty).execute("PRAGMA user_version = 1").connection.close()
        with self.assertRaisesRegex(DatabaseProblem, "no tables"):
            Connector().connect("x", "", f"sqlite:///{empty}")

    def test_rows_come_back(self):
        result = self.run_sql("SELECT error, COUNT(*) AS times FROM logs GROUP BY error ORDER BY times DESC")
        self.assertEqual(result.rows.to_dict("records"), [{"error": "timeout", "times": 2}, {"error": "disk full", "times": 1}])
        self.assertFalse(result.more)

    def test_two_columns_with_one_name_are_both_kept(self):
        self.assertEqual(list(self.run_sql("SELECT a.id, b.id FROM logs a JOIN logs b ON a.id = b.id").rows.columns), ["id", "id_2"])

    def test_signs_in_the_sql_are_only_text(self):
        self.assertEqual(len(self.run_sql("SELECT id FROM logs WHERE error LIKE 'time%' AND error <> ':x'").rows), 2)

    def test_one_giant_value_is_stopped(self):
        for sql in ("SELECT hex(zeroblob(400000000)) AS x", "SELECT replace(hex(zeroblob(9999)), '0', hex(zeroblob(9999))) AS x"):
            with self.assertRaisesRegex(QueryFailed, "too large") as caught:
                self.run_sql(sql)
            self.assertEqual(caught.exception.kind, "sql")

    def test_a_query_cannot_use_up_the_memory(self):
        endless = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT i FROM n ORDER BY random()"
        wide = f"SELECT {', '.join(f'zeroblob(4000000) AS c{i}' for i in range(200))}"
        for sql in (endless, wide):
            with self.assertRaisesRegex(QueryFailed, "too much memory"):
                self.run_sql(sql)
        self.assertEqual(len(self.run_sql("SELECT * FROM logs").rows), 3)  # the next one works again

    def test_a_result_with_long_texts_ends_earlier(self):
        texts = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 2000) SELECT i, hex(zeroblob(50000)) AS x FROM n"
        result = self.run_sql(texts, most=2000)  # 200 million letters
        self.assertTrue(result.more)
        self.assertTrue(100 < len(result.rows) < 1000, len(result.rows))

    def test_a_large_result_is_cut_and_says_so(self):
        numbers = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 5000) SELECT i FROM n -- all"
        result = self.run_sql(numbers, most=1000)
        self.assertEqual((len(result.rows), result.more), (1000, True))
        exactly = self.run_sql("SELECT 1 AS i", most=1)
        self.assertEqual((len(exactly.rows), exactly.more), (1, False))

    def test_the_connection_itself_cannot_write(self):
        with self.assertRaises(QueryFailed) as caught:
            self.run_sql("DELETE FROM logs")
        self.assertEqual(caught.exception.kind, "sql")
        self.assertEqual(len(self.run_sql("SELECT * FROM logs").rows), 3)

    def test_a_wrong_query_reports_the_databases_own_words(self):
        with self.assertRaisesRegex(QueryFailed, "^no such column: nope$"):
            self.run_sql("SELECT nope FROM logs")

    def test_a_query_that_takes_too_long_is_stopped(self):
        endless = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT COUNT(*) FROM n"
        started = time.time()
        with self.assertRaises(QueryFailed) as caught:
            self.run_sql(endless, seconds=1)
        self.assertEqual(caught.exception.kind, "timeout")
        self.assertLess(time.time() - started, 4)

    def test_many_visitors_at_once_do_not_disturb_each_other(self):
        numbers = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 30000) SELECT i FROM n"
        with ThreadPoolExecutor(20) as visitors:
            counts = list(visitors.map(lambda _: len(self.run_sql(numbers, most=30000).rows), range(60)))
        self.assertEqual(counts, [30000] * 60)

    def test_a_connection_that_breaks_reports_its_own_error(self):
        with patch.object(Sqlite, "limit_time", side_effect=lambda connection, _: connection.connection.driver_connection.close()):
            with self.assertRaises(QueryFailed):
                self.run_sql("SELECT 1")

    def test_a_database_that_is_gone_is_not_a_wrong_query(self):
        os.remove(self.path)
        self.source.close()
        with self.assertRaises(QueryFailed) as caught:
            self.run_sql("SELECT 1")
        self.assertEqual(caught.exception.kind, "connection")
        self.assertIsNotNone(self.source.problem)  # the page can show it

    def test_a_driver_that_is_not_installed_is_named(self):
        with self.assertRaisesRegex(DatabaseProblem, "pip install pyodbc"):
            Connector().connect("x", "", "mssql+pyodbc://u:p@h/d")


if __name__ == "__main__":
    unittest.main()
