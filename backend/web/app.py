"""Puts the web part together."""

from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from ..container import Container
from .problems import answer_problems
from .routes import calculations, databases, files, questions, session
from .visitors import Reception

PAGE = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def create_app(container: Container) -> FastAPI:
    app = FastAPI(title="QueryPilot AI")
    app.state.container = container
    app.state.reception = Reception(container.settings)
    app.add_middleware(CORSMiddleware, allow_origins=container.settings.allowed_origins, allow_credentials=True, allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type"])
    answer_problems(app)

    api = APIRouter(prefix="/api")
    for part in (session, questions, calculations, databases, files):
        api.include_router(part.router)
    app.include_router(api)

    if PAGE.exists():  # when the page is built, one server delivers both
        app.mount("/", StaticFiles(directory=PAGE, html=True), name="page")
    return app
