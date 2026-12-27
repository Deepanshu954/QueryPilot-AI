"""An open database, reached through SQLAlchemy."""

import re
import sqlite3
from typing import Any, Sequence

import pandas as pd
from sqlalchemy import event, inspect, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError, NoSuchModuleError, SQLAlchemyError

from ...core.data import Column, QueryResult, SqlLanguage, Table
from ...core.ports import Database
from ...core.problems import DatabaseProblem, QueryFailed
from .drivers import Driver


def hide_passwords(message: str) -> str:
    """Replaces the password in every database address inside a message."""
    return re.sub(r"(\w[\w+]*://[^:/@\s]+):(\S+)@", r"\1:***@", message)


def _own_words(error: Exception) -> str:
    """What the database itself said, without SQLAlchemy's additions."""
    original = getattr(error, "orig", None) or error
    message = original.args[1] if len(original.args) > 1 and isinstance(original.args[1], str) else str(original)
    return hide_passwords(message.strip().split("\n")[0])


def _distinct(names: Sequence[str]) -> list[str]:
    """Two columns called id become id and id_2."""
    seen: dict[str, int] = {}
    out = []
    for name in names:
        seen[name] = seen.get(name, 0) + 1
        out.append(name if seen[name] == 1 else f"{name}_{seen[name]}")
    return out


class SqlAlchemyDatabase(Database):
    """The same steps for every kind of database. What differs between them is asked from the driver."""

    def __init__(self, driver: Driver, url: URL):
        """Opens it and checks that it answers. Raises DatabaseProblem with a message for the user."""
        self._driver = driver
        try:
            self._engine = driver.create(url)
        except (ModuleNotFoundError, NoSuchModuleError) as error:
            raise DatabaseProblem(f"The driver for this kind of database is not installed. Run: pip install {driver.package or driver.sqlalchemy}") from error
        event.listen(self._engine, "connect", lambda connection, _: driver.protect(connection))
        try:
            with self._engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except (SQLAlchemyError, sqlite3.Error) as error:
            self.close()
            raise DatabaseProblem(f"The database does not answer: {_own_words(error)}") from error

    @property
    def language(self) -> SqlLanguage:
        return self._driver.language

    def read_tables(self) -> dict[str, Table]:
        try:
            inspector = inspect(self._engine)
            names = [*inspector.get_table_names(), *inspector.get_view_names()]
            return {name: Table(name, [Column(c["name"], str(c["type"]), c.get("comment") or "") for c in inspector.get_columns(name)]) for name in names}
        except (SQLAlchemyError, NotImplementedError) as error:
            raise DatabaseProblem(f"The tables cannot be read: {_own_words(error)}") from error

    def run(self, sql: str, most: int, seconds: float) -> QueryResult:
        try:
            connection = self._engine.connect()
        except (SQLAlchemyError, sqlite3.Error) as error:
            raise QueryFailed(_own_words(error), "connection") from error
        with connection:
            raw = connection.connection.driver_connection
            try:
                self._driver.limit_time(connection, seconds)
                # no_parameters: a colon or a percent sign in the SQL is just text. stream_results: rows are
                # fetched as they are read, so a table with a million rows does not fill the memory.
                result = connection.execution_options(stream_results=True, no_parameters=True).exec_driver_sql(sql)
                rows, more = self._driver.fetch(connection, result, most, seconds)
                columns = _distinct(list(result.keys()))
                result.close()
            except (SQLAlchemyError, sqlite3.Error, MemoryError) as error:
                raise self._explain(error, seconds) from error
            finally:
                self._driver.release(raw)
        return QueryResult(pd.DataFrame.from_records(rows, columns=columns, coerce_float=True), more)

    def _explain(self, error: Any, seconds: float) -> QueryFailed:
        if isinstance(error, MemoryError):
            return QueryFailed("The query needs too much memory and was stopped. Ask for fewer rows or columns.", "sql")
        message = _own_words(error)
        if any(words in message.lower() for words in self._driver.giants):
            return QueryFailed("One value of the result is too large. Leave its column out.", "sql")
        if any(words in message.lower() for words in self._driver.timeouts):
            return QueryFailed(f"The query took longer than {seconds:g} seconds and was stopped.", "timeout")
        lost = isinstance(error, DBAPIError) and error.connection_invalidated
        return QueryFailed(message, "connection" if lost else "sql")

    def quote(self, name: str) -> str:
        return self._engine.dialect.identifier_preparer.quote(name)

    def close(self) -> None:
        self._engine.dispose()
