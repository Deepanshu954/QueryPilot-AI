"""The connected databases: opening them, reading their structure, and choosing one for a query."""

import os
import re
import uuid
from dataclasses import dataclass, field
from typing import Iterable, Optional

from sqlalchemy import inspect
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from .database import DatabaseProblem, configured_address, hide_passwords, open_engine

KINDS = {"postgresql": "PostgreSQL", "mysql": "MySQL", "sqlite": "SQLite", "mssql": "SQL Server", "snowflake": "Snowflake", "bigquery": "BigQuery"}


class NoSuchTable(Exception):
    """No connected database has the tables of a query. The message helps the AI to write a better one."""


@dataclass
class Column:
    name: str
    type: str
    about: str = ""


@dataclass
class Table:
    name: str
    columns: list[Column]
    about: str = ""


@dataclass
class DataSource:
    """One connected database. It owns the description of its tables, so nothing outlives it."""

    name: str
    kind: str
    engine: Optional[Engine]
    tables: dict[str, Table]
    address: str = ""
    glossary: dict[str, str] = field(default_factory=dict)
    problem: Optional[str] = None  # why it does not answer at the moment
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    @property
    def dialect(self) -> str:
        return self.engine.dialect.name if self.engine else "sqlite"

    def close(self) -> None:
        if self.engine:
            self.engine.dispose()


def _read_tables(engine: Engine) -> dict[str, Table]:
    """Names and types only. No row is read."""
    inspector = inspect(engine)
    names = [*inspector.get_table_names(), *inspector.get_view_names()]
    return {name: Table(name, [Column(c["name"], str(c["type"]), c.get("comment") or "") for c in inspector.get_columns(name)]) for name in names}


def connect_source(name: str, kind: str, address: str) -> DataSource:
    """Opens a database and reads its structure. Raises DatabaseProblem with a message for the user."""
    engine = open_engine(address)
    try:
        tables = _read_tables(engine)
    except (SQLAlchemyError, NotImplementedError) as error:
        engine.dispose()
        raise DatabaseProblem(f"The tables cannot be read: {hide_passwords(str(error)).splitlines()[0]}") from error
    if not tables:
        engine.dispose()
        raise DatabaseProblem("The database answers, but it has no tables that this account can see.")
    return DataSource(name, kind or KINDS.get(engine.dialect.name, engine.dialect.name), engine, tables, str(address))


# ============================================================
# Which database gets the query?
# ============================================================


def pick_source(sources: list[DataSource], tables: set[str], named: Optional[str]) -> DataSource:
    """The database the AI named, if it has the tables. Otherwise the newest one that has all of them."""
    if not sources:
        raise NoSuchTable("No database is connected.")

    def has_all(source: DataSource) -> bool:
        return tables <= {t.lower() for t in source.tables}

    wanted = re.sub(r"[^\w]+", " ", named or "").strip().lower()
    for source in sources:
        if wanted and re.sub(r"[^\w]+", " ", source.name).strip().lower() == wanted and has_all(source):
            return source
    for source in reversed(sources):
        if has_all(source):
            return source

    def owners(table: str) -> str:
        found = [s.name for s in sources if table in {t.lower() for t in s.tables}]
        return f"{table} is in {' and '.join(found)}" if found else f"{table} does not exist"

    available = "; ".join(f"{s.name}: {', '.join(_few(s.tables))}" for s in sources)
    raise NoSuchTable(f"No single database has all of these tables: {', '.join(owners(t) for t in sorted(tables))}. A query can use one database only. Available tables: {available}.")


def _few(names: Iterable[str], most: int = 40) -> list[str]:
    names = sorted(names)
    return names if len(names) <= most else [*names[:most], f"and {len(names) - most} more"]


# ============================================================
# The database everybody starts with
# ============================================================

DEMO_NAME = "Demo Sales Warehouse"

_DEMO_ABOUT = {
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


def _ensure_demo_sqlite_db() -> str:
    """Creates a fast deterministic demo SQLite warehouse for serverless / zero-config runs."""
    import datetime as dt
    import random
    import sqlite3
    import tempfile

    db_path = os.path.join(tempfile.gettempdir(), "querypilot_demo.db")
    if os.path.exists(db_path) and os.path.getsize(db_path) > 0:
        try:
            with sqlite3.connect(db_path) as conn:
                tables = {
                    r[0]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                if {"products", "sales"}.issubset(tables):
                    return db_path
        except Exception:
            pass

    products = [
        (1, "Enterprise Analytics Suite", 5000.0, "Software"),
        (2, "Cloud Storage 1TB", 120.0, "Infrastructure"),
        (3, "Cybersecurity Audit", 15000.0, "Services"),
        (4, "AI Copilot License", 300.0, "Software"),
    ]
    regions = ["North America", "Europe", "Asia-Pacific", "Latin America"]
    region_weights = [0.4, 0.3, 0.2, 0.1]

    rng = random.Random(42)
    start_date = dt.date(2024, 1, 1)
    end_date = dt.date(2026, 6, 1)

    sales_rows = []
    tx_id = 1
    current = start_date
    # Sample every 3 days (~295 dates, ~1,180 rows) for <20ms startup while preserving seasonality & trend
    while current <= end_date:
        q4_boost = 1.45 if current.month in (10, 11, 12) else 1.0
        trend_boost = 1.0 + ((current - start_date).days / 730.0) * 0.5
        tx_per_day = max(3, int(round(3 * q4_boost * trend_boost)))
        for _ in range(tx_per_day):
            pid, _pname, price, category = rng.choice(products)
            region = rng.choices(regions, weights=region_weights, k=1)[0]
            qty = rng.randint(1, 9)
            if region == "Asia-Pacific" and pid == 4 and current.year == 2026 and current.month <= 3:
                qty *= 3
            sales_rows.append(
                (tx_id, current.isoformat(), pid, region, qty, round(qty * price, 2), category)
            )
            tx_id += 1
        current += dt.timedelta(days=3)

    with sqlite3.connect(db_path) as conn:
        conn.execute("DROP TABLE IF EXISTS sales")
        conn.execute("DROP TABLE IF EXISTS products")
        conn.execute(
            "CREATE TABLE products (product_id INTEGER PRIMARY KEY, name TEXT, price REAL, category TEXT)"
        )
        conn.execute(
            "CREATE TABLE sales (id INTEGER PRIMARY KEY, date TEXT, product_id INTEGER, region TEXT, quantity INTEGER, revenue REAL, category TEXT)"
        )
        conn.executemany("INSERT INTO products VALUES (?, ?, ?, ?)", products)
        conn.executemany("INSERT INTO sales VALUES (?, ?, ?, ?, ?, ?, ?)", sales_rows)
        conn.commit()
    return db_path


def demo_source() -> DataSource:
    """The built-in shop, for a first try without a database of your own."""
    source = connect_source(DEMO_NAME, "SQLite", f"sqlite:///{_ensure_demo_sqlite_db()}")
    for table in source.tables.values():
        table.about = _DEMO_ABOUT.get(table.name, "")
        for column in table.columns:
            column.about = _DEMO_ABOUT.get(f"{table.name}.{column.name}", "")
    source.glossary = {"Demand": "the number of items sold, SUM(quantity)", "Revenue": "money from sales, SUM(revenue)"}
    return source


def first_source() -> tuple[DataSource, Optional[str]]:
    """The database from the settings. If there is none, or it does not answer, the demo shop and the reason."""
    try:
        address = configured_address()
        if address is None:
            return demo_source(), None
        kind = KINDS.get(address.get_backend_name(), address.get_backend_name())
        return connect_source(f"Primary {kind}", kind, address.render_as_string(hide_password=False)), None
    except DatabaseProblem as problem:
        return demo_source(), f"The database from the settings is not connected. {problem}"
