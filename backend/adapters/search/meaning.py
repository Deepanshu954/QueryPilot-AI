"""Finds tables by meaning: “our staff” finds the table employees. ChromaDB compares the descriptions."""

import logging
from threading import Lock
from typing import Any, Optional

from ...core.briefing import table_text
from ...core.data import DataSource, Table
from ...core.libraries import load
from ...core.ports import TableSearch

log = logging.getLogger(__name__)


class MeaningSearch(TableSearch):
    """The descriptions stay in memory only. They are written anew from the connected databases, so a table that is gone is never found."""

    def __init__(self) -> None:
        self._client: Optional[Any] = None  # loaded when a database has many tables, which is rare
        self._lock = Lock()

    def closest(self, source: DataSource, question: str, count: int) -> list[Table]:
        found = self._collection(source).query(query_texts=[question], n_results=count)
        return [source.tables[name] for name in found["ids"][0]]

    def _collection(self, source: DataSource) -> Any:
        with self._lock:
            if self._client is None:
                self._client = load("chromadb").EphemeralClient()
            collection = self._client.get_or_create_collection(name=self._name(source))
            if collection.count() != len(source.tables):
                collection.upsert(ids=list(source.tables), documents=[table_text(t) for t in source.tables.values()])
            return collection

    def forget(self, source: DataSource) -> None:
        with self._lock:
            if self._client is not None:
                try:
                    self._client.delete_collection(self._name(source))
                except Exception as error:  # it was never searched
                    log.debug("Nothing to forget: %s", error)

    @staticmethod
    def _name(source: DataSource) -> str:
        return f"tables_{source.id}"
