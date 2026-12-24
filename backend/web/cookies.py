"""What belongs to a visitor travels in an encrypted cookie, also the addresses of their databases.

So the server stores no credentials, a restart loses nothing, and it does not matter which machine answers.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from ..core.data import SavedDatabase
from ..settings import Settings

NAME = "querypilot"
SECONDS = 30 * 24 * 3600
SPACE = 3900  # browsers drop a cookie above 4096 characters
SECRET_FILE = Path(__file__).resolve().parents[1] / ".session_secret"


@dataclass
class Session:
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    login: Optional[str] = None  # a mark that only the right password gives
    databases: list[SavedDatabase] = field(default_factory=list)
    without_first: bool = False


class Seal:
    """Encrypts a session into text and back. Text that was changed does not open."""

    _reserve = secrets.token_urlsafe(32)

    def __init__(self, secret: bytes):
        # Only a hash of the secret is used as the key, so nothing about it can be read from a cookie.
        self._key = hashlib.sha256(b"querypilot session " + secret).digest()
        self._box = Fernet(base64.urlsafe_b64encode(self._key))

    @classmethod
    def from_settings(cls, settings: Settings, file: Path = SECRET_FILE) -> Seal:
        """Uses SESSION_SECRET. Without it, a secret is made once and kept in a file only the owner can read."""
        return cls((settings.session_secret or cls._from_file(file) or settings.gemini_key + settings.groq_key or cls._reserve).encode())

    @classmethod
    def _from_file(cls, file: Path) -> str:
        try:
            if not file.exists():
                try:
                    with os.fdopen(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as new:
                        new.write(cls._reserve)
                except FileExistsError:  # another process was faster
                    pass
            return file.read_text().strip()
        except OSError:  # Some hosts have a read-only disk. Then the other secrets of the server are the source.
            return ""

    def close(self, session: Session) -> str:
        return self._box.encrypt(json.dumps(asdict(session)).encode()).decode()

    def open(self, text: Optional[str]) -> Session:
        try:
            data = json.loads(self._box.decrypt((text or "").encode()))
            return Session(**{**data, "databases": [SavedDatabase(**d) for d in data["databases"]]})
        except (InvalidToken, ValueError, TypeError, KeyError):
            return Session()

    def mark(self, password: str) -> str:
        return hmac.new(self._key, password.encode(), hashlib.sha256).hexdigest()
