"""Two searches that look like one: the second steps in when the first is broken."""

import logging

from ...core.data import DataSource, Table
from ...core.ports import TableSearch

log = logging.getLogger(__name__)


class WithReserve(TableSearch):
    def __init__(self, first: TableSearch, reserve: TableSearch):
        self._first, self._reserve = first, reserve

    def closest(self, source: DataSource, question: str, count: int) -> list[Table]:
        try:
            return self._first.closest(source, question, count)
        except Exception as error:  # a search aid must never stop a question
            log.warning("%s is not available: %s", type(self._first).__name__, error)
            return self._reserve.closest(source, question, count)

    def forget(self, source: DataSource) -> None:
        self._first.forget(source)
        self._reserve.forget(source)
