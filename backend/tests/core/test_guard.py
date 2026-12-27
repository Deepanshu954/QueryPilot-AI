"""What may run, and what may not. No database is involved here."""

import unittest
from typing import Optional

from backend.core.data import SqlLanguage
from backend.core.problems import Refused
from backend.core.sql.guard import Rule, SqlGuard

TABLES = {"sales", "products"}
SQLITE, POSTGRES, MYSQL, SQL_SERVER = (SqlLanguage(name, name, "") for name in ("sqlite", "postgres", "mysql", "tsql"))


class GuardTest(unittest.TestCase):
    def refusal(self, sql, language=SQLITE, tables=TABLES, guard=SqlGuard()) -> Optional[Refused]:
        try:
            guard.check(sql, language, tables)
        except Refused as refused:
            return refused
        return None

    def assertAllowed(self, sql, language=SQLITE, tables=TABLES):
        self.assertIsNone(self.refusal(sql, language, tables), sql)

    def assertRefused(self, kind, sql, language=SQLITE, tables=None):
        refused = self.refusal(sql, language, tables)
        self.assertIsNotNone(refused, sql)
        self.assertEqual(refused.kind, kind, sql)
        return str(refused)


class TestReading(GuardTest):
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
            self.assertAllowed(sql)

    def test_words_in_data_and_names_are_not_commands(self):
        self.assertAllowed("SELECT COUNT(*) FROM sales WHERE category = 'Drop Shipping'")
        self.assertAllowed('SELECT MAX(date) AS "last update" FROM sales')
        self.assertAllowed("SELECT `date` AS `last update` FROM sales", MYSQL)

    def test_ordinary_comments_and_signs_are_fine(self):
        for sql in ("SELECT region FROM sales; -- all regions", "/* a plan! */ SELECT region FROM sales", "SELECT region FROM sales WHERE region <> '/*! x */'", "SELECT region FROM sales WHERE region <> '@@x'"):
            self.assertAllowed(sql, MYSQL)

    def test_the_tables_are_reported_without_temporary_names(self):
        statement = SqlGuard().check("WITH m AS (SELECT * FROM sales) SELECT * FROM m JOIN products p ON 1 = 1", SQLITE)
        self.assertEqual(statement.tables, {"sales", "products"})


class TestChanging(GuardTest):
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
            self.assertRefused("security", sql)
        self.assertRefused("security", "WITH d AS (DELETE FROM sales RETURNING *) SELECT * FROM d", POSTGRES)
        self.assertRefused("security", "SELECT * INTO copied FROM sales", POSTGRES)
        self.assertRefused("security", "SELECT * FROM sales FOR UPDATE", POSTGRES)
        self.assertIsNotNone(self.refusal("SELECT * FROM sales INTO OUTFILE '/tmp/x'", MYSQL))

    def test_the_message_names_the_command(self):
        self.assertEqual(self.assertRefused("security", "DELETE FROM sales"), "Only reading is allowed. This statement is DELETE.")
        self.assertEqual(self.assertRefused("security", "SELECT 1; SELECT 2"), "Only one statement is allowed.")


class TestNonsense(GuardTest):
    def test_what_is_no_statement_at_all_is_called_so(self):
        for text in ("nonsense", "give me everything", "42", "revenue AS total"):
            self.assertRegex(self.assertRefused("sql", text, SQLITE), "not a query|cannot be read")


class TestFunctions(GuardTest):
    def test_functions_that_do_more_than_read_are_refused(self):
        for sql, language in (
            ("SELECT pg_sleep(3)", POSTGRES),
            ("SELECT PG_READ_FILE('/etc/passwd')", POSTGRES),
            ("SELECT pg_catalog.pg_read_file('/etc/passwd')", POSTGRES),
            ("SELECT nextval('tickets')", POSTGRES),
            ("SELECT setval('tickets', 1)", POSTGRES),
            ("SELECT lo_import('/etc/passwd')", POSTGRES),
            ("SELECT * FROM dblink('host=x', 'SELECT 1') AS t(a int)", POSTGRES),
            ("SELECT query_to_xml('SELECT 1', true, true, '')", POSTGRES),
            ("SELECT LOAD_FILE('/etc/passwd')", MYSQL),
            ("SELECT SLEEP(5)", MYSQL),
            ("SELECT BENCHMARK(1000000000, MD5('x'))", MYSQL),
            ("SELECT GET_LOCK('x', 10)", MYSQL),
            ("SELECT load_extension('x')", SQLITE),
            ("SELECT * FROM pragma_table_info('sales')", SQLITE),
            ("SELECT * FROM OPENROWSET('SQLNCLI', 'x', 'SELECT 1')", SQL_SERVER),
        ):
            self.assertNotIn("Unable", self.assertRefused("sql", sql, language))

    def test_disguised_functions_are_found(self):
        for sql, language in (
            ('SELECT "pg_sleep"(2)', POSTGRES),
            ('SELECT pg_catalog."pg_read_file"(\'/etc/passwd\')', POSTGRES),
            ("SELECT `SLEEP`(5)", MYSQL),
            ("SELECT 1 /*!50000 , SLEEP(5) */", MYSQL),  # MySQL runs what stands in such a comment
            ("SELECT region FROM sales /*! INTO OUTFILE '/tmp/x' */", MYSQL),
            ("SELECT 1 /*M!100100 , SLEEP(5) */", MYSQL),
            ("SELECT @@datadir", MYSQL),
            ("SELECT txid_current(), inet_server_addr()", POSTGRES),
            ("SELECT LAST_INSERT_ID(5)", MYSQL),
        ):
            self.assertIsNotNone(self.refusal(sql, language, None), sql)


class TestTablesAndGrammar(GuardTest):
    def test_unknown_tables_are_named(self):
        message = self.assertRefused("sql", "SELECT name FROM customers", tables=TABLES)
        self.assertEqual(message, "There is no table called customers. Available tables: products, sales.")
        self.assertAllowed("SELECT name FROM Sales")  # names are compared without case

    def test_text_that_cannot_be_read_is_refused(self):
        for sql in ("SELECT revenue FROM", "SELECT (1", "hello there"):
            self.assertIsNotNone(self.refusal(sql), sql)
        self.assertNotIn("Token", self.assertRefused("sql", "SELECT revenue FROM"))  # words of the library, not of people
        self.assertEqual(self.assertRefused("sql", "   "), "There is no SQL.")

    def test_every_grammar_is_known(self):
        for grammar in ("postgres", "mysql", "sqlite", "snowflake", "bigquery", "tsql"):
            self.assertAllowed("SELECT region FROM sales", SqlLanguage(grammar, grammar, ""))


class TestOwnRules(GuardTest):
    def test_a_new_rule_is_a_new_class(self):
        class NoSalaries(Rule):
            def objection(self, statement):
                return Refused("Salaries are private.", "security") if "salaries" in statement.tables else None

        guard = SqlGuard([*SqlGuard.STANDARD, NoSalaries()])
        self.assertEqual(str(self.refusal("SELECT * FROM salaries", tables=None, guard=guard)), "Salaries are private.")
        self.assertEqual(self.refusal("DELETE FROM sales", guard=guard).kind, "security")
        self.assertIsNone(self.refusal("SELECT * FROM sales", guard=guard))


if __name__ == "__main__":
    unittest.main()
