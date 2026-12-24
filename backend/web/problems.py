"""Which status code a problem gets. The core knows problems, and only the web knows numbers."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ..core.problems import NotFound, Problem
from ..services.workspace import FilesNeeded


class NotAllowed(Problem):
    """This visitor may not do that."""


class LoginNeeded(Problem):
    """Nobody has logged in yet, or the password was wrong."""


class TooMuch(Problem):
    """Enough for now."""


def status_of(problem: Problem) -> int:
    for kind, status in ((NotFound, 404), (LoginNeeded, 401), (NotAllowed, 403), (TooMuch, 429), (FilesNeeded, 410)):
        if isinstance(problem, kind):
            return status
    return {"security": 403, "connection": 503}.get(problem.kind, 400)


def answer_problems(app: FastAPI) -> None:
    @app.exception_handler(Problem)
    async def explain(_: Request, problem: Problem) -> JSONResponse:
        more = {"missing_files": problem.files} if isinstance(problem, FilesNeeded) else {}
        return JSONResponse({"detail": str(problem), **more}, status_of(problem))
