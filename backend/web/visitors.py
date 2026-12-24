"""The person behind a request."""

from typing import Annotated, Any

from fastapi import Depends, Request, Response

from ..container import Container
from ..core.problems import DatabaseProblem, Problem
from ..services.workspace import Workspace
from ..settings import Settings
from . import cookies
from .access import FULL, LOCKED, AccessPolicy
from .cookies import Seal
from .limits import Limit
from .problems import LoginNeeded, NotAllowed, TooMuch


class Reception:
    """Everything about visitors that lasts longer than one request."""

    CALCULATIONS_PER_QUESTION = 5  # they cost no AI, so more of them are fine

    def __init__(self, settings: Settings):
        self.settings = settings
        self.seal = Seal.from_settings(settings)
        self.policy = AccessPolicy(settings, self.seal)
        self.questions = Limit(settings.questions_per_hour, seconds=3600)
        self.calculations = Limit(settings.questions_per_hour * self.CALCULATIONS_PER_QUESTION, seconds=3600)
        self.logins = Limit(10, seconds=900)


class Visitor:
    def __init__(self, request: Request, reception: Reception, container: Container):
        self._request, self._reception = request, reception
        client = request.client.host if request.client else None
        self.session = reception.seal.open(request.cookies.get(cookies.NAME))
        self.is_new = cookies.NAME not in request.cookies
        self.access = reception.policy.level(self.session, client, request.headers)
        self.address = reception.policy.address(client, request.headers)
        self.workspace = Workspace(container.directory, self.access == FULL, list(self.session.databases), self.session.without_first)

    def describe(self) -> dict[str, Any]:
        return {"access": self.access, "can_connect": self.access == FULL, "password_needed": bool(self._reception.settings.password)}

    # ----- The cookie -----

    def save(self, response: Response) -> None:
        """Puts the session into the visitor's cookie. Raises DatabaseProblem when there is no room for one more."""
        self.session.databases, self.session.without_first = self.workspace.saved, self.workspace.without_first
        text = self._reception.seal.close(self.session)
        if len(text) > cookies.SPACE:
            raise DatabaseProblem("There is no room for another database. Please remove one first.")
        headers = self._request.headers
        secure = "https" in (self._request.url.scheme, headers.get("x-forwarded-proto"))
        elsewhere = self._reception.policy.is_allowed(headers.get("origin"))
        response.set_cookie(cookies.NAME, text, max_age=cookies.SECONDS, httponly=True, secure=secure or elsewhere, samesite="none" if elsewhere else "lax")

    def save_if_new(self, response: Response) -> None:
        """Answers may arrive in another order than they were asked for. Only a change may replace a cookie."""
        if self.is_new:
            self.save(response)

    def log_in(self, password: str) -> None:
        if not self._reception.settings.password:
            raise Problem("This server has no password, so there is nothing to log in to.")
        if not self._reception.logins.allow(self.address):
            raise TooMuch("Too many tries. Please wait 15 minutes.")
        if not self._reception.policy.is_right(password):
            raise LoginNeeded("This is not the right password.")
        self.session.login = self._reception.seal.mark(password)
        self.access = FULL

    def log_out(self) -> None:
        self.session.login = None

    # ----- Limits -----

    def count_question(self) -> None:
        self._count(self._reception.questions, "questions")

    def count_calculation(self) -> None:
        self._count(self._reception.calculations, "calculations")

    def _count(self, limit: Limit, what: str) -> None:
        if self.access == FULL and not self._reception.settings.password:
            return  # the owner, on their own computer
        if not limit.allow(self.session.id if self.access == FULL else self.address):
            raise TooMuch(f"That is enough for now: {limit.most} {what} per hour are possible here. Please come back later.")


# ============================================================
# Three doors, one behind the other
# ============================================================


def _container(request: Request) -> Container:
    return request.app.state.container


Services = Annotated[Container, Depends(_container)]


def anybody(request: Request, services: Services) -> Visitor:
    reception: Reception = request.app.state.reception
    if request.method != "GET" and not reception.policy.comes_from_our_page(request.headers):
        raise NotAllowed("This request comes from another website.")
    return Visitor(request, reception, services)


def visitor(who: Annotated[Visitor, Depends(anybody)]) -> Visitor:
    if who.access == LOCKED:
        raise LoginNeeded("Please log in first.")
    return who


def owner(who: Annotated[Visitor, Depends(visitor)]) -> Visitor:
    if who.access != FULL:
        raise NotAllowed("Here you can only use the demo shop. To connect your own databases, run the project on your computer, or set APP_PASSWORD on the server and log in.")
    return who


Anybody = Annotated[Visitor, Depends(anybody)]
Welcome = Annotated[Visitor, Depends(visitor)]
Owner = Annotated[Visitor, Depends(owner)]
