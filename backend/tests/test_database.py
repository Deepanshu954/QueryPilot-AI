"""Addresses, connections and running a query. SQLite here; test_servers.py does the same with real servers."""

import os
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

from backend import database as db


class TestAddresses(unittest.TestCase):
    def test_short_names_get_their_driver(self):
        self.assertEqual(db.parse_address("postgres://u:p@h/d").drivername, "postgresql+psycopg2")
        self.assertEqual(db.parse_address("postgresql://u:p@h/d").drivername, "postgresql+psycopg2")
        self.assertEqual(db.parse_address("mysql://u:p@h/d").drivername, "mysql+pymysql")

    def test_a_password_may_contain_any_character(self):
        for password in ("p@ss", "a/b", "a:b", "a#b?c", "100%", "p@ss@word"):
            url = db.parse_address(f"mysql://root:{password}@localhost:3306/shop")
            self.assertEqual((url.password, url.host, url.port, url.database), (password, "localhost", 3306, "shop"), password)

    def test_an_encoded_password_is_decoded_once(self):
        self.assertEqual(db.parse_address("mysql://root:p%40ss@localhost/shop").password, "p@ss")

    def test_settings_with_a_difficult_password(self):
        settings = {"DB_DIALECT": "mysql", "DB_HOST": "localhost", "DB_USER": "root", "DB_PASS": "p@ss/word", "DB_NAME": "shop"}
        with patch.dict(os.environ, settings, clear=True):
            url = db.configured_address()
        self.assertEqual((url.password, url.host, url.port), ("p@ss/word", "localhost", 3306))

    def test_no_settings_no_address(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(db.configured_address())

    def test_unknown_kinds_and_nonsense_are_refused(self):
        for address in ("oracle://u:p@h/d", "just text", "file:///etc/passwd", ""):
            with self.assertRaises(db.DatabaseProblem):
                db.parse_address(address)

    def test_messages_never_contain_the_password(self):
        for text in ("cannot reach postgresql://admin:Secret99@db:5432/x", "mysql+pymysql://root:Sec@ret99@h/x failed"):
            hidden = db.hide_passwords(text)
            self.assertNotIn("ret99", hidden)
            self.assertIn("***", hidden)


class TestRowsForThePage(unittest.TestCase):
    def test_every_kind_of_value_becomes_something_a_page_can_show(self):
        import datetime
        import uuid

        import pandas as pd

        rows = pd.DataFrame({
            "day": [datetime.date(2026, 1, 31), None],
            "month": pd.to_datetime(["2026-01-01", "2026-02-01"]),
            "moment": pd.to_datetime(["2026-01-01 10:30", "2026-02-01 00:00"]),
            "amount": [1.5, float("nan")],
            "key": [uuid.UUID(int=1), None],
            "tags": [["a", "b"], None],
            "yes": [True, False],
        })
        self.assertEqual(db.records(rows)[0], {"day": "2026-01-31", "month": "2026-01-01", "moment": "2026-01-01T10:30:00", "amount": 1.5, "key": "00000000-0000-0000-0000-000000000001", "tags": ["a", "b"], "yes": True})
        self.assertEqual(db.records(rows)[1], {"day": None, "month": "2026-02-01", "moment": "2026-02-01T00:00:00", "amount": None, "key": None, "tags": None, "yes": False})


    def test_numbers_too_long_for_a_browser_become_text(self):
        import pandas as pd

        self.assertEqual(db.records(pd.DataFrame({"id": [1234567890123456789, 5]})), [{"id": "1234567890123456789"}, {"id": 5}])


class TestSqlite(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.folder.name, "shop.db")
        with sqlite3.connect(self.path) as file:
            file.executescript("CREATE TABLE logs(id INTEGER, error TEXT); INSERT INTO logs VALUES (1,'timeout'),(2,'timeout'),(3,'disk full');")
        file.close()
        self.engine = db.open_engine(f"sqlite:///{self.path}")

    def tearDown(self):
        self.engine.dispose()
        self.folder.cleanup()

    def test_a_missing_file_is_refused_and_not_created(self):
        missing = os.path.join(self.folder.name, "slaes.db")
        with self.assertRaisesRegex(db.DatabaseProblem, "slaes.db"):
            db.open_engine(f"sqlite:///{missing}")
        self.assertFalse(os.path.exists(missing))

    def test_rows_come_back(self):
        result = db.run_query(self.engine, "SELECT error, COUNT(*) AS times FROM logs GROUP BY error ORDER BY times DESC")
        self.assertEqual(result.rows.to_dict("records"), [{"error": "timeout", "times": 2}, {"error": "disk full", "times": 1}])
        self.assertFalse(result.cut)

    def test_two_columns_with_one_name_are_both_kept(self):
        self.assertEqual(list(db.run_query(self.engine, "SELECT a.id, b.id FROM logs a JOIN logs b ON a.id = b.id").rows.columns), ["id", "id_2"])

    def test_signs_in_the_sql_are_only_text(self):
        self.assertEqual(len(db.run_query(self.engine, "SELECT id FROM logs WHERE error LIKE 'time%' AND error <> ':x'").rows), 2)

    def test_a_large_result_is_cut_and_says_so(self):
        numbers = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 5000) SELECT i FROM n -- all"
        result = db.run_query(self.engine, numbers, most=1000)
        self.assertEqual((len(result.rows), result.cut), (1000, True))
        self.assertEqual((len(db.run_query(self.engine, "SELECT 1 AS i", most=1).rows), db.run_query(self.engine, "SELECT 1 AS i", most=1).cut), (1, False))

    def test_the_connection_itself_cannot_write(self):
        with self.assertRaises(db.QueryFailed) as caught:
            db.run_query(self.engine, "DELETE FROM logs")
        self.assertEqual(caught.exception.kind, "sql")
        self.assertEqual(len(db.run_query(self.engine, "SELECT * FROM logs").rows), 3)

    def test_a_wrong_query_reports_the_databases_own_words(self):
        with self.assertRaisesRegex(db.QueryFailed, "no such column: nope") as caught:
            db.run_query(self.engine, "SELECT nope FROM logs")
        self.assertNotIn("sqlalche.me", str(caught.exception))
        self.assertNotIn("[SQL:", str(caught.exception))

    def test_a_query_that_takes_too_long_is_stopped(self):
        endless = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT COUNT(*) FROM n"
        started = time.time()
        with self.assertRaises(db.QueryFailed) as caught:
            db.run_query(self.engine, endless, seconds=1)
        self.assertEqual(caught.exception.kind, "timeout")
        self.assertLess(time.time() - started, 4)

    def test_many_visitors_at_once_do_not_disturb_each_other(self):
        from concurrent.futures import ThreadPoolExecutor

        numbers = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 30000) SELECT i FROM n"
        with ThreadPoolExecutor(20) as visitors:
            counts = list(visitors.map(lambda _: len(db.run_query(self.engine, numbers, most=30000).rows), range(60)))
        self.assertEqual(counts, [30000] * 60)

    def test_a_connection_that_breaks_reports_its_own_error(self):
        with self.assertRaises(db.QueryFailed), patch.object(db.pd.DataFrame, "from_records"):
            with patch.object(db, "_limit_time", side_effect=lambda connection, *_: connection.connection.driver_connection.close()):
                db.run_query(self.engine, "SELECT 1")

    def test_a_database_that_is_gone_is_not_a_wrong_query(self):
        os.remove(self.path)
        self.engine.dispose()
        with self.assertRaises(db.QueryFailed) as caught:
            db.run_query(self.engine, "SELECT 1")
        self.assertEqual(caught.exception.kind, "connection")

    def test_a_driver_that_is_not_installed_is_named(self):
        with self.assertRaisesRegex(db.DatabaseProblem, "pyodbc"):
            db.open_engine("mssql+pyodbc://u:p@h/d")


if __name__ == "__main__":
    unittest.main()
