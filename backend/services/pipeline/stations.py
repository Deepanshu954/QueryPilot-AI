"""The seven stations. Each has one job, and gets what it needs for it from outside."""

import json
import logging
import re
from typing import Any, Optional

from ...core.analysis.analyst import Analyst
from ...core.briefing import Briefing
from ...core.data import SECONDS_PER_QUERY
from ...core.ideas import QuestionIdeas
from ...core.ports import LanguageModel
from ...core.problems import AiProblem, QueryFailed, Refused
from ...core.sql.columns import describe_columns
from ...core.sql.router import QueryRouter
from ..parts import study_part, table_part
from . import prompts
from .state import State
from .station import Station

log = logging.getLogger(__name__)

MAX_TRIES = 3


class FindTables(Station):
    """Which tables could the question be about? A greeting is answered here, without any AI."""

    name = "find_tables"

    GREETINGS = {
        "hi", "hello", "hey", "yo", "sup", "hi there", "hello there", "good morning", "good afternoon", "good evening",
        "how are you", "thanks", "thank you", "bye", "goodbye",
    }
    HELLO = "Hello! Ask me anything about your data, for example what sold best, how a number develops, or what to expect next month."

    def __init__(self, briefing: Briefing):
        self._briefing = briefing

    def says(self, state: State) -> str:
        return "Looking at the tables"

    def work(self, state: State) -> dict[str, Any]:
        # Only the whole message counts: “Hey show me revenue” is a question.
        if re.sub(r"[^\w\s]", "", state.question).strip().lower() in self.GREETINGS:
            return {"answer": self.HELLO, "understood": state.question}
        both = f"{state.previous.question} {state.question}" if state.previous else state.question
        return {"tables": self._briefing.describe(state.sources, both)}

    def shows(self, state: State) -> dict[str, Any]:
        return {"question": state.understood, "answer": state.answer} if state.answer else {}


class Understand(Station):
    """Is this a question about the data, and is it complete? Runs beside WriteSql, because nearly every message is one."""

    name = "understand"
    OFF_TOPIC = "This does not look like a question about the connected data. Please ask about the data."
    TOO_VAGUE = "I need a bit more to go on. Did you mean one of these?"

    def __init__(self, model: LanguageModel):
        self._model = model

    def says(self, state: State) -> str:
        return "Reading the question"

    def work(self, state: State) -> dict[str, Any]:
        reply = self._ask(state)
        suggestions = reply.get("suggestions")
        if reply.get("kind") == "other":
            return {"understood": state.question, "answer": str(reply.get("reason") or self.OFF_TOPIC)}
        if reply.get("kind") == "vague" and isinstance(suggestions, list) and suggestions:
            return {"understood": state.question, "suggestions": [str(s) for s in suggestions[:4]], "answer": self.TOO_VAGUE}
        # The user's own words are kept unless they only make sense together with the question before.
        complete = str(reply.get("question") or "").strip() if state.previous else ""
        return {"understood": complete or state.question}

    def _ask(self, state: State) -> dict[str, Any]:
        """The first JSON object in the reply, even when the AI wrote something around it. Without one, it is a data question."""
        try:
            reply = self._model.ask(prompts.understand(state.question, state.tables, state.previous))
            found = json.JSONDecoder().raw_decode(reply[max(reply.find("{"), 0):])[0]
        except (AiProblem, ValueError) as problem:
            log.info("Taken as a data question: %s", problem)
            return {}
        return found if isinstance(found, dict) else {}

    def shows(self, state: State) -> dict[str, Any]:
        return {"question": state.understood} | ({"answer": state.answer, "suggestions": state.suggestions} if state.answer else {})


class WriteSql(Station):
    """The AI writes a query, and says in plain words what it means."""

    name = "write_sql"
    CHARTS = ("line", "bars", "shares", "table")

    def __init__(self, model: LanguageModel):
        self._model = model

    def says(self, state: State) -> str:
        return "Writing the SQL" if state.tries == 0 else f"Writing the SQL again, try {state.tries + 1} of {MAX_TRIES}"

    def work(self, state: State) -> dict[str, Any]:
        failed = (state.sql or "", state.message) if state.problem else None
        tries = state.tries + 1
        try:
            reply = self._model.ask(prompts.write_sql(state.understood or state.question, state.tables, state.sources, state.previous, failed))
        except AiProblem as problem:
            return {"tries": tries, "sql": None, "problem": "ai", "message": str(problem)}
        return {"tries": tries, "problem": None, "message": "", **self._take_apart(reply)}

    @classmethod
    def _take_apart(cls, reply: str) -> dict[str, Any]:
        head, _, sql = reply.partition(prompts.DIVIDER)
        if not sql:
            head, sql = "", reply
        block = re.search(r"```(?:\w+)?\s*\n(.*?)```", sql, re.DOTALL)

        def line(name: str) -> Optional[str]:
            found = re.search(rf"^\W*{name}\W*:\W*(.+)$", head, re.MULTILINE | re.IGNORECASE)
            return found.group(1).strip(" *") if found else None

        plan = re.search(r"PLAN\W*:(.*?)(?=^\W*(?:DATABASE|CHART|MEANS)\W*:|\Z)", head, re.DOTALL | re.MULTILINE | re.IGNORECASE)
        chart = next((c for c in cls.CHARTS if (line("CHART") or "").lower().startswith(c)), None)
        return {
            "sql": (block.group(1) if block else sql).strip().rstrip(";").strip(),
            "meaning": line("MEANS"),
            "plan": (plan.group(1).strip(" *\n") or None) if plan else None,
            "named": line("DATABASE"),
            "chart": chart,
        }


class CheckSql(Station):
    """The guard decides whether the query may run, and on which database."""

    name = "check_sql"

    def __init__(self, router: QueryRouter):
        self._router = router

    def says(self, state: State) -> str:
        return "Checking the SQL"

    def work(self, state: State) -> dict[str, Any]:
        if state.problem:  # there is no SQL
            return {}
        try:
            return {"source": self._router.route(state.sql, state.sources, state.named), "problem": None}
        except Refused as refused:
            return {"source": None, "problem": refused.kind, "message": str(refused)}

    def shows(self, state: State) -> dict[str, Any]:
        if state.sql is None:
            return {}
        return {"sql": state.sql, "meaning": state.meaning, "plan": state.plan, "chart": state.chart, "database": state.source.name if state.source else None}


class RunQuery(Station):
    name = "run_query"

    def says(self, state: State) -> str:
        return f"Asking {state.source.name}"

    def work(self, state: State) -> dict[str, Any]:
        try:
            result = state.source.run(state.sql)
        except QueryFailed as failed:
            return {"problem": failed.kind, "message": str(failed)}
        return {"problem": None, "result": result, "columns": describe_columns(result, state.sql, state.source)}

    def shows(self, state: State) -> dict[str, Any]:
        if state.problem:
            return {}
        return {"result": table_part(state.result, state.columns)}


class Analyse(Station):
    """Everything that is calculated and needs no AI."""

    name = "analyse"
    FUTURE = re.compile(r"\b(forecast|predict|future|projection|outlook)", re.IGNORECASE)

    def __init__(self, analyst: Analyst, ideas: QuestionIdeas):
        self._analyst, self._ideas = analyst, ideas

    def says(self, state: State) -> str:
        return "Looking for what stands out"

    def work(self, state: State) -> dict[str, Any]:
        question = state.understood or state.question
        future = bool(self.FUTURE.search(question))
        study = self._analyst.study(state.result, state.sql, state.source, state.columns, with_forecast=future)
        try:
            ideas = self._ideas.after(question, state.sql, state.source)
        except Exception:  # an extra must never cost the answer
            log.exception("No ideas for the next question")
            ideas = []
        return {"study": study, "ideas": ideas}

    def shows(self, state: State) -> dict[str, Any]:
        return study_part(state.study, state.ideas)


class Summarise(Station):
    """The answer in words, or the reason why there is none."""

    name = "summarise"

    def __init__(self, model: LanguageModel):
        self._model = model

    def says(self, state: State) -> str:
        return "Writing the answer"

    def work(self, state: State) -> dict[str, Any]:
        if state.problem:
            return {"answer": self._explain(state)}
        count = len(state.result.rows)
        if count == 0:
            return {"answer": "The query worked, but no rows match this question."}
        try:
            answer = self._model.ask(prompts.summarise(state.understood, state.result, state.study.findings, state.study.forecast)).strip()
        except AiProblem as problem:
            log.warning("No summary: %s", problem)
            answer = ""
        return {"answer": answer or f"Here is the result: {'more than ' if state.result.more else ''}{count:,} row{'s' if count != 1 else ''}."}

    @staticmethod
    def _explain(state: State) -> str:
        name = f"“{state.source.name}”" if state.source else "The database"
        return {
            "ai": state.message,
            "security": f"I can only read data, so I did not run this. {state.message}",
            "timeout": f"The query took longer than {SECONDS_PER_QUERY:g} seconds and was stopped. Please ask for a shorter period of time or for fewer details.",
            "connection": f"{name} does not answer at the moment. Please try again later, or check the connection. The database said: {state.message}",
        }.get(state.problem, f"I could not write a working query for this question after {state.tries} tries. The last problem was: {state.message}")

    def shows(self, state: State) -> dict[str, Any]:
        return {"answer": state.answer, "problem": state.problem}
