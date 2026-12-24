"""Keeps databases open between questions, for all visitors together."""

import time
from collections import OrderedDict
from threading import Lock
from typing import Callable, Hashable, Optional

from ...core.data import DataSource, SavedDatabase, Table
from ...core.ports import SourceDirectory
from ...core.problems import DatabaseProblem, FileMissing
from ...settings import Settings
from .connector import Connector
from .demo import DemoShop


class _Place:
    """Room for one open database. Its lock lets others go on while this one is slow to answer."""

    def __init__(self) -> None:
        self.lock = Lock()
        self.source: Optional[DataSource] = None
        self.notice: Optional[str] = None
        self.until = 0.0  # when to look again


class SourcePool(SourceDirectory):
    MOST = 50
    LOOK_AGAIN = 300.0  # seconds after which tables are read again: somebody may have added one
    TRY_AGAIN = 30.0  # seconds after which a database that did not answer is tried again

    def __init__(self, connector: Connector, settings: Settings, on_change: Callable[[DataSource], None] = lambda source: None):
        """`on_change` hears of every database whose tables have changed, or that was closed."""
        self._connector = connector
        self._settings = settings
        self._demo = DemoShop(connector)
        self._on_change = on_change
        self._places: OrderedDict[Hashable, _Place] = OrderedDict()
        self._lock = Lock()

    # ----- The demo shop, and the database from the settings -----

    def demo(self) -> DataSource:
        place = self._place("demo")
        with place.lock:
            if place.source is None:
                place.source = self._demo.open()
            return place.source

    def first(self) -> tuple[DataSource, Optional[str]]:
        place = self._place("first")
        with place.lock:
            if place.source is None or (place.notice and time.monotonic() > place.until):
                self._close(place)
                place.source, place.notice = self._open_first()
                place.until = time.monotonic() + self.TRY_AGAIN
            return place.source, place.notice

    def _open_first(self) -> tuple[DataSource, Optional[str]]:
        settings = self._settings
        try:
            address = settings.database_url or (self._connector.address(settings.database_parts["kind"], settings.database_parts) if settings.database_parts else "")
            if not address:
                return self._demo.open(), None
            kind = self._connector.parse(address)[0].language.title
            return self._connector.connect(f"My {kind} database", kind, address), None
        except DatabaseProblem as problem:
            return self._demo.open(), f"The database from the settings is not connected. {problem}"

    # ----- The databases of visitors -----

    def connect(self, saved: SavedDatabase) -> DataSource:
        source = self._connector.connect(saved.name, saved.kind, saved.address)
        place = self._place(saved)
        with place.lock:
            self._close(place)
            place.source, place.until = source, time.monotonic() + self.LOOK_AGAIN
        return source

    def open(self, saved: SavedDatabase) -> DataSource:
        place = self._place(saved)
        with place.lock:
            if place.source and time.monotonic() < place.until:
                return place.source
            if place.source and place.source.answers:
                self._read_again(place)
                return place.source
            try:
                place.source, place.until = self._connector.connect(saved.name, saved.kind, saved.address), time.monotonic() + self.LOOK_AGAIN
            except DatabaseProblem as problem:
                place.source, place.until = DataSource(saved.name, saved.kind, None, {}, problem=str(problem), missing_file=isinstance(problem, FileMissing)), time.monotonic() + self.TRY_AGAIN
            return place.source

    def _read_again(self, place: _Place) -> None:
        source = place.source
        place.until = time.monotonic() + self.LOOK_AGAIN
        try:
            tables = source.database.read_tables()
        except DatabaseProblem as problem:
            source.problem = str(problem)
            place.until = time.monotonic() + self.TRY_AGAIN
            return
        source.problem = None
        if self._names(tables) != self._names(source.tables):
            source.tables = tables
            self._on_change(source)

    @staticmethod
    def _names(tables: dict[str, Table]) -> dict[str, list[str]]:
        return {name: [c.name for c in table.columns] for name, table in tables.items()}

    # ----- Places -----

    def _place(self, key: Hashable) -> _Place:
        with self._lock:
            place = self._places.setdefault(key, _Place())
            self._places.move_to_end(key)
            too_many = max(0, len(self._places) - self.MOST)
            gone = [self._places.pop(k) for k in list(self._places)[:too_many]]
        for old in gone:
            self._close(old)
        return place

    def _close(self, place: _Place) -> None:
        if place.source:
            self._on_change(place.source)
            place.source.close()

    def close(self) -> None:
        with self._lock:
            places, self._places = list(self._places.values()), OrderedDict()
        for place in places:
            self._close(place)
