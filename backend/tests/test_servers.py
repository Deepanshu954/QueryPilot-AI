"""The read-only promise, kept by real servers.

Skipped unless TEST_POSTGRES_URL or TEST_MYSQL_URL is set. Use an account that may write: the point is
that this project does not, even then.
"""

import datetime
import os
import time
import unittest

from sqlalchemy import create_engine, text

from backend import database as db


class ServerChecks:
    address = ""
    sleep = ""
    percent = "SELECT name FROM visits WHERE name LIKE 'A%' AND name <> ':x'"

    def setUp(self):
        url = db.parse_address(self.address)
        self.admin = create_engine(url)
        with self.admin.begin() as connection:
            connection.execute(text("DROP TABLE IF EXISTS visits"))
            connection.execute(text("CREATE TABLE visits(id INT PRIMARY KEY, name VARCHAR(20), amount DECIMAL(10,2))"))
            connection.execute(text("INSERT INTO visits VALUES (1,'Asha',10.5),(2,'Ravi',20)"))
        self.engine = db.open_engine(url)

    def tearDown(self):
        self.engine.dispose()
        self.admin.dispose()

    def test_reads(self):
        rows = db.run_query(self.engine, "SELECT id, name, amount FROM visits ORDER BY id").rows
        self.assertEqual(rows.to_dict("records"), [{"id": 1, "name": "Asha", "amount": 10.5}, {"id": 2, "name": "Ravi", "amount": 20.0}])

    def test_signs_in_the_sql_are_only_text(self):
        self.assertEqual(db.run_query(self.engine, self.percent).rows["name"].tolist(), ["Asha"])

    def test_cannot_write_although_the_account_may(self):
        for sql in ("DELETE FROM visits", "INSERT INTO visits VALUES (3,'x',1)", "UPDATE visits SET amount = 0", "DROP TABLE visits"):
            with self.assertRaises(db.QueryFailed, msg=sql):
                db.run_query(self.engine, sql)
        with self.admin.connect() as connection:
            self.assertEqual(float(connection.execute(text("SELECT SUM(amount) FROM visits")).scalar()), 30.5)

    def test_stops_a_slow_query(self):
        started = time.time()
        with self.assertRaises(db.QueryFailed) as caught:
            db.run_query(self.engine, self.sleep, seconds=1)
        self.assertEqual(caught.exception.kind, "timeout")
        self.assertLess(time.time() - started, 5)
        self.assertEqual(len(db.run_query(self.engine, "SELECT id FROM visits").rows), 2)  # and the connection still works

    def test_wrong_sql_and_no_server_are_different(self):
        with self.assertRaises(db.QueryFailed) as wrong:
            db.run_query(self.engine, "SELECT nope FROM visits")
        self.assertEqual(wrong.exception.kind, "sql")
        self.assertIn("nope", str(wrong.exception))
        with self.assertRaisesRegex(db.DatabaseProblem, "does not answer"):
            db.open_engine(self.engine.url.set(port=9))

    def test_a_whole_question(self):
        from unittest.mock import patch

        from backend import agent_graph as graph
        from backend.data_sources import connect_source
        from backend.tests.helpers import ScriptedAi

        with self.admin.begin() as connection:
            connection.execute(text("DROP TABLE IF EXISTS orders"))
            connection.execute(text("CREATE TABLE orders(id INT PRIMARY KEY, sold DATE, area VARCHAR(20), revenue DECIMAL(10,2))"))
            for i in range(1500):
                connection.execute(text("INSERT INTO orders VALUES (:i, :d, :a, :r)"), {"i": i, "d": f"2025-{i % 12 + 1:02}-{i % 28 + 1:02}", "a": "North" if i % 2 else "South", "r": 100 + i % 2 * 50})
        source = connect_source("Shop", "", self.address)
        ai = ScriptedAi(sql="SELECT * FROM orders ORDER BY sold", layout={"charts": [{"type": "line", "data_source_col_x": "sold", "data_source_col_y": "revenue"}]})
        with patch.object(graph.ai, "ask", ai):
            reply = graph.answer("Forecast revenue", [source])
        self.assertEqual((len(reply["query_results"]), reply["cut"], reply["query_results"][0]["sold"]), (1000, True, "2025-01-01"))
        self.assertIsInstance(reply["query_results"][0]["revenue"], float)
        self.assertEqual(reply["dashboard"]["charts"][0]["type"], "line")
        self.assertTrue(reply["forecast"]["drivers"][0].endswith("2025-12-28"))
        self.assertTrue(reply["has_explainability_potential"])
        source.close()

    def test_an_unfinished_month_is_noticed(self):
        from backend.data_sources import connect_source
        from backend.periods import finished_periods

        with self.admin.begin() as connection:
            connection.execute(text("DROP TABLE IF EXISTS orders"))
            connection.execute(text("CREATE TABLE orders(sold DATE, revenue INT)"))
            for i in range(100):  # until 2025-04-10
                connection.execute(text("INSERT INTO orders VALUES (:d, 1)"), {"d": (datetime.date(2025, 1, 1) + datetime.timedelta(days=i)).isoformat()})
        source = connect_source("Shop", "", self.address)
        sql = f"SELECT {self.month} AS month, SUM(revenue) AS revenue FROM orders GROUP BY {self.month}"
        rows, note = finished_periods(db.run_query(source.engine, sql).rows, sql, source)
        self.assertEqual(len(rows), 3)
        self.assertIn("2025-04-10", note)
        source.close()

    def test_a_wrong_password_is_not_shown(self):
        with self.assertRaises(db.DatabaseProblem) as caught:
            db.open_engine(self.engine.url.set(username="nobody", password="Secret99", port=9))
        self.assertNotIn("Secret99", str(caught.exception))


@unittest.skipUnless(os.environ.get("TEST_POSTGRES_URL"), "TEST_POSTGRES_URL is not set")
class TestPostgres(ServerChecks, unittest.TestCase):
    address = os.environ.get("TEST_POSTGRES_URL", "")
    month = "DATE_TRUNC('month', sold)"
    sleep = "SELECT COUNT(*) FROM generate_series(1, 100000) a, generate_series(1, 100000) b"

    def test_cannot_use_up_a_sequence(self):
        with self.admin.begin() as connection:
            connection.execute(text("DROP SEQUENCE IF EXISTS tickets"))
            connection.execute(text("CREATE SEQUENCE tickets"))
        with self.assertRaisesRegex(db.QueryFailed, "read-only"):
            db.run_query(self.engine, "SELECT nextval('tickets')")


@unittest.skipUnless(os.environ.get("TEST_MYSQL_URL"), "TEST_MYSQL_URL is not set")
class TestMySql(ServerChecks, unittest.TestCase):
    address = os.environ.get("TEST_MYSQL_URL", "")
    month = "DATE_FORMAT(sold, '%Y-%m')"
    sleep = "SELECT COUNT(*) FROM information_schema.columns a, information_schema.columns b, information_schema.columns c"

    def test_comments_that_mysql_runs_do_not_pass_the_guard(self):
        from backend.sql_guard import check_sql

        sql = "SELECT 1 /*!50000 + 1 */ AS x"
        self.assertEqual(db.run_query(self.engine, sql).rows["x"][0], 2)  # MySQL really runs it
        self.assertEqual(check_sql(sql, "mysql", None).problem, "security")


if __name__ == "__main__":
    unittest.main()
