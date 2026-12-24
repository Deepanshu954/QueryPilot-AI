"""Who am I, and what may I do here?"""

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from ..visitors import Anybody

router = APIRouter()


class Login(BaseModel):
    password: str = Field(max_length=500)


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.get("/session")
def session(who: Anybody, response: Response) -> dict:
    """The page asks this first, so every later request already has a cookie."""
    who.save_if_new(response)
    return who.describe()


@router.post("/login")
def login(body: Login, who: Anybody, response: Response) -> dict:
    who.log_in(body.password)
    who.save(response)
    return who.describe()


@router.post("/logout")
def logout(who: Anybody, response: Response) -> dict:
    who.log_out()
    who.save(response)
    return {"status": "ok"}
