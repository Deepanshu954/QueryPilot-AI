"""What the AI is told about the connected databases, and how the right tables are found among many."""

import unittest

from backend.adapters.databases.connector import Connector
from backend.adapters.databases.demo import DemoShop
from backend.adapters.search.fallback import WithReserve
from backend.adapters.search.meaning import MeaningSearch
from backend.adapters.search.words import WordSearch
from backend.core.briefing import Briefing
from backend.core.ports import TableSearch
from backend.tests.helpers import NEW_SHOP, OFFICE, OLD_SHOP, connect


class NotNeeded(TableSearch):
    def closest(self, source, question, count):
        raise AssertionError("searched")


class TestBriefing(unittest.TestCase):
    def told(self, sources, question="how much?", search=NotNeeded()):
        return Briefing(search).describe(sources, question)

    def test_two_tables_with_one_name_keep_their_own_columns(self):
        old, new = connect("Old shop", OLD_SHOP), connect("New shop", NEW_SHOP)
        first, second = self.told([old, new]).split('Database "New shop"')
        self.assertIn("- amount (REAL)", first)
        self.assertNotIn("- buyer", first)
        self.assertIn("- buyer (TEXT)", second)

    def test_only_connected_databases_are_mentioned(self):
        told = self.told([connect("Office", OFFICE)])
        self.assertIn('Database "Office" (SQLite)', told)
        self.assertNotIn("sales", told)
        self.assertNotIn("Revenue", told)  # the glossary belongs to the demo shop

    def test_the_demo_shop_has_real_descriptions(self):
        told = self.told([DemoShop(Connector()).open()])
        self.assertIn("Asia-Pacific", told)
        self.assertIn("- Revenue: money from sales, SUM(revenue)", told)

    def test_a_part_of_many_tables_is_called_a_part(self):
        told = self.told([large()], "unpaid invoices", WordSearch())
        self.assertIn("the 12 best matches of 62 tables", told)
        self.assertEqual(told.count("Table: "), 12)


def large():
    filler = "".join(f"CREATE TABLE archive_{i}(id INTEGER, code TEXT);" for i in range(60))
    return connect("Large", filler + "CREATE TABLE employees(id INTEGER, full_name TEXT, salary REAL); CREATE TABLE invoices(id INTEGER, customer TEXT, amount_due REAL);")


class TestSearch(unittest.TestCase):
    def test_meaning_finds_other_words_for_the_same_thing(self):
        source, search = large(), MeaningSearch()
        found = search.closest(source, "What is the average salary of our staff?", 12)
        self.assertIn("employees", [t.name for t in found])
        search.forget(source)
        search.forget(source)  # a second time does no harm

    def test_words_find_the_same_word_in_another_form(self):
        found = WordSearch().closest(large(), "unpaid invoices per customer", 3)
        self.assertEqual(found[0].name, "invoices")

    def test_a_search_that_is_broken_is_replaced(self):
        class Broken(TableSearch):
            forgotten = 0

            def closest(self, source, question, count):
                raise RuntimeError("broken")

            def forget(self, source):
                self.forgotten += 1

        broken = Broken()
        search = WithReserve(broken, WordSearch())
        self.assertEqual(search.closest(large(), "invoices", 3)[0].name, "invoices")
        search.forget(large())
        self.assertEqual(broken.forgotten, 1)


if __name__ == "__main__":
    unittest.main()
