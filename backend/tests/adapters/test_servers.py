"""The read-only promise, kept by real servers.

Skipped unless TEST_POSTGRES_URL or TEST_MYSQL_URL is set. Use an account that may write: the point is
that this project does not, even then.
"""

import datetime
import os
import time
import unittest

from sqlalchemy import create_engine, text

from backend.adapters.databases.connector import Connector
from backend.core.analysis.periods import UnfinishedPeriods
from backend.core.data import SqlLanguage
from backend.core.problems import DatabaseProblem, QueryFailed, Refused
from backend.core.sql.guard import SqlGuard


class ServerChecks:
    address = ""
    endless = ""
    month = ""

    def setUp(self):
        self.connector = Connector()
        self.url = self.connector.parse(self.address)[1]
        self.admin = create_engine(self.url)
        self.write("DROP TABLE IF EXISTS visits", "CREATE TABLE visits(id INT PRIMARY KEY, name VARCHAR(20), amount DECIMAL(10,2))", "INSERT INTO visits VALUES (1,'Asha',10.5),(2,'Ravi',20)")
        self.source = self.connect()

    def connect(self, url=None):
        source = self.connector.connect("Shop", "", (url or self.url).render_as_string(hide_password=False))
        self.addCleanup(source.close)
        return source

    def write(self, *statements):
        with self.admin.begin() as connection:
            for statement in statements:
                connection.execute(text(statement))

    def tearDown(self):
        self.admin.dispose()

    def test_reads(self):
        rows = self.source.run("SELECT id, name, amount FROM visits ORDER BY id").rows
        self.assertEqual(rows.to_dict("records"), [{"id": 1, "name": "Asha", "amount": 10.5}, {"id": 2, "name": "Ravi", "amount": 20.0}])

    def test_signs_in_the_sql_are_only_text(self):
        self.assertEqual(self.source.run("SELECT name FROM visits WHERE name LIKE 'A%' AND name <> ':x'").rows["name"].tolist(), ["Asha"])

    def test_cannot_write_although_the_account_may(self):
        for sql in ("DELETE FROM visits", "INSERT INTO visits VALUES (3,'x',1)", "UPDATE visits SET amount = 0", "DROP TABLE visits"):
            with self.assertRaises(QueryFailed, msg=sql):
                self.source.run(sql)
        with self.admin.connect() as connection:
            self.assertEqual(float(connection.execute(text("SELECT SUM(amount) FROM visits")).scalar()), 30.5)

    def test_stops_a_slow_query(self):
        started = time.time()
        with self.assertRaises(QueryFailed) as caught:
            self.source.run(self.endless, seconds=1)
        self.assertEqual(caught.exception.kind, "timeout")
        self.assertLess(time.time() - started, 5)
        self.assertEqual(len(self.source.run("SELECT id FROM visits").rows), 2)  # and the connection still works

    def test_wrong_sql_and_no_server_are_different(self):
        with self.assertRaises(QueryFailed) as wrong:
            self.source.run("SELECT nope FROM visits")
        self.assertEqual(wrong.exception.kind, "sql")
        self.assertIn("nope", str(wrong.exception))
        with self.assertRaisesRegex(DatabaseProblem, "does not answer"):
            self.connect(self.url.set(port=9))

    def test_a_wrong_password_is_not_shown(self):
        with self.assertRaises(DatabaseProblem) as caught:
            self.connect(self.url.set(username="nobody", password="Secret99", port=9))
        self.assertNotIn("Secret99", str(caught.exception))

    def test_an_unfinished_month_is_noticed(self):
        days = ", ".join(f"('{(datetime.date(2025, 1, 1) + datetime.timedelta(days=i)).isoformat()}', 1)" for i in range(100))  # until 2025-04-10
        self.write("DROP TABLE IF EXISTS orders", "CREATE TABLE orders(sold DATE, revenue INT)", f"INSERT INTO orders VALUES {days}")
        sql = f"SELECT {self.month} AS month, SUM(revenue) AS revenue FROM orders GROUP BY {self.month}"
        source = self.connect()
        rows, finding = UnfinishedPeriods().leave_out(source.run(sql).rows, sql, source)
        self.assertEqual(len(rows), 3)
        self.assertIn("10 April 2025", finding.text)


@unittest.skipUnless(os.environ.get("TEST_POSTGRES_URL"), "TEST_POSTGRES_URL is not set")
class TestPostgres(ServerChecks, unittest.TestCase):
    address = os.environ.get("TEST_POSTGRES_URL", "")
    month = "DATE_TRUNC('month', sold)"
    endless = "SELECT COUNT(*) FROM generate_series(1, 100000) a, generate_series(1, 100000) b"

    def test_cannot_use_up_a_sequence(self):
        self.write("DROP SEQUENCE IF EXISTS tickets", "CREATE SEQUENCE tickets")
        with self.assertRaisesRegex(QueryFailed, "read-only"):
            self.source.run("SELECT nextval('tickets')")


@unittest.skipUnless(os.environ.get("TEST_MYSQL_URL"), "TEST_MYSQL_URL is not set")
class TestMySql(ServerChecks, unittest.TestCase):
    address = os.environ.get("TEST_MYSQL_URL", "")
    month = "DATE_FORMAT(sold, '%Y-%m')"
    endless = "SELECT COUNT(*) FROM information_schema.columns a, information_schema.columns b, information_schema.columns c"

    def test_comments_that_mysql_runs_do_not_pass_the_guard(self):
        sql = "SELECT 1 /*!50000 + 1 */ AS x"
        self.assertEqual(self.source.run(sql).rows["x"][0], 2)  # MySQL really runs it
        with self.assertRaises(Refused):
            SqlGuard().check(sql, SqlLanguage("MySQL", "mysql", ""))


if __name__ == "__main__":
    unittest.main()
