"""Turns the rows of a result into values that can travel to a page as JSON."""

import json
from typing import Any

import pandas as pd

LARGEST_EXACT_NUMBER = 2**53  # a browser would change the last digits of anything longer


def cell(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return [cell(v) for v in value]
    if isinstance(value, dict):
        return {str(k): cell(v) for k, v in value.items()}
    if value is None or pd.isna(value):
        return None
    if hasattr(value, "item"):  # a numpy number
        value = value.item()
    if isinstance(value, float) and value in (float("inf"), float("-inf")):
        return None
    if isinstance(value, int) and abs(value) > LARGEST_EXACT_NUMBER:
        return str(value)
    if isinstance(value, (bytes, memoryview)):
        return f"{len(bytes(value)):,} bytes"
    if isinstance(value, (bool, int, float, str)):
        return value
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def shortened(value: Any, most: int) -> Any:
    """A text of at most so many letters. Everything else stays as it is."""
    text = value if isinstance(value, str) else json.dumps(value) if isinstance(value, (list, dict)) else ""
    return value if len(text) <= most else f"{text[:most]}…"


def column_cells(column: pd.Series) -> list[Any]:
    """All values of one column. Dates without a time stay dates."""
    if pd.api.types.is_datetime64_any_dtype(column) and (column.dropna() == column.dropna().dt.normalize()).all():
        column = column.dt.strftime("%Y-%m-%d")
    return [cell(value) for value in column]


def cells(rows: pd.DataFrame) -> list[list[Any]]:
    """One list per row, in the order of the columns."""
    return [list(row) for row in zip(*(column_cells(rows[name]) for name in rows.columns))]
