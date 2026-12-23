"""Decides whether a statement written by the AI may touch a database.

The text is taken apart with sqlglot, and the checks look at the pieces. Words inside quotation marks
are data, not commands. This is the first of two locks: database.py also opens every connection
read-only and with a time limit.
"""

import re
from dataclasses import dataclass, field
from typing import Optional

import sqlglot
from sqlglot import exp

# SQLAlchemy and sqlglot use different names for some databases.
DIALECTS = {"postgresql": "postgres", "mariadb": "mysql", "mssql": "tsql"}

# Statements and clauses that change or lock something, wherever they appear.
_CHANGES = tuple(
    getattr(exp, name)
    for name in (
        "Insert", "Update", "Delete", "Merge", "Create", "Drop", "Alter", "TruncateTable", "Grant", "Revoke",
        "Copy", "Command", "Set", "SessionParameter", "Parameter", "Pragma", "Attach", "Detach", "Use", "Kill", "Into", "Lock",
    )
    if hasattr(exp, name)
)

# Functions that wait, lock, count up, or reach files, settings and other servers.
_UNSAFE_FUNCTIONS = re.compile(
    r"""^(
        pg_(?!typeof$).* | lo_.* | dblink.* | nextval | setval | currval | lastval | txid_.* | inet_.* | set_config | current_setting | .*_to_xml.*
        | sleep | benchmark | load_file | last_insert_id | get_lock | release_.*lock.* | is_.*_lock | master_pos_wait | sys_.*
        | load_extension | readfile | writefile | edit | fts3_tokenizer
        | openrowset | opendatasource | openquery | xp_.* | sp_.*
    )$""",
    re.IGNORECASE | re.VERBOSE,
)


@dataclass
class CheckedSql:
    """What the guard found. `problem` is None, "security", "function", "schema" or "syntax"."""

    problem: Optional[str] = None
    message: str = ""
    tables: set[str] = field(default_factory=set)


def sqlglot_dialect(name: Optional[str]) -> Optional[str]:
    """The name sqlglot uses for a SQLAlchemy dialect."""
    return DIALECTS.get(name.lower(), name.lower()) if name else None


def _function_name(node: exp.Expression) -> Optional[str]:
    if isinstance(node, exp.Anonymous):
        return node.name  # without quotation marks: "pg_sleep"(9) is pg_sleep(9)
    return node.sql_name() if isinstance(node, exp.Func) and type(node) is not exp.Func else None


def _has_running_comment(sql: str, dialect: Optional[str]) -> bool:
    """MySQL and MariaDB run what stands inside /*! … */ and /*M! … */. Everywhere else it is a comment."""
    return any(re.match(r"\s*M?!", comment) for token in sqlglot.tokenize(sql, read=dialect) for comment in token.comments)


def check_sql(sql: str, dialect: Optional[str], known_tables: Optional[set[str]]) -> CheckedSql:
    """Checks one statement. With known_tables=None, any table name is accepted."""
    if not sql or not sql.strip():
        return CheckedSql("syntax", "There is no SQL.")
    try:
        statements = [s for s in sqlglot.parse(sql, read=sqlglot_dialect(dialect)) if s is not None and not isinstance(s, exp.Semicolon)]
        if _has_running_comment(sql, sqlglot_dialect(dialect)):
            return CheckedSql("security", "Comments that a database would run are not allowed.")
    except sqlglot.errors.SqlglotError as error:
        return CheckedSql("syntax", f"The SQL cannot be read: {re.sub(r' but got <Token.*', '', str(error).splitlines()[0])}")

    if len(statements) != 1:
        return CheckedSql("security", "Only one statement is allowed.")
    tree = statements[0]
    if not isinstance(tree, exp.Query):  # SELECT, UNION, EXCEPT, INTERSECT, or one of them in brackets
        return CheckedSql("security", f"Only reading is allowed. This statement is {type(tree).__name__.upper()}.")

    for node in tree.walk():
        if isinstance(node, _CHANGES):
            return CheckedSql("security", f"Only reading is allowed. This statement contains {type(node).__name__.upper()}.")
        name = _function_name(node)
        if name and _UNSAFE_FUNCTIONS.match(name):
            return CheckedSql("function", f"The function {name} is not allowed. It can do more than read a table.")

    temporary = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    tables = {t.name.lower() for t in tree.find_all(exp.Table) if t.name} - temporary
    if known_tables is not None:
        unknown = tables - {t.lower() for t in known_tables}
        if unknown:
            return CheckedSql("schema", f"There is no table called {', '.join(sorted(unknown))}. Available tables: {', '.join(sorted(known_tables))}.", tables)
    return CheckedSql(tables=tables)
