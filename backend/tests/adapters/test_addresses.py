"""Addresses of databases, as people write them."""

import unittest

from backend.adapters.databases.connector import Connector, hide_passwords
from backend.core.problems import DatabaseProblem


class TestAddresses(unittest.TestCase):
    def setUp(self):
        self.connector = Connector()

    def url(self, address):
        return self.connector.parse(address)[1]

    def test_short_names_get_their_driver(self):
        for address, name in (("postgres://u:p@h/d", "postgresql+psycopg2"), ("postgresql://u:p@h/d", "postgresql+psycopg2"), ("mysql://u:p@h/d", "mysql+pymysql"), ("mariadb://u:p@h/d", "mysql+pymysql")):
            self.assertEqual(self.url(address).drivername, name)

    def test_a_password_may_contain_any_character(self):
        for password in ("p@ss", "a/b", "a:b", "a#b?c", "100%", "p@ss@word"):
            url = self.url(f"mysql://root:{password}@localhost:3306/shop")
            self.assertEqual((url.password, url.host, url.port, url.database), (password, "localhost", 3306, "shop"), password)

    def test_an_encoded_password_is_decoded_once(self):
        self.assertEqual(self.url("mysql://root:p%40ss@localhost/shop").password, "p@ss")

    def test_an_address_from_single_fields(self):
        fields = {"host": "localhost", "user": "root", "password": "p@ss/w:rd", "database": "shop"}
        address = self.connector.address("MySQL", fields)
        url = self.url(address)
        self.assertEqual((url.password, url.host, url.port, url.database), ("p@ss/w:rd", "localhost", 3306, "shop"))
        self.assertEqual(self.url(self.connector.address("PostgreSQL", {**fields, "port": "6000"})).port, 6000)
        self.assertEqual(self.url(self.connector.address("SQLite", {"file": "/data/shop.db"})).database, "/data/shop.db")

    def test_missing_fields_are_named(self):
        with self.assertRaisesRegex(DatabaseProblem, "host and database"):
            self.connector.address("MySQL", {"user": "root"})
        with self.assertRaisesRegex(DatabaseProblem, "port"):
            self.connector.address("MySQL", {"host": "h", "database": "d", "port": "many"})

    def test_unknown_kinds_and_nonsense_are_refused(self):
        for address in ("oracle://u:p@h/d", "just text", "file:///etc/passwd", ""):
            with self.assertRaises(DatabaseProblem):
                self.connector.parse(address)

    def test_messages_never_contain_the_password(self):
        for text in ("cannot reach postgresql://admin:Secret99@db:5432/x", "mysql+pymysql://root:Sec@ret99@h/x failed"):
            hidden = hide_passwords(text)
            self.assertNotIn("ret99", hidden)
            self.assertIn("***", hidden)

    def test_the_page_learns_what_can_be_connected(self):
        kinds = {k["kind"]: k for k in self.connector.kinds()}
        self.assertEqual(kinds["PostgreSQL"]["fields"], ["host", "port", "user", "password", "database"])
        self.assertEqual((kinds["SQLite"]["fields"], kinds["SQLite"]["needs"]), (["file"], None))
        self.assertEqual(kinds["Snowflake"]["needs"], "snowflake-sqlalchemy")


if __name__ == "__main__":
    unittest.main()
