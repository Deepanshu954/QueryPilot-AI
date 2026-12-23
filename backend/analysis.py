"""Everything that is calculated and not left to the AI: findings, forecasts and drivers."""

import logging
import re
import warnings
from typing import Any, Optional

import numpy as np
import pandas as pd

from .libraries import load

log = logging.getLogger(__name__)
logging.getLogger("cmdstanpy").setLevel(logging.ERROR)
logging.getLogger("prophet").setLevel(logging.ERROR)

MIN_ROWS_FOR_DRIVERS = 30
CHART_ROWS = 90  # rows of history in a forecast chart
CONFIDENCE = 0.8


class NotPossible(Exception):
    """The data does not allow this calculation. The message is meant for the user."""


# ============================================================
# Which column is the number, which one is the time?
# ============================================================

_ID_WORDS = {"id", "ids", "uuid", "guid", "key", "code", "zip", "postcode", "no", "nr", "num"}
_TIME_WORDS = {"date", "datetime", "timestamp", "time", "day", "week", "month", "quarter", "year", "period", "at"}


def _name_words(name: str) -> list[str]:
    """“paidAmount” and “paid_amount” are both “paid”, “amount”."""
    return re.findall(r"[a-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name)).lower())


def _as_times(column: pd.Series) -> Optional[pd.Series]:
    """The column as points in time, or None if it is something else."""
    if pd.api.types.is_datetime64_any_dtype(column):
        return column.dt.tz_localize(None) if column.dt.tz is not None else column
    words = set(_name_words(column.name))
    known = column.dropna()
    if known.empty:
        return None
    if pd.api.types.is_numeric_dtype(column):
        years = "year" in words and known.between(1900, 2100).all() and (known % 1 == 0).all()
        return pd.to_datetime(column.astype("Int64").astype(str), format="%Y", errors="coerce") if years else None
    text = known.astype(str)
    if not (words & _TIME_WORDS or text.str.match(r"\d{4}-\d{2}(-\d{2})?").all()):
        return None
    times = pd.to_datetime(column.astype(str), errors="coerce", format="mixed", utc=True).dt.tz_localize(None)
    return times if times[known.index].notna().mean() >= 0.9 else None


def time_column(df: pd.DataFrame) -> Optional[str]:
    return next((c for c in df.columns if _as_times(df[c]) is not None), None)


def metric_column(df: pd.DataFrame) -> Optional[str]:
    """Revenue if there is one, then sales and quantity, then the first number that is not an id or a year."""
    time = time_column(df)
    numbers = [c for c in df.select_dtypes(include=[np.number]).columns if c != time and _name_words(c)[-1:] != ["year"] and not set(_name_words(c)[-1:]) & _ID_WORDS]
    for wanted in ("revenue", "sales", "quantity"):
        found = next((c for c in numbers if wanted in _name_words(c)), None)
        if found:
            return found
    return numbers[0] if numbers else None


# ============================================================
# Findings: small statistics on every result
# ============================================================


def _finding(title: str, description: str, impact: str, recommendation: str) -> dict:
    return {"title": title, "description": description, "impact": impact, "recommendation": recommendation}


def findings(df: pd.DataFrame) -> list[dict]:
    """Outliers, level shifts and trends in the most important number of a result."""
    metric = metric_column(df)
    if metric is None or df[metric].count() < 3:
        return []
    out = []
    time = time_column(df)
    if time:
        df = df.assign(**{time: _as_times(df[time])}).sort_values(time)
        if df[time].duplicated().any():  # single records or groups: their order inside a day means nothing
            time = None
    values = df[metric].dropna().astype(float)

    deviation = values.std()
    scores = (values - values.mean()) / deviation if deviation > 0 else values * 0
    unusual = scores.abs() > 2.5
    if unusual.any():
        out.append(_finding("Z-Score Anomaly Detected", f"{unusual.sum()} data point(s) in '{metric}' exceed 2.5 standard deviations from the mean (z={scores.abs().max():.1f}).", "Statistical outlier: a data error or an exceptional event", "Look at these rows first."))

    q1, q3 = values.quantile(0.25), values.quantile(0.75)
    low, high = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
    low = max(low, 0) if values.min() >= 0 else low
    outside = values[(values < low) | (values > high)]
    if q3 > q1 and 0 < len(outside) < len(values):
        out.append(_finding("IQR Outliers Found", f"{len(outside)} value(s) in '{metric}' fall outside the usual range [{low:,.0f}, {high:,.0f}].", f"Range: {outside.min():,.0f} to {outside.max():,.0f}", "Compare these values with the rest."))

    if not time:
        return out
    # Shifts and trends are about the usual values. One unusual month must not look like both.
    usual = values[~unusual]
    size = abs(usual.mean())
    window = max(3, len(usual) // 5)
    slope = np.polyfit(np.arange(len(usual)), usual.values, 1)[0] if len(usual) >= 5 else 0.0
    change = slope * len(usual) / size * 100 if size else 0.0

    # A level shift is a step: the values on each side are flat. A steady climb is a trend.
    if len(usual) >= 10 and size:
        rolling = usual.rolling(window=window, center=True).mean().dropna()
        furthest = (rolling - usual.mean()).abs().idxmax()
        distance = rolling.loc[furthest] - usual.mean()
        line = np.polyval(np.polyfit(np.arange(len(usual)), usual.values, 1), np.arange(len(usual)))
        steady_climb = 1 - ((usual.values - line) ** 2).sum() / ((usual.values - usual.mean()) ** 2).sum() > 0.9 if usual.std() > 0 else True
        if abs(distance) > size * 0.3 and not steady_climb:
            word = "upward" if distance > 0 else "downward"
            out.append(_finding("Level Shift Detected", f"A significant {word} shift was detected in '{metric}'. The rolling average is {abs(distance):,.0f} away from the overall mean.", f"{abs(distance) / size * 100:.0f}% from the mean", "Find out what changed around this time."))
    if abs(change) > 10:
        up = slope > 0
        out.append(_finding("📈 Upward Trend" if up else "📉 Downward Trend", f"'{metric}' shows {'an upward' if up else 'a downward'} trend across the dataset ({change:+.1f}% total change).", f"Slope: {slope:+.2f} per row", "See whether it goes on in the forecast."))
    return out


# ============================================================
# Forecast
# ============================================================


def _horizon(times: pd.Series) -> tuple[int, str, str]:
    """How many rows make 30 days, the distance between two rows, and the name of that stretch of time."""
    gap = max(1, round(times.diff().dropna().dt.total_seconds().median() / 86_400))
    if gap <= 6:
        return max(1, round(30 / gap)), f"{gap}D", "next 30 days"
    if gap <= 8:
        return 4, "7D", "next 4 weeks"
    starts = (times.dt.day == 1).all()
    if gap <= 45:
        return 1, "MS" if starts else "30D", "next month"
    if gap <= 135:
        return 1, "3MS" if starts else "91D", "next quarter"
    return 1, "YS" if starts else "365D", "next year"


def _choose_method(times: pd.Series, values: pd.Series) -> tuple[str, str]:
    if len(values) < 10:
        return "line", "fewer than 10 points in time"
    rows = np.arange(len(values))
    around_trend = pd.Series(values.values - np.polyval(np.polyfit(rows, values.values, 1), rows))
    # A yearly rhythm shows only when at least two years are there, and the trend is taken out first.
    if (times.max() - times.min()).days >= 700 and abs(values.mean()) > 0:
        by_month = around_trend.groupby(times.dt.month.values).mean()
        if by_month.std() / abs(values.mean()) > 0.1:
            return "prophet", "a yearly rhythm"
    try:
        adfuller = load("statsmodels.tsa.stattools").adfuller
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # it warns about every perfectly regular series
            steady = adfuller(values.values, autolag="AIC")[1] < 0.05
        if steady and abs(np.polyfit(rows, values.values, 1)[0]) * len(rows) < 0.1 * abs(values.mean()):
            return "smoothing", "steady around one level"
    except Exception as error:  # for example when all values are the same
        log.info("No test for steadiness: %s", error)
        return "smoothing", "steady around one level"
    return "prophet", "a lasting trend"


def _by_line(values: pd.Series, steps: int) -> tuple[np.ndarray, np.ndarray]:
    """A straight line, and 1,000 possible futures around it that also doubt the line itself."""
    rows, future = np.arange(len(values)), np.arange(len(values), len(values) + steps)
    slope, start = np.polyfit(rows, values.values, 1)
    line = start + slope * future
    free = len(values) - 2
    noise = np.sqrt(((values.values - (start + slope * rows)) ** 2).sum() / free)
    chance = np.random.default_rng(0)
    scale = noise * np.sqrt(free / chance.chisquare(free, 1000))
    middle = rows.mean()
    levels = chance.normal(0, 1, 1000) * scale / np.sqrt(len(rows))
    slopes = chance.normal(0, 1, 1000) * scale / np.sqrt(((rows - middle) ** 2).sum())
    futures = line[:, None] + levels + slopes * (future - middle)[:, None] + chance.normal(0, 1, (steps, 1000)) * scale
    return line, futures


def _by_smoothing(values: pd.Series, steps: int) -> tuple[np.ndarray, np.ndarray]:
    model = load("statsmodels.tsa.holtwinters").ExponentialSmoothing(values.values.astype(float), trend=None, initialization_method="estimated").fit()
    return np.asarray(model.forecast(steps)), np.asarray(model.simulate(steps, repetitions=1000, error="add", random_state=0)).reshape(steps, -1)


def _by_prophet(times: pd.Series, values: pd.Series, future: pd.DatetimeIndex, gap_days: int, seasonal: bool) -> tuple[np.ndarray, np.ndarray]:
    model = load("prophet").Prophet(yearly_seasonality=seasonal, weekly_seasonality=gap_days == 1 and len(values) >= 21, daily_seasonality=False)
    model.fit(pd.DataFrame({"ds": times.values, "y": values.values}))
    ahead = pd.DataFrame({"ds": future})
    np.random.seed(0)  # Prophet draws its possible futures from here: the same question gets the same range
    return model.predict(ahead)["yhat"].values, model.predictive_samples(ahead)["yhat"]


def forecast(df: pd.DataFrame) -> dict[str, Any]:
    """What the most important number will add up to in about the next 30 days."""
    time, metric = time_column(df), metric_column(df)
    if not time or not metric:
        raise NotPossible("A forecast needs a column with dates and a column with numbers.")
    series = pd.DataFrame({"time": _as_times(df[time]), "value": df[metric]}).dropna().groupby("time", as_index=False)["value"].sum().sort_values("time")
    if len(series) < 3:
        raise NotPossible("A forecast needs at least 3 points in time.")
    times, values = series["time"], series["value"].astype(float)

    steps, freq, horizon = _horizon(times)
    future = pd.date_range(times.iloc[-1], periods=steps + 1, freq=freq)[1:] if "S" in freq else times.iloc[-1] + pd.to_timedelta(np.arange(1, steps + 1) * int(freq[:-1]), unit="D")
    if horizon == "next month" and "S" in freq:
        horizon = f"next month ({future[0]:%B %Y})"
    method, reason = _choose_method(times, values)
    try:
        if method == "prophet":
            line, futures = _by_prophet(times, values, future, int(times.diff().dropna().dt.days.median()), reason == "a yearly rhythm")
        elif method == "smoothing":
            line, futures = _by_smoothing(values, steps)
        else:
            line, futures = _by_line(values, steps)
    except Exception as error:  # Prophet may be missing or fail: a line is always possible
        log.warning("%s failed, using a line: %s", method, error)
        method, reason = "line", f"{method} was not possible"
        line, futures = _by_line(values, steps)

    if values.min() >= 0:  # revenue or visitors cannot fall below zero
        line, futures = np.maximum(line, 0), np.maximum(futures, 0)
    low, high = np.quantile(futures.sum(axis=0), [(1 - CONFIDENCE) / 2, (1 + CONFIDENCE) / 2])
    shown = min(CHART_ROWS, len(values))
    names = {"line": "Linear Trend", "smoothing": "Exponential Smoothing", "prophet": "Prophet"}
    return {
        "expected_value": f"{line.sum():,.0f}",
        "expected_number": float(line.sum()),
        "horizon": horizon,
        "confidence_interval": f"{low:,.0f} to {high:,.0f}",
        "model_used": f"{names[method]} ({reason})",
        "drivers": [f"{len(values)} points in time up to {times.iloc[-1]:%Y-%m-%d}", f"In {CONFIDENCE:.0%} of the cases, the value should lie in this range"],
        "forecast_data": {
            "dates": [t.strftime("%Y-%m-%d") for t in [*times.iloc[-shown:], *future]],
            "actual": [*(float(v) for v in values.iloc[-shown:]), *[None] * steps],
            "forecast": [*[None] * (shown - 1), float(values.iloc[-1]), *(float(v) for v in line)],
        },
    }


# ============================================================
# Drivers
# ============================================================


def drivers(df: pd.DataFrame) -> dict[str, Any]:
    """Which columns go together with the most important number. A model learns it, SHAP explains the model."""
    metric = metric_column(df)
    if metric is None:
        raise NotPossible("There is no column with numbers to explain.")
    df = df[df[metric].notna()]
    if len(df) < MIN_ROWS_FOR_DRIVERS:
        raise NotPossible(f"This needs at least {MIN_ROWS_FOR_DRIVERS} rows, and there are {len(df)}. Ask for the single records instead of totals.")

    columns = df.drop(columns=[metric])
    time = time_column(columns)
    if time:
        columns = columns.assign(month=_as_times(columns[time]).dt.month).drop(columns=[time])
    columns = columns[[c for c in columns if not set(_name_words(c)[-1:]) & _ID_WORDS]]
    # A column of words with nearly as many values as rows is a name, not a property.
    columns = columns[[c for c in columns if pd.api.types.is_numeric_dtype(columns[c]) or columns[c].nunique() <= max(10, len(df) // 10)]]
    features = pd.get_dummies(columns, dtype=float).select_dtypes(include=[np.number, bool]).fillna(0).astype(float)
    features = features.loc[:, features.nunique() > 1]
    if features.shape[1] == 0:
        raise NotPossible("There are no other columns that could explain the number.")

    target = df[metric].astype(float)
    # One thread: these tables are small, and waiting threads would slow down everything else on the computer.
    model = load("xgboost").XGBRegressor(n_estimators=50, max_depth=3, random_state=0, n_jobs=1)
    # Judged on rows it has not learned from: 1 is perfect, 0 is no better than the average.
    quality = float(np.mean(load("sklearn.model_selection").cross_val_score(model, features, target, cv=5, scoring="r2")))
    if quality < 0.1:
        raise NotPossible(f"The other columns do not explain {metric}. A model that uses them is no better than the average.")
    model.fit(features, target)
    contributions = np.asarray(load("shap").TreeExplainer(model).shap_values(features))
    impact = np.abs(contributions).mean(axis=0)
    mean = abs(target.mean())

    top = []
    for i in np.argsort(impact)[::-1][:5]:
        if impact[i] == 0:
            continue
        together = np.corrcoef(features.iloc[:, i], contributions[:, i])[0, 1]
        top.append({"feature": str(features.columns[i]), "direction": "negative" if together < 0 else "positive", "impact_value": round(float(impact[i]), 2), "impact_pct": round(float(impact[i] / mean * 100), 1) if mean else 0.0})
    return {
        "title": "Key Drivers Identified (SHAP)",
        "description": f"What goes together with {metric}: {', '.join(t['feature'] for t in top)}. On rows it had not seen, the model explained {quality:.0%} of the differences.",
        "impact": f"Learned from {len(df):,} rows",
        "recommendation": "These columns go together with the number. That does not prove that they cause it.",
        "drivers": [f"{t['feature']} ({t['impact_value']:,.2f} on average)" for t in top],
        "contributions": top,
        "model_quality": round(quality, 2),
    }
