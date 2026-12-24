"""The record that travels with a question. Every station reads it and fills in its own part."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from ...core.analysis.analyst import Study
from ...core.data import DataSource, QueryResult
from ...core.ideas import Idea
from ...core.sql.columns import ColumnInfo


@dataclass(frozen=True)
class Previous:
    """The question before this one, so that “and by month?” makes sense."""

    question: str
    sql: Optional[str] = None


@dataclass
class State:
    question: str
    sources: list[DataSource]
    previous: Optional[Previous] = None

    # find_tables
    tables: str = ""  # their description, for the AI

    # understand
    understood: str = ""  # the complete question
    suggestions: list[str] = field(default_factory=list)  # for a question that is too vague

    # write_sql
    tries: int = 0
    sql: Optional[str] = None
    meaning: Optional[str] = None  # what the query calculates, in plain words
    plan: Optional[str] = None
    chart: Optional[str] = None  # what the AI would draw
    named: Optional[str] = None  # the database the AI chose

    # check_sql
    source: Optional[DataSource] = None

    # run_query
    result: Optional[QueryResult] = None
    columns: list[ColumnInfo] = field(default_factory=list)

    # analyse
    study: Study = field(default_factory=Study)
    ideas: list[Idea] = field(default_factory=list)  # what to ask next

    # Why it cannot go on: "ai", "security", "sql", "timeout" or "connection"
    problem: Optional[str] = None
    message: str = ""

    answer: Optional[str] = None  # there is nothing more to do once this is set


@dataclass(frozen=True)
class Talk:
    """The line to whoever waits for the answer."""

    notify: Callable[[dict], None]
    stop: Callable[[], bool]  # True when nobody waits any more
