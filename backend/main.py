from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from .models import ChatRequest, ChatResponse, ForecastResult, Insight
from .agent_graph import app_graph, AgentState, run_forecast, run_shap_analysis, validate_sql_read_only
from .data_sources import init_default_source
import os
import json
import asyncio
import threading


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_default_source()
    yield


app = FastAPI(title="Enterprise Agentic AI Analytics Copilot API", lifespan=lifespan)

allowed_origins_env = os.environ.get("ALLOWED_ORIGINS")
if allowed_origins_env:
    origins = [origin.strip() for origin in allowed_origins_env.split(",") if origin.strip()]
    allow_credentials = origins != ["*"]
else:
    origins = ["*"]
    allow_credentials = False

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "message": "Analytics Copilot API is running."}


def _build_response(result_state: dict) -> dict:
    """Builds the ChatResponse dict from the final graph state."""
    response = ChatResponse(
        answer=result_state.get("final_answer", "No answer generated."),
        generated_sql=result_state.get("sql_query"),
        execution_plan="Query executed successfully." if result_state.get("query_results") else "Execution skipped or failed.",
        insights=[Insight(**i) for i in result_state.get("insights", [])],
        agent_timeline=result_state.get("timeline", []),
        citations=result_state.get("citations", []),
        dashboard=result_state.get("dashboard_layout"),
        query_results=result_state.get("query_results"),
        has_forecast_potential=result_state.get("has_forecast_potential", False),
        has_explainability_potential=result_state.get("has_explainability_potential", False),
        clarification_questions=result_state.get("clarification_questions"),
        business_context=result_state.get("business_context"),
    )
    
    if result_state.get("forecast_result"):
        response.forecast = ForecastResult(**result_state["forecast_result"])
    
    return response.model_dump()


# ============================================================
# Original blocking endpoint (kept for backward compatibility)
# ============================================================
@app.post("/api/chat", response_model=ChatResponse)
async def chat_endpoint(request: ChatRequest):
    try:
        initial_state = AgentState(query=request.query)
        result_state = await asyncio.to_thread(app_graph.invoke, initial_state)
        return _build_response(result_state)
    except Exception:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="Internal server error while processing query.")


# ============================================================
# SSE Streaming endpoint — streams agent progress in real-time
# ============================================================
@app.post("/api/chat/stream")
async def chat_stream_endpoint(request: ChatRequest):
    async def event_generator():
        queue: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def _stream_worker():
            try:
                initial_state = AgentState(query=request.query)
                last_timeline_len = 0
                final_state = None

                for event in app_graph.stream(initial_state):
                    for node_name, state_data in event.items():
                        final_state = state_data

                        timeline = state_data.get("timeline", [])
                        new_entries = timeline[last_timeline_len:]
                        last_timeline_len = len(timeline)

                        for entry in new_entries:
                            loop.call_soon_threadsafe(
                                queue.put_nowait,
                                {"type": "progress", "node": node_name, "step": entry},
                            )

                        if node_name in ("sql_guard", "execute") and state_data.get("sql_query"):
                            loop.call_soon_threadsafe(
                                queue.put_nowait,
                                {
                                    "type": "sql",
                                    "generated_sql": state_data.get("sql_query"),
                                    "is_valid": state_data.get("is_valid_sql", False),
                                },
                            )

                if final_state:
                    response_data = _build_response(final_state)
                    loop.call_soon_threadsafe(
                        queue.put_nowait,
                        {"type": "complete", "data": response_data},
                    )
                loop.call_soon_threadsafe(queue.put_nowait, {"type": "done"})
            except Exception:
                import traceback
                traceback.print_exc()
                loop.call_soon_threadsafe(
                    queue.put_nowait,
                    {"type": "error", "message": "An error occurred while running the analytics pipeline."},
                )
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        threading.Thread(target=_stream_worker, daemon=True).start()

        while True:
            item = await queue.get()
            if item is None:
                break
            yield f"data: {json.dumps(item, default=str)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )


# ============================================================
# On-demand endpoints for heavy ML workloads
# ============================================================

class OnDemandRequest(BaseModel):
    sql_query: str
    query: str


async def _run_ml_endpoint(worker_fn, request: OnDemandRequest):
    guard_err = validate_sql_read_only(request.sql_query)
    if guard_err:
        status = 403 if "Security Violation" in guard_err else 400
        raise HTTPException(status_code=status, detail=guard_err)

    try:
        result = await asyncio.to_thread(worker_fn, request.sql_query, request.query)
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result
    except HTTPException:
        raise
    except Exception:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="Internal server error during analysis.")


@app.post("/api/forecast")
async def forecast_endpoint(request: OnDemandRequest):
    return await _run_ml_endpoint(run_forecast, request)


@app.post("/api/explain")
async def explain_endpoint(request: OnDemandRequest):
    return await _run_ml_endpoint(run_shap_analysis, request)


# ============================================================
# Data source endpoints
# ============================================================



class DataSourceReq(BaseModel):
    name: str
    source_type: str
    connection_string: str

@app.get("/api/sources")
def api_get_sources():
    from .data_sources import get_data_sources, init_default_source
    init_default_source()
    return get_data_sources()

@app.post("/api/sources")
def api_add_source(req: DataSourceReq):
    from .data_sources import add_data_source
    result = add_data_source(req.name, req.source_type, req.connection_string)
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Failed to connect"))
    return {"status": "ok", "stats": result.get("stats")}

@app.delete("/api/sources/{source_name}")
def api_delete_source(source_name: str):
    from .data_sources import remove_data_source
    success = remove_data_source(source_name)
    if success:
        return {"status": "ok"}
    else:
        raise HTTPException(status_code=404, detail="Source not found")

@app.get("/api/preview")
def api_preview(source_name: str = None, table_name: str = None):
    from .data_sources import _CONNECTED_SOURCES, init_default_source
    import pandas as pd
    from sqlalchemy import inspect, text
    init_default_source()
    try:
        if source_name:
            for src in _CONNECTED_SOURCES:
                if src.name == source_name and getattr(src, 'engine', None):
                    inspector = inspect(src.engine)
                    tables = inspector.get_table_names()
                    if tables:
                        target_table = table_name if table_name and table_name in tables else tables[0]
                        with src.engine.connect() as conn:
                            # Use dialect-specific quoting (e.g. backticks for MySQL, double quotes for Postgres)
                            identifier = src.engine.dialect.identifier_preparer.quote(target_table)
                            result = conn.execute(text(f'SELECT * FROM {identifier} LIMIT 100'))
                            df = pd.DataFrame(result.fetchall(), columns=result.keys())
                            return {
                                "tables": tables,
                                "current_table": target_table,
                                "data": df.fillna("").to_dict(orient='records')
                            }
                    else:
                        return {"error": "No tables found in this database."}
                        
        # If we reach here, the source wasn't found in memory.
        # This happens if the backend server restarts and clears _CONNECTED_SOURCES.
        return {"error": "Connection lost (backend restarted). Please reconnect your data source."}
    except Exception as e:
        return {"error": str(e)}


# Serve frontend static assets if built (enables single-service unified deployments)
frontend_dist = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend", "dist")
if os.path.exists(frontend_dist):
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="static")
else:
    @app.get("/")
    def read_root():
        return {"status": "ok", "message": "Analytics Copilot API is running."}
