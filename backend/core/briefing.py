"""What the AI is told about the connected databases: names, types and descriptions of tables and columns, and never a row."""

from typing import Sequence

from .data import DataSource, Table
from .ports import TableSearch


def table_text(table: Table) -> str:
    lines = [f"Table: {table.name}"]
    if table.about:
        lines.append(f"About: {table.about}")
    lines += [f"- {c.name} ({c.type})" + (f": {c.about}" if c.about else "") for c in table.columns]
    return "\n".join(lines)


class Briefing:
    ALL_UP_TO = 30  # up to so many tables, the AI sees every one
    BEST = 12  # above it, the AI sees the ones that fit the question best

    def __init__(self, search: TableSearch):
        self._search = search

    def describe(self, sources: Sequence[DataSource], question: str) -> str:
        """The part of a prompt that lists databases, tables and columns."""
        many = sum(len(s.tables) for s in sources) > self.ALL_UP_TO
        return "\n\n".join(self._describe_one(source, question, many) for source in sources)

    def _describe_one(self, source: DataSource, question: str, many: bool) -> str:
        heading = f'Database "{source.name}" ({source.language.title})'
        tables = list(source.tables.values())
        if many and len(tables) > self.BEST:
            heading += f", the {self.BEST} best matches of {len(tables)} tables"
            tables = self._search.closest(source, question, self.BEST)
        parts = [f"{heading}:", *(table_text(t) for t in tables)]
        if source.glossary:
            parts.append("Terms:\n" + "\n".join(f"- {term}: {meaning}" for term, meaning in source.glossary.items()))
        return "\n\n".join(parts)
