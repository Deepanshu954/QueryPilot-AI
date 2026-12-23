"""What may run, and what may not. No database is involved here."""

import unittest

from backend.sql_guard import check_sql

TABLES = {"sales", "products"}


class TestSqlGuard(unittest.TestCase):
    def kind(self, sql, dialect="sqlite", tables=TABLES):
        return check_sql(sql, dialect, tables).problem

    def test_reading_is_allowed(self):
        for sql in (
            "SELECT region, SUM(revenue) FROM sales GROUP BY region",
            "SELECT * FROM sales -- all of it",
            "WITH m AS (SELECT region FROM sales) SELECT region FROM m",
            "SELECT region FROM sales UNION SELECT category FROM products",
            "SELECT product_id FROM products EXCEPT SELECT product_id FROM sales",
            "SELECT product_id FROM products INTERSECT SELECT product_id FROM sales",
            "(SELECT 1)",
            "SELECT strftime('%Y-%m', date) AS month, COUNT(*) FROM sales GROUP BY month;",
            "SELECT REPLACE(region, 'a', 'b') FROM sales",
        ):
            self.assertIsNone(self.kind(sql), sql)

    def test_words_in_data_and_names_are_not_commands(self):
        self.assertIsNone(self.kind("SELECT COUNT(*) FROM sales WHERE category = 'Drop Shipping'"))
        self.assertIsNone(self.kind('SELECT MAX(date) AS "last update" FROM sales'))
        self.assertIsNone(self.kind("SELECT `date` AS `last update` FROM sales", "mysql"))

    def test_changing_data_is_a_security_problem(self):
        for sql in (
            "DELETE FROM sales",
            "DROP TABLE sales",
            "UPDATE sales SET revenue = 0",
            "INSERT INTO products VALUES (5, 'x', 0, 'y')",
            "CREATE TABLE x (id INT)",
            "ALTER TABLE sales ADD COLUMN x INT",
            "TRUNCATE TABLE sales",
            "GRANT ALL ON sales TO public",
            "SELECT 1; DROP TABLE sales",
            "PRAGMA writable_schema = 1",
            "ATTACH DATABASE 'x.db' AS x",
        ):
            self.assertEqual(self.kind(sql), "security", sql)
        self.assertEqual(self.kind("WITH d AS (DELETE FROM sales RETURNING *) SELECT * FROM d", "postgres"), "security")
        self.assertEqual(self.kind("SELECT * INTO copied FROM sales", "postgres"), "security")
        self.assertEqual(self.kind("SELECT * FROM sales FOR UPDATE", "postgres"), "security")
        self.assertIsNotNone(self.kind("SELECT * FROM sales INTO OUTFILE '/tmp/x'", "mysql"))

    def test_functions_that_do_more_than_read_are_refused(self):
        for sql, dialect in (
            ("SELECT pg_sleep(3)", "postgres"),
            ("SELECT PG_READ_FILE('/etc/passwd')", "postgres"),
            ("SELECT pg_catalog.pg_read_file('/etc/passwd')", "postgres"),
            ("SELECT nextval('tickets')", "postgres"),
            ("SELECT setval('tickets', 1)", "postgres"),
            ("SELECT lo_import('/etc/passwd')", "postgres"),
            ("SELECT * FROM dblink('host=x', 'SELECT 1') AS t(a int)", "postgres"),
            ("SELECT query_to_xml('SELECT 1', true, true, '')", "postgres"),
            ("SELECT LOAD_FILE('/etc/passwd')", "mysql"),
            ("SELECT SLEEP(5)", "mysql"),
            ("SELECT BENCHMARK(1000000000, MD5('x'))", "mysql"),
            ("SELECT GET_LOCK('x', 10)", "mysql"),
            ("SELECT load_extension('x')", "sqlite"),
            ("SELECT * FROM OPENROWSET('SQLNCLI', 'x', 'SELECT 1')", "mssql"),
        ):
            result = check_sql(sql, dialect, None)
            self.assertIn(result.problem, ("function", "security"), sql)
            self.assertNotIn("Unable", result.message)

    def test_disguised_functions_are_found(self):
        for sql, dialect in (
            ('SELECT "pg_sleep"(2)', "postgres"),
            ('SELECT pg_catalog."pg_read_file"(\'/etc/passwd\')', "postgres"),
            ("SELECT `SLEEP`(5)", "mysql"),
            ("SELECT 1 /*!50000 , SLEEP(5) */", "mysql"),  # MySQL runs what stands in such a comment
            ("SELECT region FROM sales /*! INTO OUTFILE '/tmp/x' */", "mysql"),
            ("SELECT 1 /*M!100100 , SLEEP(5) */", "mysql"),
            ("SELECT @@datadir", "mysql"),
            ("SELECT txid_current(), inet_server_addr()", "postgres"),
            ("SELECT LAST_INSERT_ID(5)", "mysql"),
        ):
            self.assertIsNotNone(check_sql(sql, dialect, None).problem, sql)

    def test_ordinary_comments_and_signs_are_fine(self):
        for sql in ("SELECT region FROM sales; -- all regions", "/* a plan! */ SELECT region FROM sales", "SELECT region FROM sales WHERE region <> '/*! x */'", "SELECT region FROM sales WHERE region <> '@@x'"):
            self.assertIsNone(self.kind(sql, "mysql"), sql)

    def test_unknown_tables_are_named(self):
        result = check_sql("SELECT name FROM customers", "sqlite", TABLES)
        self.assertEqual(result.problem, "schema")
        self.assertIn("customers", result.message)
        self.assertIn("products, sales", result.message)
        self.assertIsNone(check_sql("SELECT name FROM Sales", "sqlite", TABLES).problem)  # names are compared without case

    def test_text_that_cannot_be_read_is_refused(self):
        for sql in ("SELECT revenue FROM", "SELECT (1", "hello there"):
            self.assertIn(self.kind(sql), ("syntax", "security"), sql)
        self.assertNotIn("Token", check_sql("SELECT revenue FROM", "sqlite", TABLES).message)  # words of the library, not of people
        self.assertEqual(self.kind(""), "syntax")
        self.assertEqual(self.kind("   "), "syntax")

    def test_every_offered_database_has_a_dialect(self):
        for name in ("postgresql", "mysql", "sqlite", "snowflake", "bigquery", "mssql"):
            self.assertIsNone(self.kind("SELECT region FROM sales", name), name)

    def test_tables_are_reported_without_temporary_names(self):
        self.assertEqual(check_sql("WITH m AS (SELECT * FROM sales) SELECT * FROM m JOIN products p ON 1 = 1", "sqlite", None).tables, {"sales", "products"})


if __name__ == "__main__":
    unittest.main()
