"""One place to ask for everything that is calculated about a result. The rest of the program needs no other."""

import logging
from dataclasses import dataclass, field
from typing import Callable, Optional, Sequence, TypeVar

from ..data import ROWS_FOR_CALCULATIONS, DataSource, QueryResult
from ..problems import NotPossible, QueryFailed
from ..sql.columns import ColumnInfo, describe_columns
from ..sql.records import records_behind
from .drivers import FEWEST_ROWS, DriverFinder, DriverReport
from .findings import Finding, Findings
from .forecasting import Forecast, Forecaster
from .periods import UnfinishedPeriods
from .reading import Reading

log = logging.getLogger(__name__)
T = TypeVar("T")


@dataclass
class Study:
    findings: list[Finding] = field(default_factory=list)
    forecast: Optional[Forecast] = None
    can_forecast: bool = False
    can_find_drivers: bool = False


class Analyst:
    def __init__(self, periods: Optional[UnfinishedPeriods] = None, findings: Optional[Findings] = None, forecaster: Optional[Forecaster] = None, drivers: Optional[DriverFinder] = None):
        self._periods = periods or UnfinishedPeriods()
        self._findings = findings or Findings()
        self._forecaster = forecaster or Forecaster()
        self._drivers = drivers or DriverFinder()

    def study(self, result: QueryResult, sql: str, source: DataSource, columns: Sequence[ColumnInfo], with_forecast: bool = False) -> Study:
        """What stands out, and what else could be calculated. Unusual data may cost one part of it, but never all."""
        rows, unfinished = result.rows, None
        if result.more:  # calculations need all rows, not only the ones that are shown
            try:
                rows = source.run(sql, most=ROWS_FOR_CALCULATIONS).rows
            except QueryFailed as failed:
                log.warning("Calculating with the shown rows only: %s", failed)
        rows, unfinished = self._try(lambda: self._periods.leave_out(rows, sql, source), (rows, None))
        reading = Reading(rows)
        unit = self._unit(reading, columns)
        found = self._try(lambda: self._findings.look(reading, unit), [])

        study = Study([unfinished, *found] if unfinished else found)
        study.can_forecast = self._try(lambda: bool(reading.time and reading.metric and reading.times.nunique() >= 3), False)
        others = [c for c in rows.columns if c not in (reading.time, reading.metric)]
        study.can_find_drivers = bool(reading.metric and others and len(rows) >= FEWEST_ROWS) or records_behind(sql, source.language) is not None
        if with_forecast and study.can_forecast:
            study.forecast = self._try(lambda: self._forecaster.forecast(reading, unit), None)
        return study

    def forecast(self, sql: str, source: DataSource) -> Forecast:
        """Raises NotPossible or QueryFailed."""
        result = source.run(sql, most=ROWS_FOR_CALCULATIONS)
        rows, _ = self._periods.leave_out(result.rows, sql, source)
        reading = Reading(rows)
        return self._forecaster.forecast(reading, self._unit(reading, describe_columns(result, sql, source)))

    def drivers(self, sql: str, source: DataSource) -> DriverReport:
        """Raises NotPossible or QueryFailed. Totals say nothing about their causes, so the records behind them are used."""
        behind = records_behind(sql, source.language)
        query, metric = behind or (sql, None)
        result = source.run(query, most=ROWS_FOR_CALCULATIONS)
        reading = Reading(result.rows, metric)
        return self._drivers.find(reading, self._unit(reading, describe_columns(result, query, source)))

    @staticmethod
    def _unit(reading: Reading, columns: Sequence[ColumnInfo]) -> Optional[str]:
        return next((c.unit for c in columns if c.name == reading.metric), None)

    @staticmethod
    def _try(work: Callable[[], T], otherwise: T) -> T:
        try:
            return work()
        except NotPossible as reason:
            log.info("Left out: %s", reason)
        except Exception:
            log.exception("A calculation failed and is left out")
        return otherwise
