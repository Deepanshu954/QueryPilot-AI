"""What stands out in a result. Plain statistics, the same answer every time, and no AI."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from math import inf, sqrt
from typing import Optional, Sequence

import numpy as np

from ..words import about, amount, listed, time_in_words
from .reading import Reading, Series


@dataclass
class Finding:
    """One thing worth knowing. `points` are the labels it speaks of, so a chart can show where they are."""

    kind: str
    title: str
    text: str
    points: list[str] = field(default_factory=list)


class Detector(ABC):
    """Looks for one kind of thing. A new kind is a new class."""

    @abstractmethod
    def look(self, series: Series) -> Optional[Finding]: ...


def _label(series: Series, label: str) -> str:
    return time_in_words(label, series.whole_months) if series.in_time else label


def _name(series: Series) -> str:
    return series.name.replace("_", " ").strip().capitalize()


# ============================================================
# Values that are unlike the others
# ============================================================


@dataclass(frozen=True)
class UsualRange:
    """Where a value is not surprising: the middle half of all values, and one and a half times its width on both sides."""

    low: float
    high: float
    centre: Optional[float] = None  # set when most values are the same

    @classmethod
    def of(cls, values: np.ndarray) -> UsualRange:
        q1, q3 = np.quantile(values, [0.25, 0.75])
        if q3 > q1:
            low, high = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
            return cls(max(low, 0.0) if values.min() >= 0 else low, high)
        width = 2.5 * values.std()
        return cls(q1 - width, q1 + width, centre=float(q1))

    def holds(self, values: np.ndarray) -> np.ndarray:
        return (values >= self.low) & (values <= self.high)


class UnusualValues(Detector):
    FEWEST = 8  # below that, it is a comparison of a few things, and nothing is unusual
    NAMED = 5  # more than that are counted and not listed

    def look(self, series: Series) -> Optional[Finding]:
        if len(series) < self.FEWEST:
            return None
        usual = UsualRange.of(series.values)
        strange = series.only(~usual.holds(series.values))
        if len(strange) == 0:
            return None

        unit = series.unit
        where = f"the usual range of about {about(usual.low, unit)} to {about(usual.high, unit)}"
        if usual.centre is not None:
            where = f"the rest. Most values are {amount(usual.centre, unit)}"
        if len(strange) == 1 and series.in_time:
            side = "above" if strange.values[0] > usual.high else "below"
            return Finding("unusual", f"{_label(series, strange.labels[0])} stands out", f"{amount(strange.values[0], unit)} is far {side} {where}.", strange.labels)
        if len(strange) <= self.NAMED and series.in_time:
            names = listed([_label(series, label) for label in strange.labels])
            return Finding("unusual", f"{len(strange)} values stand out", f"{names} are far from {where}.", strange.labels)
        extreme = "highest" if (strange.values > usual.high).any() else "lowest"
        value = strange.values.max() if extreme == "highest" else strange.values.min()
        return Finding("unusual", f"{len(strange):,} of {len(series):,} rows are unusual", f"They are far from {where}. The {extreme} is {amount(value, unit)}.")


# ============================================================
# How a number develops: a step to a new level, or a steady trend
# ============================================================


@dataclass(frozen=True)
class Development:
    """Two simple stories about the same values: a line, and two flat levels. The one that leaves less unexplained is told."""

    usual: Series  # one strange month must not look like a development
    slope: float
    start: float
    line_left: float  # the share of the ups and downs that the line does not explain
    step: int
    before: float
    after: float
    step_left: float

    @classmethod
    def of(cls, series: Series) -> Optional[Development]:
        usual = series.only(UsualRange.of(series.values).holds(series.values)) if len(series) >= UnusualValues.FEWEST else series
        values, n = usual.values, len(usual)
        total = float(((values - values.mean()) ** 2).sum()) if n else 0.0
        if n < 5 or total == 0:
            return None
        rows = np.arange(n)
        slope, start = np.polyfit(rows, values, 1)
        line_left = float(((values - (start + slope * rows)) ** 2).sum()) / total

        def left(k: int) -> float:
            return float(((values[:k] - values[:k].mean()) ** 2).sum() + ((values[k:] - values[k:].mean()) ** 2).sum()) / total

        shortest = max(2, n // 6)
        step = min(range(shortest, n - shortest + 1), key=left)
        return cls(usual, float(slope), float(start), line_left, step, float(values[:step].mean()), float(values[step:].mean()), left(step))

    @property
    def size(self) -> float:
        return abs(float(self.usual.values.mean()))

    @property
    def is_step(self) -> bool:
        clear = self.step_left < 0.4 and self.step_left < 0.9 * self.line_left
        return clear and len(self.usual) >= 10 and abs(self.after - self.before) > 0.3 * self.size

    @property
    def is_trend(self) -> bool:
        n = len(self.usual)
        # How many times larger the slope is than what chance alone would make of it.
        certainty = sqrt((1 - self.line_left) * (n - 2) / self.line_left) if self.line_left > 1e-12 else inf
        return not self.is_step and certainty > 3 and abs(self.slope) * (n - 1) > 0.1 * self.size


class LevelShift(Detector):
    def look(self, series: Series) -> Optional[Finding]:
        found = Development.of(series) if series.in_time else None
        if found is None or not found.is_step:
            return None
        since, word = found.usual.labels[found.step], "higher" if found.after > found.before else "lower"
        return Finding("shift", f"{_name(series)} is {word} since {_label(series, since)}", f"{about(found.after, series.unit)} on average from then on, {about(found.before, series.unit)} before.", [since])


class Trend(Detector):
    def look(self, series: Series) -> Optional[Finding]:
        found = Development.of(series) if series.in_time else None
        if found is None or not found.is_trend:
            return None
        first, last = found.usual.labels[0], found.usual.labels[-1]
        start, end = found.start, found.start + found.slope * (len(found.usual) - 1)
        change = f", {'up' if end > start else 'down'} {abs(end - start) / start:.0%}" if min(start, end) > 0 else ""
        text = f"From about {about(start, series.unit)} in {_label(series, first)} to {about(end, series.unit)} in {_label(series, last)}{change}."
        return Finding("trend", f"{_name(series)} is {'rising' if end > start else 'falling'}", text, [first, last])


# ============================================================
# All of them
# ============================================================


class Findings:
    """Asks every detector about the number that matters most in a result."""

    STANDARD: Sequence[Detector] = (UnusualValues(), LevelShift(), Trend())

    def __init__(self, detectors: Sequence[Detector] = STANDARD):
        self._detectors = detectors

    def look(self, reading: Reading, unit: Optional[str] = None) -> list[Finding]:
        series = reading.series(unit)
        if series is None or len(series) < 3:
            return []
        found = (detector.look(series) for detector in self._detectors)
        return [finding for finding in found if finding]
