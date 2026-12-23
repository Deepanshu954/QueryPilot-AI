"""Talks to the AI: Gemini first, with several models, and Groq as a reserve."""

import logging
import os
import re
import time
from typing import Any, Optional

log = logging.getLogger(__name__)

GEMINI_MODELS = ("gemini-flash-lite-latest", "gemini-3-flash-preview", "gemini-3.1-flash-lite", "gemini-flash-latest")
GROQ_MODEL = "llama-3.3-70b-versatile"
TEMPERATURE = 0.1  # nearly the same answer to the same question
SECONDS_PER_REPLY = 30
SECONDS_IN_ALL = 60
PAUSES = (1.0, 2.0)  # before a busy model is asked a second and a third time


class AiProblem(Exception):
    """The AI cannot answer. The message is meant for the user."""


def text_of(content: Any) -> str:
    """Replies arrive as text or as a list of blocks."""
    if isinstance(content, list):
        return "".join(str(part.get("text", "")) if isinstance(part, dict) else str(part) for part in content)
    return "" if content is None else str(content)


def _kind(error: Exception) -> str:
    """Sorts an error: "key" is final, "quota" needs another model, "busy" passes by itself."""
    words = f"{type(error).__name__} {error}"
    if re.search(r"API.?key|PERMISSION_DENIED|UNAUTHENTICATED|\b40[13]\b", words, re.IGNORECASE):
        return "key"
    if re.search(r"\b(429|404)\b|RESOURCE_EXHAUSTED|NOT_FOUND|rate.?limit", words, re.IGNORECASE):
        return "quota"
    if re.search(r"\b50[0234]\b|UNAVAILABLE|INTERNAL|DEADLINE|time.?out|connect", words, re.IGNORECASE):
        return "busy"
    return "other"


class Ai:
    def __init__(self) -> None:
        self._clients: dict[str, Any] = {}
        self._works: Optional[str] = None  # the model that answered last

    def ask(self, prompt: str) -> str:
        """One question, one reply. Raises AiProblem when nobody answers."""
        gemini, groq = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"), os.environ.get("GROQ_API_KEY")
        if os.environ.get("LLM_PROVIDER", "").strip().lower() == "groq":
            gemini = None
        if not gemini and not groq:
            raise AiProblem("No AI is set up. Put GEMINI_API_KEY or GROQ_API_KEY into the settings of the server.")

        problem = "busy"
        if gemini:
            reply, problem = self._ask_gemini(prompt, gemini)
            if reply is not None:
                return reply
        if groq:
            try:
                return self._ask_groq(prompt)
            except Exception as error:
                log.warning("Groq: %s", error)
                problem = _kind(error)
        raise AiProblem({
            "key": "The AI does not accept the key of this server. Please check GEMINI_API_KEY or GROQ_API_KEY.",
            "quota": "The AI has reached its limit for now. Please try again later.",
            "other": "The AI could not work with this question. Please ask it in other words.",
        }.get(problem, "The AI is busy at the moment. Please try again in a minute."))

    def _models(self) -> list[str]:
        first = [self._works, os.environ.get("GEMINI_MODEL", "").strip()]
        return list(dict.fromkeys(m for m in (*first, *GEMINI_MODELS) if m))

    def _ask_gemini(self, prompt: str, key: str) -> tuple[Optional[str], str]:
        """The reply, or None and the kind of the last problem."""
        from langchain_core.messages import HumanMessage
        from langchain_google_genai import ChatGoogleGenerativeAI

        kind = "busy"
        end = time.monotonic() + SECONDS_IN_ALL
        for position, model in enumerate(self._models()):
            name = f"{model} {hash(key)}"
            if name not in self._clients:
                self._clients[name] = ChatGoogleGenerativeAI(model=model, google_api_key=key, temperature=TEMPERATURE, max_retries=1, timeout=SECONDS_PER_REPLY)
            # The first model gets two more chances when it is busy, the others one each.
            for pause in (*PAUSES, None) if position == 0 else (None,):
                try:
                    reply = text_of(self._clients[name].invoke([HumanMessage(content=prompt)]).content)
                    self._works = model
                    return reply, ""
                except Exception as error:
                    kind = _kind(error)
                    log.warning("%s: %s", model, str(error).splitlines()[0][:200])
                    if kind in ("key", "other"):
                        return None, kind
                    if kind == "quota" or pause is None or time.monotonic() + pause > end:
                        break
                    time.sleep(pause)
            if time.monotonic() > end:
                break
        return None, kind

    def _ask_groq(self, prompt: str) -> str:
        from langchain_core.messages import HumanMessage
        from langchain_groq import ChatGroq

        if "groq" not in self._clients:
            self._clients["groq"] = ChatGroq(model=os.environ.get("GROQ_MODEL", GROQ_MODEL), temperature=TEMPERATURE, timeout=SECONDS_PER_REPLY, max_retries=1)
        return text_of(self._clients["groq"].invoke([HumanMessage(content=prompt)]).content)


ai = Ai()
