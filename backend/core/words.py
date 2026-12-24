"""Numbers, dates and lists as a person would write them in a sentence."""

import re
from datetime import date
from math import floor, log10
from typing import Optional, Sequence


def amount(value: float, unit: Optional[str] = None) -> str:
    """1953480.4 becomes 1,953,480. Small numbers keep what matters of them."""
    size = abs(value)
    digits = 0 if size >= 1000 or value == int(value) else 2 if size >= 1 else 3
    text = f"{size:,.{digits}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return f"{'-' if value < 0 else ''}{unit or ''}{text}"


def about(value: float, unit: Optional[str] = None) -> str:
    """An estimate must not look exact, so only three digits count: 1543210 becomes 1,540,000."""
    return amount(round(value, 2 - floor(log10(abs(value)))) if value else 0, unit)


def time_in_words(label: str, whole_months: bool = False) -> str:
    """2026-03 becomes March 2026. What is not a date stays as it is."""
    found = re.fullmatch(r"(\d{4})-(\d{2})(?:-(\d{2}))?(?:[T ].*)?", str(label))
    if not found:
        return str(label)
    year, month, day = found.groups()
    try:
        moment = date(int(year), int(month), int(day or 1))
    except ValueError:
        return str(label)
    return f"{moment:%B %Y}" if day is None or whole_months else f"{moment.day} {moment:%B %Y}"


def listed(words: Sequence[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
