"""Notices when the last month, week or year of a result is not over yet.

A month with one day of sales looks like a disaster in a table of months: as an outlier, as a downward
trend and in every forecast. The rows alone cannot tell, so the database is asked for the last date.
"""

import logging
from typing import Optional

import pandas as pd
import sqlglot
from sqlglot import exp

from .analysis import _as_times, time_column
from .data_sources import DataSource
from .database import QueryFailed, run_query
from .sql_guard import sqlglot_dialect

log = logging.getLogger(__name__)

SHORTEST = 6  # days: a single day needs no check


def _last_dates(sql: str, column: str, start: pd.Timestamp, source: DataSource) -> Optional[tuple[pd.Timestamp, pd.Timestamp]]:
    """The last date in the data, and the last one before the last period began."""
    dialect = sqlglot_dialect(source.dialect)
    tree = sqlglot.parse_one(sql, read=dialect)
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
    before = exp.Case().when(exp.LT(this=raw.copy(), expression=exp.Literal.string(f"{start:%Y-%m-%d}")), raw.copy())
    query.set("expressions", [exp.alias_(exp.Max(this=raw.copy()), "last_date"), exp.alias_(exp.Max(this=before), "date_before")])

    row = run_query(source.engine, query.sql(dialect=dialect)).rows.iloc[0]
    dates = pd.to_datetime(pd.Series([row["last_date"], row["date_before"]]), format="mixed", utc=True).dt.tz_localize(None)
    return None if dates.isna().any() else (dates[0], dates[1])


def finished_periods(rows: pd.DataFrame, sql: str, source: DataSource) -> tuple[pd.DataFrame, Optional[str]]:
    """The rows without an unfinished last period, and a note about what was left out."""
    column = time_column(rows)
    if column is None:
        return rows, None
    times = _as_times(rows[column])
    starts = times.dropna().drop_duplicates().sort_values()
    if len(starts) < 2 or starts.diff().dt.days.median() < SHORTEST:
        return rows, None
    last, before = starts.iloc[-1], starts.iloc[-2]
    try:
        dates = _last_dates(sql, column, last, source)
    except (QueryFailed, sqlglot.errors.SqlglotError, ValueError, TypeError, KeyError) as error:
        log.info("The last period cannot be checked: %s", error)
        return rows, None
    if dates is None:
        return rows, None

    # Compared with the period before: one that always has a single date, such as a monthly report, is complete.
    length = last - before
    if dates[0] - last >= dates[1] - before - 0.1 * length:
        return rows, None
    name = rows.loc[times.idxmax(), column]
    name = f"{name:%Y-%m-%d}" if hasattr(name, "strftime") else name
    return rows[times != last], f"The last period, {name}, only has data up to {dates[0]:%Y-%m-%d}. It was left out of findings and forecasts."
