"""Opens databases read-only and runs queries on them, with a limit on rows and on time."""

import contextlib
import os
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Any, Iterator, Optional
from urllib.parse import unquote

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.exc import DBAPIError, NoSuchModuleError, SQLAlchemyError
from sqlalchemy.pool import QueuePool

load_dotenv()

# How the kinds of databases are called in an address, and the driver each one needs.
DRIVERS = {
    "postgres": "postgresql+psycopg2",
    "postgresql": "postgresql+psycopg2",
    "mysql": "mysql+pymysql",
    "mariadb": "mysql+pymysql",
    "sqlite": "sqlite",
    "mssql": "mssql+pyodbc",
    "snowflake": "snowflake",
    "bigquery": "bigquery",
}
_PACKAGES = {"mssql": "pyodbc", "snowflake": "snowflake-sqlalchemy", "bigquery": "sqlalchemy-bigquery"}

MAX_ROWS = 1000  # shown on the page
MAX_ROWS_FOR_ANALYSIS = 50_000  # for forecasts and drivers, which stay on the server
MAX_SECONDS = 15


class DatabaseProblem(Exception):
    """A database cannot be connected. The message is meant for the user."""


class QueryFailed(Exception):
    """A query did not work. `kind` is "sql", "timeout" or "connection": only the first is worth another try."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


@dataclass
class QueryResult:
    rows: pd.DataFrame
    cut: bool  # there were more rows than were asked for


def hide_passwords(message: str) -> str:
    """Replaces the password in every database address inside a message."""
    return re.sub(r"(\w[\w+]*://[^:/@\s]+):(\S+)@", r"\1:***@", message)


def parse_address(address: str) -> URL:
    """Turns an address into its parts. A password may contain any character, encoded or not."""
    address = address.strip()
    if "://" not in address:
        raise DatabaseProblem("This is not a database address. It should look like postgresql://user:password@host:5432/name.")
    kind = re.split(r"[+:]", address, maxsplit=1)[0].lower()
    if kind not in DRIVERS:
        raise DatabaseProblem(f"“{kind}” is not a supported kind of database.")

    with_password = re.fullmatch(r"([^:/]+)://([^:/@]*):(.*)@([^@]*)", address, re.DOTALL)
    try:
        if with_password:
            _, user, password, rest = with_password.groups()
            url = make_url(f"{kind}://{rest}").set(username=unquote(user), password=unquote(password) if re.search(r"%[0-9A-Fa-f]{2}", password) else password)
        else:
            url = make_url(address)
    except (SQLAlchemyError, ValueError) as error:
        raise DatabaseProblem("This address cannot be read. Check the port and the special characters.") from error
    driver = address.split("://", 1)[0].lower()
    return url.set(drivername=driver if "+" in driver and kind not in ("postgres", "mariadb") else DRIVERS[kind])


def configured_address() -> Optional[URL]:
    """The database from the settings: DATABASE_URL, or the separate DB_* values."""
    whole = os.environ.get("DATABASE_URL", "").strip()
    if whole:
        return parse_address(whole)
    host, user, name = (os.environ.get(key, "").strip() for key in ("DB_HOST", "DB_USER", "DB_NAME"))
    if not (host and user and name):
        return None
    kind = os.environ.get("DB_DIALECT", "postgresql").strip().lower()
    default_port = 3306 if kind in ("mysql", "mariadb") else 5432
    return URL.create(DRIVERS.get(kind, DRIVERS["postgresql"]), user, os.environ.get("DB_PASS") or None, host, int(os.environ.get("DB_PORT") or default_port), name)


def _sqlite_engine(url: URL) -> Engine:
    path = url.database
    if not path or not os.path.isfile(path):
        raise DatabaseProblem(f"There is no SQLite file called “{path or ''}”.")
    # mode=ro: SQLite never creates the file and never writes to it.
    # QueuePool: for an address without a file name, SQLAlchemy would choose a pool for databases in memory,
    # which closes the connections of other threads when there are more than five.
    return create_engine("sqlite://", creator=lambda: sqlite3.connect(f"file:{os.path.abspath(path)}?mode=ro", uri=True, check_same_thread=False), poolclass=QueuePool, pool_size=5, max_overflow=15)


def open_engine(address: str | URL) -> Engine:
    """Opens a database and checks that it answers. Every connection may only read."""
    url = address if isinstance(address, URL) else parse_address(address)
    kind = url.get_backend_name()
    try:
        engine = _sqlite_engine(url) if kind == "sqlite" else create_engine(url, pool_pre_ping=True, pool_size=3, max_overflow=7, pool_recycle=1800, connect_args={"connect_timeout": 8} if kind in ("postgresql", "mysql") else {})
    except (ModuleNotFoundError, NoSuchModuleError) as error:
        raise DatabaseProblem(f"The driver for this kind of database is not installed. Run: pip install {_PACKAGES.get(kind, kind)}") from error

    @event.listens_for(engine, "connect")
    def only_read(connection: Any, _: Any) -> None:
        if kind == "sqlite":
            connection.execute("PRAGMA query_only = ON")
        elif kind == "postgresql":
            connection.set_session(readonly=True)
        elif kind == "mysql":
            with connection.cursor() as cursor:
                cursor.execute("SET SESSION TRANSACTION READ ONLY")
            connection.commit()

    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except (SQLAlchemyError, sqlite3.Error) as error:
        engine.dispose()
        raise DatabaseProblem(f"The database does not answer: {_first_line(error)}") from error
    return engine


def _first_line(error: Exception) -> str:
    """What the database itself said, without SQLAlchemy's additions."""
    original = getattr(error, "orig", None) or error
    message = original.args[1] if len(original.args) > 1 and isinstance(original.args[1], str) else str(original)
    return hide_passwords(message.strip().split("\n")[0])


def _limit_time(connection: Any, kind: str, seconds: float) -> None:
    milliseconds = int(seconds * 1000)
    if kind == "sqlite":
        end = time.monotonic() + seconds
        connection.connection.driver_connection.set_progress_handler(lambda: time.monotonic() > end, 10_000)
    elif kind == "postgresql":
        connection.execute(text(f"SET LOCAL statement_timeout = {milliseconds}"))
    elif kind == "mysql":
        try:
            connection.execute(text(f"SET SESSION max_execution_time = {milliseconds}"))
        except DBAPIError:  # MariaDB has another name for it, and counts in seconds
            connection.execute(text(f"SET SESSION max_statement_time = {seconds}"))


def _distinct(names: list[str]) -> list[str]:
    """Two columns called id become id and id_2."""
    seen: dict[str, int] = {}
    out = []
    for name in names:
        seen[name] = seen.get(name, 0) + 1
        out.append(name if seen[name] == 1 else f"{name}_{seen[name]}")
    return out


_sqlite_reader = threading.Lock()


@contextlib.contextmanager
def _one_reader(connection: Any, kind: str, seconds: float) -> Iterator[None]:
    """SQLite hands Python's global lock over after every row. Eight threads that do this together need
    twenty times as long as one after the other. The time limit starts again when it is a query's turn."""
    mine = kind == "sqlite" and _sqlite_reader.acquire(timeout=seconds)
    if mine:
        _limit_time(connection, kind, seconds)
    try:
        yield
    finally:
        if mine:
            _sqlite_reader.release()


_TIMEOUTS = ("interrupted", "statement timeout", "maximum statement execution time", "max_statement_time")


def run_query(engine: Engine, sql: str, most: int = MAX_ROWS, seconds: float = MAX_SECONDS) -> QueryResult:
    """Runs one checked statement and returns at most `most` rows. Raises QueryFailed."""
    kind = engine.dialect.name
    try:
        connection = engine.connect()
    except (SQLAlchemyError, sqlite3.Error) as error:
        raise QueryFailed("connection", _first_line(error)) from error
    with connection:
        driver = connection.connection.driver_connection
        try:
            _limit_time(connection, kind, seconds)
            # no_parameters: a colon or a percent sign in the SQL is just text. stream_results: rows are
            # fetched as they are read, so a table with a million rows does not fill the memory.
            result = connection.execution_options(stream_results=True, no_parameters=True).exec_driver_sql(sql)
            with _one_reader(connection, kind, seconds):
                rows = result.fetchmany(most + 1)
            columns = _distinct(list(result.keys()))
            result.close()
        except (SQLAlchemyError, sqlite3.Error) as error:
            message = _first_line(error)
            if any(words in message.lower() for words in _TIMEOUTS):
                raise QueryFailed("timeout", f"The query took longer than {seconds:g} seconds and was stopped.") from error
            lost = isinstance(error, DBAPIError) and error.connection_invalidated
            raise QueryFailed("connection" if lost else "sql", message) from error
        finally:
            if kind == "sqlite":
                with contextlib.suppress(sqlite3.Error):  # it may be broken, and then its own error counts
                    driver.set_progress_handler(None, 0)
    frame = pd.DataFrame.from_records([tuple(r) for r in rows[:most]], columns=columns, coerce_float=True)
    return QueryResult(frame, cut=len(rows) > most)


def _for_the_page(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return [_for_the_page(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _for_the_page(v) for k, v in value.items()}
    if value is None or pd.isna(value):
        return None
    if hasattr(value, "item"):  # a numpy number
        value = value.item()
    if isinstance(value, float) and value in (float("inf"), float("-inf")):
        return None
    if isinstance(value, int) and abs(value) > 2**53:  # a browser would change the last digits
        return str(value)
    if isinstance(value, (bytes, memoryview)):
        return f"{len(bytes(value)):,} bytes"
    if isinstance(value, (bool, int, float, str)):
        return value
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def records(rows: pd.DataFrame) -> list[dict[str, Any]]:
    """The rows as a list that can be sent to the page. Dates without a time stay dates."""
    columns = {}
    for name in rows.columns:
        column = rows[name]
        if pd.api.types.is_datetime64_any_dtype(column) and (column.dropna() == column.dropna().dt.normalize()).all():
            column = column.dt.strftime("%Y-%m-%d")
        columns[name] = [_for_the_page(value) for value in column]
    return [dict(zip(columns, values)) for values in zip(*columns.values())]
