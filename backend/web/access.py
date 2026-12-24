"""Who may do what.

- On your own computer, everything is open.
- With APP_PASSWORD in the settings, everybody has to log in first.
- Without a password, strangers can ask the demo shop and nothing else. They cannot connect a database,
  and they never see the one from the settings.
"""

import hmac
from typing import Mapping, Optional
from urllib.parse import urlsplit

from ..settings import Settings
from .cookies import Seal, Session

FULL, GUEST, LOCKED = "full", "guest", "locked"


class AccessPolicy:
    def __init__(self, settings: Settings, seal: Seal):
        self._settings, self._seal = settings, seal

    def level(self, session: Session, client: Optional[str], headers: Mapping[str, str]) -> str:
        password = self._settings.password
        if password:
            return FULL if session.login and hmac.compare_digest(session.login, self._seal.mark(password)) else LOCKED
        return FULL if self.is_local(client, headers) else GUEST

    def is_right(self, password: str) -> bool:
        return hmac.compare_digest(password.encode(), self._settings.password.encode())

    @classmethod
    def is_local(cls, client: Optional[str], headers: Mapping[str, str]) -> bool:
        """True only for a direct visit from this computer. Every sign of a proxy or of another name says no."""
        if client not in ("127.0.0.1", "::1") or not cls._names_this_computer(headers.get("host", "")):
            return False
        if any(name in headers for name in ("x-forwarded-for", "x-forwarded-host", "x-real-ip", "forwarded", "via")):
            return False
        return cls._names_this_computer(headers["origin"]) if "origin" in headers else True

    @staticmethod
    def _names_this_computer(address: str) -> bool:
        return urlsplit(address if "://" in address else f"//{address}").hostname in ("localhost", "127.0.0.1", "::1")

    def address(self, client: Optional[str], headers: Mapping[str, str]) -> str:
        """The address limits are counted by. A visitor can invent most headers, so only the host's own one counts."""
        if self._settings.on_vercel:
            return headers.get("x-vercel-forwarded-for", client or "?")
        return client or "?"

    def comes_from_our_page(self, headers: Mapping[str, str]) -> bool:
        origin = headers.get("origin")
        if origin is None or self.is_allowed(origin):
            return True
        return urlsplit(origin).netloc in (headers.get("host"), headers.get("x-forwarded-host"))

    def is_allowed(self, origin: Optional[str]) -> bool:
        """Other websites that may use this API for their visitors."""
        return origin in self._settings.allowed_origins
