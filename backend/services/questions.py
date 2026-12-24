"""Asking a question: finds the one that is already running, or starts a new one."""

from typing import Optional, Sequence

from ..core.data import DataSource
from .jobs import Job, Jobs
from .pipeline.pipeline import QuestionPipeline
from .pipeline.state import Previous


class Questions:
    def __init__(self, pipeline: QuestionPipeline, jobs: Optional[Jobs] = None):
        self._pipeline, self._jobs = pipeline, jobs or Jobs()

    def find(self, visitor: str, request_id: Optional[str]) -> Optional[Job]:
        """The same number from the same visitor means the same question."""
        return self._jobs.find(visitor, request_id)

    def start(self, visitor: str, request_id: Optional[str], question: str, sources: Sequence[DataSource], previous: Optional[Previous] = None) -> Job:
        return self._jobs.start(visitor, request_id, lambda notify, stop: self._pipeline.run(question, sources, notify, stop, previous))
