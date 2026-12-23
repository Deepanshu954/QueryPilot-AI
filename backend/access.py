"""Who may do what.

- On your own computer, everything is open.
- With APP_PASSWORD in the settings, everybody has to log in first.
- Without a password, strangers can ask the demo shop and nothing else. They cannot connect a database,
  and they never see the one from the settings.

What belongs to a visitor, including the addresses of their databases, travels in an encrypted cookie.
The server stores no credentials, and no visitor sees the databases of another one.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from threading import Lock
from typing import Mapping, Optional
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken

SECRET_FILE = Path(__file__).resolve().parent / ".session_secret"
_fallback_secret = secrets.token_urlsafe(32)


# ============================================================
# The visitor's cookie
# ============================================================


@dataclass
class Session:
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    login: Optional[str] = None  # a mark that only the right password gives
    databases: list[dict[str, str]] = field(default_factory=list)  # name, kind and address
    without_first: bool = False  # the visitor removed the database everybody starts with


class Seal:
    """Encrypts a session into text and back. Text that was changed does not open."""

    def __init__(self, secret: bytes):
        self._key = hashlib.sha256(b"querypilot session " + secret).digest()
        self._box = Fernet(base64.urlsafe_b64encode(self._key))

    def close(self, session: Session) -> str:
        return self._box.encrypt(json.dumps(asdict(session)).encode()).decode()

    def open(self, text: Optional[str]) -> Session:
        try:
            return Session(**json.loads(self._box.decrypt((text or "").encode())))
        except (InvalidToken, ValueError, TypeError):
            return Session()

    def mark(self, password: str) -> str:
        return hmac.new(self._key, password.encode(), hashlib.sha256).hexdigest()


def seal_from_settings() -> Seal:
    """Uses SESSION_SECRET. Without it, a secret is made once and kept in a file only the owner can read.

    Only a hash of the secret is used as the key, so nothing about it can be read from a cookie.
    """
    secret = os.environ.get("SESSION_SECRET", "").strip()
    if not secret:
        try:
            if not SECRET_FILE.exists():
                with os.fdopen(os.open(SECRET_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
                    file.write(_fallback_secret)
            secret = SECRET_FILE.read_text().strip()
        except FileExistsError:
            secret = SECRET_FILE.read_text().strip()
        except OSError:  # Some hosts have a read-only disk. Then the other secrets of the server are the source.
            secret = "".join(os.environ.get(name, "") for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY"))
    return Seal((secret or _fallback_secret).encode())


# ============================================================
# Where does a visitor come from?
# ============================================================


def _names_this_computer(address: str) -> bool:
    return urlsplit(address if "://" in address else f"//{address}").hostname in ("localhost", "127.0.0.1", "::1")


def is_local(client: Optional[str], headers: Mapping[str, str]) -> bool:
    """True only for a direct visit from this computer. Every sign of a proxy or of another name says no."""
    if client not in ("127.0.0.1", "::1") or not _names_this_computer(headers.get("host", "")):
        return False
    if any(name in headers for name in ("x-forwarded-for", "x-forwarded-host", "x-real-ip", "forwarded", "via")):
        return False
    return _names_this_computer(headers["origin"]) if "origin" in headers else True


def visitor_address(client: Optional[str], headers: Mapping[str, str]) -> str:
    """The address limits are counted by. A visitor can invent most headers, so only the host's own one counts."""
    if os.environ.get("VERCEL"):
        return headers.get("x-vercel-forwarded-for", client or "?")
    return client or "?"


def access_of(session: Session, seal: Seal, client: Optional[str], headers: Mapping[str, str]) -> str:
    """ "full", "guest" (demo shop only) or "locked" (log in first)."""
    password = os.environ.get("APP_PASSWORD", "")
    if password:
        return "full" if session.login and hmac.compare_digest(session.login, seal.mark(password)) else "locked"
    return "full" if is_local(client, headers) else "guest"


def allowed_origins() -> list[str]:
    """Other websites that may use this API for their visitors. “*” would mean everybody, so it is ignored."""
    return [o.strip().rstrip("/") for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip() not in ("", "*")]


def comes_from_our_page(headers: Mapping[str, str]) -> bool:
    origin = headers.get("origin")
    if origin is None or origin in allowed_origins():
        return True
    return urlsplit(origin).netloc in (headers.get("host"), headers.get("x-forwarded-host"))


# ============================================================
# Limits
# ============================================================


class Limit:
    """At most so many actions per visitor in a stretch of time."""

    def __init__(self, seconds: float):
        self.seconds = seconds
        self._times: dict[str, deque[float]] = {}
        self._lock = Lock()

    def allow(self, visitor: str, most: int, now: Optional[float] = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            if len(self._times) >= 1000:
                self._times = {v: t for v, t in self._times.items() if t and t[-1] > now - self.seconds}
            times = self._times.setdefault(visitor, deque())
            while times and times[0] <= now - self.seconds:
                times.popleft()
            if len(times) >= most:
                return False
            times.append(now)
            return True
