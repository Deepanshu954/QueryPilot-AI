"""What the core expects from the world outside. The adapters keep these promises.

Each interface is small on purpose: whoever uses one gets exactly what it needs, and a test can replace it
with a few lines.
"""

from abc import ABC, abstractmethod
from typing import Optional

from .data import DataSource, QueryResult, SavedDatabase, SqlLanguage, Table


class LanguageModel(ABC):
    """Anything that turns a prompt into a reply."""

    @abstractmethod
    def ask(self, prompt: str) -> str:
        """One question, one reply. Raises AiProblem when there is none."""

    def prepare(self) -> None:
        """May be called before the first question, for example to load a large library. Never raises."""


class Database(ABC):
    """An open database that can only be read."""

    language: SqlLanguage

    @abstractmethod
    def read_tables(self) -> dict[str, Table]:
        """Names and types of all tables. No row is read."""

    @abstractmethod
    def run(self, sql: str, most: int, seconds: float) -> QueryResult:
        """At most `most` rows, after at most `seconds`. Raises QueryFailed."""

    @abstractmethod
    def quote(self, name: str) -> str:
        """The name of a table, written so that it can stand in a query."""

    @abstractmethod
    def close(self) -> None: ...


class TableSearch(ABC):
    """Finds the tables that fit a question, in a database that has too many for one prompt."""

    @abstractmethod
    def closest(self, source: DataSource, question: str, count: int) -> list[Table]: ...

    def forget(self, source: DataSource) -> None:
        """The database was disconnected, or its tables have changed."""


class SourceDirectory(ABC):
    """Hands out connected databases, and keeps them open between two questions."""

    @abstractmethod
    def demo(self) -> DataSource:
        """The built-in shop, for a first try without a database of your own."""

    @abstractmethod
    def first(self) -> tuple[DataSource, Optional[str]]:
        """The database from the settings. If it does not answer, the demo shop and the reason."""

    @abstractmethod
    def open(self, saved: SavedDatabase) -> DataSource:
        """Never fails: a database that does not answer comes back with a `problem`."""

    @abstractmethod
    def connect(self, saved: SavedDatabase) -> DataSource:
        """Opens it now. Raises DatabaseProblem."""
