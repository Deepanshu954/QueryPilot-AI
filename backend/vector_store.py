"""What the AI is told about the connected databases.

With few tables, all of them go into the prompt. With many, ChromaDB finds the ones whose descriptions are
closest to the question. It keeps its texts in memory only: they are written anew from the connected
databases, so it never knows a table that is gone.
"""

import logging
import re
from functools import lru_cache
from typing import Any

from .data_sources import KINDS, DataSource, Table

log = logging.getLogger(__name__)

TABLES_IN_PROMPT = 30  # up to here, the AI sees every table
TABLES_FOUND = 12  # above it, the AI sees the best matches


def _text(table: Table) -> str:
    lines = [f"Table: {table.name}"]
    if table.about:
        lines.append(f"About: {table.about}")
    lines += [f"- {c.name} ({c.type})" + (f": {c.about}" if c.about else "") for c in table.columns]
    return "\n".join(lines)


@lru_cache(maxsize=1)
def _client() -> Any:
    import chromadb  # only needed for many tables, and slow to load

    return chromadb.EphemeralClient()


def _collection(source: DataSource) -> Any:
    """The descriptions of one database, written when they are first searched."""
    collection = _client().get_or_create_collection(name=f"tables_{source.id}")
    if collection.count() != len(source.tables):
        collection.upsert(ids=list(source.tables), documents=[_text(t) for t in source.tables.values()])
    return collection


def _words(text: str) -> set[str]:
    """Words without their endings, so that “invoices” finds “invoice”."""
    return {w[:-1] if w.endswith("s") and len(w) > 3 else w for w in re.findall(r"[a-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).replace("_", " ").lower()) if len(w) > 2}


def _closest_tables(source: DataSource, question: str) -> list[Table]:
    try:
        found = _collection(source).query(query_texts=[question], n_results=TABLES_FOUND)
        return [source.tables[name] for name in found["ids"][0]]
    except Exception as error:  # a search aid must never stop a question
        log.warning("ChromaDB is not available, comparing words instead: %s", error)
        asked = _words(question)
        ranked = sorted(source.tables.values(), key=lambda t: len(asked & _words(_text(t))), reverse=True)
        return ranked[:TABLES_FOUND]


def describe(sources: list[DataSource], question: str) -> str:
    """The part of a prompt that lists databases, tables and columns."""
    search = sum(len(s.tables) for s in sources) > TABLES_IN_PROMPT
    parts = []
    for source in sources:
        tables = list(source.tables.values())
        heading = f'Database "{source.name}" ({KINDS.get(source.dialect, source.dialect)})'
        if search and len(tables) > TABLES_FOUND:
            heading += f", the {TABLES_FOUND} best matches of {len(tables)} tables"
            tables = _closest_tables(source, question)
        parts.append("\n\n".join([f"{heading}:", *(_text(t) for t in tables)]))
        if source.glossary:
            parts.append("Terms:\n" + "\n".join(f"- {term}: {meaning}" for term, meaning in source.glossary.items()))
    return "\n\n".join(parts)


def forget(source: DataSource) -> None:
    """Removes the descriptions of a database that is no longer connected."""
    if _client.cache_info().currsize:
        try:
            _client().delete_collection(f"tables_{source.id}")
        except Exception:  # it was never searched
            pass
