"""The API. Every request belongs to a visitor, and a visitor only reaches their own databases."""

import asyncio
import hmac
import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Annotated, Any, Callable, Optional

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from . import agent_graph, jobs
from .access import Limit, Session, access_of, allowed_origins, comes_from_our_page, seal_from_settings, visitor_address
from .analysis import NotPossible, drivers, forecast
from .data_sources import DataSource, OpenDatabases
from .database import MAX_ROWS_FOR_ANALYSIS, DatabaseProblem, QueryFailed, records, run_query
from .models import MAX_QUESTION, ChatResponse, ForecastResult
from .periods import finished_periods

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)

# One visitor's forecast keeps Python busy. Switching threads more often (the default is 5 ms) lets the queries
# of all others go on beside it: 1,200 rows from SQLite took 3 seconds before, and less than 0.1 now.
sys.setswitchinterval(0.0001)

COOKIE = "querypilot"
COOKIE_SECONDS = 30 * 24 * 3600
COOKIE_SPACE = 3900  # browsers drop a cookie above 4096 characters

app = FastAPI(title="QueryPilot AI")
databases = OpenDatabases()
running = jobs.Jobs()
questions = Limit(seconds=3600)
logins = Limit(seconds=900)


def reset() -> None:
    """Forgets everything that is only in memory, like a restart."""
    databases.close()
    running.clear()
    questions._times.clear()
    logins._times.clear()


def first_databases() -> tuple[list[DataSource], Optional[str]]:
    return databases.first()


class Cors(CORSMiddleware):
    def is_allowed_origin(self, origin: str) -> bool:
        return origin in allowed_origins()


app.add_middleware(Cors, allow_origins=(), allow_credentials=True, allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type"])


# ============================================================
# Visitors
# ============================================================


class Visitor:
    def __init__(self, request: Request):
        self.request = request
        self.seal = seal_from_settings()
        self.session: Session = self.seal.open(request.cookies.get(COOKIE))
        self.is_new = COOKIE not in request.cookies
        self.client = request.client.host if request.client else None
        self.access = access_of(self.session, self.seal, self.client, request.headers)
        self.address = visitor_address(self.client, request.headers)

    def save(self, response: Response) -> None:
        """Puts the session into the visitor's cookie."""
        secure = "https" in (self.request.url.scheme, self.request.headers.get("x-forwarded-proto"))
        elsewhere = self.request.headers.get("origin") in allowed_origins()
        response.set_cookie(COOKIE, self.seal.close(self.session), max_age=COOKIE_SECONDS, httponly=True, secure=secure or elsewhere, samesite="none" if elsewhere else "lax")

    def save_if_new(self, response: Response) -> None:
        """Answers may arrive in another order than they were asked for. Only a change may replace a cookie."""
        if self.is_new:
            self.save(response)

    def describe(self) -> dict:
        return {"access": self.access, "can_connect": self.access == "full", "password_needed": bool(os.environ.get("APP_PASSWORD"))}

    def sources(self) -> list[DataSource]:
        if self.access != "full":
            return [databases.demo()]
        first = [] if self.session.without_first and self.session.databases else first_databases()[0]
        return [*first, *(databases.open(d["name"], d["kind"], d["address"]) for d in self.session.databases)]

    def working_sources(self) -> list[DataSource]:
        sources = [s for s in self.sources() if s.engine]
        if not sources:
            raise HTTPException(409, "None of your databases answers at the moment.")
        return sources

    def count_question(self) -> None:
        most = int(os.environ.get("QUESTIONS_PER_HOUR") or 60)
        if self.access == "full" and not os.environ.get("APP_PASSWORD"):
            return  # the owner, on their own computer
        if not questions.allow(self.session.id if self.access == "full" else self.address, most):
            raise HTTPException(429, f"That is enough for now: {most} questions per hour are possible here. Please come back later.")


def anybody(request: Request) -> Visitor:
    if not comes_from_our_page(request.headers) and request.method != "GET":
        raise HTTPException(403, "This request comes from another website.")
    return Visitor(request)


def visitor(who: Annotated[Visitor, Depends(anybody)]) -> Visitor:
    if who.access == "locked":
        raise HTTPException(401, "Please log in first.")
    return who


def owner(who: Annotated[Visitor, Depends(visitor)]) -> Visitor:
    if who.access != "full":
        raise HTTPException(403, "Here you can only use the demo shop. To connect your own databases, run the project on your computer, or set APP_PASSWORD on the server and log in.")
    return who


api = APIRouter(prefix="/api")
Anybody, Welcome, Owner = Annotated[Visitor, Depends(anybody)], Annotated[Visitor, Depends(visitor)], Annotated[Visitor, Depends(owner)]


@api.get("/health")
def health() -> dict:
    return {"status": "ok", "message": "Analytics Copilot API is running."}


@api.get("/session")
def session(who: Anybody, response: Response) -> dict:
    """The page asks this first, so every later request already has a cookie."""
    who.save_if_new(response)
    return who.describe()


class Login(BaseModel):
    password: str = Field(max_length=500)


@api.post("/login")
def login(body: Login, who: Anybody, response: Response) -> dict:
    if not os.environ.get("APP_PASSWORD"):
        raise HTTPException(400, "This server has no password, so there is nothing to log in to.")
    if not logins.allow(who.address, 10):
        raise HTTPException(429, "Too many tries. Please wait 15 minutes.")
    if not hmac.compare_digest(body.password.encode(), os.environ["APP_PASSWORD"].encode()):
        raise HTTPException(401, "This is not the right password.")
    who.session.login = who.seal.mark(body.password)
    who.access = "full"
    who.save(response)
    return who.describe()


@api.post("/logout")
def logout(who: Anybody, response: Response) -> dict:
    who.session.login = None
    who.save(response)
    return {"status": "ok"}


# ============================================================
# Questions
# ============================================================


class Question(BaseModel):
    query: str = Field(min_length=1, max_length=MAX_QUESTION)
    previous: Optional[str] = Field(None, max_length=MAX_QUESTION)  # the question before, for follow-ups
    request_id: Optional[str] = Field(None, max_length=64)  # the same number means the same question

    @field_validator("query")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("The question is empty.")
        return value.strip()


def _job(body: Question, who: Visitor) -> jobs.Job:
    known = running.find(who.session.id, body.request_id)
    if known:
        return known
    who.count_question()
    sources = who.working_sources()
    return running.start(who.session.id, body.request_id, lambda notify, stop: agent_graph.answer(body.query, sources, previous=body.previous, notify=notify, stop=stop))


@api.post("/chat", response_model=ChatResponse)
async def chat(body: Question, who: Welcome, response: Response) -> Any:
    """The answer in one piece."""
    job = await run_in_threadpool(_job, body, who)
    who.save_if_new(response)
    async for event in job.listen():
        if event and event["type"] == "complete":
            return event["data"]
    raise HTTPException(500, "Something went wrong on the server. Please try again.")


@api.post("/chat/stream")
async def chat_stream(body: Question, who: Welcome) -> StreamingResponse:
    """The same answer, with a report from every station on the way."""
    job = await run_in_threadpool(_job, body, who)

    async def lines():
        async for event in job.listen():
            # A line that starts with a colon says nothing. It keeps the connection open.
            yield f"data: {json.dumps(event, default=str)}\n\n" if event else ": still working\n\n"

    response = StreamingResponse(lines(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    who.save_if_new(response)
    return response


# ============================================================
# Calculations on demand
# ============================================================


class Calculation(BaseModel):
    sql_query: str = Field(max_length=20_000)
    query: str = Field("", max_length=MAX_QUESTION)
    database: Optional[str] = None


async def _calculate(work: Callable, body: Calculation, who: Visitor) -> dict:
    def run() -> dict:
        source, problem, message = agent_graph.check_and_route(body.sql_query, who.working_sources(), body.database)
        if problem:
            raise HTTPException(403 if problem == "security" else 400, message)
        who.count_question()
        try:
            rows = run_query(source.engine, body.sql_query, most=MAX_ROWS_FOR_ANALYSIS).rows
            return work(finished_periods(rows, body.sql_query, source)[0])
        except (QueryFailed, NotPossible) as reason:
            raise HTTPException(400, str(reason)) from reason
        except HTTPException:
            raise
        except Exception as error:
            logging.getLogger(__name__).exception("A calculation failed")
            raise HTTPException(500, "This calculation did not work.") from error

    return await run_in_threadpool(run)


@api.post("/forecast", response_model=ForecastResult)
async def forecast_endpoint(body: Calculation, who: Welcome) -> dict:
    return await _calculate(forecast, body, who)


@api.post("/explain")
async def explain_endpoint(body: Calculation, who: Welcome) -> dict:
    return await _calculate(drivers, body, who)


# ============================================================
# Databases
# ============================================================


class NewDatabase(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    source_type: str = Field("", max_length=40)
    connection_string: str = Field(min_length=1, max_length=1000)

    @field_validator("name")
    @classmethod
    def one_line(cls, value: str) -> str:
        value = re.sub(r"\s+", " ", value.replace("/", " ").replace('"', "")).strip()
        if not value:
            raise ValueError("The database needs a name.")
        return value


@api.get("/sources")
def list_sources(who: Welcome, response: Response) -> dict:
    who.save_if_new(response)
    own = {d["name"] for d in who.session.databases}
    listed = [{"name": s.name, "kind": s.kind, "tables": sorted(s.tables), "problem": s.problem, "own": s.name in own} for s in who.sources()]
    return {"sources": listed, "notice": first_databases()[1] if who.access == "full" else None}


@api.post("/sources")
def add_source(body: NewDatabase, who: Owner, response: Response) -> dict:
    if body.name.lower() in {s.name.lower() for s in who.sources()}:
        raise HTTPException(400, f"There is already a database called “{body.name}”. Please choose another name.")
    try:
        source = databases.connect(body.name, body.source_type, body.connection_string)
    except DatabaseProblem as problem:
        raise HTTPException(400, str(problem)) from problem
    who.session.databases.append({"name": body.name, "kind": source.kind, "address": body.connection_string})
    if len(who.seal.close(who.session)) > COOKIE_SPACE:
        raise HTTPException(400, "There is no room for another database. Please remove one first.")
    who.save(response)
    return {"name": source.name, "kind": source.kind, "tables": sorted(source.tables), "columns": sum(len(t.columns) for t in source.tables.values())}


@api.delete("/sources/{name}")
def remove_source(name: str, who: Owner, response: Response) -> dict:
    if name not in {s.name for s in who.sources()}:
        raise HTTPException(404, "There is no database with this name.")
    own = [d for d in who.session.databases if d["name"] != name]
    if len(own) == len(who.session.databases):
        who.session.without_first = True
    who.session.databases = own
    who.session.without_first = who.session.without_first and bool(own)  # nobody is left without any database
    who.save(response)
    return {"status": "ok"}


@api.get("/preview")
def preview(who: Welcome, source: str, table: Optional[str] = None) -> dict:
    """The first rows of a table."""
    found = next((s for s in who.sources() if s.name == source), None)
    if not found:
        raise HTTPException(404, "There is no database with this name.")
    if not found.engine:
        raise HTTPException(503, found.problem or "This database does not answer.")
    tables = sorted(found.tables)
    table = table or tables[0]
    if table not in found.tables:
        raise HTTPException(404, "There is no table with this name.")
    try:
        result = run_query(found.engine, f"SELECT * FROM {found.engine.dialect.identifier_preparer.quote(table)}", most=100)
    except QueryFailed as failed:
        raise HTTPException(502, str(failed)) from failed
    return {"tables": tables, "table": table, "columns": list(result.rows.columns), "rows": records(result.rows), "cut": result.cut}


app.include_router(api)

# When the page is built, one server delivers both.
_page = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if _page.exists():
    from fastapi.staticfiles import StaticFiles

    app.mount("/", StaticFiles(directory=_page, html=True), name="page")
