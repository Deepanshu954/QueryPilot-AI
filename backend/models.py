"""What goes in, what comes out, and what is carried from station to station."""

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

MAX_QUESTION = 2000  # characters


class Insight(BaseModel):
    title: str
    description: str
    impact: Optional[str] = None
    recommendation: Optional[str] = None


class ForecastResult(BaseModel):
    expected_value: str
    expected_number: float
    horizon: str
    confidence_interval: str
    model_used: str
    drivers: list[str]
    forecast_data: dict[str, Any] = Field(default_factory=dict)


class ColumnInfo(BaseModel):
    """What the page needs to know to show a column well."""

    name: str
    kind: str  # "number", "time", "id" or "text"
    adds_up: bool  # a sum or a count does, an average does not
    unit: Optional[str] = None
    total: Optional[float] = None


class DashboardChart(BaseModel):
    id: str
    type: str  # "line", "bar", "pie" or "metric"
    title: str
    data_source_col_x: Optional[str] = None
    data_source_col_y: str


class DashboardConfig(BaseModel):
    title: str
    charts: list[DashboardChart]


class ChatResponse(BaseModel):
    """The whole answer to one question, as the page gets it."""

    answer: str
    problem: Optional[str] = None  # why there is no real answer: "ai", "security", "sql", "timeout" or "connection"
    question: str  # as it was understood: the page sends it along with a follow-up
    generated_sql: Optional[str] = None
    sql_ran: bool = False
    database: Optional[str] = None
    execution_plan: Optional[str] = None
    query_results: Optional[list[dict[str, Any]]] = None
    columns: list[ColumnInfo] = Field(default_factory=list)
    cut: bool = False  # the database had more rows than are shown
    dashboard: Optional[DashboardConfig] = None
    insights: list[Insight] = Field(default_factory=list)
    forecast: Optional[ForecastResult] = None
    has_forecast_potential: bool = False
    has_explainability_potential: bool = False
    clarification_questions: Optional[list[str]] = None
    business_context: Optional[list[dict[str, str]]] = None
    agent_timeline: list[str] = Field(default_factory=list)


class AgentState(BaseModel):
    """One question on its way through the graph. Every station reads it and fills in its part."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    query: str
    previous: Optional[str] = None  # the question before, for follow-ups
    sources: list[Any] = Field(default_factory=list)  # the databases this question may use

    intent: str = "data_query"
    clarified_query: str = ""
    schema_context: str = ""

    query_plan: Optional[str] = None
    sql_query: Optional[str] = None
    named_database: Optional[str] = None  # the one the AI chose
    source: Optional[Any] = None  # the one that is used
    tries: int = 0
    problem: Optional[str] = None  # "ai", "security", "sql", "timeout" or "connection"
    problem_message: str = ""

    rows: Optional[Any] = None  # a pandas DataFrame
    query_results: Optional[list[dict[str, Any]]] = None
    columns: list[dict[str, Any]] = Field(default_factory=list)
    cut: bool = False

    insights: list[dict[str, Any]] = Field(default_factory=list)
    dashboard: Optional[dict[str, Any]] = None
    forecast: Optional[dict[str, Any]] = None

    final_answer: Optional[str] = None
    clarification_questions: Optional[list[str]] = None
    has_forecast_potential: bool = False
    has_explainability_potential: bool = False
    business_context: Optional[list[dict[str, str]]] = None
    timeline: list[str] = Field(default_factory=list)
