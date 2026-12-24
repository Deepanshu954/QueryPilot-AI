"""Every setting of the server, read in one place. `.env.example` explains them."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Mapping

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    # The AI
    gemini_key: str = ""
    gemini_model: str = ""  # asked first, before the usual ones
    groq_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    groq_only: bool = False

    # The database everybody starts with: one address, or its single parts
    database_url: str = ""
    database_parts: Mapping[str, str] = field(default_factory=dict)

    # Visitors
    password: str = ""
    session_secret: str = ""
    questions_per_hour: int = 60
    allowed_origins: tuple[str, ...] = ()
    on_vercel: bool = False

    @classmethod
    def load(cls) -> Settings:
        """From the environment, and from the file .env next to it."""
        load_dotenv()
        return cls.read(os.environ)

    @classmethod
    def read(cls, environment: Mapping[str, str]) -> Settings:
        def text(name: str, default: str = "") -> str:
            return environment.get(name, "").strip() or default

        parts = {"host": text("DB_HOST"), "user": text("DB_USER"), "database": text("DB_NAME")}
        return cls(
            gemini_key=text("GEMINI_API_KEY") or text("GOOGLE_API_KEY"),
            gemini_model=text("GEMINI_MODEL"),
            groq_key=text("GROQ_API_KEY"),
            groq_model=text("GROQ_MODEL", cls.groq_model),
            groq_only=text("LLM_PROVIDER").lower() == "groq",
            database_url=text("DATABASE_URL"),
            database_parts={**parts, "kind": text("DB_DIALECT", "postgresql"), "port": text("DB_PORT"), "password": environment.get("DB_PASS", "")} if all(parts.values()) else {},
            password=environment.get("APP_PASSWORD", ""),
            session_secret=text("SESSION_SECRET"),
            questions_per_hour=int(text("QUESTIONS_PER_HOUR", "60")),
            # “*” would mean everybody, so it is ignored.
            allowed_origins=tuple(o.strip().rstrip("/") for o in text("ALLOWED_ORIGINS").split(",") if o.strip() not in ("", "*")),
            on_vercel=bool(text("VERCEL")),
        )
