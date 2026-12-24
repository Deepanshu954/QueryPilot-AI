"""Questions worth asking, found by looking at the tables. No AI is needed for that, so they appear at once."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Iterator, Optional, Sequence

import sqlglot
from sqlglot import exp

from .analysis.reading import FAVOURITES, TIME_WORDS, is_id, name_words
from .data import DataSource, Table
from .sql.columns import NOT_ADDITIVE
from .sql.records import records_behind

_NUMBER = re.compile(r"(BIG|SMALL|TINY|MEDIUM)?INT|REAL|NUM|DEC|DOUB|FLOAT|MONEY", re.IGNORECASE)
_TIME = re.compile(r"DATE|TIME", re.IGNORECASE)
_NAMES = {"name", "title", "email", "mail", "phone", "address", "url", "link", "description", "comment", "note", "notes", "text", "message", "file"}


@dataclass(frozen=True)
class Idea:
    text: str
    shows: str  # what to expect: "bars", "line", "table", "number" or "forecast"


def _words(name: str) -> str:
    return " ".join(name_words(name)) or name


@dataclass(frozen=True)
class _Facts:
    """What a table can be asked about."""

    table: Table
    time: Optional[str]
    metrics: list[str]
    groups: list[str]

    @classmethod
    def of(cls, table: Table) -> _Facts:
        time, metrics, groups = None, [], []
        for column in table.columns:
            words = name_words(column.name)
            if _NUMBER.match(column.type):
                if not is_id(column.name) and words[-1:] != ["year"]:
                    metrics.append(column.name)
            elif _TIME.match(column.type) or set(words) & TIME_WORDS:
                time = time or column.name
            elif not is_id(column.name) and not set(words) & _NAMES:
                groups.append(column.name)
        metrics.sort(key=lambda m: next((i for i, wanted in enumerate(FAVOURITES) if wanted in name_words(m)), len(FAVOURITES)))
        return cls(table, time, metrics, groups)

    @property
    def richness(self) -> int:
        return 4 * bool(self.metrics) + 2 * bool(self.time) + bool(self.groups)

    def by(self, metric: str) -> Iterator[tuple[Optional[str], Idea]]:
        """One number, seen from every side. Each idea comes with the column it needs."""
        number = f"average {_words(metric)}" if set(name_words(metric)) & NOT_ADDITIVE else _words(metric)
        for group in self.groups:
            yield group, Idea(f"Show {number} by {_words(group)}", "bars")
        if self.time:
            yield self.time, Idea(f"Show {number} by month", "line")

    def in_time_for_each(self, metric: str, group: str) -> Idea:
        return Idea(f"Show {_words(metric)} by month for each {_words(group)}", "line")


class QuestionIdeas:
    def starters(self, sources: Sequence[DataSource], count: int = 6) -> list[Idea]:
        """For the start page. The newest database comes first, and every one gets a turn."""
        lists = [list(self._about(source)) for source in reversed(sources)]
        longest = max((len(ideas) for ideas in lists), default=0)
        if len(lists) == 1:
            return lists[0][:count]
        return self._unique(ideas[i] for i in range(longest) for ideas in lists if i < len(ideas))[:count]

    def after(self, question: str, sql: str, source: DataSource, count: int = 3) -> list[Idea]:
        """What to ask next: the same number from sides that were not asked for yet."""
        asked = question.strip().lower()
        ideas = [*self._other_sides(sql, source), *self._about(source)]
        return [idea for idea in self._unique(ideas) if idea.text.lower() != asked][:count]

    # ----- One database -----

    def _about(self, source: DataSource) -> Iterator[Idea]:
        for facts in self._ranked(source)[:2]:
            table = _words(facts.table.name)
            if not facts.metrics:
                yield Idea(f"How many {table} are there?", "number")
                for group in facts.groups[:2]:
                    yield Idea(f"How many {table} per {_words(group)}?", "bars")
                yield Idea(f"Show the first 10 {table}", "table")
                continue
            metric = facts.metrics[0]
            sides = [idea for _, idea in facts.by(metric)]
            yield from sides[:1]
            yield from sides[-1:]
            if facts.time:
                yield Idea(f"Forecast next month's {_words(metric)}", "forecast")
                if len(facts.groups) > 1:
                    yield facts.in_time_for_each(metric, facts.groups[-1])
            yield Idea(f"Show the 10 {table} with the highest {_words(metric)}", "table")
            yield from sides[1:-1]

    @staticmethod
    def _ranked(source: DataSource) -> list[_Facts]:
        return sorted((_Facts.of(t) for t in source.tables.values() if t.columns), key=lambda f: f.richness, reverse=True)

    # ----- After an answer -----

    def _other_sides(self, sql: str, source: DataSource) -> Iterator[Idea]:
        behind = records_behind(sql, source.language) if source.answers else None
        metric = behind[1] if behind else None
        facts = next((f for f in self._ranked(source) if metric in f.metrics), None)
        if facts is None:
            return
        try:
            used = {column.name.lower() for column in sqlglot.parse_one(sql, read=source.language.grammar).find_all(exp.Column)}
        except sqlglot.errors.SqlglotError:
            return
        in_time = facts.time is not None and facts.time.lower() in used
        sides = [(column, idea) for column, idea in facts.by(metric) if column.lower() not in used]
        times = [idea for column, idea in sides if column == facts.time]
        groups = [(column, idea) for column, idea in sides if column != facts.time]
        grouped = next((g for g in facts.groups if g.lower() in used), None)

        yield from times
        yield from (idea for _, idea in groups[:1])
        if facts.time and (grouped or facts.groups) and not (in_time and grouped):
            yield facts.in_time_for_each(metric, grouped or facts.groups[0])
        yield from (idea for _, idea in groups[1:])

    @staticmethod
    def _unique(ideas: Iterable[Idea]) -> list[Idea]:
        first: dict[str, Idea] = {}
        for idea in ideas:
            first.setdefault(idea.text.lower(), idea)
        return list(first.values())
