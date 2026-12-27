"""Which columns go together with a number? A small model learns it, and SHAP explains the model."""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pandas as pd

from ..libraries import load
from ..problems import NotPossible
from ..words import amount
from .reading import Reading, is_id

FEWEST_ROWS = 30
WORST_QUALITY = 0.1  # 1 is perfect, 0 is no better than the average
MONTH = "month"


@dataclass(frozen=True)
class Effect:
    """How far one value of a column moves the number away from its average."""

    label: str
    amount: float


@dataclass(frozen=True)
class Driver:
    column: str
    share: float  # its part of everything the model can explain
    effects: list[Effect]


@dataclass(frozen=True)
class DriverReport:
    metric: str
    unit: Optional[str]
    average: float
    rows: int
    quality: float  # measured on rows the model has not learned from
    drivers: list[Driver]


@dataclass
class Features:
    """The columns as numbers. Every word becomes a column of zeros and ones, and `origin` remembers where it came from."""

    table: pd.DataFrame
    origin: list[str] = field(default_factory=list)

    @classmethod
    def of(cls, columns: pd.DataFrame) -> Features:
        parts, origin = [], []
        for name in columns:
            column = columns[name]
            words = not pd.api.types.is_numeric_dtype(column) or pd.api.types.is_bool_dtype(column)
            part = pd.get_dummies(column.astype(str), dtype=float) if words else column.fillna(0).astype(float).to_frame()
            part = part.loc[:, part.nunique() > 1]
            parts.append(part)
            origin += [name] * part.shape[1]
        table = pd.concat(parts, axis=1) if parts else pd.DataFrame(index=columns.index)
        table.columns = range(table.shape[1])  # XGBoost does not accept every sign in a name
        return cls(table, origin)


class DriverFinder:
    def find(self, reading: Reading, unit: Optional[str] = None) -> DriverReport:
        """Raises NotPossible when the data is too small, or when the other columns explain nothing."""
        metric = reading.metric
        if metric is None:
            raise NotPossible("There is no column with numbers to explain.")
        rows = reading.rows[reading.rows[metric].notna()]
        if len(rows) < FEWEST_ROWS:
            raise NotPossible(f"This needs at least {FEWEST_ROWS} rows, and there are {len(rows)}. Ask for the single records instead of totals.")

        columns = self._properties(rows, reading)
        features = Features.of(columns)
        if features.table.empty:
            raise NotPossible("There are no other columns that could explain the number.")
        target = rows[metric].astype(float)
        quality, contributions = self._learn(features.table, target)
        if quality < WORST_QUALITY:
            raise NotPossible(f"The other columns do not explain {metric}. A model that uses them is no better than the average.")
        return DriverReport(metric, unit, float(target.mean()), len(rows), round(quality, 2), self._explain(columns, features, contributions))

    @staticmethod
    def _properties(rows: pd.DataFrame, reading: Reading) -> pd.DataFrame:
        """What could explain a number: no ids, no names, and only the month of a date."""
        columns = rows.drop(columns=[reading.metric])
        if reading.time:
            columns = columns.drop(columns=[reading.time]).assign(**{MONTH: reading.times[rows.index].dt.month})
        # A column of words with nearly as many values as rows is a name, not a property.
        most = max(10, len(rows) // 10)
        return columns[[c for c in columns if not is_id(c) and (pd.api.types.is_numeric_dtype(columns[c]) or columns[c].nunique() <= most)]]

    @staticmethod
    def _learn(table: pd.DataFrame, target: pd.Series) -> tuple[float, np.ndarray]:
        """How well the model predicts rows it has not seen, and what every feature contributes to every row."""
        # One thread: these tables are small, and waiting threads would slow down everything else on the computer.
        model = load("xgboost").XGBRegressor(n_estimators=50, max_depth=3, random_state=0, n_jobs=1)
        quality = float(np.mean(load("sklearn.model_selection").cross_val_score(model, table, target, cv=5, scoring="r2")))
        if quality < WORST_QUALITY:
            return quality, np.empty((0, 0))
        model.fit(table, target)
        return quality, np.asarray(load("shap").TreeExplainer(model).shap_values(table))

    def _explain(self, columns: pd.DataFrame, features: Features, contributions: np.ndarray) -> list[Driver]:
        per_column = {name: contributions[:, [i for i, o in enumerate(features.origin) if o == name]].sum(axis=1) for name in dict.fromkeys(features.origin)}
        size = {name: float(np.abs(values).mean()) for name, values in per_column.items()}
        everything = sum(size.values()) or 1.0
        drivers = [Driver(name, size[name] / everything, self._effects(columns[name], values)) for name, values in per_column.items()]
        return sorted(drivers, key=lambda d: d.share, reverse=True)

    @staticmethod
    def _effects(column: pd.Series, contributions: np.ndarray) -> list[Effect]:
        """For words, the effect of every value. For numbers, the effect of the lowest third, the middle and the highest third."""
        moved = pd.Series(contributions, index=column.index)
        if not pd.api.types.is_numeric_dtype(column) or pd.api.types.is_bool_dtype(column):
            by_value = moved.groupby(column.astype(str)).mean()
            strongest = by_value[by_value.abs().sort_values(ascending=False).index[:6]].sort_values(ascending=False)
            return [Effect(str(value), float(effect)) for value, effect in strongest.items()]

        def span(part: pd.Series) -> str:
            ends = [calendar.month_name[int(v)] if column.name == MONTH else amount(float(v)) for v in (part.min(), part.max())]
            return ends[0] if ends[0] == ends[1] else f"{ends[0]} to {ends[1]}"

        first, last = column.quantile(1 / 3), column.quantile(2 / 3)
        thirds = (column[column <= first], column[(column > first) & (column < last)], column[(column >= last) & (column > first)])
        return [Effect(span(part), float(moved[part.index].mean())) for part in thirds if len(part) > 0]
