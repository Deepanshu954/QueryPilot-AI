"""Finds the single records behind a table of totals."""

from typing import Optional

import sqlglot
from sqlglot import exp

from ..data import SqlLanguage


def records_behind(sql: str, language: SqlLanguage) -> Optional[tuple[str, str]]:
    """For “revenue by region”: a query for all those sales, with the same filters, and the column that was added up."""
    try:
        tree = sqlglot.parse_one(sql, read=language.grammar)
    except sqlglot.errors.SqlglotError:
        return None
    if not isinstance(tree, exp.Select) or tree.find(exp.CTE, exp.Subquery, exp.Window):
        return None
    added = next((part.find(exp.Column) for item in tree.expressions for part in item.find_all(exp.Sum, exp.Avg)), None)
    if added is None:
        return None

    query = tree.copy()
    for part in ("group", "order", "limit", "offset", "having", "distinct"):
        query.set(part, None)
    query.set("expressions", [exp.Star()])
    return query.sql(dialect=language.grammar), added.name
