"""Unit tests for QueryPilot-AI security guardrails, data-source cleanup, and agent routing."""

from contextlib import nullcontext
import importlib.util
import sys
import types
import unittest
from unittest.mock import MagicMock, patch


def _has_module(name: str) -> bool:
    if name in sys.modules:
        return True
    try:
        return importlib.util.find_spec(name) is not None
    except (ValueError, ModuleNotFoundError, AttributeError):
        return False


def _stub_context(specs: dict):
    """Patches sys.modules ONLY for packages missing from the current environment."""
    patches = {k: f() for k, f in specs.items() if not _has_module(k)}
    return patch.dict(sys.modules, patches) if patches else nullcontext()


class TestDatabaseSecurityWithoutOptionalDeps(unittest.TestCase):
    """Tests that verify security invariants even without full ML/DB dependencies."""

    def test_enforce_read_only_fails_closed_on_empty_or_unparseable_sql(self):
        def make_sqlalchemy():
            m = types.ModuleType("sqlalchemy")
            m.__path__ = []
            m.create_engine = MagicMock()
            m.inspect = MagicMock()
            m.text = lambda s: s
            return m

        def make_dotenv():
            m = types.ModuleType("dotenv")
            m.load_dotenv = lambda: None
            return m

        def make_orm():
            m = types.ModuleType("sqlalchemy.orm")
            m.sessionmaker = MagicMock()
            return m

        def make_pandas():
            m = types.ModuleType("pandas")
            m.DataFrame = MagicMock()
            return m

        ctx = _stub_context({
            "dotenv": make_dotenv,
            "sqlalchemy": make_sqlalchemy,
            "sqlalchemy.orm": make_orm,
            "pandas": make_pandas,
        })

        with ctx:
            from backend import database

            err_empty = database.enforce_read_only("   ")
            self.assertIsNotNone(err_empty)
            self.assertIn("Security Violation", err_empty)

            # Whether sqlglot is installed or missing, invalid/unparseable SQL must fail closed
            err_bad = database.enforce_read_only("SELECT * FROM sales; DROP TABLE sales;")
            self.assertIsNotNone(err_bad)
            self.assertIn("Security Violation", err_bad)

            # With sqlglot stub returning 2 statements, must reject multi-statement payload
            if not _has_module("sqlglot"):
                fake_sqlglot = types.ModuleType("sqlglot")
                fake_sqlglot.exp = types.SimpleNamespace(Select=type("Select", (), {}), Union=type("Union", (), {}))
                fake_sqlglot.parse = lambda q: [object(), object()]
                with patch.dict(sys.modules, {"sqlglot": fake_sqlglot}):
                    err_multi = database.enforce_read_only("SELECT 1; SELECT 2;")
                    self.assertIn("Exactly one SQL statement", err_multi)

    def test_mask_connection_error_strips_passwords(self):
        def make_sqlalchemy():
            m = types.ModuleType("sqlalchemy")
            m.__path__ = []
            m.create_engine = MagicMock()
            m.inspect = MagicMock()
            m.text = lambda s: s
            return m

        def make_chromadb():
            m = types.ModuleType("chromadb")
            m.PersistentClient = MagicMock(return_value=MagicMock())
            return m

        ctx = _stub_context({
            "sqlalchemy": make_sqlalchemy,
            "chromadb": make_chromadb,
        })

        with ctx:
            from backend import data_sources

            masked = data_sources._mask_connection_error(
                "FATAL connecting to postgresql://admin:SuperSecret99@db.internal:5432/prod"
            )
            self.assertNotIn("SuperSecret99", masked)
            self.assertIn("postgresql://admin:***@db.internal:5432/prod", masked)


@unittest.skipUnless(
    all(_has_module(m) for m in ("sqlglot", "pydantic", "pandas", "langgraph", "langchain_groq")),
    "Full backend dependencies (sqlglot, pydantic, pandas, langgraph, langchain_groq) not installed in current Python interpreter",
)
class TestFullBackendAgentGraph(unittest.TestCase):
    """Full behavioral tests executed whenever backend dependencies are installed."""

    def test_greeting_fast_path_returns_without_llm(self):
        from backend.agent_graph import AgentState, clarification_agent, llm
        from unittest.mock import patch

        with patch.object(llm, "invoke", side_effect=AssertionError("LLM must not be called for greetings")):
            state = AgentState(query="hello!")
            out = clarification_agent(state)
            self.assertEqual(out.intent, "conversational")
            self.assertIn("Analytics Copilot", out.final_answer)

    def test_sql_guard_blocks_multistatement_and_cte_mutations(self):
        from backend.agent_graph import validate_sql_read_only

        self.assertIsNone(validate_sql_read_only("SELECT region, SUM(revenue) FROM sales GROUP BY region"))
        self.assertIsNotNone(validate_sql_read_only("SELECT 1; DROP TABLE sales;"))
        self.assertIsNotNone(validate_sql_read_only("WITH d AS (DELETE FROM sales RETURNING *) SELECT * FROM d"))

    def test_synthesis_fallback_uses_dashboard_layout(self):
        from backend.agent_graph import AgentState, synthesis_agent, llm
        from unittest.mock import patch

        state = AgentState(
            query="Show sales",
            sql_query="SELECT * FROM sales LIMIT 5",
            is_valid_sql=True,
            query_results=[{"id": 1, "revenue": 100}],
            dashboard_layout=None,
        )
        with patch.object(llm, "invoke", side_effect=RuntimeError("Groq timeout")):
            out = synthesis_agent(state)
            self.assertEqual(out.final_answer, "Here are the requested records below.")

    def test_insight_detection_and_ml_engines_on_real_dataframe(self):
        import pandas as pd
        import numpy as np
        from backend.agent_graph import _run_insight_detection, _select_forecast_model, run_forecast, run_shap_analysis
        from unittest.mock import patch

        dates = pd.date_range("2025-01-01", periods=20, freq="D")
        revenues = [100 + i * 25 for i in range(19)] + [5000]  # strong upward trend + outlier
        df = pd.DataFrame({
            "date": dates.strftime("%Y-%m-%d"),
            "region": ["North America" if i % 2 == 0 else "Europe" for i in range(20)],
            "category": ["Software" if i % 3 == 0 else "Services" for i in range(20)],
            "quantity": [i + 1 for i in range(20)],
            "revenue": revenues,
        })

        insights_res = _run_insight_detection({"query_results": df.to_dict(orient="records")})
        titles = [ins["title"] for ins in insights_res["insights"]]
        self.assertTrue(any("Anomaly" in t or "Outliers" in t for t in titles))
        self.assertTrue(any("Trend" in t for t in titles))

        # Test Linear Trend on <10 points via run_forecast with pre-loaded df
        small_df = df.head(6)
        f_small = run_forecast("SELECT date, revenue FROM sales", "forecast", df=small_df)
        self.assertNotIn("error", f_small)
        self.assertIn("Linear Trend", f_small["model_used"])

        # Tz-aware month column (as returned by Postgres DATE_TRUNC) must forecast cleanly
        tz_df = pd.DataFrame({
            "month": pd.date_range("2025-01-01", periods=12, freq="MS", tz="America/Los_Angeles"),
            "monthly_revenue": [1000 + i * 50 for i in range(12)],
        })
        f_tz = run_forecast("SELECT DATE_TRUNC('month', date) AS month, SUM(revenue) AS monthly_revenue FROM sales", "forecast", df=tz_df)
        self.assertNotIn("error", f_tz)
        self.assertIn("expected_value", f_tz)

        # Test SHAP driver attribution with mocked DB query execution
        with patch("backend.agent_graph.execute_read_query_df", return_value=df):
            shap_res = run_shap_analysis("SELECT * FROM sales", "explain revenue")
            self.assertNotIn("error", shap_res)
            self.assertEqual(shap_res["title"], "Key Drivers Identified (SHAP)")
            self.assertTrue(len(shap_res["contributions"]) > 0)
            self.assertIn(shap_res["contributions"][0]["direction"], ("positive", "negative"))

        # Test _select_forecast_model stationary vs non-stationary
        stationary_df = pd.DataFrame({"ds": pd.date_range("2025-01-01", periods=30, freq="D"), "y": np.sin(np.arange(30)) + 100})
        sel = _select_forecast_model(stationary_df, "ds", "y")
        self.assertIn(sel["model"], ("exp_smooth", "prophet"))

        # Irregular-interval stationary series exercises Holt-Winters integer-index fallback
        from backend.agent_graph import _run_exp_smooth_forecast
        irregular_pdf = pd.DataFrame({
            "ds": pd.to_datetime([f"2024-{m:02d}-01" for m in range(1, 13)] + [f"2025-{m:02d}-01" for m in range(1, 7)]),
            "y": [1000.0 + ((-1) ** i) * 5.0 for i in range(18)],
        })
        f_hw = _run_exp_smooth_forecast(irregular_pdf, "Stationary irregular series")
        self.assertEqual(len(f_hw["forecast_data"]["dates"]), len(irregular_pdf) + 30)

    def test_demo_source_autoprovisioning_and_schema_definition_preservation(self):
        import backend.data_sources as ds
        import backend.vector_store as vs

        saved_sources = list(ds._CONNECTED_SOURCES)
        saved_flag = ds._DEFAULT_INITIALIZED
        saved_schema_cache = dict(vs._SCHEMA_CACHE)
        saved_table_meta = {k: dict(v) for k, v in vs._TABLE_METADATA.items()}
        try:
            ds._CONNECTED_SOURCES.clear()
            ds._DEFAULT_INITIALIZED = False
            with (
                patch.object(vs.schema_collection, "upsert"),
                patch.object(vs.schema_collection, "delete"),
                patch("backend.database.DATABASE_URL", None),
                patch("backend.database.engine", None),
            ):
                ds.init_default_source()
                names = [s.name for s in ds._CONNECTED_SOURCES]
                self.assertIn("Demo Sales Warehouse", names)
                vs.add_schema_info(table_name="sales", schema_description="Seed", columns=[{"name": "revenue", "type": "REAL", "description": ""}], business_definition="Completed sales")
                vs.add_schema_info(table_name="sales", schema_description="Updated", columns=[{"name": "revenue", "type": "REAL", "description": ""}])
                self.assertEqual(vs.get_table_metadata()["sales"].get("business_definition"), "Completed sales")
                self.assertTrue(ds.remove_data_source("Demo Sales Warehouse"))
                ds.init_default_source()
                self.assertNotIn("Demo Sales Warehouse", [s.name for s in ds._CONNECTED_SOURCES])
        finally:
            ds._CONNECTED_SOURCES[:] = saved_sources
            ds._DEFAULT_INITIALIZED = saved_flag
            vs._SCHEMA_CACHE.clear()
            vs._SCHEMA_CACHE.update(saved_schema_cache)
            vs._TABLE_METADATA.clear()
            vs._TABLE_METADATA.update(saved_table_meta)

    def test_fastapi_endpoints_with_seeded_sqlite_source(self):
        import json
        import os
        import sqlite3
        import tempfile
        from fastapi.testclient import TestClient
        from backend.main import app
        from backend.data_sources import _CONNECTED_SOURCES, remove_data_source
        from backend.agent_graph import llm
        from unittest.mock import patch

        client = TestClient(app)

        # Health endpoint works without GROQ_API_KEY
        h = client.get("/api/health")
        self.assertEqual(h.status_code, 200)
        self.assertEqual(h.json()["status"], "ok")

        # Create temp SQLite database with sales + products schema
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "test_sales.db")
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE products (product_id INTEGER PRIMARY KEY, name TEXT, price REAL, category TEXT)")
            conn.execute("CREATE TABLE sales (id INTEGER PRIMARY KEY, date TEXT, product_id INTEGER, region TEXT, quantity INTEGER, revenue REAL, category TEXT)")
            conn.execute("INSERT INTO products VALUES (1, 'AI Copilot', 300.0, 'Software')")
            for i in range(1, 15):
                reg = "Asia-Pacific" if i % 2 == 0 else "North America"
                rev = 300.0 * (i * 2)
                conn.execute("INSERT INTO sales VALUES (?, ?, 1, ?, ?, ?, 'Software')", (i, f"2026-01-{i:02d}", reg, i * 2, rev))
            conn.commit()
            conn.close()

            src_name = "TestSQLiteUnit"
            try:
                # 1. Connect SQLite data source
                add_res = client.post("/api/sources", json={
                    "name": src_name,
                    "source_type": "SQLite",
                    "connection_string": f"sqlite:///{db_path}",
                })
                self.assertEqual(add_res.status_code, 200, add_res.text)
                self.assertEqual(add_res.json()["stats"]["tables"], 2)

                # 2. List sources & preview rows
                sources = client.get("/api/sources").json()
                self.assertTrue(any(s["name"] == src_name for s in sources))

                prev = client.get(f"/api/preview?source_name={src_name}&table_name=sales").json()
                self.assertEqual(prev["current_table"], "sales")
                self.assertEqual(len(prev["data"]), 14)

                # 3. Guardrail blocks multi-statement SQL on /api/forecast and /api/explain
                bad_fc = client.post("/api/forecast", json={"sql_query": "SELECT 1; DROP TABLE sales;", "query": "test"})
                self.assertEqual(bad_fc.status_code, 403)
                bad_ex = client.post("/api/explain", json={"sql_query": "DELETE FROM sales", "query": "test"})
                self.assertEqual(bad_ex.status_code, 403)

                # 4. Valid /api/forecast & /api/explain run real statsmodels/XGBoost/SHAP on SQLite data
                fc = client.post("/api/forecast", json={"sql_query": "SELECT date, revenue FROM sales ORDER BY date", "query": "forecast"})
                self.assertEqual(fc.status_code, 200, fc.text)
                self.assertIn("expected_value", fc.json())

                ex = client.post("/api/explain", json={"sql_query": "SELECT date, region, category, quantity, revenue FROM sales", "query": "explain"})
                self.assertEqual(ex.status_code, 200, ex.text)
                self.assertIn("contributions", ex.json())

                # 5. Chat & SSE Stream work end-to-end (with deterministic mocked LLM responses)
                fake_responses = [
                    types.SimpleNamespace(content='{"intent": "data_query", "clarification_questions": [], "rejection_reason": "", "clarified_query": "Show revenue by region"}'),
                    types.SimpleNamespace(content='PLAN:\n- Aggregate revenue by region\n---SQL---\nSELECT region, SUM(revenue) AS total_revenue FROM sales GROUP BY region ORDER BY total_revenue DESC'),
                    types.SimpleNamespace(content='{"title": "Regional Revenue", "charts": [{"id": "c1", "type": "bar", "title": "Revenue by Region", "data_source_col_x": "region", "data_source_col_y": "total_revenue"}]}'),
                    types.SimpleNamespace(content='Asia-Pacific and North America generated strong software sales.'),
                ]
                with patch.object(llm, "invoke", side_effect=fake_responses):
                    chat_res = client.post("/api/chat", json={"query": "Show revenue by region"})
                    self.assertEqual(chat_res.status_code, 200, chat_res.text)
                    body = chat_res.json()
                    self.assertIn("SELECT region", body["generated_sql"])
                    self.assertEqual(len(body["query_results"]), 2)
                    self.assertIsNotNone(body["dashboard"])

                # 5b. Verify SSE streaming endpoint emits progress, sql, complete, done
                stream_responses = [
                    types.SimpleNamespace(content='{"intent": "data_query", "clarification_questions": [], "rejection_reason": "", "clarified_query": "Show revenue by region"}'),
                    types.SimpleNamespace(content='PLAN:\n- Aggregate revenue by region\n---SQL---\nSELECT region, SUM(revenue) AS total_revenue FROM sales GROUP BY region ORDER BY total_revenue DESC'),
                    types.SimpleNamespace(content='{"title": "Regional Revenue", "charts": [{"id": "c1", "type": "bar", "title": "Revenue by Region", "data_source_col_x": "region", "data_source_col_y": "total_revenue"}]}'),
                    types.SimpleNamespace(content='Regional totals calculated.'),
                ]
                with patch.object(llm, "invoke", side_effect=stream_responses):
                    stream_res = client.post("/api/chat/stream", json={"query": "Show revenue by region"})
                    self.assertEqual(stream_res.status_code, 200)
                    sse_types = []
                    for line in stream_res.text.splitlines():
                        if line.startswith("data: "):
                            sse_types.append(json.loads(line[6:])["type"])
                    self.assertIn("progress", sse_types)
                    self.assertIn("sql", sse_types)
                    self.assertIn("complete", sse_types)
                    self.assertIn("done", sse_types)

                # 6. Disconnect removes source and cleans up
                del_res = client.delete(f"/api/sources/{src_name}")
                self.assertEqual(del_res.status_code, 200)
                self.assertFalse(any(s.name == src_name for s in _CONNECTED_SOURCES))
            finally:
                remove_data_source(src_name)

    def test_lazy_llm_extracts_gemini_block_content_and_validates_mysql_sql(self):
        from langchain_core.messages import AIMessage
        from backend.agent_graph import _LazyLLM, _extract_text_content, validate_sql_read_only

        # List-of-blocks response returned by ChatGoogleGenerativeAI must normalize to str
        self.assertEqual(
            _extract_text_content([{"type": "text", "text": "SELECT 1", "extras": {"signature": "abc"}}]),
            "SELECT 1",
        )
        wrapper = _LazyLLM()
        fake_client = MagicMock()
        fake_client.invoke.return_value = AIMessage(content=[{"type": "text", "text": '{"intent":"data_query"}'}])
        with patch.object(wrapper, "_get_client", return_value=fake_client):
            normalized = wrapper.invoke(["hello"])
            self.assertIsInstance(normalized.content, str)
            self.assertEqual(normalized.content, '{"intent":"data_query"}')

        # MySQL syntax (backticks + DATE_FORMAT) passes guard; multi-statement/DROP fails
        self.assertIsNone(
            validate_sql_read_only(
                "SELECT DATE_FORMAT(`date`, '%Y-%m') AS `month`, SUM(`revenue`) AS total FROM `sales` GROUP BY `month` ORDER BY `month` DESC",
                dialect="mysql",
            )
        )
        self.assertIsNotNone(
            validate_sql_read_only("SELECT * FROM `sales`; DROP TABLE `sales`;", dialect="mysql")
        )


if __name__ == "__main__":
    unittest.main()
