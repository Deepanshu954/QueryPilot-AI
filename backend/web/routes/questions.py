"""Asking a question. The answer arrives piece by piece."""

import json
from typing import Optional

from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from ...services.jobs import Job
from ...services.pipeline.state import Previous
from ..visitors import Services, Welcome

router = APIRouter()
LONGEST = 2000  # characters


class Before(BaseModel):
    question: str = Field(max_length=LONGEST)
    sql: Optional[str] = Field(None, max_length=20_000)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=LONGEST)
    previous: Optional[Before] = None  # for follow-ups such as “and by month?”
    request_id: Optional[str] = Field(None, max_length=64)  # the same number means the same question

    @field_validator("question")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("The question is empty.")
        return value.strip()


@router.post("/questions")
async def ask(body: Question, who: Welcome, services: Services) -> StreamingResponse:
    """Events, one per line: `step` when a station begins, `part` for a piece of the answer, then `done` or `error`."""

    def job() -> Job:
        running = services.questions.find(who.session.id, body.request_id)
        if running:
            return running
        who.count_question()
        previous = Previous(body.previous.question, body.previous.sql) if body.previous else None
        return services.questions.start(who.session.id, body.request_id, body.question, who.workspace.working(), previous)

    started = await run_in_threadpool(job)

    async def lines():
        async for event in started.listen():
            # A line that starts with a colon says nothing. It keeps the connection open.
            yield f"data: {json.dumps(event, default=str)}\n\n" if event else ": still working\n\n"

    response = StreamingResponse(lines(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    who.save_if_new(response)
    return response
