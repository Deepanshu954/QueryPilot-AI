"""Connects the stations with LangGraph.

    find_tables ─┬─> understand ─┬─> check_sql ─> run_query ─> analyse ─> summarise ─> END
                 └─> write_sql ──┘      │  │           │                      ^
                        ^               │  └───────────┼── cannot be cured ───┘
                        └───────────────┴──────────────┘
                              wrong SQL, up to 3 tries

A greeting ends after the first station, and a question that is too vague after the second.
"""

from typing import Any, Callable, Optional, Sequence, Union

from langgraph.graph import END, StateGraph

from ...core.analysis.analyst import Analyst
from ...core.briefing import Briefing
from ...core.data import DataSource
from ...core.ideas import QuestionIdeas
from ...core.ports import LanguageModel
from ...core.sql.router import QueryRouter
from .state import Previous, State, Talk
from .station import Station
from .stations import MAX_TRIES, Analyse, CheckSql, FindTables, RunQuery, Summarise, Understand, WriteSql


class QuestionPipeline:
    def __init__(self, model: LanguageModel, briefing: Briefing, router: QueryRouter, analyst: Analyst, ideas: QuestionIdeas):
        stations: Sequence[Station] = (
            FindTables(briefing),
            Understand(model),
            WriteSql(model),
            CheckSql(router),
            RunQuery(),
            Analyse(analyst, ideas),
            Summarise(model),
        )
        self._graph = self._connect(stations)

    @classmethod
    def _connect(cls, stations: Sequence[Station]) -> Any:
        graph = StateGraph(State)
        for station in stations:
            graph.add_node(station.name, station)
        graph.set_entry_point("find_tables")
        graph.add_conditional_edges("find_tables", cls._after_the_tables, ["understand", "write_sql", END])
        graph.add_edge("understand", "check_sql")
        graph.add_edge("write_sql", "check_sql")
        graph.add_conditional_edges("check_sql", cls._if_good("run_query"), ["run_query", "write_sql", "summarise", END])
        graph.add_conditional_edges("run_query", cls._if_good("analyse"), ["analyse", "write_sql", "summarise", END])
        graph.add_edge("analyse", "summarise")
        graph.add_edge("summarise", END)
        return graph.compile()

    @staticmethod
    def _after_the_tables(state: State) -> Union[str, list[str]]:
        return END if state.answer is not None else ["understand", "write_sql"]  # side by side

    @staticmethod
    def _if_good(following: str) -> Callable[[State], str]:
        """On to the next station, back to the AI, or straight to the end."""

        def choose(state: State) -> str:
            if state.answer is not None:
                return END
            if state.problem is None:
                return following
            return "write_sql" if state.problem == "sql" and state.tries < MAX_TRIES else "summarise"

        return choose

    def run(self, question: str, sources: Sequence[DataSource], notify: Callable[[dict], None], stop: Callable[[], bool] = lambda: False, previous: Optional[Previous] = None) -> None:
        """Takes one question through all stations. Everything it finds goes to `notify`, piece by piece.

        Raises Abandoned as soon as `stop` says that nobody waits any more.
        """
        state = {"question": question, "sources": list(sources), "previous": previous}
        self._graph.invoke(state, {"configurable": {"talk": Talk(notify, stop)}, "recursion_limit": 40})
