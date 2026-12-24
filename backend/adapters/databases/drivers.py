"""What is special about each kind of database. A new kind is one more class in here, and nothing else changes."""

from __future__ import annotations

import contextlib
import os
import sqlite3
import threading
import time
from abc import ABC
from typing import Any, Mapping, Optional, Sequence

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Connection, CursorResult, Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import QueuePool

from ...core.data import SqlLanguage, Table
from ...core.ports import Database
from ...core.problems import DatabaseProblem


class Driver(ABC):
    """Speaks to one kind of database. What most of them have in common is already done here."""

    language: SqlLanguage
    schemes: tuple[str, ...]  # how an address may begin
    sqlalchemy: str  # the same for SQLAlchemy, with the package that does the work
    package: Optional[str] = None  # what has to be installed first
    fields: tuple[str, ...] = ("host", "port", "user", "password", "database")  # what the page asks for
    needed: tuple[str, ...] = ("host", "database")
    port: Optional[int] = None
    example: str
    options: Mapping[str, Any] = {}
    timeouts: tuple[str, ...] = ()  # the words of its message when a query took too long

    def create(self, url: URL) -> Engine:
        return create_engine(url, pool_pre_ping=True, pool_size=3, max_overflow=7, pool_recycle=1800, connect_args=dict(self.options))

    def url(self, fields: Mapping[str, str]) -> URL:
        """The address made of single fields. Every part may contain any character."""
        missing = [name for name in self.needed if not str(fields.get(name) or "").strip()]
        if missing:
            raise DatabaseProblem(f"Please fill in: {' and '.join(missing)}.")
        port = str(fields.get("port") or self.port or "").strip()
        if port and not port.isdigit():
            raise DatabaseProblem("The port has to be a number.")
        return URL.create(self.sqlalchemy, fields.get("user") or None, fields.get("password") or None, fields["host"].strip(), int(port) if port else None, fields["database"].strip())

    def only_read(self, connection: Any) -> None:
        """The second lock, put on every new connection. Not every kind of database has one."""

    def limit_time(self, connection: Connection, seconds: float) -> None:
        """Makes the database itself stop a query that takes too long."""

    def fetch(self, connection: Connection, result: CursorResult, count: int, seconds: float) -> Sequence[Any]:
        return result.fetchmany(count)

    def release(self, connection: Any) -> None:
        """Called after every query, also after one that failed."""

    def describe(self, database: Database, tables: dict[str, Table]) -> None:
        """Adds what this kind of database knows about its tables besides names and types."""


class PostgreSql(Driver):
    language = SqlLanguage("PostgreSQL", "postgres", "for example DATE_TRUNC('month', date) for months, and ILIKE")
    schemes = ("postgresql", "postgres")
    sqlalchemy = "postgresql+psycopg2"
    port = 5432
    example = "postgresql://user:password@localhost:5432/name"
    options = {"connect_timeout": 8}
    timeouts = ("statement timeout",)

    def only_read(self, connection: Any) -> None:
        connection.set_session(readonly=True)

    def limit_time(self, connection: Connection, seconds: float) -> None:
        connection.execute(text(f"SET LOCAL statement_timeout = {int(seconds * 1000)}"))


class MySql(Driver):
    language = SqlLanguage("MySQL", "mysql", "for example DATE_FORMAT(date, '%Y-%m') for months. There is no DATE_TRUNC and no ILIKE")
    schemes = ("mysql", "mariadb")
    sqlalchemy = "mysql+pymysql"
    port = 3306
    example = "mysql://user:password@localhost:3306/name"
    options = {"connect_timeout": 8}
    timeouts = ("maximum statement execution time", "max_statement_time")

    def only_read(self, connection: Any) -> None:
        with connection.cursor() as cursor:
            cursor.execute("SET SESSION TRANSACTION READ ONLY")
        connection.commit()

    def limit_time(self, connection: Connection, seconds: float) -> None:
        try:
            connection.execute(text(f"SET SESSION max_execution_time = {int(seconds * 1000)}"))
        except DBAPIError:  # MariaDB has another name for it, and counts in seconds
            connection.execute(text(f"SET SESSION max_statement_time = {seconds}"))


class Sqlite(Driver):
    language = SqlLanguage("SQLite", "sqlite", "for example strftime('%Y-%m', date) for months. There is no DATE_TRUNC")
    schemes = ("sqlite",)
    sqlalchemy = "sqlite"
    fields = ("file",)
    needed = ("file",)
    example = "sqlite:///folder/file.db"
    timeouts = ("interrupted",)

    # SQLite hands Python's global lock over after every row. Eight threads that do this together need
    # twenty times as long as one after the other, so only one of them fetches at a time.
    _one_reader = threading.Lock()

    def url(self, fields: Mapping[str, str]) -> URL:
        if not str(fields.get("file") or "").strip():
            raise DatabaseProblem("Please fill in: file.")
        return URL.create(self.sqlalchemy, database=fields["file"].strip())

    def path(self, url: URL) -> str:
        if not url.database or not os.path.isfile(url.database):
            raise DatabaseProblem(f"There is no SQLite file called “{url.database or ''}”.")
        return os.path.abspath(url.database)

    def create(self, url: URL) -> Engine:
        path = self.path(url)
        # mode=ro: SQLite never creates the file and never writes to it.
        # QueuePool: for an address without a file name, SQLAlchemy would choose a pool for databases in memory,
        # which closes the connections of other threads when there are more than five.
        return create_engine("sqlite://", creator=lambda: sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False), poolclass=QueuePool, pool_size=5, max_overflow=15)

    def only_read(self, connection: Any) -> None:
        connection.execute("PRAGMA query_only = ON")

    def limit_time(self, connection: Connection, seconds: float) -> None:
        end = time.monotonic() + seconds
        connection.connection.driver_connection.set_progress_handler(lambda: time.monotonic() > end, 10_000)

    def fetch(self, connection: Connection, result: CursorResult, count: int, seconds: float) -> Sequence[Any]:
        if not self._one_reader.acquire(timeout=seconds):
            return result.fetchmany(count)
        try:
            self.limit_time(connection, seconds)  # the clock starts when it is this query's turn
            return result.fetchmany(count)
        finally:
            self._one_reader.release()

    def release(self, connection: Any) -> None:
        with contextlib.suppress(sqlite3.Error):  # it may be broken, and then its own error counts
            connection.set_progress_handler(None, 0)


class Untested(Driver):
    """Kinds that nobody has tried with a real server yet. They have only the first lock, so use an account that may only read."""

    fields = ("address",)


class SqlServer(Untested):
    language = SqlLanguage("SQL Server", "tsql", "for example FORMAT(date, 'yyyy-MM') for months, and TOP 10 in place of LIMIT 10")
    schemes = ("mssql",)
    sqlalchemy = "mssql+pyodbc"
    package = "pyodbc"
    example = "mssql+pyodbc://user:password@localhost/name?driver=ODBC+Driver+18+for+SQL+Server"


class Snowflake(Untested):
    language = SqlLanguage("Snowflake", "snowflake", "for example DATE_TRUNC('MONTH', date) for months")
    schemes = ("snowflake",)
    sqlalchemy = "snowflake"
    package = "snowflake-sqlalchemy"
    example = "snowflake://user:password@account/name"


class BigQuery(Untested):
    language = SqlLanguage("BigQuery", "bigquery", "for example DATE_TRUNC(date, MONTH) for months")
    schemes = ("bigquery",)
    sqlalchemy = "bigquery"
    package = "sqlalchemy-bigquery"
    example = "bigquery://project-id"
