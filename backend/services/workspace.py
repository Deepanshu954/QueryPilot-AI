"""The databases of one visitor. What another visitor has connected does not exist here."""

from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit

from ..core.data import DataSource, QueryResult, SavedDatabase
from ..core.ports import SourceDirectory
from ..core.problems import DatabaseProblem, NotFound, Problem, QueryFailed
from ..core.sql.columns import ColumnInfo, describe_columns


@dataclass(frozen=True)
class Look:
    """The first rows of a table."""

    result: QueryResult
    columns: list[ColumnInfo]
    count: Optional[int]  # None when counting would take too long


class FilesNeeded(Problem):
    """This server does not have some of the visitor's files. The page can send them again."""

    def __init__(self, files: list[str]):
        super().__init__("The server does not have your file any more. Please choose it again, or take it off your list.", "file")
        self.files = files


class Workspace:
    ROWS = 100
    MOST_FILES = 5
    SECONDS_FOR_COUNTING = 2.0

    def __init__(self, directory: SourceDirectory, trusted: bool, saved: list[SavedDatabase], without_first: bool = False):
        """A visitor who is not trusted gets the demo shop and their own files, and nothing else."""
        self._directory, self._trusted = directory, trusted
        self.saved = [s for s in saved if trusted or self._is_file(s)]
        self.without_first = without_first  # the visitor removed the database everybody starts with

    @property
    def notice(self) -> Optional[str]:
        """A problem in the settings of the server, for people who can do something about it."""
        return self._directory.first()[1] if self._trusted else None

    def sources(self) -> list[DataSource]:
        first = [self._directory.first()[0]] if self._trusted else [self._directory.demo()]
        if self._trusted and self.without_first and self.saved:
            first = []
        return [*first, *(self._directory.open(saved) for saved in self.saved)]

    def working(self) -> list[DataSource]:
        sources = self.sources()
        missing = [self.file_of(s.name) for s in sources if s.missing_file]
        if missing:
            raise FilesNeeded(missing)
        found = [s for s in sources if s.answers]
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

    def file_of(self, name: str) -> Optional[str]:
        """The mark of the file behind a database, by which the page finds it again."""
        saved = next((s for s in self.saved if s.name == name and self._is_file(s)), None)
        return urlsplit(saved.address).netloc if saved else None

    @staticmethod
    def _is_file(saved: SavedDatabase) -> bool:
        return saved.address.startswith("csv://")

    def add_file(self, name: str, address: str) -> DataSource:
        """Adds a file from the shelf, or brings one back that is already on the list."""
        known = next((s for s in self.saved if s.address == address), None)
        if known:
            return self._directory.connect(known)
        if sum(self._is_file(s) for s in self.saved) >= self.MOST_FILES:
            raise DatabaseProblem(f"You already have {self.MOST_FILES} files here. Please take one off your list first.")
        taken = {s.name.lower() for s in self.sources()}
        free = next(n for n in (name, *(f"{name} {i}" for i in range(2, 100))) if n.lower() not in taken)
        return self.connect(free, "CSV file", address)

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
            if not self._trusted:
                raise Problem("The demo shop stays on your list.", "security")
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
