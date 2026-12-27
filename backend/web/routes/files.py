"""A CSV file of the visitor's own. Guests may do this too: nobody else can reach the file."""

from pathlib import PurePath
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from fastapi.concurrency import run_in_threadpool

from ...core.problems import DatabaseProblem
from ..visitors import Services, Welcome

router = APIRouter()
LARGEST = 4 * 1024 * 1024
MOST_TO_READ = 40 * 1024 * 1024


@router.post("/files")
async def add_file(request: Request, response: Response, who: Welcome, services: Services, name: Annotated[str, Query(min_length=1, max_length=200)]) -> dict:
    """The file itself is the body of the request. Sending the same file again brings it back when a server has lost it."""
    who.count_calculation()
    data, size = bytearray(), 0
    async for part in request.stream():  # to the end: a sender that is not done yet would never hear the answer
        size += len(part)
        if size <= LARGEST:
            data += part
        if size > MOST_TO_READ:
            break
    if size > LARGEST:
        raise DatabaseProblem("This file is larger than 4 MB.")

    def add() -> dict:
        address = services.files.put(name, bytes(data))
        source = who.workspace.add_file(PurePath(name.replace("/", " ").replace('"', "")).stem.strip()[:60] or "My file", address)
        table = next(iter(source.tables.values()))
        rows = int(source.run(f"SELECT COUNT(*) AS n FROM {table.name}").rows["n"][0])
        return {"name": source.name, "kind": source.kind, "tables": [table.name], "columns": len(table.columns), "rows": rows, "file": who.workspace.file_of(source.name)}

    reply = await run_in_threadpool(add)
    who.save(response)
    return reply
