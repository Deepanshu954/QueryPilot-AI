"""What a visitor can ask for without any AI: a query of their own, a forecast, and drivers.

The SQL comes from the page, so it goes through the same guard as SQL from the AI.
"""

from typing import Any, Optional, Sequence

from ..core.analysis.analyst import Analyst
from ..core.analysis.drivers import DriverReport
from ..core.analysis.forecasting import Forecast
from ..core.data import DataSource
from ..core.ideas import QuestionIdeas
from ..core.sql.columns import describe_columns
from ..core.sql.router import QueryRouter
from .parts import study_part, table_part


class Calculations:
    """Every method raises Refused, QueryFailed or NotPossible, with a message for the user."""

    def __init__(self, router: QueryRouter, analyst: Analyst, ideas: QuestionIdeas):
        self._router, self._analyst, self._ideas = router, analyst, ideas

    def run(self, sql: str, sources: Sequence[DataSource], named: Optional[str] = None) -> dict[str, Any]:
        source = self._router.route(sql, sources, named)
        result = source.run(sql)
        columns = describe_columns(result, sql, source)
        study = self._analyst.study(result, sql, source, columns)
        return {"sql": sql, "database": source.name, "result": table_part(result, columns), **study_part(study, self._ideas.after("", sql, source))}

    def forecast(self, sql: str, sources: Sequence[DataSource], named: Optional[str] = None) -> Forecast:
        return self._analyst.forecast(sql, self._router.route(sql, sources, named))

    def drivers(self, sql: str, sources: Sequence[DataSource], named: Optional[str] = None) -> DriverReport:
        return self._analyst.drivers(sql, self._router.route(sql, sources, named))
