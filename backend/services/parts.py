"""The pieces of an answer, as the page gets them. A question and a query of one's own look the same from here."""

from dataclasses import asdict
from typing import Any, Sequence

from ..core.analysis.analyst import Study
from ..core.cells import cells
from ..core.data import QueryResult
from ..core.ideas import Idea
from ..core.sql.columns import ColumnInfo


def table_part(result: QueryResult, columns: Sequence[ColumnInfo]) -> dict[str, Any]:
    return {"columns": [asdict(c) for c in columns], "rows": cells(result.rows), "more": result.more}


def study_part(study: Study, ideas: Sequence[Idea]) -> dict[str, Any]:
    return {
        "findings": [asdict(f) for f in study.findings],
        "forecast": asdict(study.forecast) if study.forecast else None,
        "can": {"forecast": study.can_forecast, "drivers": study.can_find_drivers},
        "next": [asdict(idea) for idea in ideas],
    }
