"""What can be calculated without any AI."""

from dataclasses import asdict
from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..visitors import Services, Welcome

router = APIRouter()


class Query(BaseModel):
    sql: str = Field(max_length=20_000)
    database: Optional[str] = Field(None, max_length=200)


@router.post("/sql")
def run_sql(body: Query, who: Welcome, services: Services) -> dict:
    """A query of the visitor's own. The guard checks it like one from the AI."""
    who.count_calculation()
    return services.calculations.run(body.sql, who.workspace.working(), body.database)


@router.post("/forecast")
def forecast(body: Query, who: Welcome, services: Services) -> dict:
    who.count_calculation()
    return asdict(services.calculations.forecast(body.sql, who.workspace.working(), body.database))


@router.post("/drivers")
def drivers(body: Query, who: Welcome, services: Services) -> dict:
    who.count_calculation()
    return asdict(services.calculations.drivers(body.sql, who.workspace.working(), body.database))
