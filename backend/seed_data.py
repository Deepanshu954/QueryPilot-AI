"""Fills the database from the settings with sample data: python -m backend.seed_data

Tables that are already there are never touched, unless you ask for it with --replace.
"""

import argparse
import sys
from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import Date, String, create_engine, inspect, text
from sqlalchemy.engine import Engine

from .adapters.databases.connector import Connector
from .adapters.databases.demo import FIRST_DAY, LAST_DAY, PRODUCTS, REGIONS
from .core.problems import DatabaseProblem
from .settings import Settings


def sample_sales() -> pd.DataFrame:
    """About 128,000 sales: more towards the end of a year, slowly growing, and the same for everybody."""
    chance = np.random.default_rng(42)
    days = pd.date_range(FIRST_DAY, LAST_DAY, freq="D")
    autumn = np.where(days.month >= 10, 1.5, 1.0)
    growth = 1 + np.arange(len(days)) / 730 * 0.5
    per_day = (chance.integers(50, 150, len(days)) * autumn * growth).astype(int)

    count = int(per_day.sum())
    product = chance.integers(0, len(PRODUCTS), count)
    sales = pd.DataFrame({
        "id": np.arange(1, count + 1),
        "date": np.repeat(days.date, per_day),
        "product_id": [PRODUCTS[p][0] for p in product],
        "region": chance.choice(list(REGIONS), count, p=list(REGIONS.values())),
        "quantity": chance.integers(1, 10, count),
        "category": [PRODUCTS[p][3] for p in product],
    })
    # Something to discover: the licence sells three times as well in Asia-Pacific in early 2026.
    boom = (sales["region"] == "Asia-Pacific") & (sales["product_id"] == 4) & (sales["date"] >= date(2026, 1, 1)) & (sales["date"] < date(2026, 4, 1))
    sales.loc[boom, "quantity"] *= 3
    sales["revenue"] = sales["quantity"] * np.array([PRODUCTS[p][2] for p in product])
    return sales[["id", "date", "product_id", "region", "quantity", "revenue", "category"]]


def fill(engine: Engine, replace: bool) -> str:
    """Writes both tables. The only place in this project that writes to a database."""
    there = {"sales", "products"} & {name.lower() for name in inspect(engine).get_table_names()}
    if there and not replace:
        raise DatabaseProblem(f"This database already has: {', '.join(sorted(there))}. Nothing was changed. To delete these tables and write the sample data, add --replace.")

    products, sales = pd.DataFrame(PRODUCTS, columns=["product_id", "name", "price", "category"]), sample_sales()
    products.to_sql("products", engine, index=False, if_exists="replace", dtype={"name": String(255), "category": String(100)})
    sales.to_sql("sales", engine, index=False, if_exists="replace", chunksize=5000, dtype={"date": Date(), "region": String(100), "category": String(100)})
    if engine.dialect.name in ("mysql", "postgresql"):
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE products ADD PRIMARY KEY (product_id)"))
            connection.execute(text("ALTER TABLE sales ADD PRIMARY KEY (id)"))
    return f"Done. {len(sales):,} sales and {len(products)} products are in your {engine.dialect.name} database."


def seed_database(settings: Settings, replace: bool = False) -> str:
    connector = Connector()
    address = settings.database_url or (connector.address(settings.database_parts["kind"], settings.database_parts) if settings.database_parts else "")
    if not address:
        raise DatabaseProblem("There is no database in the settings. Set DATABASE_URL, or DB_HOST, DB_USER, DB_PASS and DB_NAME, in the file .env.")
    engine = create_engine(connector.parse(address)[1])
    try:
        return fill(engine, replace)
    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fills the database from the settings with sample data.")
    parser.add_argument("--replace", action="store_true", help="delete existing tables called sales and products first")
    try:
        print(seed_database(Settings.load(), parser.parse_args().replace))
    except DatabaseProblem as problem:
        sys.exit(str(problem))
