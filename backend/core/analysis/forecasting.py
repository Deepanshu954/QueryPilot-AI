"""What a number will add up to in about the next 30 days.

Several methods can do this, and each one knows for which data it is made. The first one that fits is used.
"""

from __future__ import annotations

import logging
import warnings
from abc import ABC, abstractmethod
from dataclasses import dataclass
from functools import cached_property
from typing import Optional, Sequence

import numpy as np
import pandas as pd

from ..libraries import load
from ..problems import NotPossible
from .reading import Reading

log = logging.getLogger(__name__)
logging.getLogger("cmdstanpy").setLevel(logging.ERROR)
logging.getLogger("prophet").setLevel(logging.ERROR)

CONFIDENCE = 0.8  # how often the true value should lie inside the range
POSSIBLE_FUTURES = 1000
POINTS_IN_THE_CHART = 90


@dataclass(frozen=True)
class Point:
    label: str
    value: float


@dataclass(frozen=True)
class FuturePoint(Point):
    low: float
    high: float


@dataclass(frozen=True)
class Forecast:
    metric: str
    unit: Optional[str]
    horizon: str  # "next month (June 2026)"
    expected: float
    low: float
    high: float
    method: str
    reason: str  # why this method
    points: int  # how many points in time it has learned from
    past: list[Point]
    future: list[FuturePoint]


# ============================================================
# The past, and how far to look ahead
# ============================================================


@dataclass(frozen=True)
class Past:
    """One value per point in time, in order."""

    times: pd.Series
    values: pd.Series

    @classmethod
    def of(cls, reading: Reading) -> Past:
        if reading.time is None or reading.metric is None:
            raise NotPossible("A forecast needs a column with dates and a column with numbers.")
        pairs = pd.DataFrame({"time": reading.times, "value": reading.rows[reading.metric]}).dropna()
        sums = pairs.groupby("time", as_index=False)["value"].sum().sort_values("time")
        if len(sums) < 3:
            raise NotPossible("A forecast needs at least 3 points in time.")
        return cls(sums["time"], sums["value"].astype(float))

    def __len__(self) -> int:
        return len(self.values)

    @cached_property
    def gap(self) -> int:
        """Days between two points."""
        return max(1, round(self.times.diff().dropna().dt.total_seconds().median() / 86_400))

    @cached_property
    def slope(self) -> float:
        return float(np.polyfit(np.arange(len(self)), self.values.values, 1)[0])

    @cached_property
    def around_the_trend(self) -> pd.Series:
        rows = np.arange(len(self))
        return pd.Series(self.values.values - np.polyval(np.polyfit(rows, self.values.values, 1), rows))


@dataclass(frozen=True)
class Horizon:
    """The next 30 days, counted in rows of the past: one month is one row or thirty."""

    name: str
    times: pd.DatetimeIndex

    @property
    def steps(self) -> int:
        return len(self.times)

    @classmethod
    def after(cls, past: Past) -> Horizon:
        gap, last = past.gap, past.times.iloc[-1]
        on_the_first = bool((past.times.dt.day == 1).all())
        if gap <= 6:
            return cls("next 30 days", cls._every(last, gap, max(1, round(30 / gap))))
        if gap <= 8:
            return cls("next 4 weeks", cls._every(last, 7, 4))
        if gap <= 45:
            times = cls._on_the_first(last, 1) if on_the_first else cls._every(last, 30, 1)
            return cls(f"next month ({times[0]:%B %Y})" if on_the_first else "next month", times)
        if gap <= 135:
            return cls("next quarter", cls._on_the_first(last, 3) if on_the_first else cls._every(last, 91, 1))
        return cls("next year", cls._on_the_first(last, 12) if on_the_first else cls._every(last, 365, 1))

    @staticmethod
    def _every(last: pd.Timestamp, days: int, steps: int) -> pd.DatetimeIndex:
        return pd.DatetimeIndex([last + pd.Timedelta(days=days * (i + 1)) for i in range(steps)])

    @staticmethod
    def _on_the_first(last: pd.Timestamp, months: int) -> pd.DatetimeIndex:
        return pd.DatetimeIndex([last + pd.DateOffset(months=months)])


# ============================================================
# Methods
# ============================================================


class Method(ABC):
    """One way to look ahead. A new way is a new class."""

    name: str

    @abstractmethod
    def fits(self, past: Past) -> Optional[str]:
        """Why this method is right for the data, or None if it is not."""

    @abstractmethod
    def futures(self, past: Past, horizon: Horizon) -> tuple[np.ndarray, np.ndarray]:
        """The most likely value of every step, and many possible ones: a row per step, a column per future."""


class StraightLine(Method):
    """The average change goes on. The possible futures also doubt the line itself."""

    name = "Straight line"

    def fits(self, past: Past) -> Optional[str]:
        return "fewer than 10 points in time" if len(past) < 10 else None

    def futures(self, past: Past, horizon: Horizon) -> tuple[np.ndarray, np.ndarray]:
        n, values = len(past), past.values.values
        rows, ahead = np.arange(n), np.arange(n, n + horizon.steps)
        slope, start = np.polyfit(rows, values, 1)
        line = start + slope * ahead

        chance = np.random.default_rng(0)
        free = n - 2
        noise = np.sqrt(((values - (start + slope * rows)) ** 2).sum() / free)
        scale = noise * np.sqrt(free / chance.chisquare(free, POSSIBLE_FUTURES))
        middle = rows.mean()
        levels = chance.normal(0, 1, POSSIBLE_FUTURES) * scale / np.sqrt(n)
        slopes = chance.normal(0, 1, POSSIBLE_FUTURES) * scale / np.sqrt(((rows - middle) ** 2).sum())
        around = chance.normal(0, 1, (horizon.steps, POSSIBLE_FUTURES)) * scale
        return line, line[:, None] + levels + slopes * (ahead - middle)[:, None] + around


class Smoothing(Method):
    """For values that stay around one level. Recent ones count more than old ones."""

    name = "Exponential smoothing"

    def fits(self, past: Past) -> Optional[str]:
        reason = "steady around one level"
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")  # it warns about every perfectly regular series
                comes_back = load("statsmodels.tsa.stattools").adfuller(past.values.values, autolag="AIC")[1] < 0.05
        except Exception as error:  # for example when all values are the same
            log.info("No test for steadiness: %s", error)
            return reason
        return reason if comes_back and abs(past.slope) * len(past) < 0.1 * abs(past.values.mean()) else None

    def futures(self, past: Past, horizon: Horizon) -> tuple[np.ndarray, np.ndarray]:
        model = load("statsmodels.tsa.holtwinters").ExponentialSmoothing(past.values.values, trend=None, initialization_method="estimated").fit()
        possible = model.simulate(horizon.steps, repetitions=POSSIBLE_FUTURES, error="add", random_state=0)
        return np.asarray(model.forecast(horizon.steps)), np.asarray(possible).reshape(horizon.steps, -1)


class Prophet(Method):
    """Trend and season, with a library made by Facebook. Its two forms differ in what they look for."""

    name = "Prophet"
    yearly: bool

    def futures(self, past: Past, horizon: Horizon) -> tuple[np.ndarray, np.ndarray]:
        weekly = past.gap == 1 and len(past) >= 21
        model = load("prophet").Prophet(yearly_seasonality=self.yearly, weekly_seasonality=weekly, daily_seasonality=False)
        model.fit(pd.DataFrame({"ds": past.times.values, "y": past.values.values}))
        ahead = pd.DataFrame({"ds": horizon.times})
        np.random.seed(0)  # Prophet draws its possible futures from here: the same question gets the same range
        return model.predict(ahead)["yhat"].values, model.predictive_samples(ahead)["yhat"]


class SeasonalProphet(Prophet):
    yearly = True

    def fits(self, past: Past) -> Optional[str]:
        # A yearly rhythm shows only when at least two years are there, and the trend is taken out first.
        average = abs(past.values.mean())
        if (past.times.max() - past.times.min()).days < 700 or average == 0:
            return None
        by_month = past.around_the_trend.groupby(past.times.dt.month.values).mean()
        return "a yearly rhythm" if by_month.std() / average > 0.1 else None


class TrendProphet(Prophet):
    yearly = False

    def fits(self, past: Past) -> Optional[str]:
        return "a lasting trend"


# ============================================================
# The forecast
# ============================================================


class Forecaster:
    STANDARD: Sequence[Method] = (StraightLine(), SeasonalProphet(), Smoothing(), TrendProphet())

    def __init__(self, methods: Sequence[Method] = STANDARD):
        self._methods = methods
        self._reserve = StraightLine()  # a line is always possible

    def forecast(self, reading: Reading, unit: Optional[str] = None) -> Forecast:
        """Raises NotPossible when the data does not allow one."""
        past = Past.of(reading)
        horizon = Horizon.after(past)
        method, reason = self._choose(past)
        try:
            line, possible = method.futures(past, horizon)
        except Exception as error:  # Prophet may be missing or fail
            log.warning("%s failed, using a line: %s", method.name, error)
            method, reason = self._reserve, f"{method.name} was not possible"
            line, possible = method.futures(past, horizon)

        if past.values.min() >= 0:  # revenue or visitors cannot fall below zero
            line, possible = np.maximum(line, 0), np.maximum(possible, 0)
        edges = [(1 - CONFIDENCE) / 2, (1 + CONFIDENCE) / 2]
        low, high = np.quantile(possible.sum(axis=0), edges)
        lows, highs = np.quantile(possible, edges, axis=1)
        return Forecast(
            metric=reading.metric, unit=unit, horizon=horizon.name,
            expected=float(line.sum()), low=float(low), high=float(high),
            method=method.name, reason=reason, points=len(past),
            past=[Point(f"{t:%Y-%m-%d}", float(v)) for t, v in list(zip(past.times, past.values))[-POINTS_IN_THE_CHART:]],
            future=[FuturePoint(f"{t:%Y-%m-%d}", float(v), float(min(lo, v)), float(max(hi, v))) for t, v, lo, hi in zip(horizon.times, line, lows, highs)],
        )

    def _choose(self, past: Past) -> tuple[Method, str]:
        for method in self._methods:
            reason = method.fits(past)
            if reason:
                return method, reason
        return self._reserve, "no other method fits"
