"""What all stations have in common."""

from abc import ABC, abstractmethod
from dataclasses import replace
from typing import Any

from langchain_core.runnables import RunnableConfig

from ...core.problems import Abandoned
from .state import State, Talk


class Station(ABC):
    """One step on the way. A subclass says what it does; when and how it reports is decided here, once for all."""

    name: str

    @abstractmethod
    def says(self, state: State) -> str:
        """What the page shows while this station works."""

    @abstractmethod
    def work(self, state: State) -> dict[str, Any]:
        """Its part of the record."""

    def shows(self, state: State) -> dict[str, Any]:
        """What the page can show as soon as this station is done. The record already contains its work."""
        return {}

    def __call__(self, state: State, config: RunnableConfig) -> dict[str, Any]:
        talk: Talk = config["configurable"]["talk"]
        if state.answer is not None:  # a station beside this one has already ended the matter
            return {}
        if talk.stop():
            raise Abandoned()
        talk.notify({"type": "step", "station": self.name, "text": self.says(state)})
        done = self.work(state)
        part = self.shows(replace(state, **done))
        if part:
            talk.notify({"type": "part", "data": part})
        return done
