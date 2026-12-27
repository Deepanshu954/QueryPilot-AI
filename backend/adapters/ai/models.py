"""Google's Gemini and Groq, reached through LangChain."""

import contextlib
import logging
import re
from typing import Any, Optional

from ...core.libraries import load
from ...core.ports import LanguageModel
from ...core.problems import AiProblem

log = logging.getLogger(__name__)

TEMPERATURE = 0.1  # nearly the same answer to the same question
SECONDS_PER_REPLY = 20

MESSAGES = {
    "key": "The AI does not accept the key of this server. Please check GEMINI_API_KEY or GROQ_API_KEY.",
    "quota": "The AI has reached its limit for now. Please try again later.",
    "busy": "The AI is busy at the moment. Please try again in a minute.",
    "slow": "The AI does not answer at the moment. Please try again in a minute.",
    "other": "The AI could not work with this question. Please ask it in other words.",
}


def problem_from(error: Exception) -> AiProblem:
    """Sorts an error: "key" is final, "quota" and "slow" need another model, and "busy" passes by itself."""
    words = f"{type(error).__name__} {error}"
    kind = "other"
    if re.search(r"API.?key|PERMISSION_DENIED|UNAUTHENTICATED|\b40[13]\b", words, re.IGNORECASE):
        kind = "key"
    elif re.search(r"\b(429|404)\b|RESOURCE_EXHAUSTED|NOT_FOUND|rate.?limit", words, re.IGNORECASE):
        kind = "quota"
    elif re.search(r"\b504\b|DEADLINE|timed? ?out", words, re.IGNORECASE):
        kind = "slow"
    elif re.search(r"\b50[023]\b|UNAVAILABLE|INTERNAL|connect", words, re.IGNORECASE):
        kind = "busy"
    return AiProblem(MESSAGES[kind], kind)


class LangChainModel(LanguageModel):
    """What all models from LangChain have in common. A subclass only says how its client is made."""

    def __init__(self, name: str, key: str):
        self._name, self._key = name, key
        self._client: Optional[Any] = None

    def _connect(self) -> Any:
        raise NotImplementedError

    def prepare(self) -> None:
        """The library is large. Loaded early, it does not keep the first question waiting."""
        with contextlib.suppress(Exception):  # the first question will meet the same problem, and explain it
            self._client = self._client or self._connect()

    def ask(self, prompt: str) -> str:
        try:
            self._client = self._client or self._connect()
            return self.text_of(self._client.invoke(prompt).content)
        except Exception as error:
            log.warning("%s: %s", self._name, str(error).splitlines()[0][:200] if str(error) else type(error).__name__)
            raise problem_from(error) from error

    @staticmethod
    def text_of(content: Any) -> str:
        """Replies arrive as text or as a list of blocks."""
        if isinstance(content, list):
            return "".join(str(part.get("text", "")) if isinstance(part, dict) else str(part) for part in content)
        return "" if content is None else str(content)


class GeminiModel(LangChainModel):
    def _connect(self) -> Any:
        return load("langchain_google_genai").ChatGoogleGenerativeAI(model=self._name, google_api_key=self._key, temperature=TEMPERATURE, max_retries=1, timeout=SECONDS_PER_REPLY)


class GroqModel(LangChainModel):
    def _connect(self) -> Any:
        return load("langchain_groq").ChatGroq(model=self._name, api_key=self._key, temperature=TEMPERATURE, max_retries=1, timeout=SECONDS_PER_REPLY)
