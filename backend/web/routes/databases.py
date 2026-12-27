"""The visitor's own list of databases."""

import re
from dataclasses import asdict
from typing import Optional

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field, field_validator

from ...core.data import DataSource
from ...services.parts import table_part
from ...services.workspace import Workspace
from ..visitors import Owner, Services, Welcome

router = APIRouter(prefix="/databases")
COLUMNS_IN_THE_LIST = 3000  # a database with more of them is listed by its tables only


class NewDatabase(BaseModel):
    """Either an address, or the single fields of a form."""

    name: str = Field(min_length=1, max_length=80)
    kind: str = Field("", max_length=40)
    address: str = Field("", max_length=1000)
    fields: dict[str, str] = Field(default_factory=dict, max_length=10)

    @field_validator("name")
    @classmethod
    def one_line(cls, value: str) -> str:
        value = re.sub(r"\s+", " ", value.replace("/", " ").replace('"', "")).strip()
        if not value:
            raise ValueError("The database needs a name.")
        return value


def _describe(source: DataSource, workspace: Workspace) -> dict:
    tables = [source.tables[name] for name in sorted(source.tables)]
    with_columns = sum(len(t.columns) for t in tables) <= COLUMNS_IN_THE_LIST
    listed = [{"name": t.name, "about": t.about, "columns": [asdict(c) for c in t.columns] if with_columns else []} for t in tables]
    file = {"mark": workspace.file_of(source.name), "missing": source.missing_file} if workspace.file_of(source.name) else None
    return {"name": source.name, "kind": source.kind, "own": workspace.is_own(source.name), "problem": source.problem, "file": file, "tables": listed}


@router.get("")
def list_databases(who: Welcome, services: Services, response: Response) -> dict:
    """Everything the start page needs."""
    who.save_if_new(response)
    sources = who.workspace.sources()
    return {
        "databases": [_describe(s, who.workspace) for s in sources],
        "ideas": [asdict(idea) for idea in services.ideas.starters([s for s in sources if s.answers])],
        "kinds": services.connector.kinds(),
        "notice": who.workspace.notice,
    }


@router.post("")
def add_database(body: NewDatabase, who: Owner, services: Services, response: Response) -> dict:
    address = body.address.strip() or services.connector.address(body.kind, body.fields)
    source = who.workspace.connect(body.name, body.kind, address)
    who.save(response)
    return {"name": source.name, "kind": source.kind, "tables": sorted(source.tables), "columns": sum(len(t.columns) for t in source.tables.values())}


@router.delete("/{name}")
def remove_database(name: str, who: Welcome, response: Response) -> dict:
    who.workspace.remove(name)
    who.save(response)
    return {"status": "ok"}


@router.get("/{name}/tables/{table:path}")
def look_into_table(name: str, table: str, who: Welcome) -> dict:
    """The first rows of a table, and how many there are."""
    look = who.workspace.look_into(name, table)
    return {**table_part(look.result, look.columns), "count": look.count}
