"""Sends a statement to the right one of several databases."""

import re
from typing import Iterable, Optional, Sequence

from ..data import DataSource
from ..problems import Refused
from .guard import SqlGuard, Statement

TABLES_IN_A_MESSAGE = 40


class QueryRouter:
    def __init__(self, guard: Optional[SqlGuard] = None):
        self._guard = guard or SqlGuard()

    def route(self, sql: Optional[str], sources: Sequence[DataSource], named: Optional[str] = None) -> DataSource:
        """The database for a checked statement. Raises Refused, with a message that helps the AI to do better."""
        if not sources:
            raise Refused("No database is connected.", "sql")
        guess = self._called(sources, named) or sources[-1]
        source = self._pick(sources, self._guard.check(sql, guess.language), named)
        # Another database may read the same text in another way, so the last word is spoken in its own language.
        self._guard.check(sql, source.language, source.tables)
        return source

    def _pick(self, sources: Sequence[DataSource], statement: Statement, named: Optional[str]) -> DataSource:
        """The database the AI named, if it has the tables. Otherwise the newest one that has all of them."""
        wanted = self._called(sources, named)
        for source in ([wanted] if wanted else []) + list(reversed(sources)):
            if source.has(statement.tables):
                return source
        if len(sources) == 1:
            self._guard.check(statement.text, sources[0].language, sources[0].tables)  # says which table is missing
        raise Refused(self._explain(sources, statement.tables), "sql")

    @classmethod
    def _called(cls, sources: Iterable[DataSource], name: Optional[str]) -> Optional[DataSource]:
        plain = cls._plain(name or "")
        return next((s for s in sources if plain and cls._plain(s.name) == plain), None)

    @staticmethod
    def _plain(name: str) -> str:
        """The AI may write “new shop”. for New shop."""
        return re.sub(r"[^\w]+", " ", name).strip().lower()

    @staticmethod
    def _explain(sources: Sequence[DataSource], tables: Iterable[str]) -> str:
        def owners(table: str) -> str:
            found = [s.name for s in sources if s.has([table])]
            return f"{table} is in {' and '.join(found)}" if found else f"{table} does not exist"

        def few(names: Iterable[str]) -> str:
            names = sorted(names)
            more = [f"and {len(names) - TABLES_IN_A_MESSAGE} more"] if len(names) > TABLES_IN_A_MESSAGE else []
            return ", ".join([*names[:TABLES_IN_A_MESSAGE], *more])

        where = ", ".join(owners(t) for t in sorted(tables))
        available = "; ".join(f"{s.name}: {few(s.tables)}" for s in sources)
        return f"No single database has all of these tables: {where}. A query can use one database only. Available tables: {available}."
