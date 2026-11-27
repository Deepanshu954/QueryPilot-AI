import re
from typing import Optional
from langgraph.graph import StateGraph, END
from langchain_groq import ChatGroq
from langchain_core.messages import AIMessage, HumanMessage
import sqlglot
from .models import AgentState
from .vector_store import get_all_schema_context, get_table_metadata
from .database import execute_read_query_df, enforce_read_only, get_active_dialect
import pandas as pd
import numpy as np
import json
import os
from concurrent.futures import ThreadPoolExecutor
from dotenv import load_dotenv

load_dotenv()


def _extract_text_content(content) -> str:
    """Normalizes string or block-list LLM responses into plain text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
            elif isinstance(item, str):
                parts.append(item)
        return "".join(parts)
    return str(content)


# Lazy LLM initialization so server/tests/health/ML endpoints can import without API keys
class _LazyLLM:
    _DEFAULT_GEMINI_MODELS = (
        "gemini-flash-lite-latest",
        "gemini-3-flash-preview",
        "gemini-3.1-flash-lite",
        "gemini-flash-latest",
    )

    def __init__(self):
        self._client = None
        self._provider = None
        self._gemini_clients = {}

    def _build_gemini_client(self, model_name: str, api_key: str):
        if model_name not in self._gemini_clients:
            from langchain_google_genai import ChatGoogleGenerativeAI
            self._gemini_clients[model_name] = ChatGoogleGenerativeAI(
                model=model_name,
                google_api_key=api_key,
                temperature=0.1,
                max_retries=1,
            )
        return self._gemini_clients[model_name]

    def _gemini_model_order(self) -> list[str]:
        preferred = os.environ.get("GEMINI_MODEL", "gemini-flash-lite-latest").strip()
        models = [preferred] if preferred else []
        for m in self._DEFAULT_GEMINI_MODELS:
            if m not in models:
                models.append(m)
        return models

    def _get_client(self):
        gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        groq_key = os.environ.get("GROQ_API_KEY")
        provider = os.environ.get("LLM_PROVIDER", "").strip().lower()
        if not provider:
            provider = "gemini" if gemini_key else ("groq" if groq_key else "gemini")

        if self._client is None or self._provider != provider:
            if provider == "gemini":
                if not gemini_key:
                    raise ValueError("GEMINI_API_KEY (or GOOGLE_API_KEY) is not configured.")
                self._client = self._build_gemini_client(self._gemini_model_order()[0], gemini_key)
            elif provider == "groq":
                if not groq_key:
                    raise ValueError("GROQ_API_KEY is not configured.")
                self._client = ChatGroq(
                    model=os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile"),
                    temperature=0.1,
                )
            else:
                raise ValueError(f"Unsupported LLM_PROVIDER '{provider}'. Expected 'gemini' or 'groq'.")
            self._provider = provider
        return self._client

    def invoke(self, *args, **kwargs):
        client = self._get_client()
        try:
            resp = client.invoke(*args, **kwargs)
        except Exception as err:
            err_msg = str(err)
            if self._provider == "gemini" and any(k in err_msg for k in ("429", "RESOURCE_EXHAUSTED", "404", "NOT_FOUND")):
                gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
                last_err = err
                for fallback_model in self._gemini_model_order()[1:]:
                    try:
                        fallback_client = self._build_gemini_client(fallback_model, gemini_key)
                        resp = fallback_client.invoke(*args, **kwargs)
                        self._client = fallback_client
                        break
                    except Exception as fb_err:
                        last_err = fb_err
                else:
                    raise last_err
            else:
                raise

        if hasattr(resp, "content") and not isinstance(resp.content, str):
            return AIMessage(content=_extract_text_content(resp.content))
        return resp


llm = _LazyLLM()

# ============================================================
# Standalone ML functions (called on-demand from API endpoints)
# ============================================================

def _select_forecast_model(df: pd.DataFrame, date_col: str, metric_col: str) -> dict:
    """
    Model Selection Engine — analyzes time-series characteristics to pick the best
    forecasting model instead of always defaulting to Prophet.
    
    Returns: {"model": "prophet"|"exp_smooth"|"linear", "reason": str}
    """
    n_rows = len(df)
    
    # Too little data — just do linear trend
    if n_rows < 10:
        return {"model": "linear", "reason": "Too few data points (<10) for complex models"}
    
    # Prepare time series
    ts = df.set_index(date_col)[metric_col].sort_index()
    
    # Check stationarity with Augmented Dickey-Fuller test
    try:
        from statsmodels.tsa.stattools import adfuller
        adf_result = adfuller(ts.dropna(), autolag='AIC')
        is_stationary = adf_result[1] < 0.05  # p-value < 0.05 = stationary
    except Exception:
        is_stationary = False
    
    # Check for seasonality — compare variance across months
    has_seasonality = False
    try:
        if n_rows >= 24:  # Need at least 2 years/periods for seasonality check
            monthly = ts.groupby(ts.index.month).mean()
            cv = monthly.std() / monthly.mean() if monthly.mean() != 0 else 0
            has_seasonality = cv > 0.15  # coefficient of variation > 15%
    except Exception:
        pass
    
    # Decision logic
    if has_seasonality:
        return {"model": "prophet", "reason": "Detected seasonal patterns in data"}
    elif is_stationary:
        return {"model": "exp_smooth", "reason": "Data is stationary — exponential smoothing is optimal"}
    else:
        return {"model": "prophet", "reason": "Non-stationary data with trend — Prophet handles this well"}


def _run_prophet_forecast(pdf: pd.DataFrame, model_reason: str) -> dict:
    """Fits Prophet on a (ds, y) DataFrame and formats the 30-day projection response."""
    from prophet import Prophet
    span_days = (pdf['ds'].max() - pdf['ds'].min()).days if len(pdf) > 1 else 0
    m = Prophet(yearly_seasonality=(span_days >= 365))
    m.fit(pdf)
    future = m.make_future_dataframe(periods=90)
    forecast = m.predict(future)

    future_forecast = forecast[forecast['ds'] > pdf['ds'].max()].head(30)
    expected_val = future_forecast['yhat'].sum()
    lower_val = future_forecast['yhat_lower'].sum()
    upper_val = future_forecast['yhat_upper'].sum()

    return {
        "expected_value": f"{expected_val:,.0f}",
        "confidence_interval": f"{lower_val:,.0f} - {upper_val:,.0f}",
        "model_used": f"Prophet ({model_reason})",
        "drivers": ["Historical trend", "Yearly seasonality"],
        "forecast_data": {
            "dates": forecast['ds'].dt.strftime('%Y-%m-%d').tolist()[-120:],
            "actual": pdf['y'].tolist()[-90:] + [None]*30,
            "forecast": forecast['yhat'].tolist()[-120:]
        }
    }


def _run_exp_smooth_forecast(pdf: pd.DataFrame, model_reason: str) -> dict:
    """Fits additive Holt-Winters ExponentialSmoothing and returns a 30-step projection."""
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    ts = pdf.set_index('ds')['y']
    model = ExponentialSmoothing(ts, trend='add', seasonal=None).fit()
    fcast = model.forecast(30)
    last_dt = pdf['ds'].max()
    step_days = max(1, int(pdf['ds'].diff().dropna().dt.days.median())) if len(pdf) > 1 else 1
    future_dates = [
        d.strftime('%Y-%m-%d')
        if hasattr(d, 'strftime')
        else (last_dt + pd.Timedelta(days=step_days * (i + 1))).strftime('%Y-%m-%d')
        for i, d in enumerate(fcast.index)
    ]
    return {
        "expected_value": f"{fcast.sum():,.0f}",
        "confidence_interval": f"{fcast.sum() * 0.9:,.0f} - {fcast.sum() * 1.1:,.0f}",
        "model_used": f"Exponential Smoothing ({model_reason})",
        "drivers": ["Historical level", "Additive trend"],
        "forecast_data": {
            "dates": list(ts.index.strftime('%Y-%m-%d')[-90:]) + future_dates,
            "actual": ts.tolist()[-90:] + [None]*30,
            "forecast": [None]*min(90, len(ts)) + fcast.tolist()
        }
    }


def _run_linear_forecast(pdf: pd.DataFrame, model_reason: str) -> dict:
    """Fits a degree-1 polynomial linear trend fallback and returns a 30-step projection."""
    x = np.arange(len(pdf))
    coeffs = np.polyfit(x, pdf['y'].values, 1)
    future_x = np.arange(len(pdf), len(pdf) + 30)
    fcast = np.polyval(coeffs, future_x)
    return {
        "expected_value": f"{fcast.sum():,.0f}",
        "confidence_interval": f"{fcast.sum() * 0.85:,.0f} - {fcast.sum() * 1.15:,.0f}",
        "model_used": f"Linear Trend ({model_reason})",
        "drivers": [f"Slope: {coeffs[0]:.2f} per period"],
        "forecast_data": {
            "dates": pdf['ds'].dt.strftime('%Y-%m-%d').tolist()[-90:] + [f"Day+{i}" for i in range(1, 31)],
            "actual": pdf['y'].tolist()[-90:] + [None]*30,
            "forecast": [None]*min(90, len(pdf)) + fcast.tolist()
        }
    }


def _find_date_column(df: pd.DataFrame) -> Optional[str]:
    """Finds a date or period column (e.g., date, month, week, year) for time-series analysis."""
    time_tokens = ("date", "month", "week", "quarter", "year", "time", "day", "period")
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            return c
    for c in df.columns:
        if any(tok in c.lower() for tok in time_tokens):
            return c
    return None


def _pick_primary_metric(numeric_cols: list[str]) -> Optional[str]:
    non_id = [c for c in numeric_cols if 'id' not in c.lower()]
    return (
        next((c for c in non_id if 'revenue' in c.lower()), None)
        or next((c for c in non_id if 'quantity' in c.lower()), None)
        or (non_id[0] if non_id else None)
    )


def run_forecast(sql_query: str, query: str, df: Optional[pd.DataFrame] = None) -> dict:
    """Runs forecasting on query results using auto-selected model."""
    if df is None:
        df = execute_read_query_df(sql_query)
    if df is None or df.empty or "error" in df.columns:
        return {"error": "Could not execute query for forecasting."}
    
    try:
        date_col = _find_date_column(df)
        numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
        metric_col = _pick_primary_metric([c for c in numeric_cols if c != date_col])
        
        if not date_col or not metric_col:
            return {"error": "No suitable date/metric columns found for forecasting."}
        
        pdf = df[[date_col, metric_col]].rename(columns={date_col: 'ds', metric_col: 'y'})
        if pd.api.types.is_integer_dtype(pdf['ds']) and pdf['ds'].between(1900, 2100).all():
            pdf['ds'] = pd.to_datetime(pdf['ds'].astype(str), format='%Y')
        else:
            try:
                pdf['ds'] = pd.to_datetime(pdf['ds'])
            except (TypeError, ValueError):
                pdf['ds'] = pd.to_datetime(pdf['ds'], utc=True)
        if getattr(pdf['ds'].dt, 'tz', None) is not None:
            pdf['ds'] = pdf['ds'].dt.tz_localize(None)
        pdf = pdf.groupby('ds').sum().reset_index().sort_values('ds')
        
        if len(pdf) < 2:
            return {"error": "Not enough historical data points (minimum 2 required) to generate a trend forecast."}
            
        # Auto-select forecast model
        selection = _select_forecast_model(pdf, 'ds', 'y')
        model_name = selection["model"]
        model_reason = selection["reason"]
        
        if model_name == "exp_smooth":
            return _run_exp_smooth_forecast(pdf, model_reason)
        elif model_name == "linear":
            return _run_linear_forecast(pdf, model_reason)
        else:
            try:
                return _run_prophet_forecast(pdf, model_reason)
            except Exception as prophet_err:
                print(f"Prophet unavailable ({prophet_err}); falling back to Holt-Winters/Linear")
                try:
                    return _run_exp_smooth_forecast(pdf, f"Fallback from Prophet: {model_reason}")
                except Exception:
                    return _run_linear_forecast(pdf, f"Fallback linear trend: {model_reason}")
    
    except Exception as e:
        print(f"Forecasting error: {e}")
        return {"error": str(e)}


def _fit_tree_regressor(X: pd.DataFrame, y: pd.Series):
    """Fits XGBRegressor when OpenMP is available, else falls back to sklearn GradientBoostingRegressor."""
    try:
        import xgboost as xgb
        model = xgb.XGBRegressor(n_estimators=50, max_depth=3)
        model.fit(X, y)
        return model
    except Exception as xgb_err:
        print(f"XGBoost unavailable ({xgb_err}); falling back to GradientBoostingRegressor")
        from sklearn.ensemble import GradientBoostingRegressor
        model = GradientBoostingRegressor(n_estimators=50, max_depth=3, random_state=42)
        model.fit(X, y)
        return model


def run_shap_analysis(sql_query: str, query: str) -> dict:
    """
    Runs XGBoost (or sklearn GBR fallback) + SHAP analysis on query results.
    Returns both absolute feature importance AND signed contribution breakdown.
    """
    import shap
    
    df = execute_read_query_df(sql_query)
    if df is None or df.empty or "error" in df.columns:
        return {"error": "Could not execute query for SHAP analysis."}
    
    try:
        numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
        target_col = _pick_primary_metric(numeric_cols)
        
        if not target_col:
            return {"error": "No suitable target column found for SHAP analysis."}
        
        features_df = df.copy()
        date_col = _find_date_column(features_df)
        if date_col and date_col in features_df.columns and not pd.api.types.is_numeric_dtype(features_df[date_col]):
            try:
                parsed_dates = pd.to_datetime(features_df[date_col])
                features_df['month'] = parsed_dates.dt.month
                features_df = features_df.drop(date_col, axis=1)
            except Exception:
                pass
        
        features_df = pd.get_dummies(features_df, dtype=float)
        features_df = features_df.select_dtypes(include=[np.number, bool])
        
        if len(features_df.columns) <= 1:
            return {"error": "Not enough features for SHAP analysis."}
        
        y = features_df[target_col]
        X = features_df.drop(columns=[target_col, 'id', 'product_id'], errors='ignore')
        
        if X.shape[1] == 0:
            return {"error": "No features remaining after dropping target/ID columns."}
        
        model = _fit_tree_regressor(X, y)
        
        explainer = shap.TreeExplainer(model)
        shap_values = explainer.shap_values(X)
        
        # Handle case where shap_values is a list (multi-output) — take first element
        if isinstance(shap_values, list):
            shap_values = shap_values[0]
        
        # Ensure it's a numpy array
        shap_values = np.array(shap_values)
        
        # Handle 1D case (single feature)
        if shap_values.ndim == 1:
            shap_values = shap_values.reshape(-1, 1)
        
        # Safety check: columns count must match
        n_features = min(shap_values.shape[1], len(X.columns))
        shap_values = shap_values[:, :n_features]
        feature_names = list(X.columns[:n_features])
        
        # Absolute feature importance
        mean_abs_shap = np.abs(shap_values).mean(axis=0)
        importance_dict = dict(zip(feature_names, mean_abs_shap))
        top_features = sorted(importance_dict.items(), key=lambda item: item[1], reverse=True)[:5]
        
        # Signed contribution breakdown
        mean_prediction = float(y.mean())
        contributions = []
        for i, feat in enumerate(feature_names):
            abs_val = mean_abs_shap[i]
            if abs_val == 0:
                continue
                
            feat_vals = X.iloc[:, i].values
            shap_vals = shap_values[:, i]
            
            if np.std(feat_vals) == 0 or np.std(shap_vals) == 0:
                corr = 1.0
            else:
                corr = np.corrcoef(feat_vals, shap_vals)[0, 1]
                
            direction = "positive" if corr >= 0 else "negative"
            pct = (float(abs_val) / abs(mean_prediction) * 100) if mean_prediction != 0 else 0
            
            contributions.append({
                "feature": str(feat),
                "direction": direction,
                "impact_value": round(float(abs_val), 2),
                "impact_pct": round(float(pct), 1),
            })
            
        contributions = sorted(contributions, key=lambda x: x["impact_value"], reverse=True)[:5]
        
        return {
            "title": "Key Drivers Identified (SHAP)",
            "description": f"Top factors influencing {target_col}: " + ", ".join([k for k, v in top_features]),
            "impact": "Data-driven correlation",
            "recommendation": "Focus marketing/operations on top drivers.",
            "drivers": [f"{k} ({v:.2f} impact)" for k, v in top_features],
            "contributions": contributions,
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        return {"error": str(e)}


# ============================================================
# Graph Agent Nodes
# ============================================================

def clarification_agent(state: AgentState) -> AgentState:
    """
    Intent + Clarification agent.
    - Fast local path for greetings (0 latency).
    - Only asks for clarification on TRULY vague queries (e.g. just "sales" or "show data").
    - Most queries with a metric + dimension go straight through.
    """
    state.timeline.append("✓ Intent Agent: Analyzing request")
    
    # Fast local heuristic for simple conversational greetings (0 latency)
    query_lower = state.query.lower().strip()
    greetings = ['hi', 'hello', 'hey', 'good morning', 'good afternoon', 'good evening',
                 'how are you', 'sup', 'yo', 'thanks', 'thank you', 'bye', 'goodbye']
    
    if query_lower in greetings or any(query_lower.startswith(g + " ") or query_lower.startswith(g + "!") for g in greetings):
        state.intent = "conversational"
        state.final_answer = "Hello! I am your Analytics Copilot. Ask me anything about your data — sales, revenue, trends, forecasts, and more."
        state.timeline.append("✓ Intent Agent: Conversational greeting handled locally")
        return state
    schema_context = get_all_schema_context()
    
    prompt = f"""You are an enterprise BI assistant. The user sent the following message:
"{state.query}"

Available data:
{schema_context}

Your job is to classify this message into one of three categories:
1. "irrelevant": The message is completely unrelated to business analytics (e.g. pasting error traces, code snippets, casual chat, random characters).
2. "ambiguous": The message is a data request but is SO VAGUE you genuinely cannot write any reasonable SQL for it (e.g. "sales", "report").
3. "data_query": A valid data/analytics question (even if it lacks a time range, as long as a metric/entity is mentioned).

Respond in EXACTLY this JSON format:
{{
    "intent": "irrelevant" | "ambiguous" | "data_query",
    "clarification_questions": ["q1", "q2"] (only if ambiguous, otherwise empty),
    "rejection_reason": "Reason why it is irrelevant" (only if irrelevant, otherwise empty),
    "clarified_query": "the original query if data_query"
}}"""

    try:
        resp = llm.invoke([HumanMessage(content=prompt)])
        content = _extract_text_content(resp.content).replace('```json', '').replace('```', '').strip()
        parsed = json.loads(content)
        intent = parsed.get("intent", "data_query")
        
        if intent == "irrelevant":
            state.intent = "irrelevant"
            state.final_answer = parsed.get("rejection_reason", "This query appears to be unrelated to business analytics or our connected databases. Please ask a data-related question.")
            state.timeline.append("✓ Intent Agent: Rejected irrelevant query")
            return state
            
        elif intent == "ambiguous" and parsed.get("clarification_questions"):
            state.intent = "needs_clarification"
            state.clarification_questions = parsed["clarification_questions"]
            state.final_answer = "I need a bit more context to give you accurate results. Could you clarify:"
            state.timeline.append("✓ Intent Agent: Ambiguous query — asking for details")
            return state
            
        else:
            state.intent = "data_query"
            state.clarified_query = parsed.get("clarified_query") or state.query
            state.timeline.append("✓ Intent Agent: Clear data query detected")
            
    except Exception as e:
        print(f"Intent LLM error: {e}")
        state.intent = "data_query"
        state.clarified_query = state.query
        state.timeline.append("✓ Intent Agent: Data query detected (fallback)")
        
    return state

def schema_discovery_agent(state: AgentState) -> AgentState:
    state.timeline.append("✓ Schema Discovery Agent: Retrieving metadata (cached)")
    state.schema_context = get_all_schema_context()
    return state

def plan_and_generate_sql_agent(state: AgentState) -> AgentState:
    """
    Merged agent: creates a query plan AND generates SQL in a single LLM call.
    """
    state.timeline.append(f"✓ Plan & SQL Agent: Planning and writing query (Attempt {state.retries + 1})")
    
    error_context = ""
    if state.validation_errors or state.execution_error:
        error_context = f"""
        PREVIOUS ERRORS TO FIX:
        Validation Errors: {state.validation_errors}
        Execution Error: {state.execution_error}
        Previous SQL: {state.sql_query}
        Please correct the SQL query to resolve these errors.
        """

    dialect = get_active_dialect()
    dialect_label = {"mysql": "MySQL", "postgres": "PostgreSQL", "sqlite": "SQLite"}.get(dialect, "SQL")
    dialect_notes = ""
    if dialect == "mysql":
        dialect_notes = "\n- Use valid MySQL syntax (e.g., DATE_FORMAT(date, '%Y-%m') or YEAR(date)/MONTH(date) instead of PostgreSQL DATE_TRUNC or ILIKE)."
    elif dialect == "sqlite":
        dialect_notes = "\n- Use valid SQLite syntax (e.g., strftime('%Y-%m', date))."

    prompt = f"""You are an expert {dialect_label} data analyst.

TASK: Answer the following business question by:
1. First, briefly outline your query plan (2-3 bullet points).
2. Then, write the SQL query.

FORMAT YOUR RESPONSE EXACTLY LIKE THIS:
PLAN:
- step 1
- step 2

---SQL---
SELECT ...

RULES:
- Only use tables and columns from the schema context below.
- Write valid {dialect_label} syntax.{dialect_notes}
- The SQL must be a SELECT query only.
- Always include an ORDER BY clause (usually descending) when aggregating or grouping data so the results are logically sorted.
- Do NOT append a LIMIT clause unless the user explicitly asks for a specific number of records (e.g. 'top 5', 'first 10').
- IMPORTANT: If the user asks for a forecast, trend, or prediction, DO NOT try to write complex SQL to calculate moving averages or linear regressions. Simply write a basic SELECT query to fetch the historical time-series data (e.g. daily/monthly metrics) that the python forecasting engine will need.

Schema Context:
{state.schema_context}

Business Question:
{state.clarified_query}

{error_context}"""
    
    try:
        response = llm.invoke([HumanMessage(content=prompt)])
        content = _extract_text_content(response.content).strip()
        
        if '---SQL---' in content:
            parts = content.split('---SQL---', 1)
            state.query_plan = parts[0].replace('PLAN:', '').strip()
            sql = parts[1].strip()
        else:
            state.query_plan = "Direct SQL generation"
            sql = content
        
        sql = sql.replace('```sql', '').replace('```', '').strip().rstrip(';')
        state.sql_query = sql
        state.validation_errors = []
        state.execution_error = None
        state.is_valid_sql = False
    except Exception as e:
        state.validation_errors.append(f"LLM Error: {e}")
        state.sql_query = ""
        
    return state


def validate_sql_read_only(sql: str, dialect: Optional[str] = None) -> Optional[str]:
    """Reusable AST + keyword guard for on-demand ML endpoints and graph validation."""
    if not sql or not sql.strip():
        return "No SQL generated."

    active_dialect = dialect or get_active_dialect(sql)
    ro_err = enforce_read_only(sql, dialect=active_dialect)
    if ro_err:
        return ro_err

    forbidden = ['insert', 'update', 'delete', 'drop', 'truncate', 'alter', 'grant', 'revoke']
    sql_lower = sql.lower()
    for word in forbidden:
        if re.search(rf"\b{word}\b", sql_lower):
            return f"Security Violation: '{word}' is not allowed."
    return None


def sql_guard_agent(state: AgentState) -> AgentState:
    """
    Enhanced SQL Guard with 4 validation stages:
    1. Syntax & multi-statement validation (SQLGlot)
    2. Security validation (AST + DML/DDL block)
    3. Schema validation (verify tables/columns exist)
    4. Cost/pattern validation (dangerous patterns)
    """
    state.timeline.append("✓ SQL Guard Agent: Validating query")
    
    if state.validation_errors:
        return state
    
    sql = state.sql_query
    if not sql:
        state.validation_errors.append("No SQL generated.")
        return state
    
    active_dialect = get_active_dialect(sql)

    # --- Stage 1 & 2: Syntax, Multi-Statement, and Security Validation ---
    try:
        statements = sqlglot.parse(sql, read=active_dialect)
        if len(statements) != 1 or statements[0] is None:
            state.validation_errors.append("Security Violation: Only a single SELECT statement is allowed.")
            return state
        parsed = statements[0]
        if not isinstance(parsed, (sqlglot.exp.Select, sqlglot.exp.Union)):
            state.validation_errors.append("Security Violation: Only SELECT queries are allowed.")
            return state
    except sqlglot.errors.ParseError as e:
        state.validation_errors.append(f"Syntax Error: {e}")
        return state

    guard_err = validate_sql_read_only(sql, dialect=active_dialect)
    if guard_err:
        state.validation_errors.append(guard_err)
        return state
    
    # --- Stage 3: Schema Validation (verify tables/columns exist) ---
    table_meta = get_table_metadata()
    if table_meta:
        # Extract table references from AST
        try:
            cte_names = {
                cte.alias_or_name.lower()
                for cte in parsed.find_all(sqlglot.exp.CTE)
                if getattr(cte, "alias_or_name", None)
            }
            referenced_tables = set()
            for table in parsed.find_all(sqlglot.exp.Table):
                tname = table.name.lower() if table.name else None
                if tname and tname not in cte_names:
                    referenced_tables.add(tname)
            
            known_tables = {t.lower() for t in table_meta.keys()}
            unknown_tables = referenced_tables - known_tables
            if unknown_tables:
                state.validation_errors.append(
                    f"Schema Error: Table(s) {unknown_tables} do not exist. "
                    f"Available tables: {list(table_meta.keys())}"
                )
                return state
            
            # Collect projection aliases and CTE names so ORDER BY / SELECT aliases aren't flagged
            aliases = {
                a.alias.lower()
                for a in parsed.find_all(sqlglot.exp.Alias)
                if getattr(a, "alias", None)
            }
            all_known_columns = set()
            for meta in table_meta.values():
                all_known_columns.update(c.lower() for c in meta.get("columns", []))
            
            for col in parsed.find_all(sqlglot.exp.Column):
                col_name = col.name.lower() if col.name else None
                if col_name and col_name not in all_known_columns and col_name not in aliases:
                    if col_name not in ('*',):
                        state.validation_errors.append(
                            f"Schema Warning: Column '{col_name}' not found in known schema. "
                            f"This may cause an execution error."
                        )
                        # Don't hard-fail — let DB try it (could be an alias)
                        break
        except Exception as e:
            print(f"Schema validation warning: {e}")
    
    # --- Stage 4: Cost/Pattern Validation ---
    try:
        # Check for SELECT * without LIMIT
        has_star = any(isinstance(expr, sqlglot.exp.Star) for expr in parsed.find_all(sqlglot.exp.Star))
        has_limit = parsed.find(sqlglot.exp.Limit) is not None
        
        if has_star and not has_limit:
            # Auto-add LIMIT 1000 for safety
            state.sql_query = sql.rstrip().rstrip(';') + " LIMIT 1000"
            state.timeline.append("⚠ SQL Guard: Added LIMIT 1000 to SELECT * query for safety")
        
        # Check for missing WHERE clause (potential full table scan)
        has_where = parsed.find(sqlglot.exp.Where) is not None
        has_group = parsed.find(sqlglot.exp.Group) is not None
        if not has_where and not has_group and not has_limit:
            state.timeline.append("⚠ SQL Guard: No WHERE or GROUP BY — may return large result set")
    except Exception as e:
        print(f"Cost validation warning: {e}")
    
    state.is_valid_sql = True
    return state


def execution_agent(state: AgentState) -> AgentState:
    if not state.is_valid_sql:
        state.retries += 1
        return state
        
    state.timeline.append("✓ Execution Agent: Running query")
    
    df = execute_read_query_df(state.sql_query)
    
    if "error" in df.columns:
        state.execution_error = str(df["error"].iloc[0])
        state.is_valid_sql = False
    else:
        state.query_results_df = df
        state.query_results = json.loads(df.to_json(orient='records', date_format='iso'))
        
    state.retries += 1
    return state


def _run_insight_detection(state_dict: dict) -> dict:
    """
    Advanced insight detection using multiple statistical methods:
    1. Z-Score Thresholding
    2. IQR Outlier Detection
    3. Change-Point Detection (rolling mean)
    4. Trend Detection (polyfit)
    """
    insights = []
    df_json = state_dict.get("query_results")
    if not df_json:
        return {"insights": insights}
    
    try:
        df = pd.DataFrame(df_json)
        numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
        metric_col = _pick_primary_metric(numeric_cols)
        
        if not metric_col or len(df) < 3:
            return {"insights": insights}
        
        values = df[metric_col].dropna()
        if len(values) < 3:
            return {"insights": insights}
        
        # --- 1. Z-Score Thresholding ---
        mean_val = values.mean()
        std_val = values.std()
        if std_val > 0:
            z_scores = (values - mean_val) / std_val
            anomaly_count = (z_scores.abs() > 2.5).sum()
            if anomaly_count > 0:
                anomaly_rows = df.loc[z_scores.abs() > 2.5]
                max_z = z_scores.abs().max()
                insights.append({
                    "title": "Z-Score Anomaly Detected",
                    "description": f"{anomaly_count} data point(s) in '{metric_col}' exceed 2.5 standard deviations from the mean (z={max_z:.1f}).",
                    "impact": "Statistical outlier — may indicate data quality issues or exceptional events",
                    "recommendation": "Investigate the flagged rows for data entry errors or genuine business events."
                })
        
        # --- 2. IQR Outlier Detection ---
        Q1 = values.quantile(0.25)
        Q3 = values.quantile(0.75)
        IQR = Q3 - Q1
        if IQR > 0:
            lower_bound = Q1 - 1.5 * IQR
            upper_bound = Q3 + 1.5 * IQR
            outliers = values[(values < lower_bound) | (values > upper_bound)]
            if len(outliers) > 0 and len(outliers) != len(values):
                insights.append({
                    "title": "IQR Outliers Found",
                    "description": f"{len(outliers)} value(s) in '{metric_col}' fall outside the interquartile range [{lower_bound:,.0f}, {upper_bound:,.0f}].",
                    "impact": f"Range: {outliers.min():,.0f} to {outliers.max():,.0f}",
                    "recommendation": "Consider segmenting analysis to understand what drives these extreme values."
                })
        
        # --- 3. Change-Point Detection (rolling mean shift) ---
        date_col = _find_date_column(df)
        if date_col:
            df_sorted = df.sort_values(date_col)
            time_values = df_sorted[metric_col].dropna()
        else:
            time_values = values

        if date_col and len(time_values) >= 10:
            window = max(3, len(time_values) // 5)
            rolling_mean = time_values.rolling(window=window, center=True).mean().dropna()
            if len(rolling_mean) > 1:
                overall_mean = time_values.mean()
                # Find the point of maximum deviation from overall mean
                deviations = (rolling_mean - overall_mean).abs()
                max_dev_idx = deviations.idxmax()
                max_dev_val = deviations.max()
                
                if max_dev_val > overall_mean * 0.3:  # >30% shift
                    direction = "upward" if rolling_mean.loc[max_dev_idx] > overall_mean else "downward"
                    insights.append({
                        "title": "Level Shift Detected",
                        "description": f"A significant {direction} shift was detected in '{metric_col}'. The rolling average deviated {max_dev_val:,.0f} from the overall mean.",
                        "impact": f"{direction.capitalize()} shift of ~{max_dev_val/overall_mean*100:.0f}% from baseline",
                        "recommendation": f"Investigate what changed around this period to cause the {direction} trend."
                    })
        
        # --- 4. Trend Detection (polyfit) ---
        if date_col and len(time_values) >= 5:
            x = np.arange(len(time_values))
            coeffs = np.polyfit(x, time_values.values, 1)
            slope = coeffs[0]
            t_mean = time_values.mean()
            slope_pct = (slope * len(time_values)) / t_mean * 100 if t_mean != 0 else 0
            
            if abs(slope_pct) > 10:  # >10% total change
                direction = "upward" if slope > 0 else "downward"
                insights.append({
                    "title": f"📉 {'Upward' if slope > 0 else 'Downward'} Trend",
                    "description": f"'{metric_col}' shows a consistent {direction} trend across the dataset ({slope_pct:+.1f}% total change).",
                    "impact": f"Slope: {slope:+.2f} per period",
                    "recommendation": f"{'Capitalize on growth momentum' if slope > 0 else 'Investigate declining trend and take corrective action'}."
                })
    
    except Exception as e:
        print(f"Insight detection error: {e}")
    
    return {"insights": insights}


def _run_dashboard_generation(state_dict: dict) -> dict:
    """Dashboard generation using LLM. Thread-safe."""
    query = state_dict.get("query", "")
    df_json = state_dict.get("query_results")
    if not df_json:
        return {"dashboard_layout": None, "timeline_entry": None}
    
    try:
        df = pd.DataFrame(df_json)
        columns = list(df.columns)
        
        prompt = f"""You are an expert UI/UX dashboard designer.
The user asked: "{query}"
The data returned contains these columns: {columns}

Design a dashboard layout with up to 4 charts. 
Return ONLY a valid JSON object matching this schema:
{{
    "title": "Dashboard Title",
    "charts": [
        {{
            "id": "unique_id",
            "type": "line" or "bar" or "pie" or "metric",
            "title": "Chart Title",
            "data_source_col_x": "column_for_x_axis",
            "data_source_col_y": "column_for_y_axis"
        }}
    ]
}}"""
        resp = llm.invoke([HumanMessage(content=prompt)])
        content = _extract_text_content(resp.content).replace('```json', '').replace('```', '').strip()
        dashboard = json.loads(content)
        return {"dashboard_layout": dashboard, "timeline_entry": "✓ Dashboard Agent: Generated layout"}
    except Exception as e:
        print(f"Dashboard generation error: {e}")
        return {"dashboard_layout": None, "timeline_entry": None}


def parallel_post_analysis(state: AgentState) -> AgentState:
    """Runs insight detection, dashboard generation, and optional forecasting in PARALLEL using threads."""
    state.timeline.append("✓ Post-Analysis: Running ML analysis in parallel")
    
    state_dict = {
        "query": state.query,
        "query_results": state.query_results,
    }
    
    query_lower = state.query.lower()
    needs_forecast = any(w in query_lower for w in ["forecast", "predict", "trend", "future"])
    
    with ThreadPoolExecutor(max_workers=3) as executor:
        insight_future = executor.submit(_run_insight_detection, state_dict)
        dashboard_future = executor.submit(_run_dashboard_generation, state_dict)
        
        forecast_future = None
        if needs_forecast and state.sql_query:
            forecast_future = executor.submit(run_forecast, state.sql_query, state.query, state.query_results_df)
        
        insight_result = insight_future.result(timeout=30)
        dashboard_result = dashboard_future.result(timeout=30)
        
        if forecast_future:
            try:
                forecast_res = forecast_future.result(timeout=30)
                if "error" not in forecast_res:
                    state.forecast_result = forecast_res
                    state.timeline.append("✓ Forecasting Engine: Generated future trend predictions")
            except Exception as e:
                print(f"Auto-forecast error: {e}")
    
    if insight_result.get("insights"):
        state.insights.extend(insight_result["insights"])
        state.timeline.append(f"✓ Insight Detection: Found {len(insight_result['insights'])} insight(s)")
    
    if dashboard_result.get("dashboard_layout"):
        state.dashboard_layout = dashboard_result["dashboard_layout"]
    if dashboard_result.get("timeline_entry"):
        state.timeline.append(dashboard_result["timeline_entry"])
    
    return state


def synthesis_agent(state: AgentState) -> AgentState:
    """Final agent: synthesizes the answer."""
    state.timeline.append("✓ Synthesis Agent: Generating answer")
    
    df = state.query_results_df
    
    if df is not None and not df.empty:
        date_col = _find_date_column(df)
        numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
        metric_col = _pick_primary_metric([c for c in numeric_cols if c != date_col])
        state.has_forecast_potential = bool(date_col and metric_col)
        
        target_col = _pick_primary_metric([c for c in numeric_cols if 'revenue' in c.lower() or 'quantity' in c.lower()])
        # Filter out id and time columns to ensure we have actual drivers
        potential_features = [c for c in df.columns if c != target_col and c != date_col and c.lower() not in ['id', 'product_id', 'date']]
        state.has_explainability_potential = bool(target_col and len(potential_features) > 0)
    
    if any("Security Violation" in err for err in state.validation_errors):
        security_errors = [err for err in state.validation_errors if "Security Violation" in err]
        state.final_answer = f"🚨 **Security Alert:** Your query was blocked because it violates our safety policies.\n\n**Details:** {', '.join(security_errors)}"
    elif state.execution_error or not state.is_valid_sql:
        error_msg = f"I encountered errors generating the query after {state.retries} attempts.\n"
        if state.validation_errors:
            error_msg += f"\n**Validation Errors:** {', '.join(state.validation_errors)}"
        if state.execution_error:
            error_msg += f"\n**Execution Error:** {state.execution_error}"
        if state.sql_query:
            error_msg += f"\n**Last SQL Attempt:**\n```sql\n{state.sql_query}\n```"
        state.final_answer = error_msg
    else:
        top_results = state.query_results[:5] if state.query_results else []
        try:
            # Handle non-serializable types in top_results
            safe_results = json.dumps(top_results, default=str)
            prompt = f"""Summarize the findings for the user based on their question: "{state.query}"
Query executed successfully returning {len(state.query_results) if state.query_results else 0} rows.
Top 5 rows of data: {safe_results}
Insights generated: {str(state.insights)}

INSTRUCTIONS:
1. If the user's question is simply asking to view, list, or show records/data (e.g., "show top 5 records", "which department takes the highest salary"), DO NOT write an executive summary that just repeats the data rows in text form. Instead, simply respond with a very brief conversational intro like: "Here are the records you requested." or "I've pulled the top 5 records for you below."
2. If the user is asking an analytical question (e.g. "why did revenue drop?", "compare regional sales"), return a concise, executive-level summary in 2-3 sentences. BE SPECIFIC and quote the actual data (e.g. product names, regions, numbers)."""
            resp = llm.invoke([HumanMessage(content=prompt)])
            state.final_answer = _extract_text_content(resp.content).strip()
        except Exception as e:
            import traceback
            traceback.print_exc()
            # If there are no insights or dashboard, use a simple fallback
            if not state.insights and not state.dashboard_layout:
                state.final_answer = "Here are the requested records below."
            else:
                state.final_answer = "Analysis complete. See charts and insights below."
            
        # Extract Business Context (RAG text) for the used tables
        from .vector_store import get_table_metadata
        tables_meta = get_table_metadata()
        business_context = []
        if state.sql_query:
            sql_lower = state.sql_query.lower()
            for t_name, meta in tables_meta.items():
                if t_name.lower() in sql_lower:
                    if meta.get("business_definition"):
                        business_context.append({
                            "term": t_name,
                            "definition": meta["business_definition"]
                        })
        state.business_context = business_context

    return state


# --- Routing Logic ---
def route_after_clarify(state: AgentState) -> str:
    if state.intent in ["conversational", "needs_clarification", "irrelevant"]:
        return "end"
    return "schema"

def should_retry(state: AgentState) -> str:
    if state.is_valid_sql and state.execution_error is None:
        return "post_analysis"
    elif any("Security Violation" in err or "LLM Error:" in err for err in state.validation_errors):
        return "synthesize"
    elif state.retries < 3:
        return "plan_and_sql"
    else:
        return "synthesize"

# ============================================================
# Build the Optimized Graph
# ============================================================
#
#   clarify ──┬──> END  (conversational or needs_clarification)
#             └──> schema (cached) -> plan_and_sql -> sql_guard -> execute
#                                          ^                         |
#                                          └── retry (max 3) ────────┤
#                                                                    v
#                                                     parallel_post_analysis
#                                                  (insight + dashboard parallel)
#                                                                    |
#                                                                    v
#                                                             synthesis -> END

workflow = StateGraph(AgentState)

workflow.add_node("clarify", clarification_agent)
workflow.add_node("schema", schema_discovery_agent)
workflow.add_node("plan_and_sql", plan_and_generate_sql_agent)
workflow.add_node("sql_guard", sql_guard_agent)
workflow.add_node("execute", execution_agent)
workflow.add_node("post_analysis", parallel_post_analysis)
workflow.add_node("synthesize", synthesis_agent)

workflow.set_entry_point("clarify")

workflow.add_conditional_edges("clarify", route_after_clarify, {
    "end": END,
    "schema": "schema"
})
workflow.add_edge("schema", "plan_and_sql")
workflow.add_edge("plan_and_sql", "sql_guard")
workflow.add_edge("sql_guard", "execute")

workflow.add_conditional_edges("execute", should_retry, {
    "plan_and_sql": "plan_and_sql",
    "post_analysis": "post_analysis",
    "synthesize": "synthesize"
})

workflow.add_edge("post_analysis", "synthesize")
workflow.add_edge("synthesize", END)

app_graph = workflow.compile()
