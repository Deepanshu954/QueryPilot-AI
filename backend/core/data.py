"""The things this program talks about: databases, their tables, and the result of a query."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Iterable, Optional

import pandas as pd

from .problems import QueryFailed

if TYPE_CHECKING:
    from .ports import Database

ROWS_ON_THE_PAGE = 1000
ROWS_FOR_CALCULATIONS = 50_000  # these stay on the server
SECONDS_PER_QUERY = 15.0


@dataclass(frozen=True)
class SqlLanguage:
    """The kind of SQL that one database speaks."""

    title: str  # for people and for the AI: "PostgreSQL"
    grammar: str  # for sqlglot: "postgres"
    hint: str  # keeps the AI from using the functions of another database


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
class QueryResult:
    rows: pd.DataFrame
    more: bool  # the database had more rows than were asked for


@dataclass(frozen=True)
class SavedDatabase:
    """What is needed to open a database again."""

    name: str
    kind: str
    address: str


@dataclass
class DataSource:
    """One connected database. It owns the description of its tables, so nothing about them outlives it."""

    name: str
    kind: str
    database: Optional[Database]
    tables: dict[str, Table]
    glossary: dict[str, str] = field(default_factory=dict)
    problem: Optional[str] = None  # why it does not answer at the moment
    missing_file: bool = False  # it was made of a file that this server does not have any more
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    @property
    def answers(self) -> bool:
        return self.database is not None

    @property
    def language(self) -> SqlLanguage:
        if self.database is None:
            raise QueryFailed(self.problem or "This database does not answer.", "connection")
        return self.database.language

    def has(self, tables: Iterable[str]) -> bool:
        """Names are compared without case, as most databases do it."""
        return {t.lower() for t in tables} <= {t.lower() for t in self.tables}

    def run(self, sql: str, most: int = ROWS_ON_THE_PAGE, seconds: float = SECONDS_PER_QUERY) -> QueryResult:
        """Runs a statement that the guard has seen. Raises QueryFailed, and remembers when nobody answered."""
        if self.database is None:
            raise QueryFailed(self.problem or "This database does not answer.", "connection")
        try:
            result = self.database.run(sql, most, seconds)
        except QueryFailed as failed:
            if failed.kind == "connection":
                self.problem = str(failed)
            raise
        self.problem = None
        return result

    def close(self) -> None:
        if self.database:
            self.database.close()
