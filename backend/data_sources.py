import os
import re
from typing import List, Dict, Any
from sqlalchemy import create_engine, inspect, text
from .database import normalize_connection_string
from .vector_store import add_schema_info, remove_schema_info

ALLOWED_DB_SCHEMES = {"postgresql", "postgres", "mysql", "sqlite", "snowflake", "bigquery", "mssql"}


def _mask_connection_error(msg: str) -> str:
    """Masks embedded user:password credentials in SQLAlchemy error strings."""
    return re.sub(r"://([^:@\s]+):([^@\s]+)@", r"://\1:***@", msg)


class EnterpriseDataSource:
    def __init__(self, name: str, source_type: str, connection_string: str):
        self.name = name
        self.source_type = source_type
        self.connection_string = connection_string
        self.is_connected = False
        self.engine = None
        self.metadata_cache = {}
        
    def connect(self) -> bool:
        """Connect to the actual database."""
        try:
            conn_str = self.connection_string.strip()
            if "://" not in conn_str:
                raise ValueError("Invalid database connection string format.")
            base_scheme = conn_str.split("://", 1)[0].split("+", 1)[0].lower()
            if base_scheme not in ALLOWED_DB_SCHEMES:
                raise ValueError(f"Unsupported database dialect '{base_scheme}'.")

            conn_str = normalize_connection_string(conn_str)

            connect_args = {"check_same_thread": False} if conn_str.startswith("sqlite") else {}
            self.engine = create_engine(conn_str, connect_args=connect_args)
            with self.engine.connect() as conn:
                # Test connection
                conn.execute(text("SELECT 1"))
            self.is_connected = True
            return True
        except Exception as e:
            raise Exception(f"Connection failed: {_mask_connection_error(str(e))}")

    def extract_metadata(self) -> Dict[str, Any]:
        """Extracts real schema metadata from the connected database."""
        if not self.is_connected:
            raise Exception("Source not connected")
            
        inspector = inspect(self.engine)
        tables_data = []
        
        table_names = inspector.get_table_names()
        for t_name in table_names:
            cols = inspector.get_columns(t_name)
            col_data = [{"name": c["name"], "type": str(c["type"]), "description": ""} for c in cols]
            tables_data.append({
                "name": t_name,
                "description": f"Table {t_name} extracted from {self.source_type}",
                "columns": col_data
            })
            
        self.metadata_cache = {"tables": tables_data}
        return self.metadata_cache
        
    def sync_to_chroma(self):
        """Extracts metadata and syncs it to the centralized ChromaDB registry."""
        metadata = self.extract_metadata()
        for table in metadata.get("tables", []):
            add_schema_info(
                table_name=table["name"],
                schema_description=table["description"],
                columns=table["columns"]
            )
        return True

# Simple in-memory registry for connected sources
_CONNECTED_SOURCES: List[EnterpriseDataSource] = []

def add_data_source(name: str, source_type: str, connection_string: str) -> Dict[str, Any]:
    try:
        # Prevent duplicates
        for src in _CONNECTED_SOURCES:
            if src.name == name:
                return {"success": False, "error": f"A data source named '{name}' already exists."}
            if src.connection_string == connection_string:
                return {"success": False, "error": f"This database is already connected as '{src.name}'."}

        source = EnterpriseDataSource(name, source_type, connection_string)
        source.connect()
        source.sync_to_chroma()
        _CONNECTED_SOURCES.append(source)
        
        num_tables = len(source.metadata_cache.get("tables", []))
        num_cols = sum(len(t["columns"]) for t in source.metadata_cache.get("tables", []))
        
        return {
            "success": True, 
            "stats": {
                "tables": num_tables, 
                "columns": num_cols
            }
        }
    except Exception as e:
        return {"success": False, "error": str(e)}

def get_data_sources() -> List[Dict[str, Any]]:
    return [
        {
            "name": src.name,
            "type": src.source_type,
            "connected": src.is_connected
        }
        for src in _CONNECTED_SOURCES
    ]

def remove_data_source(name: str) -> bool:
    global _CONNECTED_SOURCES
    removed_tables = set()
    remaining_sources = []
    removed = False

    for src in _CONNECTED_SOURCES:
        if src.name == name:
            removed = True
            for t in src.metadata_cache.get("tables", []):
                removed_tables.add(t["name"])
            if getattr(src, "engine", None) is not None:
                try:
                    src.engine.dispose()
                except Exception:
                    pass
        else:
            remaining_sources.append(src)

    if not removed:
        return False

    _CONNECTED_SOURCES[:] = remaining_sources
    active_tables = {
        t["name"]
        for src in _CONNECTED_SOURCES
        for t in src.metadata_cache.get("tables", [])
    }
    orphaned_tables = sorted(removed_tables - active_tables)
    if orphaned_tables:
        remove_schema_info(orphaned_tables)
    return True


_DEFAULT_INITIALIZED = False


def _ensure_demo_sqlite_db() -> str:
    """Creates a fast deterministic demo SQLite warehouse for serverless / zero-config runs."""
    import datetime as dt
    import random
    import sqlite3
    import tempfile

    db_path = os.path.join(tempfile.gettempdir(), "querypilot_demo.db")
    if os.path.exists(db_path) and os.path.getsize(db_path) > 0:
        try:
            with sqlite3.connect(db_path) as conn:
                tables = {
                    r[0]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                if {"products", "sales"}.issubset(tables):
                    return db_path
        except Exception:
            pass

    products = [
        (1, "Enterprise Analytics Suite", 5000.0, "Software"),
        (2, "Cloud Storage 1TB", 120.0, "Infrastructure"),
        (3, "Cybersecurity Audit", 15000.0, "Services"),
        (4, "AI Copilot License", 300.0, "Software"),
    ]
    regions = ["North America", "Europe", "Asia-Pacific", "Latin America"]
    region_weights = [0.4, 0.3, 0.2, 0.1]

    rng = random.Random(42)
    start_date = dt.date(2024, 1, 1)
    end_date = dt.date(2026, 6, 1)

    sales_rows = []
    tx_id = 1
    current = start_date
    # Sample every 3 days (~295 dates, ~1,180 rows) for <20ms startup while preserving seasonality & trend
    while current <= end_date:
        q4_boost = 1.45 if current.month in (10, 11, 12) else 1.0
        trend_boost = 1.0 + ((current - start_date).days / 730.0) * 0.5
        tx_per_day = max(3, int(round(3 * q4_boost * trend_boost)))
        for _ in range(tx_per_day):
            pid, _pname, price, category = rng.choice(products)
            region = rng.choices(regions, weights=region_weights, k=1)[0]
            qty = rng.randint(1, 9)
            if region == "Asia-Pacific" and pid == 4 and current.year == 2026 and current.month <= 3:
                qty *= 3
            sales_rows.append(
                (tx_id, current.isoformat(), pid, region, qty, round(qty * price, 2), category)
            )
            tx_id += 1
        current += dt.timedelta(days=3)

    with sqlite3.connect(db_path) as conn:
        conn.execute("DROP TABLE IF EXISTS sales")
        conn.execute("DROP TABLE IF EXISTS products")
        conn.execute(
            "CREATE TABLE products (product_id INTEGER PRIMARY KEY, name TEXT, price REAL, category TEXT)"
        )
        conn.execute(
            "CREATE TABLE sales (id INTEGER PRIMARY KEY, date TEXT, product_id INTEGER, region TEXT, quantity INTEGER, revenue REAL, category TEXT)"
        )
        conn.executemany("INSERT INTO products VALUES (?, ?, ?, ?)", products)
        conn.executemany("INSERT INTO sales VALUES (?, ?, ?, ?, ?, ?, ?)", sales_rows)
        conn.commit()
    return db_path


def init_default_source() -> None:
    """Registers the configured DATABASE_URL, or falls back to a built-in demo SQLite warehouse."""
    global _DEFAULT_INITIALIZED
    if _CONNECTED_SOURCES:
        _DEFAULT_INITIALIZED = True
        return
    if _DEFAULT_INITIALIZED:
        return
    _DEFAULT_INITIALIZED = True
    try:
        from .database import DATABASE_URL, engine
        if DATABASE_URL and engine:
            dialect_name = engine.dialect.name.lower()
            source_type = "MySQL" if dialect_name.startswith("mysql") else ("PostgreSQL" if dialect_name.startswith("postgres") else dialect_name.upper())
            name = f"Primary {source_type}"
            add_data_source(name, source_type, DATABASE_URL)
            return

        demo_path = _ensure_demo_sqlite_db()
        add_data_source("Demo Sales Warehouse", "SQLite", f"sqlite:///{demo_path}")
    except Exception as e:
        print(f"Default source initialization warning: {_mask_connection_error(str(e))}")
