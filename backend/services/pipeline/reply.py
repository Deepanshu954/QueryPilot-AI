"""Reads what the AI has written. It is asked for one form, and answers in many."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

CHARTS = ("line", "bars", "shares", "table")

# A line with nothing but the word SQL and signs around it: "---SQL---", "### SQL", "SQL:" or "```sql".
_DIVIDER = re.compile(r"^[^\w\n]*SQL[^\w\n]*$", re.MULTILINE | re.IGNORECASE)
_LABEL = re.compile(r"^[^\w\n]*(MEANS|PLAN|DATABASE|CHART)\b[^\w\n]*?(?::[ \t*_]*|$)", re.MULTILINE | re.IGNORECASE)
_BLOCK = re.compile(r"```\w*[ \t]*\n(.*?)```", re.DOTALL)
_BEGINNING = re.compile(r"^\s*(?:SELECT|WITH)\b", re.MULTILINE | re.IGNORECASE)
# "This query calculates the revenue": the page has said so already. With a second verb the sentence needs its beginning.
_VERBS = r"(?:calculates|computes|shows|displays|returns|lists|finds|gets|fetches|retrieves|selects|provides)"
_INTRODUCTION = re.compile(rf"^(?:this(?: sql)?(?: query| statement)?|the(?: sql)? (?:query|statement)) {_VERBS} (?!.*\band (?:then )?{_VERBS}\b)", re.IGNORECASE)


@dataclass(frozen=True)
class WrittenQuery:
    sql: str
    meaning: Optional[str] = None  # what it calculates, in plain words
    plan: Optional[str] = None
    database: Optional[str] = None  # the one the AI wants to ask
    chart: Optional[str] = None  # what the AI would draw

    @classmethod
    def read(cls, reply: str) -> WrittenQuery:
        words, sql = cls._cut(reply)
        found = cls._sections(words)
        chart = next((c for c in CHARTS if (found.get("chart") or "").lower().startswith(c)), None)
        meaning = _INTRODUCTION.sub("", found.get("means", ""))
        return cls(sql, meaning[:1].upper() + meaning[1:] or None, found.get("plan"), found.get("database"), chart)

    @staticmethod
    def _cut(reply: str) -> tuple[str, str]:
        """The words before the query, and the query."""
        divider = _DIVIDER.search(reply)
        block = _BLOCK.search(reply, divider.end() if divider else 0)
        if block:
            start, sql = divider.start() if divider else block.start(), block[1]
        elif divider:
            start, sql = divider.start(), reply[divider.end():].split("```")[0]
        else:
            beginning = _BEGINNING.search(reply)
            start = beginning.start() if beginning else 0
            sql = reply[start:]
        return reply[:start], sql.strip().rstrip(";").strip()

    @staticmethod
    def _sections(words: str) -> dict[str, str]:
        """What stands behind each label, up to the next one."""
        labels = list(_LABEL.finditer(words))
        ends = [label.start() for label in labels[1:]] + [len(words)]
        texts = {label[1].lower(): words[label.end():end].strip(' *`"\n') for label, end in zip(labels, ends)}
        return {name: text for name, text in texts.items() if text}
