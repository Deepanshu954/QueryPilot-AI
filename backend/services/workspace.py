"""The databases of one visitor. What another visitor has connected does not exist here."""

from dataclasses import dataclass
from typing import Optional

from ..core.data import DataSource, QueryResult, SavedDatabase
from ..core.ports import SourceDirectory
from ..core.problems import DatabaseProblem, NotFound, QueryFailed
from ..core.sql.columns import ColumnInfo, describe_columns


@dataclass(frozen=True)
class Look:
    """The first rows of a table."""

    result: QueryResult
    columns: list[ColumnInfo]
    count: Optional[int]  # None when counting would take too long


class Workspace:
    ROWS = 100
    SECONDS_FOR_COUNTING = 2.0

    def __init__(self, directory: SourceDirectory, trusted: bool, saved: list[SavedDatabase], without_first: bool = False):
        """A visitor who is not trusted gets the demo shop and nothing else."""
        self._directory, self._trusted = directory, trusted
        self.saved = saved
        self.without_first = without_first  # the visitor removed the database everybody starts with

    @property
    def notice(self) -> Optional[str]:
        """A problem in the settings of the server, for people who can do something about it."""
        return self._directory.first()[1] if self._trusted else None

    def sources(self) -> list[DataSource]:
        if not self._trusted:
            return [self._directory.demo()]
        first = [] if self.without_first and self.saved else [self._directory.first()[0]]
        return [*first, *(self._directory.open(saved) for saved in self.saved)]

    def working(self) -> list[DataSource]:
        found = [s for s in self.sources() if s.answers]
        if not found:
            raise DatabaseProblem("None of your databases answers at the moment.", "connection")
        return found

    def find(self, name: str) -> DataSource:
        found = next((s for s in self.sources() if s.name == name), None)
        if found is None:
            raise NotFound("There is no database with this name.")
        return found

    def is_own(self, name: str) -> bool:
        return any(s.name == name for s in self.saved)

    def connect(self, name: str, kind: str, address: str) -> DataSource:
        """Raises DatabaseProblem with a message for the user."""
        if name.lower() in {s.name.lower() for s in self.sources()}:
            raise DatabaseProblem(f"There is already a database called “{name}”. Please choose another name.")
        source = self._directory.connect(SavedDatabase(name, kind, address))
        self.saved.append(SavedDatabase(name, kind, address))
        return source

    def remove(self, name: str) -> None:
        self.find(name)
        if not self.is_own(name):
            self.without_first = True
        self.saved = [s for s in self.saved if s.name != name]
        self.without_first = self.without_first and bool(self.saved)  # nobody is left without any database

    def look_into(self, name: str, table: str) -> Look:
        source = self.find(name)
        if table not in source.tables:
            raise NotFound("There is no table with this name.")
        sql = f"SELECT * FROM {source.database.quote(table)}"
        result = source.run(sql, most=self.ROWS)
        count: Optional[int] = len(result.rows)
        if result.more:
            try:
                count = int(source.run(f"SELECT COUNT(*) AS n FROM {source.database.quote(table)}", seconds=self.SECONDS_FOR_COUNTING).rows["n"][0])
            except QueryFailed:
                count = None
        return Look(result, describe_columns(result, sql, source), count)
