"""Combinations of models that are models themselves, so they can be put together like bricks."""

import time
from typing import Callable, Container, Optional, Sequence

from ...core.ports import LanguageModel
from ...core.problems import AiProblem


class Patient(LanguageModel):
    """Asks a busy model again after a short pause. Being busy is the one problem that goes away by itself."""

    PAUSES = (1.0, 2.0)  # seconds before the second and the third time

    def __init__(self, model: LanguageModel, sleep: Callable[[float], None] = time.sleep):
        self._model, self._sleep = model, sleep

    def ask(self, prompt: str) -> str:
        for pause in self.PAUSES:
            try:
                return self._model.ask(prompt)
            except AiProblem as problem:
                if problem.kind != "busy":
                    raise
                self._sleep(pause)
        return self._model.ask(prompt)

    def prepare(self) -> None:
        self._model.prepare()


class FirstToAnswer(LanguageModel):
    """Asks one model after the other until one answers. For a minute, that one is asked first."""

    REMEMBERS = 60.0  # seconds; a limit per minute is over by then, and the first model is the quickest

    def __init__(self, models: Sequence[LanguageModel], final: Container[str] = (), seconds: float = 60.0, clock: Callable[[], float] = time.monotonic):
        """After a problem of a `final` kind, the others are not asked: they would fail in the same way."""
        self._models = list(models)
        self._final, self._seconds, self._clock = final, seconds, clock
        self._works: tuple[Optional[LanguageModel], float] = (None, 0.0)  # which one, and until when it comes first

    def ask(self, prompt: str) -> str:
        now = self._clock()
        end = now + self._seconds
        works, until = self._works
        first = works if now < until else None
        last: Optional[AiProblem] = None
        for model in sorted(self._models, key=lambda m: m is not first):
            if last and self._clock() > end:
                break
            try:
                reply = model.ask(prompt)
            except AiProblem as problem:
                last = problem
                if problem.kind in self._final:
                    break
            else:
                if model is not first:  # only a change starts the minute, or it would never end
                    self._works = (model, self._clock() + self.REMEMBERS)
                return reply
        raise last or AiProblem("No AI is set up.", "missing")

    def prepare(self) -> None:
        self._models[0].prepare()  # the others are hardly ever needed


class NoModel(LanguageModel):
    """Stands in when there is no key, so the rest of the program needs no special case."""

    def ask(self, prompt: str) -> str:
        raise AiProblem("No AI is set up. Put GEMINI_API_KEY or GROQ_API_KEY into the settings of the server.", "missing")
