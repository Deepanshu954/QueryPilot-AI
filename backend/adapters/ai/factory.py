"""Puts the models together, as the settings want it."""

from ...core.ports import LanguageModel
from ...settings import Settings
from .chain import FirstToAnswer, NoModel, Patient
from .models import GeminiModel, GroqModel

GEMINI_MODELS = ("gemini-flash-lite-latest", "gemini-3-flash-preview", "gemini-3.1-flash-lite", "gemini-flash-latest")


def language_model(settings: Settings) -> LanguageModel:
    """Gemini with several models, and Groq as the reserve. With only one of the two keys, that one works alone."""
    models: list[LanguageModel] = []
    if settings.gemini_key and not settings.groq_only:
        names = list(dict.fromkeys(name for name in (settings.gemini_model, *GEMINI_MODELS) if name))
        first, *others = (GeminiModel(name, settings.gemini_key) for name in names)
        # A key that is wrong for one model is wrong for all of them.
        models.append(FirstToAnswer([Patient(first), *others], final={"key", "other"}))
    if settings.groq_key:
        models.append(GroqModel(settings.groq_model, settings.groq_key))
    return FirstToAnswer(models) if models else NoModel()
