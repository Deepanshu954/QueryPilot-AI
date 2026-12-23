"""The connected databases: opening them, reading their structure, and choosing one for a query."""

import contextlib
import datetime as dt
import os
import random
import re
import sqlite3
import tempfile
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from threading import Lock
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
    db_path = os.path.join(tempfile.gettempdir(), "querypilot_demo.db")
    if os.path.exists(db_path):
        with contextlib.closing(sqlite3.connect(db_path)) as conn, contextlib.suppress(sqlite3.Error):
            if conn.execute("SELECT COUNT(*) FROM sales, (SELECT COUNT(*) FROM products)").fetchone()[0] > 0:
                return db_path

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

    # Written under another name first, so that nobody ever opens a half-filled file.
    handle, unfinished = tempfile.mkstemp(suffix=".db", dir=tempfile.gettempdir())
    os.close(handle)
    with contextlib.closing(sqlite3.connect(unfinished)) as conn, conn:
        conn.execute("CREATE TABLE products (product_id INTEGER PRIMARY KEY, name TEXT, price REAL, category TEXT)")
        conn.execute("CREATE TABLE sales (id INTEGER PRIMARY KEY, date TEXT, product_id INTEGER, region TEXT, quantity INTEGER, revenue REAL, category TEXT)")
        conn.executemany("INSERT INTO products VALUES (?, ?, ?, ?)", products)
        conn.executemany("INSERT INTO sales VALUES (?, ?, ?, ?, ?, ?, ?)", sales_rows)
    os.replace(unfinished, db_path)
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


# ============================================================
# Open connections, shared by all requests
# ============================================================


class _Place:
    """Room for one open database. Its lock lets others go on while this one is slow to answer."""

    def __init__(self) -> None:
        self.lock = Lock()
        self.source: Optional[DataSource] = None
        self.notice: Optional[str] = None
        self.until = 0.0  # when to look again


class OpenDatabases:
    """Keeps databases open between requests, and opens them again after a restart."""

    MOST = 50
    LOOK_AGAIN = 300.0  # seconds after which tables are read again: somebody may have added one
    TRY_AGAIN = 30.0  # seconds after which a database that did not answer is tried again

    def __init__(self) -> None:
        self._places: OrderedDict[tuple, _Place] = OrderedDict()
        self._lock = Lock()

    def _place(self, key: tuple) -> _Place:
        with self._lock:
            place = self._places.setdefault(key, _Place())
            self._places.move_to_end(key)
            gone = [self._places.pop(k) for k in list(self._places)[: max(0, len(self._places) - self.MOST)]]
        for old in gone:
            self._close(old)
        return place

    @staticmethod
    def _close(place: _Place) -> None:
        from .vector_store import forget  # it imports this module

        if place.source:
            forget(place.source)
            place.source.close()

    def connect(self, name: str, kind: str, address: str) -> DataSource:
        """Opens a database now. Raises DatabaseProblem."""
        source = connect_source(name, kind, address)
        place = self._place((name, kind or source.kind, address))
        with place.lock:
            self._close(place)
            place.source, place.until = source, time.monotonic() + self.LOOK_AGAIN
        return source

    def open(self, name: str, kind: str, address: str) -> DataSource:
        """An open database, or one with a `problem` when it does not answer."""
        place = self._place((name, kind, address))
        with place.lock:
            if place.source and time.monotonic() < place.until:
                return place.source
            if place.source and place.source.engine:
                self._read_again(place)
                return place.source
            try:
                place.source, place.until = connect_source(name, kind, address), time.monotonic() + self.LOOK_AGAIN
            except DatabaseProblem as problem:
                place.source, place.until = DataSource(name, kind, None, {}, address, problem=str(problem)), time.monotonic() + self.TRY_AGAIN
            return place.source

    def _read_again(self, place: _Place) -> None:
        from .vector_store import forget

        source = place.source
        place.until = time.monotonic() + self.LOOK_AGAIN
        try:
            tables = _read_tables(source.engine)
        except SQLAlchemyError as error:
            source.problem = f"The database does not answer: {hide_passwords(str(error)).splitlines()[0]}"
            place.until = time.monotonic() + self.TRY_AGAIN
            return
        source.problem = None
        if {n: [c.name for c in t.columns] for n, t in tables.items()} != {n: [c.name for c in t.columns] for n, t in source.tables.items()}:
            source.tables = tables
            forget(source)

    def first(self) -> tuple[list[DataSource], Optional[str]]:
        """The database everybody starts with, and a notice when the one from the settings does not answer."""
        place = self._place(("first", os.environ.get("DATABASE_URL"), os.environ.get("DB_HOST"), os.environ.get("DB_NAME")))
        with place.lock:
            if place.source is None or (place.notice and time.monotonic() > place.until):
                self._close(place)
                place.source, place.notice = first_source()
                place.until = time.monotonic() + self.TRY_AGAIN
            return [place.source], place.notice

    def demo(self) -> DataSource:
        place = self._place(("demo",))
        with place.lock:
            if place.source is None:
                place.source = demo_source()
            return place.source

    def close(self) -> None:
        with self._lock:
            places, self._places = list(self._places.values()), OrderedDict()
        for place in places:
            self._close(place)
