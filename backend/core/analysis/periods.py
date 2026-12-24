"""Notices when the last month, week or year of a result is not over yet.

A month with one day of sales looks like a disaster in a table of months: as an unusual value, as a downward
trend and in every forecast. The rows alone cannot tell, so the database is asked for the last date.
"""

import logging
from typing import Optional

import pandas as pd
import sqlglot
from sqlglot import exp

from ..cells import cell
from ..data import DataSource
from ..problems import QueryFailed
from ..words import time_in_words
from .findings import Finding
from .reading import Reading

log = logging.getLogger(__name__)


class UnfinishedPeriods:
    SHORTEST = 6  # days between two points: a single day needs no check

    def leave_out(self, rows: pd.DataFrame, sql: str, source: DataSource) -> tuple[pd.DataFrame, Optional[Finding]]:
        """The rows without an unfinished last period, and what was left out."""
        reading = Reading(rows)
        if reading.times is None:
            return rows, None
        starts = reading.times.dropna().drop_duplicates().sort_values()
        if len(starts) < 2 or starts.diff().dt.days.median() < self.SHORTEST:
            return rows, None
        last, before = starts.iloc[-1], starts.iloc[-2]
        try:
            dates = self._last_dates(sql, reading.time, last, source)
        except (QueryFailed, sqlglot.errors.SqlglotError, ValueError, TypeError, KeyError) as error:
            log.info("The last period cannot be checked: %s", error)
            return rows, None
        if dates is None:
            return rows, None

        # Compared with the period before: one that always has a single date, such as a monthly report, is complete.
        newest, newest_before = dates
        if newest - last >= newest_before - before - 0.1 * (last - before):
            return rows, None
        label = str(cell(rows.loc[reading.times.idxmax(), reading.time]))[:10]
        whole_months = bool((starts.dt.day == 1).all() and (last - before).days >= 28)
        text = f"The data ends on {time_in_words(f'{newest:%Y-%m-%d}')}, so this period is left out of findings and forecasts."
        return rows[reading.times != last], Finding("unfinished", f"{time_in_words(label, whole_months)} is not over yet", text, [label])

    @staticmethod
    def _last_dates(sql: str, column: str, start: pd.Timestamp, source: DataSource) -> Optional[tuple[pd.Timestamp, pd.Timestamp]]:
        """The last date in the data, and the last one before the last period began."""
        grammar = source.language.grammar
        tree = sqlglot.parse_one(sql, read=grammar)
        if not isinstance(tree, exp.Select) or not tree.args.get("group"):
            return None
        chosen = next((e for e in tree.expressions if e.alias_or_name.lower() == column.lower()), None)
        raw = chosen.find(exp.Column) if chosen is not None else None
        if raw is None:
            return None

        # The same tables and the same filter, but without the groups.
        query = tree.copy()
        for part in ("group", "order", "limit", "offset", "having", "distinct"):
            query.set(part, None)
        earlier = exp.Case().when(exp.LT(this=raw.copy(), expression=exp.Literal.string(f"{start:%Y-%m-%d}")), raw.copy())
        query.set("expressions", [exp.alias_(exp.Max(this=raw.copy()), "last_date"), exp.alias_(exp.Max(this=earlier), "date_before")])

        row = source.run(query.sql(dialect=grammar)).rows.iloc[0]
        dates = pd.to_datetime(pd.Series([row["last_date"], row["date_before"]]), format="mixed", utc=True).dt.tz_localize(None)
        return None if dates.isna().any() else (dates[0], dates[1])
