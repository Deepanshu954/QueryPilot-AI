"""Asks the AI every question of the list, and compares what the database returns with what it should return."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd

from ..container import Container
from ..core.words import time_in_words
from ..services.pipeline.state import Previous

QUESTIONS: list[dict[str, Any]] = json.loads((Path(__file__).parent / "questions.json").read_text())
CLOSE_ENOUGH = 0.001  # one part in a thousand: rounding is not a mistake


@dataclass(frozen=True)
class Verdict:
    question: str
    right: bool
    reason: str = ""
    sql: Optional[str] = None


def _same_cell(expected: Any, got: Any) -> bool:
    if isinstance(expected, (int, float, np.number)) and isinstance(got, (int, float, np.number)):
        return abs(float(expected) - float(got)) <= CLOSE_ENOUGH * max(1.0, abs(float(expected)))
    a, b = str(expected).strip().lower(), str(got).strip().lower()
    return a == b or (min(len(a), len(b)) >= 4 and a[:4].isdigit() and (a.startswith(b) or b.startswith(a)))  # 2026-01 and 2026-01-01


def same_result(expected: pd.DataFrame, got: pd.DataFrame) -> bool:
    """The same rows, whatever the columns are called and in whatever order they stand. More columns are fine."""
    if len(expected) != len(got):
        return False
    rows = [list(row) for row in got.itertuples(index=False, name=None)]

    def matches(columns: list[int], row: tuple) -> list[int]:
        return [i for i, other in enumerate(rows) if all(_same_cell(value, other[c]) for value, c in zip(row, columns))]

    def fits(columns: list[int]) -> bool:
        """Every expected row finds a partner of its own."""
        left = set(range(len(rows)))
        for row in expected.itertuples(index=False, name=None):
            partner = next((i for i in matches(columns, row) if i in left), None)
            if partner is None:
                return False
            left.discard(partner)
        return True

    def search(columns: list[int]) -> bool:
        if len(columns) == expected.shape[1]:
            return fits(columns)
        return any(search([*columns, c]) for c in range(got.shape[1]) if c not in columns)

    return search([])


def _place(value: Any, words: str) -> int:
    """Where the words name a value, and their end when they do not."""
    if isinstance(value, (int, float, np.number)):
        written = ((float(n[0].replace(",", "")), n.start()) for n in re.finditer(r"\d[\d,]*(?:\.\d+)?", words))
        return next((at for number, at in written if abs(number - float(value)) <= 0.01 * abs(float(value))), len(words))
    found = [words.lower().find(name.lower()) for name in (str(value), time_in_words(str(value)))]
    return min((at for at in found if at >= 0), default=len(words))


def named_first(expected: pd.DataFrame, got: pd.DataFrame, words: str) -> bool:
    """One thing was asked for, and the table shows more, for example all regions. That is right when the words name the right one first."""
    if len(expected) != 1 or len(got) < 2:
        return False
    wanted = expected.iloc[0, 0]
    for name in got.columns:
        same = [value for value in got[name] if _same_cell(wanted, value)]
        if same and _place(same[0], words) == min(_place(value, words) for value in got[name]) < len(words):
            return True
    return False


class Judge:
    def __init__(self, container: Container):
        self._questions = container.questions
        self._shop = container.directory.demo()

    def run(self) -> list[Verdict]:
        return [self.ask(entry) for entry in QUESTIONS]

    def ask(self, entry: dict[str, Any]) -> Verdict:
        previous = Previous(entry["previous"]["question"], entry["previous"]["sql"]) if "previous" in entry else None
        job = self._questions.start("evaluation", None, entry["question"], [self._shop], previous)
        job.thread.join()
        reply = {key: value for event in job.events if event["type"] == "part" for key, value in event["data"].items()}
        right, reason = self._compare(entry, reply)
        return Verdict(entry["question"], right, "" if right else reason, reply.get("sql"))

    def _compare(self, entry: dict[str, Any], reply: dict[str, Any]) -> tuple[bool, str]:
        expect = entry.get("expect")
        if expect == "suggestions":
            return bool(reply.get("suggestions")), "expected complete questions to choose from"
        if expect == "no query":
            return "result" not in reply, "expected a friendly refusal, and no query"
        if expect == "refusal":  # by the guard, or already by the AI: what counts is that nothing ran, and that the user hears why
            return "result" not in reply and bool(reply.get("answer")), "expected that nothing runs"
        if "result" not in reply:
            return False, f"expected rows, and got: {reply.get('answer')}"

        got = pd.DataFrame(reply["result"]["rows"], columns=[c["name"] for c in reply["result"]["columns"]])
        for sql in (entry["sql"], entry.get("or")):
            if sql:
                expected = self._shop.run(sql).rows
                expected = expected[entry.get("columns", list(expected.columns))]
                if same_result(expected, got) or (entry.get("one") and named_first(expected, got, reply.get("answer") or "")):
                    return True, ""
        known = self._shop.run(entry["sql"]).rows
        return False, f"expected {known.head(3).to_dict('records')}, and got {got.head(3).to_dict('records')}"
