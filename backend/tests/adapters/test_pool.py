"""Databases that stay open between questions, and the one everybody starts with."""

import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from backend.adapters.databases.connector import Connector
from backend.adapters.databases.demo import DemoShop
from backend.adapters.databases.pool import SourcePool
from backend.core.data import SavedDatabase
from backend.settings import Settings
from backend.tests.helpers import OFFICE, sqlite_address


def saved(name="Office", script=OFFICE):
    return SavedDatabase(name, "SQLite", sqlite_address(script))


class TestDemoShop(unittest.TestCase):
    def test_it_is_the_same_every_time(self):
        demo = DemoShop(Connector()).open()
        self.addCleanup(demo.close)
        self.assertEqual(demo.name, "Demo shop")
        self.assertEqual(demo.run("SELECT COUNT(*) AS n, SUM(revenue) AS r FROM sales").rows.to_dict("records"), [{"n": 1244, "r": 32632140.0}])

    def test_every_table_and_column_is_described(self):
        demo = DemoShop(Connector()).open()
        self.addCleanup(demo.close)
        self.assertTrue(all(t.about and all(c.about for c in t.columns) for t in demo.tables.values()))

    def test_the_hills_on_the_start_page_are_its_real_revenue(self):
        hills = json.loads((Path(__file__).resolve().parents[3] / "frontend/src/features/start/hills.json").read_text())
        demo = DemoShop(Connector()).open()
        self.addCleanup(demo.close)
        rows = demo.run("SELECT region, strftime('%Y-%m', date) AS month, SUM(revenue) AS revenue FROM sales WHERE date < '2026-06' GROUP BY region, month").rows
        for region, values in hills["regions"].items():
            real = rows[rows["region"] == region].set_index("month")["revenue"]
            self.assertEqual(values, [int(real.get(month, 0)) for month in hills["months"]], region)

    def test_many_first_visitors_at_once_all_get_a_complete_shop(self):
        def count(_):
            demo = DemoShop(Connector()).open()
            try:
                return int(demo.run("SELECT COUNT(*) AS n FROM sales").rows["n"][0])
            finally:
                demo.close()

        for _ in range(3):
            with tempfile.TemporaryDirectory() as folder, patch("tempfile.gettempdir", return_value=folder), ThreadPoolExecutor(12) as pool:
                self.assertEqual(list(pool.map(count, range(24))), [1244] * 24)


class TestPool(unittest.TestCase):
    def pool(self, on_change=lambda source: None, **settings):
        pool = SourcePool(Connector(), Settings(**settings), on_change)
        self.addCleanup(pool.close)
        return pool

    def test_a_database_is_opened_once(self):
        pool, office = self.pool(), saved()
        self.assertIs(pool.open(office), pool.open(office))

    def test_a_new_table_is_noticed(self):
        changed = []
        pool, office = self.pool(changed.append), saved()
        source = pool.open(office)
        with sqlite3.connect(office.address.removeprefix("sqlite:///")) as file:
            file.execute("CREATE TABLE rooms(id INTEGER)")
        file.close()
        self.assertNotIn("rooms", pool.open(office).tables)
        with patch.object(SourcePool, "LOOK_AGAIN", -1):
            pool._place(office).until = 0
            self.assertIs(pool.open(office), source)
        self.assertIn("rooms", source.tables)
        self.assertEqual(changed, [source])

    def test_one_that_does_not_answer_says_so_and_is_tried_again_later(self):
        pool, office = self.pool(), SavedDatabase("Office", "SQLite", "sqlite:////nowhere/office.db")
        source = pool.open(office)
        self.assertFalse(source.answers)
        self.assertIn("no SQLite file", source.problem)
        self.assertIs(pool.open(office), source)
        pool._place(office).until = 0
        self.assertIsNot(pool.open(office), source)

    def test_only_so_many_stay_open(self):
        with patch.object(SourcePool, "MOST", 3):
            pool = self.pool()
            first = pool.open(saved("0"))
            with patch.object(first, "close") as close:
                for i in range(1, 5):
                    pool.open(saved(str(i)))
            close.assert_called_once()
        self.assertLessEqual(len(pool._places), 3)


class TestTheFirstDatabase(TestPool):
    def test_without_settings_it_is_the_demo_shop(self):
        source, problem = self.pool().first()
        self.assertEqual((source.name, problem), ("Demo shop", None))

    def test_settings_that_work_are_used(self):
        source, problem = self.pool(database_url=sqlite_address(OFFICE)).first()
        self.assertEqual((source.name, list(source.tables), problem), ("My SQLite database", ["staff"], None))

    def test_settings_that_do_not_work_lead_to_the_demo_and_a_message(self):
        for settings in ({"database_url": "postgresql://nobody:Secret99@127.0.0.1:9/none"}, {"database_parts": {"kind": "mysql", "host": "127.0.0.1", "port": "9", "user": "nobody", "password": "Secret99", "database": "none"}}):
            source, problem = self.pool(**settings).first()
            self.assertEqual(source.name, "Demo shop")
            self.assertIn("does not answer", problem)
            self.assertNotIn("Secret99", problem)


class TestSettings(unittest.TestCase):
    def test_they_come_from_the_environment(self):
        settings = Settings.read({"GOOGLE_API_KEY": " key ", "LLM_PROVIDER": "Groq", "ALLOWED_ORIGINS": "https://a.example/, *", "QUESTIONS_PER_HOUR": "5", "VERCEL": "1"})
        self.assertEqual((settings.gemini_key, settings.groq_only, settings.allowed_origins, settings.questions_per_hour, settings.on_vercel), ("key", True, ("https://a.example",), 5, True))
        self.assertEqual(Settings.read({}), Settings())

    def test_the_parts_of_an_address_only_count_together(self):
        self.assertEqual(Settings.read({"DB_HOST": "h", "DB_USER": "u"}).database_parts, {})
        parts = Settings.read({"DB_HOST": "h", "DB_USER": "u", "DB_NAME": "d", "DB_PASS": "p@ss ", "DB_DIALECT": "mysql"}).database_parts
        self.assertEqual(Connector().parse(Connector().address(parts["kind"], parts))[1].password, "p@ss ")


if __name__ == "__main__":
    unittest.main()
