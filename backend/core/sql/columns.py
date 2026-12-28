"""What the columns of a result mean, read from the SQL and from the descriptions of the tables.

The page needs this to add up sums and counts but never averages, and to show a unit only where one is known.
"""

import re
from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd
import sqlglot
from sqlglot import exp

from ..analysis.reading import as_times, is_id, name_words
from ..data import DataSource, QueryResult

# A sum stays a sum inside these.
_WRAPPERS = (exp.Alias, exp.Paren, exp.Round, exp.Coalesce, exp.Cast)
NOT_ADDITIVE = {"avg", "average", "mean", "median", "price", "rate", "ratio", "percent", "percentage", "pct", "share", "min", "max", "rank", "score", "temperature", "age"}


@dataclass(frozen=True)
class ColumnInfo:
    """What a page needs to know to show a column well."""

    name: str
    kind: str  # "number", "time", "id" or "text"
    adds_up: bool  # a sum or a count does, an average does not
    unit: Optional[str] = None
    total: Optional[float] = None


def describe_columns(result: QueryResult, sql: str, source: DataSource) -> list[ColumnInfo]:
    """For every column: its kind, whether it adds up, its unit, and the total where a total makes sense."""
    tree = _parsed(sql, source)
    expressions = _projections(tree)
    if tree is not None and tree.find(exp.Star) and not tree.find(exp.AggFunc):  # SELECT *: every column is itself
        expressions = {str(name).lower(): exp.column(str(name)) for name in result.rows.columns} | expressions
    grouped = bool(tree and tree.find(exp.Group, exp.AggFunc))
    return [_describe(result.rows[name], expressions.get(str(name).lower()), source, grouped, result.more) for name in result.rows.columns]


def lists_records(sql: str, source: DataSource) -> bool:
    """Whether a query only fetches single records, such as the five largest sales, and calculates nothing from them."""
    tree = _parsed(sql, source)
    return isinstance(tree, exp.Query) and tree.find(exp.Group, exp.AggFunc, exp.Distinct) is None


def _parsed(sql: str, source: DataSource) -> Optional[exp.Expression]:
    try:
        return sqlglot.parse_one(sql, read=source.language.grammar)
    except sqlglot.errors.SqlglotError:
        return None


def _describe(column: pd.Series, expression: Optional[exp.Expression], source: DataSource, grouped: bool, more: bool) -> ColumnInfo:
    name = str(column.name)
    kind = "text"
    if as_times(column) is not None:
        kind = "time"
    elif pd.api.types.is_numeric_dtype(column) and not pd.api.types.is_bool_dtype(column):
        counted = expression is not None and expression.find(exp.AggFunc) is not None
        kind = "id" if is_id(name) and not counted else "number"
    if kind != "number":
        return ColumnInfo(name, kind, False)

    adds_up, total = _adds_up(name, expression), None
    if not more and column.notna().any():
        if len(column) == 1:
            total = column.iloc[0]
        elif grouped and adds_up:
            total = column.sum()
    return ColumnInfo(name, kind, adds_up, _unit(expression, source), total.item() if isinstance(total, np.generic) else total)


def _projections(tree: Optional[exp.Expression]) -> dict[str, exp.Expression]:
    """The expression behind every column of a statement, followed into inner queries."""
    select = tree.find(exp.Select) if tree is not None else None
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
        return not set(name_words(name)) & NOT_ADDITIVE
    return False


def _unit(expression: Optional[exp.Expression], source: DataSource) -> Optional[str]:
    """A dollar sign, but only when the description of the column speaks of dollars."""
    if expression is None or expression.find(exp.Count, exp.Div):
        return None
    about = {c.name.lower(): c.about for t in source.tables.values() for c in t.columns}
    texts = [about.get(column.name.lower(), "") for column in expression.find_all(exp.Column) if not column.find_ancestor(exp.If, exp.Case)]
    return "$" if any(re.search(r"dollar|\bUSD\b", text, re.IGNORECASE) for text in texts) else None
