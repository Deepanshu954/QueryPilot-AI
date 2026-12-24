"""The databases of one visitor."""

import os
import unittest

from backend.adapters.databases.connector import Connector
from backend.adapters.databases.pool import SourcePool
from backend.core.data import SavedDatabase
from backend.core.problems import DatabaseProblem, NotFound
from backend.services.workspace import Workspace
from backend.settings import Settings
from backend.tests.helpers import NEW_SHOP, OFFICE, sqlite_address


class TestWorkspace(unittest.TestCase):
    def setUp(self):
        self.pool = SourcePool(Connector(), Settings(database_url=sqlite_address(NEW_SHOP)))
        self.addCleanup(self.pool.close)

    def workspace(self, trusted=True, saved=(), without_first=False):
        return Workspace(self.pool, trusted, list(saved), without_first)

    def names(self, workspace):
        return [s.name for s in workspace.sources()]

    def test_a_trusted_visitor_starts_with_the_database_from_the_settings(self):
        self.assertEqual(self.names(self.workspace()), ["My SQLite database"])

    def test_a_guest_only_gets_the_demo_shop(self):
        guest = self.workspace(trusted=False, saved=[SavedDatabase("Office", "SQLite", sqlite_address(OFFICE))])
        self.assertEqual((self.names(guest), guest.notice), (["Demo shop"], None))

    def test_connecting_and_removing(self):
        mine = self.workspace()
        source = mine.connect("Office", "SQLite", sqlite_address(OFFICE))
        self.assertEqual((source.name, self.names(mine), mine.is_own("Office"), mine.is_own("My SQLite database")), ("Office", ["My SQLite database", "Office"], True, False))
        mine.remove("My SQLite database")
        self.assertEqual((self.names(mine), mine.without_first), (["Office"], True))
        mine.remove("Office")
        self.assertEqual((self.names(mine), mine.without_first), (["My SQLite database"], False))  # never empty-handed
        with self.assertRaises(NotFound):
            mine.remove("Office")

    def test_two_databases_cannot_share_a_name(self):
        mine = self.workspace()
        mine.connect("Office", "", sqlite_address(OFFICE))
        with self.assertRaisesRegex(DatabaseProblem, "already a database called “office”"):
            mine.connect("office", "", sqlite_address(NEW_SHOP))
        self.assertEqual(len(mine.saved), 1)

    def test_one_that_does_not_answer_does_not_block_the_others(self):
        address = sqlite_address(OFFICE)
        os.remove(address.removeprefix("sqlite:///"))
        mine = self.workspace(saved=[SavedDatabase("Office", "SQLite", address)])
        self.assertEqual(self.names(mine), ["My SQLite database", "Office"])
        self.assertIn("no SQLite file", mine.find("Office").problem)
        self.assertEqual([s.name for s in mine.working()], ["My SQLite database"])

    def test_when_none_answers_it_says_so(self):
        address = sqlite_address(OFFICE)
        os.remove(address.removeprefix("sqlite:///"))
        with self.assertRaisesRegex(DatabaseProblem, "None of your databases"):
            self.workspace(saved=[SavedDatabase("Office", "SQLite", address)], without_first=True).working()

    def test_looking_into_a_table(self):
        mine = self.workspace()
        mine.connect("Many", "", sqlite_address("CREATE TABLE \"odd name\"(n INTEGER); INSERT INTO \"odd name\" WITH RECURSIVE c(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM c WHERE i < 250) SELECT i FROM c;"))
        look = mine.look_into("Many", "odd name")
        self.assertEqual((look.count, len(look.result.rows), look.result.more, look.columns[0].name), (250, 100, True, "n"))
        for database, table in (("Nowhere", "x"), ("Many", "x; DROP TABLE y")):
            with self.assertRaises(NotFound):
                mine.look_into(database, table)


if __name__ == "__main__":
    unittest.main()
