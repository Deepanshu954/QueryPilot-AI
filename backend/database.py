import os
from typing import Optional
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
import pandas as pd

load_dotenv()


def normalize_connection_string(conn_str: str) -> str:
    """Normalizes bare postgres/postgresql/mysql URLs to installed SQLAlchemy drivers."""
    url = conn_str.strip()
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg2://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg2://", 1)
    if url.startswith("mysql://"):
        return url.replace("mysql://", "mysql+pymysql://", 1)
    return url


# Optional fallback connection via environment variables (MySQL or PostgreSQL)
DATABASE_URL = os.environ.get("DATABASE_URL")
if DATABASE_URL:
    DATABASE_URL = normalize_connection_string(DATABASE_URL)
else:
    DB_DIALECT = os.environ.get("DB_DIALECT", "postgresql").strip().lower()
    DB_HOST = os.environ.get("DB_HOST")
    default_port = "3306" if DB_DIALECT.startswith("mysql") else "5432"
    DB_PORT = os.environ.get("DB_PORT", default_port)
    DB_USER = os.environ.get("DB_USER")
    DB_PASS = os.environ.get("DB_PASS")
    DB_NAME = os.environ.get("DB_NAME")
    if DB_HOST and DB_USER and DB_PASS is not None and DB_NAME:
        scheme = "mysql+pymysql" if DB_DIALECT.startswith("mysql") else "postgresql+psycopg2"
        auth = f"{DB_USER}:{DB_PASS}" if DB_PASS else DB_USER
        DATABASE_URL = f"{scheme}://{auth}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

engine = None
SessionLocal = None
if DATABASE_URL:
    try:
        engine = create_engine(DATABASE_URL)
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    except Exception as e:
        print(f"Failed to create database engine: {e}")
        engine = None
        SessionLocal = None

def get_db():
    if not SessionLocal:
        yield None
        return
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def get_routing_engine(query: str):
    """Dynamically routes the query to the correct connected data source based on table names."""
    try:
        from .data_sources import _CONNECTED_SOURCES, init_default_source
        if not _CONNECTED_SOURCES:
            init_default_source()
        if not _CONNECTED_SOURCES:
            return None
            
        import sqlglot
        try:
            parsed = sqlglot.parse_one(query)
            tables = [table.name.lower() for table in parsed.find_all(sqlglot.exp.Table)]
        except:
            tables = []
            
        if not tables:
            return _CONNECTED_SOURCES[0].engine
            
        # Prefer the most recently connected source when multiple sources share table names
        for src in reversed(_CONNECTED_SOURCES):
            src_tables = [t["name"].lower() for t in src.metadata_cache.get("tables", [])]
            # If any of the queried tables match this source, use this source's engine
            if any(t in src_tables for t in tables):
                return src.engine
                
        # Fallback to the most recently connected source if we can't match
        return _CONNECTED_SOURCES[-1].engine
    except Exception as e:
        print(f"Routing error: {e}")
        return None


def _normalize_sqlglot_dialect(sqlalchemy_dialect: Optional[str]) -> Optional[str]:
    if not sqlalchemy_dialect:
        return None
    name = sqlalchemy_dialect.lower()
    if name.startswith("postgres"):
        return "postgres"
    if name.startswith("mysql"):
        return "mysql"
    if name.startswith("sqlite"):
        return "sqlite"
    return name


def get_active_dialect(query: Optional[str] = None) -> str:
    """Returns the sqlglot-compatible dialect for the routed or fallback DB engine."""
    target_engine = get_routing_engine(query) if query else None
    if not target_engine:
        try:
            from .data_sources import _CONNECTED_SOURCES
            if _CONNECTED_SOURCES:
                target_engine = _CONNECTED_SOURCES[-1].engine
        except Exception:
            pass
    if not target_engine:
        target_engine = engine
    dialect = _normalize_sqlglot_dialect(getattr(getattr(target_engine, "dialect", None), "name", None))
    return dialect or "postgres"


def enforce_read_only(query: str, dialect: Optional[str] = None) -> Optional[str]:
    """Checks the SQL AST to ensure it is a single, purely read-only query (fails closed)."""
    if not query or not query.strip():
        return "Security Violation: Empty SQL query."
    try:
        import sqlglot
        statements = sqlglot.parse(query, read=dialect) if dialect else sqlglot.parse(query)
        if len(statements) != 1 or statements[0] is None:
            return "Security Violation: Exactly one SQL statement is permitted."

        parsed = statements[0]
        if not isinstance(parsed, (sqlglot.exp.Select, sqlglot.exp.Union)):
            return "Security Violation: Only SELECT queries are permitted."

        # Reject nested/CTE data-modifying or DDL expressions
        disallowed_names = ("Insert", "Update", "Delete", "Drop", "Create", "Alter", "Command", "Merge", "TruncateTable")
        disallowed_types = tuple(getattr(sqlglot.exp, n) for n in disallowed_names if hasattr(sqlglot.exp, n))
        if disallowed_types:
            for expr in parsed.walk():
                if isinstance(expr, disallowed_types):
                    return "Security Violation: Data modification or DDL statements are not permitted."
        return None
    except Exception:
        return "Security Violation: Unable to verify read-only SQL syntax."

def execute_read_query(query: str):
    """Executes a read-only query and returns the results as a list of dictionaries."""
    target_engine = get_routing_engine(query) or engine
    if not target_engine:
        return {"error": "No database connected. Please connect a data source in the UI."}
        
    dialect = _normalize_sqlglot_dialect(getattr(getattr(target_engine, "dialect", None), "name", None))
    violation = enforce_read_only(query, dialect=dialect)
    if violation:
        return {"status": "error", "message": violation}
        
    try:
        with target_engine.connect() as conn:
            result = conn.execute(text(query))
            if result.returns_rows:
                rows = result.fetchall()
                columns = result.keys()
                data = [dict(zip(columns, row)) for row in rows]
                return {"status": "success", "data": data}
            else:
                return {"status": "error", "message": "Query did not return any rows."}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def execute_read_query_df(query: str) -> pd.DataFrame:
    """Executes a query and returns a pandas DataFrame for forecasting/analysis."""
    target_engine = get_routing_engine(query) or engine
    if not target_engine:
        return pd.DataFrame({"error": ["No database connected. Please connect a data source in the UI."]})
        
    dialect = _normalize_sqlglot_dialect(getattr(getattr(target_engine, "dialect", None), "name", None))
    violation = enforce_read_only(query, dialect=dialect)
    if violation:
        return pd.DataFrame({"error": [violation]})
        
    try:
        with target_engine.connect() as conn:
            df = pd.read_sql(text(query), conn)
            return df
    except Exception as e:
        print(f"Query Execution Error: {e}")
        return pd.DataFrame({"error": [str(e)]})
