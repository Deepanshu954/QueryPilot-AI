"""Reads a result the way a person does: this column is the time, and that is the number that matters."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cached_property
from typing import Optional

import numpy as np
import pandas as pd

from ..cells import column_cells
from ..words import time_in_words

ID_WORDS = {"id", "ids", "uuid", "guid", "key", "code", "zip", "postcode", "no", "nr", "num"}
TIME_WORDS = {"date", "datetime", "timestamp", "time", "day", "week", "month", "quarter", "year", "period", "at"}
FAVOURITES = ("revenue", "sales", "quantity")


def name_words(name: str) -> list[str]:
    """“paidAmount” and “paid_amount” are both “paid”, “amount”."""
    return re.findall(r"[a-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name)).lower())


def is_id(name: str) -> bool:
    return bool(set(name_words(name)[-1:]) & ID_WORDS)


def as_times(column: pd.Series) -> Optional[pd.Series]:
    """The column as points in time, or None if it is something else."""
    if pd.api.types.is_datetime64_any_dtype(column):
        return column.dt.tz_localize(None) if column.dt.tz is not None else column
    words = set(name_words(column.name))
    known = column.dropna()
    if known.empty:
        return None
    if pd.api.types.is_numeric_dtype(column):
        years = "year" in words and known.between(1900, 2100).all() and (known % 1 == 0).all()
        return pd.to_datetime(column.astype("Int64").astype(str), format="%Y", errors="coerce") if years else None
    text = known.astype(str)
    if not (words & TIME_WORDS or text.str.match(r"\d{4}-\d{2}(-\d{2})?").all()):
        return None
    times = pd.to_datetime(column.astype(str), errors="coerce", format="mixed", utc=True).dt.tz_localize(None)
    return times if times[known.index].notna().mean() >= 0.9 else None


@dataclass
class Series:
    """The number that matters, with a label for each value."""

    name: str
    labels: list[str]  # what stands below each value in a chart
    values: np.ndarray
    in_time: bool  # one value per point in time, in order
    names: Optional[list[str]] = None  # each value in words, when the words are unique: “Europe in March 2026”
    unit: Optional[str] = None

    def __len__(self) -> int:
        return len(self.values)

    def only(self, keep: np.ndarray) -> Series:
        def chosen(words: Optional[list[str]]) -> Optional[list[str]]:
            return [word for word, k in zip(words, keep) if k] if words else words

        return Series(self.name, chosen(self.labels) or [], self.values[keep], self.in_time, chosen(self.names), self.unit)


class Reading:
    """One result. What was found out about it is remembered, because several calculations ask."""

    def __init__(self, rows: pd.DataFrame, metric: Optional[str] = None):
        """`metric` names the number that matters, when somebody already knows it."""
        self.rows = rows
        self._known_metric = metric

    @cached_property
    def _time(self) -> tuple[Optional[str], Optional[pd.Series]]:
        for name in self.rows.columns:
            times = as_times(self.rows[name])
            if times is not None:
                return name, times
        return None, None

    @property
    def time(self) -> Optional[str]:
        """The name of the first column with points in time."""
        return self._time[0]

    @property
    def times(self) -> Optional[pd.Series]:
        return self._time[1]

    @cached_property
    def numbers(self) -> list[str]:
        """Columns with real numbers: no ids, no years."""
        names = self.rows.select_dtypes(include=[np.number]).columns
        return [n for n in names if n != self.time and name_words(n)[-1:] != ["year"] and not is_id(n)]

    @property
    def metric(self) -> Optional[str]:
        """Revenue if there is one, then sales and quantity, then the first number."""
        if self._known_metric in self.numbers:
            return self._known_metric
        for wanted in FAVOURITES:
            found = next((n for n in self.numbers if wanted in name_words(n)), None)
            if found:
                return found
        return self.numbers[0] if self.numbers else None

    def series(self, unit: Optional[str] = None) -> Optional[Series]:
        """The number that matters: in the order of time if there is one value per point in time."""
        if self.metric is None:
            return None
        rows, in_time = self.rows, False
        if self.times is not None and not self.times.duplicated().any():
            rows, in_time = rows.loc[self.times.sort_values().index], True
        label = self.time or next((n for n in rows.columns if n not in self.numbers), None)
        labels = [str(v) for v in column_cells(rows[label])] if label else [str(i + 1) for i in range(len(rows))]
        values = rows[self.metric].astype(float).to_numpy()
        return Series(self.metric, labels, values, in_time, self._names(rows), unit).only(~np.isnan(values))

    def _names(self, rows: pd.DataFrame) -> Optional[list[str]]:
        """What each row speaks of, in words. Rows that cannot be told apart have no names."""
        words = [n for n in rows.columns if n not in (self.time, *self.numbers) and not is_id(n)]
        groups = [", ".join(str(v) for v in row) for row in zip(*(column_cells(rows[n]) for n in words))] if words else None
        when = None
        if self.time:
            points = self.times.dropna().drop_duplicates().sort_values()
            whole_months = bool((points.dt.day == 1).all() and len(points) > 1 and points.diff().dt.days.min() >= 28)
            when = [time_in_words(str(v), whole_months) for v in column_cells(rows[self.time])]
        names = [f"{group} in {time}" for group, time in zip(groups, when)] if groups and when else groups or when
        return names if names and len(set(names)) == len(names) else None
