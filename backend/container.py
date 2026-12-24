"""Builds every part of the program once, and hands the parts to each other.

This is the only place that knows which class stands behind which interface. To replace one, for example the
AI in a test, nothing else has to change.
"""

from typing import Optional

from .adapters.ai.factory import language_model
from .adapters.databases.connector import Connector
from .adapters.databases.files import CsvFile, FileShelf
from .adapters.databases.pool import SourcePool
from .adapters.search.fallback import WithReserve
from .adapters.search.meaning import MeaningSearch
from .adapters.search.words import WordSearch
from .core.analysis.analyst import Analyst
from .core.briefing import Briefing
from .core.ideas import QuestionIdeas
from .core.ports import LanguageModel
from .core.sql.guard import SqlGuard
from .core.sql.router import QueryRouter
from .services.calculations import Calculations
from .services.pipeline.pipeline import QuestionPipeline
from .services.questions import Questions
from .settings import Settings


class Container:
    def __init__(self, settings: Settings, model: Optional[LanguageModel] = None):
        self.settings = settings
        search = WithReserve(MeaningSearch(), WordSearch())
        self.files = FileShelf()
        self.connector = Connector([*Connector.STANDARD, CsvFile(self.files)])
        self.directory = SourcePool(self.connector, settings, on_change=search.forget)

        router, analyst, self.ideas = QueryRouter(SqlGuard()), Analyst(), QuestionIdeas()
        pipeline = QuestionPipeline(model or language_model(settings), Briefing(search), router, analyst, self.ideas)
        self.questions = Questions(pipeline)
        self.calculations = Calculations(router, analyst, self.ideas)

    def close(self) -> None:
        self.directory.close()
