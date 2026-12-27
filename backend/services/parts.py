"""The pieces of an answer, as the page gets them. A question and a query of one's own look the same from here."""

import json
from dataclasses import asdict
from typing import Any, Sequence

from ..core.analysis.analyst import Study
from ..core.cells import cells, shortened
from ..core.data import QueryResult
from ..core.ideas import Idea
from ..core.sql.columns import ColumnInfo

LONGEST_TEXT = 20_000  # letters of one value; nobody reads more of it in a table
MOST_BYTES = 3_500_000  # some hosts refuse an answer of more than 4.5 MB


def _that_can_be_sent(rows: list[list[Any]]) -> list[list[Any]]:
    left = MOST_BYTES
    for i, row in enumerate(rows):
        left -= len(json.dumps(row, ensure_ascii=False).encode()) + 2
        if left < 0:
            return rows[:i]
    return rows


def table_part(result: QueryResult, columns: Sequence[ColumnInfo]) -> dict[str, Any]:
    rows = [[shortened(value, LONGEST_TEXT) for value in row] for row in cells(result.rows)]
    sent = _that_can_be_sent(rows)
    return {"columns": [asdict(c) for c in columns], "rows": sent, "more": result.more or len(sent) < len(rows)}


def study_part(study: Study, ideas: Sequence[Idea]) -> dict[str, Any]:
    return {
        "findings": [asdict(f) for f in study.findings],
        "forecast": asdict(study.forecast) if study.forecast else None,
        "can": {"forecast": study.can_forecast, "drivers": study.can_find_drivers},
        "next": [asdict(idea) for idea in ideas],
    }
