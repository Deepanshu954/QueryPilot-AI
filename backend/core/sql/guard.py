"""Decides whether a statement written by the AI may touch a database.

The text is taken apart with sqlglot, and each rule looks at the pieces. Words inside quotation marks are data,
not commands. This is the first of two locks: every connection is also opened read-only and with a time limit.
"""

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Iterable, Optional, Sequence

import sqlglot
from sqlglot import exp

from ..data import SqlLanguage
from ..problems import Refused


@dataclass(frozen=True)
class Statement:
    """One statement, taken apart."""

    text: str
    tree: exp.Expression
    tables: frozenset[str]  # in small letters, without the names that WITH gives


class Rule(ABC):
    """One reason to say no. A new reason is a new class, and nothing else has to change."""

    @abstractmethod
    def objection(self, statement: Statement) -> Optional[Refused]: ...


class OnlyQueries(Rule):
    """SELECT, UNION, EXCEPT, INTERSECT, or one of them in brackets."""

    def objection(self, statement: Statement) -> Optional[Refused]:
        if isinstance(statement.tree, exp.Query):
            return None
        if isinstance(statement.tree, (exp.Condition, exp.Alias)):  # just a word or a calculation
            return Refused("This is not a query. It should begin with SELECT or WITH.", "sql")
        return Refused(f"Only reading is allowed. This statement is {type(statement.tree).__name__.upper()}.", "security")


class NothingThatChanges(Rule):
    """No command that changes, copies or locks something, wherever it hides in the statement."""

    COMMANDS = tuple(
        getattr(exp, name)
        for name in (
            "Insert", "Update", "Delete", "Merge", "Create", "Drop", "Alter", "TruncateTable", "Grant", "Revoke", "Copy", "Command",
            "Set", "SessionParameter", "Parameter", "Pragma", "Attach", "Detach", "Use", "Kill", "Into", "Lock",
        )
        if hasattr(exp, name)
    )

    def objection(self, statement: Statement) -> Optional[Refused]:
        found = next(statement.tree.find_all(*self.COMMANDS), None)
        return Refused(f"Only reading is allowed. This statement contains {type(found).__name__.upper()}.", "security") if found else None


class HarmlessFunctions(Rule):
    """No function that waits, locks, counts up, or reaches files, settings and other servers."""

    UNSAFE = re.compile(
        r"""^(
            pg_(?!typeof$).* | lo_.* | dblink.* | nextval | setval | currval | lastval | txid_.* | inet_.* | set_config | current_setting | .*_to_xml.*
            | sleep | benchmark | load_file | last_insert_id | get_lock | release_.*lock.* | is_.*_lock | master_pos_wait | sys_.*
            | load_extension | readfile | writefile | edit | fts3_tokenizer | pragma_.*
            | openrowset | opendatasource | openquery | xp_.* | sp_.*
        )$""",
        re.IGNORECASE | re.VERBOSE,
    )

    def objection(self, statement: Statement) -> Optional[Refused]:
        for function in statement.tree.find_all(exp.Func):
            name = self._name(function)
            if name and self.UNSAFE.match(name):
                return Refused(f"The function {name} is not allowed. It can do more than read a table.", "sql")
        return None

    @staticmethod
    def _name(function: exp.Func) -> Optional[str]:
        if isinstance(function, exp.Anonymous):
            return function.name  # without quotation marks: "pg_sleep"(9) is pg_sleep(9)
        return function.sql_name() if type(function) is not exp.Func else None


class SqlGuard:
    """Asks every rule in turn. The first objection counts."""

    STANDARD: Sequence[Rule] = (OnlyQueries(), NothingThatChanges(), HarmlessFunctions())

    def __init__(self, rules: Sequence[Rule] = STANDARD):
        self._rules = rules

    def check(self, sql: Optional[str], language: SqlLanguage, known_tables: Optional[Iterable[str]] = None) -> Statement:
        """The statement, taken apart. Raises Refused. Without `known_tables`, any table name is accepted."""
        statement = self._read(sql or "", language)
        for rule in self._rules:
            objection = rule.objection(statement)
            if objection:
                raise objection
        if known_tables is not None:
            self._check_tables(statement, list(known_tables))
        return statement

    def _read(self, sql: str, language: SqlLanguage) -> Statement:
        if not sql.strip():
            raise Refused("There is no SQL.", "sql")
        try:
            trees = [t for t in sqlglot.parse(sql, read=language.grammar) if t is not None and not isinstance(t, exp.Semicolon)]
            runs_comments = self._has_running_comment(sql, language)
        except sqlglot.errors.SqlglotError as error:
            reason = re.sub(r" but got <Token.*", "", str(error).splitlines()[0])
            raise Refused(f"The SQL cannot be read: {reason}", "sql") from error
        if runs_comments:
            raise Refused("Comments that a database would run are not allowed.", "security")
        if len(trees) != 1:
            raise Refused("Only one statement is allowed.", "security")
        tree = trees[0]
        temporary = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
        return Statement(sql, tree, frozenset({t.name.lower() for t in tree.find_all(exp.Table) if t.name} - temporary))

    @staticmethod
    def _has_running_comment(sql: str, language: SqlLanguage) -> bool:
        """MySQL and MariaDB run what stands inside /*! … */ and /*M! … */. Everywhere else it is a comment."""
        return any(re.match(r"\s*M?!", comment) for token in sqlglot.tokenize(sql, read=language.grammar) for comment in token.comments)

    @staticmethod
    def _check_tables(statement: Statement, known: list[str]) -> None:
        unknown = statement.tables - {name.lower() for name in known}
        if unknown:
            raise Refused(f"There is no table called {', '.join(sorted(unknown))}. Available tables: {', '.join(sorted(known))}.", "sql")
