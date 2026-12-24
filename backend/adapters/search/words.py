"""Finds tables that share words with the question. Less clever than meaning, and it always works."""

import re

from ...core.briefing import table_text
from ...core.data import DataSource, Table
from ...core.ports import TableSearch


class WordSearch(TableSearch):
    def closest(self, source: DataSource, question: str, count: int) -> list[Table]:
        asked = self._words(question)
        return sorted(source.tables.values(), key=lambda table: len(asked & self._words(table_text(table))), reverse=True)[:count]

    @staticmethod
    def _words(text: str) -> set[str]:
        """Words without their endings, so that “invoices” finds “invoice”."""
        plain = re.sub(r"([a-z])([A-Z])", r"\1 \2", text).replace("_", " ").lower()
        return {word[:-1] if word.endswith("s") and len(word) > 3 else word for word in re.findall(r"[a-z]+", plain) if len(word) > 2}
