"""What the columns of a result mean, read from the SQL and from the descriptions of the tables.

The page needs this to add up sums and counts but never averages, and to show a unit only where one is known.
"""

import re
from typing import Any, Optional

import numpy as np
import pandas as pd
import sqlglot
from sqlglot import exp

from .analysis import _ID_WORDS, _as_times, _name_words
from .data_sources import DataSource
from .sql_guard import sqlglot_dialect

# A sum stays a sum inside these.
_WRAPPERS = (exp.Alias, exp.Paren, exp.Round, exp.Coalesce, exp.Cast)
_NOT_ADDITIVE_WORDS = {"avg", "average", "mean", "median", "price", "rate", "ratio", "percent", "percentage", "pct", "share", "min", "max", "rank", "score", "temperature", "age"}


def _projections(tree: Optional[exp.Expression]) -> dict[str, exp.Expression]:
    """The expression behind every column of a statement, followed into inner queries."""
    if tree is None:
        return {}
    select = tree.find(exp.Select)
    if select is None:
        return {}
    inner: dict[str, exp.Expression] = {}
    for query in [*tree.find_all(exp.CTE), *tree.find_all(exp.Subquery)]:
        for name, expression in _projections(query.this).items():
            inner.setdefault(name, expression)
    found = {}
    for item in select.expressions:
        expression = item.this if isinstance(item, exp.Alias) else item
        if isinstance(expression, exp.Column):
            expression = inner.get(expression.name.lower(), expression)
        found[item.alias_or_name.lower()] = expression
    return found


def _adds_up(name: str, expression: Optional[exp.Expression]) -> bool:
    while isinstance(expression, _WRAPPERS):
        expression = expression.this
    if isinstance(expression, exp.Sum):
        return True
    if isinstance(expression, exp.Count):
        return expression.find(exp.Distinct) is None
    if expression is None or isinstance(expression, exp.Column):  # a plain value: only its name can tell
        return not set(_name_words(name)) & _NOT_ADDITIVE_WORDS
    return False


def _unit(expression: Optional[exp.Expression], source: DataSource) -> Optional[str]:
    """A dollar sign, but only when the description of the column speaks of dollars."""
    if expression is None or expression.find(exp.Count, exp.Div):
        return None
    about = {c.name.lower(): c.about for t in source.tables.values() for c in t.columns}
    texts = [about.get(column.name.lower(), "") for column in expression.find_all(exp.Column) if not column.find_ancestor(exp.If, exp.Case)]
    return "$" if any(re.search(r"dollar|\bUSD\b", text, re.IGNORECASE) for text in texts) else None


def describe_columns(rows: pd.DataFrame, sql: str, source: DataSource, cut: bool) -> list[dict[str, Any]]:
    """For every column: its kind, whether it adds up, its unit, and the total where a total makes sense."""
    try:
        tree = sqlglot.parse_one(sql, read=sqlglot_dialect(source.dialect))
    except sqlglot.errors.SqlglotError:
        tree = None
    expressions = _projections(tree)
    grouped = bool(tree and tree.find(exp.Group, exp.AggFunc))

    out = []
    for name in rows.columns:
        expression = expressions.get(str(name).lower())
        column = rows[name]
        number = pd.api.types.is_numeric_dtype(column) and not pd.api.types.is_bool_dtype(column)
        words = _name_words(name)
        kind = "text"
        if _as_times(column) is not None:
            kind = "time"
        elif number:
            counted = expression is not None and expression.find(exp.AggFunc) is not None
            kind = "id" if words and words[-1] in _ID_WORDS and not counted else "number"
        adds_up = kind == "number" and _adds_up(name, expression)
        total = None
        if kind == "number" and not cut and column.notna().any():
            if len(rows) == 1:
                total = column.iloc[0]
            elif grouped and adds_up:
                total = column.sum()
        out.append({"name": str(name), "kind": kind, "adds_up": adds_up, "unit": _unit(expression, source) if kind == "number" else None, "total": total.item() if isinstance(total, np.generic) else total})
    return out
