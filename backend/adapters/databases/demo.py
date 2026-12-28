"""The built-in shop, for a first try without a database of your own."""

import contextlib
import datetime
import os
import random
import sqlite3
import tempfile

from ...core.data import DataSource
from .connector import Connector

PRODUCTS = [
    (1, "Enterprise Analytics Suite", 5000.0, "Software"),
    (2, "Cloud Storage 1TB", 120.0, "Infrastructure"),
    (3, "Cybersecurity Audit", 15000.0, "Services"),
    (4, "AI Copilot License", 300.0, "Software"),
]
REGIONS = {"North America": 0.4, "Europe": 0.3, "Asia-Pacific": 0.2, "Latin America": 0.1}
FIRST_DAY, LAST_DAY = datetime.date(2024, 1, 1), datetime.date(2026, 6, 1)

ABOUT = {
    "sales": "One row per completed sale, January 2024 to June 2026.",
    "products": "The four products that are sold.",
    "sales.id": "one per sale",
    "sales.date": "day of the sale, as text: YYYY-MM-DD",
    "sales.product_id": "points to products.product_id",
    "sales.region": "North America, Europe, Asia-Pacific or Latin America",
    "sales.quantity": "number of items sold",
    "sales.revenue": "quantity times price, in dollars",
    "sales.category": "Software, Infrastructure or Services",
    "products.product_id": "one per product",
    "products.name": "for example AI Copilot License",
    "products.price": "price of one item, in dollars",
    "products.category": "Software, Infrastructure or Services",
}
GLOSSARY = {
    "Demand": "the number of items sold, SUM(quantity)",
    "Revenue": "money from sales, SUM(revenue)",
    "Average sale": "the money one sale brings, AVG(revenue)",
}


class DemoShop:
    NAME = "Demo shop"

    def __init__(self, connector: Connector):
        self._connector = connector

    def open(self) -> DataSource:
        source = self._connector.connect(self.NAME, "SQLite", f"sqlite:///{self._file()}")
        for table in source.tables.values():
            table.about = ABOUT.get(table.name, "")
            for column in table.columns:
                column.about = ABOUT.get(f"{table.name}.{column.name}", "")
        source.glossary = dict(GLOSSARY)
        return source

    def _file(self) -> str:
        """A small SQLite file in the temporary folder, made when it is missing."""
        path = os.path.join(tempfile.gettempdir(), "querypilot_demo.db")
        if not self._is_complete(path):
            # Written under another name first, so that nobody ever opens a half-filled file.
            handle, unfinished = tempfile.mkstemp(suffix=".db", dir=tempfile.gettempdir())
            os.close(handle)
            self._fill(unfinished)
            os.replace(unfinished, path)
        return path

    @staticmethod
    def _is_complete(path: str) -> bool:
        if not os.path.exists(path):
            return False
        with contextlib.closing(sqlite3.connect(path)) as connection, contextlib.suppress(sqlite3.Error):
            return connection.execute("SELECT COUNT(*) FROM sales, (SELECT COUNT(*) FROM products)").fetchone()[0] > 0
        return False

    @classmethod
    def _fill(cls, path: str) -> None:
        with contextlib.closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("CREATE TABLE products (product_id INTEGER PRIMARY KEY, name TEXT, price REAL, category TEXT)")
            connection.execute("CREATE TABLE sales (id INTEGER PRIMARY KEY, date TEXT, product_id INTEGER, region TEXT, quantity INTEGER, revenue REAL, category TEXT)")
            connection.executemany("INSERT INTO products VALUES (?, ?, ?, ?)", PRODUCTS)
            connection.executemany("INSERT INTO sales VALUES (?, ?, ?, ?, ?, ?, ?)", cls._sales())

    @staticmethod
    def _sales() -> list[tuple]:
        """Every third day a few sales: more towards the end of a year, slowly growing, and the same for everybody."""
        chance = random.Random(42)
        rows: list[tuple] = []
        day = FIRST_DAY
        while day <= LAST_DAY:
            autumn = 1.45 if day.month in (10, 11, 12) else 1.0
            growth = 1.0 + ((day - FIRST_DAY).days / 730.0) * 0.5
            for _ in range(max(3, int(round(3 * autumn * growth)))):
                product, _name, price, category = chance.choice(PRODUCTS)
                region = chance.choices(list(REGIONS), weights=list(REGIONS.values()), k=1)[0]
                quantity = chance.randint(1, 9)
                if region == "Asia-Pacific" and product == 4 and day.year == 2026 and day.month <= 3:
                    quantity *= 3  # something to discover
                rows.append((len(rows) + 1, day.isoformat(), product, region, quantity, round(quantity * price, 2), category))
            day += datetime.timedelta(days=3)
        return rows
