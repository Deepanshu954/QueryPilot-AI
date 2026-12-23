"""Fills the database from the settings with sample data: python -m backend.seed_data

Tables that are already there are never touched, unless you ask for it with --replace.
"""

import argparse
import sys
from datetime import datetime

import numpy as np
import pandas as pd
from sqlalchemy import Date, String, create_engine, inspect, text

from .database import DatabaseProblem, configured_address


def _sample_data() -> tuple[pd.DataFrame, pd.DataFrame]:
    print("Generating synthetic products...")
    products = [
        {"product_id": 1, "name": "Enterprise Analytics Suite", "price": 5000.0, "category": "Software"},
        {"product_id": 2, "name": "Cloud Storage 1TB", "price": 120.0, "category": "Infrastructure"},
        {"product_id": 3, "name": "Cybersecurity Audit", "price": 15000.0, "category": "Services"},
        {"product_id": 4, "name": "AI Copilot License", "price": 300.0, "category": "Software"}
    ]
    df_products = pd.DataFrame(products)

    print("Generating synthetic sales data (January 2024 to June 2026)...")
    np.random.seed(42)
    start_date = datetime(2024, 1, 1)
    end_date = datetime(2026, 6, 1)
    date_range = pd.date_range(start_date, end_date, freq='D')
    
    regions = ["North America", "Europe", "Asia-Pacific", "Latin America"]
    
    sales_data = []
    transaction_id = 1
    
    for d in date_range:
        # Base daily transactions: 50 to 150
        num_transactions = np.random.randint(50, 150)
        
        # Seasonality: higher sales in Q4 (Oct, Nov, Dec)
        if d.month in [10, 11, 12]:
            num_transactions = int(num_transactions * 1.5)
            
        # Growth trend: general upward trend over the years
        days_passed = (d - start_date).days
        trend_multiplier = 1 + (days_passed / 730) * 0.5
        num_transactions = int(num_transactions * trend_multiplier)

        for _ in range(num_transactions):
            product = np.random.choice(products)
            region = np.random.choice(regions, p=[0.4, 0.3, 0.2, 0.1])
            quantity = np.random.randint(1, 10)
            
            # Anomaly: Asia-Pacific sees a huge spike for AI Copilot in early 2026
            if region == "Asia-Pacific" and product["product_id"] == 4 and d.year == 2026 and d.month <= 3:
                quantity = int(quantity * 3)

            sales_data.append({
                "id": transaction_id,
                "date": d.date(),
                "product_id": product["product_id"],
                "region": region,
                "quantity": quantity,
                "revenue": quantity * product["price"],
                "category": product["category"]
            })
            transaction_id += 1

    df_sales = pd.DataFrame(sales_data)
    print(f"Generated {len(df_sales)} sales records.")
    return df_products, df_sales


def seed_database(replace: bool = False) -> None:
    try:
        address = configured_address()
    except DatabaseProblem as problem:
        sys.exit(str(problem))
    if address is None:
        sys.exit("There is no database in the settings. Set DATABASE_URL, or DB_HOST, DB_USER, DB_PASS and DB_NAME, in the file .env.")

    # The only place in this project that writes to a database.
    engine = create_engine(address)
    kind = engine.dialect.name
    try:
        there = {"sales", "products"} & {name.lower() for name in inspect(engine).get_table_names()}
        if there and not replace:
            sys.exit(f"This database already has: {', '.join(sorted(there))}. Nothing was changed. To delete these tables and write the sample data, add --replace.")

        products, sales = _sample_data()
        print(f"Writing to the {kind} database...")
        products.to_sql("products", engine, index=False, if_exists="replace", dtype={"name": String(255), "category": String(100)})
        sales.to_sql("sales", engine, index=False, if_exists="replace", chunksize=5000, dtype={"date": Date(), "region": String(100), "category": String(100)})
        if kind in ("mysql", "postgresql"):
            with engine.begin() as connection:
                connection.execute(text("ALTER TABLE products ADD PRIMARY KEY (product_id)"))
                connection.execute(text("ALTER TABLE sales ADD PRIMARY KEY (id)"))
        print("Done.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fills the database from the settings with sample data.")
    parser.add_argument("--replace", action="store_true", help="delete existing tables called sales and products first")
    seed_database(parser.parse_args().replace)
